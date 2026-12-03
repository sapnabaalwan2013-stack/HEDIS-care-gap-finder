"""
data_cleaning.py - loads the raw CSVs, fixes what can be fixed, and logs every problem.

Why a separate step? The measure rules (measures.py) should only ever see clean,
standardised data. Real EHR feeds arrive with mixed date formats, codes typed
with or without periods, numbers typed as text, duplicates, and impossible
values. Each fix below is recorded in a data-quality log so nothing is silently
changed - the dashboard shows this log on its "Data quality" tab.
"""

from datetime import date, datetime
from pathlib import Path

import pandas as pd

MEASUREMENT_YEAR = 2025
AGE_AS_OF = date(MEASUREMENT_YEAR, 12, 31)   # HEDIS: age as of Dec 31 of the measurement year
DATA_DIR = Path(__file__).parent / "data"

# Plausibility ranges - values outside these are treated as keying errors.
SBP_RANGE = (50, 300)
DBP_RANGE = (20, 200)
A1C_RANGE = (3.0, 20.0)


def parse_date(value):
    """Accepts MM/DD/YYYY (spec format) or YYYY-MM-DD. Returns a date, or None if unreadable."""
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    text = str(value).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def age_on(dob, on=AGE_AS_OF):
    """Whole years of age on a given date (birthday not yet reached -> subtract one)."""
    if dob is None:
        return None
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def clean_code(value):
    """Upper-case, trim, and drop periods: 'e11.9 ' -> 'E119', 'Z90.13' -> 'Z9013'."""
    if value is None or pd.isna(value):
        return ""
    return str(value).strip().upper().replace(".", "")


def to_number(value):
    """'7.4%' -> 7.4, '' -> None, 'abc' -> None."""
    if value is None or pd.isna(value):
        return None
    text = str(value).strip().replace("%", "").strip()
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


class QualityLog:
    def __init__(self):
        self.items = []

    def add(self, issue, member="", source="", detail="", action=""):
        self.items.append({"Issue": issue, "MemberKey": member, "SourceTrackingNumber": source,
                           "Detail": detail, "Action taken": action})

    def to_frame(self):
        return pd.DataFrame(self.items, columns=["Issue", "MemberKey", "SourceTrackingNumber",
                                                 "Detail", "Action taken"])


def load_members(path, log):
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    rows = []
    for _, r in raw.iterrows():
        key = r["MemberKey"].strip()
        dob = parse_date(r["Patient Date of Birth"])
        gender = r["Gender"].strip().upper()
        if dob is None:
            log.add("Missing/invalid date of birth", key, detail=r["Patient Date of Birth"] or "(blank)",
                    action="Age unknown - member cannot be placed in any measure")
        if gender not in ("F", "M"):
            log.add("Missing/unknown gender", key, detail=gender or "(blank)",
                    action="Excluded from sex-specific measures (BCS-E, CCS-E)")
            gender = ""
        rows.append({"MemberKey": key, "Name": r["Patient Name"].strip(), "DOB": dob,
                     "Gender": gender, "Age": age_on(dob)})
    members = pd.DataFrame(rows)
    members["Age"] = members["Age"].astype("Int64")   # whole years; blank when DOB is missing
    return members


def load_clinical(path, members, log):
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)

    # 1) Exact duplicate rows
    dup_mask = raw.duplicated(keep="first")
    for _, r in raw[dup_mask].iterrows():
        log.add("Duplicate row", r["MemberKey"], r["SourceTrackingNumber"],
                detail="Identical row received more than once", action="Kept one copy")
    raw = raw[~dup_mask]

    known = set(members["MemberKey"])
    dob_lookup = dict(zip(members["MemberKey"], members["DOB"]))
    rows = []
    for _, r in raw.iterrows():
        key, src = r["MemberKey"].strip(), r["SourceTrackingNumber"].strip()

        # 2) Member must be on the roster
        if key not in known:
            log.add("Member not on roster", key, src, detail=r["Patient Name"],
                    action="Row ignored (cannot attribute to a plan member)")
            continue

        # 3) Date of service must be readable
        dos = parse_date(r["DOS"])
        if dos is None:
            log.add("Missing/invalid date of service", key, src, detail=r["DOS"] or "(blank)",
                    action="Row ignored (a service with no date cannot count toward any measure)")
            continue
        if "-" in r["DOS"]:
            log.add("Non-standard date format", key, src, detail=r["DOS"],
                    action="Converted from YYYY-MM-DD")

        # 4) DOB on the row should match the roster
        row_dob = parse_date(r["Patient Date of Birth"])
        if row_dob and dob_lookup.get(key) and row_dob != dob_lookup[key]:
            log.add("DOB mismatch vs roster", key, src, detail=r["Patient Date of Birth"],
                    action="Roster DOB used")

        # 5) Numeric values
        a1c = to_number(r["A1c LabResult"])
        if r["A1c LabResult"].strip().endswith("%"):
            log.add("A1c value stored as text", key, src, detail=r["A1c LabResult"],
                    action="Converted to number")
        sbp = to_number(r["BP Systolic value"])
        dbp = to_number(r["BP Diastolic value"])
        if a1c is not None and not (A1C_RANGE[0] <= a1c <= A1C_RANGE[1]):
            log.add("Implausible A1c value", key, src, detail=str(a1c), action="Value ignored")
            a1c = None
        if sbp is not None and not (SBP_RANGE[0] <= sbp <= SBP_RANGE[1]):
            log.add("Implausible systolic BP", key, src, detail=str(sbp), action="Value ignored")
            sbp = None
        if dbp is not None and not (DBP_RANGE[0] <= dbp <= DBP_RANGE[1]):
            log.add("Implausible diastolic BP", key, src, detail=str(dbp), action="Value ignored")
            dbp = None

        cpt = clean_code(r["CPTPx"])
        if cpt == "83036" and a1c is None:
            log.add("A1c test with no result value", key, src, detail=f"DOS {dos}",
                    action="Kept; counts as a test with no usable result")

        rows.append({
            "MemberKey": key,
            "SourceTrackingNumber": src,
            "DOS": dos,
            "Measure Identifier": " ".join(r["Measure Identifier"].split()).title(),
            "CPT": cpt,
            "ICD10": clean_code(r["ICD10DxPri"]),
            "SNOMED": clean_code(r["SNOMED Code"]),
            "LOINC": r["LOINC code"].strip(),
            "A1c": a1c,
            "SBP": sbp,
            "DBP": dbp,
            "Provider": r["Servicing Provider Name"].strip(),
            "Provider NPI": r["Provider NPI/Identifier"].strip(),
            "Provider Type": r["Provider Type"].strip(),
            "PCP Flag": r["PCP Flag"].strip(),
        })

    clinical = pd.DataFrame(rows)

    # 6) Diagnosis codes that don't look like ICD-10 (e.g. 'I1O' typed with a letter O)
    for _, r in clinical[clinical["ICD10"] != ""].iterrows():
        code = r["ICD10"]
        if not (code[0].isalpha() and code[1:3].isdigit()):
            log.add("Malformed ICD-10 code", r["MemberKey"], r["SourceTrackingNumber"],
                    detail=code, action="Code will not match any value set")

    # 7) BP rows where only one half of the reading arrived for that date
    bp = clinical[(clinical["SBP"].notna()) | (clinical["DBP"].notna())]
    for (key, dos), g in bp.groupby(["MemberKey", "DOS"]):
        if g["SBP"].notna().any() != g["DBP"].notna().any():
            half = "systolic" if g["SBP"].notna().any() else "diastolic"
            log.add("Incomplete BP reading", key, ";".join(g["SourceTrackingNumber"]),
                    detail=f"Only {half} recorded on {dos}",
                    action="Date not usable as a BP reading")

    return clinical.sort_values(["MemberKey", "DOS"]).reset_index(drop=True)


def load_all(data_dir=DATA_DIR):
    """Returns (members, clinical, quality_log_dataframe)."""
    log = QualityLog()
    members = load_members(Path(data_dir) / "members.csv", log)
    clinical = load_clinical(Path(data_dir) / "clinical_extract.csv", members, log)
    return members, clinical, log.to_frame()
