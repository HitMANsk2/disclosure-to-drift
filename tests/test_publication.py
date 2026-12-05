"""The validation table must reproduce the checkpointed score fields and units."""

import json
from pathlib import Path


def test_manuscript_forecast_table_matches_primary_source():
    research = Path(__file__).resolve().parents[1] / "research"
    scores = json.loads((research / "cfo-robustness-v2/results.json").read_text())[
        "evaluation"
    ]["target_as_filed"]["exploratory_2019"]["models"]
    md = (research / "publication-v1/manuscript.md").read_text()
    for model, label in {
        "persistence": "Persistence",
        "growth_cfo": "Original growth + CFO OLS",
        "ols": "Corrected OLS",
        "lad": "Median regression",
        "huber": "Huber regression",
        "winsor": "OLS with training-target winsorization",
    }.items():
        s = scores[model]
        assert (
            f"| {label} | {100 * s['mae']:.2f} | {100 * s['rmse']:.2f} | {s['rho']:.3f} |"
            in md
        )
