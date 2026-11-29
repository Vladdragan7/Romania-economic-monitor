"""Central configuration for the Romania Economic Monitor.

Every indicator shown in the dashboard is defined here: its official source,
dataset identifier, API query, unit, frequency, seasonal-adjustment status and
the transformation applied. Nothing in this file is an economic observation;
all values are retrieved at run time from the official sources.
"""

from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
SERIES_DIR = DATA_DIR / "series"
EVIDENCE_DIR = DATA_DIR / "evidence"
METADATA_FILE = DATA_DIR / "metadata.json"
VERIFICATION_CSV = DATA_DIR / "verification.csv"
REFRESH_LOG_CSV = DATA_DIR / "refresh_log.csv"
VERIFICATION_MD = ROOT_DIR / "VERIFICATION.md"

# ---------------------------------------------------------------------------
# Sample and network settings
# ---------------------------------------------------------------------------
SAMPLE_START = "2019-01-01"
# Index series are downloaded from 2018 so that a year-over-year change can be
# calculated for every month/quarter of the 2019+ sample.
HISTORY_START_FOR_YOY = "2018-01-01"

CONNECT_TIMEOUT_SECONDS = 10
READ_TIMEOUT_SECONDS = 60
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 2.0
USER_AGENT = "RomaniaEconomicMonitor/1.0 (academic dashboard; python-requests)"

# ---------------------------------------------------------------------------
# Official endpoints
# ---------------------------------------------------------------------------
EUROSTAT_API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
EUROSTAT_BROWSER = "https://ec.europa.eu/eurostat/databrowser/view/{code}/default/table?lang=en"

# Since 6 August 2026 the BNR XML reference-rate files are served from
# curs.bnr.ro; the old www.bnr.ro/nbrfxrates.xml address redirects to the
# BNR home page.
BNR_BASE = "https://curs.bnr.ro"
BNR_DAILY_XML = BNR_BASE + "/nbrfxrates.xml"
BNR_10DAYS_XML = BNR_BASE + "/nbrfxrates10days.xml"
BNR_YEAR_XML = BNR_BASE + "/files/xml/years/nbrfxrates{year}.xml"
BNR_INFO_PAGE = "https://curs.bnr.ro/"

# ---------------------------------------------------------------------------
# Indicators
# ---------------------------------------------------------------------------
# Keys of the ``eurostat`` dict are passed as query parameters to the
# Eurostat dissemination API (JSON-stat 2.0).
INDICATORS: dict[str, dict] = {
    "gdp": {
        "name": "Real GDP growth",
        "short_name": "Real GDP growth",
        "source": "Eurostat",
        "source_long": "Eurostat - national accounts (data transmitted by INSSE)",
        "dataset": "namq_10_gdp",
        "series_id": "namq_10_gdp | Q.CLV_PCH_SM.SCA.B1GQ.RO",
        "eurostat": {
            "dataset": "namq_10_gdp",
            "filters": {"geo": "RO", "na_item": "B1GQ", "unit": "CLV_PCH_SM", "s_adj": "SCA"},
        },
        "frequency": "Quarterly",
        "unit": "% change on same quarter of previous year",
        "unit_short": "%",
        "decimals": 1,
        "seasonal_adjustment": "Seasonally and calendar adjusted (SCA)",
        "transformation": (
            "None - official Eurostat year-over-year growth rate of chain-linked volumes "
            "(unit CLV_PCH_SM). Cross-checked against ((GDP_t / GDP_t-4) - 1) x 100 using "
            "chain-linked volumes, 2020 prices (unit CLV20_MNAC)."
        ),
        "change_kind": "pp",
        "value_kind": "rate",
        "yoy_periods": None,
        "source_url": EUROSTAT_BROWSER.format(code="namq_10_gdp"),
    },
    "hicp": {
        "name": "HICP inflation",
        "short_name": "HICP inflation",
        "source": "Eurostat",
        "source_long": "Eurostat - Harmonised Index of Consumer Prices (ECOICOP ver. 2)",
        "dataset": "prc_hicp_minr",
        "series_id": "prc_hicp_minr | M.RCH_A.TOTAL.RO",
        "eurostat": {
            "dataset": "prc_hicp_minr",
            "filters": {"geo": "RO", "coicop18": "TOTAL", "unit": "RCH_A"},
        },
        "frequency": "Monthly",
        "unit": "% change on same month of previous year",
        "unit_short": "%",
        "decimals": 1,
        "seasonal_adjustment": "Not seasonally adjusted (annual rates are unaffected by regular seasonality)",
        "transformation": (
            "None - official Eurostat annual rate of change (unit RCH_A). Cross-checked against "
            "((HICP_t / HICP_t-12) - 1) x 100 using the published index (unit I25, 2025=100)."
        ),
        "change_kind": "pp",
        "value_kind": "rate",
        "yoy_periods": None,
        "source_url": EUROSTAT_BROWSER.format(code="prc_hicp_minr"),
    },
    "unemployment": {
        "name": "Unemployment rate",
        "short_name": "Unemployment rate",
        "source": "Eurostat",
        "source_long": "Eurostat - monthly unemployment (Labour Force Survey based, data from INSSE)",
        "dataset": "une_rt_m",
        "series_id": "une_rt_m | M.SA.TOTAL.PC_ACT.T.RO",
        "eurostat": {
            "dataset": "une_rt_m",
            "filters": {"geo": "RO", "s_adj": "SA", "age": "TOTAL", "sex": "T", "unit": "PC_ACT"},
        },
        "frequency": "Monthly",
        "unit": "% of the labour force",
        "unit_short": "%",
        "decimals": 1,
        "seasonal_adjustment": "Seasonally adjusted (SA)",
        "transformation": "None - official value as published (ages 15-74, both sexes).",
        "change_kind": "pp",
        "value_kind": "rate",
        "yoy_periods": None,
        "source_url": EUROSTAT_BROWSER.format(code="une_rt_m"),
    },
    "industrial_production": {
        "name": "Industrial production",
        "short_name": "Industrial production",
        "source": "Eurostat",
        "source_long": "Eurostat - short-term business statistics (data from INSSE)",
        "dataset": "sts_inpr_m",
        "series_id": "sts_inpr_m | M.PRD.B-D.SCA.I21.RO",
        "eurostat": {
            "dataset": "sts_inpr_m",
            "filters": {"geo": "RO", "indic_bt": "PRD", "nace_r2": "B-D", "s_adj": "SCA", "unit": "I21"},
        },
        "frequency": "Monthly",
        "unit": "Volume index, 2021=100",
        "unit_short": "index",
        "base_year": "2021=100",
        "decimals": 1,
        "seasonal_adjustment": "Seasonally and calendar adjusted (SCA)",
        "transformation": (
            "Level: none (official index, 2021=100, industry excluding construction, NACE B-D). "
            "Year-over-year change calculated locally as ((Index_t / Index_t-12) - 1) x 100."
        ),
        "change_kind": "pct",
        "value_kind": "index",
        "yoy_periods": 12,
        "source_url": EUROSTAT_BROWSER.format(code="sts_inpr_m"),
    },
    "earnings": {
        "name": "Wages and salaries (labour cost index)",
        "short_name": "Wages & salaries",
        "source": "Eurostat",
        "source_long": "Eurostat - Labour Cost Index, wages and salaries component (data from INSSE)",
        "dataset": "lc_lci_r2_q",
        "series_id": "lc_lci_r2_q | Q.SCA.I20.B-S.D11.RO",
        "eurostat": {
            "dataset": "lc_lci_r2_q",
            "filters": {"geo": "RO", "lcstruct": "D11", "nace_r2": "B-S", "unit": "I20", "s_adj": "SCA"},
        },
        "frequency": "Quarterly",
        "unit": "Nominal index, 2020=100 (hourly wages and salaries)",
        "unit_short": "index",
        "base_year": "2020=100",
        "decimals": 1,
        "seasonal_adjustment": "Seasonally and calendar adjusted (SCA)",
        "transformation": (
            "SOURCE SUBSTITUTION for INSSE average net monthly earnings (lei/month). Level: none "
            "(official index, 2020=100, NACE B-S). Year-over-year change calculated locally as "
            "((Index_t / Index_t-4) - 1) x 100."
        ),
        "substitution_note": (
            "Preferred series: INSSE average net monthly earnings (lei per month, TEMPO matrix FOM106E). "
            "The INSSE TEMPO API is served over plain HTTP on non-standard port 8077 and could not be "
            "reached reliably during source testing, so the official Eurostat Labour Cost Index - wages "
            "and salaries component (lc_lci_r2_q, D11) is used instead. It measures nominal hourly wages "
            "and salaries, quarterly, as an index (2020=100) - not net earnings in lei."
        ),
        "change_kind": "pct",
        "value_kind": "index",
        "yoy_periods": 4,
        "source_url": EUROSTAT_BROWSER.format(code="lc_lci_r2_q"),
    },
    "eurron": {
        "name": "EUR/RON exchange rate",
        "short_name": "EUR/RON",
        "source": "National Bank of Romania (BNR)",
        "source_long": "Banca Nationala a Romaniei - official daily reference rates (XML)",
        "dataset": "nbrfxrates",
        "series_id": "BNR nbrfxrates{YYYY}.xml | Rate currency=\"EUR\"",
        "frequency": "Daily (banking days)",
        "unit": "RON per 1 EUR",
        "unit_short": "RON/EUR",
        "decimals": 4,
        "seasonal_adjustment": "Not applicable (not seasonally adjusted)",
        "transformation": (
            "None - official BNR reference rate (fixed around 13:00 Romanian time). "
            "Quotation: RON per EUR. A rise = leu depreciation; a fall = leu appreciation."
        ),
        "change_kind": "pct",
        "value_kind": "fx",
        "yoy_periods": None,
        "source_url": BNR_INFO_PAGE,
    },
}

INDICATOR_KEYS: list[str] = list(INDICATORS.keys())
N_REQUIRED_SERIES = len(INDICATOR_KEYS)

SUCCESS_MESSAGE = "SUCCESS: All six Romanian economic indicators were retrieved, processed, and verified."

# Romanian flag-inspired palette (light theme only)
COLORS = {
    "blue": "#002B7F",
    "blue_light": "#4A6FB5",
    "yellow": "#FCD116",
    "yellow_dark": "#B38F00",
    "red": "#CE1126",
    "gray_bg": "#F5F6F8",
    "gray_grid": "#E3E6EB",
    "text": "#1F2937",
    "muted": "#5B6472",
}
