# Multi-Source Financial Sentiment & Alpha Engine — Final Research Report

Generated 2026-12-01T10:49:01Z by `alpha_engine.reporting.report` from stored pipeline outputs. Config SHA-256 `e2c8941a60a064e7…`, universe SHA-256 `35e38183d2e81237…`, seed 42.

> **Research rule (SRS §5.4).** These are historical results for a 30-stock universe over 2019–2025 (plus a 2026 holdout). They describe statistical association and simulated performance under stated assumptions. They are **not** evidence of future performance or investment advice.

## 1. Study design

* **Universe:** 30 stocks: the 8-stock development subset + 22 selected by a pre-declared rule (highest 2018 mean dollar volume among S&P 500 members on 2019-01-01). See `config/universe_2019_top30.csv` and `docs/UNIVERSE_SELECTION.md`. TSLA was not an S&P 500 member in 2019 (it is kept as a development stock).
* **Periods (pre-registered 2026-11-26):** in-sample 2019-01-01–2022-12-31; out-of-sample 2023-01-01–2025-12-31; untouched holdout 2026-01-01–2026-11-21.
* **Point in time:** text is actionable at the 09:30 ET open of its actionable date (date-only stamps → next session). Tradable returns start at that day's close. Model betas use days −250…−11 only.
* **Signals:** event z-scores use only strictly earlier events. Daily panel = decayed average (half-life 5.0 days, max age 21). No events → missing, never zero.
* **Primary strategy (pre-declared):** signal `combined`, rebalance every 5 days, long top / short bottom 33%, dollar-neutral, gross 1.0; costs 1.0 bp commission + 5.0 bp slippage per unit traded; borrow 50.0 bp/yr on shorts.

## 2. Data coverage and source quality

Full generated coverage tables: `docs/DATA_COVERAGE.md`. Gold v2: **222,258** scored text units (complete = True), file SHA-256 `4aca7997c5c44d5a…`.

| unit_type | extended_2026 | historical_research_2019_2025 |
|---|---|---|
| earnings_press_release | 121 | 885 |
| full_text | 117 | 850 |
| full_text_8k | 315 | 2600 |
| headline | 86948 | 40658 |
| mdna | 113 | 814 |
| news_summary | 84320 | 3979 |
| risk_factors | 60 | 478 |

![event coverage](figures/event_coverage.png)

Events per source group with a usable combined score, by split:

| source_group | holdout_2026 | in_sample | out_of_sample | outside |
|---|---|---|---|---|
| news | 84142 | 23692 | 16879 | 2859 |
| news_summary | 81532 | 0 | 3848 | 2838 |
| sec_8k | 310 | 1567 | 1003 | 5 |
| sec_mdna | 111 | 433 | 351 | 2 |
| sec_periodic | 115 | 457 | 363 | 2 |
| sec_press_release | 121 | 476 | 379 | 0 |
| sec_risk | 60 | 264 | 184 | 0 |

## 3. Sentiment analysis

![distributions](figures/sentiment_distributions.png)

| unit_type | finbert_net_count | finbert_net_mean | finbert_net_std | lm_tone_count | lm_tone_mean | lm_tone_std | lm_uncertainty_pct_count | lm_uncertainty_pct_mean | lm_uncertainty_pct_std | word_count_count | word_count_mean | word_count_std |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| earnings_press_release | 1006 | 0.1144 | 0.2125 | 1004 | -0.1266 | 0.3182 | 1006 | 1.3508 | 0.5374 | 1006 | 3369.6978 | 2335.2706 |
| full_text | 0 |  |  | 967 | -0.5828 | 0.1325 | 967 | 1.5644 | 0.4650 | 967 | 34429.8987 | 24864.8882 |
| full_text_8k | 0 |  |  | 2915 | 0.3651 | 0.6706 | 2915 | 0.5565 | 0.5931 | 2915 | 833.9756 | 2619.9576 |
| headline | 127606 | 0.0603 | 0.5352 | 39017 | 0.0089 | 0.9669 | 127606 | 0.8166 | 2.7791 | 127606 | 11.4516 | 4.3799 |
| mdna | 927 | -0.0976 | 0.2404 | 927 | -0.3254 | 0.3142 | 927 | 1.3243 | 0.5804 | 927 | 10641.0507 | 12124.0149 |
| news_summary | 88299 | 0.1401 | 0.6421 | 44852 | 0.0833 | 0.9078 | 88297 | 0.9089 | 2.1597 | 88299 | 33.6626 | 24.7530 |
| risk_factors | 0 |  |  | 538 | -0.6982 | 0.1457 | 538 | 3.2089 | 0.7567 | 538 | 10962.4944 | 7843.9878 |

FinBERT vs Loughran–McDonald agreement (Spearman correlation of finbert_net and lm_tone where both exist):

| unit_type | n | spearman |
|---|---|---|
| earnings_press_release | 1004 | 0.4035 |
| headline | 39017 | 0.5940 |
| mdna | 927 | 0.3011 |
| news_summary | 44852 | 0.5418 |

### Model evaluation on labelled text (FR-14)

_ProsusAI/finbert was trained on Financial PhraseBank; its scores here are in-sample (optimistic). LM and the embedding scorer were not trained on it._

| subset | model | n | accuracy | macro_f1 |
|---|---|---|---|---|
| AllAgree | finbert | 2264 | 0.9717 | 0.9625 |
| AllAgree | loughran_mcdonald | 2264 | 0.6599 | 0.4930 |
| AllAgree | embedding_logreg_cv | 2264 | 0.8905 | 0.8503 |
| 50Agree | finbert | 4846 | 0.8896 | 0.8825 |
| 50Agree | loughran_mcdonald | 4846 | 0.6325 | 0.5110 |
| 50Agree | embedding_logreg_cv | 4846 | 0.7720 | 0.7266 |

## 4. Signal performance (event study, IC, quantiles)

Event study: tradable FF4 cumulative abnormal returns (entry at the close of the actionable date) by source group, combined score. Standard errors are clustered by date. `spread_high_low` = top minus bottom tercile of the event score.

| source_group | split | horizon | n_events | mean_car | t_mean | spread_high_low | slope_per_z | t_slope |
|---|---|---|---|---|---|---|---|---|
| news | holdout_2026 | 1 | 66925 | -0.0007 | -1.7623 | 0.0001 | 0.0001 | 0.5828 |
| news | in_sample | 1 | 16943 | -0.0002 | -0.4315 | 0.0001 | 0.0001 | 0.2568 |
| news | out_of_sample | 1 | 16879 | 0.0002 | 0.3844 | 0.0005 | 0.0003 | 1.2028 |
| news | holdout_2026 | 5 | 65204 | -0.0025 | -2.5129 | 0.0003 | 0.0002 | 0.4479 |
| news | in_sample | 5 | 16943 | -0.0011 | -1.1513 | 0.0003 | 0.0003 | 0.4851 |
| news | out_of_sample | 5 | 16879 | 0.0015 | 1.6983 | -0.0001 | 0.0005 | 0.8681 |
| news | holdout_2026 | 10 | 63429 | -0.0045 | -2.9391 | 0.0010 | 0.0004 | 0.6147 |
| news | in_sample | 10 | 16943 | -0.0011 | -0.8888 | 0.0002 | 0.0006 | 0.6976 |
| news | out_of_sample | 10 | 16879 | 0.0032 | 2.3665 | 0.0003 | 0.0008 | 1.0726 |
| news_summary | holdout_2026 | 1 | 64426 | -0.0007 | -1.7432 | 0.0005 | 0.0002 | 1.0063 |
| news_summary | out_of_sample | 1 | 3848 | -0.0007 | -0.8975 | 0.0023 | 0.0012 | 2.1380 |
| news_summary | holdout_2026 | 5 | 62710 | -0.0025 | -2.5648 | -0.0003 | -0.0000 | -0.0631 |
| news_summary | out_of_sample | 5 | 3848 | -0.0027 | -2.2492 | 0.0026 | 0.0012 | 0.6678 |
| news_summary | holdout_2026 | 10 | 60940 | -0.0047 | -3.0521 | -0.0003 | 0.0001 | 0.1066 |
| news_summary | out_of_sample | 10 | 3848 | -0.0031 | -1.4153 | 0.0059 | 0.0025 | 1.0878 |
| sec_8k | holdout_2026 | 1 | 253 | -0.0007 | -0.4587 | -0.0005 | -0.0003 | -0.2421 |
| sec_8k | in_sample | 1 | 1170 | -0.0006 | -0.9265 | -0.0003 | 0.0002 | 0.2529 |
| sec_8k | out_of_sample | 1 | 1003 | 0.0001 | 0.1547 | -0.0011 | -0.0006 | -1.0203 |
| sec_8k | holdout_2026 | 5 | 250 | -0.0017 | -0.5313 | 0.0011 | -0.0009 | -0.2472 |
| sec_8k | in_sample | 5 | 1170 | 0.0005 | 0.3751 | -0.0023 | -0.0005 | -0.3984 |
| sec_8k | out_of_sample | 5 | 1003 | 0.0004 | 0.3419 | -0.0013 | -0.0007 | -0.5629 |
| sec_8k | holdout_2026 | 10 | 249 | -0.0029 | -0.6232 | -0.0044 | -0.0022 | -0.5255 |
| sec_8k | in_sample | 10 | 1170 | -0.0001 | -0.0368 | -0.0020 | -0.0005 | -0.2844 |
| sec_8k | out_of_sample | 10 | 1003 | -0.0001 | -0.0671 | -0.0019 | -0.0005 | -0.2848 |
| sec_mdna | holdout_2026 | 1 | 87 | -0.0036 | -1.3391 | -0.0051 | -0.0017 | -0.5759 |
| sec_mdna | in_sample | 1 | 347 | -0.0016 | -1.6782 | -0.0024 | -0.0009 | -0.6252 |
| sec_mdna | out_of_sample | 1 | 351 | -0.0022 | -2.3737 | 0.0008 | 0.0009 | 0.5485 |
| sec_mdna | holdout_2026 | 5 | 87 | -0.0090 | -1.5329 | -0.0310 | -0.0258 | -2.5793 |
| sec_mdna | in_sample | 5 | 347 | -0.0004 | -0.2078 | -0.0010 | -0.0014 | -0.5331 |
| sec_mdna | out_of_sample | 5 | 351 | -0.0032 | -1.6719 | -0.0046 | -0.0024 | -0.8997 |
| sec_mdna | holdout_2026 | 10 | 87 | -0.0097 | -1.1396 | -0.0338 | -0.0289 | -2.0849 |
| sec_mdna | in_sample | 10 | 347 | -0.0026 | -0.8922 | -0.0134 | -0.0079 | -2.2873 |
| sec_mdna | out_of_sample | 10 | 351 | -0.0022 | -0.7768 | -0.0124 | -0.0054 | -1.0366 |
| sec_periodic | holdout_2026 | 1 | 90 | -0.0034 | -1.3023 | 0.0009 | -0.0014 | -0.5924 |
| sec_periodic | in_sample | 1 | 364 | -0.0014 | -1.4883 | 0.0003 | -0.0004 | -0.4883 |
| sec_periodic | out_of_sample | 1 | 363 | -0.0022 | -2.3988 | -0.0024 | -0.0007 | -0.8949 |
| sec_periodic | holdout_2026 | 5 | 90 | -0.0084 | -1.4619 | 0.0126 | 0.0032 | 0.7463 |
| sec_periodic | in_sample | 5 | 364 | -0.0006 | -0.3025 | 0.0037 | -0.0001 | -0.0654 |
| sec_periodic | out_of_sample | 5 | 363 | -0.0029 | -1.5328 | -0.0045 | -0.0009 | -0.5701 |
| sec_periodic | holdout_2026 | 10 | 90 | -0.0105 | -1.2209 | 0.0057 | 0.0048 | 0.7139 |
| sec_periodic | in_sample | 10 | 364 | -0.0033 | -1.1304 | 0.0061 | 0.0000 | 0.0134 |
| sec_periodic | out_of_sample | 10 | 363 | -0.0020 | -0.7069 | 0.0030 | 0.0005 | 0.2041 |
| sec_press_release | holdout_2026 | 1 | 92 | -0.0034 | -1.2057 | -0.0079 | -0.0053 | -1.4354 |
| sec_press_release | in_sample | 1 | 378 | -0.0024 | -2.2141 | 0.0007 | 0.0002 | 0.1105 |
| sec_press_release | out_of_sample | 1 | 379 | 0.0008 | 0.6736 | -0.0080 | -0.0032 | -2.3669 |
| sec_press_release | holdout_2026 | 5 | 92 | -0.0085 | -1.5598 | -0.0337 | -0.0179 | -2.2104 |
| sec_press_release | in_sample | 5 | 378 | -0.0005 | -0.2326 | -0.0023 | 0.0000 | 0.0020 |
| sec_press_release | out_of_sample | 5 | 379 | 0.0008 | 0.4289 | -0.0116 | -0.0068 | -2.8966 |
| sec_press_release | holdout_2026 | 10 | 92 | -0.0107 | -1.3142 | -0.0437 | -0.0229 | -2.0800 |
| sec_press_release | in_sample | 10 | 378 | 0.0012 | 0.4059 | -0.0046 | -0.0008 | -0.1912 |
| sec_press_release | out_of_sample | 10 | 379 | -0.0006 | -0.2260 | -0.0054 | -0.0037 | -1.0406 |
| sec_risk | holdout_2026 | 1 | 49 | -0.0060 | -1.7111 | 0.0110 | 0.0007 | 0.2703 |
| sec_risk | in_sample | 1 | 220 | -0.0016 | -1.2730 | 0.0018 | -0.0002 | -0.1513 |
| sec_risk | out_of_sample | 1 | 184 | -0.0025 | -1.7610 | 0.0024 | 0.0008 | 0.7607 |
| sec_risk | holdout_2026 | 5 | 49 | -0.0175 | -2.0445 | 0.0369 | 0.0101 | 2.6479 |
| sec_risk | in_sample | 5 | 220 | -0.0004 | -0.1253 | 0.0128 | 0.0046 | 1.5891 |
| sec_risk | out_of_sample | 5 | 184 | -0.0057 | -1.9187 | 0.0019 | 0.0011 | 0.6916 |
| sec_risk | holdout_2026 | 10 | 49 | -0.0204 | -1.7886 | 0.0518 | 0.0150 | 2.0604 |
| sec_risk | in_sample | 10 | 220 | -0.0033 | -0.8236 | 0.0258 | 0.0111 | 2.5941 |
| sec_risk | out_of_sample | 10 | 184 | -0.0047 | -1.1294 | 0.0039 | -0.0000 | -0.0074 |

Announcement reaction (includes the actionable day; information content, **not tradable**), 1-day:

| source_group | split | n_events | mean_car | t_mean | spread_high_low | slope_per_z | t_slope |
|---|---|---|---|---|---|---|---|
| news | holdout_2026 | 67360 | -0.0009 | -1.0568 | 0.0036 | 0.0019 | 4.5986 |
| news | in_sample | 16943 | -0.0003 | -0.5808 | 0.0024 | 0.0012 | 3.2913 |
| news | out_of_sample | 16879 | -0.0002 | -0.2286 | 0.0014 | 0.0012 | 2.3565 |
| news_summary | holdout_2026 | 64861 | -0.0009 | -1.0509 | 0.0046 | 0.0022 | 5.0304 |
| news_summary | out_of_sample | 3848 | -0.0022 | -1.2678 | 0.0047 | 0.0024 | 2.2586 |
| sec_8k | holdout_2026 | 254 | -0.0038 | -1.4181 | 0.0041 | 0.0017 | 0.6006 |
| sec_8k | in_sample | 1170 | -0.0014 | -1.3427 | -0.0015 | 0.0005 | 0.4686 |
| sec_8k | out_of_sample | 1003 | 0.0023 | 1.6784 | -0.0017 | -0.0015 | -1.2628 |
| sec_mdna | holdout_2026 | 87 | -0.0032 | -0.5846 | -0.0041 | 0.0059 | 0.5781 |
| sec_mdna | in_sample | 347 | -0.0036 | -1.9360 | 0.0003 | 0.0010 | 0.4314 |
| sec_mdna | out_of_sample | 351 | 0.0015 | 0.6235 | -0.0014 | 0.0008 | 0.2508 |
| sec_periodic | holdout_2026 | 90 | -0.0032 | -0.6074 | -0.0165 | -0.0063 | -1.0040 |
| sec_periodic | in_sample | 364 | -0.0035 | -1.9689 | 0.0110 | 0.0035 | 2.0419 |
| sec_periodic | out_of_sample | 363 | 0.0014 | 0.5881 | -0.0015 | -0.0009 | -0.5265 |
| sec_press_release | holdout_2026 | 92 | -0.0102 | -1.4576 | -0.0014 | 0.0032 | 0.3168 |
| sec_press_release | in_sample | 378 | -0.0039 | -1.4026 | 0.0112 | 0.0054 | 1.3100 |
| sec_press_release | out_of_sample | 379 | 0.0056 | 1.7225 | 0.0039 | 0.0039 | 1.0729 |
| sec_risk | holdout_2026 | 49 | -0.0020 | -0.2459 | -0.0206 | -0.0023 | -0.2707 |
| sec_risk | in_sample | 220 | -0.0023 | -0.8877 | 0.0023 | 0.0019 | 0.9438 |
| sec_risk | out_of_sample | 184 | 0.0017 | 0.4841 | 0.0041 | 0.0008 | 0.2902 |

![IC](figures/ic_by_family.png)

Daily cross-sectional rank IC vs forward FF4 abnormal returns (Newey–West t):

| family | horizon | split | mean_ic | t_nw | ic_positive_share | n_dates | avg_names |
|---|---|---|---|---|---|---|---|
| combined | 1 | holdout_2026 | 0.0047 | 0.3027 | 0.5269 | 186 | 30.0000 |
| combined | 1 | in_sample | -0.0169 | -2.1776 | 0.4538 | 758 | 25.7296 |
| combined | 1 | out_of_sample | -0.0034 | -0.4112 | 0.5040 | 752 | 22.4242 |
| combined | 3 | holdout_2026 | -0.0020 | -0.0964 | 0.5054 | 184 | 30.0000 |
| combined | 3 | in_sample | -0.0230 | -2.2019 | 0.4736 | 758 | 25.7296 |
| combined | 3 | out_of_sample | 0.0051 | 0.4529 | 0.5093 | 752 | 22.4242 |
| combined | 5 | holdout_2026 | -0.0074 | -0.3080 | 0.4780 | 182 | 30.0000 |
| combined | 5 | in_sample | -0.0270 | -2.0730 | 0.4551 | 758 | 25.7296 |
| combined | 5 | out_of_sample | 0.0001 | 0.0050 | 0.4987 | 752 | 22.4242 |
| combined | 10 | holdout_2026 | -0.0228 | -0.7016 | 0.4859 | 177 | 30.0000 |
| combined | 10 | in_sample | -0.0231 | -1.2676 | 0.4446 | 758 | 25.7296 |
| combined | 10 | out_of_sample | -0.0066 | -0.3913 | 0.4973 | 752 | 22.4242 |
| finbert | 1 | holdout_2026 | 0.0023 | 0.1534 | 0.5161 | 186 | 30.0000 |
| finbert | 1 | in_sample | -0.0096 | -1.1118 | 0.4617 | 758 | 22.4551 |
| finbert | 1 | out_of_sample | -0.0144 | -1.3786 | 0.4853 | 680 | 18.6206 |
| finbert | 3 | holdout_2026 | -0.0017 | -0.0845 | 0.4891 | 184 | 30.0000 |
| finbert | 3 | in_sample | -0.0167 | -1.3945 | 0.4683 | 758 | 22.4551 |
| finbert | 3 | out_of_sample | -0.0267 | -1.8510 | 0.4662 | 680 | 18.6206 |
| finbert | 5 | holdout_2026 | -0.0040 | -0.1706 | 0.4780 | 182 | 30.0000 |
| finbert | 5 | in_sample | -0.0182 | -1.2064 | 0.4683 | 758 | 22.4551 |
| finbert | 5 | out_of_sample | -0.0247 | -1.4130 | 0.4559 | 680 | 18.6206 |
| finbert | 10 | holdout_2026 | -0.0217 | -0.6978 | 0.4915 | 177 | 30.0000 |
| finbert | 10 | in_sample | -0.0238 | -1.1933 | 0.4591 | 758 | 22.4551 |
| finbert | 10 | out_of_sample | -0.0335 | -1.4153 | 0.4412 | 680 | 18.6206 |
| lm | 1 | holdout_2026 | 0.0091 | 0.6099 | 0.5323 | 186 | 29.9731 |
| lm | 1 | in_sample | -0.0162 | -2.1714 | 0.4697 | 758 | 25.5158 |
| lm | 1 | out_of_sample | 0.0026 | 0.3051 | 0.5013 | 752 | 22.3777 |
| lm | 3 | holdout_2026 | 0.0107 | 0.5561 | 0.5109 | 184 | 29.9728 |
| lm | 3 | in_sample | -0.0230 | -2.3542 | 0.4512 | 758 | 25.5158 |
| lm | 3 | out_of_sample | 0.0205 | 1.7874 | 0.5372 | 752 | 22.3777 |
| lm | 5 | holdout_2026 | 0.0035 | 0.1435 | 0.5000 | 182 | 29.9725 |
| lm | 5 | in_sample | -0.0272 | -2.2732 | 0.4604 | 758 | 25.5158 |
| lm | 5 | out_of_sample | 0.0204 | 1.4259 | 0.5426 | 752 | 22.3777 |
| lm | 10 | holdout_2026 | -0.0074 | -0.2269 | 0.4915 | 177 | 29.9718 |
| lm | 10 | in_sample | -0.0239 | -1.4977 | 0.4604 | 758 | 25.5158 |
| lm | 10 | out_of_sample | 0.0235 | 1.2899 | 0.5612 | 752 | 22.3777 |
| news | 1 | holdout_2026 | 0.0049 | 0.3185 | 0.5323 | 186 | 30.0000 |
| news | 1 | in_sample | -0.0109 | -1.0783 | 0.4789 | 758 | 16.5528 |
| news | 1 | out_of_sample | -0.0019 | -0.1294 | 0.5018 | 283 | 18.3428 |
| news | 3 | holdout_2026 | -0.0021 | -0.1043 | 0.4946 | 184 | 30.0000 |
| news | 3 | in_sample | -0.0176 | -1.2939 | 0.4749 | 758 | 16.5528 |
| news | 3 | out_of_sample | -0.0176 | -0.9409 | 0.4982 | 283 | 18.3428 |
| news | 5 | holdout_2026 | -0.0087 | -0.3673 | 0.4725 | 182 | 30.0000 |
| news | 5 | in_sample | -0.0142 | -0.8400 | 0.4631 | 758 | 16.5528 |
| news | 5 | out_of_sample | -0.0202 | -0.8648 | 0.4876 | 283 | 18.3428 |
| news | 10 | holdout_2026 | -0.0227 | -0.7058 | 0.4859 | 177 | 30.0000 |
| news | 10 | in_sample | -0.0123 | -0.5282 | 0.4894 | 758 | 16.5528 |
| news | 10 | out_of_sample | -0.0352 | -0.9393 | 0.4806 | 283 | 18.3428 |
| news_summary | 1 | holdout_2026 | -0.0009 | -0.0591 | 0.5215 | 186 | 30.0000 |
| news_summary | 1 | in_sample |  |  |  | 0 |  |
| news_summary | 1 | out_of_sample | 0.0262 | 0.5525 | 0.5263 | 19 | 29.8947 |
| news_summary | 3 | holdout_2026 | -0.0221 | -1.0307 | 0.4837 | 184 | 30.0000 |
| news_summary | 3 | in_sample |  |  |  | 0 |  |
| news_summary | 3 | out_of_sample | 0.1046 | 1.6435 | 0.5263 | 19 | 29.8947 |
| news_summary | 5 | holdout_2026 | -0.0393 | -1.4679 | 0.4670 | 182 | 30.0000 |
| news_summary | 5 | in_sample |  |  |  | 0 |  |
| news_summary | 5 | out_of_sample | 0.0779 | 1.4420 | 0.6842 | 19 | 29.8947 |
| news_summary | 10 | holdout_2026 | -0.0654 | -1.8694 | 0.4237 | 177 | 30.0000 |
| news_summary | 10 | in_sample |  |  |  | 0 |  |
| news_summary | 10 | out_of_sample | 0.0478 | 1.0304 | 0.5789 | 19 | 29.8947 |

Daily tercile long–short spread of forward FF4 CAR (per day):

| family | horizon | split | mean_low | mean_mid | mean_high | spread_per_day | t_nw | n_dates |
|---|---|---|---|---|---|---|---|---|
| combined | 1 | holdout_2026 | 0.0000 | -0.0007 | 0.0003 | 0.0003 | 0.3320 | 186 |
| combined | 1 | in_sample | -0.0002 | -0.0000 | -0.0001 | 0.0000 | 0.0329 | 758 |
| combined | 1 | out_of_sample | -0.0001 | 0.0003 | -0.0000 | 0.0001 | 0.3243 | 752 |
| combined | 5 | holdout_2026 | 0.0002 | -0.0030 | 0.0015 | 0.0003 | 0.4325 | 182 |
| combined | 5 | in_sample | 0.0001 | -0.0000 | -0.0014 | -0.0003 | -1.1988 | 758 |
| combined | 5 | out_of_sample | -0.0007 | 0.0006 | -0.0002 | 0.0001 | 0.3485 | 752 |
| combined | 10 | holdout_2026 | 0.0010 | -0.0051 | 0.0018 | 0.0001 | 0.1441 | 177 |
| combined | 10 | in_sample | 0.0002 | -0.0001 | -0.0028 | -0.0003 | -1.1930 | 758 |
| combined | 10 | out_of_sample | -0.0004 | 0.0004 | -0.0004 | -0.0000 | -0.0327 | 752 |
| finbert | 1 | holdout_2026 | 0.0002 | -0.0010 | 0.0004 | 0.0003 | 0.3486 | 186 |
| finbert | 1 | in_sample | -0.0001 | -0.0002 | -0.0000 | 0.0001 | 0.3952 | 758 |
| finbert | 1 | out_of_sample | -0.0000 | -0.0002 | -0.0003 | -0.0003 | -0.7266 | 680 |
| finbert | 5 | holdout_2026 | -0.0002 | -0.0033 | 0.0021 | 0.0005 | 0.7810 | 182 |
| finbert | 5 | in_sample | -0.0002 | -0.0003 | -0.0007 | -0.0001 | -0.3153 | 758 |
| finbert | 5 | out_of_sample | -0.0002 | -0.0005 | -0.0018 | -0.0003 | -1.0079 | 680 |
| finbert | 10 | holdout_2026 | 0.0006 | -0.0052 | 0.0023 | 0.0002 | 0.2819 | 177 |
| finbert | 10 | in_sample | -0.0007 | -0.0003 | -0.0014 | -0.0001 | -0.2289 | 758 |
| finbert | 10 | out_of_sample | -0.0003 | -0.0003 | -0.0027 | -0.0002 | -0.8656 | 680 |
| lm | 1 | holdout_2026 | 0.0001 | -0.0013 | 0.0009 | 0.0008 | 0.9793 | 186 |
| lm | 1 | in_sample | 0.0000 | -0.0002 | -0.0002 | -0.0002 | -0.5964 | 758 |
| lm | 1 | out_of_sample | -0.0002 | 0.0003 | 0.0001 | 0.0003 | 0.9337 | 752 |
| lm | 5 | holdout_2026 | 0.0000 | -0.0038 | 0.0025 | 0.0005 | 0.8582 | 182 |
| lm | 5 | in_sample | 0.0001 | 0.0000 | -0.0014 | -0.0003 | -1.3372 | 758 |
| lm | 5 | out_of_sample | -0.0018 | 0.0014 | 0.0000 | 0.0004 | 1.4153 | 752 |
| lm | 10 | holdout_2026 | -0.0012 | -0.0021 | 0.0010 | 0.0002 | 0.4111 | 177 |
| lm | 10 | in_sample | 0.0006 | 0.0001 | -0.0030 | -0.0004 | -1.6562 | 758 |
| lm | 10 | out_of_sample | -0.0024 | 0.0018 | 0.0003 | 0.0003 | 1.2295 | 752 |
| news | 1 | holdout_2026 | 0.0000 | -0.0009 | 0.0005 | 0.0004 | 0.5611 | 186 |
| news | 1 | in_sample | -0.0002 | 0.0002 | -0.0000 | 0.0002 | 0.4002 | 758 |
| news | 1 | out_of_sample | 0.0003 | 0.0010 | 0.0002 | -0.0001 | -0.1940 | 283 |
| news | 5 | holdout_2026 | 0.0004 | -0.0034 | 0.0017 | 0.0003 | 0.4401 | 182 |
| news | 5 | in_sample | 0.0006 | -0.0006 | -0.0000 | -0.0001 | -0.3706 | 758 |
| news | 5 | out_of_sample | 0.0021 | 0.0033 | 0.0014 | -0.0001 | -0.3405 | 283 |
| news | 10 | holdout_2026 | 0.0006 | -0.0049 | 0.0020 | 0.0001 | 0.2316 | 177 |
| news | 10 | in_sample | 0.0007 | -0.0002 | -0.0006 | -0.0001 | -0.4016 | 758 |
| news | 10 | out_of_sample | 0.0052 | 0.0045 | 0.0028 | -0.0002 | -0.5132 | 283 |
| news_summary | 1 | holdout_2026 | -0.0001 | -0.0001 | -0.0002 | -0.0000 | -0.0207 | 186 |
| news_summary | 1 | in_sample |  |  |  |  |  | 0 |
| news_summary | 1 | out_of_sample | -0.0004 | -0.0005 | 0.0022 | 0.0026 | 1.1628 | 19 |
| news_summary | 5 | holdout_2026 | 0.0002 | -0.0003 | -0.0012 | -0.0003 | -0.4425 | 182 |
| news_summary | 5 | in_sample |  |  |  |  |  | 0 |
| news_summary | 5 | out_of_sample | -0.0034 | 0.0004 | 0.0041 | 0.0015 | 0.8877 | 19 |
| news_summary | 10 | holdout_2026 | 0.0010 | 0.0004 | -0.0037 | -0.0005 | -0.7286 | 177 |
| news_summary | 10 | in_sample |  |  |  |  |  | 0 |
| news_summary | 10 | out_of_sample | -0.0080 | 0.0110 | 0.0010 | 0.0009 | 0.7706 | 19 |
| sec | 1 | holdout_2026 | 0.0004 | -0.0011 | -0.0004 | -0.0009 | -0.9793 | 186 |
| sec | 1 | in_sample | -0.0001 | -0.0000 | -0.0001 | -0.0000 | -0.0062 | 758 |
| sec | 1 | out_of_sample | 0.0001 | -0.0001 | -0.0002 | -0.0002 | -0.6998 | 752 |
| sec | 5 | holdout_2026 | 0.0048 | -0.0042 | -0.0021 | -0.0014 | -2.0522 | 182 |
| sec | 5 | in_sample | -0.0001 | 0.0002 | -0.0017 | -0.0003 | -1.1314 | 758 |
| sec | 5 | out_of_sample | -0.0005 | -0.0007 | -0.0011 | -0.0001 | -0.4982 | 752 |
| sec | 10 | holdout_2026 | 0.0114 | -0.0071 | -0.0029 | -0.0014 | -2.1975 | 177 |
| sec | 10 | in_sample | -0.0002 | -0.0004 | -0.0037 | -0.0003 | -1.3666 | 758 |
| sec | 10 | out_of_sample | -0.0006 | -0.0017 | -0.0012 | -0.0001 | -0.2937 | 752 |
| tone_change | 1 | holdout_2026 | -0.0000 | -0.0007 | -0.0000 | 0.0000 | 0.0103 | 116 |
| tone_change | 1 | in_sample | -0.0002 | 0.0003 | -0.0005 | -0.0003 | -0.6223 | 468 |
| tone_change | 1 | out_of_sample | -0.0004 | -0.0003 | -0.0007 | -0.0003 | -0.6961 | 454 |
| tone_change | 5 | holdout_2026 | 0.0016 | -0.0027 | -0.0005 | -0.0004 | -0.5257 | 115 |
| tone_change | 5 | in_sample | 0.0004 | 0.0011 | -0.0017 | -0.0004 | -1.0589 | 468 |
| tone_change | 5 | out_of_sample | -0.0015 | -0.0004 | -0.0021 | -0.0001 | -0.3515 | 454 |

Incremental contribution, news vs SEC (FR-18; rows where both signals exist):

| horizon | split | n_obs | n_dates | r2_news_only | r2_sec_only | r2_joint | beta_news_joint | t_news_joint | beta_sec_joint | t_sec_joint | note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | in_sample | 9309 | 758 | 0.0000 | 0.0000 | 0.0000 | 0.0001 | 0.1605 | -0.0001 | -0.3499 |  |
| 1 | out_of_sample | 3453 | 291 | 0.0003 | 0.0000 | 0.0003 | -0.0010 | -1.0261 | 0.0001 | 0.2105 |  |
| 1 | holdout_2026 | 3832 | 186 | 0.0003 | 0.0002 | 0.0005 | 0.0016 | 0.9306 | -0.0004 | -0.7750 |  |
| 3 | in_sample | 9309 | 758 | 0.0000 | 0.0001 | 0.0001 | 0.0000 | 0.0246 | -0.0005 | -1.0170 |  |
| 3 | out_of_sample | 3453 | 291 | 0.0007 | 0.0003 | 0.0010 | -0.0030 | -1.6001 | 0.0007 | 0.9317 |  |
| 3 | holdout_2026 | 3806 | 184 | 0.0008 | 0.0007 | 0.0015 | 0.0048 | 1.7234 | -0.0013 | -1.5097 |  |
| 5 | in_sample | 9309 | 758 | 0.0000 | 0.0002 | 0.0002 | 0.0000 | 0.0147 | -0.0009 | -1.3657 |  |
| 5 | out_of_sample | 3453 | 291 | 0.0013 | 0.0009 | 0.0021 | -0.0051 | -2.1223 | 0.0014 | 1.5347 |  |
| 5 | holdout_2026 | 3777 | 182 | 0.0011 | 0.0011 | 0.0021 | 0.0071 | 2.0867 | -0.0021 | -1.8287 |  |
| 10 | in_sample | 9309 | 758 | 0.0001 | 0.0005 | 0.0006 | -0.0016 | -0.8042 | -0.0019 | -2.1617 |  |
| 10 | out_of_sample | 3453 | 291 | 0.0044 | 0.0031 | 0.0070 | -0.0140 | -4.0054 | 0.0040 | 3.1850 |  |
| 10 | holdout_2026 | 3709 | 177 | 0.0008 | 0.0024 | 0.0032 | 0.0088 | 1.6612 | -0.0046 | -2.6955 |  |

### 4b. Exploratory: headline vs publisher summary (Finnhub)

Added on 2026-11-28, **after** the primary results had been seen. Finnhub supplies a one- or two-sentence summary for most items from 2025-12-03 onward; each summary is scored separately (`news_summary`), in its own source group and signal family. It is **not** part of the pre-declared primary strategy, and because it covers almost only the 2026 holdout (already inspected) it is descriptive, not a confirmatory test.

Event study (tradable FF4 CAR, holdout 2026):

| source_group | horizon | n_events | mean_car | t_mean | spread_high_low | slope_per_z | t_slope |
|---|---|---|---|---|---|---|---|
| news | 1 | 66925 | -0.0007 | -1.7623 | 0.0001 | 0.0001 | 0.5828 |
| news_summary | 1 | 64426 | -0.0007 | -1.7432 | 0.0005 | 0.0002 | 1.0063 |
| news | 5 | 65204 | -0.0025 | -2.5129 | 0.0003 | 0.0002 | 0.4479 |
| news_summary | 5 | 62710 | -0.0025 | -2.5648 | -0.0003 | -0.0000 | -0.0631 |
| news | 10 | 63429 | -0.0045 | -2.9391 | 0.0010 | 0.0004 | 0.6147 |
| news_summary | 10 | 60940 | -0.0047 | -3.0521 | -0.0003 | 0.0001 | 0.1066 |

Daily rank IC, headline family `news` vs summary family `news_summary`:

| family | horizon | split | mean_ic | t_nw | ic_positive_share | n_dates | avg_names |
|---|---|---|---|---|---|---|---|
| news | 1 | holdout_2026 | 0.0049 | 0.3185 | 0.5323 | 186 | 30.0000 |
| news_summary | 1 | holdout_2026 | -0.0009 | -0.0591 | 0.5215 | 186 | 30.0000 |
| news | 1 | in_sample | -0.0109 | -1.0783 | 0.4789 | 758 | 16.5528 |
| news_summary | 1 | in_sample |  |  |  | 0 |  |
| news | 1 | out_of_sample | -0.0019 | -0.1294 | 0.5018 | 283 | 18.3428 |
| news_summary | 1 | out_of_sample | 0.0262 | 0.5525 | 0.5263 | 19 | 29.8947 |
| news | 3 | holdout_2026 | -0.0021 | -0.1043 | 0.4946 | 184 | 30.0000 |
| news_summary | 3 | holdout_2026 | -0.0221 | -1.0307 | 0.4837 | 184 | 30.0000 |
| news | 3 | in_sample | -0.0176 | -1.2939 | 0.4749 | 758 | 16.5528 |
| news_summary | 3 | in_sample |  |  |  | 0 |  |
| news | 3 | out_of_sample | -0.0176 | -0.9409 | 0.4982 | 283 | 18.3428 |
| news_summary | 3 | out_of_sample | 0.1046 | 1.6435 | 0.5263 | 19 | 29.8947 |
| news | 5 | holdout_2026 | -0.0087 | -0.3673 | 0.4725 | 182 | 30.0000 |
| news_summary | 5 | holdout_2026 | -0.0393 | -1.4679 | 0.4670 | 182 | 30.0000 |
| news | 5 | in_sample | -0.0142 | -0.8400 | 0.4631 | 758 | 16.5528 |
| news_summary | 5 | in_sample |  |  |  | 0 |  |
| news | 5 | out_of_sample | -0.0202 | -0.8648 | 0.4876 | 283 | 18.3428 |
| news_summary | 5 | out_of_sample | 0.0779 | 1.4420 | 0.6842 | 19 | 29.8947 |
| news | 10 | holdout_2026 | -0.0227 | -0.7058 | 0.4859 | 177 | 30.0000 |
| news_summary | 10 | holdout_2026 | -0.0654 | -1.8694 | 0.4237 | 177 | 30.0000 |
| news | 10 | in_sample | -0.0123 | -0.5282 | 0.4894 | 758 | 16.5528 |
| news_summary | 10 | in_sample |  |  |  | 0 |  |
| news | 10 | out_of_sample | -0.0352 | -0.9393 | 0.4806 | 283 | 18.3428 |
| news_summary | 10 | out_of_sample | 0.0478 | 1.0304 | 0.5789 | 19 | 29.8947 |

## 5. Strategy returns, benchmark comparison and risk

![equity](figures/equity_curves.png)

Primary strategy `combined_h5` vs SPY buy-and-hold:

| strategy | split | returns | annual_return | annual_vol | sharpe | max_drawdown | annual_turnover | hit_rate | ff_alpha_annual | ff_t_alpha | ff_beta_mkt_rf | ff_corr_spy |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| combined_h5 | in_sample | gross | -0.0443 | 0.0805 | -0.5222 | -0.2269 | 36.1425 | 0.5030 | -0.0367 | -0.9928 | -0.0285 | -0.1249 |
| combined_h5 | in_sample | net | -0.0671 | 0.0806 | -0.8217 | -0.2717 | 36.1425 | 0.4925 | -0.0608 | -1.6452 | -0.0286 | -0.1251 |
| combined_h5 | out_of_sample | gross | 0.0312 | 0.0826 | 0.4128 | -0.1010 | 36.4894 | 0.5120 | 0.0482 | 1.0518 | -0.1193 | -0.2284 |
| combined_h5 | out_of_sample | net | 0.0063 | 0.0826 | 0.1172 | -0.1201 | 36.4894 | 0.5080 | 0.0238 | 0.5197 | -0.1191 | -0.2278 |
| combined_h5 | holdout_2026 | gross | 0.1018 | 0.0965 | 1.0528 | -0.0854 | 28.6053 | 0.5357 | 0.1108 | 1.1821 | -0.1883 | -0.2171 |
| combined_h5 | holdout_2026 | net | 0.0803 | 0.0969 | 0.8454 | -0.0928 | 28.6053 | 0.5312 | 0.0913 | 0.9721 | -0.1910 | -0.2204 |
| combined_h5 | full_2019_2025 | gross | -0.0127 | 0.0814 | -0.1167 | -0.2378 | 36.2907 | 0.5068 | -0.0033 | -0.1128 | -0.0558 | -0.1570 |
| combined_h5 | full_2019_2025 | net | -0.0364 | 0.0815 | -0.4147 | -0.2845 | 36.2907 | 0.4991 | -0.0275 | -0.9439 | -0.0559 | -0.1569 |
| SPY_buy_and_hold | in_sample | benchmark | 0.1307 | 0.2254 | 0.6585 | -0.3372 |  | 0.5467 |  |  |  |  |
| SPY_buy_and_hold | out_of_sample | benchmark | 0.2300 | 0.1534 | 1.4262 | -0.1876 |  | 0.5739 |  |  |  |  |
| SPY_buy_and_hold | holdout_2026 | benchmark | 0.0219 | 0.1472 | 0.2209 | -0.1146 |  | 0.5000 |  |  |  |  |
| SPY_buy_and_hold | full_2019_2025 | benchmark | 0.1722 | 0.1978 | 0.9025 | -0.3372 |  | 0.5583 |  |  |  |  |
| SPY_buy_and_hold | walk_forward_oos_2020_2025 | benchmark | 0.1503 | 0.2074 | 0.7793 | -0.3372 |  | 0.5525 |  |  |  |  |
| SPY_buy_and_hold | walk_forward_holdout_2026 | benchmark | 0.0219 | 0.1472 | 0.2209 | -0.1146 |  | 0.5000 |  |  |  |  |

All specifications (net of costs), full 2019–2025 and out-of-sample:

| strategy | split | annual_return | sharpe | max_drawdown | annual_turnover | invested_share | ff_alpha_annual | ff_t_alpha |
|---|---|---|---|---|---|---|---|---|
| combined_h1 | full_2019_2025 | -0.0330 | -0.3565 | -0.2814 | 67.9608 | 0.9983 | -0.0232 | -0.7663 |
| combined_h10 | full_2019_2025 | -0.0224 | -0.2343 | -0.2386 | 25.9186 | 0.9943 | -0.0163 | -0.5259 |
| combined_h5 | full_2019_2025 | -0.0364 | -0.4147 | -0.2845 | 36.2907 | 0.9972 | -0.0275 | -0.9439 |
| finbert_h1 | full_2019_2025 | 0.0051 | 0.1016 | -0.1739 | 70.9806 | 0.9574 | 0.0129 | 0.4193 |
| finbert_h10 | full_2019_2025 | -0.0258 | -0.2648 | -0.2876 | 26.4036 | 0.9318 | -0.0266 | -0.8954 |
| finbert_h5 | full_2019_2025 | -0.0213 | -0.1881 | -0.2565 | 37.9396 | 0.9460 | -0.0138 | -0.4486 |
| lm_h1 | full_2019_2025 | -0.0284 | -0.3011 | -0.3309 | 67.6926 | 0.9972 | -0.0166 | -0.5606 |
| lm_h10 | full_2019_2025 | -0.0057 | -0.0283 | -0.2562 | 26.9795 | 0.9943 | 0.0026 | 0.0861 |
| lm_h5 | full_2019_2025 | -0.0128 | -0.1179 | -0.2906 | 36.5601 | 0.9972 | -0.0038 | -0.1357 |
| news_h1 | full_2019_2025 | -0.0053 | -0.0213 | -0.2797 | 60.6781 | 0.7318 | -0.0011 | -0.0375 |
| news_h10 | full_2019_2025 | 0.0022 | 0.0667 | -0.2134 | 18.4669 | 0.7330 | 0.0029 | 0.1007 |
| news_h5 | full_2019_2025 | -0.0131 | -0.1277 | -0.2722 | 28.1182 | 0.7330 | -0.0090 | -0.3136 |
| news_summary_h1 | full_2019_2025 | 0.0018 | 0.3206 | -0.0078 | 0.7438 | 0.0108 | 0.0017 | 0.8199 |
| news_summary_h10 | full_2019_2025 | 0.0031 | 0.6465 | -0.0033 | 0.1432 | 0.0057 | 0.0030 | 1.0843 |
| news_summary_h5 | full_2019_2025 | 0.0008 | 0.1289 | -0.0175 | 0.2801 | 0.0085 | 0.0006 | 0.2312 |
| sec_h1 | full_2019_2025 | -0.0600 | -0.6786 | -0.3957 | 59.4218 | 0.9892 | -0.0466 | -1.4530 |
| sec_h10 | full_2019_2025 | -0.0337 | -0.3631 | -0.2543 | 27.5548 | 0.9886 | -0.0235 | -0.7418 |
| sec_h5 | full_2019_2025 | -0.0431 | -0.4775 | -0.3200 | 36.1182 | 0.9886 | -0.0320 | -1.0158 |
| tone_change_h1 | full_2019_2025 | -0.0581 | -0.8339 | -0.3848 | 42.2901 | 0.5415 | -0.0557 | -2.0613 |
| tone_change_h10 | full_2019_2025 | -0.0426 | -0.5584 | -0.3811 | 17.5168 | 0.5284 | -0.0422 | -1.4474 |
| tone_change_h5 | full_2019_2025 | -0.0355 | -0.4775 | -0.3422 | 23.6941 | 0.5312 | -0.0334 | -1.1690 |
| uncertainty_h1 | full_2019_2025 | -0.0032 | -0.0053 | -0.2030 | 61.7556 | 0.9983 | -0.0054 | -0.1977 |
| uncertainty_h10 | full_2019_2025 | -0.0217 | -0.2547 | -0.2310 | 26.0340 | 0.9943 | -0.0264 | -0.9053 |
| uncertainty_h5 | full_2019_2025 | -0.0070 | -0.0558 | -0.2215 | 35.5656 | 0.9972 | -0.0100 | -0.3560 |
| combined_h1 | out_of_sample | -0.0072 | -0.0449 | -0.1538 | 64.7797 | 1.0000 | 0.0160 | 0.3259 |
| combined_h10 | out_of_sample | -0.0039 | -0.0064 | -0.1823 | 27.2768 | 1.0000 | 0.0135 | 0.2777 |
| combined_h5 | out_of_sample | 0.0063 | 0.1172 | -0.1201 | 36.4894 | 1.0000 | 0.0238 | 0.5197 |
| finbert_h1 | out_of_sample | 0.0070 | 0.1197 | -0.1019 | 66.5882 | 0.9043 | 0.0374 | 0.7327 |
| finbert_h10 | out_of_sample | -0.0350 | -0.3869 | -0.1460 | 26.1059 | 0.8537 | -0.0382 | -0.8276 |
| finbert_h5 | out_of_sample | -0.0082 | -0.0338 | -0.1434 | 37.2951 | 0.8803 | 0.0142 | 0.2742 |
| lm_h1 | out_of_sample | 0.0440 | 0.5431 | -0.1224 | 65.8522 | 1.0000 | 0.0639 | 1.3235 |
| lm_h10 | out_of_sample | 0.0319 | 0.4102 | -0.1819 | 27.6688 | 1.0000 | 0.0475 | 0.9392 |
| lm_h5 | out_of_sample | 0.0438 | 0.5564 | -0.1055 | 36.8757 | 1.0000 | 0.0571 | 1.2538 |
| news_h1 | out_of_sample | 0.0064 | 0.1513 | -0.0804 | 31.1457 | 0.3763 | 0.0109 | 0.4217 |
| news_h10 | out_of_sample | 0.0020 | 0.0654 | -0.0995 | 9.4307 | 0.3883 | 0.0043 | 0.1646 |
| news_h5 | out_of_sample | 0.0015 | 0.0548 | -0.0668 | 13.8869 | 0.3816 | 0.0054 | 0.2136 |
| news_summary_h1 | out_of_sample | 0.0043 | 0.4904 | -0.0078 | 1.7408 | 0.0253 | 0.0039 | 0.8183 |
| news_summary_h10 | out_of_sample | 0.0073 | 0.9898 | -0.0033 | 0.3351 | 0.0133 | 0.0068 | 1.0881 |
| news_summary_h5 | out_of_sample | 0.0018 | 0.1972 | -0.0175 | 0.6556 | 0.0199 | 0.0010 | 0.1712 |
| sec_h1 | out_of_sample | -0.0777 | -0.9073 | -0.2210 | 61.6214 | 1.0000 | -0.0550 | -1.1042 |
| sec_h10 | out_of_sample | -0.0331 | -0.3507 | -0.1756 | 28.4323 | 1.0000 | -0.0152 | -0.3004 |
| sec_h5 | out_of_sample | -0.0492 | -0.5637 | -0.1540 | 37.5741 | 1.0000 | -0.0313 | -0.6748 |
| tone_change_h1 | out_of_sample | -0.0631 | -0.9167 | -0.2196 | 48.7054 | 0.6037 | -0.0647 | -1.7020 |
| tone_change_h10 | out_of_sample | -0.0264 | -0.3572 | -0.2166 | 19.0892 | 0.5745 | -0.0257 | -0.6127 |
| tone_change_h5 | out_of_sample | -0.0308 | -0.4450 | -0.2056 | 26.5543 | 0.5851 | -0.0293 | -0.7939 |
| uncertainty_h1 | out_of_sample | 0.0261 | 0.3631 | -0.1000 | 61.9738 | 1.0000 | 0.0163 | 0.3629 |
| uncertainty_h10 | out_of_sample | -0.0252 | -0.2596 | -0.1691 | 27.3203 | 1.0000 | -0.0410 | -0.8143 |
| uncertainty_h5 | out_of_sample | -0.0313 | -0.3482 | -0.1667 | 36.6332 | 1.0000 | -0.0410 | -0.8650 |

Cost sensitivity of the primary strategy (total one-way cost per unit traded):

| one_way_cost_bps | split | annual_return | sharpe | max_drawdown |
|---|---|---|---|---|
| 0.0000 | in_sample | -0.0466 | -0.5532 | -0.2308 |
| 0.0000 | out_of_sample | 0.0286 | 0.3824 | -0.1030 |
| 0.0000 | holdout_2026 | 0.0990 | 1.0270 | -0.0862 |
| 0.0000 | full_2019_2025 | -0.0152 | -0.1475 | -0.2419 |
| 6.0000 | in_sample | -0.0671 | -0.8217 | -0.2717 |
| 6.0000 | out_of_sample | 0.0063 | 0.1172 | -0.1201 |
| 6.0000 | holdout_2026 | 0.0803 | 0.8454 | -0.0928 |
| 6.0000 | full_2019_2025 | -0.0364 | -0.4147 | -0.2845 |
| 15.0000 | in_sample | -0.0970 | -1.2203 | -0.3542 |
| 15.0000 | out_of_sample | -0.0262 | -0.2792 | -0.1784 |
| 15.0000 | holdout_2026 | 0.0528 | 0.5754 | -0.1026 |
| 15.0000 | full_2019_2025 | -0.0674 | -0.8125 | -0.3892 |
| 30.0000 | in_sample | -0.1449 | -1.8655 | -0.4781 |
| 30.0000 | out_of_sample | -0.0783 | -0.9284 | -0.2779 |
| 30.0000 | holdout_2026 | 0.0084 | 0.1338 | -0.1188 |
| 30.0000 | full_2019_2025 | -0.1170 | -1.4597 | -0.5825 |

Walk-forward (expanding window; specification chosen on past years only):

| test_period | train_window | chosen_spec | train_net_sharpe | n_eligible_specs | eligible_specs |
|---|---|---|---|---|---|
| 2020 | 2019-01-01..2019-12-31 | news_h10 | -0.5059 | 9 | combined_h1,combined_h10,combined_h5,news_h1,news_h10,news_h5,sec_h1,sec_h10,sec_h5 |
| 2021 | 2019-01-01..2020-12-31 | news_h1 | 0.9207 | 9 | combined_h1,combined_h10,combined_h5,news_h1,news_h10,news_h5,sec_h1,sec_h10,sec_h5 |
| 2022 | 2019-01-01..2021-12-31 | news_h10 | -0.0216 | 9 | combined_h1,combined_h10,combined_h5,news_h1,news_h10,news_h5,sec_h1,sec_h10,sec_h5 |
| 2023 | 2019-01-01..2022-12-31 | news_h10 | 0.0711 | 9 | combined_h1,combined_h10,combined_h5,news_h1,news_h10,news_h5,sec_h1,sec_h10,sec_h5 |
| 2024 | 2019-01-01..2023-12-31 | news_h10 | 0.0719 | 9 | combined_h1,combined_h10,combined_h5,news_h1,news_h10,news_h5,sec_h1,sec_h10,sec_h5 |
| 2025 | 2019-01-01..2024-12-31 | combined_h10 | -0.0449 | 6 | combined_h1,combined_h10,combined_h5,sec_h1,sec_h10,sec_h5 |
| holdout | 2019-01-01..2025-12-31 | combined_h10 | -0.2343 | 6 | combined_h1,combined_h10,combined_h5,sec_h1,sec_h10,sec_h5 |

| strategy | split | returns | annual_return | sharpe | max_drawdown | ff_alpha_annual | ff_t_alpha |
|---|---|---|---|---|---|---|---|
| walk_forward | walk_forward_oos_2020_2025 | gross | -0.0025 | 0.0193 | -0.2378 | 0.0006 | 0.0152 |
| walk_forward | walk_forward_oos_2020_2025 | net | -0.0246 | -0.2228 | -0.2936 | -0.0218 | -0.5959 |
| walk_forward | walk_forward_holdout_2026 | gross | -0.0242 | -0.1906 | -0.1127 | -0.0365 | -0.3440 |
| walk_forward | walk_forward_holdout_2026 | net | -0.0387 | -0.3376 | -0.1209 | -0.0513 | -0.4837 |
| SPY_buy_and_hold | walk_forward_oos_2020_2025 | benchmark | 0.1503 | 0.7793 | -0.3372 |  |  |
| SPY_buy_and_hold | walk_forward_holdout_2026 | benchmark | 0.0219 | 0.2209 | -0.1146 |  |  |

## 6. Statistical interpretation

* Of 96 IC estimates (family × horizon × split), 7 have |t| ≥ 1.96. With this many tests, a few significant results are expected by chance alone.
  * `combined` 5-day IC in_sample: -0.0270 (t = -2.07, 758 dates).
  * `combined` 5-day IC out_of_sample: +0.0001 (t = +0.01, 752 dates).
  * `news` 5-day IC in_sample: -0.0142 (t = -0.84, 758 dates).
  * `news` 5-day IC out_of_sample: -0.0202 (t = -0.86, 283 dates).
  * `sec` 5-day IC in_sample: -0.0293 (t = -2.03, 758 dates).
  * `sec` 5-day IC out_of_sample: -0.0043 (t = -0.30, 752 dates).
  * `finbert` 5-day IC in_sample: -0.0182 (t = -1.21, 758 dates).
  * `finbert` 5-day IC out_of_sample: -0.0247 (t = -1.41, 680 dates).
  * `lm` 5-day IC in_sample: -0.0272 (t = -2.27, 758 dates).
  * `lm` 5-day IC out_of_sample: +0.0204 (t = +1.43, 752 dates).
  * `uncertainty` 5-day IC in_sample: +0.0177 (t = +1.43, 758 dates).
  * `uncertainty` 5-day IC out_of_sample: +0.0051 (t = +0.36, 752 dates).
  * `tone_change` 5-day IC in_sample: -0.0410 (t = -1.63, 468 dates).
  * `tone_change` 5-day IC out_of_sample: -0.0241 (t = -1.06, 454 dates).
  * `news_summary` 5-day IC out_of_sample: +0.0779 (t = +1.44, 19 dates).
* Primary strategy net Sharpe in_sample: -0.82; FF4 alpha -6.08% per year (t = -1.65).
* Primary strategy net Sharpe out_of_sample: +0.12; FF4 alpha +2.38% per year (t = +0.52).
* Primary strategy net Sharpe holdout_2026: +0.85; FF4 alpha +9.13% per year (t = +0.97).
* Primary strategy net Sharpe full_2019_2025: -0.41; FF4 alpha -2.75% per year (t = -0.94).
* Statistical association (event study / IC) and tradable performance (backtest net of costs) are reported separately. A significant association does not imply a profitable strategy after costs.

## 7. Limitations

* **News coverage is uneven:** validated headlines exist for years 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026. Sources: Ashraq and FNSPID archives (2019–2023, date-only stamps; 11 tickers have nothing after 2020), Finnhub (from 2025-12-03; at most ~250 items per ticker-day, NVDA truncated on 81 days) and Yahoo RSS. **There is no free news for 2024-01 to 2025-11**, so news-based results for 2024–2025 rest on no news data. News is scored on headlines; article bodies are not scored.
* **Earnings-call transcripts (FR-02) are not included:** no source with confirmed licence terms was available. 8-K Item 2.02 press releases are used as a clearly labelled proxy, **not** transcripts.
* **Reddit (FR-04) is not included:** Reddit now requires approval before an API app can be created; a researcher access request was submitted on 2026-11-28 and is pending. Even with access, the official API does not provide 2019–2025 history.
* **Survivorship:** the universe is fixed at 2019 membership, but constituents acquired or delisted since (e.g. CELG, TWTR) have no free price history and could not be ranked or held. TSLA (not a 2019 member) is in the development subset by decision.
* **FinBERT CPU budget:** at most 6 evenly spaced 510-token windows per document (LM reads full text); 10-K/10-Q full text and Risk Factors are LM-only. INT8 quantisation was rejected after benchmarking.
* **Execution:** daily close-to-close prices only; tradable windows start at the close of the actionable day (conservative). Costs are assumptions; there is no market-impact model. Walk-forward specification switches are not charged extra transition costs beyond normal rebalancing turnover.
* **Small cross-section:** 30 stocks give at most 10 names per tercile; IC and quantile statistics are noisy.
* **Correction (2026-12-01), disclosed:** the portfolio rule is long the top third and short the bottom third. The configured quantile 0.3333333333 made 30 x q = 9.999999999, which was rounded down, so earlier runs held 9 names per side instead of 10. The rounding was fixed to match the pre-declared rule; it was found while documenting the system, after the earlier results had been seen. Results before the fix (net Sharpe -0.82 / +0.22 / +0.33) are recorded in PROJECT_STATUS.md for comparison.
* **Factor data** (Kenneth French) ends 2026-09-30, so FF4 statistics for the 2026 holdout stop there.

## 8. Reproducibility

```powershell
& C:\Users\PC\anaconda3\python.exe scripts\run_pipeline.py --stages silver gold evaluate signals backtest report
```

Run manifest with SHA-256 of every Silver/Gold dataset, package versions and config hash: `reports/run_manifest.json` (13 data files).
