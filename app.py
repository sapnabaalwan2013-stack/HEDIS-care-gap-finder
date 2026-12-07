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

from pathlib import Path

import pandas as pd
import streamlit as st

from data_cleaning import MEASUREMENT_YEAR, load_all
from measures import (BCS_LOOKBACK_START, CLOSED, EXCLUDED, FAIL, MEASURES, NOT_CHECKED, OPEN, PASS,
                      SKIPPED, bcs_reporting_groups, compliance_summary, evaluate)

DATA_DIR = Path(__file__).parent / "data"
ALL = "All"
STATUS_ICON = {OPEN: "🔴", CLOSED: "🟢", EXCLUDED: "⚪"}
STEP_ICON = {PASS: "✅", FAIL: "❌", SKIPPED: "⏭️", NOT_CHECKED: "⚠️"}

st.set_page_config(page_title="HEDIS Care Gap Dashboard", page_icon="🩺", layout="wide")


# ----------------------------------------------------------------- data (cached)
@st.cache_data
def load_and_score():
    if not (DATA_DIR / "clinical_extract.csv").exists():   # first run on a fresh copy
        import generate_data
        generate_data.main()
    members, clinical, quality_log = load_all(DATA_DIR)
    results = evaluate(members, clinical)

    # Outreach needs a "who to call": the member's most recent PCP from the extract
    pcp = (clinical[clinical["PCP Flag"].str.upper() == "YES"]
           .sort_values("DOS").groupby("MemberKey").last()[["Provider", "Provider NPI"]]
           .rename(columns={"Provider": "Attributed PCP", "Provider NPI": "PCP NPI"}))
    results = results.merge(pcp, left_on="MemberKey", right_index=True, how="left")
    results[["Attributed PCP", "PCP NPI"]] = results[["Attributed PCP", "PCP NPI"]].fillna("None on file")
    results["Evidence date"] = pd.to_datetime(results["Evidence date"])   # blank shows as empty
    return members, clinical, results, quality_log


members, clinical, results, quality_log = load_and_score()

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
    st.caption("**Compliance rate** = Closed ÷ (Closed + Open). Excluded members (hospice, palliative "
               "care, mastectomy, ESRD, etc.) are removed from the denominator, as in HEDIS.\n\n"
               "🔴 Open gap · 🟢 Closed · ⚪ Excluded")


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
                                    (EXCLUDED, s["Excluded"], "excluded")):
            st.button(f"{STATUS_ICON[status]} {count} {word}", key=f"tile_{s['Measure']}_{word}",
                      on_click=drill, args=(s["Measure"], status), type="tertiary")


# ----------------------------------------------------------------- explanation panel
def render_explanation(row):
    """Step-by-step checklist of how one member-measure result was decided."""
    with st.container(border=True):
        st.markdown(f"#### Explain this result: {row['Name']} · {row['Measure']} "
                    f"({MEASURES[row['Measure']]})")
        label = "Exclusion reason" if row["Status"] == EXCLUDED else "Reason"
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

        mrows = clinical[clinical["MemberKey"] == row["MemberKey"]].sort_values("DOS", ascending=False)
        with st.expander(f"Source rows for this member ({len(mrows)}): trace any step back to the extract"):
            if mrows.empty:
                st.write("No clinical rows received for this member.")
            else:
                st.dataframe(mrows[["SourceTrackingNumber", "DOS", "Measure Identifier", "CPT", "ICD10", "LOINC",
                                    "SNOMED", "A1c", "SBP", "DBP", "Provider"]],
                             hide_index=True, width="stretch",
                             column_config={"DOS": st.column_config.DateColumn("Date of service",
                                                                               format="YYYY-MM-DD")})


def gap_table(df, key, show_measure=True, max_height=440):
    """Selectable table. The Reason column sizes itself to the longest reason shown, so every
    reason is readable in full (the grid cannot wrap text); the table is only as tall as its rows."""
    excluded_only = len(df) > 0 and (df["Status"] == EXCLUDED).all()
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
            "Status": st.column_config.TextColumn("Status", width=120),
            "Reason": st.column_config.TextColumn("Exclusion reason" if excluded_only else "Reason",
                                                  width=reason_width),
            "Evidence date": st.column_config.DateColumn(
                "Exclusion evidence date" if excluded_only else "Evidence date", format="YYYY-MM-DD"),
            "Reporting group": st.column_config.TextColumn("BCS-E group", width="small"),
        },
    )
    picked = event.selection.rows if event and event.selection else []
    return df.iloc[picked[0]] if picked and picked[0] < len(df) else None


tab_gaps, tab_member, tab_quality, tab_rules = st.tabs(
    ["📋 Drill-down & explain", "👤 Member detail", "🧹 Data quality", "📖 Measure rules"])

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
        "Status", [OPEN, CLOSED, EXCLUDED, ALL], key="dd_status", selection_mode="single",
        format_func=lambda s: f"All ({len(in_measure)})" if s == ALL
        else f"{STATUS_ICON[s]} {s} ({counts.get(s, 0)})")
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
                         f"{g['Excluded']} excluded")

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

# ----------------------------------------------------------------- tab 3: data quality
with tab_quality:
    st.markdown("Every problem found while cleaning the raw extract, and what was done about it. "
                "Nothing is changed silently.")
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

| Measure | Denominator | Numerator (gap closed) | Measure-specific exclusion |
|---|---|---|---|
| **GSD** | Ages 18–75 with diabetes dx (E10/E11/E13) in 2024–2025 | Most recent 2025 HbA1c **< 8.0%** (lowest value if several that day; CPT II 3044F/3051F if no value) | – |
| **CBP** | Ages 18–85 with hypertension dx (I10) 1/1/2024–6/30/2025 | Most recent 2025 BP **< 140/90** (lowest systolic & lowest diastolic that day; both halves required) | ESRD/dialysis (N18.6, Z99.2), kidney transplant (Z94.0) |
| **EED** | Ages 18–75 with diabetes | Eye exam in 2025 (92002, 2022F, 2023F, 92137, 92229, 3072F) **or** negative exam (2023F) in 2024 | – (blindness is not an exclusion) |
| **KED** | Ages 18–85 with diabetes | eGFR (80047) **and** uACR (LOINC 9318-7, or 82043 + 82570 ≤ 4 days apart) in 2025 | ESRD/dialysis (N18.6, Z99.2) |
| **BCS-E** | Women **42–74** (NCQA MY2025); reported as **42–51, 52–74 and total** | Mammogram (77061; 77065–77067) **10/1/2023–12/31/2025** | Bilateral mastectomy (Z90.13, 0HTV0ZZ, SNOMED 22418005) |
| **COL-E** | Ages 45–75 | FOBT 2025 · Cologuard 2023–25 · sigmoidoscopy or CT colonography 2021–25 · colonoscopy 2016–25 | Colorectal cancer (C18–C20) or total colectomy |
| **CCS-E** | Women 21–64 | Pap (88141) 2023–25 at age ≥21 **or** HPV test (87624) 2021–25 at age ≥30 | Hysterectomy, no residual cervix (51925, 57530, Z90.710) |

See the README for sources and simplifications.
""")
