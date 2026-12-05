"""Cutoff-only class selection, NYSE breakpoints and frozen leg orders."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from math import isfinite
from statistics import median

from config import PILOT_CIKS
from src.financials import Unavailable
from src.prices import Quote, Schedule, Shares, Split, quote_at, share_basis
from src.sec_client import cutoff, timestamp
from src.signals import Signal


@dataclass(frozen=True)
class Listing:
    cik: str
    security_id: str
    effective: date
    known_at: datetime
    exchange: str
    sic: int | None
    us_incorporated: bool
    us_gaap: bool
    operating: bool
    ordinary_common: bool
    shell: bool
    active: bool
    source: str


@dataclass(frozen=True)
class Target:
    security_id: str
    cik: str
    cutoff: datetime
    quote: Quote
    shares: Shares
    split_factor: Decimal
    cap: Decimal
    signal: Signal
    quintile: int
    vw: Fraction
    ew: Fraction
    signed_quantity: int


@dataclass(frozen=True)
class Formation:
    formation_month: str
    execution: datetime
    budget: Decimal
    breakpoints: tuple[float, ...]
    targets: tuple[Target, ...]
    exclusions: dict[str, str]
    status: str
    size_breakpoints: tuple[Decimal, ...]


def quintile_breaks(values: list) -> tuple:
    """Unweighted inverse empirical CDF at k/5, with exact integer indices."""
    if not values:
        raise Unavailable("empty NYSE reference sample")
    ordered = sorted(values)
    return tuple(ordered[(k * len(ordered) + 4) // 5 - 1] for k in range(1, 5))


def liquid_class(
    classes: list[Listing],
    quotes: list[Quote],
    days: tuple[date, ...],
    day: date,
    exclusions: dict,
) -> Listing | None:
    if len(classes) == 1:
        return classes[0]
    window = days[: days.index(day) + 1][-60:]
    ranked = []
    for listing in classes:
        values = []
        if len(window) == 60:
            for session in window:
                try:
                    row = quote_at(quotes, listing.security_id, session, cutoff(day))
                except Unavailable:
                    continue
                if (
                    row.volume is not None
                    and row.volume.is_finite()
                    and row.volume >= 0
                ):
                    values.append(row.raw_close * row.volume)
        if len(values) >= 40:
            ranked.append((-median(values), listing.security_id, listing))
        else:
            exclusions[listing.security_id] = (
                "insufficient observed dollar-volume history"
            )
    if not ranked:
        return None
    winner = min(ranked, key=lambda x: (x[0], x[1]))[2]
    for _, sid, _ in ranked:
        if sid != winner.security_id:
            exclusions[sid] = "lower class liquidity or stable-ID tie break"
    return winner


def eligible_classes(
    listings: list[Listing], day: date, before: datetime
) -> tuple[dict, dict]:
    """Screen the latest effective, publicly known primary listing for each class."""
    excluded = {}
    versions = defaultdict(list)
    for listing in listings:
        if listing.effective <= day and timestamp(listing.known_at) < before:
            versions[listing.security_id].append(listing)
    issuers = defaultdict(list)
    for sid, rows in versions.items():
        newest = max((r.effective, r.known_at) for r in rows)
        current = {r for r in rows if (r.effective, r.known_at) == newest}
        if len(current) != 1:
            excluded[sid] = "conflicting listing observations"
            continue
        r = current.pop()
        if r.cik.zfill(10) in PILOT_CIKS:
            excluded[sid] = "validation pilot"
        elif not (
            r.source
            and r.active
            and r.us_incorporated
            and r.us_gaap
            and r.operating
            and r.ordinary_common
            and not r.shell
            and r.exchange in {"NYSE", "NYSE American", "Nasdaq"}
            and r.sic is not None
            and 100 <= r.sic <= 9999
            and not (6000 <= r.sic <= 6999 or 4900 <= r.sic <= 4999)
        ):
            excluded[sid] = "ineligible or unverified listing"
        else:
            issuers[r.cik.zfill(10)].append(r)
    return issuers, excluded


def form(
    month: str,
    budget: Decimal,
    schedule: Schedule,
    listings: list[Listing],
    quotes: list[Quote],
    shares: list[Shares],
    splits: list[Split],
    signals: list[Signal],
    *,
    diagnostic: bool = False,
) -> Formation:
    """Freeze VW/EW on common membership. Positive budgets are per leg."""
    formation, execution = schedule.month(month)
    day = timestamp(formation).date()
    before = cutoff(day)
    if not diagnostic and (
        schedule.known_at is None or timestamp(schedule.known_at) >= before
    ):
        raise Unavailable("formation needs an as-known calendar vintage")
    if not budget.is_finite() or budget <= 0:
        raise ValueError("invalid cutoff capital")
    issuers, excluded = eligible_classes(listings, day, before)
    candidates = []
    for cik, classes in sorted(issuers.items()):
        listing = liquid_class(classes, quotes, schedule.days, day, excluded)
        if listing is None:
            continue
        sid = listing.security_id
        try:
            quote = quote_at(quotes, sid, day, before)
            count, split = share_basis(shares, splits, sid, day)
            valid = [
                s
                for s in signals
                if s.cik.zfill(10) == cik
                and timestamp(s.usable) < before
                and 0 <= (day - s.period_end).days <= 180
                and isfinite(s.accrual)
            ]
            if not valid:
                raise Unavailable("no fresh usable signal")
            vintage = max((s.period_end, s.usable) for s in valid)
            current = [s for s in valid if (s.period_end, s.usable) == vintage]
            if len({s.accrual for s in current}) != 1:
                raise Unavailable("conflicting signal vintage")
            candidates.append(
                (
                    listing,
                    quote,
                    count,
                    split,
                    quote.raw_close * count.count * split,
                    current[0],
                )
            )
        except Unavailable as error:
            excluded[sid] = str(error)
    ref = [r for r in candidates if r[0].exchange == "NYSE"]
    breaks = quintile_breaks([r[-1].accrual for r in ref]) if ref else ()
    sizes = quintile_breaks([r[-2] for r in ref]) if ref else ()
    grouped = defaultdict(list)
    for row in candidates:
        grouped[1 + bisect_left(breaks, row[-1].accrual)].append(row)
    if len(set(breaks)) != 4 or not grouped[1] or not grouped[5]:
        return Formation(
            month,
            execution,
            budget,
            breaks,
            (),
            excluded,
            "unformable breakpoints or extremes",
            sizes,
        )
    targets = []
    for group, rows in sorted(grouped.items()):
        total = sum(r[-2] for r in rows)
        for listing, quote, count, split, cap, signal in rows:
            weight = Fraction(cap) / Fraction(total)
            n = int(Fraction(budget) * weight / Fraction(quote.raw_close))
            signed = n if group == 1 else -n if group == 5 else 0
            targets.append(
                Target(
                    listing.security_id,
                    listing.cik,
                    before,
                    quote,
                    count,
                    split,
                    cap,
                    signal,
                    group,
                    weight,
                    Fraction(1, len(rows)),
                    signed,
                )
            )
    return Formation(
        month, execution, budget, breaks, tuple(targets), excluded, "formed", sizes
    )


def size_subset(formation: Formation, segments: set[int]) -> Formation:
    """Keep primary signal breakpoints and renormalize within chosen NYSE size bins."""
    from dataclasses import replace

    rows = [
        t
        for t in formation.targets
        if 1 + bisect_left(formation.size_breakpoints, t.cap) in segments
    ]
    out = []
    for g in range(1, 6):
        members = [t for t in rows if t.quintile == g]
        total = sum(t.cap for t in members)
        for t in members:
            w = Fraction(t.cap) / Fraction(total)
            n = int(Fraction(formation.budget) * w / Fraction(t.quote.raw_close))
            out.append(
                replace(
                    t,
                    vw=w,
                    ew=Fraction(1, len(members)),
                    signed_quantity=n if g == 1 else -n if g == 5 else 0,
                )
            )
    status = (
        "formed"
        if {1, 5} <= {t.quintile for t in rows}
        else "empty size-subset extreme"
    )
    return replace(formation, targets=tuple(out), status=status)
