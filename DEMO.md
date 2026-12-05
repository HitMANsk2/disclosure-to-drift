# Presenting the research

**GitHub description** — Point-in-time SEC equity research terminal for chronological cash-flow forecasting, fundamental underwriting and conditional valuation across 900 historical issuer-vintages.

## Two-minute demonstration

| Time | Action and narration |
|---|---|
| 0:00–0:20 | Open **Research overview**. “Six March cohorts start with 150 annual filers each. The question is whether growth helps forecast operating cash flow. Only 374 of the 900 issuer-vintages have a complete asset-scaled outcome.” |
| 0:20–0:45 | Open **Company research**, March 2019, Universal Health Services. Follow the accession and usable timestamp. “Its annual operating inflow was about $1.34 billion. Before underwriting recurrence, I would investigate receivables, payer mix and reinvestment needs.” |
| 0:45–1:00 | Open **Fundamental analysis** and select operating CFO / average assets. “UHS measures 12.17%, rank 111 of 139 measured issuers. Eleven selected companies lack this ratio. The percentile is descriptive.” |
| 1:00–1:30 | Open **Forecasting laboratory**, compare V1 and V2 for 2019. “Persistence had 18.79% MAE against 155.09% for original growth-plus-CFO on 42 issuers, 37 small and five large. The filename check contributed to that imbalance. Corrected OLS is still at 53.40%. The robust models reused a vintage we had already examined.” |
| 1:30–1:50 | Open **Valuation laboratory**. Point to the missing yields. Enter 10 as hypothetical FCFF in USD millions and vary WACC. “Only the enterprise-value sensitivity moves. Verified all-class capitalization and an FCFF bridge would be needed for an issuer-specific valuation.” |
| 1:50–2:00 | Open **Data integrity and provenance**. Show a source digest. “The offline verifier reconstructs the three cases’ quarterly CFO and checks robust coefficients against their training objectives and published predictions. My next evidence requirement is a dated market sample that covers inactive securities and all common classes.” |

![Public-edition UHS research card](reports/figures/research-terminal-company.png)

## Three CV bullets

- Constructed six historical SEC filing cohorts covering 900 issuer-vintages and 786 issuers, preserving filing availability, accession lineage, reporting exits and missing outcomes.
- Compared chronological four-quarter CFO forecasts using matched losses and issuer-clustered intervals. Verified a unit error in an influential training case and documented why growth-based challengers failed the economic hurdle.
- Built a seven-page Python research terminal linking underwriting cards, peer coverage, forecast diagnostics and conditional enterprise valuation. Withheld historical valuations when share-class or price evidence was incomplete.

## Interview questions

1. **Why select issuers using historical filings?** A current ticker list omits firms that exited or changed listings. The screen uses original Q1 annual filing metadata, deduplicates by CIK and hash-ranks eligible issuers before considering outcomes. It represents eligible filers, rather than every investable security.
2. **Where could a training label leak?** The following March quarter may have ended but its 10-Q may still be unpublished. Each training row requires four complete quarters and a last-operand availability timestamp before that vintage’s information cutoff.
3. **Why divide by anchor average assets?** Opening and closing assets put issuers on a common, observable scale. Tiny denominators can dominate squared loss. A shared denominator can also contribute to the rank association between target and forecast.
4. **Why could the OLS error exceed 100%?** The percentage refers to average assets. OLS trained against extreme scaled targets. Three rows accounted for 99.74% of squared primary training targets. That statistic measures the target distribution, not the fraction of forecast residuals explained.
5. **How did you distinguish a measurement error from an inconvenient observation?** Original RMG statements identified a thousands-versus-dollars mismatch affecting assets and a cash-flow operand. OLB and Merilus had genuinely small denominators. The corrected analysis retained those observations.
6. **What does the negative finding establish?** On 42 common 2019 rows, original growth-plus-CFO increased MAE by 136.30 points of anchor assets. The 21.18% median-regression error also exceeded persistence on exploratory reuse. This supports retaining persistence for these comparisons. Scaled outcomes were available for 57 of 80 small issuers and 5 of 68 large issuers. In 268 of 273 direct period rejections, the other fiscal and registrant checks passed but the filename check failed. The June 2019 Inline XBRL phase-in may explain part of the disparity. The 64 potentially recoverable issuers require separate accounting adjudication. The frozen rules leave losses unknown for all 108 issuers outside the paired comparison.
7. **Why might the uncertainty interval understate investment uncertainty?** Resampling CIKs keeps repeated issuer observations together. It conditions on fitted forecasts and the historical macro periods. It cannot infer performance across many economic regimes from one original validation vintage.
8. **What could invalidate a reported growth characteristic?** Two permitted XBRL revenue tags can represent different revenue scopes. Twelve anchors had competing growth rates. Four entered the 2019 fit. A separately versioned adjudication would preserve the original specification and findings.
9. **Why withhold a cash-flow yield even with one listed price?** Common-equity capitalization requires every relevant class on a comparable price and shares basis, known by formation. A listed UHS Class B mark does not establish values for its other three classes. A later filing does not repair the formation clock.
10. **Why use FCFF for the enterprise DCF?** Starting from after-tax operating earnings, add operating depreciation and deduct total capital expenditure and incremental operating working capital. Discount at WACC and reconcile net capital claims to common equity. CFO alone omits required reinvestment. Solving for implied growth requires an independently observed enterprise value and explicit discount and terminal assumptions.
