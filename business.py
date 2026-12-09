"""
business.py - calculations for the Business view (quality director, provider relations).

Kept separate from app.py so the arithmetic can be tested like the measure rules:
  * attribute()          - which provider each member belongs to
  * gaps_to_goal()       - closures needed to reach a target rate, per measure
  * provider_scorecard() - open gaps and compliance rate by attributed provider
  (the outreach priority score lives in priority.py, settings in priority_settings.py)
"""

import math

import pandas as pd

from measures import CLOSED, EXCLUDED, MEASURES, NOT_ENROLLED, OPEN

UNATTRIBUTED = "Unattributed"
DEFAULT_TARGET = 70



def attribute(results, clinical):
    """Attributed provider = the PCP (PCP Flag = Yes) on the member's most recent visit.
    Members with no PCP visit on file are 'Unattributed'."""
    pcp = (clinical[clinical["PCP Flag"].str.upper() == "YES"]
           .sort_values("DOS").groupby("MemberKey").last()[["Provider", "Provider NPI"]]
           .rename(columns={"Provider": "Attributed PCP", "Provider NPI": "PCP NPI"}))
    out = results.merge(pcp, left_on="MemberKey", right_index=True, how="left")
    out["Attributed PCP"] = out["Attributed PCP"].fillna(UNATTRIBUTED)
    out["PCP NPI"] = out["PCP NPI"].fillna("")
    return out


def gaps_to_goal(results, targets):
    """targets: {measure: target rate in %}. Closures needed = ceil(target x eligible) - closed."""
    rows = []
    for code, name in MEASURES.items():
        r = results[results["Measure"] == code]
        closed, open_ = int((r["Status"] == CLOSED).sum()), int((r["Status"] == OPEN).sum())
        eligible = closed + open_
        target = float(targets.get(code, DEFAULT_TARGET))
        needed_total = math.ceil(round(target / 100 * eligible, 6))   # round() avoids 0.7*100 = 70.0000001
        additional = max(0, needed_total - closed)
        if additional == 0:
            status = "✅ Target met"
        elif additional <= open_:
            status = f"Close {additional} of {open_} open gaps"
        else:
            status = "❌ Not reachable (not enough open gaps)"
        rows.append({"Measure": code, "Measure name": name, "Eligible": eligible, "Closed": closed,
                     "Open gaps": open_, "Current rate": closed / eligible if eligible else None,
                     "Target rate": target / 100, "Closed needed at target": needed_total,
                     "Additional closures needed": additional, "Status": status})
    return pd.DataFrame(rows)


def provider_scorecard(attributed):
    """One row per attributed provider (plus Unattributed)."""
    rows = []
    for (prov, npi), g in attributed.groupby(["Attributed PCP", "PCP NPI"], dropna=False):
        closed, open_ = int((g["Status"] == CLOSED).sum()), int((g["Status"] == OPEN).sum())
        rows.append({"Provider": prov, "NPI": npi or "-", "Members": g["MemberKey"].nunique(),
                     "Members with open gaps": g.loc[g["Status"] == OPEN, "MemberKey"].nunique(),
                     "Open gaps": open_, "Closed": closed,
                     "Excluded": int((g["Status"] == EXCLUDED).sum()),
                     "Not eligible: enrollment": int((g["Status"] == NOT_ENROLLED).sum()),
                     "Compliance rate": closed / (closed + open_) if closed + open_ else None})
    return pd.DataFrame(rows).sort_values("Open gaps", ascending=False).reset_index(drop=True)


def provider_measure_rates(attributed):
    """Provider x measure compliance rate (for the 'by measure' breakdown)."""
    def rate(g):
        c, o = (g["Status"] == CLOSED).sum(), (g["Status"] == OPEN).sum()
        return round(100 * c / (c + o)) if c + o else None
    pivot = attributed.groupby(["Attributed PCP", "Measure"]).apply(rate, include_groups=False).unstack()
    return pivot.reindex(columns=list(MEASURES))
