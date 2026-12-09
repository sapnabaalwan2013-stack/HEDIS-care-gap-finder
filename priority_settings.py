"""
priority_settings.py - ALL weights, ratings and thresholds for the outreach priority score.

This is the one place to change how the worklist ranks members. The dashboard's sliders and
tables start from these values (changes made in the app last only for that browser session;
to change a default permanently, edit this file).

How a gap is scored (0-100)
---------------------------
Each OPEN gap gets five factor values, each between 0 and 1:

  star      Star Ratings weight of the measure / 3            (GSD, CBP = 1.0; others 0.33; CCS-E 0)
  distance  how far the measure's current rate is below its target (Gaps to goal), reaching
            1.0 at DISTANCE_FULL_AT (30 percentage points) below target; 0 if at/above target
  ease      (ease rating - 1) / 4                              (rating 5 = easiest -> 1.0)
  risk      clinical risk from the latest result (RISK_VALUES below)
  time      lead time the gap needs / days left in the year (as-of date to 12/31), capped at 1.
            Long-lead gaps rise first; a gap that can't be closed before 12/31 scores 0 and is
            flagged "Too late for 2025".

  gap score = sum over factors of (factor weight %) x (factor value)
  The factor weights are the sliders; they are rescaled to add up to 100, so the score is 0-100.

How a member is scored (0-100)
------------------------------
  member score = best gap score + EXTRA_GAP_SHARE (20%) of each other open gap's score, scaled by the
                 room left below 100:  best + 0.2 x (sum of other gap scores) x (100 - best) / 100
  More gaps always raise the score, but it never reaches 100, so members don't tie at a cap.
  Every point is traced to a factor, so the member's breakdown always adds up to the member score.
"""

from datetime import date

# ---------------------------------------------------------------------------------------------
# 1. CMS Star Ratings weights (2027 Star Ratings = measurement year 2025 data)
#    Approved Dec 8, 2026. Outcome / intermediate outcome = 3, process = 1 (42 CFR 422.166).
# ---------------------------------------------------------------------------------------------
STAR_WEIGHTS = {
    "GSD": 3,     # Diabetes Care - Blood Sugar Controlled (intermediate outcome)
    "CBP": 3,     # Controlling Blood Pressure (intermediate outcome)
    "EED": 1,     # Diabetes Care - Eye Exam (process)
    "KED": 1,     # Kidney Health Evaluation for Patients with Diabetes (process)
    "BCS-E": 1,   # Breast Cancer Screening (process)
    "COL-E": 1,   # Colorectal Cancer Screening (process; respecified measure in 2027)
    "CCS-E": 0,   # NOT a Medicare Star measure (unverified: absent from the CMS lists)
}
STAR_SOURCES = {
    "GSD": "CMS 2027 Star Ratings measures & weights; 2027 Technical Notes (mapping to GSD unverified)",
    "CBP": "CMS 2027 Star Ratings measures & weights",
    "EED": "CMS 2027 Star Ratings measures & weights; 2027 Technical Notes",
    "KED": "CMS 2027 Star Ratings measures & weights (one analysis claims 3x; CMS says 1)",
    "BCS-E": "CMS 2026 and 2027 Star Ratings measures & weights",
    "COL-E": "CMS 2027 Star Ratings measures & weights",
    "CCS-E": "Unverified: not found in CMS 2026/2027 Star Ratings measure lists",
}
STAR_SOURCE_URLS = [
    "https://www.cms.gov/files/document/2027-star-ratings-measures.pdf",
    "https://www.cms.gov/files/document/2027-star-ratings-technical-notes.pdf",
    "https://www.cms.gov/files/document/2026-star-ratings-measures.pdf",
    "https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-B/part-422/subpart-D",
]
MAX_STAR_WEIGHT = 3

# ---------------------------------------------------------------------------------------------
# 2. Ease of closure: 1 = hard ... 5 = easy  (editable in the app)
#    and LEAD_DAYS: typical days from outreach to a closed gap (drives the time factor)
# ---------------------------------------------------------------------------------------------
EASE = {
    "CBP": 5,     # a BP recheck at a nurse visit, or a home reading
    "GSD": 4,     # an A1c lab or at-home kit
    "KED": 4,     # a blood test plus a urine test
    "EED": 3,     # retinal exam referral or in-office retinal imaging
    "BCS-E": 3,   # mammogram appointment
    "CCS-E": 2,   # pelvic exam visit
    "COL-E": 2,   # stool kit (easier) or colonoscopy (hard: prep, procedure)
}
LEAD_DAYS = {
    "CBP": 7, "GSD": 14, "KED": 14, "EED": 30, "BCS-E": 30, "CCS-E": 30, "COL-E": 60,
}

# ---------------------------------------------------------------------------------------------
# 3. Clinical risk (value between 0 and 1) from the member's latest result
# ---------------------------------------------------------------------------------------------
A1C_HIGH_RISK = 9.0          # HbA1c ABOVE this -> high risk
BP_HIGH_RISK = (160, 100)    # systolic >= 160 OR diastolic >= 100 -> high risk
RISK_VALUES = {
    "high": 1.0,             # HbA1c > 9, or systolic >= 160 or diastolic >= 100
    "uncontrolled": 0.5,     # HbA1c 8-9, or BP 140-159 / 90-99
    "unknown": 0.25,         # GSD/CBP gap with no usable result (control unknown)
    "screening": 0.0,        # screening gaps (EED, KED, BCS-E, COL-E, CCS-E)
}

# ---------------------------------------------------------------------------------------------
# 4. Score shape
# ---------------------------------------------------------------------------------------------
DISTANCE_FULL_AT = 0.30      # 30 percentage points below target = maximum distance score
EXTRA_GAP_SHARE = 0.20       # each additional open gap adds 20% of its own score
FAIRNESS_TOP_N = 100         # the fairness check compares the top N members with everyone
DEFAULT_AS_OF = date(2025, 10, 1)
YEAR_END = date(2025, 12, 31)

# ---------------------------------------------------------------------------------------------
# 5. Factor weights (sliders) and presets. Values are relative; they are rescaled to sum to 100.
# ---------------------------------------------------------------------------------------------
FACTORS = ["star", "distance", "ease", "risk", "time"]
FACTOR_LABELS = {
    "star": "Star weight", "distance": "Distance to target", "ease": "Ease of closure",
    "risk": "Clinical risk", "time": "Time left in year",
}
PRESETS = {
    "Balanced (default)": {"star": 30, "distance": 20, "ease": 20, "risk": 20, "time": 10},
    "Stars focus": {"star": 45, "distance": 30, "ease": 15, "risk": 5, "time": 5},
    "Member health focus": {"star": 10, "distance": 5, "ease": 15, "risk": 60, "time": 10},
}
DEFAULT_PRESET = "Balanced (default)"

# ---------------------------------------------------------------------------------------------
# 6. Suggested next action per gap (chosen from the gap's reason)
# ---------------------------------------------------------------------------------------------
NEXT_ACTIONS = {
    "GSD": {
        "high": "Urgent: book diabetes visit to adjust treatment (HbA1c above 9%)",
        "uncontrolled": "Book diabetes follow-up visit; repeat A1c after treatment change",
        "no_result": "Re-order A1c (last result was not filed)",
        "default": "Order at-home A1c kit",
    },
    "CBP": {
        "high": "Urgent: contact member and PCP within 1 week (top number 160+ or bottom number 100+)",
        "uncontrolled": "Book BP recheck visit (nurse visit or home BP reading)",
        "default": "Schedule BP check (nurse visit or home BP log)",
    },
    "EED": {"default": "Schedule retinal eye exam (or in-office retinal imaging)"},
    "KED": {
        "no_uacr": "Order urine albumin-creatinine (uACR) test",
        "no_egfr": "Order eGFR blood test",
        "default": "Order eGFR + uACR labs (one visit)",
    },
    "BCS-E": {"default": "Schedule mammogram"},
    "COL-E": {"default": "Mail at-home stool (FIT) kit; offer colonoscopy referral"},
    "CCS-E": {"default": "Schedule Pap / HPV screening"},
}
