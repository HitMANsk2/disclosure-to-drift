"""Accession-level features for explicitly dated fiscal statement extracts."""

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from math import isfinite
from urllib.parse import urlsplit

from src.financials import Fact, Statement, Unavailable
from src.sec_client import timestamp, usable_time

NET_INCOME = {
    "ProfitLoss",
    "NetIncomeLoss",
    "NetIncomeLossAttributableToNoncontrollingInterest",
}
OPERATING_CASH = {
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    "CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations",
}
Period = tuple[str, date, date]


def _result(status, value=None, reason=None, cells=()):
    return {
        "status": status,
        "value": value,
        "reason": reason,
        "cells": sorted(set(cells)),
    }


def _measure(view, facts, tags, start, end, metric):
    candidates = [
        i
        for i, f in enumerate(facts)
        if f.concept in tags and f.end == end and f.start == start
    ]
    if not candidates:
        other_durations = [
            i for i, f in enumerate(facts) if f.concept in tags and f.end == end
        ]
        if other_durations:
            return _result(
                "incomparable",
                reason="reported duration differs",
                cells=other_durations,
            )
        return _result(
            "missing", reason="no extracted cell for this concept and period"
        )
    try:
        operand = (
            view.fact("Assets", None, end)
            if metric == "assets"
            else view.flow(metric, start, end)
        )
    except Unavailable as exc:
        return _result("incomparable", reason=str(exc), cells=candidates)
    if operand is None:
        return _result(
            "incomparable",
            reason="unit, reporting scope or bridge mismatch",
            cells=candidates,
        )
    cells = [i for i in candidates if facts[i] in operand.facts]
    if metric == "assets" and operand.value <= 0:
        return _result("incomparable", reason="assets must be positive", cells=cells)
    return _result("available", operand.value, cells=cells)


def _derive(operation, *inputs):
    cells = [cell for item in inputs for cell in item["cells"]]
    for status in ("incomparable", "missing", "unavailable"):
        reasons = [item["reason"] for item in inputs if item["status"] == status]
        if reasons:
            return _result(
                status, reason=", ".join(dict.fromkeys(reasons)), cells=cells
            )
    value = operation(*(item["value"] for item in inputs))
    if value is None:
        return _result(
            "unavailable",
            reason="net income must exceed 1% of average assets",
            cells=cells,
        )
    return _result("available", value, cells=cells)


def _features(facts, cik, scope, before, start, end):
    view = Statement(facts, cik, scope, before)
    ni = _measure(view, facts, NET_INCOME, start, end, "ni")
    cfo = _measure(view, facts, OPERATING_CASH, start, end, "cfo")
    opening = _measure(
        view, facts, {"Assets"}, None, start - timedelta(days=1), "assets"
    )
    closing = _measure(view, facts, {"Assets"}, None, end, "assets")
    average = _derive(lambda a, b: (a + b) / 2, opening, closing)
    gap = _derive(lambda a, b: a - b, ni, cfo)
    return {
        "net_income_usd": ni,
        "operating_cash_flow_usd": cfo,
        "opening_assets_usd": opening,
        "closing_assets_usd": closing,
        "average_assets_usd": average,
        "accruals_usd": gap,
        "accruals_to_average_assets": _derive(lambda g, a: g / a, gap, average),
        "cash_conversion": _derive(
            lambda c, n, a: c / n if n > 0.01 * a else None, cfo, ni, average
        ),
    }


def _observation(row, key, usable, before):
    cik, start, end = key
    acc = row["accession"]
    for accession in (acc, row["original_accession"]):
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise ValueError(f"invalid accession {accession}")
    source = row["source"]
    if not all(
        source.get(k)
        for k in ("filing_url", "index_url", "retrieved_on", "extract_sha256")
    ):
        raise ValueError(f"incomplete source provenance for {acc}")
    if not re.fullmatch(r"[0-9a-f]{64}", source["extract_sha256"]):
        raise ValueError(f"invalid extract SHA-256 for {acc}")
    if not re.fullmatch(r"[0-9]{10}", cik):
        raise ValueError(f"expected a ten-digit issuer CIK for {acc}")
    directory = f"/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
    for field in ("filing_url", "index_url"):
        url = urlsplit(source[field])
        parent, _, filename = url.path.rpartition("/")
        if (url.scheme, url.netloc, parent + "/") != (
            "https",
            "www.sec.gov",
            directory,
        ) or not filename:
            raise ValueError(f"{field} disagrees with issuer or accession {acc}")
        if field == "index_url" and filename not in (
            acc + "-index.htm",
            acc + "-index.html",
        ):
            raise ValueError(f"invalid index URL for {acc}")
    accepted = timestamp(row["accepted"])
    filed = date.fromisoformat(row["filed"])
    if (
        not start
        <= end
        <= accepted.date()
        <= filed
        <= date.fromisoformat(source["retrieved_on"])
        or usable < accepted
    ):
        raise ValueError(f"invalid filing chronology for {acc}")
    if row["form"].endswith("/A") and row["original_accession"] == acc:
        raise ValueError("an amendment must reference its original accession")

    facts = []
    for cell in row["facts"]:
        cell_start = date.fromisoformat(cell["start"]) if cell["start"] else None
        cell_end = date.fromisoformat(cell["end"])
        if (cell_start and cell_start > cell_end) or cell_end > accepted.date():
            raise ValueError(f"invalid fact period for {acc}")
        if cell.get("accession", acc) != acc or cell.get("cik", cik) != cik:
            raise ValueError(
                f"fact belongs to a different issuer or accession than {acc}"
            )
        if cell.get("usable") and timestamp(cell["usable"]) > usable:
            raise ValueError("as-filed extract contains a later-available fact")
        amount = cell["value"]
        if amount is None:  # Explicitly blank cells remain visible in the source list.
            continue
        if type(amount) not in (int, float) or not isfinite(amount):
            raise ValueError(f"expected a finite amount or null for {acc}")
        facts.append(
            Fact(
                cik,
                cell["concept"],
                cell_start,
                cell_end,
                amount,
                acc,
                usable,
                cell.get("scope", row["scope"]),
                cell.get("unit", "USD"),
                cell.get("equivalent") is True,
                cell.get("bridge_verified") is True,
            )
        )
    features = _features(facts, cik, row["scope"], before, start, end)
    # Reconnect selected facts to original (possibly sparse) cell positions.
    positions = [i for i, cell in enumerate(row["facts"]) if cell["value"] is not None]
    for feature in features.values():
        feature["cells"] = [positions[i] for i in feature["cells"]]
    return {
        **row,
        "status": "available",
        "usable_at": usable.isoformat(),
        "availability_method": "sourced_dissemination"
        if row.get("public_at") and row.get("dissemination_source")
        else "next_sec_business_day_proxy",
        "features": features,
    }


def filing_panel(
    filings: Iterable[dict],
    before: datetime,
    periods: Iterable[Period] | None = None,
) -> list[dict]:
    """Return every visible filing vintage, sorted by CIK, fiscal dates and clock.

    The cutoff is exclusive. Optional (CIK, start, end) keys restrict the panel
    and retain explicitly requested periods without a usable disclosure.
    """
    before = timestamp(before)
    requested = set(periods) if periods is not None else None
    visible = {}
    roots = {}
    for row in filings:
        key = (
            row["cik"],
            date.fromisoformat(row["start"]),
            date.fromisoformat(row["end"]),
        )
        if requested is not None and key not in requested:
            continue
        days = (
            {date.fromisoformat(row["next_sec_business_day"])}
            if row.get("next_sec_business_day")
            else set()
        )
        usable = usable_time(row, days)
        if usable >= before:
            continue
        identity = (*key, row["accession"])
        if identity in visible:
            raise ValueError(f"duplicate filing period {identity}")
        if (
            roots.setdefault(key, row["original_accession"])
            != row["original_accession"]
        ):
            raise ValueError(f"conflicting original accessions for {key}")
        visible[identity] = _observation(row, key, usable, before)
    covered = {key[:3] for key in visible}
    result = list(visible.values())
    for cik, start, end in (requested or set()) - covered:
        result.append(
            {
                "cik": cik,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "status": "unavailable",
                "reason": "no usable filing in the extract by cutoff",
                "features": {},
            }
        )
    return sorted(
        result,
        key=lambda r: (
            r["cik"],
            r["start"],
            r["end"],
            timestamp(r["usable_at"]) if "usable_at" in r else before,
            r.get("accession", ""),
        ),
    )
