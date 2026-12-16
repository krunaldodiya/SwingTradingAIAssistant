"""Separate historical comparison gates without metric offsets."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAMILY = {
    "fast_guard": "fast",
    "fast_40": "fast",
    "breadth_buffer": "breadth",
    "breadth_narrow75": "breadth",
    "breadth_40": "breadth",
    "defensive_recovery": "defensive",
    "defensive_40": "defensive",
}


def main():
    data = json.loads((HERE / "portfolio_research.json").read_text())
    rows = data["results"]
    lookup = {(x["model"], x["bps"]): x for x in rows}
    gates = []
    for model, own in FAMILY.items():
        for bps in (25, 50, 100):
            candidate = lookup[model, bps]
            for baseline in ("swing-growth-v3", "swing-growth-v4", own):
                control = lookup[baseline, bps]
                criteria = {
                    "higher_cagr": candidate["cagr"] > control["cagr"],
                    "higher_instrument_win_rate": candidate["win_rate_pct"]
                    > control["win_rate_pct"],
                    "lower_drawdown": candidate["dd"] > control["dd"],
                }
                gates.append(
                    {
                        "model": model,
                        "baseline": baseline,
                        "bps": bps,
                        "criteria": criteria,
                        "all_pass": all(criteria.values()),
                    }
                )
    (HERE / "portfolio_gates.json").write_text(
        json.dumps(
            {"status": "historical_comparison_not_promotion", "results": gates},
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
