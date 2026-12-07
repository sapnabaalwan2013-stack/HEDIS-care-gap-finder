"""
test_measures.py - automated checks for the HEDIS dashboard.

Run with:   python test_measures.py            (readable report; exits 1 if anything fails)
            python test_measures.py --explain  (also prints step-by-step explanations for
                                                3 members per measure from the main dataset)
       or:  python -m pytest test_measures.py

What is checked
  1. RULE TESTS - every hand-built test member in test_data/ against its hand-worked
     expected result for every measure (test_data/expected_results.csv, via rule_tests.py).
  2. Explanations - each "Explain this result" trace agrees with its result, shows the
     actual values, and names the data source of the evidence.
  3. Data loading - rejected rows (bad date, missing value, unknown code, duplicate,
     unknown member) and the frozen dataset.
  4. Business view arithmetic - gaps to goal, provider attribution, priority score.
"""

import sys
from datetime import date
from pathlib import Path

import pandas as pd

from business import (POINTS_NO_ACTIVITY, POINTS_OUT_OF_CONTROL, POINTS_PER_OPEN_GAP, UNATTRIBUTED,
                      attribute, gaps_to_goal, priority_list, provider_scorecard)
from data_cleaning import age_on, load_all
from measures import (CLOSED, EXCLUDED, FAIL, NOT_CHECKED, OPEN, PASS, SKIPPED, bcs_reporting_groups,
                      evaluate)
from rule_tests import load_fixture, run_rule_tests

ROOT = Path(__file__).parent

# Three members per measure (one Closed, one Open, one Excluded) for the --explain printout,
# taken from the main dataset. Random members were verified by reading their raw rows.
EXPLAIN_EXAMPLES = {
    "GSD": ["99900000001", "71318781663", "99900000004"],
    "CBP": ["75058622703", "99900000002", "99900000008"],
    "EED": ["99900000001", "99900000008", "99900000004"],
    "KED": ["59471026618", "99900000001", "99900000008"],
    "BCS-E": ["99900000006", "99900000001", "99900000005"],
    "COL-E": ["99900000002", "99900000001", "99900000004"],
    "CCS-E": ["99900000007", "99900000003", "20047127759"],
}


def fixture_results():
    members, clinical, log, rejected = load_fixture()
    return members, clinical, evaluate(members, clinical), log, rejected


def get(results, key, measure):
    return results[(results.MemberKey == key) & (results.Measure == measure)].iloc[0]


# ------------------------------------------------------------------ 1. rule tests
def test_rule_tests_all_pass():
    r = run_rule_tests()
    failed = r[~r["Passed"]]
    assert failed.empty, "\n" + failed[["Measure", "Test member", "Expected", "Actual", "Actual reason"]].to_string()
    # every measure has at least one Closed, Open and Excluded expectation
    for measure, g in r.groupby("Measure", observed=True):
        assert {CLOSED, OPEN, EXCLUDED} <= set(g["Expected"]), f"{measure} lacks a status case"


def test_ages_as_of_dec_31():
    members, *_ = load_fixture()
    ages = dict(zip(members.MemberKey, members.Age))
    assert ages["99900000002"] == 67 and ages["99800000003"] == 76 and ages["99800000013"] == 44
    assert age_on(date(1958, 12, 31)) == 67                     # birthday ON the anchor date counts
    assert age_on(date(1990, 7, 1), date(2020, 6, 15)) == 29    # not 30 yet at HPV test


# ------------------------------------------------------------------ 2. explanations
def test_explanation_steps_match_result():
    """Closed = a numerator Pass; Open = a numerator Fail; Excluded = an exclusion Fail and
    the numerator skipped. No eligible member ever fails a denominator step."""
    _, _, results, _, _ = fixture_results()
    for _, r in results.iterrows():
        outcomes = {(s["Stage"][:2], s["Outcome"]) for s in r["Steps"]}
        assert ("1.", FAIL) not in outcomes
        if r["Status"] == CLOSED:
            assert ("2.", FAIL) not in outcomes and ("3.", PASS) in outcomes
        elif r["Status"] == OPEN:   # KED needs BOTH tests, so a Pass + a Fail can still be Open
            assert ("2.", FAIL) not in outcomes and ("3.", FAIL) in outcomes
        else:
            assert ("2.", FAIL) in outcomes and ("3.", SKIPPED) in outcomes


def test_explanation_shows_values_and_data_sources():
    _, _, results, _, _ = fixture_results()
    gsd = " | ".join(s["Data found"] for s in get(results, "99900000001", "GSD")["Steps"])
    assert "2025-09-20 = 7.1% [EHR/chart + Lab feed]" in gsd
    assert "E11.9 on 2025-01-15 (EHR-0000001 · Claims)" in gsd
    cbp = " | ".join(s["Data found"] for s in get(results, "99900000002", "CBP")["Steps"])
    assert "systolic 148, 152; diastolic 92, 95" in cbp and "[source: EHR/chart]" in cbp
    ked = " | ".join(s["Data found"] for s in get(results, "99800000007", "KED")["Steps"])
    assert "80047 on 2025-02-02" in ked and "Lab feed" in ked
    assert any(s["Outcome"] == NOT_CHECKED for s in get(results, "99900000002", "CBP")["Steps"])


def test_excluded_rows_have_reason_and_evidence_date():
    _, _, results, _, _ = fixture_results()
    ex = results[results.Status == EXCLUDED]
    assert len(ex) and ex["Evidence date"].notna().all()
    assert str(get(results, "99900000004", "GSD")["Evidence date"]) == "2025-10-02"


def test_bcs_reporting_groups():
    _, _, results, _, _ = fixture_results()
    groups = bcs_reporting_groups(results).set_index("Age group")
    # 42-51: Park 45 + Test Age 44 (closed), Test Hysterectomy 47 + Test CBP Latest Controlled 50 (open)
    # 52-74: Okafor 55, Test CPT II 55, Test KED LOINC 57, Test Mammo Day Before 74 (all open);
    #        Mensah 63 + Test Hospice 66 excluded
    assert groups.loc["42-51", ["Eligible", "Closed"]].tolist() == [4, 2]
    assert groups.loc["52-74", ["Eligible", "Closed", "Excluded"]].tolist() == [4, 0, 2]
    assert groups.loc["Total (42-74)", "Eligible"] == 8


# ------------------------------------------------------------------ 3. data loading
def test_rejected_records_main_dataset():
    _, _, _, rejected = load_all()
    counts = rejected["Category"].value_counts().to_dict()
    assert counts == {"Duplicate": 13, "Unknown code": 7, "Missing value": 4, "Unknown member": 2,
                      "Bad date": 1}
    bad = rejected[rejected["Category"] == "Bad date"].iloc[0]
    assert bad["DOS (as received)"] == "13/45/2025" and bad["SourceTrackingNumber"] == "EHR-0000256"
    assert (rejected[rejected["Category"] == "Unknown code"]["ICD10DxPri"] == "I1O").all()


def test_duplicate_in_fixture_is_rejected():
    _, _, _, _, rejected = fixture_results()
    dup = rejected[rejected["Category"] == "Duplicate"]
    assert len(dup) == 1 and dup.iloc[0]["MemberKey"] == "99900000001"


def test_every_row_has_a_data_source():
    _, clinical, _, _ = load_all()
    assert set(clinical["Data Source"]) == {"Claims", "Lab feed", "EHR/chart"}


def test_dataset_is_frozen():
    """generate_data.py must refuse to overwrite data/ without --force, and the frozen
    dataset must keep its known size."""
    import generate_data
    before = (ROOT / "data" / "clinical_extract.csv").read_bytes()
    generate_data.main()                                   # no --force: must do nothing
    assert (ROOT / "data" / "clinical_extract.csv").read_bytes() == before
    members, clinical, _, rejected = load_all()
    assert len(members) == 408 and len(clinical) + len(rejected) == 2332


# ------------------------------------------------------------------ 4. business view
def test_gaps_to_goal_arithmetic():
    _, _, results, _, _ = fixture_results()
    g = gaps_to_goal(results, {"GSD": 70, "CBP": 50}).set_index("Measure")
    # GSD in fixture: closed = Okafor, Novak, CPT II only, KED LOINC (4); open = Latest High,
    # KED Pair, A1c No Result (3) -> eligible 7; 70% of 7 = 4.9 -> 5 needed -> 1 more
    assert g.loc["GSD", ["Eligible", "Closed", "Closed needed at target", "Additional closures needed"]].tolist() == [7, 4, 5, 1]
    # CBP: closed 2, open 1 -> 50% of 3 = 1.5 -> 2 needed -> already met
    assert g.loc["CBP", "Additional closures needed"] == 0 and "met" in g.loc["CBP", "Status"]


def test_provider_attribution_and_scorecard():
    _, clinical, results, _, _ = fixture_results()
    att = attribute(results, clinical)
    # Test, Mammo Day Before Window has only radiology + lab rows -> no PCP -> Unattributed
    assert set(att.loc[att.MemberKey == "99800000011", "Attributed PCP"]) == {UNATTRIBUTED}
    card = provider_scorecard(att)
    assert card["Open gaps"].sum() == (results["Status"] == OPEN).sum()
    assert UNATTRIBUTED in set(card["Provider"])


def test_priority_score():
    _, clinical, results, _, _ = fixture_results()
    p = priority_list(attribute(results, clinical), clinical).set_index("MemberKey")
    # Test, GSD Latest High: 4 open gaps (GSD out of control at 9.2%) -> 4x10 + 1x5 = 45
    assert p.loc["99800000001", "Open gaps"] == 4 and p.loc["99800000001", "Out-of-control results"] == 1
    assert p.loc["99800000001", "Priority score"] == 4 * POINTS_PER_OPEN_GAP + POINTS_OUT_OF_CONTROL
    # Nadia Haddad: 1 open gap, no 2025 data -> 10 + 3 = 13
    assert p.loc["99900000003", "Priority score"] == POINTS_PER_OPEN_GAP + POINTS_NO_ACTIVITY
    assert p["Rank"].tolist() == list(range(1, len(p) + 1))


# ------------------------------------------------------------------ report
def print_explanations():
    members, clinical, _, _ = load_all()
    results = evaluate(members, clinical)
    icon = {PASS: "PASS", FAIL: "FAIL", SKIPPED: "SKIP", NOT_CHECKED: "N/C "}
    for measure, keys in EXPLAIN_EXAMPLES.items():
        print("=" * 100)
        for key in keys:
            r = get(results, key, measure)
            print(f"\n{measure} | {r['Name']} ({key}), age {r['Age']}  ->  {r['Status'].upper()}: {r['Reason']}")
            for s in r["Steps"]:
                print(f"   [{icon[s['Outcome']]}] {s['Stage'][3:]:<11} {s['Check']}")
                print(f"   {'':<18}{s['Data found']}")


TESTS = [test_rule_tests_all_pass, test_ages_as_of_dec_31, test_explanation_steps_match_result,
         test_explanation_shows_values_and_data_sources, test_excluded_rows_have_reason_and_evidence_date,
         test_bcs_reporting_groups, test_rejected_records_main_dataset, test_duplicate_in_fixture_is_rejected,
         test_every_row_has_a_data_source, test_dataset_is_frozen, test_gaps_to_goal_arithmetic,
         test_provider_attribution_and_scorecard, test_priority_score]

if __name__ == "__main__":
    pd.set_option("display.width", 220)
    pd.set_option("display.max_colwidth", 60)
    rules = run_rule_tests()
    print(f"RULE TESTS: {rules['Passed'].sum()} of {len(rules)} passed "
          f"({rules['MemberKey'].nunique()} test members x 7 measures)\n")
    summary = (rules.groupby(["Measure", "Expected"], observed=True)["Passed"]
               .agg(["sum", "count"]).unstack(fill_value=0))
    print(summary.to_string(), "\n")
    failures = 0
    for t in TESTS:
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
