"""
rule_tests.py - runs the hand-built rule-test members through the real measure engine.

The test members live in test_data/ (never in the dashboard's main dataset, except
members 99900000001-08, which are also embedded there; see test_data/TEST_MEMBERS.csv).
Each member has a hand-worked expected result for EVERY measure in
test_data/expected_results.csv, including "Not eligible". Used by:
  * test_measures.py (automated test: every row must pass)
  * app.py (Tech view > Rule tests: the pass/fail table)
"""

from pathlib import Path

import pandas as pd

from data_cleaning import load_all
from measures import MEASURES, evaluate

TEST_DIR = Path(__file__).parent / "test_data"
NOT_ELIGIBLE = "Not eligible"


def load_fixture():
    return load_all(TEST_DIR, members_file="rule_test_members.csv", extract_file="rule_test_extract.csv",
                    supplement_files=(), enrollment_file="rule_test_enrollment.csv")


def run_rule_tests():
    """One row per (test member, measure): expected vs actual status and reason, and Pass/Fail."""
    members, clinical, _, _ = load_fixture()
    results = evaluate(members, clinical)
    expected = pd.read_csv(TEST_DIR / "expected_results.csv", dtype=str, keep_default_na=False)
    actual = results.set_index(["MemberKey", "Measure"])
    names = dict(zip(members["MemberKey"], members["Name"]))
    rows = []
    for _, e in expected.iterrows():
        key = (e["MemberKey"], e["Measure"])
        if key in actual.index:
            a = actual.loc[key]
            status, reason = a["Status"], a["Reason"]
        else:
            status, reason = NOT_ELIGIBLE, "Not in the measure's denominator"
        passed = status == e["Expected status"] and e["Reason must contain"] in reason
        rows.append({"Result": "✅ Pass" if passed else "❌ Fail", "Measure": e["Measure"],
                     "MemberKey": e["MemberKey"], "Test member": names.get(e["MemberKey"], "?"),
                     "Expected": e["Expected status"], "Actual": status,
                     "Expected reason contains": e["Reason must contain"], "Actual reason": reason,
                     "What it tests": e["What it tests"], "Passed": passed})
    out = pd.DataFrame(rows)
    out["Measure"] = pd.Categorical(out["Measure"], categories=list(MEASURES), ordered=True)
    return out.sort_values(["Measure", "Expected", "MemberKey"]).reset_index(drop=True)


if __name__ == "__main__":
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 70)
    r = run_rule_tests()
    print(r[~r["Passed"]].drop(columns=["Passed"]).to_string() if (~r["Passed"]).any() else "all pass")
    print(f"{r['Passed'].sum()} of {len(r)} passed")
