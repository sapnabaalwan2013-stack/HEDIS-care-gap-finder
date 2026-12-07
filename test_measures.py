"""
test_measures.py - checks the measure logic against members whose answers were worked out BY HAND.

Run with:   python test_measures.py            (prints a readable check table)
            python test_measures.py --explain  (also prints the step-by-step explanation
                                                for 3 members per measure)
       or:  python -m pytest test_measures.py

The hand checks build a tiny dataset containing only the 8 hand-check members from
generate_data.py and run it through the SAME cleaning + measure code the
dashboard uses, then compare each result with the expected answer.
"""

import csv
import random
import sys
import tempfile
from datetime import date
from pathlib import Path

from data_cleaning import age_on, load_all
from generate_data import (EXTRACT_COLUMNS, HAND_CHECK_MEMBERS, ROSTER_COLUMNS, ExtractWriter,
                           write_hand_check_rows, write_more_hand_check_rows)
from measures import (CLOSED, EXCLUDED, FAIL, NOT_CHECKED, OPEN, PASS, SKIPPED,
                      bcs_reporting_groups, evaluate)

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
        "Female, 55 (in 42-74, reporting group 52-74); no mammogram rows at all."),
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
    # Member 5: Abena Mensah, born 1962 -> age 63. Bilateral mastectomy history (Z90.13, 2019).
    ("99900000005", "BCS-E"): (EXCLUDED, "mastectomy (Z90.13) on 2019-03-04",
        "Bilateral mastectomy any time before 12/31/2025 excludes her from BCS-E."),
    ("99900000005", "COL-E"): (CLOSED, "Colonoscopy on 2020-09-14",
        "Colonoscopy 45378 in 2020 is inside 2016-2025."),
    # Member 6: Mei Park, born 04/10/1980 -> age 45 (BCS-E group 42-51).
    ("99900000006", "BCS-E"): (CLOSED, "Mammogram on 2023-10-01",
        "10/1/2023 is the FIRST day of the look-back, so it counts; the 2021 one does not."),
    # Member 7: Lucia Romero, born 06/30/1984 -> age 41.
    ("99900000007", "CCS-E"): (CLOSED, "HPV test on 2024-08-15",
        "Age 41 (>=30). HPV 8/15/2024 at age 40 is inside 2021-2025."),
    # Member 8: Peter Novak, born 1960 -> age 65. Diabetic + hypertensive, ESRD (N18.6) and dialysis.
    ("99900000008", "GSD"): (CLOSED, "6.9% on 2025-05-05",
        "ESRD does not exclude from GSD; A1c 6.9 < 8."),
    ("99900000008", "CBP"): (EXCLUDED, "ESRD/dialysis (N18.6) on 2023-06-12",
        "NCQA: ESRD/dialysis excludes from CBP even though his BP 128/78 is controlled."),
    ("99900000008", "KED"): (EXCLUDED, "ESRD/dialysis",
        "NCQA: ESRD/dialysis excludes from KED (kidney testing is not meaningful)."),
    ("99900000008", "EED"): (OPEN, "No eye exam",
        "ESRD does not exclude from EED; no eye exam on file."),
}
# Measures each member must NOT appear in (not eligible)
NOT_ELIGIBLE = {
    "99900000001": {"CBP"},                                   # no hypertension diagnosis
    "99900000002": {"GSD", "EED", "KED", "BCS-E", "CCS-E"},   # not diabetic; male
    "99900000003": {"GSD", "CBP", "EED", "KED", "BCS-E", "COL-E"},  # age 35
    "99900000004": {"BCS-E", "CCS-E"},                        # male
    "99900000007": {"BCS-E", "COL-E"},     # age 41: below BCS-E 42-74 (had a 2025 mammogram!)
    "99900000008": {"BCS-E", "CCS-E"},                        # male
}

# Three members per measure (one Closed, one Open, one Excluded) for the --explain printout.
# Hand-check members where possible; random members verified by reading their raw rows.
EXPLAIN_EXAMPLES = {
    "GSD": ["99900000001", "71318781663", "99900000004"],    # Okafor, Reyes (random), Lindqvist
    "CBP": ["75058622703", "99900000002", "99900000008"],    # Patel E. (random), Brennan, Novak
    "EED": ["99900000001", "99900000008", "99900000004"],    # Okafor, Novak, Lindqvist
    "KED": ["59471026618", "99900000001", "99900000008"],    # Haddad O. (random), Okafor, Novak
    "BCS-E": ["99900000006", "99900000001", "99900000005"],  # Park, Okafor, Mensah
    "COL-E": ["99900000002", "99900000001", "99900000004"],  # Brennan, Okafor, Lindqvist
    "CCS-E": ["99900000007", "99900000003", "20047127759"],  # Romero, Haddad N., Taylor (random)
}


def build_hand_check_dataset(folder, drop_palliative=False):
    w = ExtractWriter(random.Random(0))
    write_hand_check_rows(w)
    write_more_hand_check_rows(w)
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


def get(results, key, measure):
    return results[(results.MemberKey == key) & (results.Measure == measure)].iloc[0]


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
    assert ages == {"99900000001": 55, "99900000002": 67, "99900000003": 35, "99900000004": 74,
                    "99900000005": 63, "99900000006": 45, "99900000007": 41, "99900000008": 65}
    assert age_on(date(1958, 12, 31)) == 67      # birthday ON the anchor date counts
    assert age_on(date(1990, 7, 1), date(2020, 6, 15)) == 29   # not 30 yet at HPV test


def test_missing_a1c_value_is_an_open_gap():
    """Without the palliative exclusion, member 4's blank A1c must be an open gap (NCQA)."""
    _, results, _ = run_hand_checks(drop_palliative=True)
    row = get(results, "99900000004", "GSD")
    assert row["Status"] == OPEN and "no result value" in row["Reason"]


def test_duplicate_row_logged():
    _, _, log = run_hand_checks()
    assert (log["Issue"] == "Duplicate row").sum() == 1   # member 1's repeated A1c row


def test_excluded_rows_have_reason_and_evidence_date():
    _, results, _ = run_hand_checks()
    ex = results[results.Status == EXCLUDED]
    assert len(ex) and ex["Evidence date"].notna().all()
    assert str(get(results, "99900000004", "GSD")["Evidence date"]) == "2025-10-02"


def test_explanation_steps_match_result():
    """The trace must agree with the status: Closed = a numerator Pass; Open = a numerator Fail;
    Excluded = an exclusion Fail and the numerator skipped."""
    _, results, _ = run_hand_checks()
    for _, r in results.iterrows():
        outcomes = {(s["Stage"][:2], s["Outcome"]) for s in r["Steps"]}
        assert ("1.", FAIL) not in outcomes                         # eligible = all denominator pass
        if r["Status"] == CLOSED:
            assert ("2.", FAIL) not in outcomes and ("3.", PASS) in outcomes
        elif r["Status"] == OPEN:   # KED needs BOTH tests, so a Pass + a Fail can still be Open
            assert ("2.", FAIL) not in outcomes and ("3.", FAIL) in outcomes
        else:
            assert ("2.", FAIL) in outcomes and ("3.", SKIPPED) in outcomes


def test_explanation_shows_actual_values():
    _, results, _ = run_hand_checks()
    gsd_steps = " | ".join(s["Data found"] for s in get(results, "99900000001", "GSD")["Steps"])
    assert "2025-02-10 = 9.4%" in gsd_steps and "2025-09-20 = 7.1%" in gsd_steps
    assert "ignored before 2025: 2024-11-01 = 6.5%" in gsd_steps
    cbp_steps = " | ".join(s["Data found"] for s in get(results, "99900000002", "CBP")["Steps"])
    assert "systolic 148, 152; diastolic 92, 95" in cbp_steps
    assert "ignored after 2025: 2026-01-15" in cbp_steps
    # 66+ frailty exclusion is shown as Not checked (no claims data), never silently skipped
    assert any(s["Outcome"] == NOT_CHECKED for s in get(results, "99900000002", "CBP")["Steps"])


def test_bcs_reporting_groups():
    _, results, _ = run_hand_checks()
    groups = bcs_reporting_groups(results).set_index("Age group")
    # Okafor (55, open) + Park (45, closed); Mensah (63) excluded; Romero (41) not eligible
    assert groups.loc["42-51", "Eligible"] == 1 and groups.loc["42-51", "Closed"] == 1
    assert groups.loc["52-74", "Eligible"] == 1 and groups.loc["52-74", "Excluded"] == 1
    assert groups.loc["Total (42-74)", "Eligible"] == 2


def print_explanations():
    members, clinical, _ = load_all()
    results = evaluate(members, clinical)
    icon = {PASS: "PASS", FAIL: "FAIL", SKIPPED: "SKIP", NOT_CHECKED: "N/C "}
    for measure, keys in EXPLAIN_EXAMPLES.items():
        print("=" * 100)
        for key in keys:
            r = get(results, key, measure)
            group = f", group {r['Reporting group']}" if r["Reporting group"] else ""
            print(f"\n{measure} | {r['Name']} ({key}), age {r['Age']}{group}  ->  {r['Status'].upper()}: "
                  f"{r['Reason']}")
            for s in r["Steps"]:
                print(f"   [{icon[s['Outcome']]}] {s['Stage'][3:]:<11} {s['Check']}")
                print(f"   {'':<18}{s['Data found']}")
    print("=" * 100)


if __name__ == "__main__":
    _, results, _ = run_hand_checks()
    print(f"{'Member':<12} {'Measure':<6} {'Expected':<9} {'Actual':<9} Result")
    failures = 0
    for (key, measure), (status, snippet, why) in EXPECTED.items():
        row = get(results, key, measure)
        ok = row["Status"] == status and snippet in row["Reason"]
        failures += not ok
        print(f"{key:<12} {measure:<6} {status:<9} {row['Status']:<9} {'PASS' if ok else 'FAIL'}")
        print(f"{'':<12} reason : {row['Reason']}\n{'':<12} by hand: {why}\n")
    for t in (test_not_eligible, test_ages_as_of_dec_31, test_missing_a1c_value_is_an_open_gap,
              test_duplicate_row_logged, test_excluded_rows_have_reason_and_evidence_date,
              test_explanation_steps_match_result, test_explanation_shows_actual_values,
              test_bcs_reporting_groups):
        try:
            t()
            print(f"PASS  {t.__name__}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {t.__name__}: {e}")
    print("\nALL CHECKS PASSED" if not failures else f"\n{failures} CHECK(S) FAILED")
    if "--explain" in sys.argv:
        print_explanations()
    sys.exit(1 if failures else 0)
