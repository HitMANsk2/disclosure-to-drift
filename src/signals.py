"""Accrual and conversion signals, retaining every selected operand."""

import itertools
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from src.financials import Fact, Quarter, Statement, Unavailable
from src.sec_client import timestamp


@dataclass(frozen=True)
class Signal:
    cik: str
    period_end: date
    usable: datetime
    accrual: float
    ni: float
    cfo: float
    average_assets: float
    conversion: float | None
    quarterly_accrual: float | None
    revenue_growth: float | None
    accessions: tuple[str, ...]
    operands: tuple[Fact, ...]
    periods: tuple[Quarter, ...] = ()


def accrual_signal(
    facts: list[Fact], quarters: list[Quarter], cik: str, before: datetime, as_of: date
) -> Signal:
    """Newest usable four-quarter signal with a fiscal end at most 180 days old."""
    eligible = sorted(
        (
            q
            for q in quarters
            if q.cik == cik
            and q.end <= as_of
            and timestamp(q.usable) < timestamp(before)
        ),
        key=lambda q: (q.end, q.usable),
    )
    by_end = {}
    for q in eligible:
        old = by_end.get(q.end)
        if old and old.usable == q.usable and old != q:
            raise Unavailable(f"ambiguous fiscal period {q.end}")
        by_end[q.end] = q
    ordered = list(by_end.values())
    failures = []
    for index in range(len(ordered) - 1, 2, -1):
        q = ordered[index]
        if (as_of - q.end).days > 180:
            break
        window = ordered[index - 3 : index + 1]
        if any(
            a.end + timedelta(days=1) != b.start
            or b.number != a.number % 4 + 1
            or (b.number != 1 and a.year_start != b.year_start)
            for a, b in itertools.pairwise(window)
        ):
            continue
        view = Statement(facts, cik, q.scope, before)
        try:
            opening = view.assets(window[0].start - timedelta(days=1))
            closing = view.assets(q.end)
            ni = [view.quarter_flow("ni", x) for x in window]
            cfo = [view.quarter_flow("cfo", x) for x in window]
        except Unavailable as error:
            failures.append(str(error))
            continue
        average = (opening.value + closing.value) / 2
        income = sum(x.value for x in ni)
        cash = sum(x.value for x in cfo)
        selected = tuple(f for x in [opening, closing, *ni, *cfo] for f in x.facts)
        periods = tuple(window)
        quarterly = growth = None
        try:
            prior_assets = view.assets(q.start - timedelta(days=1))
            quarterly = (ni[-1].value - cfo[-1].value) / (
                (prior_assets.value + closing.value) / 2
            )
            selected += prior_assets.facts
        except Unavailable:
            pass
        if index >= 4:
            previous = ordered[index - 4]
            if (
                previous.end + timedelta(days=1) == window[0].start
                and previous.number == q.number
            ):
                try:
                    prev = view.quarter_flow("revenue", previous)
                    now = view.quarter_flow("revenue", q)
                    if prev.value > 0:
                        growth = now.value / prev.value - 1
                        selected += prev.facts + now.facts
                        periods = (previous, *periods)
                except Unavailable:
                    pass
        filings = {x.accession for x in periods} | {f.accession for f in selected}
        usable = max(x.usable for x in (*periods, *selected))
        return Signal(
            cik,
            q.end,
            usable,
            (income - cash) / average,
            income,
            cash,
            average,
            cash / income if income > 0.01 * average else None,
            quarterly,
            growth,
            tuple(sorted(filings)),
            selected,
            periods,
        )
    raise Unavailable("; ".join(failures) or "no fresh complete four-quarter window")


def filing_signal(
    filing: Quarter, facts: list[Fact], quarters: list[Quarter], through: datetime
) -> Signal:
    """First complete as-of reconstruction for this periodic filing and period."""
    through = timestamp(through)
    times = {filing.usable}
    times.update(f.usable for f in facts if f.cik == filing.cik and f.end <= filing.end)
    times.update(
        q.usable for q in quarters if q.cik == filing.cik and q.end <= filing.end
    )
    for instant in sorted(t for t in times if filing.usable <= t <= through):
        try:
            signal = accrual_signal(
                facts,
                [q for q in quarters if q.end <= filing.end],
                filing.cik,
                instant + timedelta(microseconds=1),
                instant.astimezone(through.tzinfo).date(),
            )
        except Unavailable:
            continue
        if signal.period_end == filing.end and filing.accession in signal.accessions:
            return signal
    raise Unavailable("filing has no complete eligible signal")
