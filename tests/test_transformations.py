"""Unit tests for transformations.py.

The numbers below are arbitrary test inputs used only to check arithmetic;
they are not economic observations and are never shown by the dashboard.
"""

import math

import pandas as pd
import pytest

from transformations import (
    add_yoy_change,
    change_from_previous,
    clean_series,
    count_missing,
    determine_refresh_status,
    eur_per_ron,
    filter_sample,
    format_change,
    format_period,
    interpret_fx_move,
    latest_dates,
    latest_observation,
    period_code,
    period_to_timestamp,
    previous_observation,
    yoy_percent,
)


def monthly(values, start="2023-01-01"):
    return pd.DataFrame({"date": pd.date_range(start, periods=len(values), freq="MS"), "value": values})


def quarterly(values, start="2023-01-01"):
    return pd.DataFrame({"date": pd.date_range(start, periods=len(values), freq="QS"), "value": values})


# 1. HICP year-over-year inflation -------------------------------------------
def test_hicp_yoy_formula():
    # ((HICP_t / HICP_t-12) - 1) x 100
    assert yoy_percent(110.0, 100.0) == pytest.approx(10.0)
    assert yoy_percent(176.44, 164.92) == pytest.approx((176.44 / 164.92 - 1) * 100)


def test_hicp_yoy_series_uses_same_month_one_year_earlier():
    values = [100 + i for i in range(24)]  # Jan 2023 ... Dec 2024
    out = add_yoy_change(monthly(values))
    jan_2024 = out.loc[out["date"] == "2024-01-01"].iloc[0]
    assert jan_2024["yoy_base_date"] == pd.Timestamp("2023-01-01")
    assert jan_2024["yoy_base_value"] == 100
    assert jan_2024["yoy"] == pytest.approx((112 / 100 - 1) * 100)
    # First 12 months have no comparison month -> missing, not zero
    assert out.loc[out["date"] < "2024-01-01", "yoy"].isna().all()


def test_yoy_matches_by_date_not_position_when_a_month_is_missing():
    df = monthly([100 + i for i in range(24)])
    df = df[df["date"] != pd.Timestamp("2023-03-01")]  # drop one month
    out = add_yoy_change(df)
    mar_2024 = out.loc[out["date"] == "2024-03-01", "yoy"].iloc[0]
    apr_2024 = out.loc[out["date"] == "2024-04-01", "yoy"].iloc[0]
    assert math.isnan(mar_2024)  # base month missing -> no growth rate
    assert apr_2024 == pytest.approx((115 / 103 - 1) * 100)


# 2. GDP year-over-year growth -------------------------------------------------
def test_gdp_yoy_quarterly_compares_with_four_quarters_earlier():
    levels = [200.0, 201.0, 202.0, 203.0, 210.0, 205.0]
    out = add_yoy_change(quarterly(levels))
    q1_2024 = out.loc[out["date"] == "2024-01-01"].iloc[0]
    assert q1_2024["yoy_base_date"] == pd.Timestamp("2023-01-01")
    assert q1_2024["yoy"] == pytest.approx(5.0)
    q2_2024 = out.loc[out["date"] == "2024-04-01"].iloc[0]
    assert q2_2024["yoy"] == pytest.approx((205 / 201 - 1) * 100)


def test_yoy_percent_handles_bad_inputs():
    assert math.isnan(yoy_percent(100, 0))
    assert math.isnan(yoy_percent(None, 100))
    assert math.isnan(yoy_percent(float("nan"), 100))


# 3. Exchange-rate quotation ---------------------------------------------------
def test_higher_ron_per_eur_means_leu_depreciated():
    assert interpret_fx_move(4.97, 5.05) == "depreciated"


def test_lower_ron_per_eur_means_leu_appreciated():
    assert interpret_fx_move(5.05, 4.97) == "appreciated"


def test_unchanged_rate():
    assert interpret_fx_move(5.0, 5.0) == "unchanged"


def test_inverse_quotation():
    assert eur_per_ron(5.0) == pytest.approx(0.2)
    with pytest.raises(ZeroDivisionError):
        eur_per_ron(0)


# 4. Missing-value handling ----------------------------------------------------
def test_clean_series_drops_missing_and_non_numeric_values():
    df = pd.DataFrame(
        {
            "date": ["2024-01-01", "2024-02-01", "2024-03-01", "2024-04-01"],
            "value": [1.0, None, ":", 4.0],
        }
    )
    assert count_missing(df) == 2
    out = clean_series(df)
    assert list(out["value"]) == [1.0, 4.0]
    assert out["date"].is_monotonic_increasing


def test_clean_series_removes_duplicate_dates_and_sorts():
    df = pd.DataFrame({"date": ["2024-02-01", "2024-01-01", "2024-02-01"], "value": [2.0, 1.0, 3.0]})
    out = clean_series(df)
    assert list(out["date"]) == [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-02-01")]
    assert list(out["value"]) == [1.0, 3.0]


def test_clean_series_empty():
    assert clean_series(pd.DataFrame(columns=["date", "value"])).empty


def test_filter_sample():
    out = filter_sample(monthly([1, 2, 3], start="2018-11-01"), "2019-01-01")
    assert list(out["value"]) == [3]


# 5. Latest-observation-date logic ---------------------------------------------
def test_latest_observation_skips_trailing_missing_values():
    # A source may list a period that has no value yet.
    df = monthly([6.4, 6.3, None])
    date, value = latest_observation(df)
    assert date == pd.Timestamp("2023-02-01")
    assert value == 6.3


def test_latest_observation_unsorted_input():
    df = pd.DataFrame({"date": pd.to_datetime(["2024-03-01", "2024-01-01"]), "value": [3.0, 1.0]})
    assert latest_observation(df)[0] == pd.Timestamp("2024-03-01")
    assert previous_observation(df)[0] == pd.Timestamp("2024-01-01")


def test_latest_observation_empty_or_all_missing():
    assert latest_observation(pd.DataFrame(columns=["date", "value"])) is None
    assert latest_observation(monthly([None, None])) is None
    assert previous_observation(monthly([1.0])) is None


def test_latest_dates_for_several_series():
    out = latest_dates({"a": monthly([1, 2]), "b": quarterly([1, 2, None])})
    assert out == {"a": "2023-02-01", "b": "2023-04-01"}


def test_change_from_previous():
    assert change_from_previous(monthly([6.4, 6.3]), "pp") == pytest.approx(-0.1)
    assert change_from_previous(monthly([100.0, 102.0]), "pct") == pytest.approx(2.0)
    assert change_from_previous(monthly([1.0]), "pp") is None
    with pytest.raises(ValueError):
        change_from_previous(monthly([1.0, 2.0]), "xyz")


def test_period_codes_and_labels():
    assert period_to_timestamp("2024-Q3") == pd.Timestamp("2024-07-01")
    assert period_to_timestamp("2024-05") == pd.Timestamp("2024-05-01")
    assert period_to_timestamp("2024-05-17") == pd.Timestamp("2024-05-17")
    with pytest.raises(ValueError):
        period_to_timestamp("May 2024")
    assert period_code("2024-07-01", "Quarterly") == "2024-Q3"
    assert period_code("2024-07-01", "Monthly") == "2024-07"
    assert format_period("2024-10-01", "Quarterly") == "2024-Q4"
    assert format_period("2024-10-01", "Monthly") == "Oct 2024"
    assert format_period("2024-10-03", "Daily") == "03 Oct 2024"


def test_format_change():
    assert format_change(0.26, "pp") == "+0.3 pp"
    assert format_change(-1.5, "pct") == "-1.5%"
    assert format_change(None, "pct") == "n/a"


# 6. Refresh-status logic ------------------------------------------------------
REQUIRED = ["gdp", "hicp", "unemployment", "industrial_production", "earnings", "eurron"]


def test_refresh_success_requires_all_series():
    assert determine_refresh_status(REQUIRED, REQUIRED) == "SUCCESS"
    assert determine_refresh_status(REQUIRED, REQUIRED, REQUIRED) == "SUCCESS"


def test_refresh_fails_if_any_series_missing():
    assert determine_refresh_status(REQUIRED, REQUIRED[:-1]) == "FAILED"
    assert determine_refresh_status(REQUIRED, []) == "FAILED"


def test_refresh_fails_if_any_series_unverified():
    assert determine_refresh_status(REQUIRED, REQUIRED, REQUIRED[1:]) == "FAILED"


def test_refresh_fails_with_no_required_series():
    assert determine_refresh_status([], []) == "FAILED"
