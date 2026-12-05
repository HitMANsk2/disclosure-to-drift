"""Read-only projections of the frozen research releases used by the terminal."""

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd
from scipy.optimize import brentq

from src.company_valuation import discounted_fcff

ROOT = Path(__file__).resolve().parents[1] / "research"
FILES = {
    "filing_receipts": "cfo-forecast-v1/sources.json",
    "cohorts": "cfo-forecast-v1/cohorts.json",
    "forecast": "cfo-forecast-v1/predictions.csv",
    "corrected": "cfo-robustness-v2/predictions.csv",
    "original_scores": "cfo-forecast-v1/results.json",
    "robust_scores": "cfo-robustness-v2/results.json",
    "diagnostic": "historical-market-validation-v1/fundamental-diagnostic.csv",
    "calibration": "company-assessment-v1/2019/coverage.json",
    "cards": "company-assessment-v1/2019/assessments.json",
    "valuations": "company-valuation-v1/2019/formation.csv",
    "detail": "company-valuation-v1/2019/assessments.json",
    "validation": "historical-market-validation-v1/summary.json",
    "receipts": "historical-market-validation-v1/sources.json",
    "paper": "publication-v1/manuscript.md",
    "procurement": "historical-market-validation-v1/procurement.md",
}
FEATURES = {
    "cash": "Operating CFO / average assets",
    "operating_profitability": "Operating income / average assets",
    "revenue_growth": "Revenue growth",
    "asset_growth": "Asset growth",
    "trade_wc_accruals": "Trade working-capital accruals / assets",
}
MODELS = {
    "median": "Historical median",
    "persistence": "Prior CFO persistence",
    "growth": "Growth OLS",
    "growth_cfo": "Growth + CFO · original OLS",
    "controlled": "Industry / size controls",
    "ridge": "Ridge",
    "ols": "Corrected OLS",
    "lad": "Median regression",
    "huber": "Huber regression",
    "winsor": "Winsorized training target",
    "ols_cash": "Corrected OLS · CFO only",
    "lad_cash": "Median regression · CFO only",
    "huber_cash": "Huber regression · CFO only",
    "winsor_cash": "Winsorized OLS · CFO only",
}


@lru_cache
def artifact(key):
    """Read only named release artifacts. User input never determines a path."""
    path = ROOT / FILES[key]
    if path.suffix == ".csv":
        return pd.read_csv(path, dtype={"cik": str, "sic": str})
    if path.suffix == ".json":
        return json.loads(path.read_bytes())
    return path.read_text()


@lru_cache
def formations():
    """Join anchor-only columns on the frozen accession, including V2's verified scaling."""
    panel = artifact("forecast")[
        ["vintage", "cik", "anchor_accession", *FEATURES]
    ].drop(columns="cash")
    corrected = artifact("corrected")[
        [
            "vintage",
            "cik",
            "anchor_accession",
            "persistence",
            "average_assets_v2_usd",
            "closing_assets_v2_usd",
        ]
    ]
    panel = panel.merge(
        corrected, on=["vintage", "cik", "anchor_accession"], validate="one_to_one"
    ).rename(
        columns={
            "persistence": "cash",
            "average_assets_v2_usd": "average_assets_usd",
            "closing_assets_v2_usd": "closing_assets_usd",
        }
    )
    members = pd.DataFrame(
        [
            {**m, "vintage": int(y)}
            for y, v in artifact("cohorts")["vintages"].items()
            for m in v["issuers"]
        ]
    ).rename(columns={"adsh": "anchor_accession"})
    panel = members.merge(
        panel, on=["cik", "vintage", "anchor_accession"], validate="one_to_one"
    )
    if len(panel) != 900 or set(panel.vintage) != set(range(2014, 2020)):
        raise ValueError("Unexpected formation coverage")
    panel["anchor_cfo"] = panel.cash * panel.average_assets_usd
    case_dollars = {
        case["filings"][0]["adsh"]: case["prior_cfo_usd"]
        for case in artifact("robust_scores")["cases"]
    }
    case_rows = panel.anchor_accession.isin(case_dollars)
    panel.loc[case_rows, "anchor_cfo"] = panel.loc[case_rows, "anchor_accession"].map(
        case_dollars
    )
    measured = artifact("diagnostic").set_index("accession")["verified_cfo_usd"]
    march = panel.vintage == 2019
    panel.loc[march, "anchor_cfo"] = panel.loc[march, "anchor_accession"].map(measured)
    return panel.sort_values(["vintage", "rank_key"])


def company_rows(cik, year):
    """Return the selected anchor and only earlier observed cohort memberships for the CIK."""
    rows = formations()
    history = rows[(rows.cik == cik) & (rows.vintage <= year)]
    return history[history.vintage == year].iloc[0], history


def detail_for(key, cik):
    return next((r for r in artifact(key) if r["cik"] == cik), None)


def sensitivity(fcff, growth, wacc, terminal, assumed_ev):
    """Session-only USD million enterprise values and inverse growth on analyst inputs."""
    base = discounted_fcff(fcff, growth, wacc, terminal)
    grid = []
    for shift in (-0.01, 0, 0.01):
        for delta in (-0.005, 0, 0.005):
            rate, g = wacc + shift, terminal + delta
            grid.append(
                {
                    "WACC": rate,
                    "Terminal growth": g,
                    "EV · USD m": discounted_fcff(fcff, growth, rate, g)
                    if rate > max(0, g)
                    else None,
                }
            )

    def gap(x):
        return discounted_fcff(fcff, x, wacc, terminal) - assumed_ev

    implied = (
        brentq(gap, -0.75, 1.0)
        if assumed_ev and assumed_ev > 0 and gap(-0.75) <= 0 <= gap(1)
        else None
    )
    return base, pd.DataFrame(grid), implied
