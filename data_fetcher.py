"""Retrieval of official data from Eurostat and the National Bank of Romania.

* Eurostat: dissemination API, JSON-stat 2.0 responses.
* BNR: official XML reference-rate files (curs.bnr.ro).

Every request uses explicit connect/read timeouts and a bounded number of
retries with exponential back-off for transient failures (timeouts,
connection errors, HTTP 429 and 5xx). Any other failure raises
:class:`DataSourceError` with a readable message. No value is ever
estimated, filled or simulated here.
"""

from __future__ import annotations

import itertools
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

import pandas as pd
import requests

import config
from transformations import add_yoy_change, clean_series, count_missing, filter_sample, period_to_timestamp

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class DataSourceError(RuntimeError):
    """Raised when an official source cannot be retrieved or parsed."""


@dataclass
class IndicatorResult:
    key: str
    data: pd.DataFrame  # columns: date, value[, status][, yoy, yoy_base_date, yoy_base_value]
    retrieved_at: str
    request_urls: list[str]
    source_updated: str | None = None
    missing_dropped: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _new_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": config.USER_AGENT})
    return s


def http_get(
    url: str,
    params: Iterable[tuple[str, str]] | dict | None = None,
    session: requests.Session | None = None,
    retries: int = config.MAX_RETRIES,
    backoff: float = config.RETRY_BACKOFF_SECONDS,
    timeout: tuple[float, float] = (config.CONNECT_TIMEOUT_SECONDS, config.READ_TIMEOUT_SECONDS),
    expect: bytes | None = None,
) -> requests.Response:
    """GET with timeouts and retries. Raises DataSourceError on final failure.

    ``expect``: a byte marker that must appear near the start of a valid
    response body. Official servers occasionally answer HTTP 200 with an
    HTML error/landing page; such responses are retried like transient errors.
    """
    sess = session or _new_session()
    last_error = "unknown error"
    for attempt in range(1, retries + 1):
        try:
            resp = sess.get(url, params=params, timeout=timeout, allow_redirects=True)
            if resp.status_code in RETRYABLE_STATUS:
                last_error = f"HTTP {resp.status_code} from {resp.url}"
            elif resp.status_code >= 400:
                raise DataSourceError(f"HTTP {resp.status_code} from {resp.url}: {resp.text[:300]}")
            elif expect is not None and expect not in resp.content[:4000]:
                last_error = f"unexpected content from {resp.url} (expected {expect!r})"
            else:
                return resp
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < retries:
            time.sleep(backoff * (2 ** (attempt - 1)))
    raise DataSourceError(f"Request failed after {retries} attempts ({url}): {last_error}")


# ---------------------------------------------------------------------------
# Eurostat (JSON-stat 2.0)
# ---------------------------------------------------------------------------
def eurostat_url(dataset: str) -> str:
    return f"{config.EUROSTAT_API}/{dataset}"


def build_eurostat_params(filters: dict[str, str | list[str]], **time_args: Any) -> list[tuple[str, str]]:
    params: list[tuple[str, str]] = [("format", "JSON"), ("lang", "en")]
    for k, v in filters.items():
        for item in v if isinstance(v, (list, tuple)) else [v]:
            params.append((k, item))
    for k, v in time_args.items():
        if v is None:
            continue
        for item in v if isinstance(v, (list, tuple)) else [v]:
            params.append((k, str(item)))
    return params


def parse_jsonstat(payload: dict) -> pd.DataFrame:
    """Flatten a Eurostat JSON-stat 2.0 dataset into a long DataFrame.

    Returns one row per cell of the cube, including cells without a value
    (value = NaN) so that missing observations are visible to the caller.
    """
    if "error" in payload:
        raise DataSourceError(f"Eurostat API error: {payload['error']}")
    try:
        ids: list[str] = payload["id"]
        sizes: list[int] = payload["size"]
        dims = payload["dimension"]
    except KeyError as exc:
        raise DataSourceError(f"Unexpected Eurostat response structure (missing {exc})") from exc

    codes_by_dim: list[list[str]] = []
    for dim in ids:
        index = dims[dim]["category"]["index"]
        if isinstance(index, list):
            codes = list(index)
        else:
            codes = [c for c, _ in sorted(index.items(), key=lambda kv: kv[1])]
        codes_by_dim.append(codes)

    values = payload.get("value", {})
    statuses = payload.get("status", {})

    def _get(container: Any, i: int) -> Any:
        if isinstance(container, list):
            return container[i] if i < len(container) else None
        return container.get(str(i))

    rows = []
    for flat, combo in enumerate(itertools.product(*codes_by_dim)):
        row = dict(zip(ids, combo))
        row["value"] = _get(values, flat)
        row["status"] = _get(statuses, flat)
        rows.append(row)
    df = pd.DataFrame(rows)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    expected = 1
    for s in sizes:
        expected *= s
    if len(df) != expected:
        raise DataSourceError("Eurostat response size does not match its dimensions")
    return df


def eurostat_request(
    dataset: str,
    filters: dict,
    session: requests.Session | None = None,
    **time_args: Any,
) -> tuple[dict, str]:
    """Return (payload, full request URL)."""
    resp = http_get(eurostat_url(dataset), params=build_eurostat_params(filters, **time_args), session=session)
    try:
        payload = resp.json()
    except ValueError as exc:
        raise DataSourceError(f"Eurostat returned non-JSON content for {dataset}") from exc
    return payload, resp.url


def fetch_eurostat_series(
    dataset: str,
    filters: dict,
    since_period: str,
    session: requests.Session | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Retrieve a single Eurostat time series.

    Returns a DataFrame with columns ``date``, ``period``, ``value``,
    ``status`` (missing values retained as NaN) and a metadata dict.
    """
    payload, url = eurostat_request(dataset, filters, session=session, sinceTimePeriod=since_period)
    df = parse_jsonstat(payload)
    non_time = [c for c in df.columns if c not in ("time", "value", "status")]
    for col in non_time:
        if df[col].nunique() > 1:
            raise DataSourceError(
                f"{dataset}: query returned more than one series (dimension {col!r} = {sorted(df[col].unique())})"
            )
    if df.empty:
        raise DataSourceError(f"{dataset}: no observations returned for {filters}")
    out = pd.DataFrame(
        {
            "date": df["time"].map(period_to_timestamp),
            "period": df["time"],
            "value": df["value"],
            "status": df["status"],
        }
    ).sort_values("date")
    meta = {"label": payload.get("label"), "updated": payload.get("updated"), "url": url}
    return out.reset_index(drop=True), meta


def fetch_eurostat_observation(
    dataset: str,
    filters: dict,
    periods: list[str],
    session: requests.Session | None = None,
) -> tuple[dict[str, float], dict, str]:
    """Retrieve specific periods of a single series with a separate API call.

    Returns ({period: value}, raw payload, request URL).
    """
    payload, url = eurostat_request(dataset, filters, session=session, time=list(periods))
    df = parse_jsonstat(payload)
    values = {str(t): (None if pd.isna(v) else float(v)) for t, v in zip(df["time"], df["value"])}
    return values, payload, url


# ---------------------------------------------------------------------------
# National Bank of Romania (XML)
# ---------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_bnr_xml(content: bytes | str, currency: str = "EUR") -> pd.DataFrame:
    """Parse a BNR reference-rate XML file (any namespace version).

    Returns columns ``date`` and ``value`` (RON per 1 unit of ``currency``,
    adjusted for the ``multiplier`` attribute when present).
    """
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise DataSourceError(f"BNR returned invalid XML: {exc}") from exc
    rows = []
    for cube in root.iter():
        if _local(cube.tag) != "Cube":
            continue
        date = cube.attrib.get("date")
        for rate in cube:
            if _local(rate.tag) == "Rate" and rate.attrib.get("currency") == currency:
                text = (rate.text or "").strip()
                try:
                    value = float(text)
                except ValueError:
                    value = float("nan")
                mult = float(rate.attrib.get("multiplier", 1) or 1)
                rows.append({"date": pd.Timestamp(date), "value": value / mult})
    if not rows:
        raise DataSourceError(f"No {currency} rates found in BNR XML response")
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


def fetch_bnr_year(year: int, session: requests.Session | None = None) -> tuple[pd.DataFrame, str]:
    url = config.BNR_YEAR_XML.format(year=year)
    resp = http_get(url, session=session, expect=b"<DataSet")
    return parse_bnr_xml(resp.content), url


def fetch_bnr_eurron(start_year: int, end_year: int | None = None) -> tuple[pd.DataFrame, list[str]]:
    end_year = end_year or datetime.now(timezone.utc).year
    years = list(range(start_year, end_year + 1))

    def _one(y: int):
        return fetch_bnr_year(y, session=_new_session())

    with ThreadPoolExecutor(max_workers=4) as pool:
        parts = list(pool.map(_one, years))
    frames = [p[0] for p in parts]
    urls = [p[1] for p in parts]
    df = pd.concat(frames, ignore_index=True)
    return df, urls


def fetch_bnr_recent(session: requests.Session | None = None) -> tuple[pd.DataFrame, bytes, str]:
    """Last ten published fixings, retrieved from a separate official BNR file."""
    resp = http_get(config.BNR_10DAYS_XML, session=session, expect=b"<DataSet")
    return parse_bnr_xml(resp.content), resp.content, config.BNR_10DAYS_XML


# ---------------------------------------------------------------------------
# Indicator-level retrieval
# ---------------------------------------------------------------------------
def _since_period(frequency: str, start: str) -> str:
    ts = pd.Timestamp(start)
    if frequency.lower().startswith("quarter"):
        return f"{ts.year}-Q{(ts.month - 1) // 3 + 1}"
    return ts.strftime("%Y-%m")


def fetch_indicator(key: str, session: requests.Session | None = None) -> IndicatorResult:
    """Retrieve and process one indicator. Raises DataSourceError on failure."""
    spec = config.INDICATORS[key]
    retrieved_at = utc_now_iso()

    if key == "eurron":
        raw, urls = fetch_bnr_eurron(pd.Timestamp(config.SAMPLE_START).year)
        missing = count_missing(raw)
        df = filter_sample(clean_series(raw), config.SAMPLE_START)
        if df.empty:
            raise DataSourceError("BNR: no EUR/RON observations in the sample period")
        return IndicatorResult(key, df, retrieved_at, urls, source_updated=None, missing_dropped=missing)

    es = spec["eurostat"]
    needs_yoy = spec.get("yoy_periods") is not None
    start = config.HISTORY_START_FOR_YOY if needs_yoy else config.SAMPLE_START
    raw, meta = fetch_eurostat_series(es["dataset"], es["filters"], _since_period(spec["frequency"], start), session)
    missing = count_missing(raw)
    status_map = dict(zip(raw["date"], raw["status"]))
    df = clean_series(raw[["date", "value"]])
    if needs_yoy:
        df = add_yoy_change(df, months=12)
    df["status"] = df["date"].map(status_map)
    df = filter_sample(df, config.SAMPLE_START)
    if df.empty:
        raise DataSourceError(f"{es['dataset']}: no observations in the sample period")
    return IndicatorResult(key, df, retrieved_at, [meta["url"]], source_updated=meta.get("updated"), missing_dropped=missing)


def fetch_all(keys: Iterable[str] | None = None) -> tuple[dict[str, IndicatorResult], dict[str, str]]:
    """Retrieve every indicator. Returns (results, errors) keyed by indicator."""
    keys = list(keys or config.INDICATOR_KEYS)
    results: dict[str, IndicatorResult] = {}
    errors: dict[str, str] = {}

    def _one(k: str):
        try:
            return k, fetch_indicator(k, session=_new_session()), None
        except Exception as exc:  # noqa: BLE001 - every failure must be reported, not raised
            return k, None, f"{type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=3) as pool:
        for k, res, err in pool.map(_one, keys):
            if res is not None:
                results[k] = res
            else:
                errors[k] = err or "unknown error"
    return results, errors
