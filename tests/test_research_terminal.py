"""Interface regression checks using the committed public evidence and Streamlit AppTest."""

import hashlib
import json
import os
import subprocess
import sys

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.terminal_data import FILES, ROOT, artifact, company_rows, formations

APP = ROOT.parent / "terminal.py"


def screen(name):
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    app.sidebar.radio[0].set_value(name).run()
    assert not app.exception
    return app


def fingerprint():
    return {
        name: hashlib.sha256((ROOT / name).read_bytes()).digest()
        for name in FILES.values()
    }


def test_navigate_all_pages_without_holdout_or_writes():
    # Run with a fresh module cache; the audit hook is local to this child process.
    probe = """
import os, sys
from pathlib import Path
from streamlit.testing.v1 import AppTest
root = Path.cwd()
observed = set()
violations = []
allowed = {(root/'research'/n).resolve() for n in sys.argv[1:]}
def check(event,args):
    if event != 'open' or not isinstance(args[0], (str,bytes)): return
    p=Path(os.fsdecode(args[0])).resolve()
    if p.is_relative_to(root/'research') or p.is_relative_to(root/'data'):
        observed.add(p)
        if p not in allowed or args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            violations.append(str(p))
            raise PermissionError('restricted research path')
sys.addaudithook(check)
t=AppTest.from_file('terminal.py',default_timeout=20).run()
pages=t.sidebar.radio[0].options
assert len(pages)==7
for page in pages:
    t.sidebar.radio[0].set_value(page).run()
    assert not t.exception, list(t.exception)
    assert t.title[0].value == page
assert observed and not violations, violations
"""
    subprocess.run(
        [sys.executable, "-c", probe, *FILES.values()],
        cwd=APP.parent,
        check=True,
        env={**os.environ, "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false"},
    )


def test_company_clock_and_browsing_sparse_vintage():
    panel = formations()
    assert len(panel) == 900 and panel.cik.nunique() == 786
    assert not {"target", "forward_cfo_usd", "label_usable"} & set(panel)
    r = panel[panel.vintage == 2014].iloc[0]
    _, hist = company_rows(r.cik, 2014)
    assert hist.vintage.max() == 2014
    t = screen("Company research")
    assert (
        "0000352915" in t.subheader[0].value
        or "UNIVERSAL HEALTH" in t.subheader[0].value
    )
    t.selectbox(key="vintage").set_value(2014).run()
    assert len(t.selectbox(key="issuer_2014").options) == 150
    assert not t.exception and any("March 2019" in item.value for item in t.caption)
    with pytest.raises(KeyError):
        artifact("../raw/holdout")


def test_reused_validation_and_measured_error_denominator():
    t = screen("Forecasting laboratory")
    t.main.radio[0].set_value("V2 · robustness").run()
    assert any("Exploratory reuse" in c.value for c in t.caption)
    assert set(t.dataframe[0].value["N"]) == {42}
    assert not t.warning
    t.selectbox[0].set_value("2014–2018 development").run()
    assert set(t.dataframe[0].value["N"]) == {128}


def test_session_assumptions_and_historical_missingness():
    before = fingerprint()
    t = screen("Valuation laboratory")
    assert all(m.value == "Unavailable" for m in t.metric)
    assert t.number_input(key="scenario_fcff").value is None
    t.number_input(key="scenario_fcff").set_value(10.0).run()
    t.number_input(key="scenario_ev").set_value(150.0).run()
    assert not t.exception
    assert [m.value for m in t.metric[:3]] == ["Unavailable"] * 3
    ev = float(t.metric[3].value.replace(",", ""))
    expected = (
        sum(10 * 1.03**n / 1.09**n for n in range(1, 6))
        + 10 * 1.03**5 * 1.02 / (0.09 - 0.02) / 1.09**5
    )
    assert ev == pytest.approx(expected, abs=0.005)
    implied = float(t.metric[4].value.rstrip("%")) / 100
    values = [10 * (1 + implied) ** n / 1.09**n for n in range(1, 6)]
    assert sum(values) + values[-1] * 1.02 / (0.09 - 0.02) == pytest.approx(
        150, abs=0.05
    )
    next(w for w in t.number_input if w.label == "WACC (%)").set_value(1.0).run()
    assert "WACC above terminal growth" in t.warning[0].value
    assert not screen("Valuation laboratory").number_input(key="scenario_fcff").value
    assert fingerprint() == before


def test_unmeasured_company_stays_in_peer_denominator():
    a = artifact("diagnostic")
    cik = a.loc[a["verified_cfo_usd"].isna(), "cik"].iloc[0]
    t = screen("Fundamental analysis")
    t.selectbox(key="issuer_2019").set_value(cik).run()
    assert not t.exception
    assert [m.value for m in t.metric] == ["Unavailable", "Unavailable", "139 / 150"]
    t.sidebar.radio[0].set_value("Company research").run()
    assert not t.exception
    assert t.metric[0].value == "Unavailable"


def test_development_comparison_names_both_pairing_rules():
    app = screen("Forecasting laboratory")
    app.selectbox[0].set_value("2014–2018 development").run()
    note = " ".join(c.value for c in app.caption)
    rows = artifact("forecast").query("vintage < 2019")
    primary = rows.dropna(subset=["target", "growth_cfo", "persistence", "median"])
    shared = primary.dropna(
        subset=artifact("original_scores")["development"]["common_models"]
    )
    assert (len(primary), primary.cik.nunique(), len(shared), shared.cik.nunique()) == (
        128,
        123,
        89,
        86,
    )
    assert set(primary.loc[primary.index.difference(shared.index), "vintage"]) == {2016}
    for phrase in (
        "89 rows from 86 issuers",
        "128 rows from 123 issuers",
        "39 paired 2016 rows",
    ):
        assert phrase in note
    assert set(app.dataframe[0].value["N"]) == {89}


def test_dollar_cfo_with_and_without_released_operands():
    app = screen("Company research")
    app.selectbox(key="vintage").set_value(2017).run()
    app.selectbox(key="issuer_2017").set_value("0000814676").run()
    assert app.metric[0].value == "Unavailable"
    assert any(
        "cannot be recovered from the released scaled panel" in c.value
        for c in app.caption
    )
    row, _ = company_rows("0001086303", 2019)
    assert row.anchor_cfo == -265263 and pd.isna(row.cash)
    app.selectbox(key="vintage").set_value(2019).run()
    app.selectbox(key="issuer_2019").set_value(row.cik).run()
    assert app.metric[0].value != "Unavailable"
    assert any("Verified dollar CFO is available" in c.value for c in app.caption)


def test_dcf_grid_sorts_numeric_rates_before_formatting():
    from src.terminal_data import sensitivity

    base, grid, _ = sensitivity(10, 0.03, 0.0204, 0.0203, None)
    assert pd.api.types.is_float_dtype(grid["WACC"])
    assert pd.api.types.is_float_dtype(grid["Terminal growth"])
    center = grid[(grid["WACC"] == 0.0204) & (grid["Terminal growth"] == 0.0203)]
    assert base == pytest.approx(106972.120942) and center.iloc[0]["EV · USD m"] == base
    app = screen("Valuation laboratory")
    app.number_input(key="scenario_fcff").set_value(10.0).run()
    assert list(app.dataframe[-1].value.index) == pytest.approx([8.0, 9.0, 10.0])
    config = json.loads(app.dataframe[-1].proto.columns)
    assert config["_index"]["type_config"]["format"] == "%.2f%%"
    for label, value in (("WACC (%)", 2.04), ("Terminal growth (%)", 2.03)):
        next(w for w in app.number_input if w.label == label).set_value(value).run()
    assert app.dataframe[-1].value.loc[2.04, "2.03%"] == pytest.approx(base)
