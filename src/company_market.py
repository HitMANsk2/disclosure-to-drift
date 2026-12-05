"""Point-in-time USD common-equity capitalization from normalized class evidence."""

from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from src.financials import Unavailable
from src.prices import (
    SHARE_TAGS,
    Quote,
    Shares,
    diagnostic_schedule,
    quote_at,
    share_basis,
)
from src.sec_client import cutoff, timestamp


def private_output(path: Path, filenames=()) -> Path:
    """Validate the caller's explicit external export directory before reading private inputs."""
    project = Path(__file__).resolve().parents[1]
    dest = path.resolve()
    # samefile also recognizes case variants on case-insensitive volumes.
    if path.absolute().is_relative_to(project) or any(
        parent.exists() and parent.samefile(project) for parent in (dest, *dest.parents)
    ):
        raise ValueError("choose a private output outside the public checkout")
    for name in filenames:
        target = dest / name
        if target.is_symlink() or (target.exists() and target.stat().st_nlink > 1):
            raise ValueError(f"private output cannot overwrite a linked file: {name}")
    return dest


def positive_amount(value) -> Decimal:
    result = Decimal(str(value))
    if not result.is_finite() or result <= 0:
        raise Unavailable("expected positive finite amount")
    return result


@lru_cache(maxsize=6)
def session_close(day):
    return diagnostic_schedule(day, day).closes[-1]


def issuer_cap(
    snapshot: dict | None, cik: str, session: date, formation: date
) -> float:
    """Sum all common classes at an official raw close, with verified split/share basis."""
    if not snapshot:
        raise Unavailable("no dated complete common-class market snapshot")
    if (
        session > formation
        or snapshot["cik"] != cik
        or snapshot["session"] != str(session)
        or snapshot["all_common_classes_verified"] is not True
        or not snapshot["source"]
        or not session <= timestamp(snapshot["known_at"]).date() <= formation
    ):
        raise Unavailable("issuer, coverage, session or evidence clock mismatch")
    total, seen = Decimal(0), set()
    for c in snapshot["classes"]:
        sid = c["security_id"]
        if (
            not sid
            or sid in seen
            or c["currency"] != "USD"
            or c["raw_official_close"] is not True
            or not c["mapping_source"]
            or not c["share_basis_source"]
            or c["share_changes_verified_through"] != str(session)
            or date.fromisoformat(c["effective_from"]) > session
            or (
                c.get("effective_until")
                and date.fromisoformat(c["effective_until"]) < session
            )
            or timestamp(c["mapping_known_at"]) > timestamp(snapshot["known_at"])
            or not session_close(session)
            <= timestamp(c["quote_known_at"])
            <= timestamp(snapshot["known_at"])
            or timestamp(c["shares_known_at"]) >= cutoff(session)
            or timestamp(c["shares_known_at"]) > timestamp(snapshot["known_at"])
        ):
            raise Unavailable(
                "incomplete class identity, price basis or share roll-forward"
            )
        seen.add(sid)
        quote = Quote(
            sid,
            date.fromisoformat(c["price_date"]),
            positive_amount(c["raw_close"]),
            timestamp(c["quote_known_at"]),
            c["price_source"],
        )
        q = quote_at([quote], sid, session, cutoff(formation))
        shares = Shares(
            sid,
            date.fromisoformat(c["shares_date"]),
            positive_amount(c["shares"]),
            timestamp(c["shares_disclosed"]),
            timestamp(c["shares_known_at"]),
            c["shares_source"],
            c["share_tag"],
            c["class_instant_verified"] is True,
            basis_through=session,
            accession=c["shares_accession"],
        )
        tags = SHARE_TAGS
        if (
            shares.tag == "crsp:DlyShrOut"
            and c.get("share_record_id")
            and shares.measured == session
            and c["share_basis_source"] == c["shares_source"]
        ):
            tags = SHARE_TAGS | {"crsp:DlyShrOut"}
        elif not shares.accession:
            raise Unavailable("missing shares accession")
        current, _ = share_basis([shares], [], sid, session, accepted_tags=tags)
        total += q.raw_close * current.count
    if not seen:
        raise Unavailable("empty common-class set")
    return float(total)


def enterprise_multiple(
    cap: float, bridge: dict | None, accession: str, formation: date
) -> float:
    """Use an explicit EV bridge and same-anchor reconciled positive annual EBIT in USD."""
    if not bridge:
        raise Unavailable("missing verified debt, preferred, NCI, cash and EBIT bridge")
    if (
        bridge["anchor_accession"] != accession
        or bridge["currency"] != "USD"
        or bridge["scope_verified"] is not True
        or not bridge["source"]
        or timestamp(bridge["known_at"]) >= cutoff(formation)
    ):
        raise Unavailable("unverified enterprise and EBIT scope or availability")
    values = [Decimal(str(bridge[k])) for k in ("debt", "preferred", "nci", "cash")]
    if any(not v.is_finite() or v < 0 for v in values):
        raise Unavailable("incomparable EV component")
    debt, preferred, nci, cash = values
    ebit = Decimal(str(bridge["ebit"]))
    if not ebit.is_finite() or ebit <= 0:
        raise Unavailable("positive reconciled EBIT required")
    ev = positive_amount(cap) + debt + preferred + nci - cash
    if ev <= 0:
        raise Unavailable(
            "nonpositive enterprise value outside positive-multiple screen"
        )
    return float(ev / ebit)
