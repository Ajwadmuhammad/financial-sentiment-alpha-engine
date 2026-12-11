# Universe Selection (decision U-1)

Generated from `universe_selection.20261127T093017Z.json` (bronze/universe) by `scripts/build_universe.py`.

## Rule (fixed 2026-11-27, before any signal or backtest result)

1. Constituents = S&P 500 members on the last membership record on/before 2019-01-01 (record date **2018-12-24**, 505 tickers). Source: fja05680/sp500 *Historical Components & Changes* (MIT licence), preserved with SHA-256 in `bronze/universe/`.
2. Always include the 8-stock development subset (approved decision).
3. Add the 22 constituents with the highest mean daily dollar volume (close × volume) over calendar 2018, so only information available at the start of the study is used (no look-ahead). One share class per company (dropped: GOOG, NWS, UA).
4. Price history is fetched under the current symbol only for **pure renames** (same legal entity, e.g. FB→META). Acquired companies are never mapped to their acquirer.

## Selected universe

| # | Ticker | 2019 symbol | Company | Sector | Dev subset | S&P 500 on 2019-01-01 | 2018 mean $ volume (USD bn) | CIK(s) |
|---|---|---|---|---|---|---|---|---|
| 1 | AAPL | AAPL | Apple Inc. | Technology | True | True | 6.37 | 0000320193 |
| 2 | MSFT | MSFT | Microsoft Corporation | Technology | True | True | 3.18 | 0000789019 |
| 3 | NVDA | NVDA | NVIDIA Corporation | Technology | True | True | 3.08 | 0001045810 |
| 4 | JPM | JPM | JPMorgan Chase & Co. | Financial Services | True | True | 1.67 | 0000019617 |
| 5 | AMZN | AMZN | Amazon.com, Inc. | Consumer Cyclical | True | True | 9.18 | 0001018724 |
| 6 | XOM | XOM | Exxon Mobil Corporation | Energy | True | True | 1.08 | 0000034088;0002115436 |
| 7 | JNJ | JNJ | Johnson & Johnson | Healthcare | True | True | 1.02 | 0000200406 |
| 8 | TSLA | TSLA | Tesla, Inc. | Consumer Cyclical | True | False | 2.71 | 0001318605 |
| 9 | META | FB | Meta Platforms, Inc. | Communication Services | False | True | 4.66 | 0001326801 |
| 10 | NFLX | NFLX | Netflix, Inc. | Communication Services | False | True | 3.67 | 0001065280 |
| 11 | GOOGL | GOOGL | Alphabet Inc. | Communication Services | False | True | 2.28 | 0001652044 |
| 12 | MU | MU | Micron Technology, Inc. | Technology | False | True | 2.12 | 0000723125 |
| 13 | BAC | BAC | Bank of America Corporation | Financial Services | False | True | 2.00 | 0000070858 |
| 14 | AMD | AMD | Advanced Micro Devices, Inc. | Technology | False | True | 1.64 | 0000002488 |
| 15 | BA | BA | The Boeing Company | Industrials | False | True | 1.53 | 0000012927 |
| 16 | INTC | INTC | Intel Corporation | Technology | False | True | 1.43 | 0000050863 |
| 17 | C | C | Citigroup Inc. | Financial Services | False | True | 1.20 | 0000831001 |
| 18 | T | T | AT&T Inc. | Communication Services | False | True | 1.20 | 0000732717 |
| 19 | WFC | WFC | Wells Fargo & Company | Financial Services | False | True | 1.18 | 0000072971 |
| 20 | V | V | Visa Inc. | Financial Services | False | True | 1.13 | 0001403161 |
| 21 | GE | GE | GE Aerospace | Industrials | False | True | 1.11 | 0000040545 |
| 22 | CSCO | CSCO | Cisco Systems, Inc. | Technology | False | True | 1.09 | 0000858877 |
| 23 | AVGO | AVGO | Broadcom Inc. | Technology | False | True | 0.99 | 0001730168 |
| 24 | HD | HD | The Home Depot, Inc. | Consumer Cyclical | False | True | 0.93 | 0000354950 |
| 25 | BRK-B | BRK.B | Berkshire Hathaway Inc. | Financial Services | False | True | 0.92 | 0001067983 |
| 26 | PFE | PFE | Pfizer Inc. | Healthcare | False | True | 0.89 | 0000078003 |
| 27 | CMCSA | CMCSA | Comcast Corporation | Communication Services | False | True | 0.89 | 0001166691 |
| 28 | ORCL | ORCL | Oracle Corporation | Technology | False | True | 0.88 | 0001341439 |
| 29 | WMT | WMT | Walmart Inc. | Consumer Defensive | False | True | 0.87 | 0000104169 |
| 30 | DIS | DIS | The Walt Disney Company | Communication Services | False | True | 0.87 | 0001744489;0001001039 |

The 22nd added name has 2018 mean dollar volume of **USD 0.87 bn**. This is the inclusion threshold.

## Deviations and survivorship disclosure

* **TSLA** was not an S&P 500 member in 2019 (added 2020-12-21). It is kept only because the approved decision retains the development subset. Analyses that need strict 2019 membership can exclude it.
* **CIK history:** XOM (34088 for 2019–2025; 2115436 after its 2026 holding-company reorganisation) and DIS (1001039 before the March-2019 reorganisation; 1744489 after) are ingested under both CIKs.
* **71 of 505 constituents** had no retrievable 2018 price history from the free source (yfinance), mostly because they were later acquired or delisted. Their 2018 dollar volume cannot be measured, so they could not be ranked. Some, e.g. **CELG** (acquired 2019) and **TWTR** (taken private 2022), were among the most heavily traded 2018 stocks and would plausibly have qualified. Excluding them is a survivorship bias of unknown sign. A JavaScript bot check blocked the only free delisted-price source tried (Stooq), and it was not bypassed. Unavailable constituents:

  ABMD, ADS, AGN, ALXN, ANSS, APC, ATVI, AVB, BHGE, BK, CBS, CELG, CERN, CMA, COG, CTXS, CXO, DFS, DISCA, DISCK, DISH, DRE, EA, EQR, ETFC, FBHS, FISV, FL, FLIR, FLT, FOX, FOXA, GPS, HBI, HES, HFC, HOLX, INFO, IPG, JNPR, JWN, K, KSU, LEG, LLL, MMC, MRO, MXIM, MYL, NBL, NFX, NLSN, PBCT, PXD, QRVO, RHT, RTN, SCG, SEE, SIVB, STI, TIF, TSS, TWTR, VAR, VIAB, WBA, WCG, WRK, XEC, XLNX

Several of these (e.g. BK, MMC, EA, AVB, EQR) still trade today. Their 2018 download failed during the build, and a later re-check also returned no data because the free source was rate-limiting this machine. **Their 2018 dollar volume was therefore not measured.** By general market knowledge they would most likely fall below the USD 0.87 bn threshold, but this is **unverified**. Re-running `scripts/build_universe.py` when the source is responsive would settle it. The selection rule and its output are recorded as built.
