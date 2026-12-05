"""Offline fixtures for formation-time evidence, independent ranks and valuation."""

from copy import deepcopy
from datetime import date

import pytest

from src.company_assessment import (
    COMMON,
    PPE,
    PRODUCTIVE,
    RANK,
    assess,
    calibration,
    extra_features,
    rank_and_value,
)
from src.company_market import enterprise_multiple, issuer_cap
from src.financials import Unavailable

DAY = date(2019, 3, 29)
FORM = date(2019, 3, 31)
USABLE = "2019-03-01T17:00:00-05:00"
KNOWN = "2019-03-29T18:00:00-04:00"


def snapshot():
    cls = {
        "security_id": "A",
        "currency": "USD",
        "raw_official_close": True,
        "mapping_source": "test mapping",
        "share_basis_source": "test verified split and issuance history",
        "share_changes_verified_through": str(DAY),
        "effective_from": "2016-01-01",
        "mapping_known_at": USABLE,
        "quote_known_at": KNOWN,
        "price_date": str(DAY),
        "raw_close": "10",
        "price_source": "test close",
        "shares_date": "2018-12-31",
        "shares": "20",
        "shares_disclosed": USABLE,
        "shares_known_at": USABLE,
        "shares_source": "test filing",
        "share_tag": "dei:EntityCommonStockSharesOutstanding",
        "class_instant_verified": True,
        "shares_accession": "test accession",
    }
    return {
        "cik": "0000000001",
        "known_at": KNOWN,
        "session": str(DAY),
        "source": "test master",
        "all_common_classes_verified": True,
        "classes": [cls, {**cls, "security_id": "B", "raw_close": "7", "shares": "10"}],
    }


def test_total_cap_requires_every_class_on_same_basis_and_clock():
    snap = snapshot()
    assert issuer_cap(snap, snap["cik"], DAY, FORM) == 270
    for key, value in [
        ("security_id", "A"),
        ("shares_known_at", "2019-04-01T09:00:00-04:00"),
        ("price_date", "2019-03-28"),
        ("raw_official_close", False),
        ("quote_known_at", "2019-03-29T15:59:59-04:00"),
        ("share_changes_verified_through", "2019-03-28"),
    ]:
        broken = deepcopy(snap)
        broken["classes"][1][key] = value
        with pytest.raises(Unavailable):
            issuer_cap(broken, snap["cik"], DAY, FORM)
    snap["all_common_classes_verified"] = False
    with pytest.raises(Unavailable):
        issuer_cap(snap, snap["cik"], DAY, FORM)


def test_forecast_uncertainty_uses_distinct_issuers_only_after_labels_mature():
    def row(i, y, label, target):
        return {
            "vintage": y,
            "cik": str(i),
            "anchor_accession": str(y),
            "anchor_usable": f"{y}-03-20T17:00:00-04:00",
            "label_usable": label,
            "target_as_filed": str(target),
            "persistence": "0.1",
        }

    rows = [row(i, 2016, USABLE, 0.2) for i in range(30)]
    assert calibration(rows[:29], FORM)["q10"] is None
    rows += [
        row(0, 2015, USABLE, -999),
        row(31, 2018, "2019-04-01T00:00:00-04:00", 999),
        row(32, 2019, USABLE, 999),
    ]
    expected = calibration(rows, FORM)
    assert expected == {"issuers": 30, "q10": 0.1, "q90": 0.1}
    assert calibration(list(reversed(rows)), FORM) == expected


def test_capex_requires_clear_face_amount_and_never_substitutes_missing_zero():
    ver = "us-gaap/2018"
    faces = {(PRODUCTIVE, ver, "CF"): {"Purchase of fixed assets"}}
    cells = {(PRODUCTIVE, ver, "20181231", "4"): {10.0}}
    assert extra_features((faces, cells), 2019, USABLE)["capex"] == 10
    faces[PRODUCTIVE, ver, "CF"] = {"Costs of investments"}
    assert extra_features((faces, cells), 2019, USABLE)["capex"] is None
    faces[PPE, ver, "CF"] = {"PP&E purchases"}
    cells[PPE, ver, "20181231", "4"] = {10.0, 30.0}
    assert "conflicting" in extra_features((faces, cells), 2019, USABLE)["cap_reason"]
    cells[PPE, ver, "20181231", "4"] = {10.0}
    assert extra_features((faces, cells), 2019, USABLE)["capex"] is None


def test_valuation_and_cash_forecast_have_separate_inputs():
    snap = snapshot()
    features = {
        k: {"value": v, "status": "available", "reason": None}
        for k, v in [
            ("average_assets_usd", 100),
            ("operating_cash_flow_usd", 20),
            ("operating_profitability", 0.1),
            ("revenue_growth", 0.3),
            ("asset_growth", 0.2),
            ("trade_wc_accruals", 0.03),
            ("accruals_to_average_assets", -0.02),
        ]
    }
    m = {
        "adsh": "test",
        "cik": snap["cik"],
        "name": "fixture",
        "sic": "3500",
        "usable": USABLE,
    }
    a = {
        "features": features,
        "accession": "test",
        "cik": m["cik"],
        "original_accession": "test",
        "scope": "consolidated",
        "form": "10-K",
        "usable_at": USABLE,
        "end": "2018-12-31",
        "source": {"index_url": "test filing"},
    }
    p = {
        "persistence": "0.2",
        "average_assets_v2_usd": "100",
        "closing_assets_v2_usd": "120",
    }
    data = extra_features(
        (
            {
                (PPE, "us-gaap/2018", "CF"): {"PP&E"},
                (COMMON, "us-gaap/2018", "IS"): {"earnings"},
            },
            {
                (PPE, "us-gaap/2018", "20181231", "4"): {7},
                (COMMON, "us-gaap/2018", "20181231", "4"): {-5},
            },
        ),
        2019,
        USABLE,
    )
    band = {"issuers": 31, "q10": -0.12, "q90": 0.08}
    r = assess(m, a, p, data, band, snap, FORM, DAY)
    assert r["expected_cfo_usd"] == 20
    assert r["bear_cfo_usd"] == pytest.approx(8)
    assert r["cfo_yield"] == pytest.approx(20 / 270)
    assert r["fcf_yield"] == pytest.approx(13 / 270)
    assert r["earnings_yield"] == pytest.approx(-5 / 270)
    assert r["ev_ebit"] is None
    assert r["earnings_cash_gap"] == 0.02
    a["usable_at"] = "2019-04-01T00:00:00-04:00"
    with pytest.raises(ValueError, match="availability"):
        assess(m, a, p, data, band, snap, FORM, DAY)


def test_ev_requires_explicit_components_scope_and_positive_ebit():
    b = {
        "anchor_accession": "anchor",
        "currency": "USD",
        "scope_verified": True,
        "source": "test",
        "known_at": KNOWN,
        "cash": 20,
        "nci": 0,
        "preferred": 10,
        "debt": 40,
        "ebit": 30,
    }
    assert enterprise_multiple(270, b, "anchor", FORM) == 10
    for key, value in [
        ("ebit", 0),
        ("scope_verified", False),
        ("anchor_accession", "later"),
    ]:
        with pytest.raises(Unavailable):
            enterprise_multiple(270, {**b, key: value}, "anchor", FORM)


def test_independent_ranks_and_valuation_use_other_same_industry_peers():
    rows = []
    for i in range(7):
        d = dict.fromkeys(RANK, None)
        d.update(
            cik=str(i),
            sic="3510" if i < 6 else "1010",
            common_income_usd=10.0,
            earnings_yield=0.1 if i else 0.001,
            cash=None if i % 2 else 0.2,
            reasons={},
        )
        rows.append(d)
    rank_and_value(rows)
    assert rows[0]["scenario_peer_count"] == 5
    assert rows[0]["scenario_equity_usd"] == {
        "bear": 100.0,
        "base": 100.0,
        "bull": 100.0,
    }
    assert rows[-1]["scenario_equity_usd"] is None
    assert rows[1]["ranks"]["cash"] == {"observed": 4, "percentile": None}
    assert rows[0]["ranks"]["cash"]["percentile"] == pytest.approx(2.5 / 4)
    assert rows[0]["ranks"]["earnings_yield"]["observed"] == 7
