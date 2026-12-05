"""Exploratory coverage and prediction replay of reviewed 2016–18 original filings."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from src.financials import Unavailable
from src.issuer_cohort import filing_clock
from src.issuer_prediction import (
    DAY,
    FOCUS,
    PERIODS,
    _flow,
    _period_record,
    _start,
    study_inputs,
)
from src.issuer_study import TARGETS, issuer_observations, summarize
from src.sec_client import timestamp

TOTAL = "NetCashProvidedByUsedInOperatingActivities"
CONT = TOTAL + "ContinuingOperations"
DISC = "CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations"
SUBTOTAL = "NetCashProvidedByUsedInDiscontinuedOperations"
ROOT = Path(__file__).resolve().parents[1]


def _unique(cells, key, tag):
    matches = [c for c in cells if c[key] == tag]
    values = {Decimal(str(c["value"])) for c in matches if c["value"] not in ("", None)}
    if len(values) > 1 or any(not v.is_finite() for v in values):
        raise Unavailable("ambiguous or nonfinite fact")
    return (values.pop(), matches) if values else None


def original_period(proof: dict, cik: str, end: date, form: str, focus: str) -> bool:
    """Validate original issuer, date, fiscal year, form and reporting calendar."""
    expected = {
        "EntityCentralIndexKey": cik,
        "DocumentPeriodEndDate": str(end),
        "DocumentType": form,
        "DocumentFiscalPeriodFocus": focus,
        "DocumentFiscalYearFocus": str(end.year),
        "CurrentFiscalYearEndDate": "--12-31",
        "AmendmentFlag": "false",
    }
    return proof["cik"] == cik and all(
        proof["dei"].get(k) == [v] for k, v in expected.items()
    )


def _xml_flow(proof, metric, start, end):
    cells = [
        c
        for c in proof["cells"]
        if c["start"] == str(start)
        and c["end"] == str(end)
        and c["unit"] == "USD"
        and c["context"]
        and c["namespace"].startswith(
            ("http://fasb.org/us-gaap/", "http://xbrl.us/us-gaap/")
        )
    ]
    direct = _unique(cells, "concept", TOTAL if metric == "cfo" else "ProfitLoss")
    if direct or metric == "cfo":
        return direct
    parent = _unique(cells, "concept", "NetIncomeLoss")
    nci = _unique(cells, "concept", "NetIncomeLossAttributableToNoncontrollingInterest")
    if parent and nci and len({c["namespace"] for c in parent[1] + nci[1]}) == 1:
        return parent[0] + nci[0], parent[1] + nci[1]
    return None


def component_flow(record: dict, proof: dict, start: date, end: date):
    """Accept explicit signed CFO components from distinct rows of the same cash-flow statement."""
    if proof["release"] != record["release"]:
        raise ValueError("bridge presentation and facts belong to different releases")
    quarters = (end.month - start.month) // 3 + 1
    if (
        quarters not in range(1, 5)
        or start != _start(end, quarters)
        or date.fromisoformat(record["period"]) != end
    ):
        return None
    cells = [
        c
        for c in record["facts"]
        if c["ddate"] == end.strftime("%Y%m%d")
        and c["qtrs"] == str(quarters)
        and c["uom"] == "USD"
        and c["version"].startswith("us-gaap/")
        and not c.get("segments")
        and not c.get("coreg")
    ]
    left, right = _unique(cells, "tag", CONT), _unique(cells, "tag", DISC)
    if not left or not right:
        return None
    versions = {f["version"] for f in left[1] + right[1]}
    if len(versions) != 1:
        return None
    tables = defaultdict(dict)
    for row in proof["presentation"]:
        if row["version"] in versions:
            tables[row["report"]][row["tag"]] = int(row["line"])
    if not any(
        {CONT, DISC, SUBTOTAL} <= set(t) and t[CONT] < t[DISC] < t[SUBTOTAL]
        for t in tables.values()
    ):
        return None
    return left[0] + right[0], left[1] + right[1]


def _face_flow(proof, metric, start, end):
    if str(end) != str(date.fromisoformat(proof["period"])) or start != date(
        end.year, 1, 1
    ):
        return None
    f = proof["lines"]
    if (
        sum(f[k] for k in ("operating", "investing", "financing", "fx"))
        != f["closing"] - f["opening"]
    ):
        raise ValueError("printed cash statement fails roll-forward")
    if metric == "cfo":
        value = f["operating"]
    elif (
        "consolidated_income" in f
        and f["consolidated_income"] == f["parent"] + f["nci"]
    ):
        value = f["consolidated_income"]
    else:
        return None
    return Decimal(value * proof["unit_usd"]), [f]


def _resolve(record, eligible, metric, start, end, evidence):
    if record is None:
        return None
    acc = record["adsh"]
    if eligible and "facts" in record:
        op = _flow(record, metric, start, end)
        if op:
            return {**op, "method": "v1 operand"}
    found = None
    if acc in evidence["xml"]:
        proof = evidence["xml"][acc]
        fp = "FY" if end.month == 12 else f"Q{(end.month - 1) // 3 + 1}"
        form = "10-K" if fp == "FY" else "10-Q"
        if record["form"] == form and original_period(
            proof, record["cik"].zfill(10), end, form, fp
        ):
            found = _xml_flow(proof, metric, start, end)
            method = "exact original XBRL context"
    if eligible and not found and acc in evidence["face"]:
        proof = evidence["face"][acc]
        if proof["cik"] != record["cik"].zfill(10) or proof["form"] != record["form"]:
            raise ValueError("reviewed face is from another issuer or form")
        found = _face_flow(proof, metric, start, end)
        method = "reconciled consolidated statement"
    if (
        eligible
        and not found
        and metric == "cfo"
        and acc in evidence["component_tables"]
    ):
        proof = evidence["component_tables"][acc]
        found = component_flow(record, proof, start, end)
        method = "reported continuing plus discontinued CFO"
    if not found:
        return None
    return {
        "accession": acc,
        "start": str(start),
        "end": str(end),
        "accepted_ny": record["accepted"],
        "filed": str(date.fromisoformat(record["filed"])),
        "usable": filing_clock(record).isoformat(),
        "value": float(found[0]),
        "cells": found[1],
        "method": method,
        "sha256": proof.get("sha256") or proof["source"]["sha256"],
    }


def _periods(records, events, evidence):
    periods = [_period_record(records, i) for i in range(5)]
    known = {r["adsh"] for r in records}
    unmatched = [
        e
        for e in events
        if e["form"] in ("10-Q", "10-K", "10-QT", "10-KT")
        and e["accession"] not in known
    ]
    for i, (record, error) in enumerate(periods):
        end = date.fromisoformat(PERIODS[i])
        if record is None:
            for e in unmatched:
                face = evidence["face"].get(e["accession"])
                if (
                    face
                    and face["period"] == PERIODS[i]
                    and face["fp"] == FOCUS[i]
                    and face["form"] == e["form"]
                    and face["cik"] == e["cik"]
                    and date.fromisoformat(face["filed"]).isoformat() == e["filed"]
                ):
                    record = {**face, "adsh": e["accession"]}
                    error = None
                    break
        if record is None:
            continue
        if any(
            e["accession"] != record["adsh"]
            and str(end) <= e["filed"] <= str(date.fromisoformat(record["filed"]))
            for e in unmatched
        ):
            periods[i] = (None, "unlinked original")
        elif error and (
            record["nciks"] != "1"
            or sum(
                r["period"] == PERIODS[i]
                and r["accepted"] == record["accepted"]
                and r["form"] in ("10-K", "10-Q", "10-QT", "10-KT")
                for r in records
            )
            != 1
        ):
            periods[i] = (None, "ambiguous registrant or filing")
        else:
            periods[i] = (record, error)
    return periods


def _recovered_quarter(metric, i, periods, evidence):
    end = date.fromisoformat(PERIODS[i])
    start = _start(end, 1)
    record, error = periods[i]
    try:
        pos = _resolve(record, not error, metric, start, end, evidence)
        if pos:
            terms = [{**pos, "sign": 1}]
        else:
            year = date(end.year, 1, 1)
            if year == start:
                return None
            previous, prev_error = periods[i - 1]
            pos = _resolve(record, not error, metric, year, end, evidence)
            neg = _resolve(
                previous, not prev_error, metric, year, start - DAY, evidence
            )
            if (
                not pos
                or not neg
                or timestamp(neg["usable"]) > timestamp(pos["usable"])
            ):
                return None
            terms = [{**pos, "sign": 1}, {**neg, "sign": -1}]
    except Unavailable:
        return None
    return {
        "start": str(start),
        "end": str(end),
        "value": sum(t["sign"] * t["value"] for t in terms),
        "usable": pos["usable"],
        "operands": terms,
    }


def _panel_row(row):
    features = {k: v["value"] for k, v in row["anchor"]["features"].items()}
    a = features["average_assets_usd"]
    result = {
        "cik": row["cik"],
        "name": row["name"],
        "sic": row["sic"],
        "anchor_accession": row["anchor"]["accession"],
        "anchor_usable": row["anchor"]["usable_at"],
        **features,
    }
    for col, source in (
        ("cash", "operating_cash_flow_usd"),
        ("income", "net_income_usd"),
    ):
        result[col] = (
            features[source] / a if a and features[source] is not None else None
        )
    for metric, col in zip(("cfo", "ni"), TARGETS, strict=True):
        value = row["targets"][metric]["value"]
        result[col + "_usd"] = value
        result[col] = value / a if a and value is not None else None
        result[col + "_usable"] = row["targets"][metric]["usable"]
    return result


def _apply_anchor(stats, op):
    if stats["operating_cash_flow_usd"] is not None:
        raise ValueError("attempt to replace a reported anchor CFO")
    if timestamp(op["usable"]) != timestamp(stats["anchor_usable"]):
        raise ValueError("anchor correction comes from a different information date")
    cfo = op["value"]
    ni = stats["net_income_usd"]
    assets = stats["average_assets_usd"]
    stats["operating_cash_flow_usd"] = cfo
    if ni is not None:
        stats["accruals_usd"] = ni - cfo
    if assets:
        stats["cash"] = cfo / assets
        if ni is not None:
            stats["accruals_to_average_assets"] = (ni - cfo) / assets
            stats["cash_conversion"] = cfo / ni if ni > 0.01 * assets else None


def _coverage(summary, statuses, exits):
    result = {
        "accruals": summary["descriptive"]["accruals_to_average_assets"]["n"],
        "exit_issuers": sorted(exits),
    }
    for metric, target in zip(("cfo", "ni"), TARGETS, strict=True):
        analysis = summary["targets"][target]
        complete = summary["descriptive"][target + "_usd"]["n"]
        result[metric] = {
            "complete": complete,
            "incomplete": summary["n"] - complete,
            "scaled": summary["descriptive"][target]["n"],
            "paired": analysis["baselines"]["n"],
            "regression_inputs": analysis["regression"]["n"],
            "quarters": dict(statuses[metric]),
        }
    return result


def diagnose(
    ledger: list[dict], inputs: dict, evidence: dict
) -> tuple[dict, pd.DataFrame]:
    """Fill supported gaps, retaining four dated quarters per target and all issuers."""
    by_cik = defaultdict(list)
    for record in inputs["filings"].values():
        by_cik[record["cik"].zfill(10)].append(record)
    before, after, changes = [], [], []
    statuses = {
        version: {m: Counter() for m in ("ni", "cfo")} for version in ("v1", "v2")
    }
    exits = set()
    gaps = {m: Counter() for m in ("cfo", "ni")}
    for row in ledger:
        stats = _panel_row(row)
        if timestamp(stats["anchor_usable"]).date() >= date(2017, 4, 1):
            raise ValueError(
                "anchor was unavailable at the start of the outcome window"
            )
        before.append(stats.copy())
        a, cik = stats["anchor_accession"], stats["cik"]
        change = {"cik": cik, "name": stats["name"], "anchor": {}, "quarters": []}
        if stats["operating_cash_flow_usd"] is None:
            op = _resolve(
                inputs["filings"][a],
                True,
                "cfo",
                date(2016, 1, 1),
                date(2016, 12, 31),
                evidence,
            )
            if op:
                _apply_anchor(stats, op)
                change["anchor"]["cfo"] = op
        periods = _periods(by_cik[cik], row["targets"]["filing_events"], evidence)
        perimeter = evidence.get("perimeter_changes", {}).get(cik, [])
        for metric, target in zip(("cfo", "ni"), TARGETS, strict=True):
            values, times, unresolved = [], [], []
            quarters = row["targets"][metric]["quarters"]
            if [q["end_grid"] for q in quarters] != [
                str(date.fromisoformat(p)) for p in PERIODS[1:]
            ]:
                raise ValueError("target quarters differ from the frozen window")
            for i, q in enumerate(quarters, 1):
                value, usable, status = q["value"], q.get("usable"), q["status"]
                statuses["v1"][metric][status] += 1
                if status == "reporting_exit_evidence":
                    exits.add(cik)
                elif value is None:
                    recovered = _recovered_quarter(metric, i, periods, evidence)
                    if recovered:
                        value, usable, status = (
                            recovered["value"],
                            recovered["usable"],
                            "observed",
                        )
                        change["quarters"].append(
                            {"metric": metric, "v1_reason": q["reason"], **recovered}
                        )
                    elif q.get("reason") == "missing original filing" and any(
                        e["form"] == "N-8A" and e["filed"] <= q["end_grid"]
                        for e in perimeter
                    ):
                        status = "reporting_perimeter_change"
                statuses["v2"][metric][status] += 1
                if value is None:
                    reason = (
                        "registered investment company reporting"
                        if status == "reporting_perimeter_change"
                        else q["reason"]
                    )
                    gaps[metric][reason] += 1
                    unresolved.append(f"{q['end_grid']} {status}")
                else:
                    if not usable or timestamp(usable) <= timestamp(
                        stats["anchor_usable"]
                    ):
                        raise ValueError("invalid outcome availability")
                    values.append(value)
                    times.append(usable)
            stats[target + "_gaps"] = " | ".join(unresolved)
            if len(values) == 4 and stats[target + "_usd"] is None:
                amount = sum(values)
                assets = stats["average_assets_usd"]
                stats[target + "_usd"] = amount
                stats[target] = amount / assets if assets else None
                stats[target + "_usable"] = max(times, key=timestamp)
        after.append(stats)
        if change["anchor"] or change["quarters"]:
            changes.append(change)
    panel = pd.DataFrame(after)
    v1 = summarize(pd.DataFrame(before))
    v2 = summarize(panel)
    return {
        "version": "exploratory-v2",
        "cohort_size": len(before),
        "before": _coverage(v1, statuses["v1"], exits),
        "after": _coverage(v2, statuses["v2"], exits),
        "remaining_quarter_reasons": gaps,
        "predictive_results": v2,
        "recoveries": changes,
    }, panel


def replay(root: Path = ROOT) -> dict:
    """Write versioned results and an issuer panel using local historical evidence."""
    research = root / "research"
    raw = root / "data/raw"
    processed = root / "data/processed"
    baseline_path = research / "issuer-expansion-results.json"
    baseline = json.loads(baseline_path.read_bytes())
    cohort_bytes = (research / "issuer-expansion-cohort.json").read_bytes()
    protocol = (research / "issuer-expansion-protocol.md").read_bytes()
    if (
        hashlib.sha256(cohort_bytes).hexdigest() != baseline["cohort_sha256"]
        or hashlib.sha256(protocol).hexdigest() != baseline["protocol_sha256"]
    ):
        raise ValueError("cohort or protocol differs from the freeze")
    cohort = json.loads(cohort_bytes)
    cache = raw / "coverage-v2/inputs.json"
    if cache.exists():
        data = cache.read_bytes()
        if (
            hashlib.sha256(data).hexdigest()
            != "1f95a9ae08d1935b235b1e40c3da77e321b8129a6540a274a8510e51c9c1b169"
        ):
            raise ValueError("changed cached cohort inputs")
        inputs = json.loads(data)
    else:
        inputs = study_inputs(cohort, raw)
    for q, sources in inputs["receipts"].items():
        for k, r in sources.items():
            if r["sha256"] != baseline["sources"][q][k]["sha256"]:
                raise ValueError("changed historical source release")
    cached_ledger = processed / "issuer-expansion-ledger.json"
    data = cached_ledger.read_bytes() if cached_ledger.exists() else b""
    if (
        hashlib.sha256(data).hexdigest()
        == "5680ecec332bfc30244d6d161f112d04d942f4899c4bfe60f206e9a6be93178c"
    ):
        ledger = json.loads(data)
    else:
        # A fresh retrieval may have different receipt timestamps for identical bytes.
        ledger, _ = issuer_observations(cohort, inputs)
    if [(r["cik"], r["anchor"]["accession"]) for r in ledger] != [
        (r["cik"], r["adsh"]) for r in cohort["issuers"]
    ]:
        raise ValueError("ledger differs from frozen cohort")
    evidence_bytes = (research / "issuer-coverage-v2-evidence.json").read_bytes()
    evidence = json.loads(evidence_bytes)
    for section in ("xml", "face"):
        for acc, proof in evidence[section].items():
            base = f"https://www.sec.gov/Archives/edgar/data/{int(proof['cik'])}/"
            url = proof["source"]["source"]
            if section == "face":
                linked = url == f"{base}{acc}.txt"
            else:
                linked = (
                    url
                    == f"{base}{acc.replace('-', '')}/{inputs['filings'][acc]['instance']}"
                )
            if not linked:
                raise ValueError("reviewed source disagrees with issuer or accession")
    for acc, proof in evidence["component_tables"].items():
        if (
            proof["sha256"]
            != inputs["receipts"][inputs["filings"][acc]["release"]]["fsds"]["sha256"]
        ):
            raise ValueError("cash flow presentation from different archive")
    report, panel = diagnose(ledger, inputs, evidence)
    report["provenance"] = {
        "baseline_commit": "[redacted]",
        "baseline_results_sha256": hashlib.sha256(
            baseline_path.read_bytes()
        ).hexdigest(),
        "cohort_sha256": baseline["cohort_sha256"],
        "protocol_sha256": baseline["protocol_sha256"],
        "v2_evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
    }
    processed.mkdir(parents=True, exist_ok=True)
    panel.to_csv(processed / "issuer-coverage-v2-panel.csv", index=False)
    (research / "issuer-coverage-v2-results.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    return report


if __name__ == "__main__":
    result = replay()
    print(json.dumps({k: result[k] for k in ("before", "after")}, indent=2))
