"""Historical underwriting measures and conditional enterprise cash-flow valuation."""

import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from scipy.optimize import brentq

from src.cfo_panel import OUT, selected_rows
from src.cfo_vintages import RAW, ROOT, STUDY
from src.company_assessment import build
from src.company_cards import card, money
from src.company_market import private_output
from src.issuer_prediction import REVENUE
from src.market_import import latest, load_market, number
from src.sec_client import cutoff, timestamp

DEST = ROOT / "research/company-valuation-v1"
CASH = "CashAndCashEquivalentsAtCarryingValue"
DEBT = "DebtAndCapitalLeaseObligations"
CURRENT = "DebtCurrent"
LONG = "LongTermDebtNoncurrent"


def funding_facts(archive, ids):
    eligible = set()
    for r in selected_rows(archive, "pre", ids):
        if (
            r["stmt"] == "BS"
            and r["inpth"] == "0"
            and r["tag"] in {CASH, DEBT, CURRENT, LONG}
        ):
            eligible.add((r["adsh"], r["tag"], r["version"]))
    cells = defaultdict(lambda: defaultdict(set))
    for r in selected_rows(archive, "num", ids):
        if (
            (r["adsh"], r["tag"], r["version"]) in eligible
            and r["version"].startswith("us-gaap/")
            and r["uom"] == "USD"
            and r["qtrs"] == "0"
            and not r["coreg"]
            and not r["segments"]
            and r["value"]
        ):
            cells[r["adsh"]][r["tag"], r["ddate"]].add(float(r["value"]))
    return cells


def single(values):
    return (
        next(iter(values))
        if len(values) == 1 and math.isfinite(next(iter(values)))
        else None
    )


def filing_measures(row: dict, anchor: dict, cells: dict) -> dict:
    """Measure within-filing sales/margins and independently observable balance-sheet amounts."""
    year = int(row["fiscal_end"][:4])
    end = f"{year}1231"
    amounts = defaultdict(set)
    for c in anchor["facts"]:
        if (
            c["qtrs"] == "4"
            and c["uom"] == "USD"
            and c["end"].endswith("-12-31")
            and c["start"] == c["end"][:4] + "-01-01"
        ):
            amounts[c["tag"], int(c["end"][:4])].add(c["value"])

    def sales(span):
        # Use the same tag throughout the comparison and reject conflicting totals.
        series = {tuple(single(amounts[tag, y]) for y in span) for tag in REVENUE}
        good = {s for s in series if all(v is not None and v > 0 for v in s)}
        return next(iter(good)) if len(good) == 1 else None

    years = list(range(year - 2, year + 1))
    history = sales(years)
    current = sales([year])
    op = [single(amounts["OperatingIncomeLoss", y]) for y in years]
    margins = (
        [v / rev if v is not None else None for v, rev in zip(op, history, strict=True)]
        if history
        else [None] * 3
    )
    verified_units = "original filing display-unit correction" not in row["flags"]

    def balance(tag):
        v = single(cells.get((tag, end), set()))
        return v if verified_units and v is not None and v >= 0 else None

    cash, debt, cur, long = map(balance, (CASH, DEBT, CURRENT, LONG))
    summed = cur + long if cur is not None and long is not None else None
    if debt is None and not cells.get((DEBT, end)):
        debt = summed
    elif summed is not None and debt != summed:
        debt = None
    avg = row["average_assets_usd"]
    cfo = row["operating_cfo_usd"]
    ni = anchor["features"]["net_income_usd"]["value"]
    return {
        "cash_usd": cash,
        "debt_usd": debt,
        "net_debt_usd": debt - cash if debt is not None and cash is not None else None,
        "debt_to_assets": debt / row["closing_assets_usd"]
        if debt is not None and row["closing_assets_usd"]
        else None,
        "cash_conversion": anchor["features"]["cash_conversion"]["value"],
        "cash_conversion_reason": anchor["features"]["cash_conversion"].get("reason"),
        "capital_intensity": row["capex_usd"] / current[0]
        if current and row["capex_usd"] is not None and verified_units
        else None,
        "revenue_cagr_2y": (history[-1] / history[0]) ** 0.5 - 1 if history else None,
        "operating_margins": margins,
        "margin_change_2y": margins[-1] - margins[0]
        if margins[-1] is not None and margins[0] is not None
        else None,
        "annual_revenue_usd": current[0] if current and verified_units else None,
        "annual_operating_income_usd": op[-1] if verified_units else None,
        "cash_to_annual_burn": cash / -cfo
        if cash is not None and cfo is not None and cfo < 0
        else None,
        "positive_earnings": ni is not None and ni > 0,
        "positive_cfo": cfo is not None and cfo > 0,
        "evidence": {
            "accession": row["accession"],
            "filing": row["filing_url"],
            "fiscal_ends": [f"{y}-12-31" for y in years],
            "revenue_history_usd": list(history)
            if history and verified_units
            else None,
            "op_income_history_usd": op if verified_units else None,
            "debt_current_usd": cur,
            "long_term_noncurrent_usd": long,
            "average_assets_usd": avg,
        },
    }


def discounted_fcff(base: float, growth: float, rate: float, terminal: float) -> float:
    """Enterprise value of five year-end FCFF payments and a growing perpetuity."""
    if not all(map(math.isfinite, (base, growth, rate, terminal))) or not (
        base > 0 and growth > -1 and rate > 0 and -1 < terminal < rate
    ):
        raise ValueError(
            "requires positive FCFF and discount rate above terminal growth"
        )
    ratio = (1 + growth) / (1 + rate)
    return base * (
        sum(ratio**t for t in range(1, 6))
        + ratio**5 * (1 + terminal) / (rate - terminal)
    )


def dcf(row: dict, metrics: dict, b: dict | None, assumptions: dict | None) -> dict:
    """Use reconciled firm cash flows and exogenous dated assumptions; invert only observed EV."""
    empty = {
        "base_fcff_usd": None,
        "scenarios": None,
        "implied_growth": None,
        "sensitivity": None,
    }
    if row["sic"][:1] == "6" or not (
        metrics["positive_cfo"] and metrics["positive_earnings"]
    ):
        return {
            **empty,
            "reason": "financial sector or positive consolidated CFO and earnings unverified",
        }
    if not b or not assumptions:
        return {
            **empty,
            "reason": "missing reconciled enterprise/FCFF bridge or dated scenario assumptions",
        }
    try:
        if not (
            b["scope_verified"] == "true"
            and b["fcff_verified"] == "true"
            and b["currency"] == "USD"
            and b["anchor_accession"] == row["accession"]
            and b["cik"] == row["cik"]
            and b["fiscal_end"] == row["fiscal_end"]
            and b["source"]
            and assumptions["source"]
            and timestamp(row["usable"])
            <= timestamp(b["known_at"])
            < cutoff(date.fromisoformat(row["formation"]))
            and timestamp(assumptions["known_at"])
            < cutoff(date.fromisoformat(row["formation"]))
        ):
            raise ValueError(
                "scope, accrual period, currency or knowledge clock mismatch"
            )
        ebit, tax, da, capex, wc = [
            number(b[k])
            for k in ("ebit", "tax_rate", "da", "total_capex", "delta_operating_wc")
        ]
        if None in (ebit, tax, da, capex, wc) or not (
            ebit > 0 and 0 <= tax <= 1 and da >= 0 and capex >= 0
        ):
            raise ValueError("incomplete operating FCFF reconciliation")
        base = ebit * (1 - tax) + da - capex - wc
        debt, pref, nci, cash = [
            number(b[k], minimum=0) for k in ("debt", "preferred", "nci", "cash")
        ]
        if None in (debt, pref, nci, cash):
            raise ValueError("incomplete EV-to-common bridge")
        claims = debt + pref + nci - cash
        cases = {}
        for k in ("bear", "base", "bull"):
            a = assumptions[k]
            ev = discounted_fcff(base, a["growth"], a["wacc"], a["terminal_growth"])
            cases[k] = {
                "assumptions": a,
                "enterprise_usd": ev,
                "residual_after_claims": ev - claims,
                "common_equity_usd": ev - claims if ev > claims else None,
                "reason": None
                if ev > claims
                else "nonpositive common residual; recovery waterfall required",
            }
        if (
            not cases["bear"]["enterprise_usd"]
            <= cases["base"]["enterprise_usd"]
            <= cases["bull"]["enterprise_usd"]
        ):
            raise ValueError("scenario ordering inconsistent with assumptions")
        a = assumptions["base"]
        w = a["wacc"]
        g = a["terminal_growth"]
        grid = [
            {
                "wacc": ww,
                "terminal_growth": gg,
                "enterprise_usd": discounted_fcff(base, a["growth"], ww, gg)
                if ww > max(0, gg) and gg > -1
                else None,
            }
            for ww in (w - 0.01, w, w + 0.01)
            for gg in (g - 0.005, g, g + 0.005)
        ]
        observed = row["market_cap_usd"]
        implied = None
        reason = "missing observed common cap"
        if observed is not None:
            target = observed + claims

            def error(x):
                return discounted_fcff(base, x, w, g) - target

            if target > 0 and error(-0.75) <= 0 <= error(1):
                implied = brentq(error, -0.75, 1)
                reason = None
            else:
                reason = "market EV outside positive valuation or growth bracket"
        return {
            "base_fcff_usd": base,
            "scenarios": cases,
            "sensitivity": grid,
            "implied_growth": implied,
            "reverse_reason": reason,
            "bridge_source": b["source"],
            "bridge_known_at": b["known_at"],
            "fcff_operands": {
                "ebit": ebit,
                "tax_rate": tax,
                "da": da,
                "total_capex": capex,
                "delta_operating_wc": wc,
            },
            "net_capital_claims_usd": claims,
            "assumptions_known_at": assumptions["known_at"],
            "assumption_source": assumptions["source"],
        }
    except (KeyError, TypeError, ValueError, ArithmeticError) as e:
        return {**empty, "reason": str(e)}


def valuation_row(r, m, b, assumptions):
    """Separate signed historical facts, income multiples and conditional forward assumptions."""
    allowed = not r["sic"].startswith("6")
    vals = {
        "cfo_yield": r["cfo_yield"],
        "fcf_yield": r["fcf_yield"],
        "earnings_yield": r["earnings_yield"],
        "ev_ebit": r["ev_ebit"],
        "peer_equity_usd": r["scenario_equity_usd"],
    }
    reasons = {}
    for k, value in vals.items():
        if not allowed or (k.endswith("yield") and value is not None and value <= 0):
            vals[k] = None
            reasons[k] = "financial sector or nonpositive numerator"
        elif value is None:
            reasons[k] = r["reasons"].get(
                k if k != "peer_equity_usd" else "scenario_equity_usd", "unavailable"
            )
    if (
        b
        and b.get("scope_verified") == "true"
        and b.get("currency") == "USD"
        and b["cik"] == r["cik"]
        and b["anchor_accession"] == r["accession"]
        and b["fiscal_end"] == r["fiscal_end"]
        and timestamp(r["usable"])
        <= timestamp(b["known_at"])
        < cutoff(date.fromisoformat(r["formation"]))
    ):
        debt, cash = (number(b.get(k), minimum=0) for k in ("debt", "cash"))
        if debt is not None and cash is not None:
            m["evidence"]["filing_debt_usd"] = m["debt_usd"]
            m["evidence"]["filing_cash_usd"] = m["cash_usd"]
            m["evidence"]["funding_bridge_source"] = b["source"]
            m.update(
                debt_usd=debt,
                cash_usd=cash,
                net_debt_usd=debt - cash,
                debt_to_assets=debt / r["closing_assets_usd"]
                if r["closing_assets_usd"]
                else None,
                cash_to_annual_burn=cash / -r["operating_cfo_usd"]
                if r["operating_cfo_usd"] is not None and r["operating_cfo_usd"] < 0
                else None,
            )
    # V1 validated the complete bridge and its observation clock before emitting EV/EBIT.
    ev = (
        vals["ev_ebit"] * float(b["ebit"])
        if b and vals["ev_ebit"] is not None
        else None
    )
    sales = m["annual_revenue_usd"]
    da = (
        number(b.get("da"), minimum=0)
        if b and b.get("fcff_verified") == "true"
        else None
    )
    vals["ev_sales"] = (
        ev / sales if ev is not None and ev > 0 and sales and sales > 0 else None
    )
    vals["ev_ebitda"] = (
        ev / (float(b["ebit"]) + da)
        if ev is not None and ev > 0 and da is not None
        else None
    )
    for key in ("ev_sales", "ev_ebitda"):
        if vals[key] is None:
            reasons[key] = (
                "requires positive verified EV/EBIT bridge and comparable sales or operating D&A"
            )
    return {
        "cik": r["cik"],
        "issuer": r["issuer"],
        "formation": r["formation"],
        "financials": m,
        "valuation": vals,
        "valuation_gaps": reasons,
        "financial_gaps": {
            k: reason
            for k, reason in {
                "net_debt_usd": "missing comparable debt total/current and noncurrent debt, or cash",
                "cash_usd": "no verified consolidated cash and equivalents amount",
                "debt_to_assets": "missing complete debt or positive closing assets",
                "capital_intensity": "missing comparable gross PP&E spending or positive sales",
                "revenue_cagr_2y": "three comparable positive annual sales observations required",
                "margin_change_2y": "comparable operating margins at both endpoints required",
                "cash_conversion": m["cash_conversion_reason"],
            }.items()
            if m[k] is None
        },
        "dcf": dcf(r, m, b, assumptions),
        "peer_count": r["scenario_peer_count"],
        "sic": r["sic"],
    }


def compare_peers(values: list[dict]) -> None:
    """Leave-one-issuer-out two-digit SIC medians with five measured peers per field."""
    for v in values:
        reference = [
            p for p in values if p["cik"] != v["cik"] and p["sic"][:2] == v["sic"][:2]
        ]
        peers = {}
        for k in (
            "revenue_cagr_2y",
            "margin_change_2y",
            "capital_intensity",
            "debt_to_assets",
            "cash_conversion",
        ):
            observed = [
                p["financials"][k] for p in reference if p["financials"][k] is not None
            ]
            peers[k] = {
                "n": len(observed),
                "median": median(observed) if len(observed) >= 5 else None,
            }
        v["sector_peers"] = peers


def pct(x):
    return "unavailable" if x is None else f"{x:.2%}"


def render(r, v):
    f = v["financials"]
    d = v["dcf"]
    metrics = v["valuation"]
    lines = [
        card(r).rstrip(),
        "",
        "### Valuation and underwriting",
        "",
        "| Filing evidence | Measure |",
        "| --- | ---: |",
        f"| Two-year revenue CAGR | {pct(f['revenue_cagr_2y'])} |",
        f"| Operating margins, oldest to newest | {', '.join(pct(x) for x in f['operating_margins'])} |",
        f"| Cash and equivalents | {money(f['cash_usd'])} |",
        f"| Net debt | {money(f['net_debt_usd'])} |",
        f"| Verified debt / closing assets | {pct(f['debt_to_assets'])} |",
        f"| CFO / consolidated income | {format(f['cash_conversion'], '.2f') + '×' if f['cash_conversion'] is not None else 'unavailable'} |",
        f"| Gross PP&E purchases / sales | {pct(f['capital_intensity'])} |",
        "",
    ]
    peers = v["sector_peers"]
    lines.append(
        f"Same two-digit SIC peers have median two-year sales growth of {pct(peers['revenue_cagr_2y']['median'])} ({peers['revenue_cagr_2y']['n']} measured) and median two-year operating-margin change of {pct(peers['margin_change_2y']['median'])} ({peers['margin_change_2y']['n']} measured). Each comparison excludes this issuer and requires five peers."
    )
    if f["cash_to_annual_burn"] is not None:
        lines.append(
            f"Reported cash equals {f['cash_to_annual_burn']:.2f} years of anchor operating cash use at a constant burn rate, before investing and financing."
        )
    if f["net_debt_usd"] is None:
        lines.append(
            "Net debt requires a complete debt basis and unrestricted cash-equivalent balance."
        )
    if f["cash_conversion"] is None:
        lines.append(f"Cash conversion gap — {f['cash_conversion_reason']}.")
    if f["capital_intensity"] is None:
        lines.append(
            "Capital intensity requires comparable positive sales and a resolved gross PP&E outlay."
        )
    if f["revenue_cagr_2y"] is None or None in f["operating_margins"]:
        lines.append(
            "Trend coverage requires same-tag positive annual sales and annual operating income for the displayed margins."
        )
    lines += [
        "",
        "**Upside driver to investigate.** "
        + (
            "Sustaining the reported operating inflow while limiting reinvestment would support free cash generation."
            if f["positive_cfo"]
            else "A reduction in operating burn or stronger collections would reduce funding needs."
        ),
        "**Downside driver to investigate.** "
        + (
            "A reversal of collections or higher maintenance spending would reduce cash retained."
            if f["positive_cfo"]
            else "Continued burn and additional investment could increase dependence on external financing."
        ),
        "",
        f"Eligible valuation yields (CFO, PP&E-based FCF, common earnings) are {pct(metrics['cfo_yield'])}, {pct(metrics['fcf_yield'])} and {pct(metrics['earnings_yield'])}.",
    ]
    for name in ("ev_sales", "ev_ebitda"):
        multiple = metrics[name]
        lines.append(
            name.upper().replace("_", "/")
            + " — "
            + (
                f"{multiple:.2f}×"
                if multiple is not None
                else v["valuation_gaps"][name]
            )
            + "."
        )
    if d["scenarios"]:
        lines.append(
            "Scenario common-equity values: "
            + ", ".join(
                k + " " + money(s["common_equity_usd"])
                for k, s in d["scenarios"].items()
            )
            + "."
        )
        lines.append(
            "Sensitivity enterprise values: "
            + ", ".join(
                f"WACC {pct(s['wacc'])}, terminal growth {pct(s['terminal_growth'])}, {money(s['enterprise_usd'])}"
                for s in d["sensitivity"]
            )
            + "."
        )
    else:
        lines.append("DCF scenario values unavailable — " + d["reason"] + ".")
    lines.append(
        "Market-implied five-year FCFF growth: "
        + (
            pct(d["implied_growth"])
            if d["implied_growth"] is not None
            else "unavailable — " + (d.get("reverse_reason") or d["reason"])
        )
        + "."
    )
    return "\n".join(lines)


def run(
    year: int = 2019,
    manifest: Path | None = None,
    assumptions_path: Path | None = None,
    out: Path | None = None,
):
    if year not in range(2014, 2020):
        raise ValueError("outside frozen formations")
    if manifest or assumptions_path:
        if out is None:
            raise ValueError("use --out for optional licensed inputs or scenarios")
        out = private_output(
            out, ("assessments.json", "coverage.json", "formation.csv", "cards.md")
        )
    formation = date(year, 3, 31)
    bundle = load_market(manifest, formation) if manifest else None
    assumptions = (
        json.loads(assumptions_path.read_bytes()) if assumptions_path else None
    )
    bridges = {}
    if bundle:
        for b in bundle["enterprise"]:
            bridges.setdefault(b["anchor_accession"], []).append(b)
        bridges = {acc: latest(v) for acc, v in bridges.items()}
    with TemporaryDirectory() as tmp:
        market = None
        if bundle:
            market = Path(tmp) / "snapshot.json"
            snaps = bundle["snapshots"]
            cohort = json.loads((STUDY / "cohorts.json").read_bytes())["vintages"][
                str(year)
            ]["issuers"]
            membership = {m["adsh"]: m for m in cohort}
            for b in bridges.values():
                snap = snaps.get(b["cik"])
                member = membership.get(b["anchor_accession"])
                if (
                    snap
                    and member
                    and member["cik"] == b["cik"]
                    and b["fiscal_end"] == f"{year - 1}-12-31"
                    and timestamp(member["usable"]) <= timestamp(b["known_at"])
                ):
                    snap["ev_bridge"] = {
                        **b,
                        "scope_verified": b["scope_verified"] == "true",
                    }
            market.write_text(json.dumps(snaps, sort_keys=True))
        rows, meta = build(year, market)
    ids = {r["accession"] for r in rows}
    balances = funding_facts(RAW / "fsds" / meta["fsds_sha256"], ids)
    anchors = {}
    with (OUT / "lineage.jsonl").open() as ledger:
        for line in ledger:
            entry = json.loads(line)
            a = entry["anchor"]
            if a["accession"] in ids:
                anchors[a["accession"]] = a
    values = []
    for r in rows:
        acc = r["accession"]
        f = filing_measures(r, anchors[acc], balances[acc])
        values.append(
            valuation_row(
                r,
                f,
                bridges.get(acc),
                assumptions.get(r["cik"]) if assumptions else None,
            )
        )
    compare_peers(values)
    meta["assumptions_sha256"] = (
        hashlib.sha256(assumptions_path.read_bytes()).hexdigest()
        if assumptions_path
        else None
    )
    meta["market_manifest_sha256"] = bundle["manifest_sha256"] if bundle else None
    meta["valuation_coverage"] = {
        k: sum(v["financials"][k] is not None for v in values)
        for k in (
            "cash_usd",
            "net_debt_usd",
            "debt_to_assets",
            "cash_conversion",
            "capital_intensity",
            "revenue_cagr_2y",
            "margin_change_2y",
        )
    }
    meta["valuation_coverage"].update(
        {
            k: sum(v["valuation"][k] is not None for v in values)
            for k in values[0]["valuation"]
        }
    )
    meta["valuation_coverage"].update(
        {
            k: sum(v["dcf"][k] is not None for v in values)
            for k in ("scenarios", "implied_growth")
        }
    )
    dest = out or DEST / str(year)
    dest.mkdir(parents=True, exist_ok=True)
    for name, obj in [("coverage", meta), ("assessments", values[:5])]:
        (dest / (name + ".json")).write_text(
            json.dumps(obj, indent=2, allow_nan=False) + "\n"
        )
    with (dest / "formation.csv").open("w", newline="") as stream:
        fields = [
            "cik",
            "issuer",
            "formation",
            "accession",
            "sic",
            *meta["valuation_coverage"],
        ]
        writer = csv.DictWriter(stream, fields, lineterminator="\n")
        writer.writeheader()
        for r, v in zip(rows, values, strict=True):
            record = {
                **v,
                **v["financials"],
                **v["valuation"],
                **v["dcf"],
                "accession": r["accession"],
            }
            writer.writerow(
                {
                    k: json.dumps(record[k], sort_keys=True)
                    if isinstance(record[k], dict)
                    else record[k]
                    for k in fields
                }
            )
    header = f"# Underwriting cards · {formation}\n\nFive frozen issuers compared with {len(rows)} historical peers. Higher percentiles indicate larger characteristic values. Operating CFO scenarios use matured cross-issuer errors; valuation scenarios require independent FCFF inputs and assumptions.\n\n"
    (dest / "cards.md").write_text(
        header
        + "\n\n".join(render(r, v) for r, v in zip(rows[:5], values[:5], strict=True))
        + "\n"
    )
    return meta
