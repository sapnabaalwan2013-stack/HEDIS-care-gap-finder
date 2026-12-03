"""
app.py - the Streamlit dashboard.

Run locally with:   streamlit run app.py

How Streamlit works, in one paragraph: this is an ordinary Python script. Each
st.something(...) call draws a piece of the web page (a title, a table, a
filter). Whenever the user changes a filter, Streamlit re-runs this whole file
from top to bottom with the new filter values. @st.cache_data marks the slow
part (loading + scoring the data) so it runs once and is reused on every re-run.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

from data_cleaning import MEASUREMENT_YEAR, load_all
from measures import CLOSED, EXCLUDED, MEASURES, OPEN, compliance_summary, evaluate

DATA_DIR = Path(__file__).parent / "data"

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
    return members, clinical, results, quality_log


members, clinical, results, quality_log = load_and_score()

# ----------------------------------------------------------------- header
st.title("HEDIS Care Gap Dashboard")
st.caption(f"Measurement year {MEASUREMENT_YEAR} · ages as of 12/31/{MEASUREMENT_YEAR} · "
           f"{len(members):,} members on roster · {len(clinical):,} usable clinical rows · "
           "synthetic data, no real patients")

# ----------------------------------------------------------------- sidebar filters
with st.sidebar:
    st.header("Filters")
    measure_labels = {code: f"{code} – {name}" for code, name in MEASURES.items()}
    chosen_measures = st.multiselect("Measure", options=list(MEASURES), default=list(MEASURES),
                                     format_func=lambda c: measure_labels[c])
    chosen_status = st.multiselect("Gap status", options=[OPEN, CLOSED, EXCLUDED], default=[OPEN])
    search = st.text_input("Search member name or ID", placeholder="e.g. Okafor or 99900000001")
    st.divider()
    st.caption("**Compliance rate** = Closed ÷ (Closed + Open). Excluded members (hospice, "
               "palliative care, mastectomy, etc.) are removed from the denominator, as in HEDIS.")

# ----------------------------------------------------------------- compliance tiles
summary = compliance_summary(results)
summary = summary[summary["Measure"].isin(chosen_measures)]
st.subheader("Compliance rate by measure")
if summary.empty:
    st.info("Select at least one measure in the sidebar.")
else:
    tiles = st.columns(len(summary))
    for tile, (_, s) in zip(tiles, summary.iterrows()):
        rate = "–" if s["Rate"] is None else f"{s['Rate']:.0%}"
        tile.metric(label=s["Measure"], value=rate, help=s["Measure name"], border=True)
        tile.caption(f"{s['Closed']} of {s['Eligible']} closed  \n"
                     f"**{s['Open gaps']} open** · {s['Excluded']} excluded")

# ----------------------------------------------------------------- filtered results
view = results[results["Measure"].isin(chosen_measures) & results["Status"].isin(chosen_status)]
if search.strip():
    q = search.strip().lower()
    view = view[view["Name"].str.lower().str.contains(q, regex=False) | view["MemberKey"].str.contains(q, regex=False)]

tab_gaps, tab_member, tab_quality, tab_rules = st.tabs(
    ["📋 Care gaps", "👤 Member detail", "🧹 Data quality", "📖 Measure rules"])

# ----------------------------------------------------------------- tab 1: care gaps
with tab_gaps:
    st.markdown(f"**{len(view):,} member-measure rows** match the filters "
                f"({view['MemberKey'].nunique():,} unique members).")
    gap_cols = ["MemberKey", "Name", "Age", "Gender", "Measure", "Status", "Reason",
                "Evidence date", "Attributed PCP"]
    st.dataframe(
        view[gap_cols].sort_values(["Measure", "Name"]),
        hide_index=True, width="stretch", height=460,
        column_config={
            "Reason": st.column_config.TextColumn("Reason (plain English)", width="large"),
            "Evidence date": st.column_config.DateColumn("Evidence date", format="YYYY-MM-DD"),
        },
    )

    outreach = view[view["Status"] == OPEN]
    outreach_cols = ["MemberKey", "Name", "Age", "Gender", "Measure", "Measure name", "Reason",
                     "Evidence date", "Attributed PCP", "PCP NPI"]
    st.download_button(
        label=f"⬇️ Download outreach list (CSV) – {len(outreach):,} open gaps",
        data=outreach[outreach_cols].sort_values(["Attributed PCP", "Name"]).to_csv(index=False).encode("utf-8"),
        file_name=f"hedis_outreach_list_MY{MEASUREMENT_YEAR}.csv",
        mime="text/csv",
        disabled=outreach.empty,
        help="Open gaps only, using the current measure and search filters, sorted by PCP.",
    )
    if OPEN not in chosen_status:
        st.caption("Tip: the outreach list only contains **Open gap** rows – add that status to the filter.")

# ----------------------------------------------------------------- tab 2: member detail
with tab_member:
    options = members.sort_values("Name")
    if search.strip():
        q = search.strip().lower()
        hits = options[options["Name"].str.lower().str.contains(q, regex=False)
                       | options["MemberKey"].str.contains(q, regex=False)]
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

    st.markdown("##### Measure status")
    mres = results[results["MemberKey"] == key][["Measure", "Measure name", "Status", "Reason", "Evidence date"]]
    if mres.empty:
        st.info("This member is not in the denominator for any of the measures "
                "(check age, gender and diagnoses).")
    else:
        st.dataframe(mres, hide_index=True, width="stretch")

    st.markdown("##### All clinical rows on file")
    mrows = clinical[clinical["MemberKey"] == key].sort_values("DOS", ascending=False)
    if mrows.empty:
        st.warning("No clinical data received for this member – every eligible measure is an open gap.")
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
    counts = (quality_log.groupby(["Issue", "Action taken"]).size().reset_index(name="Rows")
              .sort_values("Rows", ascending=False))
    st.dataframe(counts, hide_index=True, width="stretch")
    with st.expander(f"Full log ({len(quality_log):,} entries)"):
        st.dataframe(quality_log, hide_index=True, width="stretch")

# ----------------------------------------------------------------- tab 4: rules
with tab_rules:
    st.markdown(f"""
All measures use **measurement year {MEASUREMENT_YEAR}** and **age as of 12/31/{MEASUREMENT_YEAR}**.
**Universal exclusion:** hospice (CPT 99377) or palliative care (ICD-10 Z51.5) during {MEASUREMENT_YEAR}.

| Measure | Denominator | Numerator (gap closed) | Measure-specific exclusion |
|---|---|---|---|
| **GSD** | Ages 18–75 with diabetes dx (E10/E11/E13) in 2024–2025 | Most recent 2025 HbA1c **< 8.0%** (lowest value if several that day; CPT II 3044F/3051F if no value) | – |
| **CBP** | Ages 18–85 with hypertension dx (I10) 1/1/2024–6/30/2025 | Most recent 2025 BP **< 140/90** (lowest systolic & lowest diastolic that day; both halves required) | – |
| **EED** | Ages 18–75 with diabetes | Eye exam in 2025 (92002, 2022F, 2023F, 92137, 92229, 3072F) **or** negative exam (2023F) in 2024 | – (blindness is not an exclusion) |
| **KED** | Ages 18–85 with diabetes | eGFR (80047) **and** uACR (LOINC 9318-7, or 82043 + 82570 ≤ 4 days apart) in 2025 | – |
| **BCS-E** | Women 40–74 | Mammogram (77061; 77065–77067) 10/1/2023–12/31/2025 | Bilateral mastectomy (Z90.13, 0HTV0ZZ, SNOMED 22418005) |
| **COL-E** | Ages 45–75 | FOBT 2025 · Cologuard 2023–25 · sigmoidoscopy or CT colonography 2021–25 · colonoscopy 2016–25 | Colorectal cancer (C18–C20) or total colectomy |
| **CCS-E** | Women 21–64 | Pap (88141) 2023–25 at age ≥21 **or** HPV test (87624) 2021–25 at age ≥30 | Hysterectomy, no residual cervix (51925, 57530, Z90.710) |

See the README for sources and simplifications.
""")
