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

import priority as PR
import priority_settings as PS
from business import UNATTRIBUTED, attribute, gaps_to_goal, provider_scorecard
from data_cleaning import age_on, load_all
from measures import (CLOSED, EXCLUDED, FAIL, NOT_CHECKED, NOT_ENROLLED, OPEN, PASS, SKIPPED,
                      bcs_reporting_groups, evaluate)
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
    the numerator skipped; Not eligible: enrollment = the enrollment step (and only it) fails and
    everything after it is skipped. Otherwise no denominator step fails."""
    _, _, results, _, _ = fixture_results()
    for _, r in results.iterrows():
        outcomes = {(s["Stage"][:2], s["Outcome"]) for s in r["Steps"]}
        denom_fails = [s["Check"] for s in r["Steps"] if s["Stage"].startswith("1.") and s["Outcome"] == FAIL]
        if r["Status"] == NOT_ENROLLED:
            assert len(denom_fails) == 1 and denom_fails[0].startswith("Continuous enrollment")
            assert ("2.", SKIPPED) in outcomes and ("3.", SKIPPED) in outcomes
            continue
        assert not denom_fails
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


def test_enrollment_step_in_explanation():
    _, _, results, _, _ = fixture_results()
    step = lambda key, m: next(s for s in get(results, key, m)["Steps"] if s["Check"].startswith("Continuous"))
    ok = step("99800000016", "GSD")       # 30-day gap: allowed
    assert ok["Outcome"] == PASS and "2025-08-01 to 2025-08-30 (30 days)" in ok["Data found"]
    bad = step("99800000017", "GSD")      # 60-day gap
    assert bad["Outcome"] == FAIL and "(60 days)" in bad["Data found"]
    # each measure uses its own window: the 2024-only gap passes GSD but fails COL-E
    assert step("99800000020", "GSD")["Outcome"] == PASS and step("99800000020", "COL-E")["Outcome"] == FAIL
    assert "2023-10-01 to 2025-12-31" in step("99800000021", "BCS-E")["Check"]


def test_excluded_rows_have_reason_and_evidence_date():
    _, _, results, _, _ = fixture_results()
    ex = results[results.Status == EXCLUDED]
    assert len(ex) and ex["Evidence date"].notna().all()
    assert str(get(results, "99900000004", "GSD")["Evidence date"]) == "2025-10-02"


def test_bcs_reporting_groups():
    _, _, results, _, _ = fixture_results()
    groups = bcs_reporting_groups(results).set_index("Age group")
    # 42-51 closed: Park 45, Test Age 44. Open: Test Hysterectomy 47, Test CBP Latest Controlled 50,
    #   Test EED Two Enucleations 50, Test GSD GMI 50. Not enrolled: Test Left Plan 45, Test No Record 50.
    # 52-74 open: Okafor 55, Test CPT II 55, Test KED LOINC 57, Test Mammo Day Before 74, Test Gap 30 Days 53,
    #   Test Left Mastectomy Only 58. Excluded: Mensah 63, Test Hospice 66, Test Right+Left 60.
    #   Not enrolled: Test Gap 2024 Only 55, Test Gap Oct 2023 60.
    assert groups.loc["42-51", ["Eligible", "Closed", "Not enrolled"]].tolist() == [6, 2, 2]
    assert groups.loc["52-74", ["Eligible", "Closed", "Excluded", "Not enrolled"]].tolist() == [6, 0, 3, 2]
    assert groups.loc["Total (42-74)", "Eligible"] == 12


# ------------------------------------------------------------------ 3. data loading
def test_rejected_records_main_dataset():
    _, _, _, rejected = load_all()
    clinical_rej = rejected[rejected["File"] == "clinical_extract.csv"]
    counts = clinical_rej["Category"].value_counts().to_dict()
    assert counts == {"Duplicate": 13, "Unknown code": 7, "Missing value": 4, "Unknown member": 2,
                      "Bad date": 1}
    # enrollment spans that end before they start
    enroll_rej = rejected[rejected["File"] == "enrollment.csv"]
    assert len(enroll_rej) == 8 and set(enroll_rej["Category"]) == {"Bad date"}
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
    clinical_rejected = rejected[rejected["File"] != "enrollment.csv"]
    # frozen extract 2,332 rows + 117 approved second hypertension visits (Dec 2026 supplement)
    assert len(members) == 408 and len(clinical) + len(clinical_rejected) == 2332 + 117
    assert sum(1 for _ in open(ROOT / "data" / "enrollment.csv")) - 1 == 475


# ------------------------------------------------------------------ 4. business view
def test_gaps_to_goal_arithmetic():
    _, _, results, _, _ = fixture_results()
    g = gaps_to_goal(results, {"GSD": 70, "CBP": 50}).set_index("Measure")
    # GSD in fixture: closed = Okafor, Novak, CPT II Only, KED LOINC, Gap 30 Days, Gap 2024 Only, GMI (7);
    # open = Latest High, KED Pair, A1c No Result, Two Enucleations, One Enucleation, Dialysis CPT (6);
    # the 3 members who fail enrollment are outside -> eligible 13; 70% of 13 = 9.1 -> 10 -> 3 more
    assert g.loc["GSD", ["Eligible", "Closed", "Closed needed at target", "Additional closures needed"]].tolist() == [13, 7, 10, 3]
    # CBP: closed 2 (Latest Controlled, CPT II Only), open 2 (Brennan, BP Before 2nd Dx) -> 50% of 4 = 2 -> met
    assert g.loc["CBP", "Additional closures needed"] == 0 and "met" in g.loc["CBP", "Status"]


def test_provider_attribution_and_scorecard():
    _, clinical, results, _, _ = fixture_results()
    att = attribute(results, clinical)
    # Test, Mammo Day Before Window has only radiology + lab rows -> no PCP -> Unattributed
    assert set(att.loc[att.MemberKey == "99800000011", "Attributed PCP"]) == {UNATTRIBUTED}
    card = provider_scorecard(att)
    assert card["Open gaps"].sum() == (results["Status"] == OPEN).sum()
    assert UNATTRIBUTED in set(card["Provider"])


# ------------------------------------------------------------------ 5. outreach priority score
# Five hand-built members (test_data/priority_test_*.csv) whose correct order is obvious:
PRIORITY_ORDER = [
    "99700000001",   # HbA1c 10.5 AND BP 172/104 (both triple-weighted, high risk) + 3 more gaps
    "99700000002",   # HbA1c 9.6 only: one triple-weighted, high-risk gap
    "99700000003",   # woman 67: mammogram + colorectal screening gaps (Star weight 1 each)
    "99700000004",   # woman 45: mammogram gap only
    "99700000005",   # woman 35: cervical screening only (not a Star measure)
]
TARGETS_70 = {m: 70 for m in PS.STAR_WEIGHTS}


def priority_fixture():
    members, clinical, _, _ = load_all(ROOT / "test_data", members_file="priority_test_members.csv",
                                       extract_file="priority_test_extract.csv", supplement_files=(),
                                       enrollment_file="priority_test_enrollment.csv")
    return attribute(evaluate(members, clinical), clinical)


def test_priority_ranking_order_every_preset():
    res = priority_fixture()
    for preset, weights in PS.PRESETS.items():
        ms = PR.score_members(PR.score_gaps(res, TARGETS_70, weights))
        assert ms["MemberKey"].tolist() == PRIORITY_ORDER, f"{preset}: {ms['MemberKey'].tolist()}"
        scores = ms["Member score"].tolist()     # strictly decreasing: the order isn't a tie-break
        assert all(a > b for a, b in zip(scores, scores[1:])), f"{preset}: {scores}"


def test_priority_scores_by_hand():
    """Default weights 30/20/20/20/10, as of 10/1/2025 (91 days left).
    Member 4, mammogram gap: star 1/3 x 30 = 10; mammogram rate 1 of 3 -> 37 points below 70%
    -> distance maxed = 20; ease 3 -> 0.5 x 20 = 10; risk 0; time 30/91 x 10 = 3.30 -> 43.30."""
    ms = PR.score_members(PR.score_gaps(priority_fixture(), TARGETS_70, PS.PRESETS[PS.DEFAULT_PRESET]))
    s = ms.set_index("MemberKey")["Member score"]
    assert abs(s["99700000004"] - (10 + 20 + 10 + 0 + 10 * 30 / 91)) < 1e-9
    # Member 5, cervical: star 0; rate 2 of 3 -> 3.33 points below -> 0.111 x 20 = 2.22; ease 2 -> 5; time 3.30
    assert abs(s["99700000005"] - (0 + 20 * (0.7 - 2 / 3) / 0.30 + 5 + 10 * 30 / 91)) < 1e-9


def test_priority_breakdown_adds_up_and_stays_in_range():
    res = fixture_results()[2].pipe(lambda r: attribute(r, fixture_results()[1]))
    for weights in PS.PRESETS.values():
        gaps = PR.score_gaps(res, TARGETS_70, weights)
        assert gaps["Gap score"].between(0, 100).all()
        ms = PR.score_members(gaps)
        parts = ms[[PS.FACTOR_LABELS[f] for f in PS.FACTORS]].sum(axis=1)
        assert ((parts - ms["Member score"]).abs() < 1e-9).all()
        assert ms["Member score"].between(0, 100).all() and (ms["Member score"] < 100).all()


def test_priority_single_factor_weight():
    """All weight on clinical risk: gap score = 100 x risk value (HbA1c 10.5 and BP 172/104 = 100)."""
    gaps = PR.score_gaps(priority_fixture(), TARGETS_70, {"risk": 1}).set_index(["MemberKey", "Measure"])
    assert gaps.loc[("99700000001", "GSD"), "Gap score"] == 100
    assert gaps.loc[("99700000001", "CBP"), "Gap score"] == 100
    assert gaps.loc[("99700000001", "EED"), "Gap score"] == 0
    assert gaps.loc[("99700000001", "GSD"), "Next action"].startswith("Urgent")


def test_priority_time_left():
    """As of 12/15/2025 (16 days left): colonoscopy-type gaps (60 days) can't finish -> time 0 + flag;
    a BP recheck (7 days) still can -> time 7/16."""
    gaps = PR.score_gaps(priority_fixture(), TARGETS_70, PS.PRESETS[PS.DEFAULT_PRESET],
                         as_of=date(2025, 12, 15)).set_index(["MemberKey", "Measure"])
    col = gaps.loc[("99700000001", "COL-E")]
    assert col["v_time"] == 0 and "Too late" in col["Flags"]
    assert abs(gaps.loc[("99700000001", "CBP"), "v_time"] - 7 / 16) < 1e-9


def test_fairness_table():
    ms = PR.score_members(PR.score_gaps(priority_fixture(), TARGETS_70, PS.PRESETS[PS.DEFAULT_PRESET]))
    f = PR.fairness(ms, top_n=2)
    for group, g in f.groupby("Group"):
        assert g["Top 2 (n)"].sum() == 2 and g["All with open gaps (n)"].sum() == 5
    # top 2 = member 1 (man) + member 2 (woman) -> men are 50% of the top 2 but 20% of all 5
    assert f.set_index(["Group", "Value"]).loc[("Sex", "Male"), "Top 2 %"] == 50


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
         test_explanation_shows_values_and_data_sources, test_enrollment_step_in_explanation,
         test_excluded_rows_have_reason_and_evidence_date,
         test_bcs_reporting_groups, test_rejected_records_main_dataset, test_duplicate_in_fixture_is_rejected,
         test_every_row_has_a_data_source, test_dataset_is_frozen, test_gaps_to_goal_arithmetic,
         test_provider_attribution_and_scorecard, test_priority_ranking_order_every_preset,
         test_priority_scores_by_hand, test_priority_breakdown_adds_up_and_stays_in_range,
         test_priority_single_factor_weight, test_priority_time_left, test_fairness_table]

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
