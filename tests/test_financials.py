from dataclasses import replace
from datetime import date

import pytest

from src.financials import Fact, Quarter, Statement, Unavailable, balance_sheet_accruals
from src.sec_client import timestamp


def test_signed_bridges_and_ytd_differences_keep_operand_accessions():
    start, mid, end = date(2024, 1, 1), date(2024, 3, 31), date(2024, 6, 30)
    u = timestamp("2024-07-15T12:00:00Z")
    f = Fact(
        "example",
        "NetIncomeLoss",
        start,
        end,
        10,
        "b",
        u,
        "basis",
        bridge_verified=True,
    )
    facts = [
        f,
        replace(
            f, concept="NetIncomeLossAttributableToNoncontrollingInterest", value=-4
        ),
        replace(f, end=mid, value=2, accession="a", equivalent=True),
    ]
    s = Statement(facts, "example", "basis", timestamp("2024-08-01T00:00:00Z"))
    q = Quarter("example", date(2024, 4, 1), end, start, 2, "basis", "b", u)
    value = s.quarter_flow("ni", q)
    assert value.value == 4
    assert {x.accession for x in value.facts} == {"a", "b"}
    with pytest.raises(Unavailable):
        s.quarter_flow("cfo", q)
    cont = replace(
        f,
        concept="NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        value=-7,
    )
    disc = replace(
        f,
        concept="CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations",
        value=2,
    )
    assert (
        Statement([cont, disc], "example", "basis", s.rows[0].usable).flow(
            "cfo", start, end
        )
        is None
    )
    assert (
        Statement([cont, disc], "example", "basis", timestamp("2024-08-01T00:00:00Z"))
        .flow("cfo", start, end)
        .value
        == -5
    )


def test_balance_sheet_comparator():
    a = {
        "current_assets": 50,
        "cash": 10,
        "current_liabilities": 20,
        "short_debt": 5,
        "tax_payable": 2,
        "assets": 100,
    }
    b = {**a, "current_assets": 70, "short_debt": 8}
    assert balance_sheet_accruals(b, a, 3) == 0.2


def test_optional_accrual_and_revenue_use_all_operand_and_period_clocks():
    from datetime import timedelta
    from itertools import pairwise

    from src.signals import accrual_signal

    ends = [
        date(2017, 9, 30),
        date(2017, 12, 31),
        date(2018, 3, 31),
        date(2018, 6, 30),
        date(2018, 9, 30),
        date(2018, 12, 31),
    ]
    early, balance_time, revenue_time, period_time, through = [
        timestamp(f"2019-{day}T12:00:00Z")
        for day in ["02-01", "03-20", "03-22", "03-23", "03-31"]
    ]
    quarters, facts = [], []
    for i, (prior, end) in enumerate(pairwise(ends)):
        start = prior + timedelta(days=1)
        q = Quarter(
            "1",
            start,
            end,
            date(end.year, 1, 1),
            end.month // 3,
            "group",
            f"period-{i}",
            early if i else period_time,
        )
        quarters.append(q)
        if i:
            for concept, amount in [
                ("ProfitLoss", 10),
                ("NetCashProvidedByUsedInOperatingActivities", 5),
            ]:
                facts.append(
                    Fact("1", concept, start, end, amount, "core", early, "group")
                )
    for end, amount, acc, clock in [
        (ends[1], 100, "core", early),
        (ends[-1], 100, "core", early),
        (ends[-2], 200, "late-assets", balance_time),
    ]:
        facts.append(Fact("1", "Assets", None, end, amount, acc, clock, "group"))
    for i, amount, clock in [(0, 20, early), (4, 30, revenue_time)]:
        q = quarters[i]
        facts.append(
            Fact("1", "Revenue", q.start, q.end, amount, f"sales-{i}", clock, "group")
        )

    def as_of(cut, periods=quarters):
        return accrual_signal(facts, periods, "1", cut, cut.date())

    initial = as_of(balance_time)
    assert initial.quarterly_accrual is initial.revenue_growth is None
    assert initial.usable == early and "late-assets" not in initial.accessions
    balance = as_of(revenue_time)
    assert balance.quarterly_accrual == pytest.approx(5 / 150)
    assert balance.usable == balance_time and balance.revenue_growth is None
    # With the comparison period known early, the final revenue operand sets the clock.
    earlier_periods = [replace(quarters[0], usable=early), *quarters[1:]]
    assert as_of(through, earlier_periods).usable == revenue_time
    complete = as_of(through)
    assert complete.usable == period_time and complete.revenue_growth == 0.5
    assert set(complete.operands) == set(facts)
    assert set(complete.periods) == set(quarters)
    assert set(complete.accessions) == {v.accession for v in [*quarters, *facts]}
