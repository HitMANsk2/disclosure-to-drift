# Procurement checklist for the historical market sample

Request one CSV or Parquet extract under an existing institutional CRSP US Stock Database daily CIZ entitlement, or an authorized Sharadar archival sample with equivalent evidence. The deliverable is a five-issuer March 2019 reconciliation and one separate exit control.

## Securities and dates

Request UHS, SYN, PRTK, KAMN and VUZI as historically constituted, including all UHS common classes. Obtain permanent identifier values through an authorized delivery.

- [ ] For each listed class, supply the **March 28 and 29, 2019** official unadjusted USD closes and the total return from the first close to the second. Supply class rosters and independent capitalization as of March 29, with availability timestamps for the March 31 formation. For optional 20-session liquidity, extend daily price and volume coverage to March 4–29 inclusive.
- [ ] For SYN, supply Aug 9–13, 2018 prices, split terms and daily return across the one-for-35 split effective Aug 10. For KAMN, supply the Feb 18–Apr 11, 2019 dividend record, the verified ex-date and surrounding closes/return, and evidence of payment. The declared record date was March 19.
- [ ] For Red Hat common (RHT, CIK 0001087423), supply July 8–9, 2019, including the final pre-suspension close, cash merger terms, terminal return, effective date, and settlement date or explicit missing status. The independently documented entitlement is $190 per eligible share. Keep RHT outside the March cohort.

## Choose one provider route

| Delivery | Required tables and fields |
|---|---|
| **CRSP** | Daily CIZ security file with `PERMNO,DlyCalDt,DlyClose,DlyVol,DlyRet,DlyRetMissFlg,DlyPrevDt,DlyDelFlg` and unadjusted `DlyShrOut` in thousands, joined on PERMNO/date if delivered separately. Dated security history must include PERMNO, PERMCO, historical ticker and NCUSIP, issuer, share class/type, exchange, currency and effective dates. Include distributions, split factors and delisting records with the terms below. Identify the close source and whether the daily return already includes delisting proceeds. |
| **Sharadar direct or Nasdaq Data Link** | **Stocks / SEP** (`SHARADAR/SEP` on Nasdaq) with `ticker,date,closeunadj,close,closeadj,volume,lastupdated`. **TICKERS** must link permanent ticker ID, historical ticker, issuer/class, currency, exchange, related listings, inactive status and effective dates. **ACTIONS** must identify date, action, ticker, counterparty ticker and value, supplemented by the terms below. Request an authorized Prices export covering all three tables. Obtain separately evidenced class shares, official close basis, capitalization and reference total returns where the export lacks them. |

## Acceptance and permitted use

- [ ] Obtain a dated CIK-to-security crosswalk and complete common-class roster. For each class require outstanding count, measurement date, disclosure timestamp, units, adjustment basis, evidence of intervening issuance/repurchase/splits and basis-through date. Obtain independent class and issuer capitalization in USD, with session, source, vintage and precision. Preserve gaps for unpriced classes.
- [ ] Require event ID, sequence, security ID, type, ex/effective, record and payment dates as applicable, USD per entitled share, split/exchange ratio, successor ID, and delisting treatment. Require coverage of each tested interval, independent daily total-return references, interval start/end, units, rounding, and missing-value flags. Distinguish a verified no-event interval from an absent row.
- [ ] Confirm in writing that the license covers the named historical and inactive securities, intended users and research purpose, local storage, offline replay, permitted retention and sharing of derived outputs. Confirm any separate identifier or reference-data rights. Seek terms or an authorized sample before any purchase. Keep licensed rows in the ignored raw workspace and share derived results only as permitted.
- [ ] For each file record provider/table, edition, row-level availability or supported vintage, correction history, time zone, units, inclusive dates, retrieval time and SHA-256. Keep the sample within the specified windows. A modern corrected edition alone cannot establish March 2019 availability.

Use a private working directory for any acquired records. [Acquisition and reproduction guide](../../ACQUISITION.md)
