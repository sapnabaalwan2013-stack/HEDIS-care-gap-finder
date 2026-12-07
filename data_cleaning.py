"""
data_cleaning.py - loads the raw CSVs, fixes what can be fixed, and logs every problem.

Why a separate step? The measure rules (measures.py) should only ever see clean,
standardised data. Real EHR feeds arrive with mixed date formats, codes typed
with or without periods, numbers typed as text, duplicates, and impossible
values. Each fix below is recorded in a data-quality log so nothing is silently
changed - the dashboard shows this log on its "Data quality" tab.
"""

import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

MEASUREMENT_YEAR = 2025
AGE_AS_OF = date(MEASUREMENT_YEAR, 12, 31)   # HEDIS: age as of Dec 31 of the measurement year
DATA_DIR = Path(__file__).parent / "data"

# Plausibility ranges - values outside these are treated as keying errors.
SBP_RANGE = (50, 300)
DBP_RANGE = (20, 200)
A1C_RANGE = (3.0, 20.0)

# ICD-10-CM shape once the period is removed: letter, 2 digits, then up to 4 letters/digits
ICD10_PATTERN = re.compile(r"^[A-Z][0-9]{2}[0-9A-Z]{0,4}$")

# Rejection categories shown on the Tech view "Rejected records" table
BAD_DATE, MISSING_VALUE, UNKNOWN_CODE = "Bad date", "Missing value", "Unknown code"
DUPLICATE, UNKNOWN_MEMBER = "Duplicate", "Unknown member"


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


REJECTED_COLUMNS = ["Category", "Reason", "File", "MemberKey", "SourceTrackingNumber",
                    "DOS (as received)", "Measure Identifier", "CPTPx", "ICD10DxPri", "LOINC code",
                    "Data Source", "Patient Name"]


class RejectedRows:
    """Rows dropped while loading, kept in full with the reason, for audit."""

    def __init__(self, log):
        self.items = []
        self.log = log

    def add(self, category, reason, raw_row):
        self.items.append({"Category": category, "Reason": reason,
                           "File": raw_row.get("Source file", ""),
                           "MemberKey": raw_row["MemberKey"],
                           "SourceTrackingNumber": raw_row["SourceTrackingNumber"],
                           "DOS (as received)": raw_row["DOS"],
                           "Measure Identifier": raw_row["Measure Identifier"],
                           "CPTPx": raw_row["CPTPx"], "ICD10DxPri": raw_row["ICD10DxPri"],
                           "LOINC code": raw_row["LOINC code"],
                           "Data Source": raw_row.get("Data Source", ""),
                           "Patient Name": raw_row["Patient Name"]})
        self.log.add(f"Row rejected: {category.lower()}", raw_row["MemberKey"],
                     raw_row["SourceTrackingNumber"], detail=reason, action="Row dropped")

    def add_enrollment(self, category, reason, raw_row, file_name):
        """A rejected coverage span from the enrollment file."""
        self.items.append({"Category": category, "Reason": reason, "File": file_name,
                           "MemberKey": raw_row["MemberKey"], "SourceTrackingNumber": "",
                           "DOS (as received)": f"{raw_row['Coverage Start']} to {raw_row['Coverage End'] or '(open)'}",
                           "Measure Identifier": "Enrollment span", "CPTPx": "", "ICD10DxPri": "",
                           "LOINC code": "", "Data Source": "Enrollment file", "Patient Name": ""})
        self.log.add(f"Enrollment span rejected: {category.lower()}", raw_row["MemberKey"], "",
                     detail=reason, action="Span dropped")

    def to_frame(self):
        return pd.DataFrame(self.items, columns=REJECTED_COLUMNS)


def load_enrollment(path, members, log, rejected):
    """Coverage spans per member, cleaned and merged.
    Returns {MemberKey: [(start, end_or_None), ...]} sorted, with overlapping or touching spans
    merged. A blank Coverage End means 'still enrolled'."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    known = set(members["MemberKey"])
    spans = {}
    for _, r in raw.iterrows():
        key = r["MemberKey"].strip()
        if key not in known:
            rejected.add_enrollment(UNKNOWN_MEMBER, f"MemberKey {key} is not on the member roster", r, path.name)
            continue
        start = parse_date(r["Coverage Start"])
        end = parse_date(r["Coverage End"]) if r["Coverage End"].strip() else None
        if start is None:
            rejected.add_enrollment(MISSING_VALUE if not r["Coverage Start"].strip() else BAD_DATE,
                                    f"Coverage start '{r['Coverage Start']}' is missing or not a date",
                                    r, path.name)
            continue
        if r["Coverage End"].strip() and end is None:
            rejected.add_enrollment(BAD_DATE, f"Coverage end '{r['Coverage End']}' is not a date", r, path.name)
            continue
        if end is not None and end < start:
            rejected.add_enrollment(BAD_DATE, f"Coverage ends ({end}) before it starts ({start})", r, path.name)
            continue
        if r.get("Medical Benefit", "Y").strip().upper() != "Y":
            rejected.add_enrollment(MISSING_VALUE, "No medical benefit on this span", r, path.name)
            continue
        spans.setdefault(key, []).append((start, end))
    merged = {}
    for key, lst in spans.items():
        lst.sort(key=lambda x: x[0])
        out = [list(lst[0])]
        for start, end in lst[1:]:
            last = out[-1]
            if last[1] is None or start <= last[1] + timedelta(days=1):   # overlap or touching
                if last[1] is not None and start <= last[1]:
                    log.add("Overlapping enrollment spans", key, detail=f"{start} overlaps span ending {last[1]}",
                            action="Spans merged")
                last[1] = None if (last[1] is None or end is None) else max(last[1], end)
            else:
                out.append([start, end])
        merged[key] = [tuple(x) for x in out]
    for key in known - set(merged):
        log.add("No enrollment record", key, detail="Member is on the roster but has no coverage span",
                action="Fails continuous enrollment for every measure")
    return merged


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


def load_clinical(paths, members, log, rejected):
    """paths: the main extract plus any supplement files (same column layout)."""
    frames = []
    for path in paths:
        f = pd.read_csv(path, dtype=str, keep_default_na=False)
        if "Data Source" not in f.columns:          # older extracts without lineage
            f["Data Source"] = "Unknown"
        f["Source file"] = Path(path).name
        frames.append(f)
    raw = pd.concat(frames, ignore_index=True)

    # 1) Exact duplicate rows (identical in every column of the extract)
    dup_mask = raw.drop(columns=["Source file"]).duplicated(keep="first")
    for _, r in raw[dup_mask].iterrows():
        rejected.add(DUPLICATE, "Identical row received more than once (first copy kept)", r)
    raw = raw[~dup_mask]

    known = set(members["MemberKey"])
    dob_lookup = dict(zip(members["MemberKey"], members["DOB"]))
    rows = []
    for _, r in raw.iterrows():
        key, src = r["MemberKey"].strip(), r["SourceTrackingNumber"].strip()

        # 2) Member must be on the roster
        if key not in known:
            rejected.add(UNKNOWN_MEMBER, f"MemberKey {key} is not on the member roster, so the row "
                         "cannot be attributed to a plan member", r)
            continue

        # 3) Date of service must be present and readable
        if not r["DOS"].strip():
            rejected.add(MISSING_VALUE, "Date of service is blank; a service with no date cannot "
                         "count toward any measure", r)
            continue
        dos = parse_date(r["DOS"])
        if dos is None:
            rejected.add(BAD_DATE, f"Date of service '{r['DOS']}' is not a real date "
                         "(expected MM/DD/YYYY)", r)
            continue

        # 4) Diagnosis code must look like ICD-10 (e.g. 'I1O' typed with a letter O is rejected)
        icd = clean_code(r["ICD10DxPri"])
        if icd and not ICD10_PATTERN.match(icd):
            rejected.add(UNKNOWN_CODE, f"ICD-10 code '{r['ICD10DxPri']}' is not a valid ICD-10 code "
                         "(wrong format), so the row cannot be matched to any value set", r)
            continue

        # 5) A row must carry at least one code or result to be evidence of anything
        if not any(r[c].strip() for c in ("CPTPx", "ICD10DxPri", "LOINC code", "SNOMED Code",
                                          "A1c LabResult", "BP Systolic value", "BP Diastolic value")):
            rejected.add(MISSING_VALUE, "Row has no code and no result value", r)
            continue
        if "-" in r["DOS"]:
            log.add("Non-standard date format", key, src, detail=r["DOS"],
                    action="Converted from YYYY-MM-DD")

        # 6) DOB on the row should match the roster
        row_dob = parse_date(r["Patient Date of Birth"])
        if row_dob and dob_lookup.get(key) and row_dob != dob_lookup[key]:
            log.add("DOB mismatch vs roster", key, src, detail=r["Patient Date of Birth"],
                    action="Roster DOB used")

        # 7) Numeric values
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
            "Data Source": r["Data Source"].strip() or "Unknown",
        })

    clinical = pd.DataFrame(rows)

    # 8) BP rows where only one half of the reading arrived for that date
    bp = clinical[(clinical["SBP"].notna()) | (clinical["DBP"].notna())]
    for (key, dos), g in bp.groupby(["MemberKey", "DOS"]):
        if g["SBP"].notna().any() != g["DBP"].notna().any():
            half = "systolic" if g["SBP"].notna().any() else "diastolic"
            log.add("Incomplete BP reading", key, ";".join(g["SourceTrackingNumber"]),
                    detail=f"Only {half} recorded on {dos}",
                    action="Date not usable as a BP reading")

    return clinical.sort_values(["MemberKey", "DOS"]).reset_index(drop=True)


SUPPLEMENT_FILES = ["hypertension_followup_visits.csv"]   # added Dec 2026 (see generate_data.py)


def load_all(data_dir=DATA_DIR, members_file="members.csv", extract_file="clinical_extract.csv",
             supplement_files=SUPPLEMENT_FILES, enrollment_file="enrollment.csv"):
    """Returns (members, clinical, quality_log, rejected_rows) as DataFrames.

    members["Coverage"] holds each member's merged enrollment spans, or None for every member
    when there is no enrollment file (continuous enrollment is then shown as 'Not checked')."""
    data_dir = Path(data_dir)
    log = QualityLog()
    rejected = RejectedRows(log)
    members = load_members(data_dir / members_file, log)
    paths = [data_dir / extract_file] + [data_dir / f for f in supplement_files if (data_dir / f).exists()]
    clinical = load_clinical(paths, members, log, rejected)
    if enrollment_file and (data_dir / enrollment_file).exists():
        coverage = load_enrollment(data_dir / enrollment_file, members, log, rejected)
        members["Coverage"] = [coverage.get(k, []) for k in members["MemberKey"]]
    else:
        members["Coverage"] = None
    return members, clinical, log.to_frame(), rejected.to_frame()
