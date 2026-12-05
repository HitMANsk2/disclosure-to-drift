# Disclosure to Drift

**Aaryan Kumar Behera** · Independent Researcher

Would adding asset and revenue growth improve a fundamental analyst’s forecast of operating cash flow? This project follows 900 historical issuer-vintages from the annual filing available in March through the next four reported quarters. The seven-page research terminal lets readers inspect the same disclosures, forecasts and missing observations used in the working paper.

**Carrying forward CFO was the better forecast on the 42 matched March 2019 issuers.** Its mean absolute error was 18.79% of average anchor assets, against 155.09% for the original growth-plus-CFO regression. After the vintage had been examined, correcting a unit error reduced OLS error to 53.40%. Median regression reached 21.18% in the same exploratory comparison. The frozen filename check contributed to unequal coverage. Scaled outcomes were available for 57 of 80 small issuers and 5 of 68 large issuers. The 42 scored firms comprised 37 small and five large issuers. The comparison leaves the losses of the other 108 unknown. [Working paper](research/publication-v1/manuscript.pdf) · [Manuscript with linked evidence](research/publication-v1/manuscript.md)

## What a reviewer can inspect

- **Follow a filing into a forecast.** Select a company and vintage to see the accession, availability date, asset scale and measured peers. Issuers stay in the cohort when their target is missing.
- **Challenge the benchmark.** Compare persistence, OLS and robust losses on identical observations. The paper traces a unit error back to its filing and explains why two economically genuine extreme ratios were retained.
- **Underwrite a business.** Read five historical company assessments, review cash generation and reinvestment, and distinguish measured characteristics from assumptions in a session-only enterprise valuation worksheet. None of the five issuers has verified formation-time all-class capitalization.
- **Reproduce the comparison.** An independent verifier rebuilds the chronological primary forecasts and paired loss statistics from the frozen panels. All source and result files used by the terminal are named in its evidence register. [Verification script](research/publication-v1/verify_claims.py)

![Public-edition research overview showing cohort coverage and benchmark decision](reports/figures/research-terminal-overview.png)

AI tools assisted with software implementation, testing and editorial preparation.

## Run the terminal

From this directory with Python 3.14 (tested on 3.14.6):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/streamlit run terminal.py
```

Use the localhost URL printed by Streamlit. After dependency setup, the terminal runs offline. Browse 900 frozen issuer-vintages across 786 issuers. Select UHS in March 2019 to inspect its original filing, financial ratios, cash-flow scenarios and missing valuation inputs. The forecast page separates the original 2019 test from exploratory model comparisons. The valuation worksheet accepts session-only analyst assumptions. [Two-minute walkthrough and interview notes](DEMO.md)

## From a filing to an underwriting decision

```mermaid
flowchart LR
  A[Original 10-K and filing clock] --> B[Historical eligibility and hash selection]
  B --> C[Accession-linked financial features]
  C --> D[Four complete first-reported CFO quarters]
  D --> E[Matured labels at each March cutoff]
  E --> F[Expanding forecasts and paired losses]
  C --> G[Company and peer assessments]
  F --> G
  G --> H[Valuation conditional on verified inputs]
```

| Research question | Evidence | Limitation |
|---|---|---|
| Which issuers were eligible? | Six annual cohorts of 150 selected from historical SEC submissions, 2014–2019 | Calendar-year US filers passing the screen. Financials, utilities and the original pilots are excluded. |
| Which labels were measurable? | 374 complete asset-scaled outcomes out of 900. In 2019, 62 complete labels and 42 primary paired evaluations | In 268 of 273 direct 2019 period rejections, the other fiscal and registrant checks passed but the filename check failed. |
| Are the operating forecasts useful? | Original growth-plus-CFO increased 2019 MAE by 136.30 percentage points. Three observations explain 99.74% of squared primary training targets | Issuer resampling conditions on a single original validation vintage. Twelve anchors have competing revenue-tag growth rates. |
| Can the five historical companies be valued? | Zero of five issuer-wide capitalizations met the formation-time evidence requirements | Class coverage, share roll-forwards, price vintages and independent return evidence are incomplete. |

The June 2019 Inline XBRL phase-in for large accelerated U.S. GAAP filers offers a plausible explanation for part of the size disparity. Its causal contribution is unknown. A review identified 64 issuers with potentially recoverable outcomes. Each needs separate accounting adjudication before inclusion in a new version of the study. [SEC phase-in schedule](https://www.sec.gov/newsroom/press-releases/2018-117) · [Selection analysis](research/cfo-forecast-v1/memo.md)

## Reproduce the evidence

```sh
.venv/bin/python research/publication-v1/verify_claims.py
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
shasum -a 256 -c SHA256SUMS
```

The verifier checks cohort and prediction hashes, maturities, original OLS forecasts, paired scores and issuer-cluster intervals. It also reconciles four standalone CFO quarters per influential case and checks full and CFO-only V2 coefficients against the training feature basis, objective and released predictions, allowing equivalent optima. The two forecast CSVs and the cohort membership are the frozen study files. Setup pins the direct dependencies. Cross-platform binary reproducibility has yet to be established.

The public edition provides seven working pages. The market-validation pages present aggregate findings and source references. The security crosswalk, individual prices, holdings, raw market imports and private development history are omitted. No synthetic observations populate the research pages. [Data acquisition](ACQUISITION.md) · [Rights and software notices](RIGHTS.md)

The next research opportunity is to adjudicate competing revenue definitions in a separately versioned study and validate the five historical securities on an authorized, dated market sample. The 2021–2025 confirmatory holdout remains closed.
