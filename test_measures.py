"""
test_measures.py - checks the measure logic against members whose answers were worked out BY HAND.

Run with:   python test_measures.py        (prints a readable check table)
       or:  python -m pytest test_measures.py

It builds a tiny dataset containing only the 4 hand-check members from
generate_data.py, runs it through the SAME cleaning + measure code the
dashboard uses, and compares each result with the expected answer.
"""

import csv
import tempfile
from datetime import date
from pathlib import Path

from data_cleaning import age_on, load_all
from generate_data import (EXTRACT_COLUMNS, HAND_CHECK_MEMBERS, ROSTER_COLUMNS, ExtractWriter,
                           write_hand_check_rows)
from measures import CLOSED, EXCLUDED, OPEN, evaluate

# (member, measure) -> (expected status, text the reason must contain, why - worked by hand)
EXPECTED = {
    # Member 1: Grace Okafor, born 03/22/1970 -> age 55 on 12/31/2025. Diabetic (E11.9, 2025).
    ("99900000001", "GSD"): (CLOSED, "7.1% on 2025-09-20",
        "2025 A1cs: 9.4 (Feb), 7.1 (Sep). Most recent = 7.1 < 8. The 6.5 from Nov 2024 is ignored."),
    ("99900000001", "EED"): (CLOSED, "2024-08-01",
        "No 2025 eye exam, but 2023F (no retinopathy) in 2024 counts."),
    ("99900000001", "KED"): (OPEN, "7 days apart",
        "eGFR 3/3/2025 OK; albumin 3/3 and creatinine 3/10 are 7 days apart (limit 4) -> no uACR."),
    ("99900000001", "BCS-E"): (OPEN, "No mammogram",
        "Female, 55 (in 40-74); no mammogram rows at all."),
    ("99900000001", "COL-E"): (OPEN, "FOBT on 2024-06-01",
        "Age 55 (45-75). Only an FOBT from 2024; FOBT must be in 2025."),
    ("99900000001", "CCS-E"): (CLOSED, "2025-04-04",
        "Female, 55 (21-64). Pap 4/4/2025 is within 2023-2025."),
    # Member 2: Walter Brennan, born 12/31/1958 -> turns 67 ON 12/31/2025. Hypertensive (I10, 2024).
    ("99900000002", "CBP"): (OPEN, "148/92 on 2025-06-03",
        "Most recent 2025 date = 6/3 with 152/95 and 148/92 -> lowest of each = 148/92 -> not <140/90. "
        "The 118/76 is from 2026 so it is ignored."),
    ("99900000002", "COL-E"): (CLOSED, "Colonoscopy on 2016-03-01",
        "Colonoscopy look-back is 2016-2025 (10 years); 3/1/2016 is inside it."),
    # Member 3: Nadia Haddad, born 07/01/1990 -> age 35.
    ("99900000003", "CCS-E"): (OPEN, "before age 30",
        "Pap 11/30/2022 is before 1/1/2023 (3-year window). HPV 6/15/2020 is before 2021 AND she was 29."),
    # Member 4: Arne Lindqvist, born 1951 -> age 74. Diabetic + hypertensive, palliative care Oct 2025.
    ("99900000004", "GSD"): (EXCLUDED, "Palliative", "Palliative care (Z51.5) in 2025 excludes him."),
    ("99900000004", "CBP"): (EXCLUDED, "Palliative", "Same exclusion."),
    ("99900000004", "EED"): (EXCLUDED, "Palliative", "Same exclusion."),
    ("99900000004", "KED"): (EXCLUDED, "Palliative", "Same exclusion."),
    ("99900000004", "COL-E"): (EXCLUDED, "Palliative", "Age 74 is in 45-75 but excluded."),
}
# Measures each member must NOT appear in (not eligible)
NOT_ELIGIBLE = {
    "99900000001": {"CBP"},                                   # no hypertension diagnosis
    "99900000002": {"GSD", "EED", "KED", "BCS-E", "CCS-E"},   # not diabetic; male
    "99900000003": {"GSD", "CBP", "EED", "KED", "BCS-E", "COL-E"},  # age 35
    "99900000004": {"BCS-E", "CCS-E"},                        # male
}


def build_hand_check_dataset(folder, drop_palliative=False):
    import random
    w = ExtractWriter(random.Random(0))
    write_hand_check_rows(w)
    rows = [r for r in w.rows if not (drop_palliative and r["Measure Identifier"] == "Palliative Care")]
    with open(Path(folder) / "members.csv", "w", newline="") as f:
        cw = csv.DictWriter(f, fieldnames=ROSTER_COLUMNS)
        cw.writeheader()
        cw.writerows(HAND_CHECK_MEMBERS)
    with open(Path(folder) / "clinical_extract.csv", "w", newline="") as f:
        cw = csv.DictWriter(f, fieldnames=EXTRACT_COLUMNS)
        cw.writeheader()
        cw.writerows(rows)


def run_hand_checks(drop_palliative=False):
    with tempfile.TemporaryDirectory() as tmp:
        build_hand_check_dataset(tmp, drop_palliative)
        members, clinical, log = load_all(tmp)
        return members, evaluate(members, clinical), log


def test_hand_checked_members():
    _, results, _ = run_hand_checks()
    for (key, measure), (status, snippet, _why) in EXPECTED.items():
        row = results[(results.MemberKey == key) & (results.Measure == measure)]
        assert len(row) == 1, f"{key} {measure}: expected to be eligible"
        assert row.iloc[0]["Status"] == status, f"{key} {measure}: {row.iloc[0]['Status']} != {status}"
        assert snippet in row.iloc[0]["Reason"], f"{key} {measure}: reason '{row.iloc[0]['Reason']}'"


def test_not_eligible():
    _, results, _ = run_hand_checks()
    for key, measures in NOT_ELIGIBLE.items():
        present = set(results[results.MemberKey == key]["Measure"])
        assert not (present & measures), f"{key} should not be in {present & measures}"


def test_ages_as_of_dec_31():
    members, _, _ = run_hand_checks()
    ages = dict(zip(members.MemberKey, members.Age))
    assert ages == {"99900000001": 55, "99900000002": 67, "99900000003": 35, "99900000004": 74}
    assert age_on(date(1958, 12, 31)) == 67      # birthday ON the anchor date counts
    assert age_on(date(1990, 7, 1), date(2020, 6, 15)) == 29   # not 30 yet at HPV test


def test_missing_a1c_value_is_an_open_gap():
    """Without the palliative exclusion, member 4's blank A1c must be an open gap (NCQA)."""
    _, results, _ = run_hand_checks(drop_palliative=True)
    row = results[(results.MemberKey == "99900000004") & (results.Measure == "GSD")].iloc[0]
    assert row["Status"] == OPEN and "no result value" in row["Reason"]


def test_duplicate_row_logged():
    _, _, log = run_hand_checks()
    assert (log["Issue"] == "Duplicate row").sum() == 1   # member 1's repeated A1c row


if __name__ == "__main__":
    _, results, _ = run_hand_checks()
    print(f"{'Member':<12} {'Measure':<6} {'Expected':<9} {'Actual':<9} Result")
    failures = 0
    for (key, measure), (status, snippet, why) in EXPECTED.items():
        row = results[(results.MemberKey == key) & (results.Measure == measure)].iloc[0]
        ok = row["Status"] == status and snippet in row["Reason"]
        failures += not ok
        print(f"{key:<12} {measure:<6} {status:<9} {row['Status']:<9} {'PASS' if ok else 'FAIL'}")
        print(f"{'':<12} reason : {row['Reason']}\n{'':<12} by hand: {why}\n")
    for t in (test_not_eligible, test_ages_as_of_dec_31, test_missing_a1c_value_is_an_open_gap,
              test_duplicate_row_logged):
        try:
            t()
            print(f"PASS  {t.__name__}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {t.__name__}: {e}")
    print("\nALL CHECKS PASSED" if not failures else f"\n{failures} CHECK(S) FAILED")
