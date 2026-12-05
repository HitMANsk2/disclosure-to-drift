# Company assessment V1

**Use the cards to decide what to underwrite.** Each card shows an issuer's operating economics, its CFO persistence forecast, the measurements supporting its peer comparisons and the inputs still needed to value its equity. The engine estimates no investment weights or stock returns. [Five company cards](2019/cards.md) · Assessment table · [Machine-readable evidence](2019/assessments.json)

## Formation and selection

The sample uses March 31, 2019, New York end of day, the last formation in the frozen panel. The last regular trading session was Friday, March 29. All 150 original eligible 2019 issuers enter the cross-section, including those without a later CFO label, historical ticker or price. The five cards follow the first five original hash ranks. The hash uses only vintage and ten-digit CIK. The design supports each frozen 2014–2019 vintage separately. Its December-year-end US annual filers exclude financials, utilities and the original pilot issuers. This is a historical filing sample, not a census of traded securities. [Frozen cohort rules](../cfo-forecast-v1/protocol.md) · [Membership](../cfo-forecast-v1/cohorts.json)

Each characteristic percentile equals ascending average rank divided by the number of contemporaneous issuers with a comparable measurement. Ties share the average rank. A larger percentile means a larger raw characteristic, including for outflows, volatility, liabilities and accruals. Each result carries its own denominator. No common-completeness filter, outcome-based ordering or composite score is applied.

## Measurement

| Characteristic | Definition and accounting convention |
| --- | --- |
| Asset-scaled CFO and expectation | Annual consolidated operating cash flow / average opening and closing assets. The four-quarter forecast repeats this ratio. Its dollar equivalent is the anchor CFO. The forecast horizon is April through the following March. |
| Operating profitability | Annual operating income / average assets. |
| Growth | Annual revenue change relative to positive prior-year revenue using a comparable consolidated tag. Asset growth uses the positive opening asset balance. |
| Earnings quality | (CFO − consolidated net income) / average assets. Positive means cash generation exceeded accrual earnings. A working-capital release can produce this result. |
| Trade working-capital accruals | (Change in net trade receivables + change in inventory − change in accounts payable) / average assets. Missing components remain missing. |
| Leverage | Total liabilities / closing assets, using directly presented consolidated liabilities. This broad financing measure includes operating liabilities. |
| Cash stability | Sample standard deviation of the last three annual consolidated CFO totals shown in the anchor filing / the same anchor average assets. The oldest and newest periods must be two years apart with all three present. The latest total must agree with anchor CFO. This describes observed variation, including changes in company scale. |
| Uncertainty | For each earlier CIK keep the latest vintage with a complete label already public by formation. Compute realized scaled CFO minus persistence. At 30 or more unique issuers, add pooled historical error quantiles 10% and 90% to each forecast, then multiply by anchor average assets. The base case stays at persistence. These operating sensitivities are empirical, unconditional on industry, and have no guaranteed issuer-specific coverage. |
| Operating and free cash flow yields | Annual consolidated CFO / verified total common-equity cap. The separate PP&E-based FCF numerator deducts gross cash purchases of PP&E. It omits financing flows and acquisitions and can omit other reinvestment. Both yields can be negative. Neither is discounted as distributable equity cash. |
| Earnings yield and EV/EBIT | Income explicitly available to common shareholders / total common-equity cap. For EV use common cap + debt + preferred + NCI − cash. Require a sourced, complete same-anchor bridge, matched consolidated annual EBIT and positive EBIT. No proxy from operating income alone. |
| Scenario valuation | With positive common earnings and at least five **other** positive-P/E measured issuers in the same two-digit SIC group on the same date, apply the peers' 25th, 50th and 75th percentile P/E multiples to the issuer's common earnings. These are relative total equity values holding earnings fixed. Report no multiple-based estimate when inputs fall short. |

The 2019 calibration used 208 distinct historical issuers. Bear and bull shift the base case by −13.22 and +10.73 percentage points of anchor average assets. The current vintage's outcomes, later reporting exits and later model fits never enter a card. The historical error input uses V2's corrected first-reported measurement and the original label clock. For earlier formations containing RMG, the dollar correction follows the contemporaneous statement caption. Additional unverified dollar measures for that accession are withheld. [V2 measurement evidence](../cfo-robustness-v2/measurement.md)

## Filing evidence and missingness

The engine joins the frozen membership, V2 anchor balance and persistence fields, and V1 accession-level annual feature lineage. It verifies their hashes, registrant, fiscal end, original filing and availability clock. Every card links to its original accession. Supplemental fields come only from that accession in the verified Q1 Financial Statement Data Set, using unsegmented USD facts and matching statement presentation. The three annual cash observations are comparative disclosures as printed at formation. The SEC bulk data are retrospective editions of the original disclosures. [Pinned source editions](../cfo-forecast-v1/sources.json)

PP&E purchases require a nonnegative annual cash-flow face amount. A productive-assets tag qualifies as an alias only with an unambiguous fixed-asset purchase label. Net-of-disposal captions, conflicting amounts and separately identified productive-asset spending that could overlap or make the measure incomplete block the proxy. Free cash flow here is a PP&E-based research measure. A full capital-investment or equity-distribution assessment requires additional underwriting. The historical filing's undimensioned common-share facts are recorded separately as candidates; their presence alone does not establish all classes or a tradable price basis.

Missing means no qualifying input, incomparable indicates a scope, unit, sign or period conflict, and unavailable indicates an unmet calculation or market-evidence requirement. The JSON and CSV retain the reasons. Reporting flags use only information available at formation.

See [public acquisition and reproduction](../../ACQUISITION.md).
