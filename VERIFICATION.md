# Verification Report - Romania Economic Monitor

_This file is generated automatically by `refresh_data.py` (run daily on weekdays by GitHub Actions). Do not edit by hand._

**Verification run (UTC):** 2026-12-18T16:59:56Z  
**Checks passed:** 10 of 10  
**Indicators fully verified:** 6 of 6

## Method

1. The dashboard series are downloaded from the official sources (Eurostat API and BNR XML archives).
2. For each indicator the **latest observation** shown on the dashboard is selected.
3. That observation is retrieved again with a **separate request** to the official source (Eurostat: a single-period query using the `time=` parameter; BNR: the official ten-day XML file `nbrfxrates10days.xml`, a different file from the yearly archive used for the chart).
4. The two values are compared. A check passes if |dashboard - official| <= tolerance.
5. Values calculated by the dashboard (year-over-year changes of index series) are recomputed from the official index levels; official growth rates (GDP, HICP) are additionally cross-checked against the official levels. Inputs and formula are shown below.
6. The raw official responses used for each check are saved in `data/evidence/`.

Tolerances: directly reported values - half a unit of the next decimal place (0.005 for one-decimal series, 0.000005 for the four-decimal exchange rate); locally calculated changes - 0.001; cross-checks of officially rounded growth rates against levels - 0.06 percentage points (0.05 rounding band of a one-decimal rate plus a margin for rounding of the published levels).

## Summary table

| Indicator | Check | Dataset / series | Observation | Official | Dashboard | Difference | Tolerance | Result |
|---|---|---|---|---|---|---|---|---|
| Real GDP growth | direct | `namq_10_gdp | Q.CLV_PCH_SM.SCA.B1GQ.RO` | 2026-Q3 | 0.4 | 0.4 | +0.000000 | 0.005 | **PASS** |
| Real GDP growth | cross-check (calculated from levels) | `namq_10_gdp | unit=CLV20_MNAC vs unit=CLV_PCH_SM` | 2026-Q3 | 0.4497 | 0.4 | -0.049668 | 0.06 | **PASS** |
| HICP inflation | direct | `prc_hicp_minr | M.RCH_A.TOTAL.RO` | 2026-11 | 6.7 | 6.7 | +0.000000 | 0.005 | **PASS** |
| HICP inflation | cross-check (calculated from levels) | `prc_hicp_minr | unit=I25 vs unit=RCH_A` | 2026-11 | 6.7027 | 6.7 | -0.002724 | 0.06 | **PASS** |
| Unemployment rate | direct | `une_rt_m | M.SA.TOTAL.PC_ACT.T.RO` | 2026-10 | 6.3 | 6.3 | +0.000000 | 0.005 | **PASS** |
| Industrial production | direct | `sts_inpr_m | M.PRD.B-D.SCA.I21.RO` | 2026-10 | 90.8 | 90.8 | +0.000000 | 0.005 | **PASS** |
| Industrial production | transformed (YoY % calculated by dashboard) | `sts_inpr_m | M.PRD.B-D.SCA.I21.RO` | 2026-10 | -6.5844 | -6.5844 | +0.000000 | 0.001 | **PASS** |
| Wages and salaries (labour cost index) | direct | `lc_lci_r2_q | Q.SCA.I20.B-S.D11.RO` | 2026-Q3 | 178.7 | 178.7 | +0.000000 | 0.005 | **PASS** |
| Wages and salaries (labour cost index) | transformed (YoY % calculated by dashboard) | `lc_lci_r2_q | Q.SCA.I20.B-S.D11.RO` | 2026-Q3 | 4.6253 | 4.6253 | +0.000000 | 0.001 | **PASS** |
| EUR/RON exchange rate | direct | `BNR nbrfxrates{YYYY}.xml | Rate currency="EUR"` | 2026-12-18 | 5.3491 | 5.3491 | +0.000000 | 5e-06 | **PASS** |

## How each observation was checked

### Real GDP growth

- Source: Eurostat - national accounts (data transmitted by INSSE) - [https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table?lang=en](https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table?lang=en)
- Series: `namq_10_gdp | Q.CLV_PCH_SM.SCA.B1GQ.RO`
- **direct** - observation 2026-Q3: **PASS**
  - Official value for 2026-Q3 retrieved with a separate single-period API request; dashboard value = latest observation of the series.
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/namq_10_gdp?format=JSON&lang=en&geo=RO&na_item=B1GQ&unit=CLV_PCH_SM&s_adj=SCA&time=2026-Q3`
  - Evidence: `data/evidence/gdp_direct_2026-Q3.json`
  - Official = 0.4, dashboard = 0.4, difference = +0.000000, tolerance = 0.005, checked at 2026-12-18T16:59:53Z
- **cross-check (calculated from levels)** - observation 2026-Q3: **PASS**
  - ((GDP, chain-linked volumes (2020 prices, million RON) 2026-Q3 = 309077.4) / (GDP, chain-linked volumes (2020 prices, million RON) 2025-Q3 [t-4 quarters] = 307693.8) - 1) x 100 = 0.4497; compared with official rounded rate 0.4
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/namq_10_gdp?format=JSON&lang=en&geo=RO&na_item=B1GQ&unit=CLV20_MNAC&s_adj=SCA&time=2025-Q3&time=2026-Q3`
  - Evidence: `data/evidence/gdp_crosscheck_2026-Q3.json`
  - Official = 0.449668, dashboard = 0.4, difference = -0.049668, tolerance = 0.06, checked at 2026-12-18T16:59:54Z

### HICP inflation

- Source: Eurostat - Harmonised Index of Consumer Prices (ECOICOP ver. 2) - [https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table?lang=en](https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table?lang=en)
- Series: `prc_hicp_minr | M.RCH_A.TOTAL.RO`
- **direct** - observation 2026-11: **PASS**
  - Official value for 2026-11 retrieved with a separate single-period API request; dashboard value = latest observation of the series.
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?format=JSON&lang=en&geo=RO&coicop18=TOTAL&unit=RCH_A&time=2026-11`
  - Evidence: `data/evidence/hicp_direct_2026-11.json`
  - Official = 6.7, dashboard = 6.7, difference = +0.000000, tolerance = 0.005, checked at 2026-12-18T16:59:54Z
- **cross-check (calculated from levels)** - observation 2026-11: **PASS**
  - ((HICP index (2025=100) 2026-11 = 110.48) / (HICP index (2025=100) 2025-11 [t-12 months] = 103.54) - 1) x 100 = 6.7027; compared with official rounded rate 6.7
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?format=JSON&lang=en&geo=RO&coicop18=TOTAL&unit=I25&time=2025-11&time=2026-11`
  - Evidence: `data/evidence/hicp_crosscheck_2026-11.json`
  - Official = 6.702724, dashboard = 6.7, difference = -0.002724, tolerance = 0.06, checked at 2026-12-18T16:59:54Z

### Unemployment rate

- Source: Eurostat - monthly unemployment (Labour Force Survey based, data from INSSE) - [https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table?lang=en](https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table?lang=en)
- Series: `une_rt_m | M.SA.TOTAL.PC_ACT.T.RO`
- **direct** - observation 2026-10: **PASS**
  - Official value for 2026-10 retrieved with a separate single-period API request; dashboard value = latest observation of the series.
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m?format=JSON&lang=en&geo=RO&s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT&time=2026-10`
  - Evidence: `data/evidence/unemployment_direct_2026-10.json`
  - Official = 6.3, dashboard = 6.3, difference = +0.000000, tolerance = 0.005, checked at 2026-12-18T16:59:54Z

### Industrial production

- Source: Eurostat - short-term business statistics (data from INSSE) - [https://ec.europa.eu/eurostat/databrowser/view/sts_inpr_m/default/table?lang=en](https://ec.europa.eu/eurostat/databrowser/view/sts_inpr_m/default/table?lang=en)
- Series: `sts_inpr_m | M.PRD.B-D.SCA.I21.RO`
- **direct** - observation 2026-10: **PASS**
  - Official value for 2026-10 retrieved with a separate single-period API request; dashboard value = latest observation of the series.
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/sts_inpr_m?format=JSON&lang=en&geo=RO&indic_bt=PRD&nace_r2=B-D&s_adj=SCA&unit=I21&time=2026-10`
  - Evidence: `data/evidence/industrial_production_direct_2026-10.json`
  - Official = 90.8, dashboard = 90.8, difference = +0.000000, tolerance = 0.005, checked at 2026-12-18T16:59:55Z
- **transformed (YoY % calculated by dashboard)** - observation 2026-10: **PASS**
  - ((Index 2026-10 = 90.8) / (Index 2025-10 [t-12] = 97.2) - 1) x 100 = -6.5844
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/sts_inpr_m?format=JSON&lang=en&geo=RO&indic_bt=PRD&nace_r2=B-D&s_adj=SCA&unit=I21&time=2025-10&time=2026-10`
  - Evidence: `data/evidence/industrial_production_yoy_2026-10.json`
  - Official = -6.584362, dashboard = -6.584362, difference = +0.000000, tolerance = 0.001, checked at 2026-12-18T16:59:55Z

### Wages and salaries (labour cost index)

- Source: Eurostat - Labour Cost Index, wages and salaries component (data from INSSE) - [https://ec.europa.eu/eurostat/databrowser/view/lc_lci_r2_q/default/table?lang=en](https://ec.europa.eu/eurostat/databrowser/view/lc_lci_r2_q/default/table?lang=en)
- Series: `lc_lci_r2_q | Q.SCA.I20.B-S.D11.RO`
- Source substitution: Preferred series: INSSE average net monthly earnings (lei per month, TEMPO matrix FOM106E). The INSSE TEMPO API is served over plain HTTP on non-standard port 8077 and could not be reached reliably during source testing, so the official Eurostat Labour Cost Index - wages and salaries component (lc_lci_r2_q, D11) is used instead. It measures nominal hourly wages and salaries, quarterly, as an index (2020=100) - not net earnings in lei.
- **direct** - observation 2026-Q3: **PASS**
  - Official value for 2026-Q3 retrieved with a separate single-period API request; dashboard value = latest observation of the series.
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/lc_lci_r2_q?format=JSON&lang=en&geo=RO&lcstruct=D11&nace_r2=B-S&unit=I20&s_adj=SCA&time=2026-Q3`
  - Evidence: `data/evidence/earnings_direct_2026-Q3.json`
  - Official = 178.7, dashboard = 178.7, difference = +0.000000, tolerance = 0.005, checked at 2026-12-18T16:59:55Z
- **transformed (YoY % calculated by dashboard)** - observation 2026-Q3: **PASS**
  - ((Index 2026-Q3 = 178.7) / (Index 2025-Q3 [t-4] = 170.8) - 1) x 100 = 4.6253
  - Official request: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/lc_lci_r2_q?format=JSON&lang=en&geo=RO&lcstruct=D11&nace_r2=B-S&unit=I20&s_adj=SCA&time=2025-Q3&time=2026-Q3`
  - Evidence: `data/evidence/earnings_yoy_2026-Q3.json`
  - Official = 4.625293, dashboard = 4.625293, difference = +0.000000, tolerance = 0.001, checked at 2026-12-18T16:59:55Z

### EUR/RON exchange rate

- Source: Banca Nationala a Romaniei - official daily reference rates (XML) - [https://curs.bnr.ro/](https://curs.bnr.ro/)
- Series: `BNR nbrfxrates{YYYY}.xml | Rate currency="EUR"`
- **direct** - observation 2026-12-18: **PASS**
  - EUR rate for 2026-12-18 read from the official BNR file of the last ten fixings (separate from the yearly archive nbrfxrates2026.xml used for the chart).
  - Official request: `https://curs.bnr.ro/nbrfxrates10days.xml`
  - Evidence: `data/evidence/eurron_nbrfxrates10days.xml`
  - Official = 5.3491, dashboard = 5.3491, difference = +0.000000, tolerance = 5e-06, checked at 2026-12-18T16:59:56Z

