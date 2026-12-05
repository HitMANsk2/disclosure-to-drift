"""Small offline checks of the loss functions, filing units, clocks and estimands."""

from copy import deepcopy

import numpy as np
import pandas as pd
import pytest

from src.cfo_extreme_evidence import CFO, fact, reconstruct
from src.cfo_forecast import forecast
from src.cfo_robustness import (
    METHODS,
    MODELS,
    NESTED,
    chronological,
    fit_losses,
    matched_scores,
)
from src.cfo_vintages import YEARS


def test_robust_and_winsor_losses_act_on_training_residuals_or_targets_only():
    x = np.ones((101, 1))
    y = np.r_[np.zeros(100), 1000.0]
    snapshot = y.copy()
    fits, audit = fit_losses(x, y)
    assert audit["lad_success"] and audit["huber_success"]
    assert audit["target_limits"] == [0.0, 0.0]
    assert fits["ols"][0] == pytest.approx(y.mean())
    for method in ["winsor", "lad", "huber"]:
        assert abs(fits[method][0]) < 1e-7
    np.testing.assert_array_equal(y, snapshot)


def test_identical_rows_and_dual_benchmarks_without_evaluation_clipping():
    frame = pd.DataFrame({"target": [1000.0, 6.0, 2.0], "cik": ["1", "2", "3"]})
    frame[MODELS] = 1.0
    frame["median"] = 0.0
    frame["persistence"] = 2.0
    frame["lad_cash"] = 3.0
    frame.loc[1, "huber"] = np.nan
    result = matched_scores(frame, "target")
    assert result["common_forecasts"] == result["matched"] == 2
    assert {s["n"] for s in result["models"].values()} == {2}
    s = result["models"]["lad"]
    assert s["mae"] == 500.0
    sse = 999.0**2 + 1.0
    assert s["r2_vs_median"] == pytest.approx(1 - sse / (1000.0**2 + 4.0))
    assert s["r2_vs_persistence"] == pytest.approx(1 - sse / 998.0**2)
    assert s["growth_gain"] == pytest.approx(-1.0)


def example_panel():
    rng = np.random.default_rng(39)
    rows = []
    for year in YEARS:
        for i in range(32):
            a, r, cash = rng.normal(size=3)
            rows.append(
                {
                    "vintage": year,
                    "cik": str(i),
                    "industry": "1",
                    "cash": cash,
                    "asset_growth": a,
                    "revenue_growth": r,
                    "income": cash,
                    "operating_profitability": r,
                    "trade_wc_accruals": a,
                    "closing_assets_usd": 50 + i,
                    "target": cash + 0.2 * a + rng.normal(scale=0.2),
                    "anchor_usable": f"{year}-03-20T17:00:00-04:00",
                    "label_usable": f"{year + 1}-05-15T17:00:00-04:00",
                }
            )
    panel = pd.DataFrame(rows)
    # This outcome matures exactly at the 2019 boundary and cannot enter this fit.
    panel.loc[0, "label_usable"] = "2019-04-01T00:00:00-04:00"
    f, _ = forecast(panel)
    cutoff = pd.Timestamp("2019-04-01", tz="America/New_York")
    valid = pd.to_datetime(f.label_usable, utc=True) < cutoff
    f["influence_case"] = f.index.isin(f.loc[valid].target.abs().nlargest(3).index)
    f["target_as_filed"] = f.target
    return f


def test_future_and_cutoff_day_labels_never_change_fits_or_forecasts():
    f = example_panel()
    first, log = chronological(f)
    assert [log[y]["train_n"] for y in YEARS] == [0, 0, 31, 63, 95, 127]
    changed = f.copy()
    changed.loc[(f.vintage >= 2018) | (f.index == 0), "target_as_filed"] = -1000
    second, _ = chronological(changed)
    pd.testing.assert_frame_equal(
        first[[*METHODS, *NESTED]], second[[*METHODS, *NESTED]]
    )
    assert first.loc[first.vintage < 2016, "lad"].isna().all()
    changed.loc[0, "label_usable"] = "2021-01-01T00:00:00-05:00"
    with pytest.raises(ValueError, match="clock"):
        chronological(changed)


def filing(sub, facts):
    pre, num = [], []
    for tag, date, qtrs, value, stmt in facts:
        pre.append({"tag": tag, "stmt": stmt, "version": "us-gaap/2015", "inpth": "0"})
        num.append(
            {
                "tag": tag,
                "ddate": date,
                "qtrs": str(qtrs),
                "uom": "USD",
                "coreg": "",
                "segments": "",
                "version": "us-gaap/2015",
                "value": str(value),
            }
        )
    return {"sub": sub, "pre": pre, "num": num}


def rmg_fixture():
    periods = ["20151231", "20160331", "20160630", "20160930", "20161231", "20170331"]
    periods_fp = ["FY", "Q1", "Q2", "Q3", "FY", "Q1"]
    # A minimal projection of the two contemporaneous USD-thousands statements
    # and the independently corroborating comparative USD rows.
    ytd = [-11443, -580, -610000, -1778000, -2422000, -1817000]
    extras = {
        0: [
            ("Assets", "20141231", 0, 39790, "BS"),
            ("Assets", periods[0], 0, 29718, "BS"),
        ],
        2: [("Assets", periods[0], 0, 29718000, "BS")],
        5: [(CFO, periods[1], 1, -580000, "CF")],
    }
    accessions = [
        "0001398432-16-000497",
        "0001398432-16-000652",
        "q2",
        "q3",
        "fy",
        "next_q1",
    ]
    rows = []
    for i, end in enumerate(periods):
        fp = periods_fp[i]
        sub = {
            "period": end,
            "fy": end[:4],
            "fp": fp,
            "cik": "1512074",
            "nciks": "1",
            "fye": "1231",
            "form": "10-K" if fp == "FY" else "10-Q",
            "adsh": accessions[i],
            "filed": "",
            "name": "RMG",
        }
        qtrs = 4 if fp == "FY" else int(fp[1])
        rows.append(filing(sub, [(CFO, end, qtrs, ytd[i], "CF"), *extras.get(i, [])]))
    return rows


def test_scaled_anchor_and_signed_subtractand_both_require_verification():
    filings = rmg_fixture()
    r = reconstruct(filings)
    assert r["v1_forward_cfo"] == -4238420
    assert r["quarter_cfo_usd"] == [-30000, -1168000, -644000, -1817000]
    assert r["target"] == pytest.approx(-3659000 / 34754000)
    filings[-1]["num"][-1]["value"] = "-580"
    with pytest.raises(ValueError, match="multiplier"):
        reconstruct(filings)


def test_period_scope_and_ambiguous_facts_fail_closed():
    filings = rmg_fixture()
    filings[2]["sub"]["cik"] = "other"
    with pytest.raises(ValueError, match="scope"):
        reconstruct(filings)
    f = filings[1]
    duplicate = deepcopy(f["num"][0])
    duplicate.update(value="9999", segments="other")
    f["num"].append(duplicate)
    assert fact(f, CFO, "20160331", 1, "CF") == -580
    duplicate["segments"] = ""
    with pytest.raises(ValueError, match="ambiguous"):
        fact(f, CFO, "20160331", 1, "CF")
