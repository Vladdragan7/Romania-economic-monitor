# Romania Economic Monitor

An automatically updating Streamlit dashboard built only on **official primary sources**:
Eurostat and the National Bank of Romania (Banca Națională a României, BNR).
The data come from Romania’s National Institute of Statistics (INSSE) and reach the dashboard through Eurostat.

```bash
streamlit run app.py
```

---

## 1. Project question

> **How is Romania’s economy performing in terms of growth, inflation, employment, production, household income, and exchange-rate stability?**

## 2. Dashboard description

| Tab | Content |
|---|---|
| **Economic Overview** | Six summary cards (latest value, unit, latest observation date, change from the previous observation) and one interactive Plotly chart per indicator. Every chart shows units, frequency, primary source, dataset/series identifier, latest observation, seasonal-adjustment status, transformation and sample period, plus source links and a short descriptive interpretation. |
| **Indicator Details** | One indicator at a time, with an adjustable period, level/year-over-year view for index series, summary statistics, the full data table and a CSV download. |
| **Data Verification** | The automated verification table (`data/verification.csv`): official value vs. dashboard value, difference, tolerance, PASS/FAIL, source link and time of check, with calculation inputs and formulas. A button reruns the checks live. |
| **Refresh Log** | The last successful refresh time (shown separately), the latest observation date of every series, the pipeline refresh log (`data/refresh_log.csv`) and the dashboard’s own live retrievals. |
| **Methodology** | Sources, dataset identifiers, transformations, the EUR/RON quotation convention, the source substitution and limitations. |

Design: light background, Romanian flag colours: blue for the main chart elements, yellow for highlights (latest-point marker, information panels), and red only for warnings and decreases.

## 3. Indicators, units and frequencies

| # | Indicator | Unit | Frequency | Seasonal adjustment | Source |
|---|---|---|---|---|---|
| 1 | Real GDP growth | % change on same quarter of previous year | Quarterly | Seasonally and calendar adjusted | Eurostat |
| 2 | HICP inflation | % change on same month of previous year | Monthly | Not seasonally adjusted (annual rate) | Eurostat |
| 3 | Unemployment rate | % of the labour force (ages 15–74) | Monthly | Seasonally adjusted | Eurostat |
| 4 | Industrial production | Volume index, **2021=100** (plus calculated YoY %) | Monthly | Seasonally and calendar adjusted | Eurostat |
| 5 | Wages and salaries, labour cost index *(substitutes for INSSE net earnings, see §6)* | Nominal index, **2020=100** (plus calculated YoY %) | Quarterly | Seasonally and calendar adjusted | Eurostat |
| 6 | EUR/RON exchange rate | RON per 1 EUR | Daily (banking days) | Not applicable | BNR |

Sample: **January 2019** (2019-Q1 for quarterly series) to the latest published observation.

## 4. Official sources and dataset identifiers

| Indicator | Dataset | Series key / filter | Official page |
|---|---|---|---|
| Real GDP growth | `namq_10_gdp` | `geo=RO, na_item=B1GQ, unit=CLV_PCH_SM, s_adj=SCA` | [Eurostat data browser](https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table?lang=en) |
| HICP inflation | `prc_hicp_minr` | `geo=RO, coicop18=TOTAL, unit=RCH_A` | [Eurostat data browser](https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table?lang=en) |
| Unemployment rate | `une_rt_m` | `geo=RO, s_adj=SA, age=TOTAL, sex=T, unit=PC_ACT` | [Eurostat data browser](https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table?lang=en) |
| Industrial production | `sts_inpr_m` | `geo=RO, indic_bt=PRD, nace_r2=B-D, s_adj=SCA, unit=I21` | [Eurostat data browser](https://ec.europa.eu/eurostat/databrowser/view/sts_inpr_m/default/table?lang=en) |
| Wages and salaries (LCI) | `lc_lci_r2_q` | `geo=RO, lcstruct=D11, nace_r2=B-S, s_adj=SCA, unit=I20` | [Eurostat data browser](https://ec.europa.eu/eurostat/databrowser/view/lc_lci_r2_q/default/table?lang=en) |
| EUR/RON | BNR reference rates | `https://curs.bnr.ro/files/xml/years/nbrfxrates{YYYY}.xml`, `<Rate currency="EUR">` | [curs.bnr.ro](https://curs.bnr.ro/) |

APIs used (no API key required):

* Eurostat dissemination API (JSON-stat 2.0):
  `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{dataset}?geo=RO&...`
* BNR XML files: yearly archives `https://curs.bnr.ro/files/xml/years/nbrfxratesYYYY.xml`,
  latest fixing `https://curs.bnr.ro/nbrfxrates.xml` and last ten fixings `https://curs.bnr.ro/nbrfxrates10days.xml`.

Every endpoint was tested programmatically before the dashboard was built (see `VERIFICATION.md` for the latest automated run).

## 5. Transformations

| Indicator | Transformation |
|---|---|
| Real GDP growth | **None.** Official Eurostat year-over-year growth of chain-linked volumes (`CLV_PCH_SM`). Cross-check: `((GDP_t / GDP_t-4) − 1) × 100` from chain-linked volumes in 2020 prices (`CLV20_MNAC`). |
| HICP inflation | **None.** Official Eurostat annual rate of change (`RCH_A`). Cross-check: `((HICP_t / HICP_t-12) − 1) × 100` from the index (`I25`, 2025=100). |
| Unemployment rate | None. |
| Industrial production | Level: none (official index, 2021=100). **Year-over-year % calculated locally:** `((Index_t / Index_t-12) − 1) × 100`. |
| Wages and salaries (LCI) | Level: none (official index, 2020=100). **Year-over-year % calculated locally:** `((Index_t / Index_t-4 quarters) − 1) × 100`. |
| EUR/RON | None. Official BNR reference rate. |

Rules applied to every series:

* Year-over-year comparisons match observations **by calendar date**, not by row position. If the comparison period is missing, the growth rate is left missing.
* Index series are downloaded from 2018 so that every 2019 observation has a year-over-year change.
* Periods that a source lists without a value (for example a month announced but not yet published) are **dropped**. They are never filled, interpolated or taken from another source.
* Eurostat status flags (for example `p` = provisional) are kept and mentioned in the interpretation.

## 6. Source substitutions and dataset changes

1. **Average net monthly earnings (INSSE) → Eurostat Labour Cost Index, wages and salaries (`lc_lci_r2_q`, D11).**
   The preferred series is INSSE average net monthly earnings (lei per month, TEMPO matrix `FOM106E`). INSSE’s TEMPO API runs over plain HTTP on the non-standard port 8077. During source testing it could not be reached reliably from the build environment, and the INSSE websites did not respond either. The assignment rules say not to scrape unofficial websites, so the dashboard uses the official Eurostat wages-and-salaries component of the Labour Cost Index instead. **This index measures nominal hourly wages and salaries (index 2020=100, quarterly). It is not net monthly earnings in lei**, and the dashboard says so wherever the series appears.
2. **HICP dataset:** In 2026 Eurostat moved the HICP to ECOICOP version 2. The former dataset `prc_hicp_manr` stops at December 2025. The dashboard uses its official successor `prc_hicp_minr`, which carries the full history under the new classification. This is the same source (Eurostat), not a substitution.
3. **BNR address:** Since 6 August 2026 the BNR XML files are served only from `curs.bnr.ro`. The old `www.bnr.ro/nbrfxrates.xml` address redirects to the BNR home page. The dashboard uses the new official address.

No secondary aggregators (Statista, Trading Economics, blogs, etc.) are used anywhere.

## 7. EUR/RON quotation convention

The exchange rate is quoted as **RON per EUR**: the number of Romanian lei needed to buy one euro.

* **An increase** (for example from 4.97 to 5.05) means the **leu depreciated** against the euro.
* **A decrease** means the **leu appreciated** against the euro.

The summary card and interpretation state the direction explicitly. In the code, `transformations.interpret_fx_move()` implements this rule and the unit tests cover it.

## 8. Installation

Requirements: Python 3.10 or newer (tested with 3.12/3.13).

```bash
git clone https://github.com/Vladdragan7/Romania-economic-monitor.git
cd Romania-economic-monitor
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 9. Local execution

Run the dashboard:

```bash
streamlit run app.py
```

Refresh, verify and save all data from the command line (the same pipeline that GitHub Actions runs):

```bash
python refresh_data.py
```

Run the tests:

```bash
python -m pytest -q
```

No API keys, secrets or environment variables are needed: Eurostat and the BNR publish these data openly.

## 10. Deploying on Streamlit Community Cloud

1. Make sure the repository is on GitHub (public, or private with Streamlit access) and that `app.py` and `requirements.txt` are on the `main` branch.
2. Go to <https://share.streamlit.io> and sign in with GitHub.
3. Click **Create app** → **Deploy a public app from GitHub** (“Yup, I have an app”).
4. Fill in:
   * **Repository:** `Vladdragan7/Romania-economic-monitor`
   * **Branch:** `main`
   * **Main file path:** `app.py`
   * **App URL:** pick a name, e.g. `romania-economic-monitor`
5. Open **Advanced settings** and choose Python **3.12**. No secrets are needed.
6. Click **Deploy**. The first load downloads all six series (about 5–15 seconds).
7. Every commit to `main` redeploys the app automatically, so the weekday data refresh commit keeps the saved snapshot current. The app also retrieves live data itself.

## 11. Automatic refresh

`.github/workflows/refresh.yml` runs **every weekday at 12:00 UTC** (`cron: "0 12 * * 1-5"`) and can also be started by hand from the **Actions** tab (**Run workflow**). It:

1. installs the dependencies and runs the unit tests;
2. runs `python refresh_data.py`, which retrieves all six series, processes them, runs the verification checks, saves the data (`data/series/*.csv`, `data/metadata.json`), writes `data/verification.csv`, `VERIFICATION.md` and the evidence in `data/evidence/`, and appends a row to `data/refresh_log.csv`;
3. commits and pushes the changed files **only if files changed**;
4. **fails visibly** (exit code 1, red ✗ in Actions) if any series cannot be retrieved or verified. In that case the previously saved data stay untouched and a `FAILED` row with the error message is still committed to the refresh log.

On success the log shows:

```
SUCCESS: All six Romanian economic indicators were retrieved, processed, and verified.
```

**One-time repository setting:** go to *Settings → Actions → General → Workflow permissions* and select **Read and write permissions** so the workflow can push. The workflow also declares `permissions: contents: write`.

GitHub may pause scheduled workflows in repositories with no activity for 60 days. The daily commit usually prevents this. If it happens, re-enable the workflow in the Actions tab.

### Inside the dashboard

* Live data are cached with `st.cache_data` for 6 hours to avoid unnecessary API calls.
* **Refresh Data** (sidebar) clears the cache and downloads the newest data.
* Requests use 10 s connect / 60 s read timeouts and 3 attempts with exponential back-off. Timeouts, connection errors, HTTP 429/5xx and unexpected non-XML pages are retried.
* If a live request fails, the dashboard shows the **most recent successfully retrieved data**: first an earlier live retrieval held in memory, then the saved snapshot in `data/series/`. These series are labelled **cached** in red, with the error message. The page never goes blank.
* **Last successful refresh** is shown separately from the **latest observation date of each series**. It is the time when *all six* series were retrieved and processed. A refresh where any series failed is never recorded as successful.

## 12. Verification methodology

For every indicator the dashboard’s **latest observation** is fetched again with a **separate request** to the official source:

* **Eurostat:** a single-period API query (`time=YYYY-MM` or `time=YYYY-Qn`) instead of the `sinceTimePeriod` query used for the chart.
* **BNR:** the official ten-day file `nbrfxrates10days.xml`, a different file from the yearly archive behind the chart.

Each check reports the indicator, dataset/series identifier, observation date, official value, dashboard value, difference, tolerance, PASS/FAIL, source link and timestamp.

| Check type | Tolerance |
|---|---|
| Directly reported value | half a unit of the next decimal place: 0.005 for one-decimal series, 0.000005 for the four-decimal EUR/RON rate |
| Locally calculated YoY % (industrial production, LCI) | 0.001, recomputed from the official index levels with a separate request |
| Official growth rate vs. growth recomputed from levels (GDP, HICP) | 0.06 pp (0.05 rounding band of a one-decimal rate plus a margin for rounding of levels) |

For transformed values the inputs and formula are recorded, e.g. `((HICP 2026-10) / (HICP 2025-10) − 1) × 100`. The raw official responses for each check are saved in `data/evidence/`. Outputs:

* `data/verification.csv`: the machine-readable table;
* `VERIFICATION.md`: a readable report explaining how each observation was checked;
* `data/refresh_log.csv`: start time, completion time, run environment, status, series requested, retrieved and verified, latest observation of each series, and error message.

A refresh counts as successful only if every check passes.

## 13. Known limitations

* **Earnings substitution:** the household-income indicator is a nominal hourly wages-and-salaries index (2020=100), not INSSE’s net monthly earnings in lei, and it is quarterly rather than monthly (see §6).
* **Revisions:** GDP, industrial production, the LCI and monthly unemployment are revised. Provisional values (`p`) can change, and a rerun may show different historical values.
* **Publication lags:** GDP and the LCI are quarterly and arrive weeks after the quarter ends. Unemployment and industrial production lag by roughly 1–2 months. The latest observation dates therefore differ across series.
* **Monthly unemployment** for Romania comes from the Labour Force Survey and can change when quarterly results are finalised.
* **HICP vs. national CPI:** the dashboard uses the harmonised HICP (Eurostat), which can differ from INSSE’s national CPI and the NBR inflation-target measure.
* **Streamlit Community Cloud** has an ephemeral file system: data downloaded inside the app are not written back to GitHub. Only the GitHub Actions workflow updates the repository.
* **Interpretations** describe movements; they make no causal claims.

## 14. Repository structure

```
Romania-economic-monitor/
├── app.py                     # Streamlit dashboard (5 tabs)
├── config.py                  # Indicator definitions, sources, endpoints, colours
├── data_fetcher.py            # Eurostat JSON-stat + BNR XML retrieval (timeouts, retries, errors)
├── transformations.py         # YoY growth, missing values, latest-observation, refresh-status, FX logic
├── interpretation.py          # Descriptive, non-causal chart interpretations
├── verification.py            # Verification checks, tolerances, CSV + VERIFICATION.md generation
├── refresh_data.py            # Pipeline: retrieve → process → verify → save → log
├── requirements.txt
├── README.md
├── VERIFICATION.md            # Generated verification report
├── .gitignore
├── .streamlit/config.toml     # Light theme in Romanian flag colours
├── .github/workflows/refresh.yml
├── data/
│   ├── series/*.csv           # Latest verified data for each indicator
│   ├── metadata.json          # Last successful refresh + per-series details
│   ├── verification.csv       # Automated verification table
│   ├── refresh_log.csv        # Refresh evidence log
│   └── evidence/              # Raw official responses used for verification
└── tests/
    ├── test_transformations.py
    └── test_verification.py
```
