# test_data/: hand-built TEST members (not real, not part of the dashboard's population)

This folder holds the **rule-test fixture**: a small, separate dataset of test members, each
built by hand to check one HEDIS rule or edge case, with the expected result worked out by hand.

| File | What it is |
|---|---|
| `TEST_MEMBERS.csv` | **Registry of every test member**: ID, name, where it lives, when it was added, what it tests. Any new test member must be added here. |
| `rule_test_members.csv` | Roster of the 40 test members (same layout as `data/members.csv`) |
| `rule_test_extract.csv` | Their clinical rows (same 29-column layout as `data/clinical_extract.csv`) |
| `rule_test_enrollment.csv` | Their coverage spans (same layout as `data/enrollment.csv`); continuous except the enrollment test members |
| `priority_test_members.csv`, `priority_test_extract.csv`, `priority_test_enrollment.csv` | 5 members (`99700000001`–`05`) whose **priority ranking** is obvious; `test_measures.py` checks they rank 1-5 under every preset |
| `expected_results.csv` | Hand-worked expected status for **every member × every measure** (280 rows), including "Not eligible" and "Not eligible: enrollment" |

**ID conventions**

- `99900000001`–`08`: also embedded in the main dataset (`data/`), so they can be looked up in
  the dashboard. Their rows here are exact copies of their rows there.
- `99700000001`–`05`: priority-ranking test members; exist **only** here.
- `99800000001`–`32`: exist **only** here. They never appear in the dashboard's counts.
- Fixture rows use `TST-` tracking numbers.

**How it's checked:** `rule_tests.py` loads this folder with the same cleaning and measure code
as the dashboard and compares every result to `expected_results.csv`. `python test_measures.py`
fails if any row fails; the dashboard's **Tech view → Rule tests** shows the same pass/fail table.

The main dataset in `data/` is **frozen**: `generate_data.py` will not overwrite it unless run
with `--force`.
