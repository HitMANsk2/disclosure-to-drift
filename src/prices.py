"""Frozen exchange schedules and point-in-time class-level market observations."""

from bisect import bisect_right
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

import exchange_calendars as xcals

from src.financials import Unavailable
from src.sec_client import NY, cutoff, timestamp

SHARE_TAGS = {
    "dei:EntityCommonStockSharesOutstanding",
    "us-gaap:CommonStockSharesOutstanding",
}


@dataclass(frozen=True)
class Schedule:
    """Complete regular sessions for an inclusive coverage interval and source vintage."""

    first: date
    last: date
    closes: tuple[datetime, ...]
    source: str
    known_at: datetime | None = None

    def __post_init__(self):
        days = self.days
        if not self.source or tuple(sorted(set(days))) != days or not days:
            raise ValueError("schedule requires unique ordered sessions and source")
        if not self.first <= days[0] <= days[-1] <= self.last:
            raise ValueError("session outside declared calendar coverage")

    @property
    def days(self) -> tuple[date, ...]:
        return tuple(timestamp(t).date() for t in self.closes)

    def month(self, month: str) -> tuple[datetime, datetime]:
        start = date.fromisoformat(month + "-01")
        end = start.replace(day=monthrange(start.year, start.month)[1])
        if self.first > start or self.last < end:
            raise Unavailable("incomplete calendar month")
        closes = [t for t in self.closes if start <= timestamp(t).date() <= end]
        if len(closes) < 2:
            raise Unavailable("missing formation sessions")
        return closes[-2], closes[-1]

    def event(self, usable: datetime, horizon: int = 63) -> tuple[datetime, datetime]:
        day = timestamp(usable).date()
        i = bisect_right(self.days, day)
        if day < self.first or horizon < 1 or i + horizon >= len(self.closes):
            raise Unavailable("incomplete event calendar")
        return self.closes[i], self.closes[i + horizon]


def diagnostic_schedule(first: date, last: date) -> Schedule:
    """Pinned reconstructed XNYS history for diagnostics. Production supplies dated schedules."""
    cal = xcals.get_calendar(
        "XNYS", start=first - timedelta(days=5), end=last + timedelta(days=5)
    )
    sessions = cal.sessions_in_range(first.isoformat(), last.isoformat())
    return Schedule(
        first,
        last,
        tuple(cal.session_close(s).to_pydatetime().astimezone(NY) for s in sessions),
        "exchange-calendars 4.13.3 XNYS reconstruction",
    )


@dataclass(frozen=True)
class Quote:
    security_id: str
    day: date
    raw_close: Decimal
    usable: datetime
    source: str
    volume: Decimal | None = None
    official_regular: bool = True


@dataclass(frozen=True)
class Shares:
    security_id: str
    measured: date
    count: Decimal
    disclosed: datetime
    usable: datetime
    source: str
    tag: str
    verified_class_instant: bool
    basis_through: date | None = None
    accession: str | None = None


@dataclass(frozen=True)
class Split:
    security_id: str
    effective: date
    ratio: Decimal
    usable: datetime
    source: str


def quote_at(
    quotes: list[Quote], security_id: str, day: date, before: datetime
) -> Quote:
    rows = [
        r
        for r in quotes
        if r.security_id == security_id
        and r.day == day
        and timestamp(r.usable).date() >= day
        and r.source
        and r.official_regular
        and timestamp(r.usable) < before
    ]
    if not rows:
        raise Unavailable("missing official close at cutoff")
    latest = max(r.usable for r in rows)
    current = [r for r in rows if r.usable == latest]
    if len({r.raw_close for r in current}) != 1:
        raise Unavailable("conflicting close vintage")
    row = min(current, key=lambda r: r.source)
    if not row.raw_close.is_finite() or row.raw_close <= 0:
        raise Unavailable("invalid closing price")
    if len({r.volume for r in current}) > 1:
        from dataclasses import replace

        return replace(row, volume=None)
    return row


def share_basis(
    rows: list[Shares],
    splits: list[Split],
    security_id: str,
    day: date,
    *,
    accepted_tags: set[str] | frozenset[str] = frozenset(SHARE_TAGS),
) -> tuple[Shares, Decimal]:
    before = cutoff(day)
    valid = [
        r
        for r in rows
        if r.security_id == security_id
        and r.source
        and r.tag in accepted_tags
        and r.verified_class_instant
        and 0 <= (day - r.measured).days <= 180
        and timestamp(r.disclosed).date() >= r.measured
        and timestamp(r.disclosed) <= timestamp(r.usable) < before
        and r.count.is_finite()
        and r.count > 0
        and r.measured <= (r.basis_through or r.measured) <= day
    ]
    if not valid:
        raise Unavailable("no qualifying class shares")
    newest = max((r.measured, r.usable) for r in valid)
    latest = [r for r in valid if (r.measured, r.usable) == newest]
    if len({(r.count, r.basis_through or r.measured) for r in latest}) != 1:
        raise Unavailable("conflicting class shares")
    row = min(latest, key=lambda r: r.source)
    basis_date = row.basis_through or row.measured
    relevant = [
        s
        for s in splits
        if s.security_id == security_id
        and basis_date < s.effective <= day
        and timestamp(s.usable) < before
    ]
    factor = Decimal(1)
    for effective in sorted({s.effective for s in relevant}):
        versions = [s for s in relevant if s.effective == effective]
        vintage = max(s.usable for s in versions)
        ratios = {s.ratio for s in versions if s.usable == vintage}
        if len(ratios) != 1 or not all(s.source for s in versions):
            raise Unavailable("unresolved split")
        ratio = ratios.pop()
        if not ratio.is_finite() or ratio <= 0:
            raise Unavailable("invalid split")
        factor *= ratio
    return row, factor
