"""Historical cross-sectional company characteristics and CFO persistence scenarios."""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import InvalidOperation
from math import isfinite
from pathlib import Path
from statistics import stdev

import numpy as np
import pandas as pd

from src.cfo_extreme_evidence import CFO, V2, verify
from src.cfo_panel import OUT, selected_rows
from src.cfo_vintages import RAW, ROOT, STUDY, YEARS
from src.company_market import enterprise_multiple, issuer_cap
from src.financials import Unavailable
from src.prices import diagnostic_schedule
from src.sec_client import cutoff, timestamp

DEST = ROOT / "research/company-assessment-v1"
V2_SHA = "b63972d033562e8fef6a9d769005dfec064b19efd0afcdda03fb8f73ccae0e45"
PPE = "PaymentsToAcquirePropertyPlantAndEquipment"
COMMON = "NetIncomeLossAvailableToCommonStockholdersBasic"
RANK = (
    "cash",
    "operating_profitability",
    "revenue_growth",
    "asset_growth",
    "earnings_cash_gap",
    "trade_wc_accruals",
    "liabilities_to_assets",
    "cash_stability",
    "cfo_yield",
    "fcf_yield",
    "earnings_yield",
    "ev_ebit",
)
PRODUCTIVE = "PaymentsToAcquireProductiveAssets"
EXTRAS = {
    PRODUCTIVE,
    PPE,
    COMMON,
    CFO,
    "Liabilities",
    "EntityCommonStockSharesOutstanding",
    "CommonStockSharesOutstanding",
}


def supplemental(archive: Path, accessions: set) -> dict:
    """Collect anchor-only face concepts and separate share-count availability evidence."""
    faces = defaultdict(lambda: defaultdict(set))
    for r in selected_rows(archive, "pre", accessions):
        if r["inpth"] == "0" and r["stmt"] in ("CF", "IS", "BS"):
            faces[r["adsh"]][r["tag"], r["version"], r["stmt"]].add(r["plabel"])
    cells = defaultdict(lambda: defaultdict(set))
    for r in selected_rows(archive, "num", accessions):
        if r["tag"] not in EXTRAS or r["coreg"] or r["segments"] or not r["value"]:
            continue
        share = r["tag"] in (
            "EntityCommonStockSharesOutstanding",
            "CommonStockSharesOutstanding",
        )
        if r["uom"] != ("shares" if share else "USD") or not r["version"].startswith(
            ("us-gaap/", "dei/") if share else "us-gaap/"
        ):
            continue
        value = float(r["value"])
        if isfinite(value):
            cells[r["adsh"]][r["tag"], r["version"], r["ddate"], r["qtrs"]].add(value)
    return {a: (faces[a], cells[a]) for a in accessions}


def extra_features(data, year: int, usable: str) -> dict:
    faces, cells = data
    end = f"{year - 1}1231"

    def read(tag, stmt, period, qtrs):
        values = {
            v
            for (t, ver, d, q), amounts in cells.items()
            if (t, d, q) == (tag, period, qtrs) and (tag, ver, stmt) in faces
            for v in amounts
        }
        if len(values) > 1:
            return None, "incomparable: conflicting same-period face amounts"
        if not values:
            return None, "missing: no consolidated USD face amount for required period"
        return values.pop(), None

    capex, cap_reason = read(PPE, "CF", end, "4")
    labels = [
        s.lower()
        for (t, _, stmt), labels in faces.items()
        if stmt == "CF" and t == PPE
        for s in labels
    ]
    other = {
        t
        for (t, _, stmt), labels in faces.items()
        if stmt == "CF"
        and (
            t
            in {
                "PaymentsToAcquireIntangibleAssets",
                "PaymentsToAcquireProductiveAssets",
                "PaymentsToAcquireOtherProductiveAssets",
                "PaymentsToDevelopSoftware",
            }
            or any(
                "capitalized software" in s.lower() and "amortiz" not in s.lower()
                for s in labels
            )
        )
    }
    cap_tag = PPE
    product_labels = {
        s.strip().casefold()
        for (t, _, stmt), names in faces.items()
        if t == PRODUCTIVE and stmt == "CF"
        for s in names
    }
    if (
        not labels
        and product_labels
        and product_labels
        <= {
            "purchase of fixed assets",
            "purchases of fixed assets",
            "purchase of property and equipment",
            "purchases of property and equipment",
        }
    ):
        capex, cap_reason = read(PRODUCTIVE, "CF", end, "4")
        cap_tag = PRODUCTIVE
        other.discard(PRODUCTIVE)
    if capex is not None:
        issues = []
        if capex < 0:
            issues.append("negative reported purchase amount")
        if any("net of" in s for s in labels):
            issues.append("reported purchases net of other flows")
        if other:
            issues.append("other productive outlays: " + ", ".join(sorted(other)))
        if issues:
            capex, cap_reason = None, "incomparable: " + "; ".join(issues)
    debt, debt_reason = read("Liabilities", "BS", end, "0")
    common, common_reason = read(COMMON, "IS", end, "4")
    history = [read(CFO, "CF", f"{y}1231", "4")[0] for y in range(year - 3, year)]
    shares = sorted(
        {
            (t, d, v)
            for (t, _, d, q), amounts in cells.items()
            if t
            in ("EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding")
            and q == "0"
            and end <= d <= timestamp(usable).date().strftime("%Y%m%d")
            for v in amounts
            if v > 0
        }
    )
    return {
        "capex": capex,
        "capex_tag": cap_tag if capex is not None else None,
        "cap_reason": cap_reason,
        "liabilities": debt,
        "liability_reason": debt_reason,
        "common": common,
        "common_reason": common_reason,
        "cfo_history": history,
        "share_candidates": shares,
    }


def calibration(rows, formation: date) -> dict:
    """One latest matured signed persistence error per historical CIK."""
    errors = {}
    for r in rows:
        if int(r["vintage"]) >= formation.year or not r["label_usable"]:
            continue
        if (
            timestamp(r["label_usable"]) >= cutoff(formation)
            or not r["target_as_filed"]
            or not r["persistence"]
        ):
            continue
        if timestamp(r["anchor_usable"]) >= timestamp(r["label_usable"]):
            raise ValueError("invalid label clock")
        key = (int(r["vintage"]), r["anchor_accession"])
        if r["cik"] not in errors or key > errors[r["cik"]][0]:
            errors[r["cik"]] = (
                key,
                float(r["target_as_filed"]) - float(r["persistence"]),
            )
    values = [v for _, v in errors.values()]
    limits = (
        np.quantile(values, [0.1, 0.9]).tolist() if len(values) >= 30 else [None, None]
    )
    return {"issuers": len(values), "q10": limits[0], "q90": limits[1]}


def assess(member, anchor, panel, extra, band, market, formation, session):
    """Compute one issuer's characteristics. Every missing metric carries a reason."""
    acc, cik = member["adsh"], member["cik"]
    if (
        anchor["accession"] != acc
        or anchor["cik"] != cik
        or anchor["original_accession"] != acc
        or anchor["scope"] != "consolidated"
        or anchor["form"] != "10-K"
        or timestamp(anchor["usable_at"]) != timestamp(member["usable"])
        or timestamp(member["usable"]) >= cutoff(formation)
        or anchor["end"] != f"{formation.year - 1}-12-31"
    ):
        raise ValueError("invalid anchor identity, reporting scope or availability")
    fs = anchor["features"]
    problems = {}

    def inherit(key, src):
        obs = fs[src]
        if obs["value"] is None:
            problems[key] = f"{obs['status']}: {obs['reason']}"
        return obs["value"]

    def ratio(numerator, denominator):
        return (
            numerator / denominator
            if numerator is not None and denominator is not None and denominator > 0
            else None
        )

    cash = float(panel["persistence"]) if panel["persistence"] else None
    avg = (
        float(panel["average_assets_v2_usd"])
        if panel["average_assets_v2_usd"]
        else None
    )
    closing = (
        float(panel["closing_assets_v2_usd"])
        if panel["closing_assets_v2_usd"]
        else None
    )
    # Frozen V2's currency correction applies only to independently verified operands.
    corrected = (
        fs["average_assets_usd"]["value"] != avg
        and avg is not None
        and not np.isclose(fs["average_assets_usd"]["value"], avg)
    )
    d = {
        "vintage": formation.year,
        "formation": str(formation),
        "price_session": str(session),
        "cik": cik,
        "issuer": member["name"],
        "sic": member["sic"],
        "accession": acc,
        "usable": member["usable"],
        "fiscal_end": anchor["end"],
        "filing_url": anchor["source"]["index_url"],
        "cash": cash,
        "average_assets_usd": avg,
        "closing_assets_usd": closing,
    }
    for k in (
        "operating_profitability",
        "revenue_growth",
        "asset_growth",
        "trade_wc_accruals",
    ):
        d[k] = inherit(k, k)
    gap = inherit("earnings_cash_gap", "accruals_to_average_assets")
    d["earnings_cash_gap"] = -gap if gap is not None else None
    bridge = anchor.get("cfo_bridge")
    cfo = fs["operating_cash_flow_usd"]["value"]
    method = "anchor consolidated flow" if cfo is not None else None
    if cfo is None and bridge:
        if bridge["accession"] != acc or timestamp(bridge["usable"]) >= cutoff(
            formation
        ):
            raise ValueError("incompatible anchor CFO bridge")
        cfo, method = bridge["value"], "signed anchor statement components"
    if corrected:
        if acc != "0001398432-16-000497" or cfo != -11443:
            raise ValueError("unrecognized anchor measurement change")
        cfo *= 1000
    if cash is not None and (cfo is None or not np.isclose(cfo / avg, cash)):
        raise ValueError("persistence does not match anchor CFO")
    d["operating_cfo_usd"] = cfo
    d["cfo_method"] = method
    d["capex_tag"] = extra["capex_tag"] if not corrected else None
    if cash is None:
        obs = fs["operating_cash_flow_usd"]
        problems["cash"] = (
            f"{obs['status']}: {obs['reason']}"
            if obs["value"] is None
            else "missing: positive comparable asset base"
        )
    d["expected_cfo_usd"] = cfo if cash is not None else None
    if cash is None:
        problems["expected_cfo_usd"] = problems["cash"]
    hist = extra["cfo_history"]
    d["cfo_history_usd"] = hist if not corrected else [None] * 3
    comparable = (
        all(x is not None for x in hist)
        and not corrected
        and cfo is not None
        and np.isclose(hist[-1], cfo)
    )
    d["cash_stability"] = ratio(stdev(hist), avg) if comparable else None
    if d["cash_stability"] is None:
        problems["cash_stability"] = (
            "unavailable: need three consecutive comparable annual CFO totals and a verified common asset scale"
        )
    liabilities = extra["liabilities"]
    d["liabilities_to_assets"] = (
        ratio(liabilities, closing)
        if liabilities is not None and liabilities >= 0 and not corrected
        else None
    )
    if d["liabilities_to_assets"] is None:
        problems["liabilities_to_assets"] = (
            extra["liability_reason"]
            or "incomparable: liability sign, units or asset base"
        )
    d["capex_usd"] = None if corrected else extra["capex"]
    d["common_income_usd"] = None if corrected else extra["common"]
    if d["capex_usd"] is None:
        problems["capex_usd"] = extra["cap_reason"] or "incomparable: units"
    if d["common_income_usd"] is None:
        problems["common_income_usd"] = extra["common_reason"] or "incomparable: units"
    d["ppe_fcf_usd"] = (
        cfo - d["capex_usd"] if cfo is not None and d["capex_usd"] is not None else None
    )
    d["share_candidates"] = extra["share_candidates"]
    d["error_calibration_issuers"] = band["issuers"]
    for label, q in [("bear", "q10"), ("bull", "q90")]:
        d[f"{label}_cfo_usd"] = (
            (cash + band[q]) * avg if cash is not None and band[q] is not None else None
        )
        if d[f"{label}_cfo_usd"] is None:
            problems[f"{label}_cfo_usd"] = problems.get(
                "cash", "unavailable: fewer than 30 matured historical issuer errors"
            )
    try:
        d["market_cap_usd"] = issuer_cap(market, cik, session, formation)
    except (Unavailable, KeyError, ValueError, TypeError, InvalidOperation) as e:
        problems["market_cap_usd"] = str(e)
        d["market_cap_usd"] = None
    for metric, amount, key in [
        ("cfo_yield", cfo, "cash"),
        ("fcf_yield", d["ppe_fcf_usd"], "capex_usd"),
        ("earnings_yield", d["common_income_usd"], "common_income_usd"),
    ]:
        d[metric] = ratio(amount, d["market_cap_usd"])
        if d[metric] is None:
            problems[metric] = "; ".join(
                dict.fromkeys(
                    v
                    for v in [
                        problems.get("market_cap_usd"),
                        problems.get(key),
                        problems.get("cash") if metric == "fcf_yield" else None,
                    ]
                    if v
                )
            )
    d["ev_ebit"] = None
    if d["market_cap_usd"] is not None:
        try:
            d["ev_ebit"] = enterprise_multiple(
                d["market_cap_usd"], market.get("ev_bridge"), acc, formation
            )
        except (Unavailable, KeyError, ValueError, TypeError, InvalidOperation) as e:
            problems["ev_ebit"] = str(e)
    else:
        problems["ev_ebit"] = (
            "unavailable: common-equity cap and verified enterprise/EBIT bridge required"
        )
    if d["market_cap_usd"] is not None:
        d["market_evidence"] = {k: v for k, v in market.items() if k != "ev_bridge"}
        if d["ev_ebit"] is not None:
            d["market_evidence"]["ev_bridge"] = market["ev_bridge"]
    flags = []
    if cash is not None and cash < 0:
        flags.append("operating cash outflow")
    if d["earnings_cash_gap"] is None:
        flags.append("consolidated earnings/CFO comparison unresolved")
    if d["trade_wc_accruals"] is None:
        flags.append("incomplete comparable trade working-capital components")
    if corrected:
        flags.append("original filing display-unit correction")
    if d["market_cap_usd"] is None:
        flags.append("class-level valuation unavailable")
    d.update(reasons=problems, flags=flags)
    return d


def rank_and_value(rows: list[dict]) -> None:
    """Ascending average-rank percentiles, separately for each available characteristic."""
    frame = pd.DataFrame(rows)
    for key in RANK:
        values = pd.to_numeric(frame[key])
        pct = values.rank(pct=True)
        n = int(values.notna().sum())
        for d, p in zip(rows, pct, strict=True):
            d.setdefault("ranks", {})[key] = {
                "percentile": float(p) if pd.notna(p) else None,
                "observed": n,
            }
    for d in rows:
        peers = [
            1 / r["earnings_yield"]
            for r in rows
            if r["cik"] != d["cik"]
            and r["sic"][:2] == d["sic"][:2]
            and r["earnings_yield"] is not None
            and r["earnings_yield"] > 0
        ]
        income = d["common_income_usd"]
        d["scenario_peer_count"] = len(peers)
        d["scenario_equity_usd"] = (
            dict(
                zip(
                    ("bear", "base", "bull"),
                    (np.quantile(peers, [0.25, 0.5, 0.75]) * income).tolist(),
                    strict=True,
                )
            )
            if len(peers) >= 5 and income is not None and income > 0
            else None
        )
        if d["scenario_equity_usd"] is None:
            d["reasons"]["scenario_equity_usd"] = (
                "requires positive common earnings and five other priced positive-P/E same two-digit SIC peers"
            )


def build(year: int = 2019, market_path: Path | None = None):
    """Build one March formation cross-section from pinned local inputs."""
    if year not in YEARS:
        raise ValueError("outside frozen 2014–2019 formations")
    formation = date(year, 3, 31)
    schedule = diagnostic_schedule(date(year, 3, 1), formation)
    session = schedule.days[-1]
    verify(
        STUDY / "results.json",
        "b73e2cca278f51c1b1aaca28919ec2c5381469579bd42325a0c87accc0977fbd",
    )
    v1_digests = json.loads((STUDY / "results.json").read_bytes())["sha256"]
    for path in (STUDY / "cohorts.json", STUDY / "sources.json", OUT / "lineage.jsonl"):
        verify(path, v1_digests[path.name])
    verify(V2 / "predictions.csv", V2_SHA)
    with (V2 / "predictions.csv").open() as f:
        panel = list(csv.DictReader(f))
    band = calibration(panel, formation)
    current = {r["anchor_accession"]: r for r in panel if int(r["vintage"]) == year}
    members = json.loads((STUDY / "cohorts.json").read_bytes())["vintages"][str(year)][
        "issuers"
    ]
    members = sorted(members, key=lambda m: (m["rank_key"], m["cik"]))
    ids = {m["adsh"] for m in members}
    digest = json.loads((STUDY / "sources.json").read_bytes())[f"{year}q1"]["fsds"][
        "sha256"
    ]
    archive = RAW / "fsds" / digest
    verify(archive, digest)
    extra = supplemental(archive, ids)
    anchors = {}
    with (OUT / "lineage.jsonl").open() as f:
        for line in f:
            r = json.loads(line)
            if r["vintage"] == year:
                a = r["anchor"]
                anchors[a["accession"]] = {**a, "cfo_bridge": r["anchor_cfo_bridge"]}
    if ids != current.keys() or ids != anchors.keys():
        raise ValueError("frozen cohort mismatch")
    market = json.loads(market_path.read_bytes()) if market_path else {}
    rows = []
    for m in members:
        a = m["adsh"]
        p = current[a]
        if p["cik"] != m["cik"] or p["anchor_usable"] != m["usable"]:
            raise ValueError("panel key/clock mismatch")
        rows.append(
            assess(
                m,
                anchors[a],
                p,
                extra_features(extra[a], year, m["usable"]),
                band,
                market.get(m["cik"]),
                formation,
                session,
            )
        )
    rank_and_value(rows)
    meta = {
        "formation": str(formation),
        "session": str(session),
        "selected": len(rows),
        "calibration": band,
        "fsds_sha256": digest,
        "cohort_sha256": v1_digests["cohorts.json"],
        "v2_sha256": V2_SHA,
        "lineage_sha256": v1_digests["lineage.jsonl"],
        "market_sha256": hashlib.sha256(market_path.read_bytes()).hexdigest()
        if market_path
        else None,
        "coverage": {
            k: sum(r[k] is not None for r in rows)
            for k in (
                *RANK,
                "capex_usd",
                "ppe_fcf_usd",
                "common_income_usd",
                "market_cap_usd",
                "scenario_equity_usd",
            )
        },
        "with_reported_shares": sum(bool(r["share_candidates"]) for r in rows),
    }
    return rows, meta
