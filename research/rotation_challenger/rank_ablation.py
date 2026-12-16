"""Reverse V3/V4 signal ordering while holding account mechanics fixed."""

import json
import sys
from pathlib import Path

import precommitted_controls
import regime_metrics
import rotation
import study

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared


def main():
    data, cross, sectors, membership, days = study.load(Path(sys.argv[1]))
    ranks = {}
    for i, day in enumerate(cross[0]):
        if study.START <= day <= study.END:
            ranks[day] = shared.rankings(
                data,
                cross,
                i,
                study.cohort(data, membership, day),
                profiles=("swing-growth-v3", "swing-growth-v4"),
            )
            ranks[day]["regime"] = study.regime(cross, day)
    rows = []
    for profile in ("swing-growth-v3", "swing-growth-v4"):
        for ordering in ("original", "reverse"):
            selected = {
                d: {
                    **r,
                    profile: list(reversed(r[profile]))
                    if ordering == "reverse"
                    else r[profile],
                }
                for d, r in ranks.items()
            }
            for bps in (25, 50, 100):
                curve, _, ledger, metrics = precommitted_controls.replay(
                    data,
                    cross[0],
                    selected,
                    sectors,
                    profile,
                    study.START,
                    study.END,
                    bps,
                )
                metrics.update(
                    rotation.summary(curve, (study.END - study.START).days + 1)
                )
                rows.append(
                    {
                        "profile": profile,
                        "ordering": ordering,
                        "bps": bps,
                        "metrics": metrics,
                        "closed": len(ledger),
                        "regimes": regime_metrics.summarize(days, curve, cross),
                    }
                )
    (study.HERE / "rank_ablation.json").write_text(
        json.dumps(
            {
                "status": "retrospective_hypothesis_not_promotable",
                "results": rows,
                "limitations": [
                    "reversal chosen after inspection",
                    "same adjusted panel and precommitted execution",
                    "incomplete point-in-time membership and corporate actions",
                ],
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
