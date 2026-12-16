"""Summarize the frozen 2021–2026 retrospective evaluation."""

import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = ("swing-growth-v3", "swing-growth-v4", "fast", "breadth")


def load(name):
    with (HERE / name).open(newline="") as handle:
        return list(csv.DictReader(handle))


def main():
    results = load("rotation.csv")
    periods = load("periods.csv")
    summary = []
    for model in MODELS:
        for bps in (25, 50, 100):
            full = next(
                r for r in results if r["model"] == model and int(r["bps"]) == bps
            )
            chronological = next(
                r
                for r in periods
                if r["model"] == model
                and int(r["bps"]) == bps
                and r["era"] == "2021-2026"
            )
            summary.append(
                {
                    "model": model,
                    "bps": bps,
                    "full_cagr": float(full["cagr"]),
                    "full_max_drawdown": float(full["dd"]),
                    "worst_60_month_cagr": float(full["min_60"]),
                    "retrospective_2021_2026_cagr": float(chronological["cagr"]),
                    "retrospective_2021_2026_drawdown": float(chronological["dd"]),
                }
            )
    files = ("rotation.csv", "periods.csv", "rolling.csv", "daily.csv")
    manifest = {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in files
    }
    (HERE / "chronological_summary.json").write_text(
        json.dumps(
            {
                "status": "retrospective_fixed_rules_not_walk_forward_selection",
                "end": "2026-12-14",
                "data_identity": json.loads(
                    (HERE.parent / "comparisons.jsonl").read_text()
                )["sha256"],
                "input_hashes": manifest,
                "results": summary,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
