"""Accession-level annual predictors and first-reported fiscal-quarter outcomes."""

import calendar
from datetime import date, datetime, timedelta
from math import isfinite
from pathlib import Path

from src.filing_panel import OPERATING_CASH, filing_panel
from src.financials import Fact, Statement, Unavailable
from src.issuer_cohort import filing_clock, instance_end
from src.issuer_filing_index import RELEASES, index_events, master_index
from src.sec_bulk import bulk_rows, cache_quarter
from src.sec_client import NY

REVENUE = (
    "Revenues",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
)
TRADE = ("AccountsReceivableNetCurrent", "InventoryNet", "AccountsPayableCurrent")
TAGS = {
    "ProfitLoss",
    "NetIncomeLoss",
    "NetIncomeLossAttributableToNoncontrollingInterest",
    *OPERATING_CASH,
    "Assets",
    "OperatingIncomeLoss",
    *REVENUE,
    *TRADE,
}
PERIODS = ("20170331", "20170630", "20170930", "20171231", "20180331")
FOCUS = ("Q1", "Q2", "Q3", "FY", "Q1")
DAY = timedelta(days=1)


def study_inputs(manifest: dict, raw: Path, user_agent: str | None = None) -> dict:
    """Join verified archives to frozen CIKs and retain as-filed numeric contexts."""
    ciks = {r["cik"] for r in manifest["issuers"]}
    filings, events, receipts = {}, [], {}
    for q in RELEASES:
        receipt = cache_quarter(q, raw / "fsds", user_agent)
        index, payload = master_index(q, raw / "edgar-index", user_agent)
        receipts[q] = {"fsds": receipt, "master": index}
        events.extend(index_events(payload, ciks))
        path = raw / "fsds" / receipt["sha256"]
        records = {
            r["adsh"]: {**r, "release": q, "facts": []}
            for r in bulk_rows(path, "sub")
            if r["cik"].zfill(10) in ciks and r["form"].startswith(("10-Q", "10-K"))
        }
        if filings.keys() & records.keys():
            raise ValueError("duplicate accession across SEC releases")
        for f in bulk_rows(path, "num", records.keys()):
            if (
                f["tag"] in TAGS
                and f["version"].startswith("us-gaap/")
                and f["uom"] == "USD"
                and not f["coreg"]
                and not f["segments"]
            ):
                records[f["adsh"]]["facts"].append(
                    {
                        k: f[k]
                        for k in ("tag", "version", "ddate", "qtrs", "uom", "value")
                    }
                )
        filings.update(records)
    return {"receipts": receipts, "events": events, "filings": filings}


def _start(end, qtrs):
    # SEC month-end/nearest-quarter reporting grid, never exact XBRL context dates.
    month = end.year * 12 + end.month - 3 * qtrs
    year, zero_month = divmod(month, 12)
    return date(year, zero_month + 1, 1)


def _cells(record, clock=filing_clock):
    cells, facts = [], []
    usable = clock(record)
    for f in record["facts"]:
        qtrs, end = int(f["qtrs"]), date.fromisoformat(f["ddate"])
        if end > date.fromisoformat(record["period"]) or qtrs not in range(5):
            continue
        if end.day != calendar.monthrange(end.year, end.month)[1]:
            continue
        start = _start(end, qtrs) if qtrs else None
        value = float(f["value"]) if f["value"] else None
        if value is None or not isfinite(value):
            continue
        bridge = f["tag"] in {
            "NetIncomeLoss",
            "NetIncomeLossAttributableToNoncontrollingInterest",
        }
        fact = Fact(
            record["cik"].zfill(10),
            f["tag"],
            start,
            end,
            value,
            record["adsh"],
            usable,
            "consolidated",
            bridge_verified=bridge,
        )
        facts.append(fact)
        cells.append(
            {
                **f,
                "concept": fact.concept,
                "start": str(start) if start else None,
                "end": str(end),
                "value": value,
                "bridge_verified": bridge,
            }
        )
    return cells, facts, usable


def _operand(value, facts, all_facts):
    return {
        "status": "available",
        "value": value,
        "cells": [i for i, f in enumerate(all_facts) if f in facts],
    }


def anchor_features(record: dict, receipt: dict, *, clock=filing_clock) -> dict:
    """Compute annual features on the SEC reporting grid with cell-level lineage."""
    end = date.fromisoformat(record["period"])
    start = date(end.year, 1, 1)
    prior = start - DAY
    cells, facts, usable = _cells(record, clock)
    acc, cik = record["adsh"], record["cik"].zfill(10)
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
    before = usable + timedelta(microseconds=1)
    (row,) = filing_panel(
        [
            {
                "cik": cik,
                "start": str(start),
                "end": str(end),
                "accession": acc,
                "original_accession": acc,
                "scope": "consolidated",
                "form": "10-K",
                "accepted": datetime.fromisoformat(record["accepted"])
                .replace(tzinfo=NY)
                .isoformat(),
                "filed": str(date.fromisoformat(record["filed"])),
                "next_sec_business_day": str(usable.date()),
                "source": {
                    "filing_url": base + record["instance"],
                    "index_url": base + acc + "-index.htm",
                    "retrieved_on": receipt["retrieved_at"][:10],
                    "extract_sha256": receipt["sha256"],
                },
                "facts": cells,
            }
        ],
        before,
    )
    view = Statement(facts, cik, "consolidated", before)
    features = row["features"]

    def get(tag, begin, finish):
        f = view.fact(tag, begin, finish)
        if f is None:
            raise KeyError(tag)
        return f

    def revenue():
        for tag in REVENUE:
            now = view.fact(tag, start, end)
            old = view.fact(tag, date(prior.year, 1, 1), prior)
            if now and old:
                if old.value <= 0:
                    raise Unavailable("nonpositive prior revenue")
                return _operand(now.value / old.value - 1, now.facts + old.facts, facts)
        raise KeyError("comparable total revenue")

    def scaled(metric):
        a, b = view.assets(prior), view.assets(end)
        avg = (a.value + b.value) / 2
        operands = a.facts + b.facts
        if metric == "asset_growth":
            return _operand(b.value / a.value - 1, operands, facts)
        if metric == "operating_profitability":
            op = get("OperatingIncomeLoss", start, end)
            return _operand(op.value / avg, operands + op.facts, facts)
        changes = []
        for tag in TRADE:
            current, previous = get(tag, None, end), get(tag, None, prior)
            operands += current.facts + previous.facts
            changes.append(current.value - previous.value)
        return _operand((changes[0] + changes[1] - changes[2]) / avg, operands, facts)

    for metric in (
        "revenue_growth",
        "operating_profitability",
        "trade_wc_accruals",
        "asset_growth",
    ):
        try:
            features[metric] = (
                revenue() if metric == "revenue_growth" else scaled(metric)
            )
        except (KeyError, Unavailable) as exc:
            features[metric] = {
                "status": "missing"
                if isinstance(exc, KeyError) or "missing" in str(exc)
                else "incomparable",
                "value": None,
                "reason": str(exc),
                "cells": [],
            }
    return row


def _period_record(records, index, grid=PERIODS):
    period = grid[index]
    matches = sorted(
        (
            r
            for r in records
            if r["period"] == period and r["form"] in ("10-Q", "10-K", "10-QT", "10-KT")
        ),
        key=lambda r: (r["accepted"], r["adsh"]),
    )
    if not matches:
        return None, "missing original filing"
    r = matches[0]
    if (len(matches) > 1 and matches[1]["accepted"] == r["accepted"]) or (
        r["fp"] != FOCUS[index]
        or r["fy"] != period[:4]
        or r["fye"] != "1231"
        or r["nciks"] != "1"
        or instance_end(r) != period
        or r["form"] != ("10-K" if FOCUS[index] == "FY" else "10-Q")
    ):
        return r, "incomparable fiscal period or registrant"
    return r, None


def _flow(record, metric, start, end, clock=filing_clock):
    _, facts, usable = _cells(record, clock)
    view = Statement(
        facts,
        record["cik"].zfill(10),
        "consolidated",
        usable + timedelta(microseconds=1),
    )
    op = view.flow(metric, start, end)
    if op is None:
        return None
    return {
        "value": op.value,
        "accession": record["adsh"],
        "release": record["release"],
        "accepted": datetime.fromisoformat(record["accepted"])
        .replace(tzinfo=NY)
        .isoformat(),
        "filed": date.fromisoformat(record["filed"]).isoformat(),
        "usable": usable.isoformat(),
        "cells": [
            {k: c[k] for k in ("tag", "version", "ddate", "qtrs", "uom", "value")}
            for c in record["facts"]
            if c["tag"] in {f.concept for f in op.facts}
            and c["ddate"] == end.strftime("%Y%m%d")
            and c["qtrs"] == str((end.month - start.month) // 3 + 1)
        ],
    }


def _absent_flow(record, metric, end, qtrs):
    scope_tags = (
        {"NetIncomeLoss", "NetIncomeLossAttributableToNoncontrollingInterest"}
        if metric == "ni"
        else OPERATING_CASH
    )
    if any(
        c["tag"] in scope_tags
        and c["ddate"] == end.strftime("%Y%m%d")
        and c["qtrs"] in qtrs
        and c["value"]
        for c in record["facts"]
    ):
        return "incomparable reporting scope for first-reported flow"
    return "missing first-reported flow"


def outcomes(
    records: list[dict],
    events: list[dict],
    *,
    grid=PERIODS,
    clock=filing_clock,
    metrics=("cfo", "ni"),
    flow=_flow,
    review_end="2018Q3",
) -> dict:
    """Reconstruct four fiscal quarters independently for CFO and consolidated NI."""
    periods = [_period_record(records, i, grid) for i in range(5)]
    known = {r["adsh"] for r in records}
    # Separate evidence of a reporting suspension from a delisting alone, or
    # deregistration of a security class while periodic issuer reports continue.
    exit_evidence = [
        e
        for e in events
        if e["form"].startswith("15-")
        and not any(
            f["form"] in ("10-K", "10-Q", "10-KT", "10-QT") and f["filed"] > e["filed"]
            for f in events
        )
    ]
    unlinked = [
        e
        for e in events
        if e["form"] in ("10-Q", "10-K", "10-KT", "10-QT")
        and e["accession"] not in known
    ]
    for i, (record, error) in enumerate(periods):
        if record and not error:
            end = date.fromisoformat(grid[i])
            filed = date.fromisoformat(record["filed"])
            if any(end <= date.fromisoformat(e["filed"]) <= filed for e in unlinked):
                periods[i] = (
                    record,
                    "incomparable: earlier unlinked periodic filing in EDGAR index",
                )
    series = {}
    for metric in metrics:
        quarters = []
        for i in range(1, 5):
            record, error = periods[i]
            end = date.fromisoformat(grid[i])
            start = _start(end, 1)
            item = {
                "start_grid": str(start),
                "end_grid": str(end),
                "value": None,
                "operands": [],
                "accession": record["adsh"] if record else None,
            }
            try:
                if error:
                    raise Unavailable(error)
                pos = flow(record, metric, start, end, clock)
                terms = []
                if pos is not None:
                    terms.append((1, pos))
                else:
                    yr = date(end.year, 1, 1)
                    pos = flow(record, metric, yr, end, clock)
                    if pos is None or yr == start:
                        raise Unavailable(
                            _absent_flow(
                                record, metric, end, {"1", str(end.month // 3)}
                            )
                        )
                    prev, prev_error = periods[i - 1]
                    if prev_error:
                        raise Unavailable(prev_error + " for prior YTD")
                    if clock(prev) > clock(record):
                        raise Unavailable("incomparable YTD publication order")
                    neg = flow(prev, metric, yr, start - DAY, clock)
                    if neg is None:
                        raise Unavailable(
                            _absent_flow(
                                prev,
                                metric,
                                start - DAY,
                                {str((start - DAY).month // 3)},
                            )
                            + " for prior YTD"
                        )
                    terms.extend(((1, pos), (-1, neg)))
                item.update(
                    value=sum(sign * op["value"] for sign, op in terms),
                    status="observed",
                    usable=max(op["usable"] for _, op in terms),
                    operands=[{**op, "sign": sign} for sign, op in terms],
                )
            except Unavailable as exc:
                reason = str(exc)
                item.update(
                    status="missing"
                    if reason.startswith("missing")
                    else "incomparable",
                    reason=reason,
                )
                if reason == "missing original filing":
                    filing = next(
                        (e for e in exit_evidence if e["filed"] <= str(end)), None
                    )
                    if filing:
                        item.update(
                            status="reporting_exit_evidence",
                            reason=f"Form 15 and no subsequent periodic filing through {review_end}",
                            exit_evidence=filing,
                        )
            quarters.append(item)
        complete = all(q["value"] is not None for q in quarters)
        series[metric] = {
            "value": sum(q["value"] for q in quarters) if complete else None,
            "usable": max(q["usable"] for q in quarters) if complete else None,
            "quarters": quarters,
        }
    series["filing_events"] = events
    return series
