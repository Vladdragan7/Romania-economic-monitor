"""Romania Economic Monitor - Streamlit dashboard.

Run locally with:

    streamlit run app.py
"""

from __future__ import annotations

import html
from urllib.parse import urlencode
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from config import COLORS, INDICATORS, INDICATOR_KEYS
from data_fetcher import IndicatorResult, build_eurostat_params, eurostat_url, fetch_all, utc_now_iso
from interpretation import interpret
from refresh_data import load_metadata, load_saved_series, read_refresh_log
from transformations import (
    change_from_previous,
    determine_refresh_status,
    format_change,
    format_period,
    format_value,
    interpret_fx_move,
    latest_observation,
    previous_observation,
)
from verification import records_to_frame, run_verification, verified_keys

st.set_page_config(
    page_title="Romania Economic Monitor",
    page_icon="🇷🇴",
    layout="wide",
    initial_sidebar_state="expanded",
)

LIVE_TTL_SECONDS = 6 * 3600

# ---------------------------------------------------------------------------
# Styling (light theme, Romanian flag colours)
# ---------------------------------------------------------------------------
st.markdown(
    f"""
<style>
  .stApp {{ background-color: {COLORS['gray_bg']}; color: {COLORS['text']}; }}
  [data-testid="stSidebar"] {{ background-color: #FFFFFF; border-right: 1px solid {COLORS['gray_grid']}; }}
  h1, h2, h3 {{ color: {COLORS['blue']}; }}
  .flag-bar {{ height: 6px; border-radius: 3px; margin: -0.4rem 0 0.8rem 0;
              background: linear-gradient(90deg, {COLORS['blue']} 0 33.3%, {COLORS['yellow']} 33.3% 66.6%, {COLORS['red']} 66.6% 100%); }}
  .card {{ background: #FFFFFF; border: 1px solid {COLORS['gray_grid']}; border-top: 4px solid {COLORS['blue']};
           border-radius: 10px; padding: 0.9rem 1rem; min-height: 262px; margin-bottom: 0.8rem; }}
  .card .name {{ font-size: 0.88rem; font-weight: 600; color: {COLORS['muted']}; text-transform: uppercase; letter-spacing: .02em; }}
  .card .value {{ font-size: 2.0rem; font-weight: 700; color: {COLORS['blue']}; line-height: 1.15; margin-top: .25rem; }}
  .card .unit {{ font-size: 0.85rem; color: {COLORS['text']}; }}
  .card .date {{ font-size: 0.82rem; color: {COLORS['muted']}; margin-top: .35rem; }}
  .card .chg {{ display: inline-block; font-size: 0.82rem; font-weight: 600; margin-top: .45rem; padding: 2px 8px; border-radius: 999px; }}
  .chg.up {{ background: #E8EEF9; color: {COLORS['blue']}; }}
  .chg.down {{ background: #FBE7E9; color: {COLORS['red']}; }}
  .chg.flat {{ background: #EEF0F3; color: {COLORS['muted']}; }}
  .card .origin {{ font-size: 0.75rem; margin-top: .4rem; }}
  .origin.cached {{ color: {COLORS['red']}; font-weight: 600; }}
  .origin.live {{ color: {COLORS['muted']}; }}
  .meta {{ background: #FFFFFF; border: 1px solid {COLORS['gray_grid']}; border-left: 4px solid {COLORS['yellow']};
           border-radius: 8px; padding: .6rem .9rem; font-size: .82rem; margin-bottom: .5rem; }}
  .meta table {{ width: 100%; border-collapse: collapse; table-layout: fixed; display: table; }}
  .meta td {{ padding: 2px 6px; vertical-align: top; border: none; overflow-wrap: anywhere; word-break: break-word; }}
  .meta td.k {{ color: {COLORS['muted']}; width: 32%; font-weight: 600; overflow-wrap: normal; word-break: normal; }}
  .interp {{ background: #FFFDF0; border: 1px solid #F3E3A0; border-radius: 8px; padding: .6rem .9rem; font-size: .9rem; }}
  .status-box {{ background: #FFFFFF; border: 1px solid {COLORS['gray_grid']}; border-radius: 10px; padding: .7rem 1rem; }}
  .status-box .big {{ font-size: 1.05rem; font-weight: 700; color: {COLORS['blue']}; }}
  .warn {{ color: {COLORS['red']}; font-weight: 600; }}
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
@st.cache_data(ttl=LIVE_TTL_SECONDS, show_spinner=False)
def fetch_live() -> dict:
    """Retrieve all six series from the official sources (cached for 6 hours)."""
    results, errors = fetch_all()
    finished = utc_now_iso()
    status = determine_refresh_status(INDICATOR_KEYS, results.keys())
    return {"results": results, "errors": errors, "finished_at": finished, "status": status}


@st.cache_resource
def last_good_store() -> dict:
    """Most recent successfully retrieved data per series, kept across reruns and sessions."""
    return {"series": {}, "retrieved_at": {}, "last_full_success": None, "session_log": []}


@st.cache_data(show_spinner=False)
def load_snapshot(_mtime_key: float) -> tuple[dict[str, pd.DataFrame], dict]:
    return load_saved_series(), load_metadata()


def snapshot_mtime() -> float:
    p = config.METADATA_FILE
    return p.stat().st_mtime if p.exists() else 0.0


def assemble_data() -> dict:
    store = last_good_store()
    with st.spinner("Retrieving the latest official data from Eurostat and the National Bank of Romania ..."):
        live = fetch_live()

    # Log each distinct live retrieval once.
    if not store["session_log"] or store["session_log"][-1]["finished_at"] != live["finished_at"]:
        store["session_log"].append(
            {
                "finished_at": live["finished_at"],
                "status": live["status"],
                "series_retrieved": len(live["results"]),
                "errors": "; ".join(f"{k}: {v}" for k, v in live["errors"].items()),
            }
        )
    for key, res in live["results"].items():
        store["series"][key] = res.data
        store["retrieved_at"][key] = res.retrieved_at
    if live["status"] == "SUCCESS":
        store["last_full_success"] = live["finished_at"]

    snap_series, snap_meta = load_snapshot(snapshot_mtime())

    series, origin, retrieved_at, source_updated = {}, {}, {}, {}
    for key in INDICATOR_KEYS:
        if key in live["results"]:
            res: IndicatorResult = live["results"][key]
            series[key] = res.data
            origin[key] = "live"
            retrieved_at[key] = res.retrieved_at
            source_updated[key] = res.source_updated
        elif key in store["series"]:
            series[key] = store["series"][key]
            origin[key] = "cached (earlier live retrieval)"
            retrieved_at[key] = store["retrieved_at"][key]
        elif key in snap_series:
            series[key] = snap_series[key]
            origin[key] = "cached (saved snapshot)"
            retrieved_at[key] = snap_meta.get("series", {}).get(key, {}).get("retrieved_at_utc")
            source_updated[key] = snap_meta.get("series", {}).get(key, {}).get("source_last_updated")
        else:
            origin[key] = "unavailable"

    candidates = []
    if store["last_full_success"]:
        candidates.append((store["last_full_success"], "live retrieval by this dashboard"))
    if snap_meta.get("last_successful_refresh_utc"):
        candidates.append((snap_meta["last_successful_refresh_utc"], "automated refresh pipeline (GitHub Actions)"))
    last_success = max(candidates) if candidates else (None, None)

    return {
        "series": series,
        "origin": origin,
        "retrieved_at": retrieved_at,
        "source_updated": source_updated,
        "live": live,
        "last_success": last_success,
        "snapshot_meta": snap_meta,
        "session_log": store["session_log"],
    }


def fmt_utc(iso: str | None) -> str:
    if not iso:
        return "n/a"
    try:
        ts = pd.Timestamp(iso)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        return ts.tz_convert("UTC").strftime("%d %b %Y, %H:%M UTC")
    except (ValueError, TypeError):
        return str(iso)


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def sample_label(df: pd.DataFrame, freq: str) -> str:
    return f"{format_period(df['date'].min(), freq)} – {format_period(df['date'].max(), freq)}"


def build_chart(key: str, df: pd.DataFrame, measure: str = "value", height: int = 380) -> go.Figure:
    spec = INDICATORS[key]
    freq = spec["frequency"]
    data = df.dropna(subset=[measure]).sort_values("date")
    if measure == "yoy":
        unit = "% change on same period of previous year (calculated)"
        decimals = 1
    else:
        unit = spec["unit"]
        decimals = spec["decimals"]
    latest = latest_observation(data, measure)

    fig = go.Figure()
    labels = [format_period(d, freq) for d in data["date"]]
    hover = f"%{{customdata}}<br><b>%{{y:,.{decimals}f}}</b> {html.escape(unit)}<extra></extra>"

    if key == "gdp" or (measure == "yoy" and freq.startswith("Quarter")):
        colors = [COLORS["blue"] if v >= 0 else COLORS["red"] for v in data[measure]]
        fig.add_bar(x=data["date"], y=data[measure], marker_color=colors, customdata=labels, hovertemplate=hover, name=spec["short_name"])
    else:
        fig.add_scatter(
            x=data["date"], y=data[measure], mode="lines", line=dict(color=COLORS["blue"], width=2),
            customdata=labels, hovertemplate=hover, name=spec["short_name"],
        )
    if latest:
        fig.add_scatter(
            x=[latest[0]], y=[latest[1]], mode="markers",
            marker=dict(size=11, color=COLORS["yellow"], line=dict(color=COLORS["blue"], width=2)),
            hoverinfo="skip", showlegend=False,
        )
        fig.add_annotation(
            x=latest[0], y=latest[1], text=f"<b>{latest[1]:,.{decimals}f}</b>", showarrow=False,
            xanchor="left", xshift=9, font=dict(color=COLORS["text"], size=12),
        )
    if spec["value_kind"] == "rate" or measure == "yoy":
        fig.add_hline(y=0, line=dict(color=COLORS["muted"], width=1))
    if spec["value_kind"] == "index" and measure == "value":
        fig.add_hline(y=100, line=dict(color=COLORS["muted"], width=1, dash="dot"),
                      annotation_text=f"base {spec['base_year']}", annotation_position="top left",
                      annotation_font=dict(size=10, color=COLORS["muted"]))

    source_line = (
        f"Source: {spec['source']} · {spec['series_id']}<br>"
        f"{freq} · {spec['seasonal_adjustment'].split(' (')[0]} · "
        f"latest obs. {format_period(latest[0], freq) if latest else 'n/a'}"
    )
    fig.update_layout(
        title=dict(text=f"<b>{spec['name']}</b>" + (" – year-over-year % change" if measure == "yoy" else ""),
                   font=dict(size=15, color=COLORS["blue"]), x=0, xanchor="left"),
        height=height,
        margin=dict(l=10, r=40, t=50, b=85),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        showlegend=False,
        hovermode="x unified" if key != "gdp" else "closest",
        font=dict(family="Inter, Segoe UI, Arial, sans-serif", color=COLORS["text"]),
        yaxis=dict(title=dict(text=unit, font=dict(size=11)), gridcolor=COLORS["gray_grid"], zeroline=False),
        xaxis=dict(showgrid=False, linecolor=COLORS["gray_grid"]),
    )
    fig.add_annotation(
        text=source_line, xref="paper", yref="paper", x=0, y=0, yshift=-30, showarrow=False,
        xanchor="left", yanchor="top", align="left", font=dict(size=10, color=COLORS["muted"]),
    )
    return fig


def eurostat_api_link(key: str) -> str:
    es = INDICATORS[key]["eurostat"]
    params = build_eurostat_params(es["filters"], sinceTimePeriod="2019-01" if not INDICATORS[key]["frequency"].startswith("Quarter") else "2019-Q1")
    return eurostat_url(es["dataset"]) + "?" + urlencode(params)


def metadata_html(key: str, df: pd.DataFrame, origin: str, measure: str = "value") -> str:
    spec = INDICATORS[key]
    freq = spec["frequency"]
    latest = latest_observation(df, measure)
    unit = spec["unit"] if measure == "value" else "% change on same period of previous year"
    transformation = spec["transformation"]
    if measure == "yoy":
        lag = spec["yoy_periods"]
        transformation = f"Calculated: ((Index_t / Index_t-{lag}) - 1) x 100 from the official index levels."
    if key == "eurron":
        links = (
            f'<a href="{config.BNR_INFO_PAGE}" target="_blank">BNR reference rates (curs.bnr.ro)</a> · '
            f'<a href="{config.BNR_DAILY_XML}" target="_blank">daily XML</a> · '
            f'<a href="{config.BNR_YEAR_XML.format(year=pd.Timestamp.now().year)}" target="_blank">yearly XML archive</a>'
        )
    else:
        links = (
            f'<a href="{spec["source_url"]}" target="_blank">Eurostat data browser: {spec["dataset"]}</a> · '
            f'<a href="{html.escape(eurostat_api_link(key))}" target="_blank">API query (JSON)</a>'
        )
    rows = [
        ("Units", unit),
        ("Frequency", freq),
        ("Primary source", spec["source_long"]),
        ("Dataset / series", f"<code>{html.escape(spec['series_id'])}</code>"),
        ("Latest observation", format_period(latest[0], freq) if latest else "n/a"),
        ("Seasonal adjustment", spec["seasonal_adjustment"]),
        ("Transformation", html.escape(transformation)),
        ("Sample period", sample_label(df.dropna(subset=[measure]), freq)),
        ("Source link", links),
    ]
    if origin != "live":
        rows.append(("Data status", f'<span class="warn">Showing {html.escape(origin)} data – the live source request failed.</span>'))
    body = "".join(f'<tr><td class="k">{k}</td><td>{v}</td></tr>' for k, v in rows)
    return f'<div class="meta"><table>{body}</table></div>'


# ---------------------------------------------------------------------------
# Summary cards
# ---------------------------------------------------------------------------
def card_html(key: str, df: pd.DataFrame, origin: str) -> str:
    spec = INDICATORS[key]
    latest = latest_observation(df)
    if latest is None:
        return f'<div class="card"><div class="name">{spec["name"]}</div><div class="value">n/a</div></div>'
    d, v = latest
    change = change_from_previous(df, spec["change_kind"])
    prev = previous_observation(df)
    decimals_change = 2 if key == "eurron" else 1
    if change is None:
        chg_html = ""
    else:
        cls = "up" if change > 1e-12 else ("down" if change < -1e-12 else "flat")
        arrow = "▲" if cls == "up" else ("▼" if cls == "down" else "■")
        label = format_change(change, spec["change_kind"], decimals_change)
        extra = ""
        if key == "eurron":
            extra = f" · leu {interpret_fx_move(prev[1], v)}"
        chg_html = (
            f'<span class="chg {cls}">{arrow} {label} vs {format_period(prev[0], spec["frequency"])}{extra}</span>'
        )
    yoy_html = ""
    if spec.get("yoy_periods") and "yoy" in df:
        yrow = df.loc[df["date"] == d, "yoy"]
        if not yrow.empty and pd.notna(yrow.iloc[0]):
            yoy_html = f'<div class="date">Year-over-year: {yrow.iloc[0]:+.1f}% (calculated)</div>'
    origin_html = (
        f'<div class="origin live">Live data</div>' if origin == "live"
        else f'<div class="origin cached">⚠ {html.escape(origin)}</div>'
    )
    return f"""
<div class="card">
  <div class="name">{html.escape(spec['name'])}</div>
  <div class="value">{format_value(v, spec['decimals'], spec['unit_short'])}</div>
  <div class="unit">{html.escape(spec['unit'])}</div>
  <div class="date">Latest observation: <b>{format_period(d, spec['frequency'])}</b> · {spec['frequency'].lower()}</div>
  {yoy_html}
  {chg_html}
  {origin_html}
</div>"""


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🇷🇴 Romania Economic Monitor")
    st.caption("Official data: Eurostat and the National Bank of Romania (BNR).")
    if st.button("🔄 Refresh Data", type="primary", width="stretch",
                 help="Clear the cache and retrieve the newest data from the official sources."):
        fetch_live.clear()
        load_snapshot.clear()
        st.session_state["manual_refresh_at"] = utc_now_iso()
        st.rerun()
    st.caption(
        f"Live data are cached for {LIVE_TTL_SECONDS // 3600} hours to avoid unnecessary API calls. "
        "The button clears the cache."
    )
    if st.session_state.get("manual_refresh_at"):
        st.caption(f"Manual refresh requested: {fmt_utc(st.session_state['manual_refresh_at'])}")
    st.divider()
    st.markdown("**Sources**")
    st.markdown(
        "- [Eurostat database](https://ec.europa.eu/eurostat/data/database)\n"
        "- [BNR reference rates (XML)](https://curs.bnr.ro/)\n"
        "- [INSSE](https://insse.ro/cms/en)"
    )

D = assemble_data()
series, origin = D["series"], D["origin"]

st.title("Romania Economic Monitor")
st.markdown('<div class="flag-bar"></div>', unsafe_allow_html=True)
st.markdown(
    "**Question:** How is Romania’s economy performing in terms of growth, inflation, employment, production, "
    "household income, and exchange-rate stability?"
)

# Refresh status strip -------------------------------------------------------
failed_live = [k for k in INDICATOR_KEYS if origin.get(k) != "live"]
c1, c2 = st.columns([1, 2])
with c1:
    ts, src = D["last_success"]
    st.markdown(
        f'<div class="status-box"><div>Last successful refresh (all six series retrieved and processed)</div>'
        f'<div class="big">{fmt_utc(ts)}</div><div style="font-size:.8rem;color:{COLORS["muted"]}">via {src or "n/a"}</div></div>',
        unsafe_allow_html=True,
    )
with c2:
    items = " · ".join(
        f"<b>{INDICATORS[k]['short_name']}</b>: "
        f"{format_period(latest_observation(series[k])[0], INDICATORS[k]['frequency']) if k in series and latest_observation(series[k]) else 'n/a'}"
        for k in INDICATOR_KEYS
    )
    st.markdown(
        f'<div class="status-box"><div>Latest observation date of each series</div>'
        f'<div style="font-size:.9rem;margin-top:.2rem">{items}</div></div>',
        unsafe_allow_html=True,
    )
if failed_live:
    st.warning(
        "The latest live request failed for: "
        + ", ".join(INDICATORS[k]["name"] for k in failed_live)
        + ". The most recent successfully retrieved data are shown for these series and are marked as cached. "
        + " ".join(f"[{k}] {e}" for k, e in D["live"]["errors"].items())
    )
missing = [k for k in INDICATOR_KEYS if k not in series]
if missing:
    st.error("No data (live or cached) available for: " + ", ".join(INDICATORS[k]["name"] for k in missing))

tabs = st.tabs(["Economic Overview", "Indicator Details", "Data Verification", "Refresh Log", "Methodology"])

# ---------------------------------------------------------------------------
# Tab 1: Overview
# ---------------------------------------------------------------------------
with tabs[0]:
    for row in (INDICATOR_KEYS[:3], INDICATOR_KEYS[3:]):
        cols = st.columns(3)
        for col, key in zip(cols, row):
            with col:
                if key in series:
                    st.markdown(card_html(key, series[key], origin[key]), unsafe_allow_html=True)
    st.caption(
        "Change badges compare the two most recent observations: percentage points (pp) for rates, percent for "
        "index levels and the exchange rate. Red marks a decrease in the number shown, blue an increase."
    )
    st.markdown("---")
    for i in range(0, len(INDICATOR_KEYS), 2):
        cols = st.columns(2)
        for col, key in zip(cols, INDICATOR_KEYS[i:i + 2]):
            if key not in series:
                continue
            with col:
                st.plotly_chart(build_chart(key, series[key]), width="stretch", key=f"ov_{key}")
                st.markdown(metadata_html(key, series[key], origin[key]), unsafe_allow_html=True)
                st.markdown(f'<div class="interp"><b>Interpretation.</b> {html.escape(interpret(key, series[key]))}</div>',
                            unsafe_allow_html=True)
                st.write("")

# ---------------------------------------------------------------------------
# Tab 2: Details
# ---------------------------------------------------------------------------
with tabs[1]:
    available = [k for k in INDICATOR_KEYS if k in series]
    key = st.selectbox("Indicator", available, format_func=lambda k: INDICATORS[k]["name"])
    spec = INDICATORS[key]
    df = series[key].sort_values("date")
    measure = "value"
    if spec.get("yoy_periods") and "yoy" in df:
        choice = st.radio("Show", ["Index level (official)", "Year-over-year % change (calculated)"], horizontal=True)
        measure = "yoy" if choice.startswith("Year") else "value"
    dmin, dmax = df["date"].min().date(), df["date"].max().date()
    start, end = st.slider("Period", min_value=dmin, max_value=dmax, value=(dmin, dmax), format="YYYY-MM-DD")
    view = df[(df["date"] >= pd.Timestamp(start)) & (df["date"] <= pd.Timestamp(end))]
    if view.dropna(subset=[measure]).empty:
        st.info("No observations in the selected period.")
    else:
        st.plotly_chart(build_chart(key, view, measure, height=460), width="stretch", key="detail_chart")
        st.markdown(metadata_html(key, view, origin[key], measure), unsafe_allow_html=True)
        valid = view.dropna(subset=[measure])
        s1, s2, s3, s4 = st.columns(4)
        dec = spec["decimals"] if measure == "value" else 1
        lo, hi = valid.loc[valid[measure].idxmin()], valid.loc[valid[measure].idxmax()]
        s1.metric("Observations", f"{len(valid):,}")
        s2.metric("Average", f"{valid[measure].mean():,.{dec}f}")
        s3.metric("Minimum", f"{lo[measure]:,.{dec}f}")
        s3.caption(f"in {format_period(lo['date'], spec['frequency'])}")
        s4.metric("Maximum", f"{hi[measure]:,.{dec}f}")
        s4.caption(f"in {format_period(hi['date'], spec['frequency'])}")
    if spec.get("substitution_note"):
        st.info("**Source substitution.** " + spec["substitution_note"])
    if key == "eurron":
        st.info(
            "**Quotation convention: RON per EUR.** The number shows how many Romanian lei are needed to buy one euro. "
            "An increase means the leu **depreciated** against the euro (more lei per euro); a decrease means the leu "
            "**appreciated** against the euro (fewer lei per euro)."
        )
    st.markdown(f'<div class="interp"><b>Interpretation.</b> {html.escape(interpret(key, df))}</div>',
                unsafe_allow_html=True)
    st.markdown("#### Data")
    table = view.copy()
    table["period"] = table["date"].map(lambda d: format_period(d, spec["frequency"]))
    cols = ["period", "date", "value"] + [c for c in ("yoy", "yoy_base_date", "yoy_base_value", "status") if c in table]
    table = table[cols].sort_values("date", ascending=False)
    st.dataframe(table, width="stretch", hide_index=True)
    st.download_button("Download CSV", table.to_csv(index=False).encode("utf-8"),
                       file_name=f"romania_{key}.csv", mime="text/csv")

# ---------------------------------------------------------------------------
# Tab 3: Verification
# ---------------------------------------------------------------------------
def show_verification_table(vdf: pd.DataFrame) -> None:
    view = vdf.rename(columns={
        "indicator": "Indicator", "check_type": "Check", "dataset_id": "Dataset / series",
        "observation_date": "Observation", "official_value": "Official value",
        "dashboard_value": "Dashboard value", "difference": "Difference", "tolerance": "Tolerance",
        "result": "Result", "source_link": "Source link", "checked_at_utc": "Checked at (UTC)",
    })
    show = ["Indicator", "Check", "Dataset / series", "Observation", "Official value", "Dashboard value",
            "Difference", "Tolerance", "Result", "Source link", "Checked at (UTC)"]

    def color_result(val: str) -> str:
        return f"color: {COLORS['blue']}; font-weight: 700" if val == "PASS" else f"color: {COLORS['red']}; font-weight: 700"

    st.dataframe(
        view[show].style.map(color_result, subset=["Result"]),
        width="stretch", hide_index=True,
        column_config={"Source link": st.column_config.LinkColumn("Source link")},
    )
    with st.expander("Calculation inputs, formulas and official requests"):
        for _, r in vdf.iterrows():
            st.markdown(f"**{r['indicator']} – {r['check_type']} ({r['observation_date']}): {r['result']}**")
            st.markdown(f"- {r['calculation']}")
            st.markdown(f"- Official request: `{r['official_request']}`")
            if isinstance(r.get("evidence_file"), str) and r["evidence_file"]:
                st.markdown(f"- Evidence saved in the repository: `{r['evidence_file']}`")


with tabs[2]:
    st.markdown(
        "Each indicator’s latest observation is re-retrieved from the official source with a **separate request** "
        "and compared with the value displayed by the dashboard. Locally calculated year-over-year changes are "
        "recomputed from official index levels, and official growth rates are cross-checked against levels."
    )
    st.markdown("#### Latest automated verification (refresh pipeline)")
    if config.VERIFICATION_CSV.exists():
        vdf = pd.read_csv(config.VERIFICATION_CSV)
        n_pass = int((vdf["result"] == "PASS").sum())
        if n_pass == len(vdf):
            st.success(f"{n_pass} of {len(vdf)} checks passed – all six indicators verified "
                       f"(run at {fmt_utc(vdf['checked_at_utc'].max())}).")
        else:
            st.error(f"{len(vdf) - n_pass} of {len(vdf)} checks FAILED (run at {fmt_utc(vdf['checked_at_utc'].max())}).")
        show_verification_table(vdf)
    else:
        st.info("No verification file found yet. Run `python refresh_data.py` to create data/verification.csv.")

    st.markdown("#### Run verification now against the live data shown above")
    if st.button("Run live verification"):
        live_results = D["live"]["results"]
        if len(live_results) < len(INDICATOR_KEYS):
            st.error("Live verification needs all six series to be retrieved live; at least one live request failed.")
        else:
            with st.spinner("Querying the official sources ..."):
                import tempfile
                from pathlib import Path
                recs, errs = run_verification(live_results, evidence_dir=Path(tempfile.mkdtemp()))
            ok = verified_keys(recs)
            if len(ok) == len(INDICATOR_KEYS):
                st.success(f"All {len(recs)} live checks passed.")
            else:
                st.error(f"Live verification failed for: {', '.join(sorted(set(INDICATOR_KEYS) - ok))}. {errs}")
            show_verification_table(records_to_frame(recs))

# ---------------------------------------------------------------------------
# Tab 4: Refresh log
# ---------------------------------------------------------------------------
with tabs[3]:
    a, b = st.columns(2)
    with a:
        st.markdown("#### Last successful refresh")
        ts, src = D["last_success"]
        st.markdown(f"**{fmt_utc(ts)}** – {src or 'n/a'}")
        st.caption("A refresh is recorded as successful only if all six required series were retrieved and processed.")
        snap_ts = D["snapshot_meta"].get("last_successful_refresh_utc")
        st.markdown(f"- Automated pipeline (retrieved + processed + verified): **{fmt_utc(snap_ts)}**")
        st.markdown(f"- Latest live retrieval by this dashboard: **{fmt_utc(D['live']['finished_at'])}** "
                    f"({D['live']['status']})")
    with b:
        st.markdown("#### Latest observation of each series")
        rows = []
        for k in INDICATOR_KEYS:
            lo = latest_observation(series[k]) if k in series else None
            rows.append({
                "Indicator": INDICATORS[k]["name"],
                "Frequency": INDICATORS[k]["frequency"],
                "Latest observation": format_period(lo[0], INDICATORS[k]["frequency"]) if lo else "n/a",
                "Data shown": origin.get(k, "unavailable"),
                "Retrieved at": fmt_utc(D["retrieved_at"].get(k)),
                "Source last updated": D["source_updated"].get(k) or ("BNR: daily after 13:00" if k == "eurron" else "n/a"),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    st.markdown("#### Refresh log (data/refresh_log.csv – automated pipeline)")
    log = read_refresh_log()
    if log.empty:
        st.info("The refresh log is empty.")
    else:
        st.dataframe(log.iloc[::-1], width="stretch", hide_index=True)
    st.markdown("#### Live retrievals by this dashboard instance")
    st.dataframe(pd.DataFrame(D["session_log"]).iloc[::-1], width="stretch", hide_index=True)

# ---------------------------------------------------------------------------
# Tab 5: Methodology
# ---------------------------------------------------------------------------
with tabs[4]:
    st.markdown("#### Indicators")
    meth = pd.DataFrame([
        {
            "Indicator": s["name"],
            "Source": s["source"],
            "Dataset / series": s["series_id"],
            "Frequency": s["frequency"],
            "Unit": s["unit"],
            "Seasonal adjustment": s["seasonal_adjustment"],
            "Transformation": s["transformation"],
            "Link": s["source_url"],
        }
        for s in INDICATORS.values()
    ])
    st.dataframe(meth, width="stretch", hide_index=True,
                 column_config={"Link": st.column_config.LinkColumn("Link")})
    st.markdown(
        f"""
#### Sample
All series start in January 2019 (2019-Q1 for quarterly data) and run to the latest published observation.
Index series are downloaded from 2018 so that year-over-year changes exist for every 2019 observation.

#### Transformations
- **Real GDP growth** and **HICP inflation** use the *official* Eurostat year-over-year rates
  (`CLV_PCH_SM`, `RCH_A`). They are cross-checked against
  `((X_t / X_t-k) - 1) × 100` computed from official levels (GDP chain-linked volumes, k = 4 quarters;
  HICP index 2025=100, k = 12 months).
- **Industrial production** and **wages & salaries** are shown as official index levels. Their
  year-over-year change is calculated locally as `((Index_t / Index_t-12 months) - 1) × 100`, matching
  observations by calendar date (a missing comparison period gives a missing growth rate, never an estimate).
- Missing observations returned by a source (e.g. a period announced but not yet published) are dropped; they are
  never filled, interpolated or replaced by another source.

#### EUR/RON quotation convention
The exchange rate is the official BNR reference rate quoted as **RON per EUR** (lei needed for one euro).
An **increase** means the leu **depreciated** against the euro; a **decrease** means the leu **appreciated**.

#### Source substitution
{INDICATORS['earnings']['substitution_note']}

#### HICP dataset change
Eurostat moved the HICP to the ECOICOP version 2 classification in 2026: the former dataset `prc_hicp_manr`
ends in December 2025, so the dashboard uses its successor `prc_hicp_minr` (which contains the full history
from 1996 under the new classification).

#### Refresh and caching
- GitHub Actions runs `refresh_data.py` every weekday at 12:00 UTC, verifies all series, saves the data and the
  refresh log, and commits them when files change. A run fails if any series cannot be retrieved or verified.
- The dashboard retrieves live data on first load and caches them for {LIVE_TTL_SECONDS // 3600} hours. **Refresh Data**
  clears the cache. If a live request fails, the most recent successful data are shown and clearly labelled as cached.

#### Limitations
- Official data are revised; provisional values (Eurostat flag `p`) can change.
- The earnings indicator is a nominal hourly wages-and-salaries index, not net monthly earnings in lei.
- Monthly unemployment for Romania is based on the Labour Force Survey and can be revised when quarterly results are final.
- Interpretations describe movements only; they do not identify causes.
"""
    )

st.markdown("---")
st.caption(
    f"Romania Economic Monitor · Data: Eurostat, National Bank of Romania · Page rendered "
    f"{datetime.now(timezone.utc).strftime('%d %b %Y %H:%M UTC')}"
)
