# Does growth improve a forecast of operating cash flow?

**Decision. The frozen growth-plus-CFO model failed its CFO forecasting advancement hurdle on the measured sample. Retain prior CFO as the benchmark.** On the 42 matched 2019 validation issuers, mean absolute error was 18.79% of anchor average assets for persistence and 155.09% for growth plus prior CFO. The challenger increased error by 136.30 percentage points. The 95% issuer-bootstrap interval for the increase was 108.03 to 168.00 points. The prespecified requirement was an improvement of at least 0.50 points with a positive lower confidence bound. [Frozen protocol](protocol.md) · [Model fits, matched statistics and intervals](results.json)

## Chronological evidence

We selected 150 eligible Q1 annual filings in each of six vintages, comprising 900 issuer-vintages and 786 distinct CIKs. Selection used historical filing metadata. The 100 known exploratory 2017 filings are explicitly flagged within the 150 that year. The same automatic FSDS accounting rules apply throughout, including explicitly presented, signed CFO components. Reviewed V2 issuer exceptions were outside this extraction tier. The 2017 figures below describe this study's cohort and extraction. [Cohort membership and selection counts](cohorts.json)

At March 31 each year, the target was consolidated CFO over the following April–March, scaled by average assets in the anchor annual filing. Every complete label retains all four original quarter accessions, its signed operands and the time the last required disclosure became usable. The scaled target was available for 374 of 900 rows. In 2019, models trained on the 226 matured labels from 2014–2017 subject to their own feature requirements. Growth plus CFO had 157 complete training rows. At the 2019 forecast date, the 2018 vintage's final target quarter had only just ended.

| Forecast vintage | Scaled labels / 150 | Matured training labels | Primary paired N | Persistence minus challenger MAE, pp |
| --- | ---: | ---: | ---: | ---: |
| 2014 | 72 | 0 | 0 | — |
| 2015 | 52 | 0 | 0 | — |
| 2016 | 56 | 72 | 39 | −2.48 |
| 2017, includes exploratory pilot | 46 | 124 | 30 | −6.64 |
| 2018 | 86 | 180 | 59 | −51.37 |
| **2019 validation** | **62** | **226** | **42** | **−136.30** |

Across the 128 development forecasts for which persistence and the primary challenger could both be evaluated, the challenger increased MAE by 25.99 points. The interval for the increase was −59.27 to 75.91 points, resampling all rows of each of the 123 distinct issuers together. Poor average performance appeared before validation, with substantial uncertainty across these few years. [Coverage by vintage](../../reports/figures/cfo-forecast-v1-coverage.svg) · [Paired error differences and uncertainty](../../reports/figures/cfo-forecast-v1-improvement.svg)

## 2019 validation on identical issuers

MAE and RMSE are expressed as percentages of anchor average assets. Out-of-sample R² compares squared error with the historical median forecast on the same 42 issuers. Spearman measures cross-sectional ordering of future CFO. The single vintage's constant median forecast has no rank correlation.

| Forecast | MAE | RMSE | OOS R² | Spearman |
| --- | ---: | ---: | ---: | ---: |
| Historical median | 36.82% | 65.47% | 0.000 | — |
| Prior CFO persistence | **18.79%** | **32.87%** | **0.748** | **0.854** |
| Asset and revenue growth OLS | 144.98% | 183.53% | −6.858 | −0.299 |
| Growth + prior CFO OLS | 155.09% | 192.83% | −7.675 | 0.012 |
| Growth + CFO, size and industry OLS | 339.06% | 424.57% | −41.055 | −0.093 |
| Ridge with size and industry | 290.57% | 365.14% | −30.105 | −0.079 |

The growth-plus-CFO model produced 108 forecasts across the 150 validation anchors. Only 42 could be scored. Persistence and the historical median each had 62 scorable forecasts before matching. The secondary specification that also required prior earnings, operating profitability and trade working-capital accruals had only 18 complete validation-training rows and abstained. No validation labels were used to choose a penalty, change a sample, or fit transformations.

**Why the errors can exceed 100%.** Among the 157 primary training rows, median forward CFO was 8.72% of average assets. The most extreme ratio was −121.95 times average assets, corresponding to −$4,238,420 of forward CFO against $34,754 in anchor average assets. The three largest absolute target ratios accounted for 99.74% of the sum of squared *training targets*. This describes the target distribution, not a decomposition of fitted residuals. The protocol clips predictors using training percentiles and leaves real targets untrimmed. A squared-error fit under these conditions can produce very poor typical forecasts. On the 42 matched validation rows, median realized CFO was −1.44% of assets, median persistence was 1.14%, and median growth-plus-CFO was −79.80%. These post-evaluation diagnostics did not alter the models.

## Coverage and interpretation

Of 600 scheduled 2019 issuer-quarters, 290 supplied comparable CFO. Fiscal-period or registrant comparability blocked 275, including two missing comparable prior-YTD operands. Five were accounting-scope gaps, five lacked an original filing, one lacked a flow, and 24 had Form 15 exit evidence across 11 issuers. In 268 of 273 direct rejections, the form, fiscal year, fiscal period, year-end and single-registrant checks passed but the instance filename failed the period-date suffix requirement. Only 64 issuers had four complete CFO quarters, and two of those lacked a usable asset denominator. The frozen screen also excludes non-December fiscal years, financials and utilities. [Quarter dispositions across all vintages](quarter-coverage.json)

Scaled outcomes were available for 57 of 80 small issuers and 5 of 68 large issuers. Two selected issuers lacked a size classification. The SEC’s June 2019 Inline XBRL phase-in for large accelerated U.S. GAAP filers may have contributed through changes in filename conventions. The size of that effect is unknown. Separately, candidate CFO totals for 64 issuers missing a frozen outcome require accounting adjudication in a new version before use. [SEC phase-in schedule](https://www.sec.gov/newsroom/press-releases/2018-117)

The 2019 label sample tilted toward small issuers. Median closing assets were $48.65 million among labeled issuers and $1.88 billion among unlabeled issuers with measured size. Relative to the $691.0 million training size cutoff, persistence/challenger MAE was 21.1%/165.6% for 37 small matched issuers and 1.7%/77.6% for five large ones. The challenger lost in each of seven represented first-digit SIC groups. The two largest matched groups had 15 issuers (SIC 2) and 11 (SIC 7); the other five had one to seven each. Sector estimates are correspondingly imprecise. Issuer resampling captures cross-sectional uncertainty conditional on this validation vintage, whose final quarter includes March 2020. [Subgroup estimates and available sample sizes](results.json)

**Forecasting implication.** On the 42 matched issuers, persistence had lower CFO forecast error than the growth-plus-CFO model. A subsequent development-only experiment could compare a prespecified robust-loss estimator against persistence and separately assess coverage by the asset denominator. The examined 2019 vintage would remain a reported validation result. A claim of generalization for a new specification would require fresh chronological evidence.

Recompute the paired scores with `python research/publication-v1/verify_claims.py` from the project root.
