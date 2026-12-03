"""
measures.py - the HEDIS measure rules (measurement year 2025).

For every member and every measure this answers three questions:
  1. Is the member in the DENOMINATOR (eligible)?      -> if not, no row is produced
  2. Is the member EXCLUDED (hospice, palliative, ...)? -> status "Excluded"
  3. Is the NUMERATOR met?                              -> status "Closed" or "Open gap"
and it writes a plain-English reason for the result.

Codes come from the CDI HEDIS Technical Specifications 2025 ("Technical Data
Mapping" sheet). Where the spec is silent, NCQA HEDIS MY2025 conventions are
used; each such choice is marked "NCQA:" in a comment. Codes are compared
without periods (data_cleaning.py strips them), e.g. Z90.13 -> Z9013.
"""

from datetime import date

import pandas as pd

from data_cleaning import MEASUREMENT_YEAR, age_on

MY_START = date(MEASUREMENT_YEAR, 1, 1)
MY_END = date(MEASUREMENT_YEAR, 12, 31)

OPEN, CLOSED, EXCLUDED = "Open gap", "Closed", "Excluded"

# ---------------------------------------------------------------- code sets
HOSPICE_CPT = {"99377"}
PALLIATIVE_ICD = {"Z515"}

DIABETES_ICD_PREFIX = ("E10", "E11", "E13")         # NCQA: diabetes dx in MY or prior year
HYPERTENSION_ICD = {"I10"}                          # NCQA: HTN dx by June 30 of MY

A1C_TEST_CPT = {"83036"}
A1C_LOINC = {"4548-4"}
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

MAMMOGRAM_CPT = {"77061", "77065", "77066", "77067"}   # spec: 77061; NCQA: 77065-77067 also count
BILATERAL_MASTECTOMY = {"Z9013", "0HTV0ZZ", "22418005"}

FOBT_CPT = {"82270"}
COLOGUARD = {"81528", "708699002"}
SIGMOIDOSCOPY = {"45330", "841000119107"}
CT_COLONOGRAPHY = {"74261"}
COLONOSCOPY = {"44388", "45378", "851000119109"}       # spec: 44388; NCQA: 45378 also counts
COLORECTAL_CANCER_PREFIX = ("C18", "C19", "C20", "Z85038", "Z85048")
TOTAL_COLECTOMY = {"119771000119101"}

CERVICAL_CYTOLOGY_CPT = {"88141"}
HPV_TEST_CPT = {"87624"}
HYSTERECTOMY = {"51925", "57530", "Z90710", "Z90712"}

MEASURES = {
    "GSD": "Glycemic Status <8% (Diabetes)",
    "CBP": "Controlling High Blood Pressure",
    "EED": "Eye Exam for Patients With Diabetes",
    "KED": "Kidney Health Evaluation (Diabetes)",
    "BCS-E": "Breast Cancer Screening",
    "COL-E": "Colorectal Cancer Screening",
    "CCS-E": "Cervical Cancer Screening",
}


# ---------------------------------------------------------------- helpers
def fmt(d):
    return d.isoformat() if d else ""


def codes(rows):
    """Every code on the rows, from any code column, as one set."""
    out = set()
    for col in ("CPT", "ICD10", "SNOMED", "LOINC"):
        out |= set(rows[col]) - {""}
    return out


def rows_with(rows, code_set, start=None, end=None):
    """Rows carrying any code in code_set (any code column), optionally within [start, end]."""
    mask = (rows["CPT"].isin(code_set) | rows["ICD10"].isin(code_set)
            | rows["SNOMED"].isin(code_set) | rows["LOINC"].isin(code_set))
    if start:
        mask &= rows["DOS"] >= start
    if end:
        mask &= rows["DOS"] <= end
    return rows[mask]


def icd_prefix_rows(rows, prefixes, start=None, end=None):
    mask = rows["ICD10"].str.startswith(prefixes)
    if start:
        mask &= rows["DOS"] >= start
    if end:
        mask &= rows["DOS"] <= end
    return rows[mask]


def at_least_age(rows, dob, min_age):
    """Keep rows where the member was at least min_age on the date of service."""
    if rows.empty:
        return rows
    return rows[[age_on(dob, d) >= min_age for d in rows["DOS"]]]


def result(status, reason, evidence_date=None):
    return {"Status": status, "Reason": reason, "Evidence date": evidence_date}


def universal_exclusion(rows):
    """Hospice (CPT 99377) or palliative care (Z51.5) during the measurement year."""
    h = rows_with(rows, HOSPICE_CPT, MY_START, MY_END)
    if len(h):
        return f"Hospice services on {fmt(h['DOS'].max())}"
    p = rows_with(rows, PALLIATIVE_ICD, MY_START, MY_END)
    if len(p):
        return f"Palliative care on {fmt(p['DOS'].max())}"
    return None


def is_diabetic(rows):
    return len(icd_prefix_rows(rows, DIABETES_ICD_PREFIX, date(MEASUREMENT_YEAR - 1, 1, 1), MY_END)) > 0


def is_hypertensive(rows):
    return len(rows_with(rows, HYPERTENSION_ICD, date(MEASUREMENT_YEAR - 1, 1, 1),
                         date(MEASUREMENT_YEAR, 6, 30))) > 0


# ---------------------------------------------------------------- measures
def gsd(member, rows):
    """Glycemic Status Assessment: diabetics 18-75, most recent 2025 HbA1c < 8.0%."""
    if pd.isna(member["Age"]) or not (18 <= member["Age"] <= 75) or not is_diabetic(rows):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)

    all_a1c = rows[rows["CPT"].isin(A1C_TEST_CPT | set(A1C_CPT2)) | rows["LOINC"].isin(A1C_LOINC)
                   | rows["A1c"].notna()]
    in_year = all_a1c[(all_a1c["DOS"] >= MY_START) & (all_a1c["DOS"] <= MY_END)]
    if in_year.empty:
        if len(all_a1c):
            last = all_a1c["DOS"].max()
            return result(OPEN, f"No HbA1c in {MEASUREMENT_YEAR} (last test {fmt(last)})", last)
        return result(OPEN, f"No HbA1c in {MEASUREMENT_YEAR}")

    # NCQA: use the most recent test date; if several results that day, use the lowest.
    last_date = in_year["DOS"].max()
    day = in_year[in_year["DOS"] == last_date]
    values = day["A1c"].dropna()
    if len(values):
        v = values.min()
        if v < 8.0:
            return result(CLOSED, f"Last HbA1c {v:g}% on {fmt(last_date)} (under 8%)", last_date)
        return result(OPEN, f"Last HbA1c {v:g}% on {fmt(last_date)} (8% or higher)", last_date)
    # No numeric value -> fall back to the CPT Category II result code (spec row 17)
    cpt2 = set(day["CPT"]) & set(A1C_CPT2)
    if cpt2 & A1C_CPT2_CONTROLLED:
        code = sorted(cpt2 & A1C_CPT2_CONTROLLED)[0]
        return result(CLOSED, f"Last HbA1c {A1C_CPT2[code]} on {fmt(last_date)} (code {code})", last_date)
    if cpt2:
        code = sorted(cpt2)[0]
        return result(OPEN, f"Last HbA1c {A1C_CPT2[code]} on {fmt(last_date)} (code {code})", last_date)
    # NCQA: a test with no result counts as not controlled
    return result(OPEN, f"HbA1c on {fmt(last_date)} has no result value", last_date)


def cbp(member, rows):
    """Controlling High BP: hypertensives 18-85, most recent 2025 BP < 140/90."""
    if pd.isna(member["Age"]) or not (18 <= member["Age"] <= 85) or not is_hypertensive(rows):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)

    yr = rows[(rows["DOS"] >= MY_START) & (rows["DOS"] <= MY_END)]
    readings = []   # one representative reading per date that has BOTH halves
    for dos, day in yr.groupby("DOS"):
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
            readings.append((dos, s_txt, d_txt, s_ok and d_ok))

    if not readings:
        return result(OPEN, f"No complete BP reading in {MEASUREMENT_YEAR}")
    dos, s_txt, d_txt, ok = max(readings, key=lambda r: r[0])   # most recent date
    if ok:
        return result(CLOSED, f"Last BP {s_txt}/{d_txt} on {fmt(dos)} (under 140/90)", dos)
    return result(OPEN, f"Last BP {s_txt}/{d_txt} on {fmt(dos)}", dos)


def eed(member, rows):
    """Eye Exam: diabetics 18-75, retinal exam in 2025, or a negative exam in 2024."""
    if pd.isna(member["Age"]) or not (18 <= member["Age"] <= 75) or not is_diabetic(rows):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)

    this_year = rows_with(rows, EYE_EXAM_CPT, MY_START, MY_END)
    if len(this_year):
        d = this_year["DOS"].max()
        return result(CLOSED, f"Eye exam on {fmt(d)}", d)
    prior_neg = rows_with(rows, EYE_NEGATIVE_PRIOR_YEAR_CPT, date(MEASUREMENT_YEAR - 1, 1, 1),
                          date(MEASUREMENT_YEAR - 1, 12, 31))
    if len(prior_neg):
        d = prior_neg["DOS"].max()
        return result(CLOSED, f"Negative eye exam (no retinopathy) on {fmt(d)}", d)
    any_exam = rows_with(rows, EYE_EXAM_CPT, end=MY_END)
    if len(any_exam):
        d = any_exam["DOS"].max()
        return result(OPEN, f"No eye exam in {MEASUREMENT_YEAR} (last {fmt(d)} does not qualify)", d)
    return result(OPEN, "No eye exam on file")


def ked(member, rows):
    """Kidney Health Evaluation: diabetics 18-85, eGFR AND uACR in 2025."""
    if pd.isna(member["Age"]) or not (18 <= member["Age"] <= 85) or not is_diabetic(rows):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)

    egfr = rows_with(rows, EGFR_CPT, MY_START, MY_END)
    uacr_dates = list(rows_with(rows, UACR_LOINC, MY_START, MY_END)["DOS"])
    alb = sorted(rows_with(rows, URINE_ALBUMIN_CPT, MY_START, MY_END)["DOS"])
    cre = sorted(rows_with(rows, URINE_CREATININE_CPT, MY_START, MY_END)["DOS"])
    # Spec: albumin (82043) and creatinine (82570) must be 4 days or less apart
    pairs = [(a, c) for a in alb for c in cre if abs((a - c).days) <= 4]
    uacr_dates += [max(a, c) for a, c in pairs]

    has_egfr, has_uacr = len(egfr) > 0, len(uacr_dates) > 0
    if has_egfr and has_uacr:
        d = max(egfr["DOS"].max(), max(uacr_dates))
        return result(CLOSED, f"eGFR {fmt(egfr['DOS'].max())} and uACR {fmt(max(uacr_dates))}", d)
    if has_egfr:
        if alb and cre:
            gap = min(abs((a - c).days) for a in alb for c in cre)
            return result(OPEN, f"eGFR done; urine albumin and creatinine are {gap} days apart (max 4)",
                          egfr["DOS"].max())
        if alb or cre:
            missing = "creatinine" if alb else "albumin"
            return result(OPEN, f"eGFR done; urine {missing} missing for uACR", egfr["DOS"].max())
        return result(OPEN, f"eGFR on {fmt(egfr['DOS'].max())} but no uACR in {MEASUREMENT_YEAR}",
                      egfr["DOS"].max())
    if has_uacr:
        return result(OPEN, f"uACR on {fmt(max(uacr_dates))} but no eGFR in {MEASUREMENT_YEAR}",
                      max(uacr_dates))
    return result(OPEN, f"No eGFR or uACR in {MEASUREMENT_YEAR}")


def bcs(member, rows):
    """Breast Cancer Screening: women 40-74, mammogram 10/1/2023 - 12/31/2025."""
    if member["Gender"] != "F" or pd.isna(member["Age"]) or not (40 <= member["Age"] <= 74):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)
    mast = rows_with(rows, BILATERAL_MASTECTOMY, end=MY_END)
    if len(mast):
        return result(EXCLUDED, f"History of bilateral mastectomy ({fmt(mast['DOS'].min())})")

    start = date(MEASUREMENT_YEAR - 2, 10, 1)
    hits = rows_with(rows, MAMMOGRAM_CPT, start, MY_END)
    if len(hits):
        d = hits["DOS"].max()
        return result(CLOSED, f"Mammogram on {fmt(d)}", d)
    older = rows_with(rows, MAMMOGRAM_CPT, end=MY_END)
    if len(older):
        d = older["DOS"].max()
        return result(OPEN, f"Last mammogram {fmt(d)} is before the {fmt(start)} lookback start", d)
    return result(OPEN, "No mammogram on file")


def col(member, rows):
    """Colorectal Cancer Screening: ages 45-75, any test within its own lookback."""
    if pd.isna(member["Age"]) or not (45 <= member["Age"] <= 75):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)
    crc = pd.concat([icd_prefix_rows(rows, COLORECTAL_CANCER_PREFIX, end=MY_END),
                     rows_with(rows, TOTAL_COLECTOMY, end=MY_END)])
    if len(crc):
        return result(EXCLUDED, f"Colorectal cancer or total colectomy on record ({fmt(crc['DOS'].min())})")

    y = MEASUREMENT_YEAR
    tests = [  # (name, codes, earliest qualifying year) - spec row 10
        ("FOBT", FOBT_CPT, y),                    # 1 year: must be in the MY
        ("Cologuard (sDNA-FIT)", COLOGUARD, y - 2),   # 3 years
        ("Flexible sigmoidoscopy", SIGMOIDOSCOPY, y - 4),  # 5 years
        ("CT colonography", CT_COLONOGRAPHY, y - 4),       # 5 years
        ("Colonoscopy", COLONOSCOPY, y - 9),               # 10 years
    ]
    found = []
    for name, code_set, first_year in tests:
        hits = rows_with(rows, code_set, date(first_year, 1, 1), MY_END)
        if len(hits):
            found.append((hits["DOS"].max(), name))
    if found:
        d, name = max(found)
        return result(CLOSED, f"{name} on {fmt(d)}", d)

    stale = []
    for name, code_set, first_year in tests:
        hits = rows_with(rows, code_set, end=MY_END)
        if len(hits):
            stale.append((hits["DOS"].max(), name, first_year))
    if stale:
        d, name, first_year = max(stale)
        window = f"in {y}" if first_year == y else f"since {first_year}"
        return result(OPEN, f"Last screening {name} on {fmt(d)} is too old (needs one {window})", d)
    return result(OPEN, "No colorectal cancer screening on file")


def ccs(member, rows):
    """Cervical Cancer Screening: women 21-64; Pap within 3 yrs, or HPV within 5 yrs at age 30+."""
    if member["Gender"] != "F" or pd.isna(member["Age"]) or not (21 <= member["Age"] <= 64):
        return None
    if (ex := universal_exclusion(rows)):
        return result(EXCLUDED, ex)
    hyst = rows_with(rows, HYSTERECTOMY, end=MY_END)
    if len(hyst):
        return result(EXCLUDED, f"Hysterectomy with no residual cervix ({fmt(hyst['DOS'].min())})")

    y = MEASUREMENT_YEAR
    pap = rows_with(rows, CERVICAL_CYTOLOGY_CPT, end=MY_END)
    pap = at_least_age(pap, member["DOB"], 21)                     # NCQA: age 21+ at test
    pap_ok = pap[pap["DOS"] >= date(y - 2, 1, 1)]
    hpv = rows_with(rows, HPV_TEST_CPT, end=MY_END)
    hpv_age_ok = at_least_age(hpv, member["DOB"], 30)              # NCQA: age 30+ at test
    hpv_ok = hpv_age_ok[hpv_age_ok["DOS"] >= date(y - 4, 1, 1)] if member["Age"] >= 30 else hpv.iloc[0:0]

    if len(pap_ok) or len(hpv_ok):
        cands = [(d, "Cervical cytology (Pap)") for d in pap_ok["DOS"]] + \
                [(d, "HPV test") for d in hpv_ok["DOS"]]
        d, name = max(cands)
        return result(CLOSED, f"{name} on {fmt(d)}", d)

    parts = []
    if len(pap):
        parts.append(f"last Pap {fmt(pap['DOS'].max())} is older than 3 years")
    if len(hpv):
        last_hpv = hpv["DOS"].max()
        if age_on(member["DOB"], last_hpv) < 30:
            parts.append(f"HPV test {fmt(last_hpv)} was before age 30")
        else:
            parts.append(f"HPV test {fmt(last_hpv)} is older than 5 years")
    if parts:
        reason = "; ".join(parts)
        last = max(list(pap["DOS"]) + list(hpv["DOS"]))
        return result(OPEN, reason[0].upper() + reason[1:], last)
    return result(OPEN, "No cervical cancer screening on file")


MEASURE_FUNCTIONS = {"GSD": gsd, "CBP": cbp, "EED": eed, "KED": ked,
                     "BCS-E": bcs, "COL-E": col, "CCS-E": ccs}


def evaluate(members, clinical):
    """Run every measure for every member. Returns one row per (member, eligible measure)."""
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
                        "Gender": m["Gender"], "Measure": code, "Measure name": MEASURES[code], **r})
    return pd.DataFrame(out, columns=["MemberKey", "Name", "Age", "Gender", "Measure", "Measure name",
                                      "Status", "Reason", "Evidence date"])


def compliance_summary(results):
    """Rate = Closed / (Closed + Open). Excluded members leave the denominator (HEDIS convention)."""
    rows = []
    for code, name in MEASURES.items():
        r = results[results["Measure"] == code]
        closed, open_ = (r["Status"] == CLOSED).sum(), (r["Status"] == OPEN).sum()
        denom = closed + open_
        rows.append({"Measure": code, "Measure name": name, "Eligible": denom, "Closed": closed,
                     "Open gaps": open_, "Excluded": (r["Status"] == EXCLUDED).sum(),
                     "Rate": closed / denom if denom else None})
    return pd.DataFrame(rows)
