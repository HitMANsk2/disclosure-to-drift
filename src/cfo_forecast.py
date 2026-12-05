"""Expanding-window forecasts and issuer-clustered evaluation for CFO forecast V1."""

import hashlib
import json

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from src.cfo_forecast_figures import write_figures
from src.cfo_panel import OUT
from src.cfo_vintages import ROOT, STUDY, YEARS

GROWTH = ["asset_growth", "revenue_growth"]
GROWTH_CFO = [*GROWTH, "cash"]
SPECS = {
    "growth": GROWTH,
    "growth_cfo": GROWTH_CFO,
    "controlled": [*GROWTH_CFO, "log_assets"],
    "ridge": [*GROWTH_CFO, "log_assets"],
    "secondary": [
        *GROWTH_CFO,
        "income",
        "operating_profitability",
        "trade_wc_accruals",
    ],
}
MODELS = ["median", "persistence", *SPECS]
CORE = ["median", "persistence", "growth", "growth_cfo", "ridge"]


def design(train, test, features, industry):
    """Fit clipping bounds, z-scores and industry coding on complete training rows."""
    x = train[features]
    lo, hi = x.quantile(0.01), x.quantile(0.99)
    clipped = x.clip(lo, hi, axis=1)
    mu, sd = clipped.mean(), clipped.std(ddof=0)
    cols = sd.index[sd > 1e-12]

    def transform(frame):
        vals = (frame[cols].clip(lo[cols], hi[cols], axis=1) - mu[cols]) / sd[cols]
        return vals.assign(intercept=1.0)

    a, b = transform(train), transform(test)
    groups = []
    if industry:
        counts = train.industry.value_counts()
        groups = sorted(counts[counts >= 10].index)

        def pool(values):
            return values.where(values.isin(groups), "pooled")

        t = pool(train.industry)
        levels = sorted(t.unique())
        for cat in levels[1:]:
            a["sic_" + cat] = (t == cat).astype(float)
            b["sic_" + cat] = (pool(test.industry) == cat).astype(float)
    state = {
        "clip_low": lo.to_dict(),
        "clip_high": hi.to_dict(),
        "mean": mu.to_dict(),
        "sd": sd.to_dict(),
        "industry_groups": groups,
        "columns": a.columns.tolist(),
    }
    return a, b, state


def forecast(panel):
    data = panel.copy()
    data["log_assets"] = np.log(
        data.closing_assets_usd.where(data.closing_assets_usd > 0)
    )
    usable = pd.to_datetime(data.label_usable, utc=True, format="mixed")
    anchor = pd.to_datetime(data.anchor_usable, utc=True, format="mixed")
    if (
        not data.vintage.isin(YEARS).all()
        or (usable >= pd.Timestamp("2021-01-01", tz="America/New_York")).any()
        or (usable <= anchor).any()
        or data.duplicated(["vintage", "cik"]).any()
        or (data.target.notna() & usable.isna()).any()
    ):
        raise ValueError("invalid study vintage, panel key or label clock")
    outputs, log = [], {}
    for year in YEARS:
        cut = pd.Timestamp(f"{year}-04-01", tz="America/New_York").tz_convert("UTC")
        train = data[(data.vintage < year) & (usable < cut) & data.target.notna()]
        test = data[data.vintage == year].copy()
        if (anchor[test.index] >= cut).any() or anchor[test.index].isna().any():
            raise ValueError("unavailable anchor")
        size = (
            train.sort_values("vintage")
            .drop_duplicates("cik", keep="last")
            .closing_assets_usd.median()
        )
        test["size_group"] = "unknown"
        if pd.notna(size):
            known = test.closing_assets_usd.notna()
            test.loc[known, "size_group"] = np.where(
                test.loc[known, "closing_assets_usd"] <= size, "small", "large"
            )
        test["median"] = train.target.median() if len(train) else np.nan
        test["persistence"] = test.cash
        model_log = {}
        log[year] = {
            "matured_n": len(train),
            "max_training_label": str(usable[train.index].max())
            if len(train)
            else None,
            "training_vintages": {
                str(k): int(n)
                for k, n in train.vintage.value_counts().sort_index().items()
            },
            "size_cutoff": None if pd.isna(size) else float(size),
            "models": model_log,
        }
        for model, features in SPECS.items():
            controls = model in ("controlled", "ridge")
            required = features + (["industry"] if controls else [])
            t = train.dropna(subset=required)
            v = test.dropna(subset=required)
            test[model] = np.nan
            audit = {
                "n": len(t),
                "eligible_forecasts": len(v),
                "status": "insufficient training rows",
            }
            model_log[model] = audit
            if len(t) < (60 if model == "ridge" else 30):
                continue
            a, b, state = design(t, v, features, controls)
            if model == "ridge":
                p = np.eye(a.shape[1]) * 10
                p[a.columns.get_loc("intercept"), a.columns.get_loc("intercept")] = 0
                beta = np.linalg.solve(a.T @ a + p, a.T @ t.target)
            else:
                if len(t) < 5 * a.shape[1] or np.linalg.matrix_rank(a) < a.shape[1]:
                    audit["status"] = "insufficient rows per coefficient or rank"
                    continue
                beta = np.linalg.lstsq(a, t.target, rcond=None)[0]
            test.loc[v.index, model] = b.to_numpy() @ beta
            audit.update(
                status="fitted",
                coefficients=dict(zip(a.columns, beta.tolist(), strict=True)),
                transform=state,
            )
        outputs.append(test)
    return pd.concat(outputs, ignore_index=True), log


def improvement_interval(delta, ciks):
    """Percentile CI for row-weighted mean loss difference, resampling whole issuers."""
    groups = (
        pd.DataFrame({"delta": np.asarray(delta), "cik": np.asarray(ciks)})
        .groupby("cik")
        .delta.agg(["sum", "count"])
    )
    if len(groups) < 10:
        return None
    rng = np.random.default_rng(201901)
    idx = rng.integers(0, len(groups), (2000, len(groups)))
    means = groups["sum"].to_numpy()[idx].sum(axis=1) / groups["count"].to_numpy()[
        idx
    ].sum(axis=1)
    return np.quantile(means, [0.025, 0.975]).tolist()


def score(data, model):
    f = data.dropna(subset=["target", model])
    out = {"n": len(f), "issuers": f.cik.nunique()}
    if not len(f):
        return out
    error = f[model] - f.target
    m = f.dropna(subset=["median"])
    denom = ((m["median"] - m.target) ** 2).sum()
    pair = f.dropna(subset=["persistence"])
    delta = (pair.persistence - pair.target).abs() - (pair[model] - pair.target).abs()
    rho = (
        float(spearmanr(f[model], f.target).statistic)
        if len(f) >= 10 and f[model].nunique() > 1 and f.target.nunique() > 1
        else None
    )
    return {
        **out,
        "mae": float(error.abs().mean()),
        "rmse": float(np.sqrt((error**2).mean())),
        "rho": rho,
        "r2_n": len(m),
        "r2_vs_median": float(1 - ((m[model] - m.target) ** 2).sum() / denom)
        if denom > 0
        else None,
        "persistence_pair_n": len(pair),
        "mae_gain": float(delta.mean()) if len(pair) else None,
        "gain_ci": improvement_interval(delta, pair.cik) if len(pair) else None,
    }


def summaries(frame):
    individual = {name: score(frame, name) for name in MODELS}
    paired = {}
    for name in SPECS:
        pair = frame.dropna(subset=[name, "persistence", "median", "target"])
        paired[name] = {m: score(pair, m) for m in ("median", "persistence", name)}
    # Fix a common CIK/vintage intersection, including ridge only when it was estimable.
    eligible = [m for m in CORE if frame[m].notna().any()]
    shared = frame.dropna(subset=["target", *eligible])
    return {
        "available": individual,
        "matched_vs_baselines": paired,
        "common_models": {name: score(shared, name) for name in eligible},
    }


def evaluate(panel):
    forecasts, log = forecast(panel)
    result = {"training": log, "vintages": {}, "coverage": {}, "segments": {}}
    columns = [
        "target",
        "forward_cfo_usd",
        "cash",
        "asset_growth",
        "revenue_growth",
        "closing_assets_usd",
        "income",
        "operating_profitability",
        "trade_wc_accruals",
        *SPECS,
    ]
    for y, g in forecasts.groupby("vintage"):
        result["vintages"][str(y)] = summaries(g)
        result["coverage"][str(y)] = {
            "selected": len(g),
            **{k: int(g[k].notna().sum()) for k in columns},
            "issuer_exits": int((g.exit_quarters > 0).sum()),
            "exit_quarters": int(g.exit_quarters.sum()),
            "perimeter_issuers": int((g.perimeter_quarters > 0).sum()),
            "observed_quarters": int(g.observed_quarters.sum()),
        }
    for label, part in (
        ("development", forecasts[forecasts.vintage < 2019]),
        ("validation", forecasts[forecasts.vintage == 2019]),
    ):
        result[label] = summaries(part)
        result["segments"][label] = {}
        for col in ("size_group", "industry"):
            result["segments"][label][col] = {
                str(k): {
                    "selected": len(g),
                    "observed": int(g.target.notna().sum()),
                    "models": {
                        m: score(
                            g.dropna(
                                subset=["target", "growth_cfo", "persistence", "median"]
                            ),
                            m,
                        )
                        for m in ("growth_cfo", "persistence", "median")
                    },
                }
                for k, g in part.groupby(col)
            }
    return forecasts, result


def run():
    path = OUT / "panel.csv"
    panel = pd.read_csv(path, dtype={"cik": str, "industry": str, "sic": str})
    forecasts, result = evaluate(panel)
    dest = OUT / "predictions.csv"
    forecasts.to_csv(dest, index=False)
    result["sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (
            path,
            dest,
            OUT / "lineage.jsonl",
            STUDY / "protocol.md",
            STUDY / "cohorts.json",
            STUDY / "sources.json",
        )
    }
    (STUDY / "results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    write_figures(result, ROOT / "reports/figures")
    return result


if __name__ == "__main__":
    run()
