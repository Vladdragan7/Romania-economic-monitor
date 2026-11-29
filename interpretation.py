"""Short, descriptive interpretations of the latest movement of each indicator.

The text only describes what the official numbers show (levels, changes,
comparisons with earlier periods and the sample range). It deliberately makes
no claims about causes.
"""

from __future__ import annotations

import pandas as pd

import config
from transformations import (
    change_from_previous,
    format_period,
    interpret_fx_move,
    latest_observation,
    previous_observation,
    yoy_percent,
)


def _direction(change: float, up: str = "rose", down: str = "fell", flat: str = "was unchanged") -> str:
    if change > 1e-9:
        return up
    if change < -1e-9:
        return down
    return flat


def _value_on(df: pd.DataFrame, date: pd.Timestamp, column: str = "value") -> float | None:
    m = df.loc[df["date"] == date, column]
    return None if m.empty or pd.isna(m.iloc[0]) else float(m.iloc[0])


def _range_sentence(df: pd.DataFrame, freq: str, fmt: str, unit: str) -> str:
    lo = df.loc[df["value"].idxmin()]
    hi = df.loc[df["value"].idxmax()]
    return (
        f"Since {format_period(df['date'].min(), freq)}, the series has ranged from "
        f"{lo['value']:{fmt}}{unit} ({format_period(lo['date'], freq)}) to "
        f"{hi['value']:{fmt}}{unit} ({format_period(hi['date'], freq)})."
    )


def _provisional_note(df: pd.DataFrame, date: pd.Timestamp) -> str:
    if "status" not in df:
        return ""
    s = df.loc[df["date"] == date, "status"]
    if not s.empty and isinstance(s.iloc[0], str) and "p" in s.iloc[0]:
        return " The latest value is flagged as provisional by Eurostat and may be revised."
    return ""


def interpret(key: str, df: pd.DataFrame) -> str:
    spec = config.INDICATORS[key]
    freq = spec["frequency"]
    if df is None or df.empty:
        return "No data available."
    df = df.sort_values("date").reset_index(drop=True)
    latest = latest_observation(df)
    prev = previous_observation(df)
    if latest is None:
        return "No data available."
    d, v = latest
    year_ago = _value_on(df, d - pd.DateOffset(months=12))

    if key == "gdp":
        text = (
            f"In {format_period(d, freq)}, real GDP was {abs(v):.1f}% "
            f"{'higher' if v > 0 else 'lower' if v < 0 else 'unchanged'} than in the same quarter a year earlier"
        )
        if prev:
            ch = v - prev[1]
            text += (
                f"; the annual growth rate {_direction(ch)} "
                f"{'' if abs(ch) < 1e-9 else f'by {abs(ch):.1f} percentage points '}"
                f"from {prev[1]:.1f}% in {format_period(prev[0], freq)}."
            )
        else:
            text += "."
        return text + " " + _range_sentence(df, freq, ".1f", "%") + _provisional_note(df, d)

    if key == "hicp":
        text = f"Annual HICP inflation was {v:.1f}% in {format_period(d, freq)}"
        if prev:
            ch = v - prev[1]
            text += f", {_direction(ch, 'up', 'down', 'unchanged')} from {prev[1]:.1f}% in {format_period(prev[0], freq)}"
        text += "."
        if year_ago is not None:
            text += f" Twelve months earlier the rate was {year_ago:.1f}%."
        text += (
            " A positive rate means consumer prices were higher than a year before; a falling positive rate means "
            "prices are still rising, but more slowly."
        )
        return text + " " + _range_sentence(df, freq, ".1f", "%")

    if key == "unemployment":
        text = f"The seasonally adjusted unemployment rate was {v:.1f}% of the labour force in {format_period(d, freq)}"
        if prev:
            ch = v - prev[1]
            if abs(ch) < 1e-9:
                comparison = "unchanged from"
            else:
                comparison = "{:.1f} pp {} than".format(abs(ch), _direction(ch, "higher", "lower"))
            text += f", {comparison} {format_period(prev[0], freq)}"
        if year_ago is not None:
            text += f"; a year earlier it was {year_ago:.1f}%"
        return text + ". " + _range_sentence(df, freq, ".1f", "%")

    if key in ("industrial_production", "earnings"):
        base = spec["base_year"]
        label = (
            "The seasonally and calendar adjusted industrial production index"
            if key == "industrial_production"
            else "The seasonally and calendar adjusted wages-and-salaries labour cost index"
        )
        text = f"{label} stood at {v:.1f} ({base}) in {format_period(d, freq)}"
        ch = change_from_previous(df, "pct")
        if ch is not None and prev:
            text += f", {abs(ch):.1f}% {_direction(ch, 'above', 'below', 'level with')} {format_period(prev[0], freq)}"
        yoy = _value_on(df, d, "yoy") if "yoy" in df else None
        if yoy is not None:
            text += f" and {abs(yoy):.1f}% {_direction(yoy, 'higher', 'lower', 'unchanged')} than a year earlier"
        text += "."
        if key == "earnings":
            text += (
                " The index is nominal (not adjusted for inflation) and measures hourly wages and salaries, "
                "so it is not the same as net monthly earnings in lei."
            )
        else:
            text += " Short-term movements in monthly production are volatile and often revised."
        return text + _provisional_note(df, d)

    if key == "eurron":
        text = f"The BNR reference rate was {v:.4f} RON per EUR on {format_period(d, freq)}"
        if prev:
            ch_pct = yoy_percent(v, prev[1])
            move = interpret_fx_move(prev[1], v)
            text += (
                f", {v - prev[1]:+.4f} RON ({ch_pct:+.2f}%) versus the previous fixing on "
                f"{format_period(prev[0], freq)}: the leu {move} "
                f"{'' if move == 'unchanged' else 'against the euro '}on the day."
            )
        else:
            text += "."
        target = d - pd.DateOffset(years=1)
        earlier = df[df["date"] <= target]
        if not earlier.empty:
            e = earlier.iloc[-1]
            pct = yoy_percent(v, e["value"])
            move = interpret_fx_move(e["value"], v)
            text += (
                f" Compared with {e['value']:.4f} on {format_period(e['date'], freq)} (about one year earlier), the rate "
                f"changed by {pct:+.2f}%, i.e. the leu {move}"
                f"{'' if move == 'unchanged' else ' against the euro'} over the year."
            )
        return text + " Higher RON per EUR = weaker leu; lower RON per EUR = stronger leu."

    return ""
