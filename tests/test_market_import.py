"""Local import contract tests. Artificial records never enter the historical outputs."""

import csv
import hashlib
import json
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.company_market import issuer_cap
from src.financials import Unavailable
from src.market_import import action_return, load_market, quote_fields

SESSION = date(2019, 3, 29)
FORMATION = date(2019, 3, 31)
CLOCK = "2019-03-29T18:00:00-04:00"
CIK = "0000000123"


def source(tmp, kind, rows, parquet=False):
    path = tmp / (kind + (".parquet" if parquet else ".csv"))
    if parquet:
        pq.write_table(pa.Table.from_pylist(rows), path)
    else:
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    return {
        "kind": kind,
        "path": path.name,
        "provider": "test",
        "first": "2018-01-01",
        "last": "2019-03-31",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "vintage_at": CLOCK,
        "retrieved_at": "2020-01-01T00:00:00Z",
        "source": "software test fixture",
    }


def manifest(tmp, files):
    p = tmp / "manifest.json"
    p.write_text(json.dumps({"schema": 1, "purpose": "historical", "files": files}))
    return p


@pytest.mark.parametrize("parquet", [False, True])
def test_local_time_aware_class_snapshot_and_reconciliation(tmp_path, parquet):
    mapping = {
        "security_id": "A",
        "provider_key": "OLD",
        "ticker": "OLD",
        "effective_from": "2018-01-01",
        "effective_until": "2019-03-28",
        "currency": "USD",
        "cik": CIK,
    }
    links = [
        mapping,
        {
            **mapping,
            "provider_key": "NEW",
            "ticker": "NEW",
            "effective_from": str(SESSION),
            "effective_until": "",
        },
    ]
    prices = [
        {
            "ticker": key,
            "date": d,
            "close": px,
            "volume": 50,
            "closeunadj": px,
            "official_close_source": "test exchange close attestation",
            "known_at": clock,
        }
        for key, d, px, clock in [
            ("OLD", "2019-03-28", 10, "2019-03-28T18:00:00-04:00"),
            ("NEW", str(SESSION), 11, CLOCK),
            ("NEW", str(SESSION), 999, "2019-04-01T10:00:00-04:00"),
        ]
    ]
    share = {
        "security_id": "A",
        "shares_date": "2018-12-31",
        "basis_through": str(SESSION),
        "count": 200,
        "accession": "fixture",
        "disclosed": "2019-02-20T09:00:00-05:00",
        "tag": "us-gaap:CommonStockSharesOutstanding",
        "verified": "true",
        "basis_source": "test split and issuance evidence",
    }
    files = [
        source(tmp_path, k, v, parquet)
        for k, v in [
            ("links", links),
            ("sep", prices),
            ("shares", [share]),
            (
                "rosters",
                [
                    {
                        "cik": CIK,
                        "session": str(SESSION),
                        "class_ids": "A",
                        "complete": "true",
                    }
                ],
            ),
            (
                "coverage",
                [{"security_id": "A", "session": str(SESSION), "complete": "true"}],
            ),
            (
                "events",
                [
                    {
                        "security_id": "A",
                        "event_id": "x",
                        "effective": str(SESSION),
                        "sequence": 1,
                        "action": "dividend",
                        "cash_per_share": 1,
                    }
                ],
            ),
        ]
    ]
    b = load_market(manifest(tmp_path, files), FORMATION)
    assert issuer_cap(b["snapshots"][CIK], CIK, SESSION, FORMATION) == 2200
    assert b["session_returns"]["A"]["value"] == pytest.approx(0.2)
    assert b["quotes"][-1]["dollar_volume"] == 550
    assert b["snapshots"][CIK]["classes"][0]["ticker"] == "NEW"
    assert b["receipts"][1]["available_records"] == 2
    files[3] = source(
        tmp_path,
        "rosters",
        [{"cik": CIK, "session": str(SESSION), "class_ids": "A|B", "complete": "true"}],
    )
    b = load_market(manifest(tmp_path, files), FORMATION)
    assert not b["snapshots"] and "class roster" in b["issues"][0]["reason"]


def test_synthetic_split_price_volume_and_ciz_flags():
    # Synthetic split-basis example for the SEP import contract.
    q = quote_fields(
        "sep",
        {
            "date": "2018-05-03",
            "ticker": "FIXTURE",
            "volume": "4000",
            "close": "25.0",
            "closeunadj": "100.0",
        },
    )
    assert q["raw"] == 100.0 and q["volume_raw"] == pytest.approx(
        4000 / 4, rel=0.00001
    )
    assert q["adjusted"] is None and not q["official_close"]
    native = {
        "PERMNO": "12345",
        "DlyCalDt": str(SESSION),
        "DlyClose": "",
        "DlyPrc": "8",
        "DlyVol": "",
        "DlyRetMissFlg": "MP",
        "DlyRet": "-99",
        "DlyPrevDt": "2019-03-28",
        "DlyDelFlg": "N",
    }
    q = quote_fields("ciz", native)
    assert q["raw"] is None and q["provider_return"] is None


def test_ciz_inclusive_terminal_return_is_used_once(tmp_path):
    q = {
        "PERMNO": "42",
        "DlyCalDt": str(SESSION),
        "DlyClose": "",
        "DlyVol": "",
        "DlyRet": -0.2,
        "DlyRetMissFlg": "NA",
        "DlyPrevDt": "2019-03-28",
        "DlyDelFlg": "Y",
    }
    link = {
        "security_id": "42",
        "provider_key": "42",
        "effective_from": "2018-01-01",
        "cik": CIK,
        "ticker": "Z",
        "currency": "USD",
    }
    event = {
        "event_id": "end",
        "security_id": "42",
        "effective": str(SESSION),
        "action": "cash_merger",
        "sequence": 1,
        "cash_per_share": 8,
    }
    files = [
        source(tmp_path, k, [v])
        for k, v in [("links", link), ("ciz", q), ("events", event)]
    ]
    p = manifest(tmp_path, files)
    assert load_market(p, FORMATION)["session_returns"]["42"]["value"] == -0.2
    files[1] = source(tmp_path, "ciz", [{**q, "DlyDelFlg": "N"}])
    assert (
        load_market(manifest(tmp_path, files), FORMATION)["session_returns"]["42"][
            "value"
        ]
        is None
    )


def test_stock_acquisition_split_and_unknown_bankruptcy():
    before = {"A": {"raw": 10, "official_close": True}}
    after = {
        "B": {"raw": 8, "official_close": True},
        "A": {"raw": 5, "official_close": True},
    }
    e = {
        "event_id": "event",
        "effective": str(SESSION),
        "sequence": 1,
        "source": "test",
        "action": "stock_merger",
        "successor": "B",
        "ratio": "1.5",
        "cash_per_share": "1",
    }
    assert action_return("A", before, after, [e], SESSION) == pytest.approx(0.3)
    assert (
        action_return(
            "A",
            before,
            after,
            [{**e, "action": "split", "ratio": 2, "cash_per_share": "0"}],
            SESSION,
        )
        == 0
    )
    with pytest.raises(Unavailable):
        action_return("A", before, after, [{**e, "action": "bankruptcy"}], SESSION)
    assert (
        action_return(
            "A",
            before,
            {},
            [{**e, "action": "worthless", "cash_per_share": "0"}],
            SESSION,
        )
        == -1
    )


def test_bad_receipt_or_holdout_partition_rejected_before_read(tmp_path):
    f = source(tmp_path, "coverage", [{"session": str(SESSION)}])
    f["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="checksum"):
        load_market(manifest(tmp_path, [f]), FORMATION)
    f.update(last="2021-01-01", path="never-open-this.csv")
    with pytest.raises(ValueError, match="partition"):
        load_market(manifest(tmp_path, [f]), FORMATION)


def test_native_crsp_class_counts_and_historical_ticker_coverage(tmp_path):
    links = [
        {
            "security_id": sid,
            "provider_key": sid,
            "effective_from": "2018-01-01",
            "cik": CIK,
            "ticker": ticker,
            "currency": "USD",
        }
        for sid, ticker in [("1", "FIRST"), ("2", "SECOND")]
    ]
    data = [
        {
            "PERMNO": sid,
            "DlyCalDt": str(SESSION),
            "DlyClose": price,
            "DlyShrOut": shares,
            "official_close_source": "fixture trade and official close reconciliation",
            "DlyVol": 100,
            "DlyRetMissFlg": "MP",
            "DlyDelFlg": "N",
            "DlyPrevDt": "",
            "DlyRet": "",
        }
        for sid, price, shares in [("1", 10, 2), ("2", 20, 1)]
    ]
    files = [
        source(tmp_path, k, rows, True)
        for k, rows in [
            ("links", links),
            ("ciz", data),
            (
                "rosters",
                [
                    {
                        "cik": CIK,
                        "session": str(SESSION),
                        "class_ids": "1|2",
                        "complete": True,
                    }
                ],
            ),
        ]
    ]
    bundle = load_market(manifest(tmp_path, files), FORMATION)
    snap = bundle["snapshots"][CIK]
    assert issuer_cap(snap, CIK, SESSION, FORMATION) == 40000
    assert snap["classes"][0]["shares_accession"] is None
    assert bundle["liquidity"]["1"] == {
        "observed_sessions": 1,
        "required_sessions": 20,
        "median_dollar_volume": None,
    }
    assert bundle["session_returns"]["1"]["value"] is None


def test_close_of_day_distribution_cash_is_not_split_or_reinvested_twice():
    # One $1 dividend per opening share followed by a 2:1 split.
    common = {"effective": str(SESSION), "source": "test entitlement"}
    events = [
        dict(common, sequence=1, event_id="div", action="dividend", cash_per_share=1),
        dict(common, sequence=2, event_id="split", action="split", ratio=2),
    ]
    assert (
        action_return(
            "A",
            {"A": {"raw": 11, "official_close": True}},
            {"A": {"raw": 5, "official_close": True}},
            events,
            SESSION,
        )
        == 0
    )
