"""Refresh pipeline: retrieve, process, verify, save and log all six indicators.

Usage::

    python refresh_data.py

Exit code 0 and the line ``SUCCESS: All six Romanian economic indicators were
retrieved, processed, and verified.`` only when every required series was
retrieved, processed and passed verification. Otherwise the previously saved
data are left untouched, a FAILED row is appended to the refresh log and the
script exits with code 1 (so the GitHub Actions run fails visibly).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pandas as pd

import config
from data_fetcher import IndicatorResult, fetch_all, utc_now_iso
from transformations import determine_refresh_status, latest_observation, period_code
from verification import (
    run_verification,
    verified_keys,
    write_verification_csv,
    write_verification_report,
)

LOG_COLUMNS = (
    [
        "refresh_start_utc",
        "refresh_end_utc",
        "run_environment",
        "status",
        "series_requested",
        "series_retrieved",
        "series_verified",
    ]
    + [f"latest_{k}" for k in config.INDICATOR_KEYS]
    + ["error_message"]
)


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------
def series_path(key: str, series_dir: Path | None = None) -> Path:
    return (series_dir or config.SERIES_DIR) / f"{key}.csv"


def save_series(results: dict[str, IndicatorResult], series_dir: Path | None = None) -> None:
    series_dir = series_dir or config.SERIES_DIR
    series_dir.mkdir(parents=True, exist_ok=True)
    for key, res in results.items():
        df = res.data.copy()
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        for col in [c for c in df.columns if c.endswith("_base_date")]:
            df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d")
        df.to_csv(series_path(key, series_dir), index=False)


def load_saved_series(series_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for key in config.INDICATOR_KEYS:
        p = series_path(key, series_dir)
        if p.exists():
            df = pd.read_csv(p)
            df["date"] = pd.to_datetime(df["date"])
            out[key] = df
    return out


def load_metadata(path: Path | None = None) -> dict:
    path = path or config.METADATA_FILE
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_metadata(results: dict[str, IndicatorResult], completed_at: str, path: Path | None = None) -> dict:
    path = path or config.METADATA_FILE
    meta = {
        "last_successful_refresh_utc": completed_at,
        "series": {
            key: {
                "retrieved_at_utc": res.retrieved_at,
                "source_last_updated": res.source_updated,
                "request_urls": res.request_urls,
                "observations": int(len(res.data)),
                "missing_values_dropped": int(res.missing_dropped),
                "first_observation": pd.Timestamp(res.data["date"].min()).strftime("%Y-%m-%d"),
                "latest_observation": pd.Timestamp(res.data["date"].max()).strftime("%Y-%m-%d"),
            }
            for key, res in results.items()
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def append_refresh_log(row: dict, path: Path | None = None) -> None:
    path = path or config.REFRESH_LOG_CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame([{c: row.get(c, "") for c in LOG_COLUMNS}], columns=LOG_COLUMNS)
    if path.exists() and path.stat().st_size > 0:
        old = pd.read_csv(path, dtype=str, keep_default_na=False)
        new = pd.concat([old, new.astype(str)], ignore_index=True)
    new = new.reindex(columns=LOG_COLUMNS + [c for c in new.columns if c not in LOG_COLUMNS]).fillna("")
    new.to_csv(path, index=False)


def read_refresh_log(path: Path | None = None) -> pd.DataFrame:
    path = path or config.REFRESH_LOG_CSV
    if path.exists() and path.stat().st_size > 0:
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    return pd.DataFrame(columns=LOG_COLUMNS)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def run_refresh(persist: bool = True, log_path: Path | None = None, verbose: bool = True) -> dict:
    """Run the full pipeline. Returns a summary dict (always; never raises for source errors)."""
    start = utc_now_iso()

    def say(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    say(f"[{start}] Refresh started - requesting {config.N_REQUIRED_SERIES} series")
    results, fetch_errors = fetch_all()
    for key in config.INDICATOR_KEYS:
        if key in results:
            r = results[key]
            say(f"  OK    {key:<22} {len(r.data):>5} obs, latest {r.data['date'].max():%Y-%m-%d}")
        else:
            say(f"  FAIL  {key:<22} {fetch_errors.get(key)}")

    records, verify_errors = [], {}
    if not fetch_errors:
        say("Running verification checks ...")
        if persist and config.EVIDENCE_DIR.exists():
            shutil.rmtree(config.EVIDENCE_DIR)  # keep only evidence for the current run
        records, verify_errors = run_verification(results, evidence_dir=config.EVIDENCE_DIR)
        for r in records:
            say(f"  {r.result}  {r.indicator_key:<22} {r.check_type:<42} {r.observation_date:<10} "
                f"official={r.official_value} dashboard={r.dashboard_value}")

    passed = verified_keys(records)
    status = determine_refresh_status(config.INDICATOR_KEYS, results.keys(), passed)
    end = utc_now_iso()

    errors = dict(fetch_errors)
    for k, v in verify_errors.items():
        errors.setdefault(k, f"verification error: {v}")
    for r in records:
        if r.result != "PASS":
            errors.setdefault(r.indicator_key, f"verification failed ({r.check_type}, {r.observation_date})")
    error_message = "; ".join(f"{k}: {v}" for k, v in errors.items())

    dates = {}
    for k, res in results.items():
        latest = latest_observation(res.data)
        dates[k] = period_code(latest[0], config.INDICATORS[k]["frequency"]) if latest else ""
    log_row = {
        "refresh_start_utc": start,
        "refresh_end_utc": end,
        "run_environment": "github-actions" if os.environ.get("GITHUB_ACTIONS") == "true" else "local",
        "status": status,
        "series_requested": config.N_REQUIRED_SERIES,
        "series_retrieved": len(results),
        "series_verified": len(passed),
        "error_message": error_message,
        **{f"latest_{k}": dates.get(k) or "" for k in config.INDICATOR_KEYS},
    }

    if persist:
        if records:
            write_verification_csv(records)
        if status == "SUCCESS":
            save_series(results)
            save_metadata(results, end)
            write_verification_report(records, end)
        append_refresh_log(log_row, log_path)

    return {
        "status": status,
        "start": start,
        "end": end,
        "results": results,
        "fetch_errors": fetch_errors,
        "records": records,
        "errors": errors,
        "log_row": log_row,
    }


def main() -> int:
    summary = run_refresh(persist=True)
    if summary["status"] == "SUCCESS":
        print(config.SUCCESS_MESSAGE)
        return 0
    print(f"FAILURE: refresh did not complete successfully. {summary['log_row']['error_message']}", file=sys.stderr)
    print("Previously saved data were left unchanged.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
