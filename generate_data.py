"""
generate_data.py - creates SYNTHETIC (fake) data for the HEDIS care gap dashboard.

Run it with:   python generate_data.py

It writes two files into the data/ folder:
  * members.csv          - the member roster (who the health plan is responsible for)
  * clinical_extract.csv - clinical rows in the 28-column "Inbound Extract" layout
                           from the CDI HEDIS Technical Specifications 2025

The data is deliberately MESSY, the way real EHR feeds are:
  * some members have no clinical rows at all
  * members have multiple readings (several A1cs, several BPs on one day)
  * service dates fall outside 2025 (2016-2024 history, and some 2026 rows)
  * missing values (blank A1c results, a systolic BP with no diastolic, blank dates)
  * inconsistent formatting (dates as MM/DD/YYYY or YYYY-MM-DD, ICD-10 codes with
    and without the period, "A1c" values typed as "7.4%", mixed-case labels)
  * exact duplicate rows and rows for members who are not on the roster

No real people: names are generated from a small list of common first/last names.
A fixed random seed means every run produces exactly the same files.
"""

import csv
import hashlib
import random
import sys
from datetime import date, timedelta
from pathlib import Path

SEED = 2025
N_RANDOM_MEMBERS = 400
DATA_DIR = Path(__file__).parent / "data"

# The 28 columns of the Inbound Extract, spelled exactly as in the spec.
EXTRACT_COLUMNS = [
    "MemberKey", "Patient Name", "Patient Date of Birth", "SourceTrackingNumber", "DOS",
    "ICD9DxPri", "CPTPx", "RxProviderFlag", "ICD10DxPri", "A1c LabResult",
    "Provider NPI/Identifier", "BMI value", "PHQ value", "BP Systolic value",
    "BP Diastolic value", "Measure Identifier", "Servicing Provider Name", "PCP Flag",
    "Provider Type", "HCPC Code", "SNOMED Code", "Lab Unit", "LOINC code", "CVX Code",
    "NDC Code", "RxNorm Code", "Medication quantity", "Medication dosage",
    "Data Source",   # NOT in the CDI spec: added for data lineage (see data_source_for)
]
ROSTER_COLUMNS = ["MemberKey", "Patient Name", "Patient Date of Birth", "Gender"]

FIRST_F = ["Maria", "Linda", "Aisha", "Mei", "Fatima", "Sarah", "Priya", "Rosa", "Emily",
           "Keisha", "Olga", "Hannah", "Lucia", "Grace", "Nora", "Ingrid", "Zainab", "Joy"]
FIRST_M = ["James", "Carlos", "Wei", "Ahmed", "David", "Raj", "Luis", "Michael", "Tomas",
           "Kwame", "Ivan", "Samuel", "Omar", "Peter", "Hiro", "Daniel", "Andre", "Leo"]
LAST = ["Smith", "Garcia", "Nguyen", "Patel", "Johnson", "Kim", "Lopez", "Brown", "Ali",
        "Martinez", "Chen", "Davis", "Okafor", "Wilson", "Singh", "Moore", "Cohen", "Reyes",
        "Taylor", "Novak", "Haddad", "Brennan", "Lindqvist", "Mensah", "Romero", "Park"]

PROVIDERS = [  # (name, NPI, type, PCP flag)
    ("Anna Whitfield", "1003000126", "MD", "Yes"),
    ("Ben Osei", "1013000245", "DO", "Yes"),
    ("Clara Jimenez", "1023000364", "NP", "Yes"),
    ("Derek Lau", "1033000483", "OD", "No"),       # optometrist (eye exams)
    ("Elena Rossi", "1043000502", "MD", "No"),     # GI (colonoscopy)
    ("Frank Adeyemi", "1053000621", "MD", "No"),   # radiology (mammogram)
    ("Gina Holt", "1063000740", "MD", "No"),       # OB/GYN
    ("Quest Lab Services", "1073000869", "LAB", "No"),
]


class ExtractWriter:
    """Collects extract rows; fills every unspecified column with blank."""

    def __init__(self, rng):
        self.rows = []
        self.rng = rng
        self.counter = 0

    def add(self, member, dos, measure_id, provider=None, date_style="us", **fields):
        self.counter += 1
        prov = provider or self.rng.choice(PROVIDERS[:3])
        row = {c: "" for c in EXTRACT_COLUMNS}
        row.update({
            "MemberKey": member["MemberKey"],
            "Patient Name": member["Patient Name"],
            "Patient Date of Birth": member["Patient Date of Birth"],
            "SourceTrackingNumber": f"EHR-{self.counter:07d}",
            "DOS": fmt_date(dos, date_style),
            "RxProviderFlag": "0",
            "Measure Identifier": measure_id,
            "Servicing Provider Name": prov[0],
            "Provider NPI/Identifier": prov[1],
            "Provider Type": prov[2],
            "PCP Flag": prov[3],
        })
        for key, value in fields.items():
            row[COLUMN_ALIASES[key]] = "" if value is None else str(value)
        row["Data Source"] = data_source_for(row)
        self.rows.append(row)
        return row


# ---------------------------------------------------------------------------
# DATA LINEAGE: where each row came from. The CDI extract mixes evidence from three
# feeds; these written rules decide which one a synthetic row represents.
# ---------------------------------------------------------------------------
CLAIMS, LAB_FEED, EHR_CHART = "Claims", "Lab feed", "EHR/chart"
LAB_CPT = {"83036", "80047", "82043", "82570", "82270", "81528", "88141", "87624"}
SCREENING_PROCEDURE_CPT = {"44388", "45378", "45330", "74261", "77061", "77065", "77066", "77067"}
CHART_HISTORY_ICD = {"Z9013", "Z90710", "Z90712"}   # history codes from the problem list


def data_source_for(row):
    """Rule 1  Lab feed : a lab provider, a LOINC code, or a lab-test CPT.
    Rule 2  EHR/chart: a CPT II code that carries a value (BP vitals, A1c result typed
                       into the chart), or a history code from the problem list.
    Rule 3  EHR/chart: 1 in 5 screening procedures (picked by a fixed hash of the row ID)
                       are patient-reported / outside records abstracted from the chart.
    Rule 4  Claims   : everything else (visits, procedures, diagnoses, CPT II without values).
    """
    cpt = row["CPTPx"].strip().upper()
    icd = row["ICD10DxPri"].strip().upper().replace(".", "")
    has_value = any(row[c].strip() for c in ("A1c LabResult", "BP Systolic value", "BP Diastolic value"))
    if row["Provider Type"] == "LAB" or row["LOINC code"].strip() or cpt in LAB_CPT:
        return LAB_FEED
    if (cpt.endswith("F") and has_value) or icd in CHART_HISTORY_ICD:
        return EHR_CHART
    if cpt in SCREENING_PROCEDURE_CPT:
        digest = int(hashlib.md5(row["SourceTrackingNumber"].encode()).hexdigest(), 16)
        return EHR_CHART if digest % 5 == 0 else CLAIMS
    return CLAIMS


# Short keyword names -> real spec column names (keeps the code below readable)
COLUMN_ALIASES = {
    "cpt": "CPTPx", "icd10": "ICD10DxPri", "a1c": "A1c LabResult", "sbp": "BP Systolic value",
    "dbp": "BP Diastolic value", "snomed": "SNOMED Code", "loinc": "LOINC code",
    "unit": "Lab Unit", "bmi": "BMI value", "phq": "PHQ value",
}


def fmt_date(d, style="us"):
    if d is None:
        return ""
    if style == "iso":
        return d.isoformat()          # 2025-06-03  (messy: not the spec format)
    return d.strftime("%m/%d/%Y")     # 06/03/2025  (spec format)


def a1c_cpt2(value):
    """CPT Category II code for an A1c value (Technical Data Mapping, row 17)."""
    if value < 7:
        return "3044F"
    if value < 8:
        return "3051F"
    if value <= 9:
        return "3052F"
    return "3046F"


def sbp_cpt2(v):
    return "3074F" if v < 130 else ("3075F" if v < 140 else "3077F")


def dbp_cpt2(v):
    return "3078F" if v < 80 else ("3079F" if v < 90 else "3080F")


def add_bp(w, m, dos, sbp, dbp, drop_diastolic=False, style="us"):
    """BP arrives as TWO rows per reading (spec: 'Separate rows for systolic and diastolic')."""
    w.add(m, dos, "BP Systolic", cpt=sbp_cpt2(sbp), sbp=sbp, date_style=style)
    if not drop_diastolic:
        w.add(m, dos, "BP Diastolic", cpt=dbp_cpt2(dbp), dbp=dbp, date_style=style)


def add_a1c(w, m, dos, value, style="us", blank_value=False, as_percent_text=False):
    lab = PROVIDERS[7]
    shown = "" if blank_value else (f"{value}%" if as_percent_text else value)
    # Lab test row (CPT 83036) carrying the value, plus a CPT II result row from the PCP
    w.add(m, dos, "HbA1c", provider=lab, cpt="83036", a1c=shown, unit="%",
          loinc="4548-4", date_style=style)
    if not blank_value:
        w.add(m, dos, "HbA1c Result", cpt=a1c_cpt2(value), a1c=shown, date_style=style)


# ---------------------------------------------------------------------------
# HAND-CHECK MEMBERS: small, fully known histories used by test_measures.py.
# Their expected results are worked out by hand in the README and the tests.
# ---------------------------------------------------------------------------
HAND_CHECK_MEMBERS = [
    {"MemberKey": "99900000001", "Patient Name": "Okafor, Grace",
     "Patient Date of Birth": "03/22/1970", "Gender": "F"},
    {"MemberKey": "99900000002", "Patient Name": "Brennan, Walter",
     "Patient Date of Birth": "12/31/1958", "Gender": "M"},
    {"MemberKey": "99900000003", "Patient Name": "Haddad, Nadia",
     "Patient Date of Birth": "07/01/1990", "Gender": "F"},
    {"MemberKey": "99900000004", "Patient Name": "Lindqvist, Arne",
     "Patient Date of Birth": "02/14/1951", "Gender": "M"},
    # Added with the drill-down / explanation release (rows: write_more_hand_check_rows)
    {"MemberKey": "99900000005", "Patient Name": "Mensah, Abena",
     "Patient Date of Birth": "05/10/1962", "Gender": "F"},
    {"MemberKey": "99900000006", "Patient Name": "Park, Mei",
     "Patient Date of Birth": "04/10/1980", "Gender": "F"},
    {"MemberKey": "99900000007", "Patient Name": "Romero, Lucia",
     "Patient Date of Birth": "06/30/1984", "Gender": "F"},
    {"MemberKey": "99900000008", "Patient Name": "Novak, Peter",
     "Patient Date of Birth": "09/09/1960", "Gender": "M"},
]


def write_hand_check_rows(w):
    m1, m2, m3, m4 = HAND_CHECK_MEMBERS[:4]
    D = date

    # Member 1 - Grace Okafor, F, born 1970 -> age 55. Type 2 diabetic.
    w.add(m1, D(2025, 1, 15), "Office Visit", cpt="99213", icd10="E11.9")
    add_a1c(w, m1, D(2024, 11, 1), 6.5)           # outside 2025 -> ignored
    add_a1c(w, m1, D(2025, 2, 10), 9.4)           # older 2025 reading
    add_a1c(w, m1, D(2025, 9, 20), 7.1)           # MOST RECENT 2025 reading -> <8 -> closed
    w.rows.append(dict(w.rows[-1]))               # exact duplicate row (messy)
    w.add(m1, D(2024, 8, 1), "Eye Exam", provider=PROVIDERS[3], cpt="2023F")  # negative exam prior yr
    lab = PROVIDERS[7]
    w.add(m1, D(2025, 3, 3), "eGFR", provider=lab, cpt="80047")
    w.add(m1, D(2025, 3, 3), "Urine Albumin", provider=lab, cpt="82043")
    w.add(m1, D(2025, 3, 10), "Urine Creatinine", provider=lab, cpt="82570")  # 7 days apart
    w.add(m1, D(2024, 6, 1), "FOBT", provider=lab, cpt="82270")   # FOBT must be in 2025
    w.add(m1, D(2025, 4, 4), "Pap Smear", provider=PROVIDERS[6], cpt="88141")

    # Member 2 - Walter Brennan, M, born 12/31/1958 -> turns 67 ON 12/31/2025. Hypertensive.
    w.add(m2, D(2024, 5, 20), "Office Visit", cpt="99214", icd10="I10")
    add_bp(w, m2, D(2025, 3, 14), 132, 84)
    add_bp(w, m2, D(2025, 6, 3), 152, 95)               # two readings the same day:
    add_bp(w, m2, D(2025, 6, 3), 148, 92, style="iso")  # lowest sys 148, lowest dia 92
    add_bp(w, m2, D(2026, 1, 15), 118, 76)              # 2026 -> outside measurement year
    w.add(m2, D(2016, 3, 1), "Colonoscopy", provider=PROVIDERS[4], cpt="44388")

    # Member 3 - Nadia Haddad, F, born 07/01/1990 -> age 35. Only old cervical screening.
    w.add(m3, D(2022, 11, 30), "Pap Smear", provider=PROVIDERS[6], cpt="88141")  # >3 yrs old
    w.add(m3, D(2020, 6, 15), "HPV Test", provider=PROVIDERS[6], cpt="87624")    # >5 yrs, age 29

    # Member 4 - Arne Lindqvist, M, born 1951 -> age 74. Diabetic + hypertensive, palliative care.
    w.add(m4, D(2025, 2, 2), "Office Visit", cpt="99214", icd10="E1165")
    w.add(m4, D(2025, 2, 2), "Office Visit", cpt="99214", icd10="I10")
    add_a1c(w, m4, D(2025, 4, 22), 0, blank_value=True)   # A1c ordered, result never filed
    w.add(m4, D(2025, 10, 2), "Palliative Care", icd10="Z51.5")


def write_more_hand_check_rows(w):
    """Members 5-8. Uses its own random generator so the 400 random members stay identical."""
    main_rng, w.rng = w.rng, random.Random(5)
    m5, m6, m7, m8 = HAND_CHECK_MEMBERS[4:]
    D = date
    lab, gi, rad, obgyn = PROVIDERS[7], PROVIDERS[4], PROVIDERS[5], PROVIDERS[6]

    # Member 5 - Abena Mensah, F, born 1962 -> age 63. History of bilateral mastectomy.
    w.add(m5, D(2019, 3, 4), "Mastectomy History", icd10="Z90.13")   # -> BCS-E excluded
    w.add(m5, D(2020, 9, 14), "Colonoscopy", provider=gi, cpt="45378")  # -> COL-E closed

    # Member 6 - Mei Park, F, born 04/10/1980 -> age 45 (BCS-E reporting group 42-51).
    w.add(m6, D(2021, 5, 20), "Mammogram", provider=rad, cpt="77067")  # too old
    w.add(m6, D(2023, 10, 1), "Mammogram", provider=rad, cpt="77067")  # FIRST day of look-back
    w.add(m6, D(2024, 2, 12), "Pap Smear", provider=obgyn, cpt="88141")

    # Member 7 - Lucia Romero, F, born 06/30/1984 -> age 41: NOT in BCS-E (needs 42-74).
    w.add(m7, D(2025, 2, 2), "Mammogram", provider=rad, cpt="77067")
    w.add(m7, D(2024, 8, 15), "HPV Test", provider=obgyn, cpt="87624")  # age 40 at test -> CCS-E closed

    # Member 8 - Peter Novak, M, born 1960 -> age 65. Diabetic + hypertensive, on dialysis.
    w.add(m8, D(2025, 3, 1), "Office Visit", cpt="99214", icd10="E11.22")
    w.add(m8, D(2025, 3, 1), "Office Visit", cpt="99214", icd10="I10")
    w.add(m8, D(2023, 6, 12), "Office Visit", cpt="99214", icd10="N18.6")  # ESRD
    w.add(m8, D(2025, 1, 10), "Dialysis", icd10="Z99.2")                   # dialysis dependence
    add_a1c(w, m8, D(2025, 5, 5), 6.9)                                     # -> GSD closed
    add_bp(w, m8, D(2025, 5, 5), 128, 78)                                  # would close CBP, but excluded
    w.add(m8, D(2025, 5, 5), "eGFR", provider=lab, cpt="80047")            # KED excluded anyway
    w.rng = main_rng


# ---------------------------------------------------------------------------
# RANDOM POPULATION
# ---------------------------------------------------------------------------
def rand_date(rng, start, end):
    return start + timedelta(days=rng.randint(0, (end - start).days))


def make_roster(rng):
    members = []
    used = set()
    for i in range(N_RANDOM_MEMBERS):
        gender = rng.choice("FM")
        first = rng.choice(FIRST_F if gender == "F" else FIRST_M)
        name = f"{rng.choice(LAST)}, {first}"
        # Ages 5-90 as of 12/31/2025, weighted toward adults
        age = rng.choice(list(range(5, 18)) + list(range(18, 91)) * 4)
        dob = date(2025 - age, rng.randint(1, 12), rng.randint(1, 28))
        key = f"{rng.randint(10000000000, 99899999999)}"
        while key in used:
            key = f"{rng.randint(10000000000, 99899999999)}"
        used.add(key)
        members.append({"MemberKey": key, "Patient Name": name,
                        "Patient Date of Birth": dob.strftime("%m/%d/%Y"), "Gender": gender})
    # Messy roster: missing DOB and unknown/missing gender for a few members
    members[3]["Patient Date of Birth"] = ""
    members[17]["Patient Date of Birth"] = ""
    members[25]["Gender"] = ""
    members[40]["Gender"] = "U"
    return members


def age_on(dob_str, on=date(2025, 12, 31)):
    if not dob_str:
        return None
    m, d, y = (int(x) for x in dob_str.split("/"))
    return on.year - y - ((on.month, on.day) < (m, d))


def write_random_rows(w, rng, members):
    D = date
    lab, eye, gi, rad, obgyn = PROVIDERS[7], PROVIDERS[3], PROVIDERS[4], PROVIDERS[5], PROVIDERS[6]

    for m in members:
        if rng.random() < 0.10:          # ~10% of members: no clinical data at all
            continue
        age = age_on(m["Patient Date of Birth"]) or 50
        style = lambda: "iso" if rng.random() < 0.06 else "us"   # noqa: E731

        # Baseline visit every member with data gets
        w.add(m, rand_date(rng, D(2024, 1, 1), D(2025, 12, 31)), "Office Visit",
              cpt=rng.choice(["99213", "99214"]), date_style=style())

        diabetic = age >= 18 and rng.random() < 0.30
        hypertensive = age >= 18 and rng.random() < 0.40

        if diabetic:
            code = rng.choice(["E11.9", "E119", "E11.65", "E10.9", "E11.22"])  # with/without period
            w.add(m, rand_date(rng, D(2024, 1, 1), D(2025, 12, 31)), "office visit ",
                  cpt="99214", icd10=code, date_style=style())
            # 0-3 A1c tests spread across 2024-2026
            for _ in range(rng.choice([0, 1, 2, 2, 3, 3])):
                val = round(rng.gauss(7.4, 1.3), 1)
                val = max(5.0, min(13.5, val))
                r = rng.random()
                add_a1c(w, m, rand_date(rng, D(2024, 7, 1), D(2026, 1, 31)), val, style=style(),
                        blank_value=r < 0.08, as_percent_text=0.08 <= r < 0.12)
            if rng.random() < 0.75:
                code = rng.choice(["92002", "2022F", "2023F", "92137", "92229", "3072F"])
                w.add(m, rand_date(rng, D(2024, 1, 1), D(2025, 12, 31)), "Eye Exam",
                      provider=eye, cpt=code, date_style=style())
            if rng.random() < 0.75:
                d0 = rand_date(rng, D(2024, 10, 1), D(2025, 12, 20))
                w.add(m, d0, "eGFR", provider=lab, cpt="80047")
                r = rng.random()
                if r < 0.35:
                    w.add(m, d0, "uACR", provider=lab, loinc="9318-7")
                elif r < 0.75:
                    w.add(m, d0, "Urine Albumin", provider=lab, cpt="82043")
                    gap = rng.choice([0, 0, 1, 2, 3, 6, 10])
                    w.add(m, d0 + timedelta(days=gap), "Urine Creatinine", provider=lab, cpt="82570")
                # else: eGFR only (gap)

        if hypertensive:
            w.add(m, rand_date(rng, D(2024, 1, 1), D(2025, 6, 30)), "Office Visit",
                  cpt="99213", icd10="I10" if rng.random() > 0.03 else "I1O",  # rare typo (letter O)
                  date_style=style())
        if hypertensive or rng.random() < 0.3:
            for _ in range(rng.choice([0, 1, 2, 2, 3])):
                d0 = rand_date(rng, D(2024, 9, 1), D(2026, 1, 31))
                sbp = int(rng.gauss(132, 13))
                dbp = int(rng.gauss(81, 8))
                add_bp(w, m, d0, sbp, dbp, drop_diastolic=rng.random() < 0.05, style=style())
                if rng.random() < 0.15:   # repeat reading same day
                    add_bp(w, m, d0, sbp - rng.randint(2, 14), dbp - rng.randint(0, 6))

        # Screenings
        if m["Gender"] == "F" and 38 <= age <= 76 and rng.random() < 0.85:
            w.add(m, rand_date(rng, D(2023, 1, 1), D(2025, 12, 31)), "Mammogram",
                  provider=rad, cpt="77061", date_style=style())
        if 44 <= age <= 77 and rng.random() < 0.8:
            kind = rng.choice(["fobt", "fobt", "cologuard", "sig", "colo", "colo", "colo", "ctc"])
            if kind == "fobt":
                w.add(m, rand_date(rng, D(2024, 1, 1), D(2025, 12, 31)), "FOBT", provider=lab, cpt="82270")
            elif kind == "cologuard":
                w.add(m, rand_date(rng, D(2021, 1, 1), D(2025, 12, 31)), "Cologuard", provider=lab,
                      cpt="81528", snomed="708699002")
            elif kind == "sig":
                w.add(m, rand_date(rng, D(2019, 1, 1), D(2025, 12, 31)), "Sigmoidoscopy", provider=gi,
                      cpt="45330")
            elif kind == "ctc":
                w.add(m, rand_date(rng, D(2019, 1, 1), D(2025, 12, 31)), "CT Colonography", provider=rad,
                      cpt="74261")
            else:
                w.add(m, rand_date(rng, D(2013, 1, 1), D(2025, 12, 31)), "Colonoscopy", provider=gi,
                      cpt="44388", snomed="851000119109")
        if m["Gender"] == "F" and 20 <= age <= 66 and rng.random() < 0.85:
            if rng.random() < 0.6:
                w.add(m, rand_date(rng, D(2022, 6, 1), D(2025, 12, 31)), "Pap Smear",
                      provider=obgyn, cpt="88141", date_style=style())
            else:
                w.add(m, rand_date(rng, D(2019, 1, 1), D(2025, 12, 31)), "HPV Test",
                      provider=obgyn, cpt="87624")

        # Exclusions (rare)
        r = rng.random()
        if r < 0.02:
            w.add(m, rand_date(rng, D(2025, 1, 1), D(2025, 12, 31)), "Hospice", cpt="99377")
        elif r < 0.04:
            w.add(m, rand_date(rng, D(2025, 1, 1), D(2025, 12, 31)), "Palliative Care", icd10="Z515")
        if m["Gender"] == "F" and rng.random() < 0.03:
            w.add(m, rand_date(rng, D(2010, 1, 1), D(2024, 12, 31)), "Hysterectomy", cpt="57530")
        if m["Gender"] == "F" and rng.random() < 0.02:
            w.add(m, rand_date(rng, D(2010, 1, 1), D(2024, 12, 31)), "Mastectomy History",
                  icd10="Z90.13")
        if age >= 45 and rng.random() < 0.015:
            w.add(m, rand_date(rng, D(2015, 1, 1), D(2024, 12, 31)), "Colon Cancer", icd10="C18.9")


def add_extra_mess(w, rng, members, first_row):
    """Corruptions that real feeds have and the cleaning step must catch.
    Only rows from index first_row onward are touched, so hand-check members stay intact."""
    # 1) A few rows with blank or unreadable dates of service
    for idx in rng.sample(range(first_row, len(w.rows)), 4):
        w.rows[idx]["DOS"] = ""
    w.rows[rng.randrange(first_row, len(w.rows))]["DOS"] = "13/45/2025"
    # 2) Exact duplicate rows (the same SourceTrackingNumber sent twice)
    for idx in rng.sample(range(first_row, len(w.rows)), 12):
        w.rows.append(dict(w.rows[idx]))
    # 3) Rows for members who are not on the roster (orphans)
    ghost = {"MemberKey": "55500000000", "Patient Name": "Unknown, Person",
             "Patient Date of Birth": "01/01/1965"}
    add_a1c(w, ghost, date(2025, 5, 5), 6.8)
    # 4) An implausible BP value (keying error: 1450 instead of 145)
    m = members[60]
    w.add(m, date(2025, 8, 8), "BP Systolic", cpt="3077F", sbp=1450)
    w.add(m, date(2025, 8, 8), "BP Diastolic", cpt="3079F", dbp=88)


# ---------------------------------------------------------------------------
# DECEMBER 2026 SUPPLEMENTS (added with approval; the original files stay frozen)
#   data/enrollment.csv                    - coverage spans, for continuous enrollment
#   data/hypertension_followup_visits.csv  - a 2nd hypertension visit for most hypertensive
#                                            members (NCQA CBP needs two diagnosis visits)
# Both are built deterministically from the frozen files; neither overwrites an existing file.
# ---------------------------------------------------------------------------
ENROLLMENT_COLUMNS = ["MemberKey", "Coverage Start", "Coverage End", "Medical Benefit"]
FOLLOWUP_FILE = "hypertension_followup_visits.csv"
ENROLLMENT_FILE = "enrollment.csv"


def _bucket(key, salt=""):
    """Stable 0-99 number per member, so the supplements never change between runs."""
    return int(hashlib.md5((salt + key).encode()).hexdigest(), 16) % 100


def build_enrollment(roster):
    """Coverage spans. End blank = still enrolled. About 1 in 5 random members get an
    enrollment wrinkle; hand-check members (999...) are always continuously enrolled."""
    D, f = date, (lambda d: d.strftime("%m/%d/%Y"))
    rows = []
    add = lambda key, start, end="": rows.append({"MemberKey": key, "Coverage Start": start,
                                                  "Coverage End": end, "Medical Benefit": "Y"})
    for m in roster:
        key = m["MemberKey"]
        b = _bucket(key, "enroll")
        start = f(D(2016 + _bucket(key, "start") % 7, 1, 1))     # coverage began 2016-2022
        if key.startswith("999") or b >= 20:
            add(key, start)                                        # continuous
        elif b < 2:
            continue                                               # no enrollment record at all
        elif b < 5:   # one ALLOWED gap in 2025 (21-40 days)
            g0 = D(2025, 3, 1) + timedelta(days=_bucket(key, "g") * 2)
            add(key, start, f(g0 - timedelta(days=1)))
            add(key, f(g0 + timedelta(days=21 + _bucket(key, "len") % 20)))
        elif b < 8:   # one gap of 60-90 days in 2025 -> fails every measure
            g0 = D(2025, 4, 1)
            add(key, start, f(g0 - timedelta(days=1)))
            add(key, f(g0 + timedelta(days=60 + _bucket(key, "len") % 31)))
        elif b < 10:  # two short gaps in 2025 -> fails (only one gap allowed per year)
            add(key, start, "02/28/2025"); add(key, "03/21/2025", "08/31/2025"); add(key, "09/16/2025")
        elif b < 12:  # left the plan before the anchor date
            add(key, start, "12/15/2025")
        elif b < 14:  # new member, joined mid-2025
            add(key, "03/01/2025")
        elif b < 17:  # gap of 90 days in 2024 only -> passes 2025-only windows, fails COL-E/BCS-E/CCS-E
            add(key, start, "05/31/2024"); add(key, "08/30/2024")
        elif b < 18:  # 66-day gap in Oct-Dec 2023 -> fails BCS-E and CCS-E
            add(key, start, "10/14/2023"); add(key, "12/20/2023")
        elif b < 19:  # messy: two overlapping spans (should be merged)
            add(key, start, "06/30/2025"); add(key, "06/01/2025")
        else:         # messy: a span whose end is before its start, plus a valid span
            add(key, "07/01/2024", "01/31/2024"); add(key, start)
    return rows


def build_hypertension_followups(extract_rows):
    """A second office visit with I10 for ~85% of members who have exactly one valid I10
    diagnosis date between 1/1/2024 and 6/30/2025. The new date is between 1/1/2024 and
    6/30/2025 and differs from the first; some fall AFTER the member's BP readings."""
    def parse(d):
        try:
            mm, dd, yy = (int(x) for x in d.split("/"))
            return date(yy, mm, dd)
        except ValueError:
            try:
                return date.fromisoformat(d)
            except ValueError:
                return None
    first = {}
    template = {}
    for r in extract_rows:
        if r["ICD10DxPri"].strip().upper().replace(".", "") != "I10":
            continue
        d = parse(r["DOS"])
        if d and date(2024, 1, 1) <= d <= date(2025, 6, 30):
            first.setdefault(r["MemberKey"], set()).add(d)
            template[r["MemberKey"]] = r
    out, n = [], 0
    window_days = (date(2025, 6, 30) - date(2024, 1, 1)).days
    fixed = {"99900000002": date(2025, 1, 8), "99900000004": date(2025, 3, 3),
             "99900000008": date(2025, 2, 14)}      # hand-check members: chosen by hand
    for key in sorted(first):
        if len(first[key]) != 1 or (not key.startswith("999") and _bucket(key, "htn2") >= 85):
            continue
        d = fixed.get(key) or date(2024, 1, 1) + timedelta(days=_bucket(key, "htnd") * window_days // 100)
        if d in first[key]:
            d += timedelta(days=7)
        n += 1
        t = template[key]
        row = {c: "" for c in EXTRACT_COLUMNS}
        row.update({"MemberKey": key, "Patient Name": t["Patient Name"],
                    "Patient Date of Birth": t["Patient Date of Birth"],
                    "SourceTrackingNumber": f"SUP-{n:06d}", "DOS": d.strftime("%m/%d/%Y"),
                    "CPTPx": "99213", "RxProviderFlag": "0", "ICD10DxPri": "I10",
                    "Measure Identifier": "Office Visit",
                    "Servicing Provider Name": t["Servicing Provider Name"],
                    "Provider NPI/Identifier": t["Provider NPI/Identifier"],
                    "Provider Type": t["Provider Type"], "PCP Flag": t["PCP Flag"]})
        row["Data Source"] = data_source_for(row)
        out.append(row)
    return out


def add_december_2026_supplements():
    """Creates the two supplement files if they don't exist yet. Never overwrites."""
    roster = list(csv.DictReader(open(DATA_DIR / "members.csv", newline="")))
    extract = list(csv.DictReader(open(DATA_DIR / "clinical_extract.csv", newline="")))
    for name, columns, rows in ((ENROLLMENT_FILE, ENROLLMENT_COLUMNS, build_enrollment(roster)),
                                (FOLLOWUP_FILE, EXTRACT_COLUMNS, build_hypertension_followups(extract))):
        path = DATA_DIR / name
        if path.exists():
            print(f"{name} already exists; left unchanged.")
            continue
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=columns)
            w.writeheader()
            w.writerows(rows)
        print(f"Wrote {len(rows)} rows to {path}")


def main(force=False):
    """The dataset is FROZEN: this refuses to overwrite data/ unless run with --force."""
    if (DATA_DIR / "clinical_extract.csv").exists() and not force:
        print("data/ already exists and the dataset is frozen; nothing was changed.\n"
              "To deliberately rebuild it, run:  python generate_data.py --force")
        return
    rng = random.Random(SEED)
    DATA_DIR.mkdir(exist_ok=True)
    random_members = make_roster(rng)
    roster = HAND_CHECK_MEMBERS + random_members

    w = ExtractWriter(rng)
    write_hand_check_rows(w)
    first_random_row = len(w.rows)
    write_random_rows(w, rng, random_members)
    add_extra_mess(w, rng, random_members, first_random_row)
    write_more_hand_check_rows(w)
    rng.shuffle(w.rows)   # real feeds are not sorted

    with open(DATA_DIR / "members.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=ROSTER_COLUMNS)
        writer.writeheader()
        writer.writerows(roster)
    with open(DATA_DIR / "clinical_extract.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EXTRACT_COLUMNS)
        writer.writeheader()
        writer.writerows(w.rows)
    print(f"Wrote {len(roster)} members and {len(w.rows)} clinical rows to {DATA_DIR}/")


if __name__ == "__main__":
    if "--add-supplements" in sys.argv:
        add_december_2026_supplements()
    else:
        main(force="--force" in sys.argv)
