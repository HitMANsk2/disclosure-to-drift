"""Build accession-linked forecast rows from pinned historical quarterly archives."""

import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from zipfile import ZipFile

import pandas as pd

from src.cfo_vintages import (
    PROTOCOL_SHA,
    RAW,
    RELEASES,
    ROOT,
    STUDY,
    YEARS,
    vintage_clock,
)
from src.financials import Unavailable
from src.issuer_coverage_v2 import CONT, DISC, SUBTOTAL, component_flow
from src.issuer_filing_index import index_events
from src.issuer_prediction import TAGS, _flow, anchor_features, outcomes
from src.sec_bulk import TABLE_KEYS, bulk_rows
from src.sec_client import read_snapshot

OUT = ROOT / "data/processed/cfo-forecast-v1"


def selected_rows(path, table, accessions):
    """Stream only selected accession rows from the SEC's unquoted TSV layout."""
    keys = {a.encode() for a in accessions}
    with (
        ZipFile(path) as z,
        z.open(table + ".txt") as member,
        io.BufferedReader(member, 1 << 20) as stream,
    ):
        fields = stream.readline().decode("utf-8-sig").rstrip("\r\n").split("\t")
        if fields[0] != "adsh" or not TABLE_KEYS[table].issubset(fields):
            raise ValueError("unknown FSDS table format")
        for line in stream:
            if line.partition(b"\t")[0] in keys:
                yield dict(
                    zip(fields, line.decode().rstrip("\r\n").split("\t"), strict=True)
                )


def release_data(q, receipts, ciks):
    path = RAW / "fsds" / receipts["fsds"]["sha256"]
    with path.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != path.name:
            raise ValueError("changed FSDS release")
    rows = {
        r["adsh"]: {**r, "release": q, "facts": [], "presentation": []}
        for r in bulk_rows(path, "sub")
        if r["cik"].zfill(10) in ciks and r["form"].startswith(("10-Q", "10-K"))
    }
    possible = set()
    for c in selected_rows(path, "num", rows):
        if (
            c["tag"] in TAGS
            and c["version"].startswith("us-gaap/")
            and c["uom"] == "USD"
            and not c["coreg"]
            and not c["segments"]
        ):
            rows[c["adsh"]]["facts"].append(
                {k: c[k] for k in ("tag", "version", "value", "uom", "qtrs", "ddate")}
            )
            if c["tag"] == DISC:
                possible.add(c["adsh"])
    if possible:
        for r in selected_rows(path, "pre", possible):
            if (
                r["stmt"] == "CF"
                and r["inpth"] == "0"
                and r["tag"] in {CONT, DISC, SUBTOTAL}
            ):
                rows[r["adsh"]]["presentation"].append(
                    {k: r[k] for k in ("version", "tag", "line", "report", "plabel")}
                )
    idx = read_snapshot(RAW / "edgar-index", receipts["master"]["sha256"])
    return rows, index_events(idx, ciks, extra_forms=("N-8A", "N-CSR"))


def supported_flow(record, metric, start, end, clock):
    result = _flow(record, metric, start, end, clock)
    if result or metric != "cfo" or not record["presentation"]:
        return result
    bridged = component_flow(record, record, start, end)
    if not bridged:
        return None
    return {
        "accession": record["adsh"],
        "value": float(bridged[0]),
        "release": record["release"],
        "filed": record["filed"],
        "usable": clock(record).isoformat(),
        "accepted": record["accepted"],
        "method": "signed face components",
        "cells": bridged[1],
        "presentation": record["presentation"],
    }


def grid_for(year):
    return tuple(f"{year}{suffix}" for suffix in ("0331", "0630", "0930", "1231")) + (
        f"{year + 1}0331",
    )


def build_panel():
    cohorts = json.loads((STUDY / "cohorts.json").read_bytes())
    if (
        cohorts["protocol_sha256"] != PROTOCOL_SHA
        or hashlib.sha256((STUDY / "protocol.md").read_bytes()).hexdigest()
        != PROTOCOL_SHA
    ):
        raise ValueError("cohort or protocol freeze mismatch")
    sources = json.loads((STUDY / "sources.json").read_bytes())
    if tuple(sources) != RELEASES:
        raise ValueError("source window mismatch")
    filings, events = defaultdict(list), defaultdict(list)
    members = {y: cohorts["vintages"][str(y)]["issuers"] for y in YEARS}
    for q in RELEASES:
        ciks = {
            r["cik"] for y in YEARS if f"{y}q1" <= q <= f"{y + 1}q3" for r in members[y]
        }
        rows, ev = release_data(q, sources[q], ciks)
        for r in rows.values():
            filings[r["cik"].zfill(10)].append(r)
        for e in ev:
            events[e["cik"]].append(e)
    OUT.mkdir(parents=True, exist_ok=True)
    panel = []
    gaps = defaultdict(Counter)
    with (OUT / "lineage.jsonl").open("w") as ledger:
        for year in YEARS:
            cutoff = f"{year + 1}0930"
            for member in members[year]:
                cik = member["cik"]
                records = [
                    r
                    for r in filings[cik]
                    if f"{year}q1" <= r["release"] <= f"{year + 1}q3"
                    and r["filed"] <= cutoff
                ]
                acc = member["adsh"]
                r = next(f for f in records if f["adsh"] == acc)
                anchor = anchor_features(
                    r, sources[r["release"]]["fsds"], clock=vintage_clock
                )
                fs = anchor["features"]
                a = fs["average_assets_usd"]["value"]
                cfo = fs["operating_cash_flow_usd"]["value"]
                bridge = None
                if cfo is None and r["presentation"]:
                    try:
                        bridge = supported_flow(
                            r,
                            "cfo",
                            date(year - 1, 1, 1),
                            date(year - 1, 12, 31),
                            vintage_clock,
                        )
                    except Unavailable:
                        bridge = None
                    if bridge:
                        cfo = bridge["value"]
                es = [
                    e
                    for e in events[cik]
                    if f"{year}-01-01" <= e["filed"] <= str(date.fromisoformat(cutoff))
                ]
                targets = outcomes(
                    records,
                    es,
                    grid=grid_for(year),
                    metrics=("cfo",),
                    clock=vintage_clock,
                    flow=supported_flow,
                    review_end=f"{year + 1}Q3",
                )["cfo"]
                quarters = targets["quarters"]
                fund = [
                    e
                    for e in es
                    if e["form"] == "N-8A"
                    and any(
                        f["form"] == "N-CSR" and f["filed"] >= e["filed"] for f in es
                    )
                    and not any(
                        f["form"] in ("10-K", "10-Q") and f["filed"] > e["filed"]
                        for f in es
                    )
                ]
                for quarter in quarters:
                    if quarter.get("reason") == "missing original filing" and any(
                        e["filed"] <= quarter["end_grid"] for e in fund
                    ):
                        quarter.update(
                            status="reporting_perimeter_change",
                            reason="switch to investment-company filings",
                        )
                    gaps[year][quarter.get("reason", "observed")] += 1
                if targets["usable"] and not (
                    member["usable"] < targets["usable"] < "2021"
                ):
                    raise ValueError("invalid label availability")
                ni = fs["net_income_usd"]["value"]
                row = {
                    "vintage": year,
                    "cik": cik,
                    "name": member["name"],
                    "sic": member["sic"],
                    "industry": member["sic"].zfill(4)[0],
                    "anchor_accession": acc,
                    "anchor_usable": member["usable"],
                    "exploratory_2017": member["exploratory_2017"],
                    "average_assets": a,
                    **{
                        k: fs[k]["value"]
                        for k in (
                            "closing_assets_usd",
                            "asset_growth",
                            "revenue_growth",
                            "operating_profitability",
                            "trade_wc_accruals",
                        )
                    },
                    "cash": cfo / a if cfo is not None and a else None,
                    "income": ni / a if ni is not None and a else None,
                    "forward_cfo_usd": targets["value"],
                    "target": targets["value"] / a
                    if targets["value"] is not None and a
                    else None,
                    "label_usable": targets["usable"],
                    "observed_quarters": sum(
                        q["status"] == "observed" for q in quarters
                    ),
                    "exit_quarters": sum(
                        q["status"] == "reporting_exit_evidence" for q in quarters
                    ),
                    "perimeter_quarters": sum(
                        q["status"] == "reporting_perimeter_change" for q in quarters
                    ),
                }
                panel.append(row)
                ledger.write(
                    json.dumps(
                        {
                            "vintage": year,
                            "cik": cik,
                            "anchor": anchor,
                            "anchor_cfo_bridge": bridge,
                            "quarters": quarters,
                            "events": es,
                        },
                        allow_nan=False,
                    )
                    + "\n"
                )
    df = pd.DataFrame(panel)
    df.to_csv(OUT / "panel.csv", index=False)
    (STUDY / "quarter-coverage.json").write_text(json.dumps(gaps, indent=2) + "\n")
    return df


if __name__ == "__main__":
    build_panel()
