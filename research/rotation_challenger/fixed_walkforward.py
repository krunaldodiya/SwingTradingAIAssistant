"""Evaluate fixed rules on a continuous 2021 account, with no model selection.

This retrospective test uses rules specified after some scored years were known.
"""

import json
import sys
from datetime import date
from pathlib import Path

import baseline
import rotation
import study

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared

START = date(2021, 1, 1)


def main():
    data, cross, sectors, membership, all_days = study.load(Path(sys.argv[1]))
    days = [day for day in all_days if day >= START]
    panel = (data, cross, sectors, membership, days)
    ranks = {}
    for i, day in enumerate(cross[0]):
        if START <= day <= study.END:
            ranks[day] = shared.rankings(
                data, cross, i, study.cohort(data, membership, day)
            )
            ranks[day]["regime"] = study.regime(cross, day)
    orders = {i: rotation.targets(panel, i) for i in range(0, len(days), 5)}
    rows = []
    for cost in (25, 50, 100):
        for profile in ("swing-growth-v3", "swing-growth-v4"):
            curve, _, _, _ = baseline.replay(
                data, cross[0], ranks, sectors, profile, START, study.END, cost
            )
            rows.append(
                {
                    "model": profile,
                    "bps": cost,
                    **rotation.summary(curve, (study.END - START).days + 1),
                }
            )
        for profile in ("fast", "breadth"):
            parts = [
                rotation.rotate(panel, orders, profile, phase, cost, 250000)
                for phase in rotation.PHASES
            ]
            curve, _, _, _ = rotation.combined(parts)
            rows.append(
                {
                    "model": profile,
                    "bps": cost,
                    **rotation.summary(curve, (study.END - START).days + 1),
                }
            )
    result = {
        "status": "retrospective_fixed_policy_not_independent",
        "start": str(START),
        "end": str(study.END),
        "scored_complete_years": 5,
        "partial_year": 2026,
        "rules_selected_after_inspection": True,
        "results": rows,
    }
    (study.HERE / "fixed_walkforward.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    raise SystemExit(
        "Archived short-window experiment. Use fixed_all_profiles.py for the 2015 standard."
    )
