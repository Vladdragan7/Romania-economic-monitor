"""Pure data transformations used by the dashboard, pipeline and tests.

All functions here are deterministic and do not perform network access, so
they can be unit-tested in isolation.
"""

from __future__ import annotations

import math
import re
from typing import Iterable, Mapping

import pandas as pd

# ---------------------------------------------------------------------------
# Period handling
# ---------------------------------------------------------------------------
_QUARTER_RE = re.compile(r"^(\d{4})-?Q([1-4])$")
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_DAY_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def period_to_timestamp(period: str) -> pd.Timestamp:
    """Convert an official period code to the first day of that period.

    ``2024-Q3`` -> 2024-07-01, ``2024-05`` -> 2024-05-01, ``2024-05-17`` -> 2024-05-17.
    """
    p = str(period).strip()
    if m := _QUARTER_RE.match(p):
        year, q = int(m.group(1)), int(m.group(2))
        return pd.Timestamp(year=year, month=3 * (q - 1) + 1, day=1)
    if m := _MONTH_RE.match(p):
        return pd.Timestamp(year=int(m.group(1)), month=int(m.group(2)), day=1)
    if _DAY_RE.match(p):
        return pd.Timestamp(p)
    raise ValueError(f"Unrecognised period code: {period!r}")


def format_period(date: pd.Timestamp | str | None, frequency: str) -> str:
    """Human-readable label for an observation date at a given frequency."""
    if date is None or (isinstance(date, float) and math.isnan(date)):
        return "n/a"
    ts = pd.Timestamp(date)
    f = frequency.lower()
    if f.startswith("quarter"):
        return f"{ts.year}-Q{(ts.month - 1) // 3 + 1}"
    if f.startswith("month"):
        return ts.strftime("%b %Y")
    return ts.strftime("%d %b %Y")


def period_code(date: pd.Timestamp | str, frequency: str) -> str:
    """Official period code (as used by the Eurostat API) for a date."""
    ts = pd.Timestamp(date)
    f = frequency.lower()
    if f.startswith("quarter"):
        return f"{ts.year}-Q{(ts.month - 1) // 3 + 1}"
    if f.startswith("month"):
        return ts.strftime("%Y-%m")
    return ts.strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Cleaning and missing values
# ---------------------------------------------------------------------------
def clean_series(df: pd.DataFrame) -> pd.DataFrame:
    """Return a tidy series: numeric values, missing values dropped, sorted, unique dates.

    Official APIs sometimes return a period with no value (for example a
    month announced in the time dimension that has not yet been published, or
    a confidential value). Such observations are dropped instead of being
    filled, interpolated or treated as zero.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=["date", "value"])
    out = df.copy()
    out["date"] = pd.to_datetime(out["date"])
    out["value"] = pd.to_numeric(out["value"], errors="coerce")
    out = out.dropna(subset=["date", "value"])
    out = out[~out["value"].isin([float("inf"), float("-inf")])]
    out = out.sort_values("date").drop_duplicates(subset="date", keep="last")
    return out.reset_index(drop=True)


def count_missing(df: pd.DataFrame) -> int:
    """Number of observations whose value is missing or non-numeric."""
    if df is None or df.empty:
        return 0
    return int(pd.to_numeric(df["value"], errors="coerce").isna().sum())


def filter_sample(df: pd.DataFrame, start: str | pd.Timestamp) -> pd.DataFrame:
    """Keep observations on or after ``start``."""
    if df.empty:
        return df
    return df[pd.to_datetime(df["date"]) >= pd.Timestamp(start)].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Growth rates
# ---------------------------------------------------------------------------
def yoy_percent(current: float, year_earlier: float) -> float:
    """((current / year_earlier) - 1) x 100. Returns NaN if inputs are unusable."""
    try:
        current = float(current)
        year_earlier = float(year_earlier)
    except (TypeError, ValueError):
        return float("nan")
    if math.isnan(current) or math.isnan(year_earlier) or year_earlier == 0:
        return float("nan")
    return (current / year_earlier - 1.0) * 100.0


def add_yoy_change(df: pd.DataFrame, months: int = 12, column: str = "yoy") -> pd.DataFrame:
    """Add a year-over-year percentage change column.

    The comparison observation is matched by calendar date (date minus
    ``months`` months), not by row position, so a missing observation
    produces a missing growth rate rather than a growth rate computed against
    the wrong period. Use ``months=12`` for monthly and quarterly data alike
    (quarterly dates are the first day of the quarter).
    """
    out = clean_series(df)
    if out.empty:
        out[column] = pd.Series(dtype=float)
        return out
    lookup = dict(zip(out["date"], out["value"]))
    prior_dates = out["date"] - pd.DateOffset(months=months)
    out[f"{column}_base_date"] = prior_dates
    out[f"{column}_base_value"] = [lookup.get(d, float("nan")) for d in prior_dates]
    out[column] = [yoy_percent(c, p) for c, p in zip(out["value"], out[f"{column}_base_value"])]
    return out


# ---------------------------------------------------------------------------
# Latest observation logic
# ---------------------------------------------------------------------------
def latest_observation(df: pd.DataFrame, column: str = "value") -> tuple[pd.Timestamp, float] | None:
    """Date and value of the most recent non-missing observation, or None."""
    if df is None or df.empty or column not in df:
        return None
    valid = df.dropna(subset=[column])
    if valid.empty:
        return None
    valid = valid.sort_values("date")
    row = valid.iloc[-1]
    return pd.Timestamp(row["date"]), float(row[column])


def previous_observation(df: pd.DataFrame, column: str = "value") -> tuple[pd.Timestamp, float] | None:
    """Date and value of the second most recent non-missing observation, or None."""
    if df is None or df.empty or column not in df:
        return None
    valid = df.dropna(subset=[column]).sort_values("date")
    if len(valid) < 2:
        return None
    row = valid.iloc[-2]
    return pd.Timestamp(row["date"]), float(row[column])


def change_from_previous(df: pd.DataFrame, kind: str, column: str = "value") -> float | None:
    """Change between the two most recent observations.

    ``kind='pp'``  -> difference in percentage points (for rates).
    ``kind='pct'`` -> percentage change (for index levels and exchange rates).
    """
    latest = latest_observation(df, column)
    prev = previous_observation(df, column)
    if latest is None or prev is None:
        return None
    if kind == "pp":
        return latest[1] - prev[1]
    if kind == "pct":
        result = yoy_percent(latest[1], prev[1])  # same formula: (a/b - 1) x 100
        return None if math.isnan(result) else result
    raise ValueError(f"Unknown change kind: {kind}")


def latest_dates(series: Mapping[str, pd.DataFrame]) -> dict[str, str | None]:
    """ISO date of the latest non-missing observation of every series."""
    out: dict[str, str | None] = {}
    for key, df in series.items():
        latest = latest_observation(df)
        out[key] = latest[0].strftime("%Y-%m-%d") if latest else None
    return out


# ---------------------------------------------------------------------------
# Exchange-rate quotation
# ---------------------------------------------------------------------------
def interpret_fx_move(previous_ron_per_eur: float, current_ron_per_eur: float) -> str:
    """Interpret a change in the EUR/RON rate quoted as RON per EUR.

    More lei per euro means the leu buys less -> the leu depreciated.
    Fewer lei per euro means the leu buys more -> the leu appreciated.
    """
    if current_ron_per_eur > previous_ron_per_eur:
        return "depreciated"
    if current_ron_per_eur < previous_ron_per_eur:
        return "appreciated"
    return "unchanged"


def eur_per_ron(ron_per_eur: float) -> float:
    """Inverse quotation: euros per one leu."""
    if ron_per_eur == 0:
        raise ZeroDivisionError("Exchange rate cannot be zero")
    return 1.0 / ron_per_eur


# ---------------------------------------------------------------------------
# Refresh status
# ---------------------------------------------------------------------------
def determine_refresh_status(
    required: Iterable[str],
    retrieved: Iterable[str],
    verified: Iterable[str] | None = None,
) -> str:
    """Return ``SUCCESS`` only if every required series was retrieved (and verified).

    A refresh where any required series failed to download, failed to
    process, or failed verification is ``FAILED``. There is no partial
    success.
    """
    required_set = set(required)
    if not required_set:
        return "FAILED"
    if not required_set.issubset(set(retrieved)):
        return "FAILED"
    if verified is not None and not required_set.issubset(set(verified)):
        return "FAILED"
    return "SUCCESS"


# ---------------------------------------------------------------------------
# Value formatting
# ---------------------------------------------------------------------------
def format_value(value: float | None, decimals: int, unit_short: str = "") -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    text = f"{value:,.{decimals}f}"
    if unit_short == "%":
        return text + "%"
    return text


def format_change(change: float | None, kind: str, decimals: int = 1) -> str:
    if change is None or (isinstance(change, float) and math.isnan(change)):
        return "n/a"
    sign = "+" if change > 0 else ("" if change < 0 else "±")
    if kind == "pp":
        return f"{sign}{change:.{decimals}f} pp"
    return f"{sign}{change:.{decimals}f}%"
