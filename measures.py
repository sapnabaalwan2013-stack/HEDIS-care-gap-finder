"""
measures.py - the HEDIS measure rules (measurement year 2025), with a full audit trail.

For every member and every measure this answers three questions, in order:
  1. DENOMINATOR - is the member eligible?  (enrollment, age, sex, diagnosis)
                   -> if any check fails, the member is not in the measure (no row)
  2. EXCLUSIONS  - does anything remove them? (hospice, palliative care, mastectomy ...)
                   -> if any check finds evidence, status is "Excluded"
  3. NUMERATOR   - is there qualifying evidence? -> "Closed", otherwise "Open gap"

Every check is written to a Trace: what was checked, the actual codes / values /
dates found, and Pass or Fail. The dashboard's "Explain this result" panel shows
that trace, so the explanation is produced by the same code that made the
decision - it can never disagree with the result.

Codes come from the CDI HEDIS Technical Specifications 2025 ("Technical Data
Mapping" sheet). Where the spec is silent or out of date, NCQA HEDIS MY2025 is
used; each such choice is marked "NCQA:" in a comment. Codes are compared
without periods (data_cleaning.py strips them), e.g. Z90.13 -> Z9013.
"""

from datetime import date, timedelta

import pandas as pd

from data_cleaning import MEASUREMENT_YEAR, age_on

MY = MEASUREMENT_YEAR
MY_START = date(MY, 1, 1)
MY_END = date(MY, 12, 31)

OPEN, CLOSED, EXCLUDED = "Open gap", "Closed", "Excluded"
NOT_ENROLLED = "Not eligible: enrollment"   # passes age/diagnosis but fails continuous enrollment

# Step outcomes shown in the explanation checklist
PASS, FAIL, SKIPPED, NOT_CHECKED = "Pass", "Fail", "Not evaluated", "Not checked"
DENOM, EXCL, NUMER = "1. Denominator", "2. Exclusion", "3. Numerator"

# ---------------------------------------------------------------- code sets
HOSPICE_CPT = {"99377"}
PALLIATIVE_ICD = {"Z515"}

DIABETES_ICD_PREFIX = ("E10", "E11", "E13")         # NCQA: diabetes dx in MY or prior year
HYPERTENSION_ICD = {"I10"}                          # NCQA: HTN dx by June 30 of MY

A1C_TEST_CPT = {"83036"}
A1C_LOINC = {"4548-4"}
GMI_LOINC = {"97506-0"}   # glucose management indicator (CGM); NCQA MY2025 accepts HbA1c OR GMI.
                          # LOINC code itself not confirmed from a cited source (see docs/NCQA_MY2025_RULES.md)
A1C_CPT2 = {"3044F": "<7%", "3051F": "7-7.9%", "3052F": "8-9%", "3046F": ">9%"}
A1C_CPT2_CONTROLLED = {"3044F", "3051F"}            # <8%

SBP_CPT2_UNDER_140 = {"3074F", "3075F"}
SBP_CPT2_140_PLUS = {"3077F"}
DBP_CPT2_UNDER_90 = {"3078F", "3079F"}
DBP_CPT2_90_PLUS = {"3080F"}

EYE_EXAM_CPT = {"92002", "2022F", "2023F", "92137", "92229", "3072F"}
EYE_NEGATIVE_PRIOR_YEAR_CPT = {"2023F"}             # exam WITHOUT retinopathy, may be prior year

EGFR_CPT = {"80047"}
UACR_LOINC = {"9318-7"}
URINE_ALBUMIN_CPT = {"82043"}
URINE_CREATININE_CPT = {"82570"}

# NCQA: KED and CBP exclude end-stage renal disease / dialysis (any time through 12/31 of MY);
# CBP also excludes kidney transplant. Not in the CDI spec, but the extract carries ICD-10 dx.
# ESRD / dialysis (approved fix KED5): N18.5 CKD stage 5, N18.6 ESRD, Z99.2 dialysis dependence,
# plus dialysis procedure codes (CPT 90935-90999, 99512; HCPCS G0257, S9339) per Molina/Aetna 2025 guides
ESRD_DIALYSIS_ICD = {"N185", "N186", "Z992", "90935", "90937", "90945", "90947", "90997", "90999",
                     "99512", "G0257", "S9339"}
KIDNEY_TRANSPLANT_ICD = {"Z940"}                    # Z94.0 kidney transplant status

MAMMOGRAM_CPT = {"77061", "77065", "77066", "77067"}   # spec: 77061; NCQA: 77065-77067 also count
BILATERAL_MASTECTOMY = {"Z9013", "0HTV0ZZ", "22418005"}
RIGHT_MASTECTOMY, LEFT_MASTECTOMY = {"Z9011"}, {"Z9012"}   # approved fix BCS5: both sides = bilateral

FOBT_CPT = {"82270"}
COLOGUARD = {"81528", "708699002"}
SIGMOIDOSCOPY = {"45330", "841000119107"}
CT_COLONOGRAPHY = {"74261"}
COLONOSCOPY = {"44388", "45378", "851000119109"}       # spec: 44388; NCQA: 45378 also counts
COLORECTAL_CANCER_PREFIX = ("C18", "C19", "C20", "Z85038", "Z85048")
TOTAL_COLECTOMY = {"119771000119101"}

CERVICAL_CYTOLOGY_CPT = {"88141"}
HPV_TEST_CPT = {"87624"}
HYSTERECTOMY = {"51925", "57530", "Z90710", "Z90712", "Q515"}   # Q51.5 cervical agenesis (approved fix CCS3)

# Eye enucleation (approved fix EED5, new NCQA exclusion in MY2025): bilateral, or two unilateral
# enucleations on dates 14+ days apart. CPT enucleation codes; the code list itself is not from a cited
# source (see docs/NCQA_MY2025_RULES.md).
ENUCLEATION_CPT = {"65091", "65093", "65101", "65103", "65105", "65110", "65112", "65114"}

# Continuous enrollment windows (approved; see docs/NCQA_MY2025_RULES.md "Proposed enrollment windows").
# Each window is split into calendar-year segments: at most ONE gap of up to 45 days per segment, and
# the member must be enrolled on the anchor date (12/31 of the measurement year).
_Y = lambda y: (str(y), date(y, 1, 1), date(y, 12, 31))   # noqa: E731
ENROLLMENT_WINDOWS = {
    "GSD": [_Y(2025)], "CBP": [_Y(2025)], "EED": [_Y(2025)], "KED": [_Y(2025)],   # CBP/EED/KED: unverified
    "COL-E": [_Y(2024), _Y(2025)],
    "BCS-E": [("Oct-Dec 2023", date(2023, 10, 1), date(2023, 12, 31)), _Y(2024), _Y(2025)],
    "CCS-E": [_Y(2023), _Y(2024), _Y(2025)],                                        # unverified: sources conflict
}
MAX_GAP_DAYS = 45

MEASURES = {
    "GSD": "Glycemic Status <8% (Diabetes)",
    "CBP": "Controlling High Blood Pressure",
    "EED": "Eye Exam for Patients With Diabetes",
    "KED": "Kidney Health Evaluation (Diabetes)",
    "BCS-E": "Breast Cancer Screening",
    "COL-E": "Colorectal Cancer Screening",
    "CCS-E": "Cervical Cancer Screening",
}

# NCQA MY2025: BCS-E denominator is 42-74 (a 40-year-old at the start of the 27-month
# look-back is 42 by 12/31/2025) and is reported in these age groups plus a total.
BCS_AGE_RANGE = (42, 74)
BCS_REPORTING_GROUPS = [("42-51", 42, 51), ("52-74", 52, 74)]
BCS_LOOKBACK_START = date(MY - 2, 10, 1)              # 10/1/2023 - 12/31/2025


# ---------------------------------------------------------------- formatting helpers
def fmt(d):
    return d.isoformat() if d else ""


def pretty(code):
    """Display ICD-10-CM codes with their period again: E119 -> E11.9, Z9013 -> Z90.13."""
    if len(code) > 3 and code[0].isalpha() and code[1:3].isdigit():
        return code[:3] + "." + code[3:]
    return code


def matched_code(row, code_set):
    for col in ("CPT", "ICD10", "SNOMED", "LOINC"):
        value = row[col]
        if not value:
            continue
        if isinstance(code_set, tuple):
            if value.startswith(code_set):
                return pretty(value)
        elif code_set is None or value in code_set:
            return pretty(value)
    return "?"


def sources(df):
    """'Lab feed + EHR/chart' - the data sources behind a set of rows."""
    return " + ".join(sorted(set(df["Data Source"]))) if len(df) else ""


def describe(hits, code_set=None, limit=4):
    """'E11.9 on 2025-01-15 (EHR-0000001); ...' - newest first, de-duplicated."""
    if hits.empty:
        return "None found"
    parts = []
    for _, r in hits.sort_values("DOS", ascending=False).iterrows():
        text = f"{matched_code(r, code_set)} on {fmt(r['DOS'])} ({r['SourceTrackingNumber']} · {r['Data Source']})"
        if text not in parts:
            parts.append(text)
    extra = f"; +{len(parts) - limit} more" if len(parts) > limit else ""
    return "; ".join(parts[:limit]) + extra


# ---------------------------------------------------------------- row filters
def in_window(rows, start=None, end=None):
    mask = pd.Series(True, index=rows.index)
    if start:
        mask &= rows["DOS"] >= start
    if end:
        mask &= rows["DOS"] <= end
    return rows[mask]


def rows_with(rows, code_set, start=None, end=None):
    """Rows carrying any code in code_set (in any code column), optionally within [start, end]."""
    mask = (rows["CPT"].isin(code_set) | rows["ICD10"].isin(code_set)
            | rows["SNOMED"].isin(code_set) | rows["LOINC"].isin(code_set))
    return in_window(rows[mask], start, end)


def icd_prefix_rows(rows, prefixes, start=None, end=None):
    return in_window(rows[rows["ICD10"].str.startswith(prefixes)], start, end)


def at_least_age(rows, dob, min_age):
    """Keep rows where the member was at least min_age on the date of service."""
    if rows.empty:
        return rows
    return rows[[age_on(dob, d) >= min_age for d in rows["DOS"]]]


# ---------------------------------------------------------------- the audit trail
class Trace:
    """Collects every check made for one member + measure."""

    def __init__(self):
        self.steps = []

    def add(self, stage, check, data, outcome):
        self.steps.append({"Stage": stage, "Check": check, "Data found": data, "Outcome": outcome})
        return outcome == PASS

    def finish(self, status, reason, evidence_date=None, out_of_control=False, value=None):
        """out_of_control: an open gap whose latest result is above goal (HbA1c >= 8%,
        BP >= 140/90) - used by the Business view priority score."""
        return {"Status": status, "Reason": reason, "Evidence date": evidence_date,
                "Out of control": out_of_control, "Result value": value, "Steps": self.steps}

    def skip_numerator(self, label):
        self.add(NUMER, label, "Skipped: the member is excluded, so the numerator is not assessed", SKIPPED)


# ---------------------------------------------------------------- shared denominator checks
def coverage_text(spans):
    return ", ".join(f"{fmt(a)} to {fmt(b) if b else 'ongoing'}" for a, b in spans)


def gaps_in(spans, start, end):
    """Uncovered stretches of [start, end] as (first_day, last_day) pairs."""
    gaps, cursor = [], start
    for a, b in spans:
        b = b or date.max
        if b < cursor or a > end:
            continue
        if a > cursor:
            gaps.append((cursor, min(a - timedelta(days=1), end)))
        cursor = max(cursor, b + timedelta(days=1)) if b != date.max else date.max
        if cursor > end:
            break
    if cursor <= end:
        gaps.append((cursor, end))
    return gaps


def check_continuous_enrollment(t, member, measure):
    """Adds the enrollment step. Returns None if it passes, else (reason, evidence date)."""
    segments = ENROLLMENT_WINDOWS[measure]
    window = f"{fmt(segments[0][1])} to {fmt(segments[-1][2])}"
    label = (f"Continuous enrollment {window} (no more than one gap of up to {MAX_GAP_DAYS} days per "
             f"year; enrolled on 12/31/{MY})")
    spans = member["Coverage"]
    if spans is None:   # no enrollment file loaded (e.g. an old fixture)
        t.add(DENOM, label, "No enrollment file loaded, so enrollment cannot be checked", NOT_CHECKED)
        return None
    if not spans:
        t.add(DENOM, label, "No coverage span on file for this member", FAIL)
        return ("No enrollment record on file", None)
    notes, problem = [], None
    for name, s, e in segments:
        gaps = gaps_in(spans, s, e)
        if not gaps:
            notes.append(f"{name}: no gaps")
            continue
        desc = "; ".join(f"{fmt(a)} to {fmt(b)} ({(b - a).days + 1} days)" for a, b in gaps)
        notes.append(f"{name}: {len(gaps)} gap{'s' if len(gaps) > 1 else ''}: {desc}")
        long_gaps = [(a, b) for a, b in gaps if (b - a).days + 1 > MAX_GAP_DAYS]
        if problem is None and long_gaps:
            a, b = long_gaps[0]
            problem = (f"Coverage gap of {(b - a).days + 1} days in {name} ({fmt(a)} to {fmt(b)}); "
                       f"max {MAX_GAP_DAYS}", a)
        elif problem is None and len(gaps) > 1:
            problem = (f"{len(gaps)} coverage gaps in {name} (only one allowed)", gaps[1][0])
    first_start = spans[0][0]
    if first_start > segments[0][1] and problem is not None:
        # A late joiner: say so plainly instead of describing the whole pre-enrollment period as a "gap"
        problem = (f"Enrolled only from {fmt(first_start)}; this measure needs coverage from "
                   f"{fmt(segments[0][1])}", first_start)
    anchor_ok = not gaps_in(spans, MY_END, MY_END)
    if not anchor_ok:
        ended = max((b for a, b in spans if b and b < MY_END), default=None)
        problem = (f"Not enrolled on 12/31/{MY}" + (f" (coverage ended {fmt(ended)})" if ended else ""), ended)
        notes.append(f"not enrolled on 12/31/{MY}")
    t.add(DENOM, label, f"Coverage: {coverage_text(spans)}. " + "; ".join(notes),
          FAIL if problem else PASS)
    return problem


def not_enrolled(t, problem, numerator_label):
    t.add(EXCL, "Exclusion checks", "Skipped: the member fails continuous enrollment", SKIPPED)
    t.add(NUMER, numerator_label, "Skipped: the member fails continuous enrollment", SKIPPED)
    return t.finish(NOT_ENROLLED, problem[0], problem[1])


def check_age(t, member, lo, hi, groups=None):
    label = f"Age {lo}-{hi} on 12/31/{MY}"
    if pd.isna(member["Age"]):
        return t.add(DENOM, label, "Date of birth missing, so age is unknown", FAIL)
    age = int(member["Age"])
    data = f"Age {age} (born {fmt(member['DOB'])})"
    ok = lo <= age <= hi
    if ok and groups:
        band = next(name for name, g_lo, g_hi in groups if g_lo <= age <= g_hi)
        data += f"; NCQA reporting group {band}"
    return t.add(DENOM, label, data, PASS if ok else FAIL)


def check_female(t, member):
    g = member["Gender"] or "missing"
    return t.add(DENOM, "Female", f"Gender on roster: {g}", PASS if member["Gender"] == "F" else FAIL)


def check_diabetes(t, rows):
    hits = icd_prefix_rows(rows, DIABETES_ICD_PREFIX, date(MY - 1, 1, 1), MY_END)
    return t.add(DENOM, f"Diabetes diagnosis (E10/E11/E13) 1/1/{MY - 1}-12/31/{MY}",
                 describe(hits, DIABETES_ICD_PREFIX), PASS if len(hits) else FAIL)


def check_hypertension(t, rows):
    """NCQA: at least two visits on DIFFERENT dates with a hypertension diagnosis, 1/1 of the prior
    year to 6/30 of the MY. Returns the date of the second diagnosis, or None."""
    hits = rows_with(rows, HYPERTENSION_ICD, date(MY - 1, 1, 1), date(MY, 6, 30))
    dates = sorted(set(hits["DOS"]))
    ok = len(dates) >= 2
    t.add(DENOM, f"Hypertension diagnosis (I10) on at least 2 different dates, 1/1/{MY - 1}-6/30/{MY}",
          f"{len(dates)} date{'s' if len(dates) != 1 else ''}: {describe(hits, HYPERTENSION_ICD)}"
          + (f"; second diagnosis {fmt(dates[1])}" if ok else ""), PASS if ok else FAIL)
    return dates[1] if ok else None


# ---------------------------------------------------------------- exclusion checks
def run_exclusions(t, member, rows, specific=(), frailty_applies=True):
    """Runs every exclusion check (all are shown in the trace). Returns (reason, date) or None.

    specific: list of (label, reason_prefix, code_set_or_prefixes, start, end, use_earliest[, rule])
    rule (optional): function(hits) -> (qualifying_hits, note) for exclusions that need more than one
    code to be present (e.g. two enucleations 14+ days apart, or a left AND a right mastectomy).
    """
    checks = [
        ("Hospice services (CPT 99377) during 2025", "Hospice services", HOSPICE_CPT, MY_START, MY_END, False),
        ("Palliative care (ICD-10 Z51.5) during 2025", "Palliative care", PALLIATIVE_ICD, MY_START, MY_END, False),
        *specific,
    ]
    found = None
    for label, reason, codes, start, end, use_earliest, *rule in checks:
        if isinstance(codes, tuple):
            hits = icd_prefix_rows(rows, codes, start, end)
        else:
            hits = rows_with(rows, codes, start, end)
        data = describe(hits, codes)
        if rule and len(hits):
            found_hits = hits
            hits, note = rule[0](hits)
            data = f"{describe(found_hits, codes)}. {note}"
        excluded = len(hits) > 0
        t.add(EXCL, label, data, FAIL if excluded else PASS)
        if excluded and found is None:
            row = hits.sort_values("DOS").iloc[0 if use_earliest else -1]
            found = (f"{reason} ({matched_code(row, codes)}) on {fmt(row['DOS'])}", row["DOS"])
    if frailty_applies and not pd.isna(member["Age"]) and member["Age"] >= 66:
        t.add(EXCL, "Age 66+ with frailty AND advanced illness (NCQA)",
              "Needs claims data (frailty and advanced-illness value sets) that is not in this extract",
              NOT_CHECKED)
    return found


def two_enucleations_14_days_apart(hits):
    dates = sorted(set(hits["DOS"]))
    if len(dates) >= 2 and (dates[-1] - dates[0]).days >= 14:
        return hits, f"Two enucleations {(dates[-1] - dates[0]).days} days apart: counts as bilateral"
    return hits.iloc[0:0], "Only one enucleation (or dates under 14 days apart): not an exclusion"


def left_and_right_mastectomy(hits):
    has_r = hits["ICD10"].isin(RIGHT_MASTECTOMY).any()
    has_l = hits["ICD10"].isin(LEFT_MASTECTOMY).any()
    if has_r and has_l:
        return hits, "Both a right (Z90.11) and a left (Z90.12) mastectomy: counts as bilateral"
    return hits.iloc[0:0], f"Only the {'right' if has_r else 'left'} side: not an exclusion"


def excluded(t, found, numerator_label):
    t.skip_numerator(numerator_label)
    return t.finish(EXCLUDED, found[0], found[1])


# ---------------------------------------------------------------- measures
def gsd(member, rows):
    """Glycemic Status Assessment: diabetics 18-75, most recent 2025 HbA1c < 8.0%."""
    t = Trace()
    if not (check_age(t, member, 18, 75) and check_diabetes(t, rows)):
        return None
    if (problem := check_continuous_enrollment(t, member, "GSD")):
        return not_enrolled(t, problem, "Most recent 2025 HbA1c or GMI below 8.0%")
    if (found := run_exclusions(t, member, rows)):
        return excluded(t, found, "Most recent 2025 HbA1c or GMI below 8.0%")

    all_a1c = rows[rows["CPT"].isin(A1C_TEST_CPT | set(A1C_CPT2))
                   | rows["LOINC"].isin(A1C_LOINC | GMI_LOINC) | rows["A1c"].notna()]
    in_year = in_window(all_a1c, MY_START, MY_END)
    older = all_a1c[all_a1c["DOS"] < MY_START]
    later = all_a1c[all_a1c["DOS"] > MY_END]

    def a1c_list(df):
        out = []
        for d, day in df.groupby("DOS"):
            vals = day["A1c"].dropna()
            shown = f"{vals.min():g}%" if len(vals) else "no value"
            kind = " GMI" if day["LOINC"].isin(GMI_LOINC).any() else ""
            out.append(f"{fmt(d)} ={kind} {shown} [{sources(day)}]")
        return "; ".join(out)

    ignored = "; ".join(x for x in [
        f"ignored before {MY}: {a1c_list(older)}" if len(older) else "",
        f"ignored after {MY}: {a1c_list(later)}" if len(later) else ""] if x)
    tests_data = (a1c_list(in_year) if len(in_year) else "None in 2025") + (f" ({ignored})" if ignored else "")
    if not t.add(NUMER, f"HbA1c or GMI during {MY} (CPT 83036, LOINC 4548-4, GMI LOINC 97506-0 or CPT II "
                 "result code)",
                 tests_data, PASS if len(in_year) else FAIL):
        if len(all_a1c[all_a1c["DOS"] <= MY_END]):
            last = all_a1c[all_a1c["DOS"] <= MY_END]["DOS"].max()
            return t.finish(OPEN, f"No HbA1c in {MY} (last test {fmt(last)})", last)
        return t.finish(OPEN, f"No HbA1c in {MY}")

    # NCQA: use the most recent test date; if several results that day, use the lowest.
    last_date = in_year["DOS"].max()
    day = in_year[in_year["DOS"] == last_date]
    values = day["A1c"].dropna().drop_duplicates().sort_values()   # lab row + CPT II row repeat it
    check = "Most recent 2025 HbA1c or GMI below 8.0% (lowest value if several that day)"
    if len(values):
        v = values.min()
        ok = v < 8.0
        low_rows = day[day["A1c"] == v]
        name = "GMI" if low_rows["LOINC"].isin(GMI_LOINC).all() else "HbA1c"
        t.add(NUMER, check, f"Most recent test {fmt(last_date)}: {', '.join(f'{x:g}%' for x in values)} "
              f"-> {v:g}% [source: {sources(day[day['A1c'].notna()])}]", PASS if ok else FAIL)
        if ok:
            return t.finish(CLOSED, f"Last {name} {v:g}% on {fmt(last_date)} (under 8%)", last_date,
                            value={"A1c": v})
        return t.finish(OPEN, f"Last {name} {v:g}% on {fmt(last_date)} (8% or higher)", last_date,
                        out_of_control=True, value={"A1c": v})
    # No numeric value -> fall back to the CPT Category II result code (spec row 17)
    cpt2 = sorted(set(day["CPT"]) & set(A1C_CPT2))
    if cpt2:
        code = next((c for c in cpt2 if c in A1C_CPT2_CONTROLLED), cpt2[0])
        ok = code in A1C_CPT2_CONTROLLED
        t.add(NUMER, check, f"Most recent test {fmt(last_date)} has no value; CPT II {code} = {A1C_CPT2[code]} "
              f"[source: {sources(day[day['CPT'] == code])}]", PASS if ok else FAIL)
        return t.finish(CLOSED if ok else OPEN,
                        f"Last HbA1c {A1C_CPT2[code]} on {fmt(last_date)} (code {code})", last_date,
                        out_of_control=not ok, value={"A1c band": code})
    # NCQA: a test with no result counts as not controlled
    t.add(NUMER, check, f"Most recent test {fmt(last_date)} has no result value and no CPT II code "
          f"(NCQA: counts as not controlled) [source: {sources(day)}]", FAIL)
    return t.finish(OPEN, f"HbA1c on {fmt(last_date)} has no result value", last_date,
                    value={"A1c": None, "no_result": True})


def cbp(member, rows):
    """Controlling High BP: hypertensives 18-85, most recent 2025 BP < 140/90."""
    t = Trace()
    if not check_age(t, member, 18, 85):
        return None
    second_dx = check_hypertension(t, rows)
    if second_dx is None:
        return None
    if (problem := check_continuous_enrollment(t, member, "CBP")):
        return not_enrolled(t, problem, "Most recent 2025 BP below 140/90")
    found = run_exclusions(t, member, rows, specific=[
        ("End-stage renal disease or dialysis (N18.5, N18.6, Z99.2, dialysis CPT/HCPCS) on/before 12/31/2025",
         "ESRD/dialysis", ESRD_DIALYSIS_ICD, None, MY_END, True),
        ("Kidney transplant (Z94.0) on/before 12/31/2025", "Kidney transplant",
         KIDNEY_TRANSPLANT_ICD, None, MY_END, True),
    ])
    if found:
        return excluded(t, found, "Most recent 2025 BP below 140/90")

    readings, notes = [], []   # one representative reading per date that has BOTH halves
    # NCQA: the reading must be in the MY and on or after the date of the SECOND hypertension diagnosis
    before = rows[(rows["DOS"] >= MY_START) & (rows["DOS"] < second_dx) & (rows["SBP"].notna() | rows["DBP"].notna())]
    if len(before):
        notes.append(f"ignored, before the 2nd diagnosis on {fmt(second_dx)}: "
                     f"{', '.join(sorted({fmt(d) for d in before['DOS']}))}")
    for dos, day in in_window(rows, max(MY_START, second_dx), MY_END).groupby("DOS"):
        sbp_vals, dbp_vals = day["SBP"].dropna(), day["DBP"].dropna()
        day_codes = set(day["CPT"])
        # NCQA: multiple readings on one date -> lowest systolic and lowest diastolic
        if len(sbp_vals):
            s_txt, s_ok = f"{sbp_vals.min():g}", sbp_vals.min() < 140
        elif day_codes & (SBP_CPT2_UNDER_140 | SBP_CPT2_140_PLUS):
            s_ok = bool(day_codes & SBP_CPT2_UNDER_140)
            s_txt = "<140" if s_ok else "140+"
        else:
            s_txt = None
        if len(dbp_vals):
            d_txt, d_ok = f"{dbp_vals.min():g}", dbp_vals.min() < 90
        elif day_codes & (DBP_CPT2_UNDER_90 | DBP_CPT2_90_PLUS):
            d_ok = bool(day_codes & DBP_CPT2_UNDER_90)
            d_txt = "<90" if d_ok else "90+"
        else:
            d_txt = None
        if s_txt and d_txt:
            detail = ""
            if len(sbp_vals) > 1 or len(dbp_vals) > 1:
                detail = (f" (systolic {', '.join(f'{x:g}' for x in sorted(sbp_vals))}; "
                          f"diastolic {', '.join(f'{x:g}' for x in sorted(dbp_vals))})")
            day_bp = day[day["SBP"].notna() | day["DBP"].notna() | day["CPT"].isin(
                SBP_CPT2_UNDER_140 | SBP_CPT2_140_PLUS | DBP_CPT2_UNDER_90 | DBP_CPT2_90_PLUS)]
            readings.append((dos, s_txt, d_txt, s_ok and d_ok, detail, sources(day_bp)))
        elif s_txt or d_txt:
            notes.append(f"{fmt(dos)} incomplete ({'systolic' if s_txt else 'diastolic'} only)")
    outside = rows[(rows["DOS"] > MY_END) & (rows["SBP"].notna() | rows["DBP"].notna())]
    if len(outside):
        notes.append(f"ignored after {MY}: {', '.join(sorted({fmt(d) for d in outside['DOS']}))}")

    listing = "; ".join(f"{fmt(d)} {s}/{dd} [{src}]" for d, s, dd, _, _, src in readings) or "None in 2025"
    if notes:
        listing += f" ({'; '.join(notes)})"
    if not t.add(NUMER, f"Complete BP reading (systolic + diastolic) during {MY}, on or after the 2nd "
                 f"diagnosis ({fmt(second_dx)})", listing, PASS if readings else FAIL):
        if len(before):
            return t.finish(OPEN, f"No complete BP reading on or after the 2nd hypertension diagnosis "
                                  f"({fmt(second_dx)})")
        return t.finish(OPEN, f"No complete BP reading in {MY}")

    dos, s_txt, d_txt, ok, detail, src = max(readings, key=lambda r: r[0])   # most recent date
    t.add(NUMER, "Most recent reading below 140/90 (lowest systolic and diastolic that day)",
          f"{fmt(dos)}: {s_txt}/{d_txt}{detail} [source: {src}]", PASS if ok else FAIL)
    def num(x):
        try:
            return float(x)
        except ValueError:
            return None
    bp = {"SBP": num(s_txt), "DBP": num(d_txt), "text": f"{s_txt}/{d_txt}"}
    if ok:
        return t.finish(CLOSED, f"Last BP {s_txt}/{d_txt} on {fmt(dos)} (under 140/90)", dos, value=bp)
    return t.finish(OPEN, f"Last BP {s_txt}/{d_txt} on {fmt(dos)}", dos, out_of_control=True, value=bp)


def eed(member, rows):
    """Eye Exam: diabetics 18-75, retinal exam in 2025, or a negative exam in 2024."""
    t = Trace()
    if not (check_age(t, member, 18, 75) and check_diabetes(t, rows)):
        return None
    if (problem := check_continuous_enrollment(t, member, "EED")):
        return not_enrolled(t, problem, "Retinal eye exam")
    found = run_exclusions(t, member, rows, specific=[
        ("Bilateral eye enucleation (two enucleations 14+ days apart) on/before 12/31/2025",
         "Bilateral eye enucleation", ENUCLEATION_CPT, None, MY_END, False, two_enucleations_14_days_apart),
    ])
    if found:
        return excluded(t, found, "Retinal eye exam")

    this_year = rows_with(rows, EYE_EXAM_CPT, MY_START, MY_END)
    if t.add(NUMER, f"Retinal eye exam during {MY} (92002, 2022F, 2023F, 92137, 92229, 3072F)",
             describe(this_year, EYE_EXAM_CPT), PASS if len(this_year) else FAIL):
        d = this_year["DOS"].max()
        return t.finish(CLOSED, f"Eye exam on {fmt(d)}", d)
    prior_neg = rows_with(rows, EYE_NEGATIVE_PRIOR_YEAR_CPT, date(MY - 1, 1, 1), date(MY - 1, 12, 31))
    prior_any = rows_with(rows, EYE_EXAM_CPT, date(MY - 1, 1, 1), date(MY - 1, 12, 31))
    data = describe(prior_neg, EYE_NEGATIVE_PRIOR_YEAR_CPT)
    if prior_neg.empty and len(prior_any):
        data = f"None negative; {MY - 1} exams found: {describe(prior_any, EYE_EXAM_CPT)}"
    if t.add(NUMER, f"OR exam without retinopathy (2023F) during {MY - 1}", data,
             PASS if len(prior_neg) else FAIL):
        d = prior_neg["DOS"].max()
        return t.finish(CLOSED, f"Negative eye exam (no retinopathy) on {fmt(d)}", d)
    any_exam = rows_with(rows, EYE_EXAM_CPT, end=MY_END)
    if len(any_exam):
        d = any_exam["DOS"].max()
        return t.finish(OPEN, f"No eye exam in {MY} (last {fmt(d)} does not qualify)", d)
    return t.finish(OPEN, "No eye exam on file")


def ked(member, rows):
    """Kidney Health Evaluation: diabetics 18-85, eGFR AND uACR in 2025."""
    t = Trace()
    if not (check_age(t, member, 18, 85) and check_diabetes(t, rows)):
        return None
    if (problem := check_continuous_enrollment(t, member, "KED")):
        return not_enrolled(t, problem, "eGFR and uACR")
    found = run_exclusions(t, member, rows, specific=[
        ("End-stage renal disease or dialysis (N18.5, N18.6, Z99.2, dialysis CPT/HCPCS) on/before 12/31/2025",
         "ESRD/dialysis", ESRD_DIALYSIS_ICD, None, MY_END, True),
    ])
    if found:
        return excluded(t, found, "eGFR and uACR")

    egfr = rows_with(rows, EGFR_CPT, MY_START, MY_END)
    uacr_rows = rows_with(rows, UACR_LOINC, MY_START, MY_END)
    uacr_dates = list(uacr_rows["DOS"])
    alb = sorted(rows_with(rows, URINE_ALBUMIN_CPT, MY_START, MY_END)["DOS"])
    cre = sorted(rows_with(rows, URINE_CREATININE_CPT, MY_START, MY_END)["DOS"])
    # Spec: albumin (82043) and creatinine (82570) must be 4 days or less apart
    pairs = [(a, c) for a in alb for c in cre if abs((a - c).days) <= 4]
    uacr_dates += [max(a, c) for a, c in pairs]

    has_egfr = t.add(NUMER, f"eGFR (CPT 80047) during {MY}", describe(egfr, EGFR_CPT),
                     PASS if len(egfr) else FAIL)
    parts = []
    if len(uacr_rows):
        parts.append(f"uACR LOINC 9318-7 on {', '.join(fmt(d) for d in sorted(uacr_rows['DOS']))} "
                     f"[{sources(uacr_rows)}]")
    if alb or cre:
        pair_rows = rows_with(rows, URINE_ALBUMIN_CPT | URINE_CREATININE_CPT, MY_START, MY_END)
        parts.append(f"urine albumin 82043: {', '.join(fmt(d) for d in alb) or 'none'}; "
                     f"urine creatinine 82570: {', '.join(fmt(d) for d in cre) or 'none'} "
                     f"[{sources(pair_rows)}]")
        if alb and cre:
            gap = min(abs((a - c).days) for a in alb for c in cre)
            parts.append(f"closest pair {gap} day(s) apart ({'within' if gap <= 4 else 'over'} the 4-day limit)")
    has_uacr = t.add(NUMER, f"uACR during {MY} (LOINC 9318-7, or 82043 + 82570 no more than 4 days apart)",
                     "; ".join(parts) or "None found", PASS if uacr_dates else FAIL)

    if has_egfr and has_uacr:
        d = max(egfr["DOS"].max(), max(uacr_dates))
        return t.finish(CLOSED, f"eGFR {fmt(egfr['DOS'].max())} and uACR {fmt(max(uacr_dates))}", d)
    if has_egfr:
        if alb and cre:
            gap = min(abs((a - c).days) for a in alb for c in cre)
            return t.finish(OPEN, f"eGFR done; urine albumin and creatinine are {gap} days apart (max 4)",
                            egfr["DOS"].max())
        if alb or cre:
            missing = "creatinine" if alb else "albumin"
            return t.finish(OPEN, f"eGFR done; urine {missing} missing for uACR", egfr["DOS"].max())
        return t.finish(OPEN, f"eGFR on {fmt(egfr['DOS'].max())} but no uACR in {MY}", egfr["DOS"].max())
    if has_uacr:
        return t.finish(OPEN, f"uACR on {fmt(max(uacr_dates))} but no eGFR in {MY}", max(uacr_dates))
    return t.finish(OPEN, f"No eGFR or uACR in {MY}")


def bcs_group(age):
    for name, lo, hi in BCS_REPORTING_GROUPS:
        if lo <= age <= hi:
            return name
    return ""


def bcs(member, rows):
    """Breast Cancer Screening (NCQA MY2025): women 42-74, mammogram 10/1/2023 - 12/31/2025."""
    t = Trace()
    lo, hi = BCS_AGE_RANGE
    if not (check_female(t, member) and check_age(t, member, lo, hi, groups=BCS_REPORTING_GROUPS)):
        return None
    if (problem := check_continuous_enrollment(t, member, "BCS-E")):
        return not_enrolled(t, problem, "Mammogram in look-back")
    found = run_exclusions(t, member, rows, specific=[
        ("Bilateral mastectomy (Z90.13, 0HTV0ZZ, SNOMED 22418005) on/before 12/31/2025",
         "History of bilateral mastectomy", BILATERAL_MASTECTOMY, None, MY_END, True),
        ("Right AND left unilateral mastectomy (Z90.11 + Z90.12) on/before 12/31/2025",
         "Right and left mastectomy", RIGHT_MASTECTOMY | LEFT_MASTECTOMY, None, MY_END, False,
         left_and_right_mastectomy),
    ])
    if found:
        return excluded(t, found, "Mammogram in look-back")

    hits = rows_with(rows, MAMMOGRAM_CPT, BCS_LOOKBACK_START, MY_END)
    older = rows_with(rows, MAMMOGRAM_CPT, end=BCS_LOOKBACK_START - timedelta(days=1))
    data = describe(hits, MAMMOGRAM_CPT)
    if hits.empty and len(older):
        data = f"None in window; earlier mammogram {describe(older, MAMMOGRAM_CPT)} is before {fmt(BCS_LOOKBACK_START)}"
    if t.add(NUMER, f"Mammogram (77061, 77065-77067) {fmt(BCS_LOOKBACK_START)} to {fmt(MY_END)}", data,
             PASS if len(hits) else FAIL):
        d = hits["DOS"].max()
        return t.finish(CLOSED, f"Mammogram on {fmt(d)}", d)
    if len(older):
        d = older["DOS"].max()
        return t.finish(OPEN, f"Last mammogram {fmt(d)} is before the {fmt(BCS_LOOKBACK_START)} lookback start", d)
    return t.finish(OPEN, "No mammogram on file")


def col(member, rows):
    """Colorectal Cancer Screening: ages 45-75, any test within its own lookback."""
    t = Trace()
    if not check_age(t, member, 45, 75):
        return None
    if (problem := check_continuous_enrollment(t, member, "COL-E")):
        return not_enrolled(t, problem, "Colorectal screening within its look-back")
    found = run_exclusions(t, member, rows, specific=[
        ("Colorectal cancer (C18-C20, Z85.038, Z85.048) on/before 12/31/2025",
         "Colorectal cancer on record", COLORECTAL_CANCER_PREFIX, None, MY_END, True),
        ("Total colectomy (SNOMED 119771000119101) on/before 12/31/2025",
         "Total colectomy on record", TOTAL_COLECTOMY, None, MY_END, True),
    ])
    if found:
        return excluded(t, found, "Colorectal screening within its look-back")

    tests = [  # (name, codes, earliest qualifying year) - spec row 10
        ("FOBT", FOBT_CPT, MY, "82270"),                                  # 1 year: must be in the MY
        ("Cologuard (sDNA-FIT)", COLOGUARD, MY - 2, "81528"),             # 3 years
        ("Flexible sigmoidoscopy", SIGMOIDOSCOPY, MY - 4, "45330"),       # 5 years
        ("CT colonography", CT_COLONOGRAPHY, MY - 4, "74261"),            # 5 years
        ("Colonoscopy", COLONOSCOPY, MY - 9, "44388/45378"),              # 10 years
    ]
    found_tests, stale = [], []
    for i, (name, code_set, first_year, code_label) in enumerate(tests):
        hits = rows_with(rows, code_set, date(first_year, 1, 1), MY_END)
        old = rows_with(rows, code_set, end=date(first_year - 1, 12, 31))
        window = f"in {MY}" if first_year == MY else f"{first_year}-{MY}"
        data = describe(hits, code_set)
        if hits.empty and len(old):
            data = f"None in window; older test {describe(old, code_set)} is too old"
        prefix = "" if i == 0 else "OR "
        if t.add(NUMER, f"{prefix}{name} ({code_label}) {window}", data, PASS if len(hits) else FAIL):
            found_tests.append((hits["DOS"].max(), name))
        if len(old):
            stale.append((old["DOS"].max(), name, first_year))
    if found_tests:
        d, name = max(found_tests)
        return t.finish(CLOSED, f"{name} on {fmt(d)}", d)
    if stale:
        d, name, first_year = max(stale)
        window = f"in {MY}" if first_year == MY else f"since {first_year}"
        return t.finish(OPEN, f"Last screening {name} on {fmt(d)} is too old (needs one {window})", d)
    return t.finish(OPEN, "No colorectal cancer screening on file")


def ccs(member, rows):
    """Cervical Cancer Screening: women 21-64; Pap within 3 yrs, or HPV within 5 yrs at age 30+."""
    t = Trace()
    if not (check_female(t, member) and check_age(t, member, 21, 64)):
        return None
    if (problem := check_continuous_enrollment(t, member, "CCS-E")):
        return not_enrolled(t, problem, "Pap or HPV test within its look-back")
    found = run_exclusions(t, member, rows, frailty_applies=False, specific=[
        ("Hysterectomy with no residual cervix or cervical agenesis (51925, 57530, Z90.710, Q51.5) "
         "on/before 12/31/2025",
         "Hysterectomy with no residual cervix or cervical agenesis", HYSTERECTOMY, None, MY_END, True),
    ])
    if found:
        return excluded(t, found, "Pap or HPV test within its look-back")

    dob = member["DOB"]
    pap = rows_with(rows, CERVICAL_CYTOLOGY_CPT, end=MY_END)
    pap_adult = at_least_age(pap, dob, 21)                              # NCQA: age 21+ at test
    pap_ok = pap_adult[pap_adult["DOS"] >= date(MY - 2, 1, 1)]
    pap_young = in_window(pap, date(MY - 2, 1, 1)).loc[lambda d: ~d.index.isin(pap_adult.index)]
    data = describe(pap_ok, CERVICAL_CYTOLOGY_CPT)
    if pap_ok.empty and len(pap_young):
        last = pap_young["DOS"].max()
        data = (f"Pap on {fmt(last)} does not count: member was {age_on(dob, last)} on that date "
                "(must be 21+)")
    elif pap_ok.empty and len(pap):
        data = f"None in window; older Pap {describe(pap, CERVICAL_CYTOLOGY_CPT)} is before {MY - 2}"
    t.add(NUMER, f"Cervical cytology / Pap (88141) {MY - 2}-{MY}, at age 21+", data,
          PASS if len(pap_ok) else FAIL)

    hpv = rows_with(rows, HPV_TEST_CPT, end=MY_END)
    hpv_age_ok = at_least_age(hpv, dob, 30)                             # NCQA: age 30+ at test
    hpv_ok = in_window(hpv_age_ok, date(MY - 4, 1, 1)) if member["Age"] >= 30 else hpv.iloc[0:0]
    if len(hpv_ok):
        data = describe(hpv_ok, HPV_TEST_CPT)
    elif len(hpv):
        last = hpv["DOS"].max()
        age_then = age_on(dob, last)
        why = (f"member was {age_then} on that date (must be 30+)" if age_then < 30
               else f"before {MY - 4}")
        data = f"HPV test on {fmt(last)} does not count: {why}"
    else:
        data = "None found"
    t.add(NUMER, f"OR HPV test (87624) {MY - 4}-{MY}, at age 30+", data, PASS if len(hpv_ok) else FAIL)

    if len(pap_ok) or len(hpv_ok):
        cands = [(d, "Cervical cytology (Pap)") for d in pap_ok["DOS"]] + \
                [(d, "HPV test") for d in hpv_ok["DOS"]]
        d, name = max(cands)
        return t.finish(CLOSED, f"{name} on {fmt(d)}", d)

    parts = []
    if len(pap_young):
        parts.append(f"Pap {fmt(pap_young['DOS'].max())} was before age 21")
    elif len(pap):
        parts.append(f"last Pap {fmt(pap['DOS'].max())} is older than 3 years")
    if len(hpv):
        last_hpv = hpv["DOS"].max()
        if age_on(dob, last_hpv) < 30:
            parts.append(f"HPV test {fmt(last_hpv)} was before age 30")
        else:
            parts.append(f"HPV test {fmt(last_hpv)} is older than 5 years")
    if parts:
        reason = "; ".join(parts)
        last = max(list(pap["DOS"]) + list(hpv["DOS"]))
        return t.finish(OPEN, reason[0].upper() + reason[1:], last)
    return t.finish(OPEN, "No cervical cancer screening on file")


MEASURE_FUNCTIONS = {"GSD": gsd, "CBP": cbp, "EED": eed, "KED": ked,
                     "BCS-E": bcs, "COL-E": col, "CCS-E": ccs}

RESULT_COLUMNS = ["MemberKey", "Name", "Age", "Gender", "Measure", "Measure name", "Status",
                  "Reason", "Evidence date", "Reporting group", "Out of control", "Result value", "Steps"]


def evaluate(members, clinical):
    """Run every measure for every member. Returns one row per (member, eligible measure).

    The 'Steps' column holds the audit trail (a list of checks) for 'Explain this result'.
    """
    by_member = {k: g for k, g in clinical.groupby("MemberKey")}
    empty = clinical.iloc[0:0]
    out = []
    for _, m in members.iterrows():
        rows = by_member.get(m["MemberKey"], empty)
        for code, fn in MEASURE_FUNCTIONS.items():
            r = fn(m, rows)
            if r is None:
                continue
            out.append({"MemberKey": m["MemberKey"], "Name": m["Name"], "Age": m["Age"],
                        "Gender": m["Gender"], "Measure": code, "Measure name": MEASURES[code],
                        "Reporting group": bcs_group(m["Age"]) if code == "BCS-E" else "", **r})
    return pd.DataFrame(out, columns=RESULT_COLUMNS)


def rate_row(r):
    closed, open_ = (r["Status"] == CLOSED).sum(), (r["Status"] == OPEN).sum()
    denom = closed + open_
    return {"Eligible": int(denom), "Closed": int(closed), "Open gaps": int(open_),
            "Excluded": int((r["Status"] == EXCLUDED).sum()),
            "Not enrolled": int((r["Status"] == NOT_ENROLLED).sum()),
            "Rate": closed / denom if denom else None}


def compliance_summary(results):
    """Rate = Closed / (Closed + Open). Excluded members and members who fail continuous enrollment
    are outside the denominator (HEDIS convention)."""
    return pd.DataFrame([{"Measure": code, "Measure name": name, **rate_row(results[results["Measure"] == code])}
                         for code, name in MEASURES.items()])


def bcs_reporting_groups(results):
    """NCQA MY2025 BCS-E reporting: ages 42-51, 52-74 and total."""
    bcs_rows = results[results["Measure"] == "BCS-E"]
    rows = [{"Age group": name, **rate_row(bcs_rows[bcs_rows["Reporting group"] == name])}
            for name, _, _ in BCS_REPORTING_GROUPS]
    rows.append({"Age group": "Total (42-74)", **rate_row(bcs_rows)})
    return pd.DataFrame(rows)
