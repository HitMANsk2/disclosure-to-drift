"""Predeclared inference for eligible monthly series. Inputs use decimal returns."""

from datetime import date
from math import ceil, sqrt

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr
from statsmodels.api import OLS, add_constant
from statsmodels.stats.multitest import multipletests

from config import BOOTSTRAP_SEED, HOLDOUT_MONTHS

FACTORS = ["MKT-RF", "SMB", "HML", "RMW", "CMA", "MOM"]
FAMILY = (
    "ew_spread",
    "ex_microcap_vw",
    "six_factor_alpha",
    "conversion_slope",
    "persistence_difference",
    "event_63_spread",
)
CONTROLS = ["size", "momentum", "profitability", "growth", "liquidity"]


def partition(first_earned: date, last_earned: date) -> str | None:
    """Purge labels spanning partitions using first and last earned session dates."""
    if last_earned < first_earned:
        raise ValueError("reversed label interval")
    for a, b, name in [
        (2013, 2018, "development"),
        (2019, 2020, "validation"),
        (2021, 2025, "holdout"),
    ]:
        if a <= first_earned.year <= last_earned.year <= b:
            return name
    return None


def hac(y, x=None, lags: int = 6) -> dict:
    """OLS intercept and slopes, Bartlett HAC, asymptotic normal 95% intervals."""
    y = np.asarray(y, dtype=float)
    design = (
        np.ones((len(y), 1))
        if x is None
        else add_constant(np.asarray(x, dtype=float), has_constant="add")
    )
    if y.ndim != 1 or len(y) <= max(lags, design.shape[1]) or lags < 0:
        raise ValueError("insufficient observations for HAC")
    if (
        not np.isfinite(y).all()
        or not np.isfinite(design).all()
        or np.linalg.matrix_rank(design) < design.shape[1]
    ):
        raise ValueError("nonfinite or unidentified regression")
    fit = OLS(y, design).fit(
        cov_type="HAC",
        cov_kwds={"maxlags": lags, "kernel": "bartlett", "use_correction": False},
        use_t=False,
    )
    return {
        "n": len(y),
        "lags": lags,
        "estimate": fit.params.tolist(),
        "se": fit.bse.tolist(),
        "p": [float(v) if np.isfinite(v) else None for v in fit.pvalues],
        "interval": fit.conf_int().tolist(),
    }


def detectable_mean(development, n: int = 60, lags: int = 6) -> float:
    """80%-power two-sided 5% MDE using development-period long-run variance."""
    fit = hac(development, lags=lags)
    return (norm.ppf(0.975) + norm.ppf(0.8)) * fit["se"][0] * sqrt(len(development) / n)


def attribution(
    returns: pd.Series, monthly: pd.DataFrame, *, funded: bool = False
) -> dict:
    """Join on earned month. CAPM/FF3 use their source variants when supplied."""
    if returns.index.has_duplicates or monthly.index.has_duplicates:
        raise ValueError("duplicate factor or return month")
    f = monthly.reindex(returns.index)
    reports = {}
    for name, cols in [
        ("CAPM", FACTORS[:1]),
        ("FF3", FACTORS[:3]),
        ("FF5", FACTORS[:5]),
        ("FF5_MOM", FACTORS),
    ]:
        variant = name in {"CAPM", "FF3"} and "MKT-RF_FF3" in f.columns
        regressors = [c + "_FF3" for c in cols] if variant else cols
        series = returns - f["RF_FF3" if variant else "RF"] if funded else returns
        reports[name] = hac(series, f[regressors])
    return reports


def block_bootstrap(
    returns,
    factors=None,
    *,
    draws: int = 10000,
    block: int = 12,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    """Circular joint return-factor draws; intercepts refit within each replicate."""
    y = np.asarray(returns, dtype=float)
    n = len(y)
    if n < block or block < 1 or draws < 1 or not np.isfinite(y).all():
        raise ValueError("complete series spanning at least one block required")
    x = (
        None
        if factors is None
        else add_constant(np.asarray(factors, dtype=float), has_constant="add")
    )
    if x is not None and (len(x) != n or not np.isfinite(x).all()):
        raise ValueError("invalid joint factor sample")
    rng = np.random.default_rng(seed)
    starts = rng.integers(n, size=(draws, ceil(n / block)))
    indices = ((starts[:, :, None] + np.arange(block)) % n).reshape(draws, -1)[:, :n]
    result = {
        "draws": draws,
        "block": block,
        "seed": seed,
        "mean_interval": np.quantile(y[indices].mean(axis=1), [0.025, 0.975]).tolist(),
    }
    if x is not None:
        alphas = []
        for index in indices:
            beta, _, rank, _ = np.linalg.lstsq(x[index], y[index], rcond=None)
            if rank == x.shape[1]:
                alphas.append(beta[0])
        result.update(
            alpha_draws=len(alphas),
            alpha_interval=np.quantile(alphas, [0.025, 0.975]).tolist()
            if alphas
            else None,
        )
    return result


def holdout(
    rows: pd.DataFrame,
    *,
    coverage_verified: bool,
    monthly_factors: pd.DataFrame | None = None,
    development: pd.Series | None = None,
) -> dict:
    """Always publish 60 scheduled slots. Unresolved slots block the primary test."""
    if rows.index.has_duplicates:
        raise ValueError("duplicate return month")
    data = rows.reindex(HOLDOUT_MONTHS).copy()
    for col in ("low", "high"):
        if col not in data:
            data[col] = np.nan
        data[col] = pd.to_numeric(data[col], errors="coerce")
    spread = data["low"] - data["high"]
    good = np.isfinite(data[["low", "high"]]).all(axis=1)
    if "status" in data:
        good &= data["status"].eq("resolved")
    schedule = []
    for m, r in data.iterrows():
        schedule.append(
            {
                "month": m,
                "low": float(r.low) if good[m] else None,
                "high": float(r.high) if good[m] else None,
                "spread": float(spread[m]) if good[m] else None,
                "status": "resolved" if good[m] else "unresolved",
                "reason": None
                if good[m]
                else str(r["reason"])
                if pd.notna(r.get("reason"))
                else "missing verified leg returns",
            }
        )
    result = {
        "schedule": schedule,
        "resolved_months": int(good.sum()),
        "scheduled_months": 60,
        "exploratory_complete_case_mean": float(spread[good].mean())
        if good.any()
        else None,
    }
    if not coverage_verified or not good.all():
        return {**result, "primary_status": "unresolved", "primary": None}
    primary = hac(spread)
    result.update(
        primary_status="computed",
        primary=primary,
        mean_bps_per_month=10000 * primary["estimate"][0],
        mean_low=float(data.low.mean()),
        mean_high=float(data.high.mean()),
        lag_sensitivity={str(k): hac(spread, lags=k) for k in (3, 12)},
        autocorrelations=[
            float(spread.autocorr(k))
            if spread.iloc[k:].nunique() > 1 and spread.iloc[:-k].nunique() > 1
            else None
            for k in range(1, 13)
        ],
    )
    if development is not None:
        result["development_mde"] = detectable_mean(development)
    factors = None
    if monthly_factors is not None:
        try:
            result["attribution"] = attribution(spread, monthly_factors)
            factors = monthly_factors.reindex(data.index)[FACTORS]
        except (KeyError, ValueError) as error:
            result["attribution"] = {"status": "unresolved", "reason": str(error)}
    result["bootstrap"] = block_bootstrap(spread, factors)
    return result


def common_sample_slopes(panel: pd.DataFrame) -> pd.DataFrame:
    """Monthly raw-rank IC and cross-sectional controlled accrual/conversion slopes.

    One nonpilot issuer per formation month; 'month' labels the realized next
    month. Controls and signals are point-in-time values from formation.
    """
    from config import PILOT_CIKS

    cols = ["accrual", "conversion", *CONTROLS]
    data = panel.loc[~panel.cik.astype(str).str.zfill(10).isin(PILOT_CIKS)]
    if data.duplicated(["month", "cik"]).any():
        raise ValueError("duplicate issuer month")
    result = []
    for month, g in data.groupby("month", sort=True):
        g = g.replace([np.inf, -np.inf], np.nan).dropna(
            subset=[*cols, "industry", "next_return"]
        )
        if g.empty:
            result.append(
                {
                    "month": month,
                    "n": 0,
                    "rank_ic": np.nan,
                    "accrual_slope": np.nan,
                    "conversion_slope": np.nan,
                }
            )
            continue
        x = g[cols].join(pd.get_dummies(g.industry, drop_first=True, dtype=float))
        design = add_constant(x, has_constant="add").to_numpy(dtype=float)
        row = {
            "month": month,
            "n": len(g),
            "rank_ic": np.nan,
            "accrual_slope": np.nan,
            "conversion_slope": np.nan,
        }
        if len(g) > 1 and g.accrual.nunique() > 1 and g.next_return.nunique() > 1:
            row["rank_ic"] = spearmanr(g.accrual, g.next_return).statistic
        if (
            len(g) > design.shape[1]
            and np.linalg.matrix_rank(design) == design.shape[1]
        ):
            coef = np.linalg.lstsq(design, g.next_return, rcond=None)[0]
            row.update(accrual_slope=coef[1], conversion_slope=coef[2])
        result.append(row)
    return pd.DataFrame(result).set_index("month") if result else pd.DataFrame()


def persistence_slopes(panel: pd.DataFrame) -> pd.Series:
    """Quarterly cash-minus-accrual slope for next-four-quarter earnings, scaled by assets."""
    from config import PILOT_CIKS

    out = {}
    data = panel.loc[~panel.cik.astype(str).str.zfill(10).isin(PILOT_CIKS)]
    for quarter, g in data.groupby("quarter", sort=True):
        g = g.replace([np.inf, -np.inf], np.nan).dropna(
            subset=["cash", "accrual", "future_earnings"]
        )
        x = np.column_stack([np.ones(len(g)), g.cash, g.accrual])
        out[quarter] = np.nan
        if len(g) > 3 and np.linalg.matrix_rank(x) == 3:
            beta = np.linalg.lstsq(x, g.future_earnings, rcond=None)[0]
            out[quarter] = beta[1] - beta[2]
    return pd.Series(out, dtype=float)


def slope_inference(slopes: pd.Series, *, quarterly: bool = False) -> dict:
    """Keep gaps in the scheduled HAC time axis; unresolved slopes block inference."""
    freq = "Q" if quarterly else "M"
    idx = pd.PeriodIndex(slopes.index, freq=freq)
    if not len(idx) or idx.has_duplicates:
        raise ValueError("unique slope periods required")
    aligned = pd.Series(slopes.to_numpy(), index=idx).reindex(
        pd.period_range(min(idx), max(idx), freq=freq)
    )
    return hac(aligned, lags=4 if quarterly else 6)


def event_month_spreads(events: pd.DataFrame) -> pd.Series:
    """Keep same-entry-month events together for block resampling."""
    from config import PILOT_CIKS

    data = events.loc[~events.cik.astype(str).str.zfill(10).isin(PILOT_CIKS)]
    legs = (
        data.groupby(["entry_month", "quintile"])
        .abnormal_return.agg(lambda s: s.mean(skipna=False))
        .unstack()
    )
    legs = legs.reindex(columns=[1, 5])
    return legs[1] - legs[5]


def holm(p_values: dict[str, float]) -> dict:
    """Adjust the predeclared six-test family; missing tests retain their slots."""
    if set(p_values) - set(FAMILY):
        raise ValueError("undeclared secondary endpoint")
    values = [p_values.get(k) for k in FAMILY]
    if any(v is not None and not 0 <= v <= 1 for v in values):
        raise ValueError("invalid p-value")
    adjusted = multipletests([1 if v is None else v for v in values], method="holm")[1]
    return {
        k: float(a) if v is not None else None
        for k, a, v in zip(FAMILY, adjusted, values)
    }
