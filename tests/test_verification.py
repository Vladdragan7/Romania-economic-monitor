"""Tests for verification.py, the refresh log and the source parsers.

All inputs are small test fixtures (not economic observations).
"""

import json

import pandas as pd
import pytest

import config
import refresh_data
from data_fetcher import DataSourceError, IndicatorResult, http_get, parse_bnr_xml, parse_jsonstat
from verification import (
    CROSS_CHECK_TOLERANCE,
    build_verification_report,
    direct_tolerance,
    make_record,
    records_to_frame,
    verified_keys,
    within_tolerance,
    write_verification_csv,
)


# 7. Verification-tolerance logic ---------------------------------------------
def test_within_tolerance_basic():
    assert within_tolerance(6.3, 6.3, 0.005)
    assert within_tolerance(6.3, 6.304, 0.005)
    assert not within_tolerance(6.3, 6.31, 0.005)


def test_tolerance_boundary_is_inclusive():
    assert within_tolerance(1.0, 1.05, 0.05)


def test_missing_values_never_pass():
    assert not within_tolerance(None, 1.0, 1.0)
    assert not within_tolerance(1.0, None, 1.0)
    assert not within_tolerance(float("nan"), 1.0, 1.0)
    assert not within_tolerance("abc", 1.0, 1.0)


def test_negative_tolerance_rejected():
    assert not within_tolerance(1.0, 1.0, -0.1)


def test_direct_tolerance_by_decimals():
    assert direct_tolerance(1) == pytest.approx(0.005)
    assert direct_tolerance(4) == pytest.approx(0.000005)


def test_cross_check_tolerance_covers_rounding_of_official_rate():
    # Official rate published as 7.0, recomputed from levels as 6.978 -> passes
    assert within_tolerance(6.978, 7.0, CROSS_CHECK_TOLERANCE)
    # A genuine discrepancy of 0.2 pp fails
    assert not within_tolerance(6.8, 7.0, CROSS_CHECK_TOLERANCE)


def test_make_record_sets_result_and_difference():
    ok = make_record("hicp", "direct", "2024-01", 7.0, 7.0, 0.005, "calc", "url", "ev")
    bad = make_record("hicp", "direct", "2024-01", 7.0, 7.2, 0.005, "calc", "url", "ev")
    missing = make_record("hicp", "direct", "2024-01", None, 7.2, 0.005, "calc", "url", "ev")
    assert ok.result == "PASS" and ok.difference == pytest.approx(0)
    assert bad.result == "FAIL" and bad.difference == pytest.approx(0.2)
    assert missing.result == "FAIL" and missing.difference is None
    assert ok.source_link == config.INDICATORS["hicp"]["source_url"]


def test_verified_keys_requires_all_checks_to_pass():
    recs = [
        make_record("gdp", "direct", "p", 1.0, 1.0, 0.005, "", "", ""),
        make_record("gdp", "cross-check", "p", 1.0, 1.5, 0.06, "", "", ""),
        make_record("hicp", "direct", "p", 2.0, 2.0, 0.005, "", "", ""),
    ]
    assert verified_keys(recs) == {"hicp"}


def test_verification_csv_and_report(tmp_path):
    recs = [make_record(k, "direct", "p", 1.0, 1.0, 0.005, "calc", "url", "") for k in config.INDICATOR_KEYS]
    path = tmp_path / "verification.csv"
    write_verification_csv(recs, path)
    df = pd.read_csv(path)
    required = {
        "indicator", "dataset_id", "observation_date", "official_value", "dashboard_value",
        "difference", "tolerance", "result", "source_link", "checked_at_utc",
    }
    assert required.issubset(df.columns)
    assert len(df) == len(config.INDICATOR_KEYS)
    report = build_verification_report(recs, "2024-01-01T00:00:00Z")
    assert "Indicators fully verified:** 6 of 6" in report
    assert records_to_frame(recs)["result"].eq("PASS").all()


# Refresh log ------------------------------------------------------------------
def test_refresh_log_appends_rows(tmp_path):
    log = tmp_path / "refresh_log.csv"
    refresh_data.append_refresh_log({"status": "SUCCESS", "series_requested": 6, "series_retrieved": 6}, log)
    refresh_data.append_refresh_log({"status": "FAILED", "series_requested": 6, "series_retrieved": 5,
                                     "error_message": "eurron: timeout"}, log)
    df = refresh_data.read_refresh_log(log)
    assert list(df["status"]) == ["SUCCESS", "FAILED"]
    assert list(df.columns) == refresh_data.LOG_COLUMNS
    assert df.loc[1, "error_message"] == "eurron: timeout"


def test_failed_refresh_does_not_overwrite_saved_data(tmp_path, monkeypatch):
    """A failure of one series must not mark the refresh successful or replace saved data."""
    monkeypatch.setattr(config, "SERIES_DIR", tmp_path / "series")
    monkeypatch.setattr(config, "METADATA_FILE", tmp_path / "metadata.json")
    monkeypatch.setattr(config, "VERIFICATION_CSV", tmp_path / "verification.csv")
    monkeypatch.setattr(config, "VERIFICATION_MD", tmp_path / "VERIFICATION.md")
    monkeypatch.setattr(config, "EVIDENCE_DIR", tmp_path / "evidence")

    df = pd.DataFrame({"date": pd.to_datetime(["2024-01-01"]), "value": [1.0]})
    partial = {k: IndicatorResult(k, df, "t", []) for k in config.INDICATOR_KEYS[:-1]}
    monkeypatch.setattr(refresh_data, "fetch_all", lambda: (partial, {"eurron": "DataSourceError: timeout"}))
    log = tmp_path / "log.csv"
    summary = refresh_data.run_refresh(persist=True, log_path=log, verbose=False)
    assert summary["status"] == "FAILED"
    assert not (tmp_path / "metadata.json").exists()
    assert not (tmp_path / "series").exists()
    row = refresh_data.read_refresh_log(log).iloc[-1]
    assert row["status"] == "FAILED"
    assert row["series_retrieved"] == "5"
    assert "eurron" in row["error_message"]


# Parsers ------------------------------------------------------------------------
def test_parse_jsonstat_keeps_missing_cells():
    payload = {
        "id": ["geo", "time"],
        "size": [1, 3],
        "dimension": {
            "geo": {"category": {"index": {"RO": 0}}},
            "time": {"category": {"index": {"2024-01": 0, "2024-02": 1, "2024-03": 2}}},
        },
        "value": {"0": 1.5, "1": 1.6},
        "status": {"1": "p"},
    }
    df = parse_jsonstat(payload)
    assert list(df["time"]) == ["2024-01", "2024-02", "2024-03"]
    assert df["value"].isna().tolist() == [False, False, True]
    assert df.loc[1, "status"] == "p"


def test_parse_jsonstat_error_payload():
    with pytest.raises(DataSourceError):
        parse_jsonstat({"error": {"status": 400, "label": "bad query"}})


@pytest.mark.parametrize("ns", ["http://www.bnr.ro/xsd", "https://www.bnr.ro/xsd"])
def test_parse_bnr_xml_both_namespaces(ns):
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<DataSet xmlns="{ns}"><Body><OrigCurrency>RON</OrigCurrency>
<Cube date="2024-01-03"><Rate currency="USD">4.5</Rate><Rate currency="EUR">4.97</Rate></Cube>
<Cube date="2024-01-04"><Rate currency="EUR">4.98</Rate><Rate currency="HUF" multiplier="100">1.30</Rate></Cube>
</Body></DataSet>"""
    df = parse_bnr_xml(xml.encode())
    assert list(df["value"]) == [4.97, 4.98]
    assert df["date"].iloc[-1] == pd.Timestamp("2024-01-04")
    huf = parse_bnr_xml(xml.encode(), currency="HUF")
    assert huf["value"].iloc[0] == pytest.approx(0.013)


def test_parse_bnr_xml_rejects_html():
    with pytest.raises(DataSourceError):
        parse_bnr_xml(b"<html><body>Home page</body></html>")


class _FakeResp:
    def __init__(self, status, content=b"", url="https://example.test"):
        self.status_code = status
        self.content = content
        self.text = content.decode()
        self.url = url


class _FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, *a, **k):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_http_get_retries_transient_errors_then_succeeds():
    import requests

    sess = _FakeSession([requests.Timeout("slow"), _FakeResp(503), _FakeResp(200, b"<DataSet>")])
    resp = http_get("https://example.test", session=sess, retries=3, backoff=0)
    assert resp.status_code == 200 and sess.calls == 3


def test_http_get_retries_unexpected_content():
    sess = _FakeSession([_FakeResp(200, b"<html>home</html>"), _FakeResp(200, b"<DataSet>ok")])
    resp = http_get("https://example.test", session=sess, retries=2, backoff=0, expect=b"<DataSet")
    assert b"ok" in resp.content


def test_http_get_gives_clear_error_after_retries():
    sess = _FakeSession([_FakeResp(503), _FakeResp(503)])
    with pytest.raises(DataSourceError, match="after 2 attempts"):
        http_get("https://example.test", session=sess, retries=2, backoff=0)


def test_http_get_does_not_retry_client_errors():
    sess = _FakeSession([_FakeResp(404, b"not found")])
    with pytest.raises(DataSourceError, match="HTTP 404"):
        http_get("https://example.test", session=sess, retries=3, backoff=0)
    assert sess.calls == 1
