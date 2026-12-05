"""Offline, prespecified robustness comparison on the frozen chronological CFO panel."""

import hashlib
import json

import numpy as np
import pandas as pd
from scipy.optimize import least_squares, linprog

from src.cfo_extreme_evidence import V2, evidence, verify
from src.cfo_forecast import GROWTH_CFO, design, improvement_interval, score
from src.cfo_vintages import STUDY, YEARS

METHODS = ("ols", "lad", "huber", "winsor")
BENCHMARKS = ["median", "persistence", "growth_cfo"]
NESTED = [f"{m}_cash" for m in METHODS]
MODELS = [*BENCHMARKS, *METHODS, *NESTED]
INPUT_HASH = "fb606c5b38d9e78054bd6d537de70d7de09fc7250c7e4e6d370e862e38eceb69"


def fit_losses(x: np.ndarray, y: np.ndarray) -> tuple[dict, dict]:
    """Fit all four losses to one training matrix. Winsorization touches only y here."""
    n, p = x.shape
    quantiles = np.quantile(y, [0.01, 0.99])
    fits = {
        "ols": np.linalg.lstsq(x, y, rcond=None)[0],
        "winsor": np.linalg.lstsq(x, np.clip(y, *quantiles), rcond=None)[0],
    }
    # One nonnegative variable per absolute residual, with both signed inequalities.
    slack = -np.eye(n)
    lp = linprog(
        np.r_[np.zeros(p), np.ones(n)],
        A_ub=np.block([[x, slack], [-x, slack]]),
        b_ub=np.r_[y, -y],
        bounds=[(None, None)] * p + [(0, None)] * n,
        method="highs",
    )
    audit = {
        "target_limits": quantiles.tolist(),
        "lad_success": bool(lp.success),
        "huber_success": False,
    }
    if lp.success:
        fits["lad"] = lp.x[:p]
        residual = y - x @ fits["lad"]
        scale = max(1e-8, 1.4826 * np.median(np.abs(residual - np.median(residual))))
        delta = 1.345 * scale
        huber = least_squares(
            lambda b: x @ b - y,
            fits["lad"],
            jac=lambda b: x.copy(),
            loss="huber",
            f_scale=delta,
            max_nfev=2000,
            xtol=1e-12,
            ftol=1e-12,
            gtol=1e-12,
        )
        audit.update(huber_threshold=float(delta), huber_success=bool(huber.success))
        if huber.success:
            fits["huber"] = huber.x
    return fits, audit


def verified_panel(cases: list[dict]) -> pd.DataFrame:
    verify(STUDY / "predictions.csv", INPUT_HASH)
    panel = pd.read_csv(STUDY / "predictions.csv", dtype={"cik": str, "industry": str})
    panel["target_as_filed"] = panel.target
    panel["forward_cfo_v2_usd"] = panel.forward_cfo_usd
    panel["average_assets_v2_usd"] = panel.average_assets
    panel["closing_assets_v2_usd"] = panel.closing_assets_usd
    panel["influence_case"] = False
    for c in cases:
        mask = (panel.cik == c["cik"]) & (panel.vintage == c["vintage"])
        if mask.sum() != 1:
            raise ValueError("missing or duplicated evidence key")
        r = panel[mask].iloc[0]
        if (
            r.anchor_accession != c["filings"][0]["adsh"]
            or r.forward_cfo_usd != c["v1_forward_cfo"]
            or r.average_assets != c["v1_average_assets"]
            or r.closing_assets_usd != c["grid_closing_assets"]
            or not np.isclose(r.target, r.forward_cfo_usd / r.average_assets)
            or not np.isclose(r.cash, c["prior_cfo_usd"] / c["average_assets_usd"])
        ):
            raise ValueError("case does not reconcile to checkpoint")
        panel.loc[mask, "influence_case"] = True
        if c["anchor_and_first_q1_unit_multiplier"] != 1:
            panel.loc[
                mask,
                [
                    "target_as_filed",
                    "forward_cfo_v2_usd",
                    "average_assets_v2_usd",
                    "closing_assets_v2_usd",
                ],
            ] = [
                c["target"],
                c["forward_cfo_usd"],
                c["average_assets_usd"],
                c["grid_closing_assets"] * c["anchor_and_first_q1_unit_multiplier"],
            ]
    return panel


def enforce_conditions(x):
    return len(x) >= max(30, 5 * x.shape[1]) and np.linalg.matrix_rank(x) == x.shape[1]


def loss_summary(y, prediction):
    residual = y - prediction
    return {
        "mae": float(np.mean(abs(residual))),
        "rmse": float(np.sqrt(np.mean(residual**2))),
    }


def influence(train, matched, label):
    """Case-deletion sensitivity on the same evaluation rows; refit training transforms."""
    a, b, _ = design(train, matched, GROWTH_CFO, False)
    x, y = a.to_numpy(), train[label].to_numpy()
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residual = y - x @ beta
    h = np.sum(np.linalg.qr(x)[0] ** 2, axis=1)
    mse = residual @ residual / (len(x) - len(beta))
    base_pred = b.to_numpy() @ beta
    case_mask = train.influence_case.to_numpy()
    audit = {
        "case_share_squared_targets": float(np.sum(y[case_mask] ** 2) / (y @ y)),
        "coefficients": dict(zip(a.columns, beta.tolist(), strict=True)),
        "full": loss_summary(matched.target.to_numpy(), base_pred),
        "cases": {},
        "deletions": {},
    }
    for pos in np.flatnonzero(case_mask):
        cik = train.cik.iloc[pos]
        audit["cases"][cik] = {
            "residual": float(residual[pos]),
            "leverage": float(h[pos]),
            "cooks_distance": float(
                (residual[pos] ** 2 / (len(beta) * mse)) * h[pos] / (1 - h[pos]) ** 2
            ),
        }
    if not case_mask.any():
        return audit
    for key in [*audit["cases"], "joint"]:
        omit = train.influence_case & ((train.cik == key) | (key == "joint"))
        sub = train.loc[~omit]
        aa, bb, _ = design(sub, matched, GROWTH_CFO, False)
        if not enforce_conditions(aa):
            audit["deletions"][key] = {"status": "insufficient support"}
            continue
        coef = np.linalg.lstsq(aa, sub[label], rcond=None)[0]
        pred = bb.to_numpy() @ coef
        move = np.abs(base_pred - pred)
        audit["deletions"][key] = {
            **loss_summary(matched.target.to_numpy(), pred),
            "coefficients": dict(zip(aa.columns, coef.tolist(), strict=True)),
            "mean_abs_forecast_shift": float(move.mean()),
            "max_abs_forecast_shift": float(move.max()),
        }
    return audit


def chronological(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Use a strict New York April 1 cutoff for forecasts and matured training labels."""
    usable = pd.to_datetime(panel.label_usable, format="mixed", utc=True)
    anchor = pd.to_datetime(panel.anchor_usable, format="mixed", utc=True)
    boundary = pd.Timestamp("2021-01-01", tz="America/New_York")
    if (
        not panel.vintage.isin(YEARS).all()
        or panel.duplicated(["vintage", "cik"]).any()
        or anchor.isna().any()
        or (usable >= boundary).any()
        or (usable <= anchor).any()
        or (panel.target.notna() & usable.isna()).any()
        or not panel.target.isna().equals(panel.target_as_filed.isna())
    ):
        raise ValueError("invalid vintage, key or disclosure clock")
    frames, log = [], {}
    for year in YEARS:
        cutoff = pd.Timestamp(f"{year}-04-01", tz="America/New_York")
        train = panel.loc[(panel.vintage < year) & (usable < cutoff)].dropna(
            subset=["target_as_filed", *GROWTH_CFO]
        )
        test = panel[panel.vintage == year].copy()
        if (anchor.loc[test.index] >= cutoff).any():
            raise ValueError("future anchor")
        eligible = test.dropna(subset=GROWTH_CFO)
        test[[*METHODS, *NESTED]] = np.nan
        audit = log[year] = {
            "train_n": len(train),
            "eligible_anchors": len(eligible),
            "latest_matured": str(usable[train.index].max()) if len(train) else None,
            "fits": {},
            "influence": {},
        }
        for features, suffix in [(GROWTH_CFO, ""), (["cash"], "_cash")]:
            if len(train) < 30:
                continue
            a, b, state = design(train, eligible, features, False)
            if not enforce_conditions(a):
                audit["fits"][suffix or "full"] = {
                    "status": "insufficient rank or support"
                }
                continue
            fits, info = fit_losses(a.to_numpy(), train.target_as_filed.to_numpy())
            for method, coef in fits.items():
                test.loc[eligible.index, method + suffix] = b.to_numpy() @ coef
            audit["fits"][suffix or "full"] = {
                **info,
                "transform": state,
                "coefficients": {m: v.tolist() for m, v in fits.items()},
            }
            if not suffix:
                v1 = np.linalg.lstsq(a, train.target, rcond=None)[0]
                if not np.allclose(b @ v1, eligible.growth_cfo, rtol=1e-10, atol=1e-10):
                    raise ValueError("could not replay original OLS")
        if year == 2019:
            largest = (
                train.assign(magnitude=train.target.abs())
                .sort_values(
                    ["magnitude", "vintage", "cik"], ascending=[False, True, True]
                )
                .head(3)
            )
            if set(largest.index) != set(train[train.influence_case].index):
                raise ValueError("evidence cases do not match frozen top-three rule")
        matched = test.dropna(subset=["target", *MODELS])
        if len(matched):
            for label in ["target", "target_as_filed"]:
                audit["influence"][label] = influence(train, matched, label)
        frames.append(test)
    return pd.concat(frames, ignore_index=True), log


def matched_scores(frame: pd.DataFrame, target: str) -> dict:
    """All estimates, benchmarks and paired intervals use the same issuer-vintages."""
    f = frame.dropna(subset=[target, *MODELS]).copy()
    f["target"] = f[target]
    scores = {}
    for m in MODELS:
        s = score(f, m)
        if len(f):
            denom = ((f.persistence - f.target) ** 2).sum()
            s["r2_vs_persistence"] = (
                float(1 - ((f[m] - f.target) ** 2).sum() / denom) if denom else None
            )
            if m in METHODS:
                gain = (f[m + "_cash"] - f.target).abs() - (f[m] - f.target).abs()
                s.update(
                    growth_gain=float(gain.mean()),
                    growth_ci=improvement_interval(gain, f.cik),
                )
        scores[m] = s
    return {
        "selected": len(frame),
        "labels": int(frame.target.notna().sum()),
        "common_forecasts": int(frame[MODELS].notna().all(axis=1).sum()),
        "matched": len(f),
        "models": scores,
    }


def run() -> dict:
    """Replay frozen sources without network access and write only V2 study artifacts."""
    verify(
        V2 / "protocol.md",
        "c03fc671ef71b77a0645bba92d122bb8a58e0190437bd4993b689d2bb470106e",
    )
    verify(
        V2 / "measurement.md",
        "78602da2e4dfd33a5c5ce5100c4665dda233064dcee33034632e937b4f271c59",
    )
    verify(
        STUDY / "results.json",
        "b73e2cca278f51c1b1aaca28919ec2c5381469579bd42325a0c87accc0977fbd",
    )
    v1_digests = json.loads((STUDY / "results.json").read_bytes())["sha256"]
    for name in ("cohorts.json", "protocol.md"):
        verify(STUDY / name, v1_digests[name])
    cases = evidence()
    frame, log = chronological(verified_panel(cases))
    cols = [
        "vintage",
        "cik",
        "anchor_accession",
        "exploratory_2017",
        "anchor_usable",
        "label_usable",
        "influence_case",
        "forward_cfo_v2_usd",
        "average_assets_v2_usd",
        "closing_assets_v2_usd",
        "target",
        "target_as_filed",
        *MODELS,
    ]
    path = V2 / "predictions.csv"
    frame[cols].to_csv(path, index=False)
    groups = {str(y): part for y, part in frame.groupby("vintage")}
    groups.update(
        development=frame[frame.vintage < 2019],
        exploratory_2019=frame[frame.vintage == 2019],
    )
    result = {
        "v1_predictions_sha256": INPUT_HASH,
        "v2_predictions_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "cases": cases,
        "training": log,
        "evaluation": {
            label: {key: matched_scores(part, label) for key, part in groups.items()}
            for label in ["target", "target_as_filed"]
        },
    }
    (V2 / "results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    return result


if __name__ == "__main__":
    run()
