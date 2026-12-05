"""Signed holdings, cash availability and corporate actions in one originating leg."""

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction

from src.financials import Unavailable
from src.portfolio import Formation

D = Decimal
ZERO = D(0)


def decimal_weight(w: Fraction) -> Decimal:
    return D(w.numerator) / D(w.denominator)


@dataclass(frozen=True)
class Action:
    """Effective entitlement terms, already adjusted for applicable due bills."""

    event_id: str
    security_id: str
    effective: date
    kind: str
    source: str
    cash_per_share: Decimal = ZERO
    ratio: Decimal = ZERO
    successor: str | None = None
    payable: date | None = None
    cash_in_lieu_price: Decimal | None = None
    basis_reduction: Decimal = ZERO


@dataclass(frozen=True)
class Claim:
    security_id: str
    amount: Decimal
    payable: date | None
    release_restricted: bool = False


@dataclass(frozen=True)
class Fill:
    security_id: str
    requested: Decimal
    filled: Decimal
    cash_used: Decimal
    unfilled: Decimal
    reason: str
    borrow_shares: Decimal


@dataclass
class Book:
    cash: Decimal
    whole: bool
    positions: dict[str, Decimal] = field(default_factory=dict)
    restricted: dict[str, Decimal] = field(default_factory=dict)
    claims: dict[str, Claim] = field(default_factory=dict)
    collateral: Decimal = ZERO
    traded: Decimal = ZERO
    basis_reductions: dict[str, Decimal] = field(default_factory=dict)
    per_share_basis: dict[str, Decimal] = field(default_factory=dict)
    applied: set[str] = field(default_factory=set)
    last_day: date | None = None

    # A single-session return values cash entitlements at the close.
    reinvest_distributions: bool = True

    def nav(self, marks: dict[str, Decimal]) -> Decimal:
        """Value all held exposures at the requested close, including unsettled claims."""
        value = (
            self.cash
            + self.collateral
            + sum(self.restricted.values())
            + sum(c.amount for c in self.claims.values())
        )
        for sid, n in self.positions.items():
            if n:
                price = marks.get(sid)
                if price is None or not price.is_finite() or price <= 0:
                    raise Unavailable(f"unresolved held mark for {sid}")
                value += n * price
        return value

    def _settle(self, day: date) -> None:
        for key, claim in list(self.claims.items()):
            if claim.payable is not None and claim.payable <= day:
                self.cash += claim.amount
                if claim.release_restricted:
                    self.cash += self.restricted.pop(claim.security_id, ZERO)
                del self.claims[key]

    def _action(self, a: Action, marks: dict[str, Decimal]) -> None:
        n = self.positions.get(a.security_id, ZERO)
        if not a.source or not a.event_id or a.event_id in self.applied:
            raise ValueError("corporate action needs a unique sourced entitlement")
        if a.payable is not None and a.payable < a.effective:
            raise ValueError("invalid settlement date")
        self.applied.add(a.event_id)
        if not n:
            return
        amount = n * a.cash_per_share
        if a.kind in {"dividend", "special", "return_of_capital"}:
            self.basis_reductions[a.security_id] = (
                self.basis_reductions.get(a.security_id, ZERO) + n * a.basis_reduction
            )
            if a.security_id in self.per_share_basis:
                self.per_share_basis[a.security_id] = max(
                    ZERO, self.per_share_basis[a.security_id] - a.basis_reduction
                )
            if not self.whole and self.reinvest_distributions:
                price = marks.get(a.security_id)
                if price is None or not price.is_finite() or price <= 0:
                    raise Unavailable("missing ex-date reinvestment mark")
                units = amount / price
                if a.security_id in self.per_share_basis and n + units:
                    self.per_share_basis[a.security_id] = (
                        n * self.per_share_basis[a.security_id] + amount
                    ) / (n + units)
                self.positions[a.security_id] += units
                return
        elif a.kind == "split":
            if a.ratio <= 0:
                raise ValueError("nonpositive split")
            if a.security_id in self.per_share_basis:
                self.per_share_basis[a.security_id] /= a.ratio
            exact = n * a.ratio
            self.positions[a.security_id] = exact
            if self.whole and exact != int(exact):
                if a.cash_in_lieu_price is None:
                    raise Unavailable("unresolved fractional split entitlement")
                self.positions[a.security_id] = D(int(exact))
                amount += (exact - int(exact)) * a.cash_in_lieu_price
        elif a.kind in {"cash_merger", "worthless"}:
            self.per_share_basis.pop(a.security_id, None)
            del self.positions[a.security_id]
        elif a.kind in {"stock_merger", "spinoff"}:
            if not a.successor or a.successor == a.security_id or a.ratio <= 0:
                raise ValueError("invalid successor terms")
            units = n * a.ratio
            if self.whole and units != int(units):
                if a.cash_in_lieu_price is None:
                    raise Unavailable("unresolved fractional delivery")
                amount += (units - int(units)) * a.cash_in_lieu_price
                units = D(int(units))
            # Successor basis allocation requires separate documented terms.
            self.per_share_basis.pop(a.security_id, None)
            self.per_share_basis.pop(a.successor, None)
            self.positions[a.successor] = self.positions.get(a.successor, ZERO) + units
            if a.kind == "stock_merger":
                del self.positions[a.security_id]
                self.restricted[a.successor] = self.restricted.get(
                    a.successor, ZERO
                ) + self.restricted.pop(a.security_id, ZERO)
        else:
            raise Unavailable(f"unresolved action {a.kind}")
        release = a.kind in {"cash_merger", "worthless"} and n < 0
        if amount or release:
            self.claims[a.event_id] = Claim(a.security_id, amount, a.payable, release)

    def advance(
        self, day: date, rf: Decimal, actions: list[Action], marks: dict[str, Decimal]
    ) -> None:
        """Accrue opening free cash, then apply the day's terms and settlements atomically."""
        if self.last_day is not None and day <= self.last_day:
            raise ValueError("ledger dates must advance")
        if not rf.is_finite() or rf <= -1:
            raise ValueError("invalid daily RF")
        new = deepcopy(self)
        if new.whole and new.last_day is not None:
            new.cash += max(ZERO, new.cash) * rf
        for a in actions:
            if a.effective != day:
                raise ValueError("action on wrong ledger date")
            new._action(a, marks)
        new._settle(day)
        new.last_day = day
        self.__dict__.update(new.__dict__)

    def _trade(self, sid: str, n: Decimal, price: Decimal) -> None:
        old = self.positions.get(sid, ZERO)
        self.cash -= n * price
        self.traded += abs(n) * price
        if n > 0 and old < 0:
            release = self.restricted.get(sid, ZERO) * min(n, -old) / (-old)
            self.cash += release
            self.restricted[sid] = self.restricted.get(sid, ZERO) - release
        if n < 0:
            proceeds = max(ZERO, -n - max(old, ZERO)) * price
            self.cash -= proceeds
            self.restricted[sid] = self.restricted.get(sid, ZERO) + proceeds
        remaining = old + n
        if not remaining:
            self.per_share_basis.pop(sid, None)
        elif not old or old * remaining < 0:
            self.per_share_basis[sid] = price
        elif old * n > 0 and sid in self.per_share_basis:
            self.per_share_basis[sid] = (
                old * self.per_share_basis[sid] + n * price
            ) / remaining
        self.positions[sid] = remaining

    def rebalance(
        self,
        desired: dict[str, Decimal],
        marks: dict[str, Decimal],
        suspended: set[str],
    ) -> list[Fill]:
        """Trade changes including liquidations. Preserve orders on funding failure.

        Process executable sells together first. If cash cannot fund the remaining
        buy basket, leave that basket unfilled and report every original order.
        """
        orders = []
        for sid in sorted(set(desired) | set(self.positions)):
            target = desired.get(sid, ZERO)
            if self.whole and target != int(target):
                raise ValueError("whole-share target required")
            diff = target - self.positions.get(sid, ZERO)
            if diff:
                orders.append((sid, diff))
        ready, fills = [], []
        for sid, diff in orders:
            if sid in suspended:
                fills.append(Fill(sid, diff, ZERO, ZERO, diff, "suspended", ZERO))
            elif sid not in marks or not marks[sid].is_finite() or marks[sid] <= 0:
                raise Unavailable(f"missing execution close for {sid}")
            else:
                ready.append((sid, diff))
        book = deepcopy(self)

        def trade(sid, diff):
            book._trade(sid, diff, marks[sid])
            fills.append(
                Fill(
                    sid,
                    diff,
                    diff,
                    diff * marks[sid],
                    ZERO,
                    "filled",
                    max(ZERO, -book.positions[sid]),
                )
            )

        for sid, diff in ready:
            if diff < 0:
                trade(sid, diff)
        buys = [(s, n) for s, n in ready if n > 0]
        needed = sum(n * marks[s] for s, n in buys)
        released = sum(
            book.restricted.get(s, ZERO)
            * min(n, -book.positions[s])
            / (-book.positions[s])
            for s, n in buys
            if book.positions.get(s, ZERO) < 0
        )
        if book.whole and needed > book.cash + released:
            fills.extend(
                Fill(s, n, ZERO, ZERO, n, "funding shortfall", ZERO) for s, n in buys
            )
        else:
            for sid, diff in buys:
                trade(sid, diff)
        self.__dict__.update(book.__dict__)
        return fills


def execute_leg(
    formation: Formation,
    book: Book,
    group: int,
    day: date,
    marks: dict[str, Decimal],
    suspended: set[str],
    *,
    ew: bool = False,
    order_split_factors: dict[str, Decimal] | None = None,
) -> list[Fill]:
    """Execute the frozen leg after marking outgoing holdings and applying mechanical actions."""
    if (
        day != formation.execution.date()
        or formation.status != "formed"
        or not 1 <= group <= 5
    ):
        raise ValueError("prescribed formation and execution required")
    sign = -1 if group == 5 else 1
    desired = {}
    for t in formation.targets:
        if t.quintile != group:
            continue
        w = t.ew if ew else t.vw
        if book.whole:
            n = sign * int(Fraction(formation.budget) * w / Fraction(t.quote.raw_close))
            adjusted = D(n) * (order_split_factors or {}).get(t.security_id, D(1))
            desired[t.security_id] = D(int(adjusted))
        elif t.security_id in suspended:
            # Incumbent shares stay put and incoming dollars remain unallocated.
            desired[t.security_id] = book.positions.get(t.security_id, ZERO)
        else:
            price = marks.get(t.security_id)
            if price is None or not price.is_finite() or price <= 0:
                raise Unavailable(f"missing execution close for {t.security_id}")
            desired[t.security_id] = sign * formation.budget * decimal_weight(w) / price
    return book.rebalance(desired, marks, suspended)


def linked_delisting_return(
    regular: float, terminal: float, *, regular_includes_payoff: bool
) -> float:
    """Use a separate terminal payoff once."""
    from math import isfinite

    if not isfinite(regular) or regular < -1:
        raise Unavailable("invalid regular return")
    if regular_includes_payoff:
        return regular
    if not isfinite(terminal) or terminal < -1:
        raise Unavailable("invalid terminal return")
    return (1 + regular) * (1 + terminal) - 1


def cost_sensitivity(
    gross: Decimal,
    traded_per_dollar_long: Decimal,
    short_years_per_dollar: Decimal,
    annual_borrow_bps: Decimal,
) -> dict:
    """One-way costs on actual both-leg notional, including entry and liquidation."""
    borrow = short_years_per_dollar * annual_borrow_bps / 10000
    return {
        "net": {
            str(b): gross - borrow - traded_per_dollar_long * b / 10000
            for b in (5, 10, 25, 50)
        },
        "break_even_bps": (gross - borrow) * 10000 / traded_per_dollar_long
        if traded_per_dollar_long
        else None,
        "borrow_drag": borrow,
    }
