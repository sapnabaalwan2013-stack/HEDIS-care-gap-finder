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
data/members.csv            (roster: who we're responsible for)          ┐  FROZEN dataset
data/clinical_extract.csv   (28 CDI columns + Data Source: Claims /      ┘  (not regenerated)
                             Lab feed / EHR-chart)
                              │
                              ▼
                     data_cleaning.py   standardise dates & codes, compute age, log every fix;
                              │         REJECT rows with a bad date, missing value, unknown code,
                              │         duplicate or unknown member (kept for audit)
                              ▼
                       measures.py      denominator → exclusions → numerator → reason + audit trail
                              │
                    ┌─────────┴──────────┐
                    ▼                    ▼
              business.py           rule_tests.py ◄── test_data/ (hand-built test members
      (goals, providers, priority)         │                      + expected results)
                    └─────────┬──────────┘
                              ▼
                          app.py        Streamlit dashboard
```

### Files

| File | What it does, in plain English |
|---|---|
| `generate_data.py` | How the fake, deliberately messy data was made (fixed seed), including the data-source rules. **The dataset is frozen:** it refuses to overwrite `data/` unless run with `--force`. |
| `data/members.csv` | The member roster: ID, name, date of birth, gender (408 members). |
| `data/clinical_extract.csv` | One row per clinical service (2,332 rows): the 28 columns from the spec's "Inbound Extract" sheet **plus `Data Source`** (Claims, Lab feed or EHR/chart). |
| `data/enrollment.csv` | *(added Dec 2026)* Coverage spans (start, end, medical benefit) for **continuous enrollment**: 475 spans, 400 members. |
| `data/hypertension_followup_visits.csv` | *(added Dec 2026)* A second hypertension visit for 117 members, same layout as the extract, so the NCQA two-visit CBP rule can be met. |
| `docs/NCQA_MY2025_RULES.md` | The **NCQA MY 2025 rules review**: 57 rules, each with a cited source, the code's behavior, and Match / Mismatch / Unverified. |
| `data_cleaning.py` | Reads both files, fixes what can be fixed, **rejects** rows it can't use (with the reason), and records every issue in a data-quality log. |
| `measures.py` | The HEDIS rules. One function per measure returns *Open gap / Closed / Excluded*, a reason, an evidence date, and an **audit trail**: every check made, with the data found and Pass/Fail. |
| `business.py` | Business view arithmetic: provider attribution, gaps to goal, provider scorecard. |
| `priority_settings.py` | **All weights and ratings for the outreach priority score** in one labeled file: CMS Star weights (with sources), ease ratings, lead times, risk thresholds, next actions, factor weights and presets. |
| `priority.py` | The priority score engine: scores each open gap 0–100, combines a member's gaps, picks the next action, and builds the fairness table. |
| `rule_tests.py` | Runs the hand-built test members in `test_data/` through the measure engine and compares every result with its expected answer. |
| `test_data/` | **Test members, clearly labeled.** `TEST_MEMBERS.csv` is the registry of every test member (where it lives, what it tests); `expected_results.csv` holds the hand-worked answers. See `test_data/README.md`. |
| `app.py` | The Streamlit dashboard. |
| `test_measures.py` | All automated checks: the 280 rule tests, explanations, rejected records, the frozen dataset, and the business arithmetic. `--explain` prints step-by-step explanations for 3 members per measure. |
| `requirements.txt` | Python packages for Streamlit Community Cloud to install. |
| `screenshots/` | Images used in this README. |

### Dashboard features

- **Clickable compliance tiles:** rate per measure. Click the 🔴 open, 🟢 closed or ⚪ excluded count under any tile to drill into that list of members.
- **Drill-down:** choose a measure and a status (Open gap, Closed, Excluded, All), plus name or ID search. Excluded members show the **exclusion reason and evidence date**. Long reasons are shown in full.
- **BCS-E reporting groups:** when BCS-E is selected, rates for NCQA's **42–51, 52–74 and total** groups.
- **Explain this result:** click any row to see a step-by-step checklist of how the result was decided: each denominator check (age, sex, diagnosis, **continuous enrollment** with the coverage spans and gaps), each exclusion check and the numerator evidence, with the actual codes, values, dates and source row IDs, and ✅ Pass / ❌ Fail for each step. A "Source rows" panel lists every raw row for the member.
- **Download outreach list:** CSV of open gaps for the selected measure (and search), sorted by PCP.
- **Member detail:** demographics, status on every measure (click a row to explain it), every clinical row on file (with a flag for rows inside 2025), and that member's data-quality notes.
- **Measure rules:** a quick reference table inside the app.

![Explain this result](screenshots/4_explain_this_result.png)

### 💼 Business view (quality director, provider relations)

- **Gaps to goal:** an editable target rate per measure (default 70%) and the number of additional
  gap closures needed to reach it: *(target × eligible, rounded up) − already closed*. For example,
  GSD has 83 eligible; 70% × 83 = 58.1 → 59; 42 are closed, so 17 more are needed.
- **Provider scorecard:** members, open gaps, closed, excluded and compliance rate by attributed
  provider (sortable by clicking a column), a provider × measure breakdown, and a **download of each
  provider's gap list**. Attribution = the PCP on the member's most recent visit; members with no PCP
  visit are grouped under **Unattributed**.
- **Priority worklist:** members ranked by an **explainable priority score** (details below), with
  provider and measure filters, a points-per-factor breakdown, a suggested next action for every gap,
  a download, and a fairness check.

![Priority worklist](screenshots/12_priority_worklist.png)

#### How the priority score works

Every **open gap** scores 0–100 from five factors (each worth 0–1, times its share of 100 points):

| Factor | What it measures | Default share |
|---|---|---|
| **Star weight** | CMS 2027 Star Ratings weight ÷ 3 (measurement year 2025 data): GSD and CBP = 3 (intermediate outcomes), EED, KED, BCS-E, COL-E = 1, CCS-E = 0 (not a Medicare Star measure; unverified) | 30 |
| **Distance to target** | how far the measure's rate is below its *Gaps to goal* target (full at 30 points below) | 20 |
| **Ease of closure** | an editable 1–5 rating per measure (BP recheck = 5 … colorectal = 2) | 20 |
| **Clinical risk** | HbA1c > 9 or BP with systolic ≥ 160 or diastolic ≥ 100 = 1.0; HbA1c 8–9 or BP 140–159/90–99 = 0.5; no usable result = 0.25; screenings = 0 | 20 |
| **Time left in year** | the gap's lead time ÷ days left (as of an editable date, default Oct 1, 2025): long-lead gaps rise first; gaps that can't close by Dec 31 score 0 and are flagged | 10 |

A member's score = best gap + 20% of each other gap's score, scaled by the room left below 100. One
call can close several gaps, so more gaps always add points, but nobody ties at a cap. Sliders change
each factor's share, and **Stars focus** (Star weight 45, distance 30) and **Member health focus**
(clinical risk 60) presets are one click away. Every weight, rating and threshold lives in
`priority_settings.py`.

**Star weight sources:** [CMS 2027 Star Ratings measures and weights](https://www.cms.gov/files/document/2027-star-ratings-measures.pdf),
[CMS 2027 Technical Notes](https://www.cms.gov/files/document/2027-star-ratings-technical-notes.pdf),
[CMS 2026 measures](https://www.cms.gov/files/document/2026-star-ratings-measures.pdf),
[42 CFR 422.166](https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-B/part-422/subpart-D).
6 of 7 confirmed; CCS-E's "not a Star measure" is unverified (absent from the CMS lists).

**Fairness check:** the top 100 members are compared with all members who have open gaps, by age group,
sex and whether they have an attributed provider; a difference of 10+ percentage points is flagged.
With the default settings nothing is flagged (largest difference: men 8 points more common in the top 100).

![Gaps to goal](screenshots/5_business_gaps_to_goal.png)

### 🛠️ Tech view (data engineers, auditors)

- **Data lineage:** every row carries a `Data Source` (Claims, Lab feed, EHR/chart), counted by source
  and evidence type, with the assignment rules shown. *Explain this result* names the source of every
  piece of evidence, e.g. "E11.9 on 2025-01-15 (EHR-0000001 · Claims)".
- **Rule tests:** the pass/fail table for 40 hand-built test members × 7 measures (280 checks), with
  coverage by measure. The same check runs in `python test_measures.py`.
- **Rejected records:** every row dropped while loading, kept in full with its category and reason
  (bad date, missing value, unknown code, duplicate, unknown member), downloadable.
- **Data quality log:** every fix, including those that kept the row (e.g. a date format converted).

![Rule tests](screenshots/9_tech_rule_tests.png)

![Not eligible: enrollment](screenshots/11_not_eligible_enrollment.png)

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

**Statuses:** 🔴 Open gap · 🟢 Closed · ⚪ Excluded (hospice, mastectomy, ESRD…) · ⚫ **Not eligible: enrollment**
(passes age and diagnosis but fails continuous enrollment: kept separate from exclusions, and outside the rate).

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

All 28 spec columns are present, plus **`Data Source`** (not in the spec; added for lineage).
The ones the measures use:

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
| Servicing Provider Name / NPI / PCP Flag | attributed PCP for outreach and the provider scorecard |
| Data Source | lineage: Claims, Lab feed or EHR/chart (see the rules in `generate_data.py → data_source_for`) |

**Data source rules.** Lab feed = a lab provider, a LOINC code or a lab-test CPT. EHR/chart = a CPT II
code that carries a value (BP vitals, an A1c result typed into the chart) or a problem-list history
code; also 1 in 5 screening procedures (chosen by a fixed hash of the row ID), standing in for
patient-reported or outside records. Claims = everything else (visits, procedures, diagnoses).

### Frozen dataset

The data in `data/` is **frozen**: it isn't regenerated, and `generate_data.py` refuses to
overwrite it without `--force`. A test confirms the size (408 members, 2,332 rows). History:

| Version | Members | Raw rows | Usable rows | What changed |
|---|---|---|---|---|
| v1 (Dec 3) | 404 | 2,316 | 2,296 | Original data |
| v2 (Dec 7) | 408 | 2,332 | 2,312 | +4 test members (99900000005–08) with 16 rows; no existing row changed |
| v3 (Dec 7) | 408 | 2,332 | 2,305 | `Data Source` column added (no other value changed); 7 rows with the invalid code `I1O` are now **rejected** instead of kept with a warning (no measure result changed) |
| v4 (Dec 7, approved) | 408 | 2,332 + 117 | 2,422 | Two **new files** (existing files untouched): `enrollment.csv` (coverage spans) and `hypertension_followup_visits.csv` (2nd hypertension visit for 117 members). Built by `python generate_data.py --add-supplements`, which never overwrites. 8 enrollment spans that end before they start are rejected |

### The mess that's built in on purpose, and how it's handled

| Mess | Handling |
|---|---|
| ~10% of members have no clinical rows | Every eligible measure is an open gap ("No … on file") |
| Several A1cs or BPs per member, several BPs on one day | Most recent date wins; lowest value that day (NCQA) |
| Dates outside 2025 (2013–2024 history, 2026 rows) | Count only inside each measure's look-back window |
| Blank date of service / impossible date (`13/45/2025`) | Row **rejected** (*missing value* / *bad date*) |
| Dates as `YYYY-MM-DD` instead of `MM/DD/YYYY` | Converted and logged |
| A1c test with blank result | Kept; counts as **not controlled** (NCQA) |
| A1c typed as `"7.4%"` | Converted to 7.4 and logged |
| Systolic BP with no diastolic that day | That date isn't a usable reading; logged |
| BP of 1450 (keying error) | Value ignored and logged |
| ICD-10 with and without periods (`E11.9` / `E119`) | Periods stripped before matching |
| Typo `I1O` (letter O) | Row **rejected** (*unknown code*: not valid ICD-10 format) |
| Exact duplicate rows | First copy kept; the repeat is **rejected** (*duplicate*) |
| Rows for members not on the roster | Row **rejected** (*unknown member*) |
| Missing DOB or gender | Member can't be placed in age-based or sex-specific measures; logged |

**Age** is calculated as of **12/31/2025** (HEDIS convention). Because the anchor is the
last day of the year, age is simply 2025 minus birth year. Someone born 12/31/1958 is 67.

## 4. Measure rules

Sources: the spec's **Technical Data Mapping** sheet for codes and look-backs. Where the
spec is silent, **NCQA HEDIS MY2025** conventions are used (marked "NCQA:" in `measures.py`).

A full rule-by-rule comparison with public NCQA MY 2025 sources is in
[`docs/NCQA_MY2025_RULES.md`](docs/NCQA_MY2025_RULES.md) (37 match, 6 mismatch, 14 unverified).

**Continuous enrollment (every measure):** no more than one coverage gap of up to 45 days in each
calendar year of the measure's window, and enrolled on 12/31/2025. Windows: GSD, CBP, EED, KED = 2025;
COL-E = 2024–2025; BCS-E = 10/1/2023–12/31/2025; CCS-E = 2023–2025. (CBP, EED, KED and CCS-E windows
are unverified; see the rules file.) Members who fail are **Not eligible: enrollment**.

**Universal exclusion (all 7 measures):** hospice (CPT 99377) or palliative care
(ICD-10 Z51.5) during 2025. The NCQA exclusion for ages 66+ with frailty *and* advanced
illness is shown as ⚠️ *Not checked* (it needs claims data). **Compliance rate** = Closed ÷ (Closed + Open);
excluded and not-enrolled members leave the denominator.

| Measure | Denominator (age on 12/31/2025) | Gap is **closed** when… | Measure exclusion |
|---|---|---|---|
| **GSD**: Glycemic Status < 8% | 18–75 with a diabetes dx (E10/E11/E13) in 2024–2025 | The **most recent** 2025 HbA1c **or GMI** is **< 8.0%**. Several on that day: use the lowest. No value: use the CPT II code (3044F or 3051F = controlled). Test with no result: **not** controlled. | – |
| **CBP**: Controlling High BP | 18–85 with hypertension dx (I10) on **two different dates** from 1/1/2024 to 6/30/2025 | The **most recent** 2025 date, **on or after the 2nd diagnosis**, with both a systolic and a diastolic reading is **< 140/90**. Several readings that day: lowest systolic and lowest diastolic. CPT II codes (3074F–3080F) are used if values are missing. | ESRD or dialysis (N18.5, N18.6, Z99.2, dialysis CPT/HCPCS) or kidney transplant (Z94.0), any time through 12/31/2025 (NCQA) |
| **EED**: Eye Exam (diabetes) | 18–75 with diabetes | Eye exam in 2025 (92002, 2022F, 2023F, 92137, 92229, 3072F), **or** an exam without retinopathy (2023F) in 2024 | Bilateral eye enucleation (two enucleations 14+ days apart; new in MY2025). Blindness is **not** an exclusion |
| **KED**: Kidney Health (diabetes) | 18–85 with diabetes | **Both** in 2025: eGFR (80047) **and** uACR, which is LOINC 9318-7, or urine albumin 82043 plus urine creatinine 82570 **no more than 4 days apart** | ESRD or dialysis (N18.5, N18.6, Z99.2, dialysis CPT/HCPCS), any time through 12/31/2025 (NCQA) |
| **BCS-E**: Breast Cancer Screening | Women **42–74** (NCQA MY2025), reported as **42–51, 52–74 and total** | Mammogram (77061; NCQA codes 77065–77067 also accepted) from **10/1/2023 to 12/31/2025** | Bilateral mastectomy (Z90.13, 0HTV0ZZ, SNOMED 22418005), or right **and** left (Z90.11 + Z90.12) |
| **COL-E**: Colorectal Cancer Screening | 45–75 | FOBT (82270) **in 2025**, Cologuard (81528) **2023–25**, flexible sigmoidoscopy (45330) or CT colonography (74261) **2021–25**, or colonoscopy (44388, 45378) **2016–25** | Colorectal cancer (C18–C20, Z85.038/.048) or total colectomy (SNOMED 119771000119101) |
| **CCS-E**: Cervical Cancer Screening | Women 21–64 | Pap/cytology (88141) **2023–25**, done at age ≥ 21, **or** HPV test (87624) **2021–25**, done at age ≥ 30 | Hysterectomy with no residual cervix (51925, 57530, Z90.710) or cervical agenesis (Q51.5) |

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

- **Diabetes uses one diagnosis code.** NCQA also identifies diabetics from pharmacy claims, and
  proposed two diagnoses for MY2025 (final text unverified, so not applied). CBP's two-visit rule
  **is** applied, using any row with I10 as a visit.
- **Not modelled:** the frailty/advanced-illness exclusions for ages 66+ (shown as ⚠️ *Not checked*),
  the institutional SNP and long-term care exclusions, the death exclusion, and CBP's pregnancy and
  nephrectomy exclusions. None of these are in the extract.
- **CBP** doesn't remove readings taken in acute inpatient or ED settings, or on the day of
  a procedure, because the extract has no place-of-service column.
- **GSD** reports the "< 8%" rate only (not the "> 9% poor control" inverse rate).
- **Mastectomy** with CPT 19180 plus modifier 50 isn't detected (no modifier column); right + left
  history codes (Z90.11 + Z90.12) are.
- **Gender** from the roster stands in for NCQA's "administrative gender / sex at birth".

## 5. Hand checks and rule tests (verifying the logic)

**Rule tests.** 40 hand-built test members live in `test_data/` (registry: `test_data/TEST_MEMBERS.csv`).
Each was designed to test one rule or edge case, and its expected result for **every** measure,
including "Not eligible" and "Not eligible: enrollment", was worked out by hand: 280 checks, with
every measure covering Closed, Open and Excluded cases. Enrollment cases: an allowed 30-day gap, a
60-day gap, two gaps in one year, leaving the plan on 12/15, a gap in 2024 only (fails BCS-E, COL-E
and CCS-E but not GSD), a gap in Oct–Nov 2023, no enrollment record, and joining in March 2025. They include boundary cases such as a mammogram the day before
the look-back, albumin and creatinine exactly 4 days apart, a Pap at age 19, a hypertension
diagnosis after June 30, a 76-year-old diabetic (out of GSD and EED, still in KED), and CPT II
codes with no values. Members `99900000001`–`08` also live in the main dataset; `99800000001`–`32`
exist only in `test_data/` and never affect the dashboard's counts.

To show the tests can fail, rules were broken on purpose; each break was caught by the test member
built for it: BCS-E back to 40–74 (Lucia Romero), ESRD exclusion removed (Peter Novak), KED pairing
window widened to 7 days (Grace Okafor), enrollment check switched off (24 checks fail), the 45-day
limit raised to 90, CBP back to one diagnosis, readings before the 2nd diagnosis allowed, GMI not
accepted, the enucleation 14-day rule dropped, and dialysis codes removed.

The 8 members embedded in the main dataset, worked by hand:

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

**Priority ranking test.** Five hand-built members (`test_data/priority_test_*.csv`) have an obvious
correct order: (1) HbA1c 10.5 **and** BP 172/104 plus three screening gaps, (2) HbA1c 9.6 only,
(3) a woman of 67 missing a mammogram and colorectal screening, (4) a woman of 45 missing only a
mammogram, (5) a woman of 35 missing only cervical screening. The test checks they come out in exactly
that order, with strictly decreasing scores, under all three presets, and two scores are checked by
hand (43.3 and 10.5). Breaking the settings on purpose (switching off Star weight and risk, letting extra
gaps add nothing, making CCS-E a Star measure, rating mammograms hardest) is caught by these tests.

Other checks in `test_measures.py`: every explanation agrees with its result and shows the actual
values and data sources; excluded rows carry a reason and evidence date; the BCS-E reporting
groups add up; the rejected-record counts; the frozen dataset; and the gaps-to-goal, attribution
and priority-score arithmetic.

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

Your browser opens at `http://localhost:8501`. The dataset in `data/` is frozen and committed;
the app never regenerates it. To deliberately rebuild it from the generator, run
`python generate_data.py --force`.

**On Streamlit Community Cloud** (free):

1. Put this folder in a public GitHub repository.
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, and click **Create app**.
3. Pick the repository and branch, set **Main file path** to `app.py`, then click **Deploy**.

Streamlit installs `requirements.txt` and gives you a public URL to put on your résumé.

## 7. Ideas for a next version

- Trend view: rate by month of 2025, to show the "gap closure season" curve.
- Pharmacy-based diabetes identification and the 66+ frailty exclusions.
- Measure-level star-rating cut points to show distance to the next star.
