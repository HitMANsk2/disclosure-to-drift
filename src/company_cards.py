"""Render company research cards and a machine-readable sample from one formation."""

import csv
import json
from pathlib import Path

from src.company_assessment import DEST, RANK, build
from src.company_market import private_output

LABELS = {
    "capex_usd": "Gross PP&E purchases",
    "common_income_usd": "Earnings available to common shareholders",
    "market_cap_usd": "Common-equity market capitalization",
    "cash": "Operating CFO / average assets",
    "operating_profitability": "Operating income / average assets",
    "revenue_growth": "Revenue growth",
    "asset_growth": "Asset growth",
    "earnings_cash_gap": "(CFO − consolidated net income) / average assets",
    "trade_wc_accruals": "Trade working-capital accruals / average assets",
    "liabilities_to_assets": "Total liabilities / closing assets",
    "cash_stability": "Three-year CFO standard deviation / anchor average assets",
    "cfo_yield": "Operating CFO yield",
    "fcf_yield": "PP&E-based free cash flow yield",
    "earnings_yield": "Common earnings yield",
    "ev_ebit": "EV / EBIT",
}


def money(value):
    return (
        "unavailable" if value is None else f"${value / 1e6:,.3f}m".replace("$-", "−$")
    )


def questions(r):
    items = []
    if r["cash"] is None:
        items.append(
            "Which annual cash-flow lines and reporting entities can establish a comparable consolidated total?"
        )
    elif r["cash"] < 0:
        items.append(
            f"With {money(-r['expected_cfo_usd'])} of annual operating cash use, what funds the next four quarters if collections or financing slip?"
        )
    else:
        items.append(
            f"How much of the {money(r['expected_cfo_usd'])} operating inflow recurs after normalizing collections, inventory and supplier payment timing?"
        )
    if r["trade_wc_accruals"] is not None:
        items.append(
            f"What drove the {r['trade_wc_accruals']:.1%} of assets in net trade working-capital changes, and could those changes reverse?"
        )
    elif r["earnings_cash_gap"] is not None:
        items.append(
            f"Which sustainable cash items and timing differences explain the {r['earnings_cash_gap']:.1%} of assets gap between CFO and earnings?"
        )
    else:
        items.append(
            "Which parent and noncontrolling interests must be reconciled before comparing earnings with cash generation?"
        )
    if r["capex_usd"] is None:
        items.append(
            "What gross PP&E and capitalized intangible outlays are needed to maintain operations?"
        )
    else:
        items.append(
            f"How much of the {money(r['capex_usd'])} in PP&E purchases is maintenance, and what reinvestment falls outside that line?"
        )
    sector_question = {
        "80": "How sensitive are cash collections to payer mix, reimbursement timing and settlement of prior claims?",
        "28": "Which development, manufacturing or commercial commitments can be deferred if cash use exceeds the base case?",
        "50": "Which inventory and customer-payment commitments could absorb this year's cash release?",
        "36": "What cash investment in tooling, patents or licenses is required before incremental product sales generate cash?",
    }.get(r["sic"][:2])
    if sector_question:
        items.append(sector_question)
    return items


def card(r):
    lines = [
        f"## {r['issuer']}",
        "",
        f"CIK {r['cik']} · SIC {r['sic']} · fiscal year ended {r['fiscal_end']} · filing usable {r['usable'][:10]}. [Original 10-K {r['accession']}]({r['filing_url']})",
        "",
        (
            f"**Expected four-quarter operating CFO** {money(r['expected_cfo_usd'])}. "
            f"Bear {money(r['bear_cfo_usd'])} · base {money(r['expected_cfo_usd'])} · bull {money(r['bull_cfo_usd'])}."
        ),
        "",
        f"**Annual PP&E-based free cash flow** {money(r['ppe_fcf_usd'])}. Gross PP&E outlay {money(r['capex_usd'])}.",
        "",
        f"Annual CFO observations, oldest to newest: {', '.join(money(x) for x in r['cfo_history_usd'])}.",
        "",
        "| Characteristic | Value | Percentile | Measured peers incl. issuer |",
        "| --- | ---: | ---: | ---: |",
    ]
    for k in RANK:
        value = r[k]
        rank = r["ranks"][k]
        value = (
            "—"
            if value is None
            else (f"{value:.2f}×" if k == "ev_ebit" else f"{value:.2%}")
        )
        pct = "—" if rank["percentile"] is None else f"{rank['percentile']:.1%}"
        lines.append(f"| {LABELS[k]} | {value} | {pct} | {rank['observed']} |")
    lines.extend(
        [
            "",
            "**Risk flags** " + (", ".join(r["flags"]) or "No rule triggered") + ".",
            "",
            "**Evidence gaps**",
            "",
        ]
    )
    for k in (
        "cash",
        "operating_profitability",
        "asset_growth",
        "revenue_growth",
        "earnings_cash_gap",
        "trade_wc_accruals",
        "liabilities_to_assets",
        "cash_stability",
        "capex_usd",
        "common_income_usd",
        "market_cap_usd",
        "ev_ebit",
    ):
        if k in r["reasons"]:
            lines.append(f"- {LABELS.get(k, k.replace('_', ' '))} — {r['reasons'][k]}.")
    shares = r["share_candidates"]
    lines.extend(
        [
            "",
            (
                f"The anchor contains {len(shares)} qualifying undimensioned share-count observations. "
                f"Verified total common-equity capitalization: {money(r['market_cap_usd'])}."
            ),
        ]
    )
    if not r["scenario_equity_usd"]:
        lines.append(
            f"Peer-multiple valuation is unavailable. There are {r['scenario_peer_count']} qualifying priced peers; positive common earnings are also required."
        )
    else:
        lines.append(
            "Peer-implied total equity values: "
            + ", ".join(f"{k} {money(v)}" for k, v in r["scenario_equity_usd"].items())
            + "."
        )
    lines.extend(
        ["", "**Underwriting questions**", "", *[f"- {q}" for q in questions(r)], ""]
    )
    return "\n".join(lines)


def run(year: int = 2019, market: Path | None = None, out: Path | None = None) -> dict:
    """Write five deterministically selected cards, structured evidence, CSV and coverage."""
    if market:
        if out is None:
            raise ValueError("use --out for optional market inputs")
        out = private_output(
            out, ("assessments.json", "coverage.json", "assessments.csv", "cards.md")
        )
    rows, meta = build(year, market)
    sample = rows[:5]
    dest = out or DEST / str(year)
    dest.mkdir(parents=True, exist_ok=True)
    for filename, obj in [("assessments.json", sample), ("coverage.json", meta)]:
        (dest / filename).write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    flat = []
    for item in sample:
        row = {
            k: v
            for k, v in item.items()
            if k
            not in (
                "ranks",
                "reasons",
                "flags",
                "share_candidates",
                "cfo_history_usd",
                "scenario_equity_usd",
                "market_evidence",
            )
        }
        for k in RANK:
            row[k + "_percentile"] = item["ranks"][k]["percentile"]
            row[k + "_observed"] = item["ranks"][k]["observed"]
        row["flags"] = " | ".join(item["flags"])
        row["missing_reasons"] = json.dumps(item["reasons"], sort_keys=True)
        flat.append(row)
    with (dest / "assessments.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, flat[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(flat)
    band = meta["calibration"]
    desc = (
        f"Bear and bull add the historical 10th and 90th percentile signed persistence errors "
        f"({band['q10']:.2%}, {band['q90']:.2%} of anchor average assets). "
        f"The calibration has {band['issuers']} distinct issuers with matured outcomes."
        if band["q10"] is not None
        else "Insufficient matured issuer errors to estimate bear and bull cases."
    )
    header = (
        f"# Company research cards · {meta['formation']}\n\n"
        f"First five in the frozen {year} cohort order. Each percentile uses the available values among all {len(rows)} formation peers. "
        "Higher percentiles mean larger numerical values. The base case repeats the anchor's annual consolidated CFO. "
        f"{desc} These are operating sensitivities, with no assumed equity discount rate or terminal value. A dash denotes an unavailable observation.\n\n"
    )
    (dest / "cards.md").write_text(header + "\n".join(card(r) for r in sample))
    return meta
