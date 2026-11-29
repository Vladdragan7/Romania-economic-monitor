"""Automated verification of dashboard values against the official sources.

For every indicator the latest observation shown by the dashboard is checked
against a *separate* request to the official source:

* Eurostat series: an independent API call that asks only for the
  verification period(s) (``time=`` parameter instead of ``sinceTimePeriod``).
* BNR EUR/RON: the official ``nbrfxrates10days.xml`` file (last ten fixings),
  which is a different file from the yearly archives used to build the
  dashboard series.

Values calculated locally (year-over-year changes) and the official
growth rates (cross-check) are recomputed from the official index levels,
and the inputs and formula are recorded. Raw source responses are saved to
``data/evidence/`` as evidence.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

import config
from data_fetcher import (
    IndicatorResult,
    _new_session,
    fetch_bnr_recent,
    fetch_eurostat_observation,
    utc_now_iso,
)
from transformations import latest_observation, period_code, yoy_percent

VERIFICATION_COLUMNS = [
    "indicator_key",
    "indicator",
    "check_type",
    "dataset_id",
    "observation_date",
    "official_value",
    "dashboard_value",
    "difference",
    "tolerance",
    "result",
    "calculation",
    "official_request",
    "source_link",
    "evidence_file",
    "checked_at_utc",
]


@dataclass
class VerificationRecord:
    indicator_key: str
    indicator: str
    check_type: str
    dataset_id: str
    observation_date: str
    official_value: float | None
    dashboard_value: float | None
    difference: float | None
    tolerance: float
    result: str
    calculation: str
    official_request: str
    source_link: str
    evidence_file: str
    checked_at_utc: str


# ---------------------------------------------------------------------------
# Tolerance logic
# ---------------------------------------------------------------------------
def within_tolerance(official: float | None, displayed: float | None, tolerance: float) -> bool:
    """True if |official - displayed| <= tolerance. Missing values never pass."""
    if official is None or displayed is None:
        return False
    try:
        a, b = float(official), float(displayed)
    except (TypeError, ValueError):
        return False
    if math.isnan(a) or math.isnan(b) or tolerance < 0:
        return False
    return abs(a - b) <= tolerance + 1e-12


def direct_tolerance(decimals: int) -> float:
    """Tolerance for a directly reported value: half a unit of the next decimal place.

    One decimal published (e.g. 6.3) -> 0.005; four decimals (e.g. 5.0811) -> 0.000005.
    """
    return 0.5 * 10 ** (-(decimals + 1))


# Official growth rates are published rounded to one decimal, while the
# cross-check recomputes them from published levels: allow the 0.05 rounding
# band plus a margin for rounding of the levels themselves.
CROSS_CHECK_TOLERANCE = 0.06
# Locally calculated changes use exactly the same official inputs, so only
# floating-point noise is tolerated.
LOCAL_CALC_TOLERANCE = 0.001


def make_record(
    key: str,
    check_type: str,
    observation_date: str,
    official: float | None,
    displayed: float | None,
    tolerance: float,
    calculation: str,
    request: str,
    evidence: str,
    dataset_id: str | None = None,
    checked_at: str | None = None,
) -> VerificationRecord:
    spec = config.INDICATORS[key]
    ok = within_tolerance(official, displayed, tolerance)
    diff = None
    if official is not None and displayed is not None:
        diff = float(displayed) - float(official)
    return VerificationRecord(
        indicator_key=key,
        indicator=spec["name"],
        check_type=check_type,
        dataset_id=dataset_id or spec["series_id"],
        observation_date=observation_date,
        official_value=official,
        dashboard_value=displayed,
        difference=diff,
        tolerance=tolerance,
        result="PASS" if ok else "FAIL",
        calculation=calculation,
        official_request=request,
        source_link=spec["source_url"],
        evidence_file=evidence,
        checked_at_utc=checked_at or utc_now_iso(),
    )


def _save_evidence(name: str, content: bytes | dict, evidence_dir: Path) -> str:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    path = evidence_dir / name
    if isinstance(content, dict):
        path.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
    else:
        path.write_bytes(content)
    return str(path.relative_to(config.ROOT_DIR)) if path.is_relative_to(config.ROOT_DIR) else str(path)


def _fmt(x: float | None, d: int = 4) -> str:
    return "n/a" if x is None else f"{x:.{d}f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# Per-indicator checks
# ---------------------------------------------------------------------------
def _verify_eurostat(key: str, res: IndicatorResult, evidence_dir: Path, session) -> list[VerificationRecord]:
    spec = config.INDICATORS[key]
    es = spec["eurostat"]
    freq = spec["frequency"]
    records: list[VerificationRecord] = []

    latest = latest_observation(res.data)
    if latest is None:
        return [make_record(key, "direct", "n/a", None, None, direct_tolerance(spec["decimals"]),
                            "No observation available", "", "")]
    date, displayed = latest
    period = period_code(date, freq)
    prior_period = period_code(date - pd.DateOffset(months=12), freq)

    # 1) Direct value: separate single-period request.
    values, payload, url = fetch_eurostat_observation(es["dataset"], es["filters"], [period], session)
    ev = _save_evidence(f"{key}_direct_{period}.json", payload, evidence_dir)
    official = values.get(period)
    records.append(
        make_record(
            key, "direct", period, official, displayed, direct_tolerance(spec["decimals"]),
            f"Official value for {period} retrieved with a separate single-period API request; "
            f"dashboard value = latest observation of the series.",
            url, ev,
        )
    )

    # 2) Transformed values.
    if key in ("gdp", "hicp"):
        level_unit = "CLV20_MNAC" if key == "gdp" else "I25"
        level_label = "GDP, chain-linked volumes (2020 prices, million RON)" if key == "gdp" else "HICP index (2025=100)"
        lag = "t-4 quarters" if key == "gdp" else "t-12 months"
        filters = dict(es["filters"], unit=level_unit)
        lv, lpayload, lurl = fetch_eurostat_observation(es["dataset"], filters, [prior_period, period], session)
        ev2 = _save_evidence(f"{key}_crosscheck_{period}.json", lpayload, evidence_dir)
        cur, prev = lv.get(period), lv.get(prior_period)
        computed = yoy_percent(cur, prev) if cur is not None and prev is not None else None
        computed = None if computed is not None and math.isnan(computed) else computed
        series_id = f"{es['dataset']} | unit={level_unit} vs unit={es['filters']['unit']}"
        records.append(
            make_record(
                key, "cross-check (calculated from levels)", period, computed, displayed, CROSS_CHECK_TOLERANCE,
                f"(({level_label} {period} = {_fmt(cur, 2)}) / ({level_label} {prior_period} [{lag}] = {_fmt(prev, 2)}) - 1) x 100 "
                f"= {_fmt(computed, 4)}; compared with official rounded rate {_fmt(displayed, 2)}",
                lurl, ev2, dataset_id=series_id,
            )
        )
    elif spec.get("yoy_periods"):
        row = res.data.loc[res.data["date"] == date].iloc[0]
        dash_yoy = None if pd.isna(row.get("yoy")) else float(row["yoy"])
        lv, lpayload, lurl = fetch_eurostat_observation(es["dataset"], es["filters"], [prior_period, period], session)
        ev2 = _save_evidence(f"{key}_yoy_{period}.json", lpayload, evidence_dir)
        cur, prev = lv.get(period), lv.get(prior_period)
        computed = yoy_percent(cur, prev) if cur is not None and prev is not None else None
        computed = None if computed is not None and math.isnan(computed) else computed
        lag = f"t-{spec['yoy_periods']}"
        records.append(
            make_record(
                key, "transformed (YoY % calculated by dashboard)", period, computed, dash_yoy, LOCAL_CALC_TOLERANCE,
                f"((Index {period} = {_fmt(cur, 2)}) / (Index {prior_period} [{lag}] = {_fmt(prev, 2)}) - 1) x 100 "
                f"= {_fmt(computed, 4)}",
                lurl, ev2,
            )
        )
    return records


def _verify_bnr(res: IndicatorResult, evidence_dir: Path, session) -> list[VerificationRecord]:
    spec = config.INDICATORS["eurron"]
    recent, raw, url = fetch_bnr_recent(session)
    ev = _save_evidence("eurron_nbrfxrates10days.xml", raw, evidence_dir)
    latest = latest_observation(res.data)
    if latest is None:
        return [make_record("eurron", "direct", "n/a", None, None, direct_tolerance(4), "No observation", url, ev)]
    date, displayed = latest
    match = recent.loc[recent["date"] == date, "value"]
    official = float(match.iloc[0]) if not match.empty else None
    note = (
        f"EUR rate for {date:%Y-%m-%d} read from the official BNR file of the last ten fixings "
        f"(separate from the yearly archive nbrfxrates{date.year}.xml used for the chart)."
    )
    if official is None:
        note += " The date was not found in the ten-day file."
    return [make_record("eurron", "direct", date.strftime("%Y-%m-%d"), official, displayed,
                        direct_tolerance(spec["decimals"]), note, url, ev)]


def run_verification(
    results: dict[str, IndicatorResult],
    evidence_dir: Path | None = None,
) -> tuple[list[VerificationRecord], dict[str, str]]:
    """Verify every retrieved indicator.

    Returns (records, errors). An indicator counts as verified only if every
    one of its checks passed.
    """
    evidence_dir = evidence_dir or config.EVIDENCE_DIR
    session = _new_session()
    records: list[VerificationRecord] = []
    errors: dict[str, str] = {}
    for key in config.INDICATOR_KEYS:
        if key not in results:
            errors[key] = "not retrieved"
            continue
        try:
            if key == "eurron":
                records.extend(_verify_bnr(results[key], evidence_dir, session))
            else:
                records.extend(_verify_eurostat(key, results[key], evidence_dir, session))
        except Exception as exc:  # noqa: BLE001
            errors[key] = f"{type(exc).__name__}: {exc}"
            spec = config.INDICATORS[key]
            records.append(make_record(key, "direct", "n/a", None, None, direct_tolerance(spec["decimals"]),
                                       f"Verification request failed: {exc}", "", ""))
    return records, errors


def verified_keys(records: list[VerificationRecord]) -> set[str]:
    """Indicators whose checks all passed (at least one check required)."""
    by_key: dict[str, list[str]] = {}
    for r in records:
        by_key.setdefault(r.indicator_key, []).append(r.result)
    return {k for k, res in by_key.items() if res and all(x == "PASS" for x in res)}


def records_to_frame(records: list[VerificationRecord]) -> pd.DataFrame:
    return pd.DataFrame([asdict(r) for r in records], columns=VERIFICATION_COLUMNS)


def write_verification_csv(records: list[VerificationRecord], path: Path | None = None) -> None:
    path = path or config.VERIFICATION_CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    records_to_frame(records).to_csv(path, index=False)


# ---------------------------------------------------------------------------
# Human-readable report
# ---------------------------------------------------------------------------
def build_verification_report(records: list[VerificationRecord], refresh_time: str) -> str:
    df = records_to_frame(records)
    n_pass = int((df["result"] == "PASS").sum())
    lines = [
        "# Verification Report - Romania Economic Monitor",
        "",
        "_This file is generated automatically by `refresh_data.py` (run daily on weekdays by GitHub Actions). "
        "Do not edit by hand._",
        "",
        f"**Verification run (UTC):** {refresh_time}  ",
        f"**Checks passed:** {n_pass} of {len(df)}  ",
        f"**Indicators fully verified:** {len(verified_keys(records))} of {config.N_REQUIRED_SERIES}",
        "",
        "## Method",
        "",
        "1. The dashboard series are downloaded from the official sources (Eurostat API and BNR XML archives).",
        "2. For each indicator the **latest observation** shown on the dashboard is selected.",
        "3. That observation is retrieved again with a **separate request** to the official source "
        "(Eurostat: a single-period query using the `time=` parameter; BNR: the official ten-day XML file "
        "`nbrfxrates10days.xml`, a different file from the yearly archive used for the chart).",
        "4. The two values are compared. A check passes if |dashboard - official| <= tolerance.",
        "5. Values calculated by the dashboard (year-over-year changes of index series) are recomputed from "
        "the official index levels; official growth rates (GDP, HICP) are additionally cross-checked "
        "against the official levels. Inputs and formula are shown below.",
        "6. The raw official responses used for each check are saved in `data/evidence/`.",
        "",
        "Tolerances: directly reported values - half a unit of the next decimal place "
        "(0.005 for one-decimal series, 0.000005 for the four-decimal exchange rate); "
        f"locally calculated changes - {LOCAL_CALC_TOLERANCE}; cross-checks of officially rounded growth rates "
        f"against levels - {CROSS_CHECK_TOLERANCE} percentage points (0.05 rounding band of a one-decimal rate "
        "plus a margin for rounding of the published levels).",
        "",
        "## Summary table",
        "",
        "| Indicator | Check | Dataset / series | Observation | Official | Dashboard | Difference | Tolerance | Result |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in records:
        lines.append(
            f"| {r.indicator} | {r.check_type} | `{r.dataset_id}` | {r.observation_date} | "
            f"{_fmt(r.official_value, 4)} | {_fmt(r.dashboard_value, 4)} | "
            f"{'n/a' if r.difference is None else f'{r.difference:+.6f}'} | {r.tolerance:g} | **{r.result}** |"
        )
    lines += ["", "## How each observation was checked", ""]
    for key in config.INDICATOR_KEYS:
        spec = config.INDICATORS[key]
        lines.append(f"### {spec['name']}")
        lines.append("")
        lines.append(f"- Source: {spec['source_long']} - [{spec['source_url']}]({spec['source_url']})")
        lines.append(f"- Series: `{spec['series_id']}`")
        if spec.get("substitution_note"):
            lines.append(f"- Source substitution: {spec['substitution_note']}")
        for r in [x for x in records if x.indicator_key == key]:
            lines.append(f"- **{r.check_type}** - observation {r.observation_date}: **{r.result}**")
            lines.append(f"  - {r.calculation}")
            lines.append(f"  - Official request: `{r.official_request}`")
            if r.evidence_file:
                lines.append(f"  - Evidence: `{r.evidence_file}`")
            lines.append(
                f"  - Official = {_fmt(r.official_value, 6)}, dashboard = {_fmt(r.dashboard_value, 6)}, "
                f"difference = {'n/a' if r.difference is None else f'{r.difference:+.6f}'}, "
                f"tolerance = {r.tolerance:g}, checked at {r.checked_at_utc}"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_verification_report(records: list[VerificationRecord], refresh_time: str,
                              path: Path | None = None) -> None:
    path = path or config.VERIFICATION_MD
    path.write_text(build_verification_report(records, refresh_time), encoding="utf-8")
