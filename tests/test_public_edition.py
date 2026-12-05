"""Public market evidence is restricted to factual terms, source links and counts."""

from src.terminal_data import FILES, ROOT, artifact


def test_market_summary_discloses_coverage_without_security_records():
    summary = artifact("validation")
    assert set(summary) == {
        "scope",
        "companies",
        "fundamental_coverage",
        "issuer_caps",
        "terminal_control",
    }
    assert summary["issuer_caps"] == 0
    assert len(summary["companies"]) == 5
    assert all(set(row) == {"cik"} for row in summary["companies"].values())
    assert summary["terminal_control"]["total_return"] is None
    assert summary["terminal_control"]["cash_entitlement_usd_per_share"] == 190
    market = ROOT / "historical-market-validation-v1"
    for name in ("links.csv", "quotes.csv", "events.csv", "shares.csv", "validation.json"):
        assert not (market / name).exists()
    assert all((ROOT / relative).is_file() for relative in FILES.values())
