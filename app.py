"""
app.py - the Streamlit dashboard.

Run locally with:   streamlit run app.py

How Streamlit works, in one paragraph: this is an ordinary Python script. Each
st.something(...) call draws a piece of the web page (a title, a table, a
filter). Whenever the user clicks or changes anything, Streamlit re-runs this
whole file from top to bottom. Three helpers make that work:
  * @st.cache_data   - the slow part (loading + scoring data) runs once and is reused
  * st.session_state - the app's short-term memory between re-runs (e.g. which
                       measure and status the user drilled into)
  * on_click=...     - a small function that runs when a button is clicked, before
                       the page is redrawn (used by the clickable tile counts)
"""

import importlib
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

# Streamlit Cloud re-runs app.py after a redeploy but can keep the OLD versions of the helper
# modules in memory, so app.py and its helpers stop matching (e.g. "not enough values to unpack").
# Reloading them here, in dependency order, keeps every file on the same version.
# Each module is refreshed BEFORE anything that imports it is loaded.
for _name in ("data_cleaning", "generate_data", "measures", "business", "rule_tests",
              "priority_settings", "priority"):
    if _name in sys.modules:
        importlib.reload(sys.modules[_name])
    else:
        importlib.import_module(_name)

import priority as PR
import priority_settings as PS
from business import (DEFAULT_TARGET, UNATTRIBUTED, attribute, gaps_to_goal, provider_measure_rates,
                      provider_scorecard)
from data_cleaning import MEASUREMENT_YEAR, load_all
from generate_data import data_source_for
from rule_tests import run_rule_tests
from measures import (BCS_LOOKBACK_START, CLOSED, ENROLLMENT_WINDOWS, EXCLUDED, FAIL, MAX_GAP_DAYS, MEASURES,
                      NOT_CHECKED, NOT_ENROLLED, OPEN, PASS,
                      SKIPPED, bcs_reporting_groups, compliance_summary, evaluate)

DATA_DIR = Path(__file__).parent / "data"
ALL = "All"
STATUS_ICON = {OPEN: "🔴", CLOSED: "🟢", EXCLUDED: "⚪", NOT_ENROLLED: "⚫"}
STEP_ICON = {PASS: "✅", FAIL: "❌", SKIPPED: "⏭️", NOT_CHECKED: "⚠️"}

st.set_page_config(page_title="HEDIS Care Gap Dashboard", page_icon="🩺", layout="wide")


# ----------------------------------------------------------------- data (cached)
@st.cache_data
def load_and_score():
    # The dataset is frozen: it is never regenerated here. If it is missing, stop and say so.
    if not (DATA_DIR / "clinical_extract.csv").exists():
        st.error("data/clinical_extract.csv is missing. The dataset is frozen and is not regenerated "
                 "automatically; restore it from the repository.")
        st.stop()
    members, clinical, quality_log, rejected = load_all(DATA_DIR)
    # Outreach needs a "who to call": attributed PCP = PCP on the member's most recent visit
    results = attribute(evaluate(members, clinical), clinical)
    results["Evidence date"] = pd.to_datetime(results["Evidence date"])   # blank shows as empty
    return members, clinical, results, quality_log, rejected


@st.cache_data
def cached_rule_tests():
    return run_rule_tests()


members, clinical, results, quality_log, rejected = load_and_score()

# ----------------------------------------------------------------- drill-down memory
st.session_state.setdefault("dd_measure", ALL)
st.session_state.setdefault("dd_status", OPEN)


def drill(measure, status):
    """Runs when a tile count is clicked: remember the choice, then Streamlit redraws."""
    st.session_state["dd_measure"] = measure
    st.session_state["dd_status"] = status


# ----------------------------------------------------------------- header + sidebar
st.title("HEDIS Care Gap Dashboard")
st.caption(f"Measurement year {MEASUREMENT_YEAR} · ages as of 12/31/{MEASUREMENT_YEAR} · "
           f"{len(members):,} members on roster · {len(clinical):,} usable clinical rows · "
           "synthetic data, no real patients")

with st.sidebar:
    st.header("Search")
    search = st.text_input("Member name or ID", placeholder="e.g. Okafor or 99900000001")
    st.divider()
    st.markdown("**How to use**\n\n"
                "1. Click a count under any measure tile (or use the selectors above the table).\n"
                "2. Click a row in the table to see **Explain this result**.\n"
                "3. Download the outreach list of open gaps.")
    st.divider()
    st.caption("**Compliance rate** = Closed ÷ (Closed + Open). Members who fail continuous enrollment "
               "and excluded members (hospice, palliative "
               "care, mastectomy, ESRD, etc.) are removed from the denominator, as in HEDIS.\n\n"
               "🔴 Open gap · 🟢 Closed · ⚪ Excluded · ⚫ Not eligible: enrollment (coverage gaps; "
               "not the same as an exclusion)")


def apply_search(df):
    q = search.strip().lower()
    if not q:
        return df
    return df[df["Name"].str.lower().str.contains(q, regex=False) | df["MemberKey"].str.contains(q, regex=False)]


# ----------------------------------------------------------------- clickable measure tiles
summary = compliance_summary(results)
st.subheader("Compliance rate by measure")
st.caption("Click a count under any tile to list those members.")
tiles = st.columns(len(summary))
for tile, (_, s) in zip(tiles, summary.iterrows()):
    with tile.container(border=True):
        rate = "–" if s["Rate"] is None else f"{s['Rate']:.0%}"
        st.metric(label=s["Measure"], value=rate, help=s["Measure name"])
        st.caption(f"{s['Closed']} of {s['Eligible']} closed")
        for status, count, word in ((OPEN, s["Open gaps"], "open"), (CLOSED, s["Closed"], "closed"),
                                    (EXCLUDED, s["Excluded"], "excluded"),
                                    (NOT_ENROLLED, s["Not enrolled"], "not enrolled")):
            st.button(f"{STATUS_ICON[status]} {count} {word}", key=f"tile_{s['Measure']}_{word.replace(' ', '_')}",
                      on_click=drill, args=(s["Measure"], status), type="tertiary")


# ----------------------------------------------------------------- explanation panel
def render_explanation(row):
    """Step-by-step checklist of how one member-measure result was decided."""
    with st.container(border=True):
        st.markdown(f"#### Explain this result: {row['Name']} · {row['Measure']} "
                    f"({MEASURES[row['Measure']]})")
        label = {EXCLUDED: "Exclusion reason", NOT_ENROLLED: "Enrollment reason"}.get(row["Status"], "Reason")
        evidence = "" if pd.isna(row["Evidence date"]) else f" · evidence date **{row['Evidence date']:%Y-%m-%d}**"
        group = f" · BCS-E reporting group **{row['Reporting group']}**" if row["Reporting group"] else ""
        st.markdown(f"**Result: {STATUS_ICON[row['Status']]} {row['Status']}** · {label}: {row['Reason']}"
                    f"{evidence}{group}")
        st.caption(f"Member {row['MemberKey']} · age {row['Age']} on 12/31/{MEASUREMENT_YEAR} · gender "
                   f"{row['Gender'] or 'unknown'}.  ✅ Pass = this step lets the member count / meets the "
                   "requirement · ❌ Fail = stops here (not eligible, excluded, or requirement not met) · "
                   "⏭️ Not evaluated · ⚠️ Not checked (data not in the extract)")

        stage_text = {"1. Denominator": "Step 1 · Is the member in the measure? (denominator)",
                      "2. Exclusion": "Step 2 · Is anything excluding them? (exclusions)",
                      "3. Numerator": "Step 3 · Is there qualifying evidence? (numerator)"}
        current = None
        for step in row["Steps"]:
            if step["Stage"] != current:
                current = step["Stage"]
                st.markdown(f"**{stage_text[current]}**")
            st.markdown(f"{STEP_ICON[step['Outcome']]} **{step['Outcome']}** · {step['Check']}  \n"
                        f"<span style='margin-left:2.1em;color:gray'>Data found: {step['Data found']}</span>",
                        unsafe_allow_html=True)

        st.caption("🔗 **Data lineage:** every piece of evidence above names its source feed "
                   "(**Claims**, **Lab feed** or **EHR/chart**) and its SourceTrackingNumber.")
        mrows = clinical[clinical["MemberKey"] == row["MemberKey"]].sort_values("DOS", ascending=False)
        by_source = ", ".join(f"{k} {v}" for k, v in mrows["Data Source"].value_counts().items())
        with st.expander(f"Source rows for this member ({len(mrows)}{': ' + by_source if by_source else ''}): "
                         "trace any step back to the extract"):
            if mrows.empty:
                st.write("No clinical rows received for this member.")
            else:
                st.dataframe(mrows[["SourceTrackingNumber", "Data Source", "DOS", "Measure Identifier", "CPT",
                                    "ICD10", "LOINC", "SNOMED", "A1c", "SBP", "DBP", "Provider"]],
                             hide_index=True, width="stretch",
                             column_config={"DOS": st.column_config.DateColumn("Date of service",
                                                                               format="YYYY-MM-DD")})


def gap_table(df, key, show_measure=True, max_height=440):
    """Selectable table. The Reason column sizes itself to the longest reason shown, so every
    reason is readable in full (the grid cannot wrap text); the table is only as tall as its rows."""
    excluded_only = len(df) > 0 and (df["Status"] == EXCLUDED).all()
    enrollment_only = len(df) > 0 and (df["Status"] == NOT_ENROLLED).all()
    cols = ["Name", "MemberKey", "Age"] + (["Measure"] if show_measure else []) + \
           ["Status", "Reason", "Evidence date"]
    if (df["Measure"] == "BCS-E").any():
        cols.append("Reporting group")
    cols.append("Attributed PCP")
    shown = df.assign(Status=df["Status"].map(lambda s: f"{STATUS_ICON[s]} {s}"))[cols]
    longest = int(df["Reason"].str.len().max()) if len(df) else 30
    reason_width = min(max(320, int(longest * 6.2) + 40), 820)     # ~6px per character
    height = min(max_height, 38 + 36 * max(len(df), 1) + 2)
    event = st.dataframe(
        shown, key=key, on_select="rerun", selection_mode="single-row", hide_index=True,
        width="stretch", height=height, row_height=36,
        column_config={
            "Name": st.column_config.TextColumn("Name", pinned=True),
            "MemberKey": st.column_config.TextColumn("Member ID", width=110),
            "Age": st.column_config.NumberColumn("Age", width="small"),
            "Measure": st.column_config.TextColumn("Measure", width="small"),
            "Status": st.column_config.TextColumn("Status", width=200 if (df["Status"] == NOT_ENROLLED).any() else 120),
            "Reason": st.column_config.TextColumn("Exclusion reason" if excluded_only else
                                                  "Enrollment reason" if enrollment_only else "Reason",
                                                  width=reason_width),
            "Evidence date": st.column_config.DateColumn(
                "Exclusion evidence date" if excluded_only else "Evidence date", format="YYYY-MM-DD"),
            "Reporting group": st.column_config.TextColumn("BCS-E group", width="small"),
        },
    )
    picked = event.selection.rows if event and event.selection else []
    return df.iloc[picked[0]] if picked and picked[0] < len(df) else None


tab_gaps, tab_member, tab_business, tab_tech, tab_rules = st.tabs(
    ["📋 Drill-down & explain", "👤 Member detail", "💼 Business view", "🛠️ Tech view", "📖 Measure rules"])

# ----------------------------------------------------------------- tab 1: drill-down
with tab_gaps:
    c1, c2 = st.columns([1, 2])
    measure_options = [ALL] + list(MEASURES)
    c1.selectbox("Measure", measure_options, key="dd_measure",
                 format_func=lambda c: "All measures" if c == ALL else f"{c}: {MEASURES[c]}")
    in_measure = results if st.session_state["dd_measure"] == ALL else \
        results[results["Measure"] == st.session_state["dd_measure"]]
    in_measure = apply_search(in_measure)
    counts = in_measure["Status"].value_counts()
    c2.segmented_control(
        "Status", [OPEN, CLOSED, EXCLUDED, NOT_ENROLLED, ALL], key="dd_status", selection_mode="single",
        format_func=lambda s: f"All ({len(in_measure)})" if s == ALL
        else f"{STATUS_ICON[s]} {'Not enrolled' if s == NOT_ENROLLED else s} ({counts.get(s, 0)})")
    status = st.session_state["dd_status"] or ALL     # clicking the active pill clears it -> All
    measure = st.session_state["dd_measure"]
    view = in_measure if status == ALL else in_measure[in_measure["Status"] == status]
    view = view.sort_values(["Measure", "Name"]).reset_index(drop=True)

    if measure == "BCS-E":
        st.markdown("**BCS-E: NCQA MY2025 reporting groups** (women 42-74 on 12/31/2025; mammogram "
                    f"{BCS_LOOKBACK_START:%m/%d/%Y}-12/31/{MEASUREMENT_YEAR})")
        groups = bcs_reporting_groups(results)
        gcols = st.columns(len(groups))
        for gcol, (_, g) in zip(gcols, groups.iterrows()):
            gcol.metric(f"Ages {g['Age group']}", "–" if g["Rate"] is None else f"{g['Rate']:.0%}",
                        border=True)
            gcol.caption(f"{g['Closed']} of {g['Eligible']} closed · {g['Open gaps']} open · "
                         f"{g['Excluded']} excluded · {g['Not enrolled']} not enrolled")

    title = "All measures" if measure == ALL else f"{measure}: {MEASURES[measure]}"
    st.markdown(f"**{len(view):,} rows** · {title} · status: {status}"
                + (f" · search: “{search.strip()}”" if search.strip() else "")
                + " · *click a row to explain it*")
    selected = gap_table(view, key=f"gaps_{measure}_{status}_{search.strip()}", show_measure=measure == ALL)

    outreach = in_measure[in_measure["Status"] == OPEN]
    outreach_cols = ["MemberKey", "Name", "Age", "Gender", "Measure", "Measure name", "Reason",
                     "Evidence date", "Attributed PCP", "PCP NPI"]
    csv_df = outreach[outreach_cols].sort_values(["Attributed PCP", "Name"]).copy()
    csv_df["Evidence date"] = csv_df["Evidence date"].dt.strftime("%Y-%m-%d")
    st.download_button(
        label=f"⬇️ Download outreach list (CSV): {len(outreach):,} open gaps"
              + ("" if measure == ALL else f" for {measure}"),
        data=csv_df.to_csv(index=False).encode("utf-8"),
        file_name=f"hedis_outreach_list_MY{MEASUREMENT_YEAR}"
                  + ("" if measure == ALL else f"_{measure}") + ".csv",
        mime="text/csv", disabled=outreach.empty,
        help="Open gaps for the selected measure (and search), sorted by PCP.",
    )

    if selected is not None:
        render_explanation(selected)
    else:
        st.info("👆 Select a row (click it) to see **Explain this result**: every denominator, exclusion "
                "and numerator check, with the actual codes, values and dates.")

# ----------------------------------------------------------------- tab 2: member detail
with tab_member:
    options = members.sort_values("Name")
    if search.strip():
        hits = apply_search(options)
        options = hits if len(hits) else options
    labels = {r.MemberKey: f"{r.Name}  ({r.MemberKey})" for r in options.itertuples()}
    keys = list(labels)
    default = keys.index("99900000001") if "99900000001" in keys else 0
    key = st.selectbox("Choose a member", keys, index=default, format_func=lambda k: labels[k])

    m = members[members["MemberKey"] == key].iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Member", m["Name"])
    c2.metric("Date of birth", m["DOB"].isoformat() if m["DOB"] else "Missing")
    c3.metric(f"Age on 12/31/{MEASUREMENT_YEAR}", "Unknown" if pd.isna(m["Age"]) else int(m["Age"]))
    c4.metric("Gender", m["Gender"] or "Unknown")

    st.markdown("##### Measure status · *click a row to explain it*")
    mres = results[results["MemberKey"] == key].reset_index(drop=True)
    if mres.empty:
        st.info("This member is not in the denominator for any of the measures "
                "(check age, gender and diagnoses).")
    else:
        picked = gap_table(mres, key=f"member_{key}")
        if picked is not None:
            render_explanation(picked)

    st.markdown("##### All clinical rows on file")
    mrows = clinical[clinical["MemberKey"] == key].sort_values("DOS", ascending=False)
    if mrows.empty:
        st.warning("No clinical data received for this member, so every eligible measure is an open gap.")
    else:
        mrows = mrows.assign(**{"In MY": mrows["DOS"].apply(lambda d: "✓" if d.year == MEASUREMENT_YEAR else "")})
        show = ["DOS", "In MY", "Measure Identifier", "CPT", "ICD10", "LOINC", "SNOMED", "A1c", "SBP",
                "DBP", "Provider", "Provider Type", "SourceTrackingNumber"]
        st.dataframe(mrows[show], hide_index=True, width="stretch",
                     column_config={"DOS": st.column_config.DateColumn("Date of service", format="YYYY-MM-DD"),
                                    "In MY": st.column_config.TextColumn(f"In {MEASUREMENT_YEAR}"),
                                    "SBP": st.column_config.NumberColumn("BP sys", format="%d"),
                                    "DBP": st.column_config.NumberColumn("BP dia", format="%d")})

    mlog = quality_log[quality_log["MemberKey"] == key]
    if len(mlog):
        st.markdown("##### Data quality notes for this member")
        st.dataframe(mlog, hide_index=True, width="stretch")

# ----------------------------------------------------------------- tab 3: business view
PCT = st.column_config.NumberColumn(format="%.1f%%")


def as_pct(df, cols):
    """Rates are stored as fractions (0.506); show them as percentages (50.6%)."""
    out = df.copy()
    for c in cols:
        out[c] = out[c] * 100
    return out

with tab_business:
    st.caption("For the quality director and provider relations. All numbers use the same results as the "
               "tiles above; excluded members and members who fail continuous enrollment are outside every rate.")
    b_goal, b_prov, b_prio = st.tabs(["🎯 Gaps to goal", "🩺 Provider scorecard", "📌 Priority worklist"])

    with b_goal:
        st.markdown("**How many more gap closures does each measure need to hit its target?** "
                    "Edit any target in the left table; the right table updates.")
        targets_in = pd.DataFrame({"Measure": list(MEASURES), "Target %": [DEFAULT_TARGET] * len(MEASURES)})
        left, right = st.columns([1, 3])
        with left:
            edited = st.data_editor(
                targets_in, key="targets_editor", hide_index=True, width="stretch", disabled=["Measure"],
                column_config={"Target %": st.column_config.NumberColumn(
                    "Target %", min_value=0, max_value=100, step=1, format="%d%%",
                    help=f"Target compliance rate (default {DEFAULT_TARGET}%)")})
            st.button("Reset all to 70%", on_click=lambda: st.session_state.pop("targets_editor", None))
        targets = dict(zip(edited["Measure"], edited["Target %"].fillna(DEFAULT_TARGET)))
        goal = gaps_to_goal(results, targets)
        with right:
            m1, m2 = st.columns(2)
            m1.metric("Total additional closures needed", f"{goal['Additional closures needed'].sum():,}",
                      border=True)
            m2.metric("Measures at or above target", f"{(goal['Additional closures needed'] == 0).sum()} of "
                      f"{len(goal)}", border=True)
            goal_view = as_pct(goal, ["Current rate", "Target rate"])[
                ["Measure", "Status", "Current rate", "Target rate", "Eligible", "Closed", "Open gaps",
                 "Closed needed at target", "Additional closures needed"]]
            st.dataframe(goal_view, hide_index=True, width="stretch",
                         column_config={"Current rate": PCT, "Target rate": PCT,
                                        "Closed needed at target": st.column_config.NumberColumn(
                                            help="Target × eligible members, rounded up"),
                                        "Additional closures needed": st.column_config.NumberColumn(
                                            help="Closed needed at target − already closed")})
        st.caption("Additional closures needed = (target rate × eligible members, rounded up) − members "
                   "already closed. Example: GSD has 83 eligible; 70% × 83 = 58.1 → 59; 42 are closed, "
                   "so 17 more are needed.")

    with b_prov:
        st.markdown("**Open gaps and compliance by attributed provider.** Click a column header to sort.")
        st.caption("Attribution: the PCP (PCP Flag = Yes) on the member's most recent visit in the extract. "
                   f"Members with no PCP visit on file are grouped under **{UNATTRIBUTED}**.")
        card = provider_scorecard(results)
        st.dataframe(as_pct(card, ["Compliance rate"]), hide_index=True, width="stretch",
                     column_config={"Compliance rate": PCT})
        st.markdown("**Download each provider's gap list** (open gaps only, one row per member and measure)")
        prov_cols = st.columns(len(card))
        for col, (_, prow) in zip(prov_cols, card.iterrows()):
            gaps = results[(results["Attributed PCP"] == prow["Provider"]) & (results["Status"] == OPEN)]
            out = gaps[["MemberKey", "Name", "Age", "Gender", "Measure", "Measure name", "Reason",
                        "Evidence date"]].sort_values(["Name", "Measure"]).copy()
            out["Evidence date"] = out["Evidence date"].dt.strftime("%Y-%m-%d")
            col.download_button(f"⬇️ {prow['Provider']} ({len(gaps)})", out.to_csv(index=False).encode(),
                                file_name=f"gap_list_{prow['Provider'].replace(' ', '_')}.csv",
                                mime="text/csv", key=f"dl_{prow['Provider']}", width="stretch")
        with st.expander("Compliance rate (%) by provider and measure"):
            st.dataframe(provider_measure_rates(results), width="stretch",
                         column_config={m: st.column_config.NumberColumn(m, format="%d%%") for m in MEASURES})

    with b_prio:
        st.markdown("**Outreach worklist ranked by an explainable priority score.** Every open gap gets "
                    "0–100 points from five factors; a member's score combines their gaps. Defaults come "
                    "from `priority_settings.py`; changes here last for this session.")

        # ---- settings: as-of date, presets, factor sliders
        for f in PS.FACTORS:
            st.session_state.setdefault(f"w_{f}", PS.PRESETS[PS.DEFAULT_PRESET][f])

        def apply_preset(name):
            for f in PS.FACTORS:
                st.session_state[f"w_{f}"] = PS.PRESETS[name][f]

        with st.container(border=True):
            s1, s2 = st.columns([1, 3])
            as_of = s1.date_input("Score as of", value=PS.DEFAULT_AS_OF, min_value=date(MEASUREMENT_YEAR, 1, 1),
                                  max_value=PS.YEAR_END, help="Drives the 'time left in year' factor only. "
                                  "Gap statuses still use all data received.")
            days_left = (PS.YEAR_END - as_of).days
            s1.caption(f"{days_left} days left in {MEASUREMENT_YEAR}")
            with s2:
                st.markdown("**Presets**")
                pcols = st.columns(len(PS.PRESETS))
                for col, name in zip(pcols, PS.PRESETS):
                    col.button(name, on_click=apply_preset, args=(name,), width="stretch", key=f"preset_{name}")
            sl = st.columns(len(PS.FACTORS))
            weights = {}
            for col, f in zip(sl, PS.FACTORS):
                weights[f] = col.slider(PS.FACTOR_LABELS[f], 0, 100, key=f"w_{f}")
            norm = PR.normalised_weights(weights)
            st.caption("Each factor's share of the 100 points: " + " · ".join(
                f"**{PS.FACTOR_LABELS[f]} {norm[f]:.0f}%**" for f in PS.FACTORS)
                + ". Sliders are relative, so they're rescaled to add up to 100.")
            with st.expander("Ease of closure, lead time and Star weight by measure (editable)"):
                ease_in = pd.DataFrame({
                    "Measure": list(MEASURES),
                    "Star weight": [PS.STAR_WEIGHTS[m] for m in MEASURES],
                    "Ease (1 hard – 5 easy)": [PS.EASE[m] for m in MEASURES],
                    "Lead days": [PS.LEAD_DAYS[m] for m in MEASURES],
                    "Star weight source": [PS.STAR_SOURCES[m] for m in MEASURES]})
                ease_ed = st.data_editor(
                    ease_in, key="ease_editor", hide_index=True, width="stretch",
                    disabled=["Measure", "Star weight", "Star weight source"],
                    column_config={
                        "Ease (1 hard – 5 easy)": st.column_config.NumberColumn(min_value=1, max_value=5, step=1),
                        "Lead days": st.column_config.NumberColumn(
                            min_value=1, max_value=365, step=1,
                            help="Typical days from outreach to a closed gap (used by the time factor)"),
                        "Star weight source": st.column_config.TextColumn(width="large")})
                st.caption("Star weights are CMS 2027 Star Ratings weights (measurement year 2025) and are "
                           "set in `priority_settings.py`, not here. CCS-E is not a Medicare Star measure.")
            ease = dict(zip(ease_ed["Measure"], ease_ed["Ease (1 hard – 5 easy)"].fillna(3).astype(int)))
            lead = dict(zip(ease_ed["Measure"], ease_ed["Lead days"].fillna(30).astype(int)))

        with st.expander("How the score works"):
            st.markdown(f"""
For each **open gap**, each factor gives a value from 0 to 1, multiplied by that factor's share of 100:

| Factor | Value |
|---|---|
| Star weight | CMS Star weight ÷ 3 (GSD, CBP = 1.0; EED, KED, BCS-E, COL-E = 0.33; CCS-E = 0) |
| Distance to target | how far the measure's rate is below its **Gaps to goal** target; full at {PS.DISTANCE_FULL_AT:.0%} points below, 0 at/above target |
| Ease of closure | (ease rating − 1) ÷ 4: a BP recheck (5) = 1.0, a colonoscopy-type gap (2) = 0.25 |
| Clinical risk | HbA1c > {PS.A1C_HIGH_RISK:g}, or systolic ≥ {PS.BP_HIGH_RISK[0]} or diastolic ≥ {PS.BP_HIGH_RISK[1]} = 1.0; HbA1c 8–9 or BP 140–159/90–99 = 0.5; diabetes/BP gap with no usable result = 0.25; screening gaps = 0 |
| Time left in year | lead days ÷ days left (as of the date above), capped at 1: long-lead gaps rise first; a gap that can't be closed by 12/31 scores 0 and is flagged |

**Member score** = best gap score + {PS.EXTRA_GAP_SHARE:.0%} of each other open gap's score, scaled by the
room left below 100. One outreach can close several gaps, so more gaps always add points, but the score
never reaches 100. Each factor's points are combined the same way, so a member's breakdown adds up to
their score.""")

        gaps_scored = PR.score_gaps(results, targets, weights, ease=ease, lead_days=lead, as_of=as_of)
        members_scored = PR.score_members(gaps_scored)

        # ---- worklist
        f1, f2, f3 = st.columns([1, 1, 2])
        prov_pick = f1.selectbox("Provider", ["All providers"] + sorted(members_scored["Attributed PCP"].unique()))
        meas_pick = f2.selectbox("Has an open gap in", ["Any measure"] + list(MEASURES))
        wl = members_scored
        if prov_pick != "All providers":
            wl = wl[wl["Attributed PCP"] == prov_pick]
        if meas_pick != "Any measure":
            keys = set(gaps_scored.loc[gaps_scored["Measure"] == meas_pick, "MemberKey"])
            wl = wl[wl["MemberKey"].isin(keys)]
        wl = wl.reset_index(drop=True)
        f3.markdown(f"<br>**{len(wl):,} members** · ranks are across all members (filters don't re-rank) · "
                    "*click a row for the gap-by-gap breakdown*", unsafe_allow_html=True)
        factor_cols = [PS.FACTOR_LABELS[f] for f in PS.FACTORS]
        show_cols = (["Rank", "Member score", "Member", "MemberKey", "Age", "Open gaps", "Open measures"]
                     + factor_cols + ["High-risk gaps", "Top action", "Attributed PCP"])
        pts = st.column_config.NumberColumn(format="%.1f")
        event = st.dataframe(
            wl[show_cols], key=f"worklist_{prov_pick}_{meas_pick}".replace(" ", "_"), on_select="rerun",
            selection_mode="single-row", hide_index=True, width="stretch", height=440,
            column_config={"Member score": st.column_config.ProgressColumn(
                               "Member score", min_value=0, max_value=100, format="%.1f"),
                           **{c: pts for c in factor_cols},
                           "Top action": st.column_config.TextColumn(width="large")})

        export = gaps_scored[gaps_scored["MemberKey"].isin(wl["MemberKey"])].merge(
            wl[["MemberKey", "Rank", "Member score"]], on="MemberKey")
        export = export.rename(columns={f"pts_{f}": f"{PS.FACTOR_LABELS[f]} (points)" for f in PS.FACTORS})
        export = export[["Rank", "Member score", "MemberKey", "Name", "Age", "Gender", "Attributed PCP",
                         "Measure", "Gap score"] + [f"{PS.FACTOR_LABELS[f]} (points)" for f in PS.FACTORS]
                        + ["Risk level", "Reason", "Next action", "Flags"]].sort_values(["Rank", "Gap score"],
                                                                                          ascending=[True, False])
        st.download_button(f"⬇️ Download worklist ({len(wl):,} members, {len(export):,} gaps with actions)",
                           export.round(2).to_csv(index=False).encode(),
                           file_name=f"outreach_worklist_as_of_{as_of.isoformat()}.csv", mime="text/csv")

        picked = event.selection.rows if event and event.selection else []
        if picked and picked[0] < len(wl):
            mrow = wl.iloc[picked[0]]
            mg = gaps_scored[gaps_scored["MemberKey"] == mrow["MemberKey"]].sort_values("Gap score", ascending=False)
            with st.container(border=True):
                st.markdown(f"#### Score breakdown: {mrow['Member']} · rank {mrow['Rank']} · "
                            f"**{mrow['Member score']:.1f}** points")
                bcols = st.columns(len(PS.FACTORS))
                for col, f in zip(bcols, PS.FACTORS):
                    col.metric(PS.FACTOR_LABELS[f], f"{mrow[PS.FACTOR_LABELS[f]]:.1f} pts", border=True)
                best = mg["Gap score"].iloc[0]
                others = mg["Gap score"].iloc[1:]
                if len(others):
                    extra = PS.EXTRA_GAP_SHARE * others.sum() * (100 - best) / 100
                    st.caption(f"Member score = best gap {best:.1f} + {PS.EXTRA_GAP_SHARE:.0%} × other gaps "
                               f"({' + '.join(f'{x:.1f}' for x in others)}) × room left ({100 - best:.1f}/100) "
                               f"= {best:.1f} + {extra:.1f} = **{best + extra:.1f}**")
                else:
                    st.caption(f"One open gap, so the member score is that gap's score: **{best:.1f}**")
                gap_view = mg[["Measure", "Gap score"] + [f"pts_{f}" for f in PS.FACTORS]
                              + ["Risk level", "Reason", "Next action", "Flags"]].rename(
                    columns={f"pts_{f}": PS.FACTOR_LABELS[f] for f in PS.FACTORS})
                st.dataframe(gap_view, hide_index=True, width="stretch",
                             column_config={"Gap score": pts, **{c: pts for c in factor_cols},
                                            "Next action": st.column_config.TextColumn(width="large")})

        # ---- fairness
        st.markdown(f"##### Fairness check: top {PS.FAIRNESS_TOP_N} vs all {len(members_scored):,} members "
                    "with open gaps")
        st.caption("Does the ranking push some groups up or down? Shares of the top of the list compared with "
                   "everyone who has an open gap. A difference of 10+ percentage points is flagged for "
                   "review (it may be justified, e.g. by higher clinical risk, but should be looked at).")
        fair = PR.fairness(members_scored)
        st.dataframe(fair, hide_index=True, width="stretch",
                     column_config={c: st.column_config.NumberColumn(format="%.1f")
                                    for c in fair.columns if "%" in c or "pts" in c})

# ----------------------------------------------------------------- tab 4: tech view
with tab_tech:
    st.caption("For data engineers and auditors: where the data came from, proof the rules work, and "
               "every row that was dropped.")
    t_lin, t_tests, t_rej, t_dq = st.tabs(["🔗 Data lineage", "🧪 Rule tests", "🚫 Rejected records",
                                           "🧹 Data quality log"])

    with t_lin:
        st.markdown("**Where each piece of evidence comes from.** Every row in the extract now carries a "
                    "`Data Source` column (an addition to the 28 CDI spec columns). "
                    "*Explain this result* shows the source next to every piece of evidence.")
        st.markdown("`Claims / Lab feed / EHR-chart`  →  `clinical_extract.csv`  →  `data_cleaning.py` "
                    f"(**{len(rejected)} rows rejected**)  →  `measures.py`  →  dashboard")
        counts = clinical["Data Source"].value_counts()
        lcols = st.columns(len(counts))
        for lc, (src, n) in zip(lcols, counts.items()):
            lc.metric(src, f"{n:,} rows", border=True)
            lc.caption(f"{n / len(clinical):.0%} of the {len(clinical):,} usable rows")
        st.markdown("**Rows by data source and type of evidence**")
        lineage = pd.crosstab(clinical["Measure Identifier"], clinical["Data Source"], margins=True,
                              margins_name="Total").sort_values("Total", ascending=False)
        st.dataframe(lineage, width="stretch")
        st.markdown("**How the source is assigned** (rules in `generate_data.py → data_source_for`)")
        st.code(data_source_for.__doc__.strip(), language=None)

    with t_tests:
        rt = cached_rule_tests()
        n_pass, n_all = int(rt["Passed"].sum()), len(rt)
        st.markdown("**Hand-built test members run through the real measure engine.** Each member was "
                    "designed to test one rule or edge case; its expected result for *every* measure was "
                    "worked out by hand (`test_data/expected_results.csv`). These members live in "
                    "`test_data/` and are listed in `test_data/TEST_MEMBERS.csv`; they are not part of "
                    "the dashboard's counts. `python test_measures.py` runs the same check automatically.")
        k1, k2, k3 = st.columns(3)
        k1.metric("Result", "✅ All pass" if n_pass == n_all else f"❌ {n_all - n_pass} failing", border=True)
        k2.metric("Checks passed", f"{n_pass} of {n_all}", border=True)
        k3.metric("Test members", rt["MemberKey"].nunique(), border=True)
        summary_t = (rt.groupby(["Measure", "Expected"], observed=True).size().unstack(fill_value=0)
                     .reindex(columns=[CLOSED, OPEN, EXCLUDED, NOT_ENROLLED, "Not eligible"], fill_value=0))
        summary_t.insert(0, "Passed", rt.groupby("Measure", observed=True)["Passed"].sum())
        summary_t.insert(1, "Checks", rt.groupby("Measure", observed=True).size())
        st.markdown("**Coverage by measure** (number of test cases expecting each status)")
        st.dataframe(summary_t, width="stretch")
        f1, f2 = st.columns([1, 1])
        m_pick = f1.selectbox("Measure ", ["All"] + list(MEASURES), key="rt_measure")
        hide_ne = f2.toggle("Hide 'Not eligible' checks", value=True)
        view_t = rt if m_pick == "All" else rt[rt["Measure"] == m_pick]
        if hide_ne:
            view_t = view_t[view_t["Expected"] != "Not eligible"]
        st.dataframe(view_t.drop(columns=["Passed"]), hide_index=True, width="stretch", height=460,
                     column_config={"Actual reason": st.column_config.TextColumn(width="large"),
                                    "What it tests": st.column_config.TextColumn(width="large")})

    with t_rej:
        st.markdown(f"**{len(rejected)} rows were dropped while loading the extract**, each kept here in "
                    "full with the reason. Dropped rows never reach the measures.")
        rc = rejected["Category"].value_counts()
        rcols = st.columns(len(rc))
        for c, (cat, n) in zip(rcols, rc.items()):
            c.metric(cat, n, border=True)
        st.caption("**Bad date**: date of service is not a real date · **Missing value**: date of service "
                   "blank (or no code and no result) · **Unknown code**: diagnosis code not in ICD-10 "
                   "format · **Duplicate**: identical row received twice (first copy kept) · "
                   "**Unknown member**: MemberKey not on the roster")
        order = {"Bad date": 0, "Missing value": 1, "Unknown code": 2, "Unknown member": 3, "Duplicate": 4}
        rejected_view = rejected.sort_values("Category", key=lambda c: c.map(order), kind="stable")
        st.dataframe(rejected_view, hide_index=True, width="stretch",
                     column_config={"Reason": st.column_config.TextColumn(width="large")})
        st.download_button("⬇️ Download rejected records (CSV)", rejected.to_csv(index=False).encode(),
                           file_name="rejected_records.csv", mime="text/csv")

    with t_dq:
        st.markdown("Every problem found while cleaning the raw extract, and what was done about it, "
                    "including fixes that kept the row (e.g. date format converted). Nothing is changed "
                    "silently.")
        dq_counts = (quality_log.groupby(["Issue", "Action taken"]).size().reset_index(name="Rows")
                     .sort_values("Rows", ascending=False))
        st.dataframe(dq_counts, hide_index=True, width="stretch")
        with st.expander(f"Full log ({len(quality_log):,} entries)"):
            st.dataframe(quality_log, hide_index=True, width="stretch")

# ----------------------------------------------------------------- tab 4: rules
with tab_rules:
    st.markdown(f"""
All measures use **measurement year {MEASUREMENT_YEAR}** and **age as of 12/31/{MEASUREMENT_YEAR}**.
**Universal exclusions:** hospice (CPT 99377) or palliative care (ICD-10 Z51.5) during {MEASUREMENT_YEAR}.
The NCQA exclusion for ages 66+ with frailty *and* advanced illness needs claims data that is not in
the extract; the explanation shows it as ⚠️ *Not checked*.

**Continuous enrollment** (from `data/enrollment.csv`): no more than one gap of up to {MAX_GAP_DAYS} days in
each calendar year of the window, and enrolled on 12/31/{MEASUREMENT_YEAR}. Members who fail show as
⚫ **Not eligible: enrollment**, separate from exclusions, and are outside the rate.
Windows: GSD, CBP, EED, KED = 2025 · COL-E = 2024–2025 · BCS-E = 10/1/2023–12/31/2025 ·
CCS-E = 2023–2025. CBP, EED, KED and CCS-E windows are *unverified* (see `docs/NCQA_MY2025_RULES.md`).

| Measure | Denominator | Numerator (gap closed) | Measure-specific exclusion |
|---|---|---|---|
| **GSD** | Ages 18–75 with diabetes dx (E10/E11/E13) in 2024–2025 | Most recent 2025 **HbA1c or GMI** **< 8.0%** (lowest value if several that day; CPT II 3044F/3051F if no value) | – |
| **CBP** | Ages 18–85 with hypertension dx (I10) on **2 different dates** 1/1/2024–6/30/2025 | Most recent 2025 BP **on or after the 2nd diagnosis** **< 140/90** (lowest systolic & lowest diastolic that day; both halves required) | ESRD/dialysis (N18.5, N18.6, Z99.2, dialysis CPT/HCPCS), kidney transplant (Z94.0) |
| **EED** | Ages 18–75 with diabetes | Eye exam in 2025 (92002, 2022F, 2023F, 92137, 92229, 3072F) **or** negative exam (2023F) in 2024 | Bilateral eye enucleation (two enucleations 14+ days apart); blindness is not an exclusion |
| **KED** | Ages 18–85 with diabetes | eGFR (80047) **and** uACR (LOINC 9318-7, or 82043 + 82570 ≤ 4 days apart) in 2025 | ESRD/dialysis (N18.5, N18.6, Z99.2, dialysis CPT/HCPCS) |
| **BCS-E** | Women **42–74** (NCQA MY2025); reported as **42–51, 52–74 and total** | Mammogram (77061; 77065–77067) **10/1/2023–12/31/2025** | Bilateral mastectomy (Z90.13, 0HTV0ZZ, SNOMED 22418005), or right **and** left (Z90.11 + Z90.12) |
| **COL-E** | Ages 45–75 | FOBT 2025 · Cologuard 2023–25 · sigmoidoscopy or CT colonography 2021–25 · colonoscopy 2016–25 | Colorectal cancer (C18–C20) or total colectomy |
| **CCS-E** | Women 21–64 | Pap (88141) 2023–25 at age ≥21 **or** HPV test (87624) 2021–25 at age ≥30 | Hysterectomy, no residual cervix (51925, 57530, Z90.710), or cervical agenesis (Q51.5) |

See the README for sources and simplifications.
""")
