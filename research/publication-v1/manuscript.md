# From Financial Disclosures to Quantamental Equity Research

*Can growth improve on cash-flow persistence? Evidence from six historical SEC filing cohorts*

**Aaryan Kumar Behera** · Independent Researcher

Independent finance working paper · December 2026 · Public review edition

## Abstract

Across 900 issuer-vintages in six March cohorts, we test whether asset and revenue growth improve on last year's operating cash flow (CFO) as a forecast of the next four quarters. Of 150 issuers selected in March 2019, 42 could be scored. Mean absolute error was 18.79% of average anchor assets for persistence and 155.09% for growth-plus-CFO ordinary least squares (OLS). A frozen filename check contributed to unequal outcome coverage. In 268 of 273 direct 2019 period rejections, the other fiscal and registrant checks passed but the filename check failed. Scaled outcomes were available for 57 of 80 small issuers and 5 of 68 large issuers. The 42 paired issuers comprised 37 small and five large firms. After the vintage had been examined, correcting a dollars-versus-thousands error in one training observation reduced OLS error to 53.40%. Median regression reached 21.18% on the same exploratory comparison. Persistence had lower error on the measured sample. In a separate five-company assessment, incomplete share-class and price evidence prevented issuer-wide valuation.

## 1. Research question and related work

Growth has two plausible implications for operating cash flow (CFO). Higher sales can generate collections, while the receivables and inventory needed to support those sales can absorb cash. Dechow, Kothari and Watts (1998) model this timing through the operating cash cycle. Barth, Cram and Nelson (2001) find that separating accrual components helps explain subsequent cash flows in their sample. Neither result guarantees that two readily observed growth rates improve a forecast once the analyst knows the issuer's own CFO. This study tests that narrower proposition with filings available at each decision date.

The forecast objective also matters. Least squares assigns a quadratic cost to a miss, whereas an analyst evaluated on absolute error values a reduction of one dollar equally at any starting error. Koenker and Bassett (1978) give the conditional quantile formulation behind median regression. Huber (1964) motivates a loss that limits the influence of large residuals. Here these estimators answer a diagnostic question after an adverse original result. Revisiting the same evaluation vintage cannot supply a second independent test.

The contribution is a paired comparison that a reader can reconstruct down to its denominator, including the companies for which the question could not be scored. Growth must reduce MAE by at least 0.005 per dollar of anchor average assets, with a positive lower 95% bound on that reduction. Research protocols and results first appeared together in the development history. Their recorded specifications support replay. Independent time-stamped preregistration is unavailable. [Original protocol](../cfo-forecast-v1/protocol.md) · [Exploratory protocol](../cfo-robustness-v2/protocol.md)

## 2. What was knowable at formation?

Each March 31 from 2014 through 2019, the historical screen selects original Q1 10-K filings for the preceding December fiscal year. It requires US incorporation, one registrant, an eligible reported industry, a corroborated fiscal period and timely filing availability. It excludes financials, utilities and five original pilot issuers. Eligible issuers are deduplicated by CIK and ordered by a vintage-specific hash. Selection yields 150 per vintage, 900 issuer-vintages and 786 distinct CIKs. The 100 previously examined 2017 issuers are flagged within development. A current ticker or later outcome plays no part in selection. The population represented is eligible annual filers.

Let i index issuers and v the March formation year. A₀ and A₁ denote opening and closing total assets in the anchor annual filing. C denotes that year's consolidated CFO. Q₁ through Q₄ are standalone CFO for the quarters ending in June, September and December of v and March of v + 1. Each quantity is in USD before scaling. Suppressing i and v, define

> B = (A₀ + A₁) / 2,       x = C / B,       y = (Q₁ + Q₂ + Q₃ + Q₄) / B     (1)

The fixed anchor denominator B is observable when the forecast is formed. A positive denominator and all four comparable quarters are required for y. The test never converts an absent quarter into zero. A standalone quarter may come directly from its original filing or from the difference between comparable fiscal-year-to-date flows. The frozen parser requires the period date immediately before .xml in the instance filename. A name ending in that date followed by _htm.xml fails. Other checks cover fiscal metadata, registrant, consolidated scope and USD units. SEC bulk archives normalize period ends and round durations. Grid-based reconstruction leaves economic-perimeter and exact-context uncertainty, particularly around reorganizations.

The usable time is the end of the next SEC business day after the later of the acceptance date and filed date. A label matures when its last required disclosure is usable. For vintage v, a training row must come from an earlier vintage and mature strictly before April 1 of v in New York. The 2018 vintage's last target quarter had just ended at the March 2019 cutoff. None of its labels trained the 2019 model. The bulk releases are retrospective editions pinned by checksum. Accession-level timing reconstructs what could be known historically. [Cohorts](../cfo-forecast-v1/cohorts.json) · [Source receipts](../cfo-forecast-v1/sources.json) · [Extraction](../../src/cfo_panel.py)

![Figure 1. Complete scaled labels and matched evaluations in each cohort of 150](../../reports/figures/cfo-forecast-v1-coverage.svg)

## 3. Forecast design and robustness specifications

Persistence predicts the scaled outcome with the anchor observation. The historical median uses every measured, matured training label, including rows with incomplete growth predictors. Write T for that vintage's eligible training set and S for its subset with complete primary predictors. With R₀ and R₁ denoting prior and current annual revenue on the same selected tag, define

> P = x,       M = median of y in T,       a = A₁ / A₀ − 1,       r = R₁ / R₀ − 1     (2)

Earlier and current revenues come from the anchor disclosure and require positive prior revenue. For each predictor u in (x, a, r), clip both training and forecast inputs to the first and 99th percentiles of u in S. Subtract the mean of the clipped training values and divide by their population standard deviation to obtain z(u). The code omits columns with standard deviation at most 10⁻¹². The intercept remains unpenalized. With j indexing training rows,

> f(j; b) = b₀ + b₁ z(xⱼ) + b₂ z(aⱼ) + b₃ z(rⱼ)     (3)
> b<sub>OLS</sub> = arg min<sub>b</sub> Σ<sub>j in S</sub> [yⱼ − f(j; b)]².

The original primary fit requires 30 complete matured rows, full column rank and at least five rows per coefficient. Coefficients and transformations are re-estimated at each chronological cutoff. Other frozen V1 specifications use growth alone, add log assets and industry, or use fixed-penalty ridge with controls. The secondary earnings, profitability and working-capital specification had only 18 complete training rows for 2019 and abstained. [Original estimator](../../src/cfo_forecast.py)

V2 compares the original forecast with fits to the corrected training labels. For residual eⱼ = yⱼ − f(j; b), median regression minimizes the sum of absolute errors by linear programming. Huber regression starts at that solution and fixes its threshold from the median-fit training residuals e*. In the expressions below, MAD is the median absolute deviation about the residual median.

> b<sub>LAD</sub> = arg min<sub>b</sub> Σ |eⱼ|,       b<sub>H</sub> = arg min<sub>b</sub> Σ L<sub>d</sub>(eⱼ)     (4)
> L<sub>d</sub>(e) = e² / 2 if |e| ≤ d, and d (|e| − d / 2) otherwise.
>
> d = 1.345 × max(10⁻⁸, 1.4826 × MAD(e*)).

A separate OLS sensitivity clips only its training targets to their first and 99th percentiles. Evaluation targets stay untrimmed. Each fitted challenger also has a CFO-only counterpart using the same training and scored rows. This comparison isolates the incremental contribution of growth from the effect of fitting a slope and intercept to prior CFO. [Robust estimator](../../src/cfo_robustness.py) · [Robustness protocol](../cfo-robustness-v2/protocol.md)

## 4. Original chronological evaluation

V1 reserved 2019 after chronological development through 2018. At formation, 226 earlier labels had matured and 157 had complete primary training predictors. The regression produced 108 forecasts out of 150 issuers. Sixty-two issuers eventually had complete scaled labels. The intersection was 42. These are three different denominators. The loss comparison estimates performance conditional on a forecast and a comparable realized outcome.

For the N common scored rows, write eⱼ = forecastⱼ − yⱼ and Dⱼ = |e<sub>j,P</sub>| − |e<sub>j,C</sub>|, where P denotes persistence and C the challenger. A positive gain favors the challenger. Report errors in percentage points of average anchor assets by multiplying ratio-unit results by 100.

> MAE = Σ |eⱼ| / N,       RMSE = √(Σ eⱼ² / N),       gain = Σ Dⱼ / N     (5)

For inference, group all scored rows for issuer i and let Sᵢ be their sum of Dⱼ and nᵢ their count. For G distinct issuers, draw G issuers with replacement. If mᵢ is issuer i's multiplicity in a draw, compute

> gain* = (Σᵢ mᵢ Sᵢ) / (Σᵢ mᵢ nᵢ)     (6)

Use the 2.5th and 97.5th percentiles of 2,000 draws, seed 201901, with at least ten issuers. This preserves repeated-issuer dependence and row weighting. Forecasts stay fixed during resampling. Cameron and Miller (2015) explain why dependence within a group matters for inference. Here the bounds condition on the macroeconomic periods observed. They cannot estimate uncertainty across independent 2019-like regimes.

| Original primary comparison | Paired rows | MAE gain, pp | 95% issuer interval, pp |
|---|---:|---:|---:|
| Pooled 2014–2018 development | 128 | −25.99 | [−75.91, 59.27] |
| Reserved March 2019 vintage | 42 | −136.30 | [−168.00, −108.03] |

The historical median's 2019 MAE was 36.82%, persistence's was 18.79%, and original growth-plus-CFO OLS reached 155.09%. An error of 155.09% means an average absolute miss of $1.5509 per dollar of average anchor assets. Even a miss greater than the entire asset base is possible because small asset denominators magnify cash-flow ratios. In the 42 scored rows the median original OLS forecast was −79.80% of assets, against a median realization of −1.44%. The persistence forecast had a median of 1.14%. Persistence's Spearman correlation of 0.854 describes the ordering of subsequent scaled cash flows among measured issuers. A common asset denominator can contribute to this association. No security return enters the calculation. [V1 scorecard](../cfo-forecast-v1/results.json) · [Paired score verification](verify_claims.py)

## 5. Why did OLS miss, and did robust losses help?

Three observations accounted for 99.74% of the sum of squared training targets in the primary 2019 fit. This measures concentration of the response variable, not a decomposition of squared forecast errors. RMG Networks' annual statements and first subsequent Q1 printed amounts in thousands. The bulk observations carried those numbers as USD. Applying the documented multiplier only to the affected balances and flows changed average assets from $34,754 to $34,754,000 and forward CFO from −$4,238,420 to −$3,659,000. The target fell in magnitude from −121.9549 to −0.1053 times assets. Common scaling of the anchor amounts leaves its predictor ratios unchanged.

The other two extremes reflected genuine small denominators. OLB reported −$156,165 in forward CFO against $6,374.50 in average assets. Merilus reported −$5,998 against $1,070. Both remain in the main fits. After correction, the three cases still accounted for 94.04% of squared training targets. Excluding all three in an influence diagnostic gave 28.91% MAE. Such an exclusion could not justify selecting a model after seeing its loss. [Measurement evidence](../cfo-robustness-v2/measurement.md) · [Filing receipts](../cfo-robustness-v2/sources.json)

| March 2019, identical 42 issuers | MAE (% of assets) | RMSE (% of assets) | Spearman |
|---|---:|---:|---:|
| Persistence | 18.79 | 32.87 | 0.854 |
| Original growth + CFO OLS | 155.09 | 192.83 | 0.012 |
| Corrected OLS | 53.40 | 93.99 | 0.470 |
| Median regression | 21.18 | 37.58 | 0.776 |
| Huber regression | 21.57 | 38.10 | 0.729 |
| OLS with training-target winsorization | 20.40 | 35.51 | 0.792 |

The first two rows are the original comparison. The remaining four are exploratory refits scored on the same examined outcome vintage. Correcting measurement reduced the OLS loss substantially. Median regression matched the absolute-error objective but increased MAE by 2.40 points relative to persistence (95% interval for the increase, 0.16 to 4.68). Against its fitted CFO-only counterpart, adding growth increased MAE by 2.73 points (1.06 to 4.53).

On corrected development outcomes, median regression gained 30.03 points against persistence with an interval of −0.57 to 92.30. A CFO-only winsorized fit gained 0.57 points on 2019 with an interval of −0.29 to 1.76. V2 required a 0.50-point gain and a positive lower bound in both periods, plus incremental growth evidence. No growth specification met that rule. Gains use unrounded paired errors. [V2 estimates](../cfo-robustness-v2/results.json) · [Influence and sensitivity results](../cfo-robustness-v2/memo.md)

## 6. From an operating forecast to an underwriting decision

For March 2019, asset-scaled CFO was measurable for 139 of 150 issuers, revenue growth for 113 and operating profitability for 135. Each characteristic has its own peer denominator. The five detailed cards use the first five hash ranks. Their operating scenarios apply earlier matured persistence-error quantiles to anchor CFO/assets, calibrated on 208 distinct issuers in 2019. An analyst can ask whether working capital, investment or a change in business mix makes the historical range informative for this company. The range is unconditional and supplies no estimated equity weight. [Company cards](../company-assessment-v1/2019/cards.md) · [Assessment method](../company-assessment-v1/methodology.md)

Net debt was comparable for 12 issuers and capital intensity for 66. A versioned reconciliation recovered one CFO-to-earnings conversion ratio, raising coverage from 34 to 35. An unavailable debt line therefore matters twice: it limits the analyst’s assessment of financing risk and may prevent an enterprise-to-equity bridge. [Coverage diagnosis](../historical-market-validation-v1/fundamental-diagnostic.csv)

A DCF needs cash available to capital providers after reinvestment. Projecting operating CFO alone omits that bridge. The historical engine requires consistent USD scope and dates, verified positive CFO, earnings and EBIT for an eligible nonfinancial issuer, and a reconciled base free cash flow to the firm (F₀). With tax rate τ, operating depreciation and amortization DA, total capital expenditure K and change in operating working capital ΔW,

> F₀ = EBIT (1 − τ) + DA − K − ΔW     (7)

For positive F₀, five years of annual growth g and discount rate w, the continuing value starts with year-six FCFF growing at h. Growth must exceed −1 during both phases, w must be positive and h must be less than w. Enterprise value and common-equity residual follow

> Fₜ = F₀ (1 + g)<sup>t</sup>,       V(g) = Σ<sub>t=1…5</sub> Fₜ / (1 + w)<sup>t</sup> + F₅ (1 + h) / [(w − h)(1 + w)⁵]     (8)
> H = debt + preferred equity + noncontrolling interests − cash.
>
> V<sub>common</sub> = V(g) − H, when the residual is positive.

Reverse DCF holds w and h at their base-case assumptions and solves for the five-year growth rate g* from all-class observed equity capitalization E. A positive target EV and a bracketed root are required. An unpriced common class can therefore invalidate the inference even if the listed class traded.

> V(g*) − (E + H) = 0,       −0.75 ≤ g* ≤ 1     (9)

The terminal's session-only worksheet instead accepts assumed FCFF and optional assumed EV in USD millions. Its output is hypothetical. The five-company review covered eight common classes. Only one of UHS’s four common classes had a public trading market. None of the five had sufficient formation-time evidence for all-class capitalization. A separate Red Hat transaction established a $190 cash entitlement per eligible share, with no verified opening mark for a return. The public edition reports these aggregate findings. [Valuation implementation](../../src/company_valuation.py) · [Market evidence summary](../historical-market-validation-v1/summary.json)

## 7. Limits, replication and references

Of 600 scheduled 2019 quarters, 273 were rejected directly for period or registrant comparability and two through a prior year-to-date operand. In 268 of 273 direct rejections, the form, fiscal year, fiscal period, year-end and single-registrant checks passed but the filename check failed. Another 24 quarters had exit evidence across 11 issuers. The SEC began phasing in Inline XBRL for large accelerated U.S. GAAP filers for fiscal periods ending on or after June 15, 2019. Different filenames during that transition could explain part of the size disparity. Its causal contribution is unknown. [SEC phase-in schedule](https://www.sec.gov/newsroom/press-releases/2018-117)

Under the frozen rules, 64 issuers had four complete CFO quarters and 62 had a usable scale. Separately, a review found candidate CFO totals for 64 issuers missing a frozen outcome. Each requires accounting adjudication of period, scope and comparability across filings before inclusion in a separately versioned study. Losses remain unknown for 108 of the 150 issuers. Across six cohorts, 374 of 900 had scaled outcomes. [Quarter dispositions](../cfo-forecast-v1/quarter-coverage.json) · [Selection analysis](../cfo-forecast-v1/memo.md)

The revenue rule takes the first eligible same-tag annual pair. Twelve anchors had competing tags implying different growth rates. Four entered the 2019 primary training sample and none of the 42 scored issuers had this ambiguity at formation. Thus training coefficients may depend on the accounting scope even when the scored issuer's own growth is unambiguous. The last outcome quarter includes March 2020. One reserved vintage and a few development years cannot separate a persistent relation from a period-specific shock. A future study could freeze a new revenue definition and test it in an independently specified chronological sample. The 2021–2025 holdout remains closed.

### Reproducibility appendix

From the release root, run python research/publication-v1/verify_claims.py. Using released operands, the verifier reconstructs four standalone quarters for each of three influential cases. It checks cohort and prediction digests, chronological OLS forecasts, paired losses, ranks and issuer intervals. It checks full and CFO-only V2 coefficients against the training feature basis, loss objective and released predictions, allowing equivalent optima. Reconstructing the filings themselves requires pinned SEC archives. [Verification script](verify_claims.py) · [V1 forecast rows](../cfo-forecast-v1/predictions.csv) · [V2 forecast rows](../cfo-robustness-v2/predictions.csv) · [Source acquisition](../../ACQUISITION.md)

AI tools assisted with software implementation, testing and editorial preparation.

### References

Barth, M. E., D. P. Cram, and K. K. Nelson. 2001. Accruals and the Prediction of Future Cash Flows. *The Accounting Review* 76(1), 27–58. [DOI 10.2308/accr.2001.76.1.27](https://doi.org/10.2308/accr.2001.76.1.27)

Cameron, A. C., and D. L. Miller. 2015. A Practitioner’s Guide to Cluster-Robust Inference. *Journal of Human Resources* 50(2), 317–372. [DOI 10.3368/jhr.50.2.317](https://doi.org/10.3368/jhr.50.2.317)

Dechow, P. M., S. P. Kothari, and R. L. Watts. 1998. The relation between earnings and cash flows. *Journal of Accounting and Economics* 25(2), 133–168. [DOI 10.1016/S0165-4101(98)00020-2](https://doi.org/10.1016/S0165-4101(98)00020-2)

Huber, P. J. 1964. Robust Estimation of a Location Parameter. *The Annals of Mathematical Statistics* 35(1), 73–101. [DOI 10.1214/aoms/1177703732](https://doi.org/10.1214/aoms/1177703732)

Koenker, R., and G. Bassett, Jr. 1978. Regression Quantiles. *Econometrica* 46(1), 33–50. [DOI 10.2307/1913643](https://doi.org/10.2307/1913643)
