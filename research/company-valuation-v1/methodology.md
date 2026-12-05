# Valuation and underwriting V1

The five cards reuse the original March 2019 formation and the first five frozen cohort ranks. Each includes Company Assessment V1's financial characteristics, risks, accession and operating CFO scenarios. A separate section measures balance-sheet capacity, sales and profitability trends and conditionally values the business. The full 150-issuer table retains every selected issuer. Cards · [Formation table](2019/formation.csv) · Coverage

## Operating and financing evidence

Annual revenue growth over two years uses the geometric rate across three consecutive positive December-year sales observations with a common revenue tag in the original filing. Operating margin equals operating income / sales for each year. Margin change is the difference between the newest and oldest annual margin. These comparative-period presentations were available at the anchor. Margin changes can be large for very small sales bases.

Cash conversion reuses the validated consolidated CFO / consolidated net income measure and its positive-income threshold of 1% of average assets. Capital intensity uses gross, supportable PP&E purchases / positive current sales. Cash / annual cash use is a constant-burn sensitivity before capex, debt service or financing. Debt measurement accepts a consolidated face-statement debt and capital-lease total, or directly presented current debt plus noncurrent long-term debt. The latter is a reported debt basis that can exclude separately presented leases. Conflicting totals or missing components leave debt unresolved. Cash and equivalents must be directly reported. Net debt is measured debt less cash and equivalents. A reported zero can support the calculation; an absent line cannot. Supplemental observations are restricted to undimensioned USD facts, the anchor accession and the relevant statement and fiscal end. [Underlying SEC archive receipts](../cfo-forecast-v1/sources.json)

For each operating measure, the local comparison uses medians of at least five other measured issuers in the same two-digit SIC group at formation. Denominators vary by metric. Industry medians on this small filing cohort have limited precision. The earlier peer equity scenario continues to require positive common earnings and at least five other positive-P/E priced peers.

## Market valuation and reverse expectations

The V1 snapshot gate verifies a complete common-class capitalization. The underwriting section conditions valuation yields on positive numerators. The original characteristics in each card retain signed historical amounts, including burn. EV equals common-equity capitalization plus debt, preferred equity and minority interests less cash. EV/EBIT requires the original reconciled operating earnings bridge, EV/sales also requires comparable positive sales, and EV/EBITDA additionally requires sourced operating depreciation and amortization. Banks and other financial SICs are outside this cohort and the industrial valuation domain.

The optional enterprise table requires `cik,anchor_accession,fiscal_end,currency,scope_verified,debt,preferred,nci,cash,ebit` with complete, dated, same-scope evidence. For a DCF also supply `fcff_verified,tax_rate,da,total_capex,delta_operating_wc`. The source must reconcile *total* reinvestment and operating working capital, including other material operating adjustments before attesting the bridge. The modeled convention is

```text
base FCFF = EBIT × (1 − normalized operating tax rate)
            + operating D&A − total capital expenditure − increase in operating working capital
```

The source implementation accepts assumptions with a JSON object keyed by ten-digit CIK. Each object names a `source` and zoned `known_at` timestamp for the assumption set, and three named objects, `bear`, `base` and `bull`, each with annual decimal `growth,wacc,terminal_growth`. Assumptions must have been available at formation. These are independent underwriting inputs. The accepted persistence forecast describes subsequent operating CFO and never substitutes for FCFF.

For qualifying positive earnings, CFO, EBIT and base FCFF, project five year-end cash flows at the scenario's constant growth rate. Discount the flows at WACC and add the year-five discounted Gordon terminal value, requiring WACC above terminal growth. Subtract net capital claims to obtain the common-equity residual. A nonpositive residual is preserved as a financing diagnostic. Common-equity value is withheld pending a recovery waterfall. The sensitivity grid varies base WACC by ±1 percentage point and terminal growth by ±0.5 point with operating growth fixed. The reverse DCF solves for five-year FCFF growth consistent with the observed positive EV, base WACC and terminal growth, within −75% to +100% annually. It is conditional on all those assumptions. No parameter was fitted to later prices, returns or realized CFO.

See [public acquisition and reproduction](../../ACQUISITION.md).
