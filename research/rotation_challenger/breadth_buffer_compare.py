"""Compare fixed Breadth variations to V3 and V4 without metric offsets."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    strategies = json.loads((HERE / "breadth_buffer_study.json").read_text())["results"]
    controls = json.loads((HERE / "precommitted_controls.json").read_text())["results"]
    rows = []
    for strategy in strategies:
        for baseline in controls:
            if strategy["bps"] != baseline["bps"]:
                continue
            delta = {
                "cagr_pp": strategy["metrics"]["cagr"] - baseline["cagr"],
                "win_rate_pp": strategy["win_rate_pct"] - baseline["win_rate"],
                "drawdown_pp": strategy["metrics"]["dd"] - baseline["dd"],
            }
            rows.append(
                {
                    "model": strategy["model"],
                    "control": baseline["model"],
                    "bps": strategy["bps"],
                    "delta": delta,
                    "all_three_improved": all(x > 0 for x in delta.values()),
                }
            )
    (HERE / "breadth_buffer_joint_comparison.json").write_text(
        json.dumps(
            {"status": "retrospective_joint_check_not_promotion", "results": rows},
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
