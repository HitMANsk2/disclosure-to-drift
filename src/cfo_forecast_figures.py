"""SVG research figures for the frozen chronological CFO study."""

from xml.etree.ElementTree import SubElement

from src.issuer_figures import _canvas, _rect, _save, _text


def write_figures(result, directory):
    directory.mkdir(parents=True, exist_ok=True)
    coverage = _canvas(
        355,
        "How many forecasts could be evaluated?",
        "Each vintage selected 150 issuers. The paired sample requires both forecasts and a label.",
    )
    _rect(coverage, 264, 95, 12, 8, "#246a70")
    _text(coverage, 282, 104, "Four-quarter CFO / assets", 13)
    _rect(coverage, 506, 95, 12, 8, "#aa592e")
    _text(coverage, 525, 104, "Growth + CFO versus persistence", 13)
    left, width = 115, 540
    for i, (y, c) in enumerate(result["coverage"].items()):
        top = 125 + i * 36
        _text(coverage, 26, top + 10, y, 14)
        n = (
            result["vintages"][y]["available"]["growth_cfo"]["persistence_pair_n"]
            if result["vintages"][y]["available"]["growth_cfo"]["n"]
            else 0
        )
        _rect(coverage, left, top - 2, width, 10, "#ebeef0")
        _rect(
            coverage, left, top - 2, width * c["target"] / c["selected"], 10, "#246a70"
        )
        _rect(coverage, left, top + 9, width * n / c["selected"], 7, "#aa592e")
        _text(coverage, 675, top + 10, f"{c['target']} labeled · {n} paired", 13)
    _save(coverage, directory / "cfo-forecast-v1-coverage.svg")
    panel = _canvas(
        355,
        "Did adding growth improve on prior CFO?",
        "Paired MAE reduction in percentage points of anchor assets. Positive favors growth + CFO.",
    )
    entries = [(y, v["available"]["growth_cfo"]) for y, v in result["vintages"].items()]
    bounds = [0, 0.5] + [
        100 * x
        for _, s in entries
        if s.get("mae_gain") is not None
        for x in (s["mae_gain"], *(s["gain_ci"] or []))
    ]
    low, high = min(bounds) - 0.15, max(bounds) + 0.15

    def scale(v):
        return 150 + (v - low) * 480 / (high - low)

    _rect(panel, scale(0), 115, 1, 210, "#8a9399")
    _text(panel, scale(0), 102, "0", 12, **{"text-anchor": "middle"})
    for i, (y, s) in enumerate(entries):
        pos = 132 + i * 34
        _text(panel, 28, pos + 5, y + (" validation" if y == "2019" else ""), 14)
        if s.get("mae_gain") is None:
            _text(panel, 153, pos + 5, "Insufficient matured training data", 12)
            continue
        gain = 100 * s["mae_gain"]
        if s["gain_ci"]:
            a, b = [scale(100 * v) for v in s["gain_ci"]]
            _rect(panel, a, pos - 1, b - a, 2, "#246a70")
        SubElement(
            panel, "circle", cx=str(scale(gain)), cy=str(pos), r="4", fill="#173f4b"
        )
        _text(panel, 653, pos + 5, f"{gain:+.2f} pp  (N={s['persistence_pair_n']})", 13)
    _text(
        panel,
        28,
        340,
        "Bars show 95% issuer-bootstrap intervals. The economic hurdle is +0.50 percentage points.",
        12,
    )
    _save(panel, directory / "cfo-forecast-v1-improvement.svg")
