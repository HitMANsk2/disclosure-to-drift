"""Report the frozen 2017 issuer development study from historical SEC archives."""

import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from statsmodels.api import OLS, add_constant

from src.issuer_cohort import freeze_cohort
from src.issuer_figures import write_figures
from src.issuer_prediction import anchor_features, outcomes, study_inputs
from src.sec_bulk import cache_quarter
from src.statistics import persistence_slopes

PREDICTORS = (
    "accruals_to_average_assets",
    "cash",
    "income",
    "cash_conversion",
    "revenue_growth",
    "operating_profitability",
    "trade_wc_accruals",
    "asset_growth",
)
TARGETS = ("future_cfo", "future_earnings")
REGRESSORS = (
    "cash",
    "accruals_to_average_assets",
    "operating_profitability",
    "asset_growth",
)


def _scaled(value, assets):
    return (
        value / assets
        if value is not None and assets is not None and assets > 0
        else None
    )


def issuer_observations(
    manifest: dict, inputs: dict
) -> tuple[list[dict], pd.DataFrame]:
    """Return row-level lineage and a flat panel with all selected issuers retained."""
    ledger, panel = [], []
    filings, events = defaultdict(list), defaultdict(list)
    for r in inputs["filings"].values():
        filings[r["cik"].zfill(10)].append(r)
    for e in inputs["events"]:
        events[e["cik"]].append(e)
    for issuer in manifest["issuers"]:
        cik = issuer["cik"]
        r = inputs["filings"][issuer["adsh"]]
        anchor = anchor_features(r, inputs["receipts"][r["release"]]["fsds"])
        targets = outcomes(filings[cik], events[cik])
        num = {k: v["value"] for k, v in anchor["features"].items()}
        a = num["average_assets_usd"]
        row = {
            "cik": cik,
            "name": issuer["name"],
            "sic": issuer["sic"],
            "anchor_accession": r["adsh"],
            **num,
            "income": _scaled(num["net_income_usd"], a),
            "cash": _scaled(num["operating_cash_flow_usd"], a),
        }
        for metric, target in zip(("cfo", "ni"), TARGETS, strict=True):
            row[target + "_usd"] = targets[metric]["value"]
            row[target] = _scaled(targets[metric]["value"], a)
        row["form15"] = any(
            e["form"].startswith("15-") and e["filed"] >= anchor["filed"]
            for e in events[cik]
        )
        row["form25"] = any(
            e["form"].startswith("25") and e["filed"] >= anchor["filed"]
            for e in events[cik]
        )
        ledger.append(
            {
                "cik": cik,
                "name": issuer["name"],
                "sic": issuer["sic"],
                "anchor": anchor,
                "targets": targets,
            }
        )
        panel.append(row)
    return ledger, pd.DataFrame(panel)


def _describe(series) -> dict:
    x = series.dropna()
    if x.empty:
        return {"n": 0, "mean": None, "q25": None, "median": None, "q75": None}
    return {
        "n": len(x),
        "mean": float(x.mean()),
        "q25": float(x.quantile(0.25)),
        "median": float(x.median()),
        "q75": float(x.quantile(0.75)),
    }


def summarize(panel: pd.DataFrame) -> dict:
    """Apply the frozen paired-sample, rank, quintile and HC3 regression rules."""
    data = panel.copy()
    accrual = "accruals_to_average_assets"
    # Quantile cutpoints belong to the anchor screen. Ties retain one group.
    edges = data[accrual].dropna().quantile([0.2, 0.4, 0.6, 0.8]).to_numpy()
    data["quintile"] = data[accrual].map(
        lambda x: 1 + np.searchsorted(edges, x, side="left") if pd.notna(x) else np.nan
    )
    results = {}
    for y in TARGETS:
        correlations = {}
        for k in PREDICTORS:
            pair = data[[k, y]].dropna()
            estimable = len(pair) >= 10 and pair.nunique().min() > 1
            correlations[k] = {
                "n": len(pair),
                "rho": float(spearmanr(pair[k], pair[y]).statistic)
                if estimable
                else None,
            }
        p = data[[y, "income", "cash"]].dropna()
        de = (p[y] - p.income).abs()
        dc = (p[y] - p.cash).abs()
        baseline = {
            "n": len(p),
            "income_mae": float(de.mean()) if len(p) else None,
            "cfo_mae": float(dc.mean()) if len(p) else None,
            "income_wins": int((de < dc).sum()),
            "cfo_wins": int((dc < de).sum()),
            "ties": int((de == dc).sum()),
        }
        fit_data = data[[y, *REGRESSORS]].dropna()
        fit = {
            "n": len(fit_data),
            "status": "insufficient sample or rank",
            "coefficients": {},
        }
        if len(fit_data) >= 25:
            design = add_constant(fit_data[list(REGRESSORS)], has_constant="add")
            if np.linalg.matrix_rank(design) == design.shape[1]:
                model = OLS(fit_data[y], design).fit(cov_type="HC3")
                fit.update(
                    status="estimated",
                    coefficients={
                        k: {"estimate": float(v), "hc3_se": float(model.bse[k])}
                        for k, v in model.params.items()
                    },
                )
        quintiles = []
        for q in range(1, 6):
            group = data[data.quintile == q]
            quintiles.append(
                {"quintile": q, "assigned": len(group), **_describe(group[y])}
            )
        selection = {}
        for label, group in (
            ("observed", data[data[y].notna()]),
            ("missing", data[data[y].isna()]),
        ):
            selection[label] = {
                "n": len(group),
                "assets_usd": _describe(group.closing_assets_usd),
                "accruals": _describe(group[accrual]),
                "two_digit_sic_counts": group.sic.str.zfill(4)
                .str[:2]
                .value_counts()
                .to_dict(),
            }
        results[y] = {
            "correlations": correlations,
            "quintiles": quintiles,
            "baselines": baseline,
            "regression": fit,
            "selection": selection,
        }
    slopes = data.assign(quarter="2017Q1", accrual=data[accrual])
    spread = persistence_slopes(slopes).iloc[0]
    return {
        "n": len(data),
        "descriptive": {
            k: _describe(data[k])
            for k in (
                *PREDICTORS,
                "net_income_usd",
                "operating_cash_flow_usd",
                *TARGETS,
                "future_cfo_usd",
                "future_earnings_usd",
            )
        },
        "targets": results,
        "persistence": {
            "n": len(slopes[["cash", "accrual", "future_earnings"]].dropna()),
            "cash_minus_accrual": float(spread) if np.isfinite(spread) else None,
        },
    }


def study_report(root: Path) -> dict:
    """Freeze the metadata-only selection before acquiring or opening later releases."""
    raw = root / "data/raw"
    contact = os.getenv("SEC_USER_AGENT")
    cache_quarter("2017q1", raw / "fsds", contact)
    cohort_path = root / "research/issuer-expansion-cohort.json"
    manifest = freeze_cohort(raw / "fsds", cohort_path)
    inputs = study_inputs(manifest, raw, contact)
    results_path = root / "research/issuer-expansion-results.json"
    if results_path.exists():
        pinned = json.loads(results_path.read_text())["sources"]
        for quarter, sources in inputs["receipts"].items():
            for kind, receipt in sources.items():
                if receipt["sha256"] != pinned[quarter][kind]["sha256"]:
                    raise ValueError(f"source bytes changed for {quarter} {kind}")
    ledger, panel = issuer_observations(manifest, inputs)
    summary = summarize(panel)
    summary.update(
        screen=manifest["screen_counts"],
        protocol_sha256=manifest["protocol_sha256"],
        cohort_sha256=hashlib.sha256(cohort_path.read_bytes()).hexdigest(),
        sources=inputs["receipts"],
        form15=int(panel.form15.sum()),
        form25=int(panel.form25.sum()),
    )
    summary["quarter_status"] = {
        m: dict(
            Counter(q["status"] for r in ledger for q in r["targets"][m]["quarters"])
        )
        for m in ("cfo", "ni")
    }
    summary["quarter_gaps"] = {
        m: dict(
            Counter(
                q["reason"]
                for r in ledger
                for q in r["targets"][m]["quarters"]
                if "reason" in q
            )
        )
        for m in ("cfo", "ni")
    }
    summary["exit_filings"] = [
        {**e, "name": r["name"]}
        for r in ledger
        for e in r["targets"]["filing_events"]
        if e["form"].startswith(("15-", "25")) and e["filed"] >= r["anchor"]["filed"]
    ]
    processed = root / "data/processed"
    processed.mkdir(parents=True, exist_ok=True)
    (processed / "issuer-expansion-ledger.json").write_text(
        json.dumps(ledger, allow_nan=False)
    )
    panel.to_csv(processed / "issuer-expansion-panel.csv", index=False)
    results_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    write_figures(summary, root / "reports/figures")
    return summary
