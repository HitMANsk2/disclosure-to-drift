# Does robust estimation make growth useful for forecasting CFO?

**Retain prior CFO persistence as the benchmark. No growth model qualifies for the equity-ranking engine.** On 42 issuers in exploratory reuse of 2019, persistence beat every growth-plus-CFO challenger on MAE and had a Spearman rank correlation of 0.854. The primary median regression increased MAE by 2.40 percentage points of average assets (95% issuer-bootstrap interval for the increase, 0.16 to 4.68). Adding growth to a fitted CFO-only median regression increased MAE by 2.73 points (1.06 to 4.53). The required gain over persistence was 0.50 points with a positive lower confidence bound in both development and exploratory 2019. [Prespecified models and hurdle](protocol.md)

## Matched forecast results

MAE and RMSE are percentages of anchor average assets. The two out-of-sample R² columns compare squared errors against the historical median and prior CFO persistence on identical issuer-vintages. A positive MAE gain favors the challenger. Intervals resample CIKs 2,000 times, retaining all rows of each sampled issuer, conditional on the observed filing vintages. All fits used earlier vintages with four disclosed quarters before the forecast cutoff. The regressor set was prior asset-scaled CFO, asset growth and revenue growth. Each robust fit and its CFO-only counterpart used the same training rows. All scheduled fits with sufficient rows converged. [Forecasts for 900 issuer-vintages](predictions.csv) · [Coefficients, transformations, matched scores and intervals](results.json)

### Exploratory 2019 reuse · 42 issuers

| Forecast | MAE % | RMSE % | R² vs median | R² vs persistence | Spearman | MAE gain vs persistence, pp [95% CI] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Historical median | 36.82 | 65.47 | 0.000 | −2.968 | — | −18.04 [−33.33, −5.24] |
| Prior CFO persistence | **18.79** | **32.87** | 0.748 | 0.000 | **0.854** | 0.00 |
| Original V1 OLS | 155.09 | 192.83 | −7.675 | −33.422 | 0.012 | −136.30 [−168.00, −108.03] |
| OLS with corrected training label | 53.40 | 93.99 | −1.061 | −7.178 | 0.470 | −34.62 [−52.93, −18.10] |
| Median regression | 21.18 | 37.58 | 0.670 | −0.307 | 0.776 | −2.40 [−4.68, −0.16] |
| Huber regression | 21.57 | 38.10 | 0.661 | −0.344 | 0.729 | −2.78 [−5.31, −0.25] |
| Training-target winsorized OLS | 20.40 | 35.51 | 0.706 | −0.168 | 0.792 | −1.61 [−3.47, 0.24] |

Both evaluation-target versions agree in 2019. The ranked outcome is subsequent four-quarter CFO. Reuse of this examined vintage provides no fresh independent validation. The best point estimate among the fitted CFO-only sensitivities was 18.21% MAE for winsorized OLS. Its 0.57-point gain had a 95% interval of −0.29 to 1.76 and adds no evidence for a growth predictor.

### Pooled chronological development · 128 rows, 123 issuers

The frozen-target comparison retains the published V1 evaluation values, including the RMG error identified below. The accounting-correct comparison changes one evaluation value and scores every model on the same 128 rows. The revised target is untrimmed. Both comparisons use the same forecasts. The R², rank correlation and gain columns use the corrected evaluation.

| Forecast | Frozen MAE % | Frozen RMSE % | Corrected MAE % | Corrected RMSE % | R² vs median | R² vs persistence | Spearman | Corrected MAE gain, pp [95% CI] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Historical median | 166.91 | 1228.28 | 71.71 | 587.46 | 0.000 | 0.543 | −0.194 | 15.16 [−13.64, 69.69] |
| Prior CFO persistence | 181.71 | 1382.44 | 86.87 | 869.18 | −1.189 | 0.000 | 0.709 | 0.00 |
| Original V1 OLS | 207.70 | 1170.30 | 113.33 | 468.66 | 0.364 | 0.709 | 0.335 | −26.46 [−76.22, 58.30] |
| Corrected OLS | 159.31 | 1176.80 | 64.93 | 484.65 | 0.319 | 0.689 | 0.664 | 21.94 [−17.22, 94.75] |
| Median regression | 151.55 | 1197.85 | 56.84 | 529.97 | 0.186 | 0.628 | 0.716 | 30.03 [−0.57, 92.30] |
| Huber regression | 151.60 | 1198.27 | 56.90 | 530.98 | 0.183 | 0.627 | 0.714 | 29.97 [−0.53, 92.13] |
| Training-target winsorized OLS | 153.08 | 1200.29 | 58.50 | 536.89 | 0.165 | 0.618 | 0.721 | 28.37 [−1.72, 89.25] |

The primary model's gain on frozen targets was 30.17 points [−0.47, 92.48]. In the corrected evaluation, its gains were −0.16, +0.95 and +64.77 points in 2016, 2017 and 2018. Most of the pooled improvement came from 2018. Adding growth to the fitted CFO-only median model gained just 0.28 points in pooled development [−0.64, 1.22]. Neither development scorecard clears the uncertainty requirement.

## Three-case filing evidence

The frozen rule selects the largest three absolute targets among the 157 complete training rows available in March 2019. Each reconstruction uses two annual balance-sheet snapshots and the original Q1, half-year, nine-month, annual and next-Q1 cash-flow statements. Standalone quarters are half-year minus Q1, nine-month minus half-year, annual minus nine-month, then next Q1. All six accessions per issuer have one registrant, a December year-end, a face-statement consolidated USD CFO total, and no segment or co-registrant filter ambiguity in the selected facts. [Original submission URLs, hashes and accession map](sources.json) · [FSDS archive receipts](../cfo-forecast-v1/sources.json)

| Issuer (anchor vintage) | Opening / closing assets, USD | Four-quarter CFO / average assets, USD | V1 → verified ratio, times assets | Disposition |
| --- | ---: | ---: | ---: | --- |
| RMG Networks (2016) | 39,790,000 / 29,718,000 | −3,659,000 / 34,754,000 | −121.9549 → −0.1053 | Correct units |
| OLB Group (2015) | 7,784 / 4,965 | −156,165 / 6,374.50 | −24.4984 → −24.4984 | Retain |
| Merilus / Zendex (2015) | 1,117 / 1,023 | −5,998 / 1,070 | −5.6056 → −5.6056 | Retain |

**RMG.** The anchor balance sheet and cash-flow statement and the first Q1 cash-flow statement explicitly present thousands. The bulk grid carried the printed values as USD. V1 divided −$4,238,420 by $34,754. The annual CFO was −$11,443,000 and Q1 CFO was −$580,000. Half-year CFO was −$610,000, giving standalone Q2 of −$30,000. Q3, Q4 and next Q1 were −$1,168,000, −$644,000 and −$1,817,000. The original cash-flow captions include discontinued operations. Later comparative facts independently confirm the closing assets and Q1 CFO in dollars. The correction uses unit captions available with each original filing. All three model feature ratios are invariant to the common anchor scale. The corrected label first entered training in 2018. [Annual filing](https://www.sec.gov/Archives/edgar/data/1512074/0001398432-16-000497.txt) · [First Q1 filing](https://www.sec.gov/Archives/edgar/data/1512074/0001398432-16-000652.txt) · [Pre-fit measurement rule](measurement.md)

**OLB.** Closing assets equal liabilities of $21,728 plus equity of −$16,763. The next annual filing confirms operating outflows of $199,812 alongside financing inflows of $202,687. The small asset base and financing flows support the large ratio. **Merilus / Zendex.** The registrant name changes under the same CIK. Its subsequent annual filing carries the same $1,023 opening balance and prior-year operating outflow of $6,967. The half-year cash increase of $61,424 equals operating cash inflow, with zero reported investing and financing flows. The annual operating total reverses to −$3,077. The originals support keeping the signed quarters and the small denominator. This verifies reported amounts and reporting scope through the window. Business conditions could still change materially. [Zendex annual filing](https://www.sec.gov/Archives/edgar/data/1100734/0001548123-16-000494.txt) · [Quarterly operands and dates for all three cases](results.json)

### Influence on the 2019 OLS fit

Together the three cases accounted for 99.74% of squared training targets in V1 and 94.04% after the unit correction. With all rows retained, OLS MAE fell from 155.09% to 53.40%. The case-deletion refits below use the corrected training targets and refit predictor transformations. They score identical untouched 2019 outcomes. All main models retain both genuine extremes.

| Training case omitted for diagnosis | Full-fit leverage | Cook’s D before → after correction | Mean absolute forecast shift, pp | Refit MAE % |
| --- | ---: | ---: | ---: | ---: |
| RMG | 0.013 | 0.489 → 0.001 | 0.75 | 53.64 |
| OLB | 0.331 | 0.160 → 18.244 | 35.32 | 24.24 |
| Merilus / Zendex | 0.316 | 0.133 → 3.350 | 26.51 | 78.39 |
| All three | — | — | 28.26 | 28.91 |

OLB and Merilus exert influence in opposite directions on measured OLS error. Even the joint-deletion diagnostic had higher MAE than persistence. Per-vintage residuals, leverages, coefficients, deleted-case forecasts' mean and maximum shifts, MAE and RMSE are in the results file. [Influence diagnostics](results.json)

## Coverage and reproduction

The original screen selected 150 historical issuers per vintage, 900 issuer-vintages in all. It includes the known exploratory 2017 pilot. There were 374 scaled labels. The full-model mature training counts from 2014 through 2019 were 0, 0, 49, 88, 127 and 157. Matched counts were 0, 0, 39, 30, 59 and 42. In 2019, 108 anchors had common forecasts, 62 had scaled outcomes, and only 42 had both. Of 600 scheduled validation quarters, 275 received a period or registrant rejection. In 268 of 273 direct rejections, the other fiscal and registrant checks passed but the filename check failed. Another 24 quarters had reporting-exit evidence across 11 issuers. Small issuers account for 37 of the 42 matched rows under the original training-size cutoff. These figures limit inference about broader cross-sectional ranking. [V1 coverage and selection analysis](../cfo-forecast-v1/memo.md)

Recompute the paired scores with `python research/publication-v1/verify_claims.py` from the project root.
