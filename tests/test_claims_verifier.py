"""Independent publication checks must reject plausible corruptions of stored results."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pandas as pd
import pytest

path = Path(__file__).resolve().parents[1] / "research/publication-v1/verify_claims.py"
spec = spec_from_file_location("publication_verifier", path)
verifier = module_from_spec(spec)
spec.loader.exec_module(verifier)


@pytest.mark.parametrize("mutation", [None, "quarter", "lad", "mae"])
def test_published_result_controls(monkeypatch, mutation):
    read = verifier.read

    def read_result(path):
        result = read(path)
        if path == verifier.ROBUST / "results.json":
            if mutation == "quarter":
                result["cases"][0]["quarter_cfo_usd"][0] += 1_000_000
            elif mutation == "lad":
                result["training"]["2019"]["fits"]["full"]["coefficients"]["lad"][
                    0
                ] += 500
            elif mutation == "mae":
                result["evaluation"]["target"]["exploratory_2019"]["models"]["lad"][
                    "mae"
                ] += 1
        return result

    monkeypatch.setattr(verifier, "read", read_result)
    if mutation:
        with pytest.raises(AssertionError):
            verifier.verify()
    else:
        assert len(verifier.verify()) == 900


def test_nonunique_lad_and_independent_training_objectives():
    # Every intercept in [0, 2] minimizes LAD. The other three losses minimize at 1.
    train = pd.DataFrame({"cash": [5] * 10, "target_as_filed": [0, 2] * 5})
    forecasts = pd.DataFrame(
        {"cash": [5], "ols": [1.0], "winsor": [1.0], "huber": [1.0]}
    )
    fit = {
        "transform": {
            "columns": ["intercept"],
            "industry_groups": [],
            "clip_low": {"cash": 5},
            "clip_high": {"cash": 5},
            "mean": {"cash": 5},
            "sd": {"cash": 0},
        },
        "target_limits": [0, 2],
        "huber_threshold": 1.345 * 1.4826,
        "coefficients": {"ols": [1], "huber": [1], "winsor": [1]},
    }
    for intercept in (0.25, 1.75):
        fit["coefficients"]["lad"] = [intercept]
        forecasts["lad"] = intercept
        verifier.check_fit(train, forecasts, ["cash"], "", fit)
    for method in fit["coefficients"]:
        # Changing the forecasts to agree with a bad fit must still fail on training loss.
        bad = {**fit, "coefficients": {**fit["coefficients"], method: [3]}}
        with pytest.raises(AssertionError):
            verifier.check_fit(
                train, forecasts.assign(**{method: 3}), ["cash"], "", bad
            )
