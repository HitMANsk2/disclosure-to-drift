"""Offline cross-check of the publication against frozen rows, independent of model code."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research"
ORIGINAL = RESEARCH / "cfo-forecast-v1"
ROBUST = RESEARCH / "cfo-robustness-v2"


def read(path):
    return json.loads(path.read_bytes())


def check_scores(rows, target, scores):
    """Recalculate errors, average-rank correlation and paired bootstrap intervals."""
    for model, stored in scores.items():
        error = rows[model] - rows[target]
        assert len(rows) == stored["n"]
        np.testing.assert_allclose(
            [error.abs().mean(), np.sqrt(error.dot(error) / len(rows))],
            [stored["mae"], stored["rmse"]],
        )
        if rows[model].nunique() > 1:
            rho = rows[model].rank().corr(rows[target].rank())
            np.testing.assert_allclose(rho, stored["rho"])
        for baseline in ("median", "persistence"):
            key = "r2_vs_" + baseline
            if key in stored:
                denom = ((rows[baseline] - rows[target]) ** 2).sum()
                np.testing.assert_allclose(
                    1 - error.dot(error) / denom, stored[key], atol=1e-12
                )
        gain = (rows.persistence - rows[target]).abs() - error.abs()
        np.testing.assert_allclose(gain.mean(), stored["mae_gain"], atol=1e-12)
        clusters = gain.groupby(rows.cik).agg(["sum", "size"])
        picks = np.random.default_rng(201901).choice(
            len(clusters), (2000, len(clusters))
        )
        means = clusters["sum"].to_numpy()[picks].sum(axis=1) / clusters[
            "size"
        ].to_numpy()[picks].sum(axis=1)
        np.testing.assert_allclose(
            np.percentile(means, [2.5, 97.5]), stored["gain_ci"], atol=1e-12
        )


def check_fit(train, eligible, features, suffix, fit):
    """Rebuild the design and check convex optimality without equating optimizer vectors."""
    data = train[features]
    low, high = data.quantile(0.01), data.quantile(0.99)
    clipped = data.clip(low, high, axis=1)
    center, scale = clipped.mean(), clipped.std(ddof=0)
    active = scale.index[scale > 1e-12]
    state = fit["transform"]
    assert state["columns"] == [*active, "intercept"] and state["industry_groups"] == []
    for key, values in (
        ("clip_low", low),
        ("clip_high", high),
        ("mean", center),
        ("sd", scale),
    ):
        assert set(state[key]) == set(features)
        np.testing.assert_allclose(
            [state[key][f] for f in features], values, atol=1e-12
        )

    def design(frame):
        bounded = frame[features].clip(low, high, axis=1)
        return (
            ((bounded[active] - center[active]) / scale[active])
            .assign(intercept=1)
            .to_numpy()
        )

    x, z = design(train), design(eligible)
    y = train.target_as_filed.to_numpy()
    assert np.linalg.matrix_rank(x) == x.shape[1] and len(x) >= 5 * x.shape[1]
    limits = np.quantile(y, [0.01, 0.99])
    np.testing.assert_allclose(fit["target_limits"], limits, atol=1e-12)
    coefficients = fit["coefficients"]
    assert set(coefficients) == {"ols", "lad", "huber", "winsor"}
    for method, beta in coefficients.items():
        assert np.shape(beta) == (x.shape[1],) and np.isfinite(beta).all()
        np.testing.assert_allclose(
            z @ beta, eligible[method + suffix], atol=1e-9, equal_nan=False
        )

    # A dual certificate establishes the minimum sum of absolute residuals.
    dual = linprog(
        -y, A_eq=x.T, b_eq=np.zeros(x.shape[1]), bounds=(-1, 1), method="highs"
    )
    assert dual.success
    residual = y - x @ coefficients["lad"]
    np.testing.assert_allclose(abs(residual).sum(), -dual.fun, rtol=1e-8, atol=1e-8)
    mad = np.median(abs(residual - np.median(residual)))
    delta = 1.345 * max(1e-8, 1.4826 * mad)
    np.testing.assert_allclose(delta, fit["huber_threshold"], atol=1e-12)
    # Zero gradients certify minima of the differentiable convex losses.
    for method, target in (("ols", y), ("winsor", np.clip(y, *limits)), ("huber", y)):
        errors = x @ coefficients[method] - target
        score = np.clip(errors, -delta, delta) if method == "huber" else errors
        np.testing.assert_allclose(x.T @ score / len(y), 0, atol=1e-8)


def verify():
    original = read(ORIGINAL / "results.json")
    robust = read(ROBUST / "results.json")
    panel = pd.read_csv(ORIGINAL / "predictions.csv", dtype={"cik": str})
    revised = pd.read_csv(ROBUST / "predictions.csv", dtype={"cik": str})
    cohort = read(ORIGINAL / "cohorts.json")["vintages"]
    panel_keys = list(
        zip(panel.vintage, panel.cik, panel.anchor_accession, strict=True)
    )
    members = [
        (int(y), r["cik"], r["adsh"]) for y, c in cohort.items() for r in c["issuers"]
    ]
    assert (
        members
        == panel_keys
        == list(
            zip(revised.vintage, revised.cik, revised.anchor_accession, strict=True)
        )
    )
    assert len(set(members)) == 900 and panel.cik.nunique() == 786
    for path, digest in [
        (ORIGINAL / "cohorts.json", original["sha256"]["cohorts.json"]),
        (ORIGINAL / "predictions.csv", robust["v1_predictions_sha256"]),
        (ROBUST / "predictions.csv", robust["v2_predictions_sha256"]),
    ]:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    maturities = pd.to_datetime(panel.label_usable, utc=True, format="mixed")
    anchors = pd.to_datetime(panel.anchor_usable, utc=True, format="mixed")
    assert maturities.dropna().max() < pd.Timestamp("2021-01-01", tz="America/New_York")
    valid = panel.target.notna()
    assert valid.sum() == 374 and (panel.loc[valid, "observed_quarters"] == 4).all()
    np.testing.assert_allclose(
        panel.target[valid], (panel.forward_cfo_usd / panel.average_assets)[valid]
    )
    for y, rows in panel.groupby("vintage"):
        cut = pd.Timestamp(f"{y}-04-01", tz="America/New_York")
        assert (anchors.loc[rows.index] < cut).all()
        ranks = [
            hashlib.sha256(f"dtd-{y}-v1|{c}".encode()).hexdigest() for c in rows.cik
        ]
        assert len(rows) == rows.cik.nunique() == 150 and ranks == sorted(ranks)
        train = panel[(panel.vintage < y) & (maturities < cut) & valid]
        log = original["training"][str(y)]
        assert len(train) == log["matured_n"]
        train_x = train.dropna(subset=["cash", "asset_growth", "revenue_growth"])
        assert len(train_x) == log["models"]["growth_cfo"]["n"]
        features = ["asset_growth", "revenue_growth", "cash"]
        eligible = rows.dropna(subset=features)
        robust_log = robust["training"][str(y)]
        assert robust_log["train_n"] == len(train_x)
        assert robust_log["eligible_anchors"] == len(eligible)
        fits = robust_log["fits"]
        assert set(fits) == ({"full", "_cash"} if len(train_x) >= 30 else set())
        fit_train = train_x.assign(
            target_as_filed=revised.loc[train_x.index, "target_as_filed"]
        )
        for key, columns, suffix in (
            ("full", features, ""),
            ("_cash", ["cash"], "_cash"),
        ):
            predictions = [
                method + suffix for method in ("ols", "lad", "huber", "winsor")
            ]
            predicted = revised.loc[rows.index, predictions].notna()
            expected_rows = eligible.index if key in fits else []
            assert (
                predicted.to_numpy() == rows.index.isin(expected_rows)[:, None]
            ).all()
            if key in fits:
                check_fit(
                    fit_train,
                    eligible.join(revised.loc[:, predictions]),
                    columns,
                    suffix,
                    fits[key],
                )
        if len(train):
            np.testing.assert_allclose(rows["median"], train.target.median())
        if len(train_x) >= 30:
            # Reconstruct the original OLS in the unstandardized clipped basis.
            x = train_x[["cash", "asset_growth", "revenue_growth"]]
            lo, hi = x.quantile(0.01), x.quantile(0.99)
            eligible = rows.dropna(subset=x.columns)
            a = x.clip(lo, hi, axis=1).assign(constant=1)
            b = eligible[x.columns].clip(lo, hi, axis=1).assign(constant=1)
            coef = np.linalg.lstsq(a, train_x.target, rcond=None)[0]
            np.testing.assert_allclose(b @ coef, eligible.growth_cfo, atol=1e-9)
        print(
            y,
            "eligible, labeled, paired, mature, complete training:",
            len(rows),
            rows.target.count(),
            len(rows.dropna(subset=["target", "growth_cfo", "persistence"])),
            len(train),
            len(train_x),
        )
    for key, vintage in [
        ("development", revised.vintage < 2019),
        ("exploratory_2019", revised.vintage == 2019),
    ]:
        for target in ("target", "target_as_filed"):
            scores = robust["evaluation"][target][key]["models"]
            rows = revised[vintage].dropna(subset=[target, *scores])
            check_scores(rows, target, scores)
        pair = panel[vintage].dropna(
            subset=["target", "persistence", "growth_cfo", "median"]
        )
        study = original["development" if key == "development" else "validation"]
        check_scores(pair, "target", study["matched_vs_baselines"]["growth_cfo"])
    cases = robust["cases"]
    flagged = revised.loc[revised.influence_case].set_index(["vintage", "cik"])
    assert len(cases) == len(flagged) == 3
    assert {(c["vintage"], c["cik"]) for c in cases} == set(flagged.index)
    for c in cases:
        scale = c["anchor_and_first_q1_unit_multiplier"]
        q1, half, nine_months, annual, next_q1 = c["grid_ytd_cfo"]
        avg = scale * (c["grid_opening_assets"] + c["grid_closing_assets"]) / 2
        quarters = [
            half - q1 * scale,
            nine_months - half,
            annual - nine_months,
            next_q1,
        ]
        np.testing.assert_array_equal(c["quarter_cfo_usd"], quarters)
        forward = sum(quarters)
        np.testing.assert_allclose(
            [avg, forward, forward / avg],
            [c["average_assets_usd"], c["forward_cfo_usd"], c["target"]],
        )
        row = flagged.loc[(c["vintage"], c["cik"])]
        assert c["filings"][0]["adsh"] == row.anchor_accession
        np.testing.assert_allclose(
            [avg, forward, forward / avg],
            [row.average_assets_v2_usd, row.forward_cfo_v2_usd, row.target_as_filed],
        )
        np.testing.assert_allclose(
            c["prior_cfo_usd"],
            [scale * c["grid_prior_cfo"], row.persistence * avg],
            atol=1e-7,
        )
        print(
            c["name"],
            "forward USD, mean assets USD, ratio:",
            forward,
            avg,
            forward / avg,
        )
    return panel


if __name__ == "__main__":
    verify()
