"""Artificial March 2019 entitlements for the public market importer's normal entry point."""

import pytest

from src.market_import import load_market
from tests.test_market_import import CLOCK, FORMATION, SESSION, manifest, source


def reconstructed(tmp_path, marks, events, covered):
    links = [
        {
            "security_id": sid,
            "provider_key": sid,
            "effective_from": "2018-01-01",
            "currency": "USD",
            "cik": f"{i:010d}",
        }
        for i, sid in enumerate(("A", "B"), 1)
    ]
    quotes = [
        {
            "ticker": sid,
            "date": day,
            "close": price,
            "closeunadj": price,
            "volume": 10,
            "official_close_source": "test close" if official else "",
            "known_at": day + "T17:00:00-04:00",
        }
        for sid, day, price, official in marks
    ]
    coverage = [
        {
            "security_id": sid,
            "session": str(SESSION),
            "complete": "true",
            "known_at": CLOCK,
        }
        for sid in covered
    ]
    parts = {"links": links, "sep": quotes, "events": events, "coverage": coverage}
    receipt = manifest(
        tmp_path, [source(tmp_path, k, rows) for k, rows in parts.items() if rows]
    )
    return load_market(receipt, FORMATION)["session_returns"]["A"]


def action(sid, kind, seq, *, cash=0, ratio="", successor=""):
    return {
        "security_id": sid,
        "action": kind,
        "event_id": sid + "-" + kind,
        "sequence": seq,
        "effective": str(SESSION),
        "cash_per_share": cash,
        "ratio": ratio,
        "successor": successor,
    }


@pytest.mark.parametrize(
    "opening,closing", [(False, False), (True, False), (False, True)]
)
@pytest.mark.parametrize("cash", [0, 1])
def test_unattested_required_mark_withholds_reconstruction(
    tmp_path, opening, closing, cash
):
    marks = [("A", "2019-03-28", 10, opening), ("A", str(SESSION), 11, closing)]
    events = [action("A", "dividend", 1, cash=cash)] if cash else []
    assert reconstructed(tmp_path, marks, events, ["A"])["value"] is None


@pytest.mark.parametrize(
    "coverage,successor_official,sequence,expected",
    [
        (["A", "B"], True, 2, 0.20),
        (["A"], True, 2, None),
        (["A", "B"], False, 2, None),
        (["A", "B"], True, 1, None),
    ],
)
def test_merger_with_same_session_successor_split(
    tmp_path, coverage, successor_official, sequence, expected
):
    marks = [("A", "2019-03-28", 10, True), ("B", str(SESSION), 6, successor_official)]
    events = [
        action("A", "stock_merger", 1, ratio=1, successor="B"),
        action("B", "split", sequence, ratio=2),
    ]
    result = reconstructed(tmp_path, marks, events, coverage)
    if expected is None:
        assert result["value"] is None
    else:
        assert result["method"] == "action ledger"
        assert result["value"] == pytest.approx(expected)


def test_cash_settlement_needs_only_verified_opening_mark(tmp_path):
    marks = [("A", "2019-03-28", 10, True)]
    result = reconstructed(
        tmp_path, marks, [action("A", "cash_merger", 1, cash=12)], ["A"]
    )
    assert result["method"] == "action ledger"
    assert result["value"] == pytest.approx(0.2)


@pytest.mark.parametrize(
    "successor_events,covered,expected",
    [
        ([], ["A"], None),
        ([action("B", "bankruptcy", 3)], ["A", "B"], None),
        ([action("B", "split", 1, ratio=2)], ["A", "B"], -0.40),
        ([action("B", "cash_merger", 3, cash=12)], ["A", "B"], 0.20),
    ],
)
def test_successor_entitlement_depends_on_coverage_and_time(
    tmp_path, successor_events, covered, expected
):
    marks = [("A", "2019-03-28", 10, True)]
    if not any(e["action"] == "cash_merger" for e in successor_events):
        marks.append(("B", str(SESSION), 6, True))
    events = [action("A", "stock_merger", 2, ratio=1, successor="B"), *successor_events]
    result = reconstructed(tmp_path, marks, events, covered)
    if expected is None:
        assert result["value"] is None
    else:
        assert result["value"] == pytest.approx(expected)
