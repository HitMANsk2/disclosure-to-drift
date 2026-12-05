"""Point-in-time consolidated USD statement operands on actual fiscal dates."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import isfinite

from src.sec_client import timestamp


@dataclass(frozen=True)
class Fact:
    cik: str
    concept: str
    start: date | None
    end: date
    value: float
    accession: str
    usable: datetime
    scope: str
    unit: str = "USD"
    equivalent: bool = False
    bridge_verified: bool = False


@dataclass(frozen=True)
class Quarter:
    cik: str
    start: date
    end: date
    year_start: date
    number: int
    scope: str
    accession: str
    usable: datetime

    def __post_init__(self):
        if not (1 <= self.number <= 4 and self.year_start <= self.start <= self.end):
            raise ValueError("invalid fiscal quarter")
        if (self.number == 1) != (self.start == self.year_start):
            raise ValueError("fiscal year start disagrees with quarter number")
        timestamp(self.usable)


@dataclass(frozen=True)
class Operand:
    value: float
    facts: tuple[Fact, ...]

    def combine(self, other: "Operand", sign: int) -> "Operand":
        return Operand(self.value + sign * other.value, self.facts + other.facts)


class Unavailable(ValueError):
    """The inputs cannot establish a unique point-in-time observation."""


class Statement:
    """One issuer, consolidated reporting basis and exclusive information cutoff."""

    def __init__(self, facts: list[Fact], cik: str, scope: str, before: datetime):
        if not scope:
            raise ValueError("verified consolidated reporting basis required")
        self.rows = [
            f
            for f in facts
            if f.cik == cik
            and f.scope == scope
            and f.unit == "USD"
            and timestamp(f.usable) < timestamp(before)
        ]

    def fact(self, tag: str, start: date | None, end: date) -> Operand | None:
        candidates = [
            f for f in self.rows if (f.concept, f.start, f.end) == (tag, start, end)
        ]
        if not candidates:
            return None
        newest = max(f.usable for f in candidates)
        rows = tuple(
            sorted(
                (f for f in candidates if f.usable == newest), key=lambda f: f.accession
            )
        )
        if len({f.value for f in rows}) != 1 or not isfinite(rows[0].value):
            raise Unavailable(f"conflicting or nonfinite {tag} at {end}")
        return Operand(rows[0].value, rows)

    def flow(self, metric: str, start: date, end: date) -> Operand | None:
        """Resolve a duration on the same reporting basis, including verified bridges."""
        if metric == "ni":
            reported = self.fact("ProfitLoss", start, end)
            if reported is not None:
                return reported
            parent = self.fact("NetIncomeLoss", start, end)
            if parent is None or all(f.equivalent for f in parent.facts):
                return parent
            nci = self.fact(
                "NetIncomeLossAttributableToNoncontrollingInterest", start, end
            )
            if nci and all(f.bridge_verified for f in parent.facts + nci.facts):
                return parent.combine(nci, 1)
        elif metric == "cfo":
            total = self.fact("NetCashProvidedByUsedInOperatingActivities", start, end)
            if total is not None:
                return total
            cont = self.fact(
                "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
                start,
                end,
            )
            disc = self.fact(
                "CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations",
                start,
                end,
            )
            if (
                cont
                and disc
                and all(f.bridge_verified for f in cont.facts + disc.facts)
            ):
                return cont.combine(disc, 1)
        elif metric == "revenue":
            return self.fact("Revenue", start, end)
        else:
            raise ValueError(f"unknown metric {metric}")
        return None

    def quarter_flow(self, metric: str, quarter: Quarter) -> Operand:
        """Prefer standalone, then difference compatible consecutive fiscal YTDs."""
        direct = self.flow(metric, quarter.start, quarter.end)
        if direct:
            return direct
        if quarter.number > 1:
            ytd = self.flow(metric, quarter.year_start, quarter.end)
            prior = self.flow(
                metric, quarter.year_start, quarter.start - timedelta(days=1)
            )
            if ytd and prior:
                return ytd.combine(prior, -1)
        raise Unavailable(f"missing {metric} for {quarter.end}")

    def assets(self, end: date) -> Operand:
        value = self.fact("Assets", None, end)
        if value is None or value.value <= 0:
            raise Unavailable(f"missing positive assets at {end}")
        return value


def balance_sheet_accruals(current: dict, prior: dict, depreciation: float) -> float:
    """Annual balance-sheet comparator, scaled by mean opening and closing assets.

    Inputs are current assets, cash, current liabilities, short-term debt, taxes
    payable and assets, on the same verified USD basis at each annual endpoint.
    """
    fields = (
        "current_assets",
        "cash",
        "current_liabilities",
        "short_debt",
        "tax_payable",
    )
    changes = [current[k] - prior[k] for k in fields]
    a, cash, liabilities, debt, taxes = changes
    if not all(
        isfinite(x)
        for x in [*changes, depreciation, prior["assets"], current["assets"]]
    ):
        raise Unavailable("incomplete balance-sheet comparator")
    if min(prior["assets"], current["assets"]) <= 0:
        raise Unavailable("nonpositive comparator assets")
    return (a - cash - liabilities + debt + taxes - depreciation) / (
        (prior["assets"] + current["assets"]) / 2
    )
