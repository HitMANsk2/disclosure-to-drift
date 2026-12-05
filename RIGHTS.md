# Rights and source notes

The attributed edition credits Aaryan Kumar Behera, Independent Researcher. No project software license has been assigned. Publication approval is pending. Permission to redistribute third-party materials must be assessed independently of permission to publish the project. [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

| Material | Release treatment and basis |
|---|---|
| Original Python, tests, prose and issuer-cluster statistics | Include authored implementation and analysis, subject to the owner's confirmation of authority. The peer tables, forecasts and summary statistics were calculated in this study. |
| SEC material | Include accession identifiers, historical registrant names, dated numeric financial facts, necessary factual statement labels, retrieval URLs and SHA-256s. The FSDS contain as-filed registrant facts. SEC website reuse guidance, the US federal-work rule and the exclusion of facts from copyright have distinct scopes. No complete filing, issuer image, exhibit or raw archive is distributed. |
| Historical securities | Include issuer tickers and SEC CIKs for identification, source citations, project coverage counts and the cash merger term in public SEC filings. Withhold normalized security identifiers, settlement prices, 13F per-share estimates, class-price records, historical securities tables and third-party data samples. These source records involve private contributors and compilation rights. No CRSP or Sharadar extracts are included. |
| Charts and screenshots | Project-generated charts use the study's counts or losses. Two original screenshots illustrate the sanitized public terminal, including its factual financial data. No external photo, logo file, browser chrome, font program or upstream software package is shipped with these assets. |
| Manuscript | Original prose, summarized facts and results, bibliographic citations and links. The public PDF uses standard PDF font names. No journal article, licensed typeset page or third-party research figure is reproduced. |

Sources for the distinctions above include the [SEC reuse FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions), [SEC Financial Statement Data Sets](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets), [Copyright Office guidance on facts](https://www.copyright.gov/help/faq/faq-protect.html), [17 USC §§103 and 105](https://www.copyright.gov/title17/92chap1.html), [SEC description of settlement data](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data) and [CUSIP Global Services licensing guidance](https://www.cusip.com/services/license-fees.html).

## Dependency notices

The release declares direct package versions in requirements.txt. Users obtain the distributions from their maintainers. It contains no wheelhouse, vendored libraries, packaged runtime or container. Keep the exact upstream license files and applicable notices if subsequently distributing binaries, vendored source or a dependency bundle. That distribution would require a separate review of transitive and compiled components.

| Direct distributions | License family reported by the pinned distribution |
|---|---|
| pandas, SciPy, statsmodels, Altair | BSD-family. Scientific wheels may contain components under additional terms. |
| NumPy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| pytest, Ruff | MIT |
| requests, PyArrow, exchange-calendars, Streamlit | Apache-2.0 |

The installed distribution's license and notice files are the primary evidence for its exact component versions. The package licenses do not confer rights to any security databases. [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) · [Python package metadata specification](https://packaging.python.org/en/latest/specifications/core-metadata/#license-expression)
