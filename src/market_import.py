"""Local, vintage-aware CSV/Parquet imports for historical US common securities."""

import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from statistics import median

import pyarrow.parquet as pq

from src.company_market import issuer_cap
from src.financials import Unavailable
from src.ledger import Action, Book
from src.prices import diagnostic_schedule
from src.sec_client import cutoff, timestamp

cached_schedule = lru_cache(maxsize=12)(diagnostic_schedule)

LIMIT = date(2021, 1, 1)
TABLES = {
    "links",
    "rosters",
    "shares",
    "sep",
    "ciz",
    "quotes",
    "events",
    "coverage",
    "enterprise",
}
D = Decimal


def number(value, *, minimum=None):
    if value in (None, ""):
        return None
    n = D(str(value))
    if not n.is_finite() or (minimum is not None and n < minimum):
        raise ValueError("invalid numeric market observation")
    value = float(n)
    if not math.isfinite(value):
        raise ValueError("market value outside representable range")
    return value


def day(value):
    return date.fromisoformat(str(value))


def quote_fields(kind: str, r: dict) -> dict:
    """Normalize native units without interpreting a midpoint as a trade."""
    if kind == "sep":
        raw = number(r["closeunadj"], minimum=0)
        split = number(r["close"], minimum=0)
        volume = number(r["volume"], minimum=0)
        return {
            "key": r["ticker"],
            "date": r["date"],
            "raw": raw,
            "official_close": bool((r.get("official_close_source") or "").strip()),
            "official_close_source": r.get("official_close_source"),
            "adjusted": number(r.get("closeadj"), minimum=0),
            "volume_raw": volume * split / raw
            if raw and split and volume is not None
            else None,
            "volume_basis": "implied from split-adjusted SEP volume and prices",
            "provider_return": None,
        }
    if kind == "ciz":
        ret = number(r["DlyRet"], minimum=-1) if r["DlyRetMissFlg"] == "NA" else None
        return {
            "key": r["PERMNO"],
            "date": r["DlyCalDt"],
            "raw": number(r["DlyClose"], minimum=0),
            "official_close": bool((r.get("official_close_source") or "").strip()),
            "official_close_source": r.get("official_close_source"),
            "adjusted": None,
            "volume_raw": number(r["DlyVol"], minimum=0),
            "volume_basis": "raw",
            "provider_return": ret,
            "return_start": r["DlyPrevDt"],
            "native_shares_thousands": number(r.get("DlyShrOut"), minimum=0),
            "delisting_included": r["DlyDelFlg"],
            "return_flag": r["DlyRetMissFlg"],
        }
    return {
        "key": r["provider_key"],
        "official_close": r["official_regular"] == "true",
        "date": r["date"],
        "raw": number(r["raw_close"], minimum=0)
        if r["official_regular"] == "true"
        else None,
        "adjusted": number(r.get("adjusted_close"), minimum=0),
        "volume_raw": number(r.get("volume_raw"), minimum=0),
        "volume_basis": "raw",
        "provider_return": None,
    }


DATE_FIELD = {
    "links": "effective_from",
    "rosters": "session",
    "shares": "shares_date",
    "events": "effective",
    "coverage": "session",
    "enterprise": "fiscal_end",
    "sep": "date",
    "quotes": "date",
    "ciz": "DlyCalDt",
}


def file_rows(file: Path):
    """Stream local rows in source order, retaining literal CRSP flag NA."""
    if file.suffix == ".csv":
        with file.open(encoding="utf-8-sig", newline="") as stream:
            yield from csv.DictReader(stream)
    elif file.suffix == ".parquet":
        with pq.ParquetFile(file) as parquet:
            for batch in parquet.iter_batches():
                yield from batch.to_pylist()
    else:
        raise ValueError("expected CSV or Parquet")


def read_tables(path: Path, formation: date):
    manifest = json.loads(path.read_bytes())
    if (
        formation >= LIMIT
        or manifest["schema"] != 1
        or manifest["purpose"] != "historical"
    ):
        raise ValueError("expected pre-2021 research manifest")
    tables = defaultdict(list)
    receipts = []
    for f in manifest["files"]:
        start, end = day(f["first"]), day(f["last"])
        if (
            not start <= end < LIMIT
            or not f["source"]
            or not f["provider"]
            or f["kind"] not in TABLES
        ):
            raise ValueError("invalid receipt or declared historical partition")
        timestamp(f["retrieved_at"])
        file = (path.parent / f["path"]).resolve()
        if not file.is_relative_to(path.parent.resolve()):
            raise ValueError("source outside manifest directory")
        with file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != f["sha256"]:
                raise ValueError("market source checksum mismatch")
        n = i = 0
        for i, raw in enumerate(file_rows(file), 1):
            r = {
                k: ""
                if v is None
                else str(v).lower()
                if isinstance(v, bool)
                else str(v)
                for k, v in raw.items()
            }
            if f.get("official_close_source") and not r.get("official_close_source"):
                r["official_close_source"] = f["official_close_source"]
            obs = day(r[DATE_FIELD[f["kind"]]])
            if not start <= obs <= end:
                raise ValueError("record outside attested partition")
            known = timestamp(r.get("known_at") or f["vintage_at"])
            if known > timestamp(f["retrieved_at"]):
                raise ValueError("row vintage after source retrieval")
            if (
                f["kind"] == "sep"
                and r.get("lastupdated")
                and day(r["lastupdated"]) > known.date()
            ):
                raise ValueError("SEP revision postdates asserted vintage")
            if known >= cutoff(formation) or obs > formation:
                continue
            if f["kind"] in {"quotes", "sep", "ciz"} and known.date() < obs:
                raise ValueError("quote known before session")
            original = r.get("evidence_ref") or r.get("source") or f["source"]
            r.update(
                known_at=known.isoformat(),
                provider=f["provider"],
                source=f"{original} [{f['sha256']} row {i}]",
            )
            tables[f["kind"]].append(r)
            n += 1
        receipts.append({**f, "records": i, "available_records": n})
    return tables, receipts


def latest(rows):
    if not rows:
        return None
    when = max(timestamp(r["known_at"]) for r in rows)
    chosen = [r for r in rows if timestamp(r["known_at"]) == when]
    if len(chosen) != 1:
        raise ValueError("ambiguous observations at the same vintage")
    return chosen[0]


def links_on(rows, when):
    # Resolve revisions per permanent class before applying its inclusive end date.
    grouped = defaultdict(list)
    for r in rows:
        if day(r["effective_from"]) <= when:
            grouped[r["security_id"]].append(r)
    current = {}
    for sid, history in grouped.items():
        start = max(day(r["effective_from"]) for r in history)
        link = latest([r for r in history if day(r["effective_from"]) == start])
        if not link.get("effective_until") or day(link["effective_until"]) >= when:
            current[sid] = link
    return current


def entitlement_chain(sid, events_by_security, coverage, close):
    """Collect the covered portion of the session needed to value an opening share."""
    pending = [sid]
    visited = set()
    terms = []
    while pending:
        security = pending.pop()
        if security in visited:
            continue
        visited.add(security)
        receipt = latest(coverage.get(security))
        if (
            not receipt
            or receipt["complete"] != "true"
            or timestamp(receipt["known_at"]) < close
        ):
            raise Unavailable(f"incomplete session event coverage for {security}")
        for event in events_by_security.get(security, ()):
            terms.append(event)
            if event["action"] in {"stock_merger", "spinoff"}:
                successor = event.get("successor")
                if not successor or successor == security:
                    raise Unavailable("unresolved successor security")
                pending.append(successor)
    if len(visited) > 1 and len({e["provider"] for e in terms}) > 1:
        raise Unavailable("cross-provider successor action order unverified")
    return terms


def action_return(sid, before, after, events, session):
    """One-session shareholder wealth change with complete, ordered entitlement evidence."""
    opening = before.get(sid, {})
    if not opening.get("raw") or opening.get("official_close") is not True:
        raise Unavailable("missing verified opening close")
    book = Book(D(0), False, positions={sid: D(1)}, reinvest_distributions=False)
    # Book.nav requires a mark only for shares still held after all entitlements.
    marks = {
        k: D(str(v["raw"]))
        for k, v in after.items()
        if v["raw"] and v.get("official_close") is True
    }
    try:
        order = [int(r["sequence"]) for r in events]
    except (KeyError, TypeError, ValueError) as exc:
        raise Unavailable("missing or invalid same-day action order") from exc
    if len(set(order)) != len(order):
        raise Unavailable("ambiguous same-day action order")
    actions = []
    for r in sorted(events, key=lambda r: int(r["sequence"])):
        kind = r["action"]
        if r.get("currency", "USD") != "USD":
            raise Unavailable("non-USD event consideration")
        if kind == "cash_liquidation":
            kind = (
                "cash_merger"  # Same terminal cash entitlement in the existing ledger.
            )
        if kind not in {
            "dividend",
            "special",
            "return_of_capital",
            "split",
            "stock_merger",
            "cash_merger",
            "spinoff",
            "worthless",
        }:
            raise Unavailable("unresolved event or terminal consideration")
        cash = number(r.get("cash_per_share"), minimum=0)
        if (
            kind
            in {
                "worthless",
                "stock_merger",
                "cash_merger",
                "dividend",
                "special",
                "return_of_capital",
            }
            and cash is None
        ):
            raise Unavailable("missing explicit cash consideration")
        if kind == "worthless" and cash != 0:
            raise Unavailable("inconsistent worthless determination")
        act = Action(
            r["event_id"],
            r.get("security_id", sid),
            day(r["effective"]),
            kind,
            r["source"],
            D(str(cash or 0)),
            D(str(number(r.get("ratio"), minimum=0) or 0)),
            r.get("successor") or None,
        )
        actions.append(act)
    book.advance(session, D(0), actions, marks)
    return float(book.nav(marks) / D(str(opening["raw"])) - 1)


def load_market(path: Path, formation: date) -> dict:
    """Return formation snapshots, mapped tape, actions, coverage exceptions and receipts."""
    tables, receipts = read_tables(path, formation)
    schedule = cached_schedule(formation - timedelta(days=45), formation)
    prev, session = schedule.days[-2:]
    provider_links = defaultdict(list)
    for link in tables["links"]:
        provider_links[link["provider"]].append(link)
    active = {}
    for links in provider_links.values():
        for sid, link in links_on(links, session).items():
            if sid in active and (active[sid]["cik"], active[sid]["currency"]) != (
                link["cik"],
                link["currency"],
            ):
                raise ValueError("conflicting issuer or currency for permanent class")
            active[sid] = link
    link_cache = {}
    by_key = defaultdict(list)
    issues = []
    dates = [day(r[DATE_FIELD[k]]) for k in ("sep", "ciz", "quotes") for r in tables[k]]
    closes = {}
    if dates:
        calendar = cached_schedule(min(min(dates), prev), max(max(dates), session))
        closes = dict(zip(calendar.days, calendar.closes, strict=True))
    for kind in ("sep", "ciz", "quotes"):
        for r in tables[kind]:
            q = quote_fields(kind, r)
            dt = day(q["date"])
            if dt not in closes or timestamp(r["known_at"]) < closes[dt]:
                issues.append(
                    {
                        "date": str(dt),
                        "key": q["key"],
                        "source": r["source"],
                        "reason": "missing session or premature close vintage",
                    }
                )
                continue
            cache_key = (r["provider"], dt)
            if cache_key not in link_cache:
                lookup = {}
                for sid, link in links_on(provider_links[r["provider"]], dt).items():
                    if link["currency"] != "USD":
                        continue
                    k = (link["provider"], link["provider_key"])
                    if k in lookup:
                        raise ValueError(
                            "one historical provider key maps to multiple classes"
                        )
                    lookup[k] = (sid, link)
                link_cache[cache_key] = lookup
            match = link_cache[cache_key].get((r["provider"], q["key"]))
            if match is None:
                issues.append(
                    {
                        "date": str(dt),
                        "key": q["key"],
                        "source": r["source"],
                        "reason": "missing effective USD security mapping",
                    }
                )
                continue
            sid, link = match
            q.update(
                security_id=sid,
                provider=r["provider"],
                mapping=link,
                known_at=r["known_at"],
                source=r["source"],
            )
            by_key[sid, dt].append(q)
    tape = {k: latest(v) for k, v in sorted(by_key.items())}
    before = {sid: q for (sid, d), q in tape.items() if d == prev}
    after = {sid: q for (sid, d), q in tape.items() if d == session}
    events = defaultdict(list)
    for r in tables["events"]:
        events[r["security_id"], r["event_id"]].append(r)
    events = [latest(rows) for rows in events.values()]
    snapshots = {}
    rosters = defaultdict(list)
    for r in tables["rosters"]:
        if day(r["session"]) == session:
            rosters[r["cik"]].append(r)
    for cik in sorted({link["cik"] for link in active.values()} - rosters.keys()):
        issues.append(
            {"cik": cik, "reason": "missing independent complete class roster"}
        )
    for cik, versions in sorted(rosters.items()):
        r = latest(versions)
        try:
            ids = r["class_ids"].split("|")
            expected = {sid for sid, link in active.items() if link["cik"] == cik}
            if (
                r["complete"] != "true"
                or set(ids) != expected
                or len(set(ids)) != len(ids)
            ):
                raise Unavailable("incomplete or inconsistent class roster")
            classes = []
            for sid in ids:
                q = after.get(sid)
                if not q or not q["raw"]:
                    raise Unavailable(f"missing raw close for {sid}")
                if not q["official_close"]:
                    raise Unavailable(
                        f"official regular close basis unverified for {sid}"
                    )
                link = q["mapping"]
                candidates = [
                    s
                    for s in tables["shares"]
                    if s["security_id"] == sid
                    and s["basis_through"] == str(session)
                    and day(s["shares_date"]) <= session
                    and timestamp(s["known_at"]) < cutoff(session)
                ]
                if q.get("native_shares_thousands") and timestamp(
                    q["known_at"]
                ) < cutoff(session):
                    candidates.append(
                        {
                            "tag": "crsp:DlyShrOut",
                            "accession": None,
                            "record_id": q["key"] + "/" + str(session),
                            "shares_date": str(session),
                            "count": q["native_shares_thousands"] * 1000,
                            "disclosed": q["known_at"],
                            "known_at": q["known_at"],
                            "source": q["source"],
                            "basis_source": q["source"],
                            "basis_through": str(session),
                            "verified": "true",
                        }
                    )
                if not candidates:
                    raise Unavailable(f"missing share basis for {sid}")
                newest = max(s["shares_date"] for s in candidates)
                s = latest([s for s in candidates if s["shares_date"] == newest])
                classes.append(
                    {
                        "security_id": sid,
                        "currency": link["currency"],
                        "raw_official_close": True,
                        "mapping_source": link["source"],
                        "mapping_known_at": link["known_at"],
                        "effective_from": link["effective_from"],
                        "effective_until": link.get("effective_until"),
                        "ticker": link["ticker"],
                        "price_date": str(session),
                        "raw_close": q["raw"],
                        "quote_known_at": q["known_at"],
                        "price_source": q["source"],
                        "official_close_source": q.get("official_close_source")
                        or q["source"],
                        "shares_source": s["source"],
                        "shares_accession": s["accession"],
                        "share_record_id": s.get("record_id"),
                        "share_tag": s["tag"],
                        "shares_date": s["shares_date"],
                        "shares": s["count"],
                        "shares_disclosed": s["disclosed"],
                        "shares_known_at": s["known_at"],
                        "share_changes_verified_through": s["basis_through"],
                        "share_basis_source": s["basis_source"],
                        "class_instant_verified": s["verified"] == "true",
                    }
                )
            clocks = [
                r["known_at"],
                *[
                    c[k]
                    for c in classes
                    for k in ("mapping_known_at", "quote_known_at", "shares_known_at")
                ],
            ]
            snap = {
                "cik": cik,
                "session": str(session),
                "known_at": max(clocks, key=timestamp),
                "source": r["source"],
                "all_common_classes_verified": True,
                "classes": classes,
            }
            issuer_cap(snap, cik, session, formation)
            snapshots[cik] = snap
        except Unavailable as exc:
            issues.append({"cik": cik, "reason": str(exc), "source": r["source"]})
    session_events = defaultdict(list)
    for event in events:
        if day(event["effective"]) == session:
            session_events[event["security_id"]].append(event)
    coverage = defaultdict(list)
    for receipt in tables["coverage"]:
        if day(receipt["session"]) == session:
            coverage[receipt["security_id"]].append(receipt)
    returns = {}
    for sid in sorted(set(active) | set(before) | set(after) | set(session_events)):
        q = after.get(sid, {})
        terms = session_events.get(sid, [])
        try:
            if (
                q.get("provider_return") is not None
                and q.get("return_start") == str(prev)
                and q["delisting_included"] in ("Y", "N")
            ):
                if (
                    terms
                    and q["delisting_included"] == "N"
                    and any(
                        e["action"]
                        in {
                            "cash_merger",
                            "cash_liquidation",
                            "stock_merger",
                            "bankruptcy",
                            "delisting",
                            "worthless",
                        }
                        for e in terms
                    )
                ):
                    raise Unavailable(
                        "reported return excludes unresolved terminal component"
                    )
                value, method = q["provider_return"], "provider daily total return"
            else:
                chain = entitlement_chain(
                    sid, session_events, coverage, schedule.closes[-1]
                )
                value, method = (
                    action_return(sid, before, after, chain, session),
                    "action ledger",
                )
            returns[sid] = {"value": value, "method": method}
        except ValueError as exc:
            returns[sid] = {"value": None, "reason": str(exc)}
    for q in tape.values():
        q["dollar_volume"] = (
            q["raw"] * q["volume_raw"]
            if q["raw"] and q["volume_raw"] is not None
            else None
        )
    liquidity = {}
    for sid in returns:
        volumes = [
            tape[sid, d]["dollar_volume"]
            for d in schedule.days[-20:]
            if (sid, d) in tape and tape[sid, d]["dollar_volume"] is not None
        ]
        liquidity[sid] = {
            "observed_sessions": len(volumes),
            "required_sessions": 20,
            "median_dollar_volume": median(volumes) if len(volumes) == 20 else None,
        }
    return {
        "formation": str(formation),
        "session": str(session),
        "previous_session": str(prev),
        "manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "receipts": receipts,
        "snapshots": snapshots,
        "quotes": list(tape.values()),
        "links": tables["links"],
        "share_evidence": tables["shares"],
        "events": events,
        "return_coverage": tables["coverage"],
        "session_returns": returns,
        "liquidity": liquidity,
        "enterprise": tables["enterprise"],
        "issues": issues,
    }
