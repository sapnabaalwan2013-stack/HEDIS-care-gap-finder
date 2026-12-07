# NCQA HEDIS MY 2025 rules vs. this dashboard's code

**Status:** reviewed and **approved Dec 7, 2026**. Approved changes are implemented (see
"Changes made after approval" at the end). The table shows the code **after** those changes; rows changed
by the update say *(fixed)* or *(implemented)*.
**Originally prepared:** Dec 7, 2026, against the code on `main` (commit `aee299b`).

## How to read this

| Status | Meaning |
|---|---|
| **Match** | The code does what the cited source says. |
| **Mismatch** | The code differs from the cited source (or doesn't implement the rule). |
| **Unverified** | No public source confirmed the MY 2025 rule, or sources conflict. Not acted on. |

**Source limits (please read).** NCQA's full *HEDIS MY 2025 Technical Specifications, Volume 2* is a paid
publication and isn't public. This review uses NCQA's public memos and health-plan provider guides.
This environment's network blocks those sites (opening them was declined), so every source below was
read **through web-search summaries of the page, not the full document**. Each rule cites the page the
summary came from. Treat **Match** as "consistent with a public secondary source", not as "certified
against Volume 2". Where plan guides disagreed, the row is **Unverified**.

## Summary table

### Rules that apply to every measure

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| G1 | Age anchor | Age as of 12/31/2025 | Age "as of the last day of the measurement period" | [JHHP GSD][hop-gsd] | **Match** |
| G2 | Continuous enrollment | Implemented (fixed): spans from `data/enrollment.csv`; each measure's own window; at most one gap of up to 45 days per calendar year; failing members show as **Not eligible: enrollment** | Each measure has its own enrollment period; generally one gap of up to 45 days | [JHHP MY2025 toolkit][hop-kit] | **Match** (window per measure below) |
| G3 | Enrolled on the anchor date | Implemented (fixed): must be covered on 12/31/2025 | The allowable gap can't include the anchor date; the member must have the benefit that day | [JHHP MY2025 toolkit][hop-kit] | **Match** |
| G4 | Hospice in MY | Excludes CPT 99377 in 2025 | Hospice during the measurement year excludes | [Aetna CBP][aetna-cbp], [BCBSM COL][bcbsm-col] | **Match** |
| G5 | Palliative care in MY | Excludes Z51.5 in 2025 | Palliative care during the measurement year excludes | [Aetna CBP][aetna-cbp], [Aetna KED][aetna-ked] | **Match** |
| G6 | Death in MY | Not modeled (extract has no death data) | Death during the measurement year excludes | [Aetna CBP][aetna-cbp], [WellSense COL-E][ws-col] | **Mismatch** (data not available) |
| G7 | Frailty **and** advanced illness, 66+ | Shown as ⚠️ *Not checked* (needs claims data) | Excluded if 66+ with both; frailty = 2 indications on different dates in MY; advanced illness = 2 dx in MY or PY (or dementia medication) | [Anthem frailty 2025][anthem-frail], [Medical Mutual][medmutual] | **Mismatch** (known limitation) |
| G8 | Long-term care / I-SNP, 66+ | Not modeled | NCQA added an exclusion for members in long-term nursing-home settings for specified measures; per-measure details not found | [Preferred Provider guide][pp-frail] | **Unverified** |
| G9 | Sex used for BCS-E / CCS-E | Roster gender (F/M) | Not found in a MY 2025 source | none | **Unverified** |

### GSD: Glycemic Status Assessment for Patients With Diabetes

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| GSD1 | Continuous enrollment | Implemented (fixed): 2025, one gap ≤45 days, enrolled 12/31 | **The measurement period; no more than one gap of ≤45 days; no gap on the last day** | [JHHP GSD][hop-gsd] | **Match** |
| GSD2 | Age | 18–75 on 12/31/2025 | 18–75 as of the last day of the measurement period | [JHHP GSD][hop-gsd], [NCQA MY2025 descriptions][ncqa-desc] | **Match** |
| GSD3 | Identifying diabetes | **One** E10/E11/E13 diagnosis in 2024–2025 | **Two** diabetes diagnoses on different dates in MY or PY (claims), or diabetes medication **plus** ≥1 diagnosis (pharmacy). This is a summary of NCQA's *proposed* MY 2025 change; the final text wasn't found | [Cotiviti summary of NCQA proposal][cotiviti] | **Unverified** (code is looser than the proposal) |
| GSD4 | Which result counts | Fixed: most recent **HbA1c or GMI** (GMI = LOINC 97506-0; that code is from memory, not a cited source) | Most recent **HbA1c or GMI** (glucose management indicator, from a CGM) in the MY | [NCQA MY2025 descriptions][ncqa-desc], [BCBSM GSD][bcbsm-gsd] | **Match** |
| GSD5 | Control threshold | < 8.0% | Indicator "< 8.0%" | [NCQA MY2025 descriptions][ncqa-desc] | **Match** |
| GSD6 | Poor-control indicator | Not reported | Second indicator "> 9.0%" | [NCQA MY2025 descriptions][ncqa-desc] | **Mismatch** (not reported; scope choice) |
| GSD7 | Several results on the same date | Uses the lowest | Not found in a MY 2025 source | none | **Unverified** |
| GSD8 | Test with no result / no test | Counts as not controlled | Not found for GSD (stated for CBP) | none | **Unverified** |
| GSD9 | PCOS / gestational / steroid-induced exclusion | Not applied | NCQA proposed removing it for MY 2025; some 2025 plan guides still list it | [Cotiviti][cotiviti] vs [Mount Carmel][mtcarmel] | **Unverified** (sources conflict) |

### CBP: Controlling High Blood Pressure

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| CBP1 | Continuous enrollment | Implemented with an assumed window: 2025, one gap ≤45 days, enrolled 12/31 | Measure-specific page not found; general MY2025 rule is one gap ≤45 days in the period | [JHHP MY2025 toolkit][hop-kit] | **Unverified** (window assumed) |
| CBP2 | Age | 18–85 | 18–85 | [Anthem CBP 2025][anthem-cbp] | **Match** |
| CBP3 | Identifying hypertension | Fixed: **two** I10 diagnosis dates, 1/1/2024–6/30/2025 (any visit row with I10) | **At least two** visits on **different dates** with a hypertension diagnosis, 1/1/2024–6/30/2025 (outpatient, telehealth, telephone, e-visit or virtual check-in) | [Anthem CBP 2025][anthem-cbp], [JHHP CBP][hop-cbp], [BCBS NC CBP 2025][bcbsnc-cbp] | **Match** |
| CBP4 | Reading must be on/after the 2nd diagnosis | Fixed: readings before the 2nd diagnosis date are ignored (and listed as ignored in the explanation) | "The BP reading must occur on or after the date when the second diagnosis of hypertension…" | [Anthem CBP 2025][anthem-cbp] | **Match** |
| CBP5 | Which reading counts | Most recent 2025 date with both halves | Most recent BP reading in the measurement period | [Anthem CBP 2025][anthem-cbp] | **Match** |
| CBP6 | Several readings on one date | Lowest systolic + lowest diastolic | "Use lowest systolic and lowest diastolic" (one other guide says "last reading": minority view) | [Anthem CBP 2025][anthem-cbp] | **Match** |
| CBP7 | Control threshold | < 140 **and** < 90 | Systolic < 140 and diastolic < 90 (one plan sheet says ≤139/89, equivalent for whole numbers) | [Anthem CBP 2025][anthem-cbp] | **Match** |
| CBP8 | No BP in MY | Not controlled | "If no blood pressure is recorded during 2025, assume that the member is not controlled" | [MVP CBP 2025][mvp-cbp] | **Match** |
| CBP9 | Readings that don't count | All readings count | Readings in an acute inpatient stay or an ED visit don't count | [Anthem CBP 2025][anthem-cbp], [MVP CBP 2025][mvp-cbp] | **Mismatch** (extract has no place of service) |
| CBP10 | ESRD, dialysis, kidney transplant, nephrectomy, pregnancy exclusions | Excludes N18.5, N18.6, Z99.2, dialysis CPT/HCPCS and Z94.0 (same ESRD list as KED) | Not found in a MY 2025 CBP source | none | **Unverified** |
| CBP11 | Frailty age bands | ⚠️ Not checked | 66–80 with frailty **and** advanced illness; **81+ with frailty alone** | [Anthem frailty 2025][anthem-frail] | **Mismatch** (known limitation) |

### EED: Eye Exam for Patients With Diabetes

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| EED1 | Continuous enrollment | Implemented with an assumed window: 2025, one gap ≤45 days, enrolled 12/31 | Not found for EED | none | **Unverified** (window assumed) |
| EED2 | Age / diabetes | 18–75; one diabetes diagnosis | 18–75 with type 1 or 2 diabetes (identification as GSD3) | [USFHP 2025][usfhp], [JHHP EED][hop-eed] | **Match** on age; diagnosis rule as **GSD3 (Unverified)** |
| EED3 | Numerator | Eye-exam codes in 2025, or 2023F (no retinopathy) in 2024 | Retinal or dilated exam in the MY (any result), or a **negative** exam in the prior year | [JHHP EED][hop-eed], [Anthem EED 2025][anthem-eed] | **Match** |
| EED4 | Who performs it | Provider type not checked | Performed by an eye care professional (optometrist or ophthalmologist) | [JHHP EED][hop-eed] | **Mismatch** (minor) |
| EED5 | Bilateral eye enucleation | Fixed: excluded when enucleation codes (CPT 65091–65114; code list not from a cited source) appear on dates 14+ days apart | **New in MY 2025:** moved from numerator to required exclusions (also two unilateral enucleations ≥14 days apart) | [NCQA MY2025 summary of changes][ncqa-changes], [BCBSKS 2025][bcbsks], [JHHP EED][hop-eed] | **Match** |
| EED6 | Blindness | Not an exclusion | Blindness is not an exclusion | [BCBSM EED][bcbsm-eed] | **Match** |
| EED7 | ESRD exclusion for EED | Not applied | One guide lists ESRD/dialysis for EED; others don't | [USFHP 2025][usfhp] | **Unverified** (sources conflict) |

### KED: Kidney Health Evaluation for Patients With Diabetes

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| KED1 | Continuous enrollment | Implemented with an assumed window: 2025, one gap ≤45 days, enrolled 12/31 | Not found for KED | none | **Unverified** (window assumed) |
| KED2 | Age | 18–85 | 18–85 | [JHHP KED][hop-ked], [Nebraska HN 2025][nhn] | **Match** |
| KED3 | Numerator | eGFR (80047) **and** uACR in 2025 | At least one eGFR **and** one uACR in the MY, same or different dates | [JHHP KED][hop-ked] | **Match** |
| KED4 | uACR from two tests | 82043 + 82570 ≤ 4 days apart, or LOINC 9318-7 | Quantitative urine albumin + urine creatinine "four days or less apart" | [JHHP KED][hop-ked] | **Match** |
| KED5 | ESRD / dialysis exclusion | Fixed: N18.5, N18.6, Z99.2 and dialysis CPT/HCPCS (90935, 90937, 90945, 90947, 90997, 90999, 99512, G0257, S9339) | ESRD or dialysis any time in history through the end of the MY; codes include **N18.5**, N18.6, Z99.2 and **dialysis CPT/HCPCS** (90935, 90937, 90945, 90947, 90997, 90999, 99512, G0257, S9339) | [Molina KED][molina-ked], [Aetna KED][aetna-ked] | **Match** |
| KED6 | Frailty age band | ⚠️ Not checked for 66+ | 66+ (Anthem) vs 66–80 (Medical Mutual) | [Anthem][anthem-frail], [Medical Mutual][medmutual] | **Unverified** (sources conflict) |

### BCS-E: Breast Cancer Screening

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| BCS1 | Age | 42–74 on 12/31/2025 | Denominator revised to 42–74 | [NCQA MY2025 trending memo][ncqa-trend] | **Match** |
| BCS2 | Reporting groups | 42–51, 52–74, total | 42–51, 52–74 and total | [NCQA MY2025 public reporting memo][ncqa-pub] | **Match** |
| BCS3 | Mammogram window | 10/1/2023–12/31/2025 | October 1 two years prior through December 31 of the MY | [JHHP BCS-E][hop-bcs] | **Match** |
| BCS4 | Continuous enrollment | Implemented (fixed): Oct–Dec 2023, 2024 and 2025 each allow one gap ≤45 days; enrolled 12/31/2025. Applying the gap rule to Oct–Dec 2023 is our interpretation | **10/1/2023–12/31/2025. MY: no more than one gap ≤45 days, no gap on the last day. Year prior: no more than one gap ≤45 days** | [JHHP BCS-E][hop-bcs] | **Match** (Oct–Dec 2023 part: interpretation) |
| BCS5 | Mastectomy exclusion | Fixed: also excludes when both Z90.11 (right) and Z90.12 (left) are on file | Bilateral mastectomy **or both right and left unilateral mastectomies**, any time through the end of the MY | [WellSense BCS-E MY2025][ws-bcs] | **Match** |
| BCS6 | Gender-affirming chest surgery | Not applied | Not found in a MY 2025 source | none | **Unverified** |

### COL-E: Colorectal Cancer Screening

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| COL1 | Age | 45–75 | 45–75 | [Health Net][hn-col], [Humana COL][humana-col] | **Match** |
| COL2 | Look-back windows | FOBT 2025; sDNA-FIT 2023–25; sigmoidoscopy and CT colonography 2021–25; colonoscopy 2016–25 | FOBT MY; FIT-DNA MY + 2 prior; flexible sigmoidoscopy and CT colonography MY + 4 prior; colonoscopy MY + 9 prior (2016–2025) | [MVP COL-E 2025][mvp-col], [Humana COL][humana-col], [Buckeye][buckeye-col] | **Match** |
| COL3 | Continuous enrollment | Implemented (fixed): 2024 and 2025, one gap ≤45 days each, enrolled 12/31/2025 | **MY and the year prior; no more than one gap ≤45 days in each year** (page's MY not labeled) | [JHHP COL-E][hop-col], [NCQA COL spec (older)][ncqa-col] | **Match** |
| COL4 | Colorectal cancer / total colectomy | Excluded, any time through 12/31/2025 | Excluded, any time in history through Dec 31 of the MY | [LA Care MY2025][lacare], [MVP COL-E 2025][mvp-col] | **Match** |

### CCS-E: Cervical Cancer Screening

| # | Rule | Current code behavior | What the source says | Source | Status |
|---|---|---|---|---|---|
| CCS1 | Age and cytology | Women 21–64; Pap 2023–2025 at age ≥21 | 21–64 with cervical cytology in the MY or 2 years prior | [MVP CCS 2025][mvp-ccs], [Health Net CCS][hn-ccs] | **Match** |
| CCS2 | hrHPV path | HPV 2021–2025, member 30+ and ≥30 at test | 30–64 with hrHPV (or cotest) in the MY or 4 prior, age ≥30 on the test date | [MVP CCS 2025][mvp-ccs], [Health Net CCS][hn-ccs] | **Match** |
| CCS3 | Hysterectomy exclusion | Fixed: adds Q51.5 cervical agenesis | Hysterectomy with no residual cervix, **cervical agenesis** or acquired absence of cervix, any time through 12/31 of the MY | [LA Care MY2025][lacare] | **Match** |
| CCS4 | Continuous enrollment | Implemented with the JHHP CCS-E page's window: 2023–2025, one gap ≤45 days per year, enrolled 12/31/2025 | **Sources conflict:** JHHP CCS-E page "the measurement period and the 730 days prior", ≤1 gap ≤45 days each year, none on the last day; JHHP MY2025 toolkit "one gap… during the measurement period"; BCBSKS "measurement period and the year prior" | [JHHP CCS-E][hop-ccs], [JHHP toolkit][hop-kit], [BCBSKS 2025][bcbsks] | **Unverified** (sources conflict; chosen window approved) |
| CCS5 | Measure version | CCS-E only | Only CCS-E reported for 2025 (administrative CCS retired) | [Molina CCS-E][molina-ccs] | **Match** |

## Counts (after the approved changes)

| Status | Before | After |
|---|---|---|
| Match | 25 | 37 |
| Mismatch | 18 | 6: G6, G7, GSD6, CBP9, CBP11, EED4. All need data the extract doesn't carry, or are scope choices |
| Unverified | 14 | 14 |
| **Total rules** | **57** | **57** |


## Changes this review suggested (all approved Dec 7, 2026, except #8)

| # | Change | Rows | Effect |
|---|---|---|---|
| 1 | **Continuous enrollment** with each measure's own window (requested) | G2, G3, GSD1, BCS4, COL3 (+ unverified CBP1, EED1, KED1, CCS4) | Needs enrollment spans, which the frozen dataset doesn't have. **Needs approval to add a new file `data/enrollment.csv`.** |
| 2 | CBP: require **two** hypertension visits on different dates; use the latest BP **on/after the 2nd diagnosis** | CBP3, CBP4 | Fewer CBP-eligible members; some readings stop counting |
| 3 | EED: add bilateral eye enucleation exclusion | EED5 | No change today (no such codes in the data) |
| 4 | KED: add N18.5 and dialysis procedure codes to the ESRD exclusion | KED5 | No change today unless such codes appear |
| 5 | BCS-E: exclude members with **both** a left and a right unilateral mastectomy | BCS5 | No change today |
| 6 | CCS-E: add cervical agenesis (Q51.5) | CCS3 | No change today |
| 7 | GSD: accept GMI results as the most recent glycemic status | GSD4 | No change today (no GMI in the extract) |
| 8 | Diabetes: require two diagnoses on different dates | GSD3 | **Not recommended yet**: the final MY 2025 text is unverified |

## Enrollment windows (implemented)

| Measure | Window | Allowable gap | Basis |
|---|---|---|---|
| GSD | 1/1/2025–12/31/2025 | ≤1 gap of ≤45 days; enrolled on 12/31/2025 | Source (JHHP GSD) |
| EED, KED, CBP | 1/1/2025–12/31/2025 | same as GSD | **Unverified**: assumed same as GSD |
| COL-E | 1/1/2024–12/31/2025 | ≤1 gap of ≤45 days **in each year**; enrolled on 12/31/2025 | Source (JHHP COL-E) |
| BCS-E | 10/1/2023–12/31/2025 | 2025: ≤1 gap ≤45 days, enrolled 12/31/2025; 2024: ≤1 gap ≤45 days; Oct–Dec 2023: same rule applied (our interpretation, approved) | Source (JHHP BCS-E) |
| CCS-E | 2023–2025 (JHHP CCS-E page; chosen and approved) | ≤1 gap ≤45 days per year; enrolled 12/31/2025 | **Unverified**: sources conflict |


## Changes made after approval (Dec 7, 2026)

1. **Continuous enrollment** (G2, G3, GSD1, BCS4, COL3; assumed windows for CBP1, EED1, KED1; chosen window
   for CCS4). New file `data/enrollment.csv` (475 coverage spans for 400 members; 8 roster members have no
   record). Members who pass age/diagnosis but fail enrollment get the new status
   **Not eligible: enrollment**, separate from exclusions; it's the first step in *Explain this result*.
2. **CBP two-visit rule and on/after-second-diagnosis rule** (CBP3, CBP4). None of the frozen data's
   hypertensive members had two diagnosis dates, so a second visit was added for 117 of them in the new file
   `data/hypertension_followup_visits.csv` (about 15% were deliberately left with one visit and drop out of CBP).
3. **EED bilateral enucleation exclusion** (EED5).
4. **ESRD/dialysis codes** N18.5 and dialysis CPT/HCPCS for KED (KED5) and CBP.
5. **BCS-E right + left mastectomy** (BCS5).
6. **CCS-E cervical agenesis Q51.5** (CCS3).
7. **GSD accepts GMI** (GSD4).
8. *Not made:* two diagnoses to identify diabetes (GSD3), held until the final MY 2025 text is confirmed.

The existing files `data/members.csv` and `data/clinical_extract.csv` were **not changed**.
Rule tests: 40 test members × 7 measures = 280 checks, all passing; each new rule was broken on purpose
and caught by its test member.

[hop-kit]: https://www.hopkinsmedicine.org/-/media/johns-hopkins-health-plans/documents/2025-hedis-quality-measures-tip-sheet.pdf
[hop-gsd]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/comprehensive-diabetes-care-diabetic-hba1c-test-controlled-result
[hop-cbp]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/controlling-high-bp
[hop-eed]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/comprehensive-diabetes-care-diabetic-eye-exam
[hop-ked]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/kidney-health-evaluation-patients-diabetes
[hop-bcs]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/breast-cancer-screening
[hop-col]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/colorectal-cancer-screening
[hop-ccs]: https://www.hopkinsmedicine.org/johns-hopkins-health-plans/providers-physicians/health-care-performance-measures/hedis/cervical-cancer-screening
[ncqa-desc]: https://wpcdn.ncqa.org/www-prod/wp-content/uploads/HEDIS-MY-2025-Measure-Description.pdf
[ncqa-changes]: https://wpcdn.ncqa.org/www-prod/wp-content/uploads/HEDIS-MY-2025-Summary-of-Changes.pdf
[ncqa-trend]: https://wpcdn.ncqa.org/www-prod/HEDIS-MY2025-Trending-Memo.pdf
[ncqa-pub]: https://wpcdn.ncqa.org/www-prod/HEDIS-MY-2025-Public-Reporting-Memo.pdf
[ncqa-col]: https://wpcdn.ncqa.org/www-prod/wp-content/uploads/2021/09/01.-COL.pdf
[cotiviti]: https://resources.cotiviti.com/latest-content/summary-ncqa-releases-proposed-hedis-changes-for-my-2024-and-my-2025
[anthem-cbp]: https://files.providernews.anthem.com/6144/MULTI-BC-CR-075507-24-CPN74974-Controlling-High-Blood-Pressure-CBP-2025_FINAL.pdf
[bcbsnc-cbp]: https://www.bcbsnc.com/content/dam/bcbsnc/pdf/providers/network-programs/blue-medicare/ncbcbs-cr-075514-24-cpn74974-controlling-high-blood-pressure-cbp-2025.pdf
[mvp-cbp]: https://www.mvphealthcare.com/-/media/project/mvp/healthcare/documents/hedis/2025/controlling-high-blood-pressure-cbp.pdf
[aetna-cbp]: https://prev.aetnabetterhealth.com/content/dam/aetna/medicaid/virginia/pdf/Controlling%20High%20Blood%20Pressure%20(CBP).pdf
[aetna-ked]: https://prev.aetnabetterhealth.com/content/dam/aetna/medicaid/virginia/pdf/(KED)%20Kidney%20Health%20Evaluation%20for%20Patients%20With%20Diabetes.pdf
[molina-ked]: https://www.molinahealthcare.com/~/media/Molina/PublicWebsite/PDF/providers/ma/Quality/HEDIS%20Tip%20Sheet_KED_Kidney%20Health%20Evaluation.pdf
[molina-ccs]: https://www.molinahealthcare.com/~/media/Molina/PublicWebsite/PDF/providers/ma/Quality/HEDIS%20Tip%20Sheet_CCS-E_Cervical%20Cancer%20Screenings.pdf
[anthem-frail]: https://files.providernews.anthem.com/5837/PAIBC-CR-075410-24-CPN74690-Advanced-Illness-and-Frailty-2025-CR_FINAL.pdf
[medmutual]: https://www.medmutual.com/-/media/MedMutual/Files/Providers/In-the-News/2025/HEDIS-Advanced-Illness-and-Frailty-Exclusion.pdf
[pp-frail]: https://www.mypreferredprovider.com/media/vyxh3nxe/y0066_pcp00061_241226_c_advanced-illness-and-frailty-my2025.pdf
[bcbsm-gsd]: https://www.bcbsm.com/amslibs/content/dam/public/providers/documents/star-measure-tip-sheet-glycemic-status-assessment-patients-diabetes.pdf
[bcbsm-eed]: https://www.bcbsm.com/amslibs/content/dam/public/providers/documents/star-measure-tip-sheet-eye-exam-patients-diabetes.pdf
[bcbsm-col]: https://www.bcbsm.com/amslibs/content/dam/public/providers/documents/star-measure-tip-sheet-colorectal-cancer-screening.pdf
[mtcarmel]: https://www.mountcarmelhealthpartners.com/resources/hedis-tips-for-measures
[usfhp]: http://usfhp.net/wp-content/uploads/2025/07/The-USFHP-2025-HEDIS-Guidebook.pdf
[anthem-eed]: https://providernews.anthem.com/ohio/articles/eye-exam-for-patients-with-diabetes-eed-2025-23861
[bcbsks]: https://www.bcbsks.com/documents/2025-hedis-coding-reference-guide
[nhn]: https://nebraskahealthnetwork.com/wp-content/uploads/2025/05/NHNHedisGuide2025.pdf
[ws-bcs]: https://www.wellsense.org/hubfs/Provider/Quality/BCSE_HEDIS_Tip_Sheet.pdf
[ws-col]: https://www.wellsense.org/hubfs/Provider/Quality/COLE_HEDIS_Tip_Sheet.pdf
[hn-col]: https://www.healthnet.com/content/dam/centene/healthnet/pdfs/provider/ca/quality/wcbhn-provider-colorectal-cancer-screening-hedis-tip-sheet.pdf
[humana-col]: https://assets.humana.com/is/content/humana/Colorectal%20Cancer%20Screening%20(COL)%20flyerpdf
[buckeye-col]: https://www.buckeyehealthplan.com/providers/quality-improvement/gaps-in-care-resources/COL-ColorectalCancerScreening.html
[mvp-col]: https://mvphealthcare.com/-/media/project/mvp/healthcare/documents/hedis/2025/colorectal-cancer-screening-col-e.pdf
[mvp-ccs]: https://mvphealthcare.com/-/media/project/mvp/healthcare/documents/hedis/2025/cervical-cancer-screening-ccs.pdf
[hn-ccs]: https://www.healthnet.com/content/dam/centene/healthnet/pdfs/provider/ca/quality/hn-calviva-provider-cervical-cancer-screening-hedis-tip-sheet.pdf
[lacare]: https://www.lacare.org/sites/default/files/la2575_hedis_admin_measure_202504.pdf
