"""Standalone SVG figures for the frozen issuer study."""

from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, indent, tostring

LABELS = {
    "asset_growth": "Asset growth",
    "operating_profitability": "Operating profitability",
    "revenue_growth": "Revenue growth",
    "cash": "Operating cash flow / average assets",
    "trade_wc_accruals": "Trade working-capital accruals",
    "income": "Net income / average assets",
    "accruals_to_average_assets": "Total accruals / average assets",
    "cash_conversion": "Cash conversion",
    "future_cfo": "Subsequent four-quarter CFO / assets",
    "future_earnings": "Subsequent four-quarter earnings / assets",
}


def _text(svg, x, y, value, size=15, **attrs):
    SubElement(
        svg,
        "text",
        x=str(x),
        y=str(y),
        fill="#122638",
        **{"font-size": str(size), **attrs},
    ).text = str(value)


def _rect(svg, x, y, w, h, fill):
    SubElement(svg, "rect", x=str(x), y=str(y), width=str(w), height=str(h), fill=fill)


def _canvas(height, title, subtitle):
    svg = Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        viewBox=f"0 0 840 {height}",
        role="img",
        **{"font-family": "Arial, Helvetica, sans-serif"},
    )
    SubElement(svg, "title").text = title
    SubElement(svg, "desc").text = subtitle
    _rect(svg, 0, 0, 840, height, "#ffffff")
    _text(svg, 28, 44, title, 25, **{"font-weight": "bold"})
    _text(svg, 28, 73, subtitle, 15)
    return svg


def _save(svg, path):
    indent(svg)
    path.write_bytes(tostring(svg, encoding="utf-8", xml_declaration=True))


def write_figures(summary: dict, directory: Path) -> None:
    """Plot feature and label coverage, and estimable Spearman correlations with N."""
    directory.mkdir(parents=True, exist_ok=True)
    coverage = _canvas(
        475,
        "Which fundamentals could be measured?",
        "Issuers with an available measure in the frozen 100-issuer cohort",
    )
    for i, (key, label) in enumerate(LABELS.items()):
        n = summary["descriptive"][key]["n"]
        y = 111 + i * 32 + (12 if i >= 8 else 0)
        _text(coverage, 28, y + 4, label)
        _rect(coverage, 365, y - 9, 380, 12, "#e6ebed")
        _rect(
            coverage,
            365,
            y - 9,
            380 * n / summary["n"],
            12,
            "#aa592e" if i >= 8 else "#246a70",
        )
        _text(coverage, 764, y + 4, n)
    _text(
        coverage,
        28,
        461,
        "SEC original periodic filings · FY 2016 anchors · Outcomes span April 2017–March 2018",
        13,
    )
    _save(coverage, directory / "issuer-coverage.svg")

    correlations = _canvas(
        475,
        "Which ranks persisted into the next four quarters?",
        "Pairwise Spearman correlations for asset-scaled outcomes · Minimum 10 matched issuers",
    )
    zero, scale = 520, 205
    for x, label in [(zero - scale, "−1"), (zero, "0"), (zero + scale, "+1")]:
        _rect(correlations, x, 108, 1, 307, "#d1dadd")
        _text(correlations, x, 101, label, 13, **{"text-anchor": "middle"})
    _text(correlations, 782, 101, "N", 13)
    y = 134
    for target, title in [
        ("future_cfo", "Future operating cash flow"),
        ("future_earnings", "Future earnings"),
    ]:
        _text(correlations, 28, y, title, 17, **{"font-weight": "bold"})
        y += 29
        for key, info in summary["targets"][target]["correlations"].items():
            rho = info["rho"]
            if rho is None:
                continue
            _text(correlations, 28, y, LABELS[key])
            x = zero + rho * scale
            _rect(correlations, min(zero, x), y - 10, abs(x - zero), 8, "#246a70")
            _text(
                correlations,
                x - 5 if rho < 0 else x + 5,
                y,
                f"{rho:+.2f}",
                13,
                **{"text-anchor": "end" if rho < 0 else "start"},
            )
            _text(correlations, 782, y, info["n"])
            y += 30
        y += 14
    _text(
        correlations,
        28,
        458,
        "Each estimate uses its own available sample. All measures come from the development period.",
        13,
    )
    _save(correlations, directory / "issuer-rank-correlations.svg")
