https://hedis-care-gap-finder-8dgu4mecwsf7qbggziricw.streamlit.app/

# HEDIS Care Gap Dashboard

A Streamlit dashboard that scores members against seven HEDIS quality measures for
**measurement year (MY) 2025**, lists every open care gap with a plain-English reason,
and exports an outreach list. Built on synthetic data shaped exactly like the
**CDI HEDIS Technical Specifications 2025** inbound clinical extract.

> All data is synthetic. No real patients, no AI, no external API calls.

![Care gaps view](screenshots/1_care_gaps.png)

---

## 1. The business problem

Health plans are paid and ranked (Medicare Stars, Medicaid quality withholds, NCQA
accreditation) partly on HEDIS scores. A large share of gaps aren't missing care at all.
They're care that happened but whose **evidence never reached the plan**, or arrived
in an unusable form: an A1c ordered but no result filed, a systolic BP with no diastolic,
a screening coded the wrong way.

Quality teams need to answer three questions quickly:

1. **Where do we stand?** Compliance rate per measure.
2. **Who has an open gap, and why?** The "why" decides the action. *"No HbA1c in 2025"*
   means schedule a lab. *"Last BP 148/92 on 2025-06-03"* means book a follow-up BP visit.
   *"Urine albumin and creatinine 7 days apart"* means re-order one test.
3. **Who do we call?** A list grouped by PCP that care coordinators can work from.

This dashboard answers all three from the raw EHR extract, and shows its work: every
data-quality fix is logged, and every result can be traced back to source rows.

## 2. How it works

```
generate_data.py ──► data/members.csv            (roster: who we're responsible for)
                 └─► data/clinical_extract.csv   (EHR rows, 28-column CDI layout)
                              │
                              ▼
                     data_cleaning.py   standardise dates & codes, drop duplicates,
                              │         reject impossible values, compute age; log everything
                              ▼
                       measures.py      denominator → exclusions → numerator → reason
                              │
                              ▼
                          app.py        Streamlit dashboard (tiles, gap table, member
                                        detail, data-quality log, CSV download)
```

### Files

| File | What it does, in plain English |
|---|---|
| `generate_data.py` | Creates the fake data, deliberately messy. Includes 4 hand-built "check" members. Fixed seed, so it produces the same files every run. |
| `data/members.csv` | The member roster: ID, name, date of birth, gender. |
| `data/clinical_extract.csv` | One row per clinical service, using the 28 columns from the spec's "Inbound Extract" sheet. |
| `data_cleaning.py` | Reads both files, fixes what can be fixed, sets aside what can't, and records every issue in a data-quality log. |
| `measures.py` | The HEDIS rules. One function per measure returns *Open gap / Closed / Excluded*, a reason, an evidence date, and an **audit trail**: every check made, with the data found and Pass/Fail. |
| `app.py` | The Streamlit dashboard. |
| `test_measures.py` | Checks the rules against the 8 hand-worked members (see section 5). `--explain` prints the step-by-step explanation for 3 members per measure. |
| `requirements.txt` | Python packages for Streamlit Community Cloud to install. |
| `screenshots/` | Images used in this README. |

### Dashboard features

- **Clickable compliance tiles:** rate per measure. Click the 🔴 open, 🟢 closed or ⚪ excluded count under any tile to drill into that list of members.
- **Drill-down:** choose a measure and a status (Open gap, Closed, Excluded, All), plus name or ID search. Excluded members show the **exclusion reason and evidence date**. Long reasons are shown in full.
- **BCS-E reporting groups:** when BCS-E is selected, rates for NCQA's **42–51, 52–74 and total** groups.
- **Explain this result:** click any row to see a step-by-step checklist of how the result was decided: each denominator check (enrollment, age, sex, diagnosis), each exclusion check and the numerator evidence, with the actual codes, values, dates and source row IDs, and ✅ Pass / ❌ Fail for each step. A "Source rows" panel lists every raw row for the member.
- **Download outreach list:** CSV of open gaps for the selected measure (and search), sorted by PCP.
- **Member detail:** demographics, status on every measure (click a row to explain it), every clinical row on file (with a flag for rows inside 2025), and that member's data-quality notes.
- **Data quality:** counts and a full log of every cleaning action.
- **Measure rules:** a quick reference table inside the app.

![Explain this result](screenshots/4_explain_this_result.png)

### How "Explain this result" stays trustworthy

The explanation isn't written separately from the logic. Each measure function records every check
*as it makes the decision* (a `Trace` in `measures.py`), and the dashboard displays that record.
The explanation and the result therefore can't disagree, and a test (`test_explanation_steps_match_result`)
confirms it for every member: Closed means a numerator step passed, Open means one failed, and
Excluded means an exclusion step failed and the numerator was skipped.

| Outcome | Meaning |
|---|---|
| ✅ Pass | The step lets the member count, or the requirement is met |
| ❌ Fail | Stops here: not eligible, excluded, or requirement not met |
| ⏭️ Not evaluated | Skipped because an earlier step already decided the result (e.g. excluded) |
| ⚠️ Not checked | NCQA has this check, but the extract doesn't carry the data (shown, never silently skipped) |

## 3. Data structure

Two files linked by **`MemberKey`**.

**Why a separate roster?** The clinical extract only contains members who *had* a service.
A member with no data at all never appears in it, yet they're usually the biggest gap.
The roster (in real life, the plan's enrollment file) is the source of truth for who
should be measured.

### `members.csv` (one row per member)

| Column | Example | Notes |
|---|---|---|
| MemberKey | 99900000001 | 11 characters, links to the extract |
| Patient Name | Okafor, Grace | Last, First |
| Patient Date of Birth | 03/22/1970 | MM/DD/YYYY; blank for 2 members (messy) |
| Gender | F | F / M; blank or "U" for 2 members (messy) |

### `clinical_extract.csv` (one row per service)

All 28 spec columns are present. The ones the measures use:

| Column | Used for |
|---|---|
| MemberKey | link to roster |
| SourceTrackingNumber | audit trail back to the EHR, shown in member detail |
| DOS | date of service: is it inside the look-back window? |
| CPTPx | most procedure and result codes (83036, 3044F, 77061, 44388, …) |
| ICD10DxPri | diagnoses (E11.9 diabetes, I10 hypertension, Z51.5 palliative, Z90.13 mastectomy, …) |
| A1c LabResult | HbA1c value |
| BP Systolic value / BP Diastolic value | BP arrives as **two separate rows** (per spec) |
| LOINC code, SNOMED Code | uACR (9318-7), Cologuard, colonoscopy, colectomy, mastectomy |
| Servicing Provider Name / NPI / PCP Flag | attributed PCP for outreach |

### The mess that's built in on purpose, and how it's handled

| Mess | Handling |
|---|---|
| ~10% of members have no clinical rows | Every eligible measure is an open gap ("No … on file") |
| Several A1cs or BPs per member, several BPs on one day | Most recent date wins; lowest value that day (NCQA) |
| Dates outside 2025 (2013–2024 history, 2026 rows) | Count only inside each measure's look-back window |
| Blank or impossible dates (`13/45/2025`) | Row set aside and logged |
| Dates as `YYYY-MM-DD` instead of `MM/DD/YYYY` | Converted and logged |
| A1c test with blank result | Kept; counts as **not controlled** (NCQA) |
| A1c typed as `"7.4%"` | Converted to 7.4 and logged |
| Systolic BP with no diastolic that day | That date isn't a usable reading; logged |
| BP of 1450 (keying error) | Value ignored and logged |
| ICD-10 with and without periods (`E11.9` / `E119`) | Periods stripped before matching |
| Typo `I1O` (letter O) | Logged as malformed; won't match hypertension |
| Exact duplicate rows | One copy kept; logged |
| Rows for members not on the roster | Set aside and logged |
| Missing DOB or gender | Member can't be placed in age-based or sex-specific measures; logged |

**Age** is calculated as of **12/31/2025** (HEDIS convention). Because the anchor is the
last day of the year, age is simply 2025 minus birth year. Someone born 12/31/1958 is 67.

## 4. Measure rules

Sources: the spec's **Technical Data Mapping** sheet for codes and look-backs. Where the
spec is silent, **NCQA HEDIS MY2025** conventions are used (marked "NCQA:" in `measures.py`).

**Universal exclusion (all 7 measures):** hospice (CPT 99377) or palliative care
(ICD-10 Z51.5) during 2025. The NCQA exclusion for ages 66+ with frailty *and* advanced
illness is shown as ⚠️ *Not checked* (it needs claims data). **Compliance rate** = Closed ÷ (Closed + Open); excluded
members leave the denominator.

| Measure | Denominator (age on 12/31/2025) | Gap is **closed** when… | Measure exclusion |
|---|---|---|---|
| **GSD**: Glycemic Status < 8% | 18–75 with a diabetes dx (E10/E11/E13) in 2024–2025 | The **most recent** 2025 HbA1c is **< 8.0%**. Several on that day: use the lowest. No value: use the CPT II code (3044F or 3051F = controlled). Test with no result: **not** controlled. | – |
| **CBP**: Controlling High BP | 18–85 with hypertension dx (I10) from 1/1/2024 to 6/30/2025 | The **most recent** 2025 date with both a systolic and a diastolic reading is **< 140/90**. Several readings that day: lowest systolic and lowest diastolic. CPT II codes (3074F–3080F) are used if values are missing. | ESRD or dialysis (N18.6, Z99.2) or kidney transplant (Z94.0), any time through 12/31/2025 (NCQA) |
| **EED**: Eye Exam (diabetes) | 18–75 with diabetes | Eye exam in 2025 (92002, 2022F, 2023F, 92137, 92229, 3072F), **or** an exam without retinopathy (2023F) in 2024 | Blindness is **not** an exclusion (spec) |
| **KED**: Kidney Health (diabetes) | 18–85 with diabetes | **Both** in 2025: eGFR (80047) **and** uACR, which is LOINC 9318-7, or urine albumin 82043 plus urine creatinine 82570 **no more than 4 days apart** | ESRD or dialysis (N18.6, Z99.2), any time through 12/31/2025 (NCQA) |
| **BCS-E**: Breast Cancer Screening | Women **42–74** (NCQA MY2025), reported as **42–51, 52–74 and total** | Mammogram (77061; NCQA codes 77065–77067 also accepted) from **10/1/2023 to 12/31/2025** | Bilateral mastectomy (Z90.13, 0HTV0ZZ, SNOMED 22418005) |
| **COL-E**: Colorectal Cancer Screening | 45–75 | FOBT (82270) **in 2025**, Cologuard (81528) **2023–25**, flexible sigmoidoscopy (45330) or CT colonography (74261) **2021–25**, or colonoscopy (44388, 45378) **2016–25** | Colorectal cancer (C18–C20, Z85.038/.048) or total colectomy (SNOMED 119771000119101) |
| **CCS-E**: Cervical Cancer Screening | Women 21–64 | Pap/cytology (88141) **2023–25**, done at age ≥ 21, **or** HPV test (87624) **2021–25**, done at age ≥ 30 | Hysterectomy with no residual cervix (51925, 57530, Z90.710) |

### BCS-E: why 42–74 and not the spec's 40–74

NCQA first announced a 40–74 range for MY2025, then finalised the **denominator as 42–74** as of
12/31/2025, reported in three groups: **42–51, 52–74 and total**. The look-back runs 27 months
(**10/1/2023 to 12/31/2025**), so a woman who turned 40 at its start is 42 by the end. The CDI spec's
"40–74" describes the screening recommendation; the reporting denominator is 42–74. The change
removed 5 women aged 40–41 from the denominator (plus test member Lucia Romero, added to check this rule). Sources: NCQA,
[Updates to BCS age range for MY2025](https://www.ncqa.org/blog/updates-to-breast-cancer-screening-age-range-for-hedis-my-2025/);
[HEDIS MY2025 Trending Memo](https://wpcdn.ncqa.org/www-prod/HEDIS-MY2025-Trending-Memo.pdf);
[HEDIS MY2025 Public Reporting Memo](https://wpcdn.ncqa.org/www-prod/HEDIS-MY-2025-Public-Reporting-Memo.pdf).

### Why GSD, EED and KED once had identical exclusion counts

All three share the same denominator (diabetics), and the only exclusions were hospice and
palliative care, which apply to every measure. So the same 4 diabetic members were excluded from
each: not a bug, but a sign the measure-specific exclusions were thin. NCQA excludes **ESRD and
dialysis** from KED (and from CBP, with kidney transplant), so those are now applied, and KED's
count differs from GSD and EED. (CBP also showed 4, but they were different members; it's a
hypertension denominator.)

### Simplifications vs. the full NCQA specification

This is a portfolio project, not a certified HEDIS engine. Known simplifications:

- **Denominators use diagnosis codes only.** NCQA also identifies diabetics from pharmacy
  claims (insulin, oral hypoglycemics) and requires two outpatient HTN visits for CBP.
  This version uses one diagnosis in the window.
- **Not modelled:** continuous-enrollment rules (the roster counts as enrolled), the
  frailty/advanced-illness exclusions for ages 66+ (shown as ⚠️ *Not checked*), the institutional
  SNP and long-term care exclusions, the death exclusion, and CBP's pregnancy and nephrectomy
  exclusions. None of these are in the extract.
- **CBP** doesn't remove readings taken in acute inpatient or ED settings, or on the day of
  a procedure, because the extract has no place-of-service column.
- **GSD** reports the "< 8%" rate only (not the "> 9% poor control" inverse rate).
- **Bilateral mastectomy** via two unilateral mastectomies, or CPT 19180 with modifier 50,
  isn't detected because the extract has no modifier column.
- **Gender** from the roster stands in for NCQA's "administrative gender / sex at birth".

## 5. Hand checks (verifying the logic)

Eight members in `generate_data.py` have small, fully known histories. Their results were
worked out by hand and are checked automatically by `test_measures.py`:

| Member | Measure | Data on file | Expected (by hand) | Dashboard |
|---|---|---|---|---|
| **Grace Okafor**, F, b. 03/22/1970 → **55** | GSD | A1c 6.5 (11/2024), 9.4 (2/10/25), 7.1 (9/20/25) | 2024 ignored; most recent 2025 = 7.1 < 8 → **Closed** | ✅ Closed: "Last HbA1c 7.1% on 2025-09-20" |
| | EED | 2023F (no retinopathy) on 8/1/2024 | Negative exam in prior year counts → **Closed** | ✅ Closed |
| | KED | eGFR 3/3/25; albumin 3/3/25; creatinine 3/10/25 | 7 days apart > 4 → no uACR → **Open** | ✅ "urine albumin and creatinine are 7 days apart" |
| | COL-E | FOBT 6/1/2024 | FOBT must be in 2025 → **Open** | ✅ Open |
| | BCS-E / CCS-E | no mammogram; Pap 4/4/2025 | **Open** / **Closed** | ✅ / ✅ |
| **Walter Brennan**, M, b. **12/31/1958** → **67** (birthday on the anchor date) | CBP | 3/14/25 132/84; **6/3/25 152/95 and 148/92**; 1/15/26 118/76 | 2026 ignored. Latest 2025 date = 6/3; lowest of each = **148/92** → **Open** | ✅ "Last BP 148/92 on 2025-06-03" |
| | COL-E | Colonoscopy 3/1/2016 | 10-year window = 2016–2025 → **Closed** | ✅ Closed |
| **Nadia Haddad**, F, b. 07/01/1990 → **35** | CCS-E | Pap 11/30/2022; HPV 6/15/2020 | Pap before 1/1/2023; HPV before 2021 *and* at age 29 → **Open** | ✅ "Last Pap 2022-11-30 is older than 3 years; HPV test 2020-06-15 was before age 30" |
| **Arne Lindqvist**, M, b. 1951 → **74**, diabetic + hypertensive | GSD, CBP, EED, KED, COL-E | A1c ordered 4/22/25 with **no result**; palliative care Z51.5 on 10/2/25 | Palliative care excludes him from all five → **Excluded** | ✅ Excluded ×5 |
| **Abena Mensah**, F, b. 1962 → **63** | BCS-E | History of bilateral mastectomy Z90.13 (3/4/2019) | **Excluded**, evidence date 2019-03-04 | ✅ |
| **Mei Park**, F, b. 04/10/1980 → **45** | BCS-E | Mammograms 5/20/2021 and **10/1/2023** | 10/1/2023 is the first day of the look-back → **Closed**, group 42–51 | ✅ |
| **Lucia Romero**, F, b. 06/30/1984 → **41** | BCS-E | Mammogram 2/2/2025 | Age 41 < 42 → **not in BCS-E** (she was under the old 40–74 rule) | ✅ |
| | CCS-E | HPV test 8/15/2024 (age 40) | HPV within 2021–25 at age 30+ → **Closed** | ✅ |
| **Peter Novak**, M, b. 1960 → **65**, diabetic + hypertensive | CBP, KED | ESRD N18.6 (2023), dialysis Z99.2 (2025); BP 128/78 | ESRD/dialysis → **Excluded** from CBP and KED | ✅ |
| | GSD, EED | A1c 6.9 (5/5/25); no eye exam | ESRD doesn't exclude these → GSD **Closed**, EED **Open** | ✅ |

Extra checks in the test file: the same member *without* palliative care shows GSD **Open**,
"HbA1c on 2025-04-22 has no result value"; members appear only in measures they qualify for;
the duplicate A1c row is logged once; excluded rows carry a reason and evidence date; every
explanation agrees with its result and shows the actual values; and the BCS-E reporting groups
add up.

```bash
python test_measures.py
```

To print the step-by-step explanation for 3 members per measure (one Closed, one Open,
one Excluded):

```bash
python test_measures.py --explain
```

## 6. Run it

**Locally** (needs Python 3.10+):

```bash
pip install -r requirements.txt
```

```bash
streamlit run app.py
```

Your browser opens at `http://localhost:8501`. To rebuild the synthetic data, run
`python generate_data.py`. The app also does this automatically if the `data/` files are missing.

**On Streamlit Community Cloud** (free):

1. Put this folder in a public GitHub repository.
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, and click **Create app**.
3. Pick the repository and branch, set **Main file path** to `app.py`, then click **Deploy**.

Streamlit installs `requirements.txt` and gives you a public URL to put on your résumé.

## 7. Ideas for a next version

- Trend view: rate by month of 2025, to show the "gap closure season" curve.
- Pharmacy-based diabetes identification and the 66+ frailty exclusions.
- Prioritise outreach by gaps per member (one call can close three gaps).
- Measure-level star-rating cut points to show distance to the next star.
