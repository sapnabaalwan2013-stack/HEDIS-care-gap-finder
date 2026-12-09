"""
priority.py - the explainable outreach priority score (Business view > Priority worklist).

All weights, ratings and thresholds come from priority_settings.py; the scoring rules are
described at the top of that file. Kept separate from app.py so it can be tested.

  score_gaps()     one row per OPEN gap: the five factor values (0-1), points per factor, gap score,
                   suggested next action and flags
  score_members()  one row per member: member score and points per factor (always adds up)
  fairness()       top-N members vs all members with open gaps, by age group, sex and attribution
"""

import math
from datetime import date

import pandas as pd

import priority_settings as S
from business import UNATTRIBUTED
from measures import CLOSED, MEASURES, OPEN


def normalised_weights(weights):
    """Slider values -> percentages that add up to 100 (all zero -> equal weights)."""
    total = sum(max(0.0, float(weights.get(f, 0))) for f in S.FACTORS)
    if total == 0:
        return {f: 100 / len(S.FACTORS) for f in S.FACTORS}
    return {f: 100 * max(0.0, float(weights.get(f, 0))) / total for f in S.FACTORS}


def measure_rates(results):
    rates = {}
    for code in MEASURES:
        r = results[results["Measure"] == code]
        closed, open_ = (r["Status"] == CLOSED).sum(), (r["Status"] == OPEN).sum()
        rates[code] = closed / (closed + open_) if closed + open_ else None
    return rates


def risk_level(measure, value, reason):
    """'high' / 'uncontrolled' / 'unknown' / 'screening' from the gap's latest result."""
    if measure == "GSD":
        v = value or {}
        if v.get("A1c") is not None:
            if v["A1c"] > S.A1C_HIGH_RISK:
                return "high"
            return "uncontrolled"                  # open GSD gap with a value = 8.0 or higher
        if v.get("A1c band") == "3046F":
            return "high"                          # CPT II: HbA1c > 9%
        if v.get("A1c band") == "3052F":
            return "uncontrolled"                  # CPT II: 8-9%
        return "unknown"
    if measure == "CBP":
        v = value or {}
        sbp, dbp = v.get("SBP"), v.get("DBP")
        if sbp is not None or dbp is not None:
            if (sbp or 0) >= S.BP_HIGH_RISK[0] or (dbp or 0) >= S.BP_HIGH_RISK[1]:
                return "high"
            return "uncontrolled"
        if v.get("text"):                          # CPT II only (e.g. 140+/<90)
            return "uncontrolled"
        return "unknown"
    return "screening"


def next_action(measure, risk, reason):
    actions = S.NEXT_ACTIONS[measure]
    if measure == "GSD" and "no result value" in reason:
        return actions["no_result"]
    if measure == "KED":
        if reason.startswith("eGFR"):          # eGFR done; uACR missing or its two tests too far apart
            return actions["no_uacr"]
        if reason.startswith("uACR"):          # uACR done; eGFR missing
            return actions["no_egfr"]
    return actions.get(risk, actions["default"])


def score_gaps(results, targets, weights, ease=None, lead_days=None, as_of=S.DEFAULT_AS_OF):
    """results: measure results with 'Attributed PCP' (business.attribute).
    targets: {measure: target %}. weights: {factor: slider value}. Returns one row per open gap."""
    ease = {**S.EASE, **(ease or {})}
    lead_days = {**S.LEAD_DAYS, **(lead_days or {})}
    w = normalised_weights(weights)
    rates = measure_rates(results)
    days_left = max(0, (S.YEAR_END - as_of).days)
    rows = []
    for _, g in results[results["Status"] == OPEN].iterrows():
        m = g["Measure"]
        target = float(targets.get(m, 70)) / 100
        rate = rates[m] or 0.0
        shortfall = max(0.0, target - rate)
        risk = risk_level(m, g["Result value"], g["Reason"])
        lead = lead_days[m]
        too_late = lead > days_left
        v = {
            "star": S.STAR_WEIGHTS[m] / S.MAX_STAR_WEIGHT,
            "distance": min(1.0, shortfall / S.DISTANCE_FULL_AT),
            "ease": (min(5, max(1, ease[m])) - 1) / 4,
            "risk": S.RISK_VALUES[risk],
            "time": 0.0 if too_late else min(1.0, lead / days_left) if days_left else 0.0,
        }
        pts = {f: w[f] * v[f] for f in S.FACTORS}
        flags = []
        if too_late:
            flags.append(f"Too late for {S.YEAR_END.year}: needs ~{lead} days, {days_left} left")
        if risk == "high":
            flags.append("High clinical risk")
        rows.append({
            "MemberKey": g["MemberKey"], "Name": g["Name"], "Age": g["Age"], "Gender": g["Gender"],
            "Attributed PCP": g["Attributed PCP"], "Measure": m, "Reason": g["Reason"],
            "Risk level": risk, "Next action": next_action(m, risk, g["Reason"]),
            **{f"v_{f}": v[f] for f in S.FACTORS},
            **{f"pts_{f}": pts[f] for f in S.FACTORS},
            "Gap score": sum(pts.values()), "Flags": "; ".join(flags),
        })
    cols = (["MemberKey", "Name", "Age", "Gender", "Attributed PCP", "Measure", "Reason", "Risk level",
             "Next action"] + [f"v_{f}" for f in S.FACTORS] + [f"pts_{f}" for f in S.FACTORS]
            + ["Gap score", "Flags"])
    return pd.DataFrame(rows, columns=cols)


def score_members(gaps):
    """Member score = best gap score + each other open gap adds EXTRA_GAP_SHARE (20%) of its
    score, scaled by the room left below 100:  best + 0.2 x sum(other gaps) x (100 - best) / 100.
    So more gaps always raise the score, it never reaches 100, and members never tie at a cap.
    Each factor's points are combined the same way, so the breakdown adds up to the member score."""
    out = []
    for key, g in gaps.groupby("MemberKey"):
        g = g.sort_values("Gap score", ascending=False)
        best = g["Gap score"].iloc[0]
        extra = S.EXTRA_GAP_SHARE * (100 - best) / 100
        share = [1.0] + [extra] * (len(g) - 1)
        pts = {f: sum(s * p for s, p in zip(share, g[f"pts_{f}"])) for f in S.FACTORS}
        first = g.iloc[0]
        out.append({
            "MemberKey": key, "Member": first["Name"], "Age": first["Age"], "Gender": first["Gender"],
            "Attributed PCP": first["Attributed PCP"], "Open gaps": len(g),
            "Open measures": ", ".join(g["Measure"]),
            "Member score": sum(pts.values()),
            **{S.FACTOR_LABELS[f]: pts[f] for f in S.FACTORS},
            "Top action": first["Next action"], "Top gap": first["Measure"],
            "High-risk gaps": int((g["Risk level"] == "high").sum()),
        })
    df = pd.DataFrame(out)
    if df.empty:
        return df
    df = df.sort_values(["Member score", "Open gaps", "Member"], ascending=[False, False, True])
    df.insert(0, "Rank", range(1, len(df) + 1))
    return df.reset_index(drop=True)


def age_group(age):
    if pd.isna(age):
        return "Unknown"
    a = int(age)
    return "Under 45" if a < 45 else "45-64" if a < 65 else "65-74" if a < 75 else "75+"


def fairness(member_scores, top_n=S.FAIRNESS_TOP_N):
    """Share of the top-N members vs. all members with open gaps, by age group, sex, attribution.
    A difference of 10+ percentage points is flagged for review."""
    if member_scores.empty:
        return pd.DataFrame()
    df = member_scores.assign(**{
        "Age group": member_scores["Age"].map(age_group),
        "Sex": member_scores["Gender"].replace("", "Unknown").map({"F": "Female", "M": "Male"}).fillna("Unknown"),
        "Attributed provider": member_scores["Attributed PCP"].map(lambda p: "No" if p == UNATTRIBUTED else "Yes"),
    })
    top = df.head(top_n)
    rows = []
    for dim in ("Age group", "Sex", "Attributed provider"):
        for val in sorted(df[dim].unique(), key=str):
            all_share = (df[dim] == val).mean()
            top_share = (top[dim] == val).mean()
            diff = 100 * (top_share - all_share)
            rows.append({"Group": dim, "Value": val,
                         f"Top {min(top_n, len(df))} (n)": int((top[dim] == val).sum()),
                         f"Top {min(top_n, len(df))} %": 100 * top_share,
                         f"All with open gaps (n)": int((df[dim] == val).sum()),
                         "All with open gaps %": 100 * all_share,
                         "Difference (pts)": diff,
                         "Check": "⚠️ Review" if abs(diff) >= 10 else "OK"})
    return pd.DataFrame(rows)
