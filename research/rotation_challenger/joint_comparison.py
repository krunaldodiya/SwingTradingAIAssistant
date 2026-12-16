"""Report joint historical improvements, never promotion decisions."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    candidates = json.loads((HERE / "precommitted_results.json").read_text())["results"]
    controls = json.loads((HERE / "precommitted_controls.json").read_text())["results"]
    rows = []
    for candidate in candidates:
        if candidate["model"] == "annual_selector":
            continue
        for baseline in controls:
            if baseline["bps"] != candidate["bps"]:
                continue
            differences = {
                "cagr_pct_points": candidate["cagr"] - baseline["cagr"],
                "win_rate_pct_points": candidate["closed_win_rate_pct"]
                - baseline["win_rate"],
                "drawdown_pct_points": candidate["dd"] - baseline["dd"],
            }
            rows.append(
                {
                    "candidate": candidate["model"],
                    "control": baseline["model"],
                    "bps": baseline["bps"],
                    "differences": differences,
                    "all_improved": all(value > 0 for value in differences.values()),
                }
            )
    (HERE / "joint_comparison.json").write_text(
        json.dumps(
            {"status": "historical_only_promotion_inconclusive", "results": rows},
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
