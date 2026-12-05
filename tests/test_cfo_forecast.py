"""Deterministic fixtures for chronological training and paired evaluation."""

import numpy as np
import pandas as pd
import pytest

from src.cfo_forecast import forecast, improvement_interval, score, summaries
from src.cfo_vintages import YEARS


def panel_fixture():
    rng = np.random.default_rng(555)
    rows = []
    for year in YEARS:
        for i in range(65):
            asset, growth, cash = rng.normal(size=3)
            rows.append(
                {
                    "cik": str(i).zfill(10),
                    "vintage": year,
                    "industry": str(i % 3),
                    "asset_growth": asset,
                    "revenue_growth": growth,
                    "cash": cash,
                    "income": rng.normal(),
                    "operating_profitability": rng.normal(),
                    "trade_wc_accruals": rng.normal(),
                    "closing_assets_usd": 1000 + i,
                    "anchor_usable": f"{year}-03-20T17:00:00-04:00",
                    "label_usable": f"{year + 1}-05-16T17:00:00-04:00",
                    "target": 0.3 * asset - 0.2 * growth + 0.5 * cash,
                }
            )
    return pd.DataFrame(rows)


def test_expanding_window_uses_only_matured_labels_and_train_transforms():
    p = panel_fixture()
    # One 2016 row is late enough to miss the 2018 training cutoff.
    p.loc[(p.vintage == 2016) & (p.cik == "0000000000"), "label_usable"] = (
        "2018-04-01T00:00:00-04:00"
    )
    preds, fits = forecast(p)
    assert fits[2015]["matured_n"] == 0 and fits[2016]["matured_n"] == 65
    assert fits[2018]["training_vintages"] == {"2014": 65, "2015": 65, "2016": 64}
    assert fits[2019]["models"]["ridge"]["status"] == "fitted"
    assert fits[2019]["models"]["growth_cfo"]["n"] == 260
    altered = p.copy()
    altered.loc[altered.vintage >= 2018, "target"] = 1e8
    altered.loc[altered.vintage == 2019, "asset_growth"] = 1e10
    _, again = forecast(altered)
    assert fits == again
    assert preds.loc[preds.vintage == 2019, "growth_cfo"].notna().all()


def test_label_and_anchor_clocks_and_holdout_boundary_are_enforced():
    p = panel_fixture()
    for column, value in [
        ("label_usable", "2021-01-01T00:00:00-05:00"),
        ("anchor_usable", "2014-04-01T00:00:00-04:00"),
        ("vintage", 2021),
        ("label_usable", None),
    ]:
        copy = p.copy()
        copy.loc[0, column] = value
        with pytest.raises(ValueError):
            forecast(copy)


def test_pairing_preserves_missingness_and_compares_baseline_on_same_rows():
    p = panel_fixture()
    p.loc[(p.vintage == 2019) & (p.cik == "0000000000"), "cash"] = np.nan
    f, _ = forecast(p)
    v = f[f.vintage == 2019]
    s = summaries(v)
    paired = s["matched_vs_baselines"]["growth_cfo"]
    assert s["available"]["growth"]["n"] == 65
    assert {z["n"] for z in paired.values()} == {64}
    mask = v[["target", "growth_cfo", "persistence"]].notna().all(axis=1)
    sample = v[mask]
    expected = (
        1
        - ((sample.target - sample.growth_cfo) ** 2).sum()
        / ((sample.target - sample["median"]) ** 2).sum()
    )
    assert paired["growth_cfo"]["r2_vs_median"] == pytest.approx(expected)
    assert paired["median"]["rho"] is None
    assert score(v.assign(target=np.nan), "growth") == {"n": 0, "issuers": 0}


def test_cluster_resampling_keeps_repeated_issuer_errors_together():
    cik = np.arange(12).repeat(2)
    # Within each issuer the two paired differences cancel exactly.
    delta = np.tile([-10.0, 10.0], 12)
    assert improvement_interval(delta, cik) == [0.0, 0.0]
    assert improvement_interval(delta[:8], cik[:8]) is None
