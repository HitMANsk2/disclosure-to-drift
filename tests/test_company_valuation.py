"""Conditional FCFF valuations are software tests with explicit hypothetical inputs."""

from datetime import date
from pathlib import Path

import pytest

from src.company_cards import run as assess
from src.company_market import enterprise_multiple, private_output
from src.company_valuation import (
    compare_peers,
    dcf,
    discounted_fcff,
    filing_measures,
    run,
    valuation_row,
)
from src.financials import Unavailable


def inputs():
    r = {
        "cik": "test",
        "sic": "3500",
        "accession": "a",
        "usable": "2019-02-15T17:00:00-05:00",
        "fiscal_end": "2018-12-31",
        "formation": "2019-03-31",
        "market_cap_usd": None,
    }
    b = {
        "cik": "test",
        "currency": "USD",
        "scope_verified": "true",
        "fcff_verified": "true",
        "fiscal_end": r["fiscal_end"],
        "anchor_accession": "a",
        "source": "test statement reconciliation",
        "known_at": r["usable"],
        "ebit": 100,
        "tax_rate": 0.2,
        "da": 12,
        "total_capex": 25,
        "delta_operating_wc": 7,
        "debt": 40,
        "cash": 10,
        "preferred": 0,
        "nci": 2,
    }
    a = {"known_at": r["usable"], "source": "dated test assumptions"}
    for key, g in [("bear", -0.1), ("base", 0.04), ("bull", 0.1)]:
        a[key] = {"growth": g, "wacc": 0.1, "terminal_growth": 0.02}
    return r, {"positive_cfo": True, "positive_earnings": True}, b, a


def test_reverse_dcf_round_trip_scope_and_sensitivity():
    r, m, b, a = inputs()
    ev = discounted_fcff(60, 0.04, 0.1, 0.02)
    r["market_cap_usd"] = ev - 32
    result = dcf(r, m, b, a)
    assert result["base_fcff_usd"] == 60
    assert result["scenarios"]["base"]["common_equity_usd"] == pytest.approx(
        r["market_cap_usd"]
    )
    assert result["implied_growth"] == pytest.approx(0.04)
    assert len(result["sensitivity"]) == 9
    assert (
        result["sensitivity"][1]["enterprise_usd"]
        > ev
        > result["sensitivity"][-2]["enterprise_usd"]
    )
    r["market_cap_usd"] = None
    assert dcf(r, m, b, a)["implied_growth"] is None and dcf(r, m, b, a)["scenarios"]
    for bad in [
        {**b, "fcff_verified": "false"},
        {**b, "known_at": "2019-04-01T00:00:00-04:00"},
        {**b, "total_capex": None},
    ]:
        assert dcf(r, m, bad, a)["scenarios"] is None
    for guard in [({**r, "sic": "6020"}, m), (r, {**m, "positive_cfo": False})]:
        assert dcf(*guard, b, a)["scenarios"] is None
    assert (
        dcf(r, m, b, {**a, "known_at": "2020-01-01T00:00:00-05:00"})["scenarios"]
        is None
    )


def test_missing_current_debt_never_imputed_and_trends_require_consistent_revenue():
    r = {
        "fiscal_end": "2018-12-31",
        "flags": [],
        "closing_assets_usd": 100,
        "average_assets_usd": 90,
        "operating_cfo_usd": -10,
        "capex_usd": 4,
        "filing_url": "test",
        "accession": "a",
    }
    a = {
        "features": {
            "net_income_usd": {"value": -1},
            "cash_conversion": {"value": None, "reason": "nonpositive income"},
        },
        "facts": [],
    }
    for y, rev, op in [(2016, 50, 5), (2017, 60, 7), (2018, 100, 20)]:
        for tag, val in [("Revenues", rev), ("OperatingIncomeLoss", op)]:
            a["facts"].append(
                {
                    "tag": tag,
                    "end": f"{y}-12-31",
                    "start": f"{y}-01-01",
                    "qtrs": "4",
                    "uom": "USD",
                    "value": val,
                }
            )
    c = {
        ("CashAndCashEquivalentsAtCarryingValue", "20181231"): {20},
        ("LongTermDebtNoncurrent", "20181231"): {40},
    }
    m = filing_measures(r, a, c)
    assert m["net_debt_usd"] is None and m["cash_to_annual_burn"] == 2
    assert m["capital_intensity"] == 0.04 and m["margin_change_2y"] == pytest.approx(
        0.1
    )
    c["DebtCurrent", "20181231"] = {0}
    assert filing_measures(r, a, c)["net_debt_usd"] == 20
    a["facts"][0]["tag"] = "SalesRevenueNet"
    assert filing_measures(r, a, c)["revenue_cagr_2y"] is None


def test_sector_peer_support_excludes_company_itself():
    rows = []
    for i in range(7):
        f = dict.fromkeys(
            [
                "revenue_cagr_2y",
                "margin_change_2y",
                "capital_intensity",
                "debt_to_assets",
                "cash_conversion",
            ],
            float(i),
        )
        rows.append(
            {"cik": str(i), "sic": "3500" if i < 6 else "4000", "financials": f}
        )
    compare_peers(rows)
    assert rows[0]["sector_peers"]["cash_conversion"] == {"n": 5, "median": 3}
    assert rows[-1]["sector_peers"]["cash_conversion"] == {"n": 0, "median": None}


def test_verified_bridge_and_enterprise_multiples_are_distinct_from_fcff():
    r, m, b, a = inputs()
    r.update(
        ev_ebit=4,
        cfo_yield=0.1,
        fcf_yield=-0.1,
        earnings_yield=0.02,
        scenario_equity_usd=None,
        issuer="fictional test issuer",
        scenario_peer_count=0,
        reasons={},
        closing_assets_usd=200,
        operating_cfo_usd=40,
    )
    m.update(
        annual_revenue_usd=500,
        net_debt_usd=None,
        cash_usd=None,
        debt_usd=None,
        evidence={},
        debt_to_assets=None,
        capital_intensity=None,
        revenue_cagr_2y=None,
        margin_change_2y=None,
        cash_conversion=None,
        cash_conversion_reason="missing test observation",
    )
    v = valuation_row(r, m, b, a)
    assert v["valuation"]["fcf_yield"] is None and v["valuation"]["cfo_yield"] == 0.1
    assert v["valuation"]["ev_sales"] == 0.8 and v["valuation"][
        "ev_ebitda"
    ] == pytest.approx(400 / 112)
    assert v["financials"]["net_debt_usd"] == 30
    assert v["dcf"]["base_fcff_usd"] == 60


def test_nonpositive_ev_is_outside_positive_multiple_screen():
    row, _, bridge, _ = inputs()
    bridge.update(scope_verified=True, cash=1000)
    with pytest.raises(Unavailable, match="nonpositive enterprise"):
        enterprise_multiple(
            100, bridge, row["accession"], date.fromisoformat(row["formation"])
        )


def test_analyst_inputs_cannot_target_evidence_directories():
    root = Path(__file__).resolve().parents[1]
    absent = root / "absent-test-input.json"
    with pytest.raises(ValueError, match="private output"):
        run(assumptions_path=absent, out=root / "research/company-valuation-v1/2019")
    with pytest.raises(ValueError, match="private output"):
        assess(market=absent, out=root / "reports/figures")


@pytest.mark.parametrize(
    "writer,keyword", [(assess, "market"), (run, "manifest"), (run, "assumptions_path")]
)
def test_private_inputs_reject_checkout_and_aliases_before_import(
    tmp_path, writer, keyword
):
    checkout = Path(__file__).resolve().parents[1]
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(checkout, target_is_directory=True)
    for dest in (
        checkout,
        checkout / "export",
        checkout / "data/raw",
        alias,
        alias / "export",
    ):
        with pytest.raises(ValueError, match="private output"):
            writer(**{keyword: tmp_path / "missing-input"}, out=dest)
    external = tmp_path / "external"
    assert private_output(external) == external.resolve()
    external.mkdir()
    (external / "cards.md").symlink_to(checkout / "README.md")
    with pytest.raises(ValueError, match="linked file"):
        writer(**{keyword: tmp_path / "missing-input"}, out=external)
    assert list(external.iterdir()) == [external / "cards.md"]
