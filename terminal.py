"""Disclosure-to-Drift local, read-only Streamlit research terminal."""

import json
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from src.company_cards import questions
from src.terminal_data import (
    FEATURES,
    FILES,
    MODELS,
    artifact,
    company_rows,
    detail_for,
    formations,
    sensitivity,
)

PAGES = [
    "Research overview",
    "Company research",
    "Fundamental analysis",
    "Forecasting laboratory",
    "Valuation laboratory",
    "Empirical research",
    "Data integrity and provenance",
]
GREEN = "#24735c"
st.set_page_config(
    page_title="Disclosure to Drift | Research Terminal",
    layout="wide",
    initial_sidebar_state="auto",
)
st.html("""<style>
.stApp {font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif}
.stMainBlockContainer {max-width:1500px;padding-top:4.15rem}
h1,h2,h3 {letter-spacing:-.035em} h1{font-family:Georgia,serif;font-weight:500}
[data-testid="stSidebar"] .stRadio label{padding:.38rem .5rem;border-radius:.35rem}
[data-testid="stSidebar"] .stRadio label:has(input:checked){background:#365548}
[data-testid="stSidebar"] .stRadio label:hover{background:#29463e}
[data-testid="stSidebarUserContent"]{padding-top:.6rem}
.brand{font-family:Georgia,serif;font-size:1.8rem;line-height:1.15;margin-bottom:.45rem;color:#fff}
.terminal-label,.section-label{font:600 .71rem/1.5 -apple-system,sans-serif;text-transform:uppercase;letter-spacing:.12em}
.terminal-label{color:#b6d6c1}.section-label{color:#426456;margin-bottom:.15rem}
[data-testid="stMetric"]{background:#fff;border:1px solid #cfdad2;border-top:3px solid #5d8973;border-radius:5px;padding:.7rem 1rem}
[data-testid="stMetricValue"]{font-family:Georgia,serif;font-variant-numeric:tabular-nums}
.stApp a{color:#196b53} .decision{background:#e7efe3;border-left:4px solid #387459;padding:1.1rem 1.2rem;border-radius:3px}
.decision h3{margin:0 0 .4rem;padding:0;font-family:Georgia,serif;font-size:1.4rem}
@media(max-width:740px){.stMainBlockContainer{padding-left:1rem;padding-right:1rem}}
</style>""")


def label(s):
    st.html(f'<div class="section-label">{escape(s)}</div>')


def metrics(items):
    for col, (title, value) in zip(st.columns(len(items)), items, strict=True):
        col.metric(title, value)


def table(data):
    st.dataframe(pd.DataFrame(data), hide_index=True, width="stretch")


def fmt(value, unit="%"):
    if pd.isna(value):
        return "Unavailable"
    if unit == "%":
        return f"{value:.2%}"
    if unit == "pp":
        return f"{value * 100:+.2f} pp"
    if unit == "USD m":
        return f"{value / 1e6:,.2f}"
    return f"{value:,.2f}×"


def decision(title, body):
    st.html(
        f'<section class="decision"><h3>{escape(title)}</h3><p>{escape(body)}</p></section>'
    )


def source(*keys):
    st.caption("Source files · " + " · ".join(FILES[key] for key in keys))


def overview():
    st.write("Coverage and forecast evidence from six March filing cohorts.")
    panel = formations()
    scores = artifact("robust_scores")["evaluation"]["target_as_filed"]
    cov = pd.DataFrame(
        [
            {
                "Vintage": str(y),
                "Selected": s["selected"],
                "Complete labels": s["labels"],
                "Matched forecasts": s["matched"],
            }
            for y, s in scores.items()
            if y.isdigit()
        ]
    )
    metrics(
        [
            ("Frozen issuer-vintages", f"{len(panel):,}"),
            ("Distinct issuers", f"{panel.cik.nunique():,}"),
            ("Complete CFO outcomes", f"{cov['Complete labels'].sum()} / 900"),
            ("Verified March issuer caps", "0 / 5"),
        ]
    )
    left, right = st.columns([1.6, 1])
    with left:
        st.subheader("Forecast coverage by vintage")
        st.caption(
            "First-reported four-quarter outcomes and complete model comparisons. Each vintage starts with 150 issuers."
        )
        plot = cov.melt(
            "Vintage",
            ["Complete labels", "Matched forecasts"],
            var_name="Series",
            value_name="Issuer-vintages",
        )
        chart = (
            alt.Chart(plot)
            .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
            .encode(
                x=alt.X("Vintage:N", title=None, axis=alt.Axis(labelAngle=0)),
                xOffset="Series:N",
                y=alt.Y("Issuer-vintages:Q", scale=alt.Scale(domain=[0, 150])),
                color=alt.Color(
                    "Series:N",
                    scale=alt.Scale(range=[GREEN, "#9b784d"]),
                    legend=alt.Legend(orient="bottom", title=None),
                ),
                tooltip=["Vintage", "Series", "Issuer-vintages"],
            )
        )
        st.altair_chart(
            chart.properties(height=245),
            width="stretch",
            alt="Complete label counts by year: 72, 52, 56, 46, 86 and 62; matched counts below.",
        )
        with st.expander("Coverage table"):
            table(cov)
    with right:
        st.subheader("Benchmark decision")
        decision(
            "Retain CFO persistence",
            "On 42 matched 2019 issuers, mean absolute error was 18.79% of average anchor assets "
            "for prior CFO and 155.09% for the original growth-plus-CFO model.",
        )
        st.caption(
            "The frozen filename check contributed to unequal outcome coverage. In all, 57 of 80 small "
            "issuers and 5 of 68 large issuers had scaled outcomes. The 42 scored issuers "
            "comprised 37 small and five large firms."
        )
    st.subheader("Research record")
    table(
        [
            {"Milestone": a, "Verified evidence": b, "Open limitation": c}
            for a, b, c in [
                (
                    "Historical extraction",
                    "100 frozen 2017 filers; original accessions and bridges",
                    "Comparable subsequent earnings remain sparse",
                ),
                (
                    "Chronological forecasts",
                    "374 complete outcomes in 900 issuer-vintages",
                    "Growth challengers failed the advancement hurdle",
                ),
                (
                    "Company assessments",
                    "150 March 2019 assessments and five detailed cards",
                    "Characteristic denominators differ",
                ),
                (
                    "Market validation",
                    "$190 cash entitlement per eligible Red Hat share",
                    "Zero of five complete issuer capitalizations",
                ),
                (
                    "Conditional valuation",
                    "FCFF, reverse DCF and sensitivity routines tested",
                    "Historical FCFF bridge and observed EV unavailable",
                ),
            ]
        ]
    )

    source("cohorts", "original_scores", "robust_scores", "calibration", "validation")


def selector():
    panel = formations()
    col1, col2 = st.columns([1, 3])
    y = col1.selectbox(
        "March 31 formation",
        sorted(panel.vintage.unique(), reverse=True),
        key="vintage",
    )
    peer = panel[panel.vintage == y]
    titles = {r.cik: f"{r['name']} · {r.cik}" for _, r in peer.iterrows()}
    if y == 2019:
        for ticker, company in artifact("validation")["companies"].items():
            titles[company["cik"]] += f" · {ticker}"
    cik = col2.selectbox(
        "Search issuer name, CIK or documented ticker",
        list(titles),
        format_func=titles.get,
        key=f"issuer_{y}",
    )
    r, history = company_rows(cik, y)
    return r, history, peer


def filing(r):
    a = r.anchor_accession
    url = f"https://www.sec.gov/Archives/edgar/data/{int(r.cik)}/{a.replace('-', '')}/{a}-index.htm"
    st.subheader(r["name"])
    st.caption(
        f"CIK {r.cik}  ·  SIC {r.sic}  ·  fiscal year ended {r.period[:4]}-12-31  ·  original 10-K"
    )
    st.markdown(f"[{a}]({url})  ·  Usable {r.usable} (New York)")


def scenarios(r):
    if pd.isna(r.cash):
        st.caption(
            "Operating scenarios require a comparable CFO forecast and asset denominator."
        )
        return
    band = artifact("calibration")["calibration"]
    cases = [("Bear", band["q10"]), ("Base · persistence", 0), ("Bull", band["q90"])]
    table(
        [
            {
                "Operating scenario": name,
                "Four-quarter CFO · USD m": fmt(
                    (r.cash + shift) * r.average_assets_usd, "USD m"
                ),
            }
            for name, shift in cases
        ]
    )
    st.caption(
        f"Bear and bull apply pooled 10th and 90th percentile errors from {band['issuers']} earlier issuers with matured labels. Actual issuer coverage can differ."
    )


def company():
    r, _, _ = selector()
    filing(r)
    metrics(
        [
            ("Anchor CFO · USD m", fmt(r.anchor_cfo, "USD m")),
            ("Operating profitability", fmt(r.operating_profitability)),
            ("Revenue growth", fmt(r.revenue_growth)),
        ]
    )
    if r.vintage < 2019 and pd.isna(r.anchor_cfo):
        st.caption("Anchor dollar CFO cannot be recovered from the released scaled panel for this filing.")
    elif pd.notna(r.anchor_cfo) and pd.isna(r.cash):
        st.caption("Verified dollar CFO is available. The inputs for CFO / average assets are incomplete.")
    st.subheader("Financial quality and underwriting")
    table(
        [{"Characteristic": v, "Observation": fmt(r[k])} for k, v in FEATURES.items()]
    )
    card = detail_for("cards", r.cik) if r.vintage == 2019 else None
    if card:
        st.write(
            f"Total liabilities / closing assets: **{fmt(card['liabilities_to_assets'])}**. CFO less earnings / average assets: **{fmt(card['earnings_cash_gap'])}**."
        )
        for q in questions(card):
            st.markdown(f"- {q}")
        with st.expander("Reporting flags and missing measurements"):
            st.write(" · ".join(card["flags"]))
            table([{"Field": k, "Reason": v} for k, v in card["reasons"].items()])
    else:
        st.write(
            "Which cash flows recur after changes in collections and supplier payment timing? Do operating cash flow and earnings cover the same reporting entities?"
        )
    if r.vintage == 2019:
        diag = artifact("diagnostic").set_index("cik").loc[r.cik]
        if not card:
            st.write(
                f"Comparable net debt (USD m): **{fmt(diag.net_debt, 'USD m')}**. Verified cash balance (USD m): **{fmt(diag.cash, 'USD m')}**."
            )
            with st.expander("Measurement evidence"):
                table(
                    [
                        {
                            "Measure": "Capital spending",
                            "Assessment": diag.capex_reason,
                        },
                        {
                            "Measure": "CFO / earnings (V1)",
                            "Assessment": diag.conversion_reason,
                        },
                        {"Measure": "Annual sales", "Assessment": diag.sales_reason},
                    ]
                )
        st.subheader("Operating scenarios")
        scenarios(r)
    else:
        st.caption(
            "This vintage has anchor features in the frozen forecast panel. Detailed balance-sheet, operating-scenario and missing-reason exports are available for March 2019."
        )
    source("forecast", "corrected", "robust_scores")
    if r.vintage == 2019:
        source("cards", "diagnostic", "calibration")


def fundamental():
    r, history, peers = selector()
    filing(r)
    if r.vintage == 2019:
        diag = artifact("diagnostic").set_index("cik").loc[r.cik]
        v = artifact("valuations").set_index("cik").loc[r.cik]
        table(
            [
                {"Fiscal 2018 measure": name, "Value": fmt(value, unit), "Unit": unit}
                for name, value, unit in [
                    ("Gross PP&E spending", diag.capex, "USD m"),
                    (
                        "PP&E-based free cash flow",
                        diag.verified_cfo_usd - diag.capex,
                        "USD m",
                    ),
                    ("Capital intensity", v.capital_intensity, "%"),
                    ("CFO / consolidated earnings (V1)", v.cash_conversion, "×"),
                    ("Net debt", v.net_debt_usd, "USD m"),
                    ("Debt / closing assets", v.debt_to_assets, "%"),
                    ("Two-year revenue CAGR", v.revenue_cagr_2y, "%"),
                    ("Operating margin change (two years)", v.margin_change_2y, "pp"),
                ]
            ]
        )
        st.caption(
            "PP&E-based free cash flow deducts comparable gross PP&E spending from CFO. Additional reinvestment and financing claims can remain."
        )
    st.subheader("Financial trajectory")
    detail = detail_for("detail", r.cik) if r.vintage == 2019 else None
    if detail:
        f = detail["financials"]
        evidence = f["evidence"]
        c = detail_for("cards", r.cik)
        table(
            pd.DataFrame(
                {
                    "Fiscal year-end": evidence["fiscal_ends"],
                    "CFO · USD m": [fmt(x, "USD m") for x in c["cfo_history_usd"]],
                    "Revenue · USD m": [
                        fmt(x, "USD m")
                        for x in (evidence["revenue_history_usd"] or [None] * 3)
                    ],
                    "Operating margin": [fmt(x) for x in f["operating_margins"]],
                }
            )
        )
    else:
        table(
            [
                {
                    "Formation": int(h.vintage),
                    "CFO · USD m": fmt(h.anchor_cfo, "USD m"),
                    "Revenue growth": fmt(h.revenue_growth),
                    "Operating profitability": fmt(h.operating_profitability),
                }
                for h in history.itertuples()
            ]
        )
        st.caption(
            "Only earlier frozen memberships and the selected anchor appear. A single row gives no time trend."
        )
        if history.loc[history.vintage < 2019, "anchor_cfo"].isna().any():
            st.caption("For earlier rows with unavailable dollar CFO, the released scaled panel cannot recover the amount.")
    st.subheader("Contemporaneous peer distribution")
    feature = st.selectbox("Characteristic", list(FEATURES), format_func=FEATURES.get)
    obs = peers[feature].dropna()
    rank = peers[feature].rank(pct=True).loc[r.name]
    metrics(
        [
            ("Issuer", fmt(r[feature])),
            ("Ascending percentile", fmt(rank)),
            ("Comparable peers", f"{len(obs)} / {len(peers)}"),
        ]
    )
    if not obs.empty:
        distribution = obs.mul(100).rename("Characteristic (%)").to_frame()
        chart = (
            alt.Chart(distribution)
            .mark_bar(color=GREEN)
            .encode(
                x=alt.X("Characteristic (%):Q", bin=alt.Bin(maxbins=25)),
                y=alt.Y("count():Q", title="Issuers"),
                tooltip=["count()"],
            )
        )
        if pd.notna(r[feature]):
            marker = (
                alt.Chart(pd.DataFrame({"issuer": [100 * r[feature]]}))
                .mark_rule(color="#7b4024", strokeDash=[4, 3], strokeWidth=2)
                .encode(x="issuer:Q")
            )
            chart = chart + marker
        st.altair_chart(
            chart.properties(height=175),
            width="stretch",
            alt="Peer distribution with dashed issuer marker when the observation is available. Summary quantiles follow.",
        )
        qt = obs.quantile([0, 0.25, 0.5, 0.75, 1])
        table(
            [
                {"Statistic": k, "Characteristic value": fmt(v)}
                for k, v in zip(
                    [
                        "Minimum",
                        "25th percentile",
                        "Median",
                        "75th percentile",
                        "Maximum",
                    ],
                    qt,
                    strict=True,
                )
            ]
        )
    st.caption(
        "Same-vintage filing peers, including the selected issuer. Ties share their average rank. Missing or incomparable values stay outside the measured denominator."
    )
    st.caption("Growth follows the frozen revenue-tag precedence. Competing tags can describe different sales scopes.")
    source("forecast", "corrected", "robust_scores")
    if r.vintage == 2019:
        source("diagnostic", "valuations", "detail", "cards")


def forecasting():
    version = st.radio(
        "Study", ["V1 · frozen comparison", "V2 · robustness"], horizontal=True
    )
    time = st.selectbox("Evaluation window", ["2019", "2014–2018 development"])
    dev = time != "2019"
    if version.startswith("V1"):
        scores = artifact("original_scores")["development" if dev else "validation"][
            "common_models"
        ]
        frame = artifact("forecast")
        target = "target"
    else:
        scores = artifact("robust_scores")["evaluation"]["target_as_filed"][
            "development" if dev else "exploratory_2019"
        ]["models"]
        frame = artifact("corrected")
        target = "target_as_filed"
    st.subheader("Matched forecast errors")
    if not dev:
        st.caption(
            "The 2019 comparison covers 37 small and five large issuers. A frozen filename "
            "check contributed to the coverage disparity. Losses for the other 108 issuers are unknown."
        )
    if dev and version.startswith("V1"):
        st.caption(
            "This table uses the ridge-common sample of 89 rows from 86 issuers. "
            "The paper’s primary growth-plus-CFO comparison uses 128 rows from 123 issuers. "
            "The all-model intersection excludes 39 paired 2016 rows because ridge required "
            "60 complete training rows and only 49 were available."
        )
    st.caption(
        (
            "Chronological development."
            if dev
            else "Frozen 2019 validation."
            if version.startswith("V1")
            else "Exploratory reuse of the examined 2019 validation cohort."
        )
        + " MAE and RMSE are percentages of average anchor assets. Positive gain means lower MAE than persistence."
    )
    table(
        [
            {
                "Forecast": MODELS.get(k, k.replace("_cash", " · CFO only")),
                "N": s["n"],
                "MAE": fmt(s.get("mae")),
                "RMSE": fmt(s.get("rmse")),
                "Spearman": s.get("rho"),
                "R² vs median": s.get("r2_vs_median"),
                "MAE gain (pp)": 100 * s["mae_gain"]
                if s.get("mae_gain") is not None
                else None,
            }
            for k, s in scores.items()
        ]
    )
    model = st.selectbox(
        "Inspect forecast errors", list(scores), format_func=lambda k: MODELS.get(k, k)
    )
    window = frame[frame.vintage.lt(2019) if dev else frame.vintage.eq(2019)]
    common = window.dropna(subset=[target, *scores])
    if len(common) != scores[model]["n"]:
        st.warning(
            "The common panel differs from the stored score denominator. Distribution withheld."
        )
    else:
        errors = (
            (100 * (common[model] - common[target]))
            .rename("Forecast error (pp)")
            .to_frame()
        )
        ch = (
            alt.Chart(errors)
            .mark_bar(color=GREEN)
            .encode(
                x=alt.X("Forecast error (pp):Q", bin=alt.Bin(maxbins=20)),
                y=alt.Y("count():Q", title="Issuer-vintages"),
                tooltip=["count()"],
            )
        )
        st.altair_chart(
            ch.properties(height=210),
            width="stretch",
            alt="Distribution of signed forecast minus realized CFO, in percentage points of anchor assets.",
        )
        st.caption(
            f"{len(common)} matched observations · median signed error {errors.iloc[:, 0].median():+.2f} pp · no trimming of evaluation targets."
        )
    st.subheader("Influence and decision")
    st.write(
        "Three rows accounted for 99.74% of squared V1 training targets. Original filings verified a display-unit error at RMG Networks and genuine extremes at OLB and Merilus. After correction their combined share was 94.04%."
    )
    decision(
        "Keep prior CFO as the benchmark",
        "The primary median regression raised 2019 MAE by 2.40 percentage points. V2 required a 0.50-point reduction and a positive lower confidence bound in both development and exploratory 2019.",
    )
    st.caption(
        "Issuer-specific bear, base and bull operating scenarios are under Company research."
    )
    source("robust_scores", "corrected")
    if version.startswith("V1"):
        source("original_scores", "forecast")


def valuation():
    r, _, _ = selector()
    filing(r)
    st.subheader("Historical valuation")
    if r.vintage == 2019:
        v = artifact("valuations").set_index("cik").loc[r.cik]
        metrics(
            [
                ("CFO yield", fmt(v.cfo_yield)),
                ("PP&E-based FCF yield", fmt(v.fcf_yield)),
                ("Earnings yield", fmt(v.earnings_yield)),
            ]
        )
        detail = detail_for("detail", r.cik)
        table(
            [
                {"Enterprise multiple": name, "Result": fmt(v[key], "×")}
                for key, name in [
                    ("ev_ebit", "EV / EBIT"),
                    ("ev_sales", "EV / sales"),
                    ("ev_ebitda", "EV / EBITDA"),
                ]
            ]
        )
        st.caption(
            detail["dcf"]["reason"]
            if detail and detail["dcf"].get("reason")
            else "The release lacks a verified enterprise-to-FCFF bridge and dated assumptions."
        )
    st.write(
        "The frozen releases provide no eligible issuer-wide equity capitalization for this selection. Historical DCF scenarios and market-implied growth are unavailable."
    )
    if r.vintage == 2019:
        source("valuations", "detail")
    st.divider()
    label("Analyst assumptions · hypothetical")
    st.subheader("Enterprise cash-flow sensitivity")
    st.caption(
        "Enter an assumed positive annual free cash flow to the firm (FCFF). This calculator is independent of the selected issuer. CFO and PP&E-based FCF are never substituted for FCFF."
    )
    c1, c2 = st.columns(2)
    cash = c1.number_input(
        "Assumed annual FCFF · USD millions",
        min_value=0.0,
        max_value=1e9,
        value=None,
        key="scenario_fcff",
    )
    ev = c2.number_input(
        "Assumed enterprise value · USD millions (optional)",
        min_value=0.0,
        max_value=1e12,
        value=None,
        key="scenario_ev",
    )
    c1, c2, c3 = st.columns(3)
    growth = (
        c1.number_input(
            "Five-year growth (%)", min_value=-75.0, max_value=100.0, value=3.0
        )
        / 100
    )
    rate = c2.number_input("WACC (%)", min_value=0.1, max_value=50.0, value=9.0) / 100
    terminal = (
        c3.number_input(
            "Terminal growth (%)", min_value=-20.0, max_value=20.0, value=2.0
        )
        / 100
    )
    if cash is None:
        st.info("Enter assumed FCFF to calculate hypothetical enterprise values.")
    elif cash <= 0 or rate <= terminal:
        st.warning(
            "The growing perpetuity needs positive FCFF and WACC above terminal growth."
        )
    else:
        base, grid, implied = sensitivity(cash, growth, rate, terminal, ev)
        metrics(
            [
                ("Hypothetical enterprise value · USD m", f"{base:,.2f}"),
                ("Growth implied by assumed EV", fmt(implied)),
            ]
        )
        st.caption(
            "Inversion requires a positive assumed EV with a solution between −75% and +100% growth. Grid cells without a valid perpetuity are unavailable."
        )
        grid = grid.pivot(index="WACC", columns="Terminal growth", values="EV · USD m")
        grid.index = 100 * grid.index
        st.dataframe(
            grid.rename(columns="{:.2%}".format),
            column_config={"_index": st.column_config.NumberColumn("WACC", format="%.2f%%")},
            width="stretch",
        )
        st.caption(
            "Sensitivity in USD millions. Rows vary WACC by ±1 point and columns vary terminal growth by ±0.5 point. These assumptions live only in this session."
        )


def empirical():
    st.subheader("Experiment and evaluation clock")
    st.write(
        "Does annual asset and revenue growth improve a four-quarter operating cash-flow forecast beyond prior CFO? Six cohorts were frozen using contemporaneous Q1 10-K metadata, with separate hash ordering each year. The previously examined 100-issuer 2017 pilot is flagged in development."
    )
    st.write(
        "At each March 31 forecast, only earlier vintages with four already disclosed fiscal quarters could train a model. The first two vintages supplied no matched model evaluations. Issuer-cluster intervals use 2,000 resamples."
    )
    st.subheader("March 2019 market evidence")
    m = artifact("validation")
    st.write(
        f"Complete formation-time issuer capitalizations: {m['issuer_caps']} of five."
    )
    st.info("Public edition · Individual price records, holdings intervals and the security crosswalk are withheld. Historical valuations remain unavailable.")
    ctl = m["terminal_control"]
    st.subheader("Red Hat terminal-payoff control")
    st.write(
        f"One eligible share became a USD {ctl['cash_entitlement_usd_per_share']:.2f} cash claim on {ctl['effective']}. The issuer, acquirer and exchange agree. The opening price and independent total return remain missing. This control sits outside the March sample."
    )
    for name, url in zip(
        ["IBM closing filing", "Red Hat closing filing", "NYSE notice"],
        ctl["sources"],
        strict=True,
    ):
        st.markdown(f"[{name}]({url})")
    st.subheader("Selection limits")
    st.write(
        "In 268 of 273 direct 2019 period rejections, the form, fiscal year, fiscal period, "
        "year-end and single-registrant checks passed but the filename check failed. The June "
        "2019 Inline XBRL phase-in for large accelerated U.S. GAAP filers may explain part "
        "of the disparity. Its causal contribution is unknown. A review found candidate CFO "
        "totals for 64 issuers missing a frozen outcome. Each requires separate accounting "
        "adjudication before inclusion in a new version of the study."
    )
    st.download_button(
        "Download research manuscript",
        artifact("paper"),
        "disclosure-to-drift-manuscript.md",
        "text/markdown",
    )
    source("validation", "original_scores", "cohorts")


def integrity():
    label("Evidence register")
    st.subheader("Financial coverage diagnosis")
    cov = artifact("validation")["fundamental_coverage"]["coverage"]
    table(
        [
            {"Measurement": name, "Available": cov[key], "Denominator": 150}
            for name, key in [
                ("Net debt", "net_debt"),
                ("CFO / earnings · original", "conversion_v1"),
                ("CFO / earnings · validation overlay", "conversion_overlay"),
                ("Gross capital intensity", "capital_intensity"),
            ]
        ]
    )
    st.write(
        "SEACOR’s signed annual CFO bridge recovered one conversion ratio. Parent-attributable earnings, incomplete debt maturities and separately reported productive outlays remain material comparability constraints."
    )
    with st.expander("Public source receipts and SHA-256", expanded=False):
        table([{"Source": k, **v} for k, v in artifact("receipts").items()])
        st.download_button(
            "Download public source receipts",
            json.dumps(artifact("receipts"), indent=2),
            "source-receipts.json",
            "application/json",
        )
    with st.expander("SEC filing archives and EDGAR index receipts"):
        table(
            [
                {"Release": quarter, "Table": kind, **receipt}
                for quarter, group in artifact("filing_receipts").items()
                for kind, receipt in group.items()
            ]
        )
        st.caption(
            "Original accession availability sets the formation clock. The later archive retrieval date identifies the pinned source edition."
        )
    st.subheader("Reproducing the results")
    st.code("python research/publication-v1/verify_claims.py", language="bash")
    st.write(
        "The verifier reconstructs four standalone CFO quarters for each of the three influential "
        "cases from released operands. It checks full and CFO-only V2 coefficients against the "
        "training feature basis, loss objective and published predictions, allowing equivalent optima."
    )
    st.download_button(
        "Download provider acquisition checklist",
        artifact("procurement"),
        "procurement.md",
        "text/markdown",
    )

    source("validation", "receipts", "filing_receipts")


with st.sidebar:
    st.html(
        '<div class="brand">Disclosure to Drift</div><div class="terminal-label">Research terminal</div>'
    )
    st.divider()
    page = st.radio(
        "Research workspace", PAGES, key="page", label_visibility="collapsed"
    )
    st.divider()
    st.caption("Frozen SEC panel  ·  2014–2019")
    st.caption("Public edition  ·  Financial research")
st.title(page)
render = dict(
    zip(
        PAGES,
        [overview, company, fundamental, forecasting, valuation, empirical, integrity],
        strict=True,
    )
)
render[page]()
