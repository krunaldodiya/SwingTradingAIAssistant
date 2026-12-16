"""Run V3/V4 with prior-close quantity commitment."""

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
                data, cross, i, study.cohort(data, membership, day)
            )
            ranks[day]["regime"] = study.regime(cross, day)
    results = []
    for bps in (25, 50, 100):
        for profile in ("swing-growth-v3", "swing-growth-v4"):
            curve, _, _, metrics = precommitted_controls.replay(
                data, cross[0], ranks, sectors, profile, study.START, study.END, bps
            )
            metrics.update(rotation.summary(curve, (study.END - study.START).days + 1))
            metrics["regimes"] = regime_metrics.summarize(days, curve, cross)
            results.append({"model": profile, "bps": bps, **metrics})
    (study.HERE / "precommitted_controls.json").write_text(
        json.dumps(
            {
                "results": results,
                "limitations": [
                    "adjusted prices, not raw executable prices",
                    "survivorship and point-in-time membership gaps",
                    "no partial fills or modeled market impact",
                ],
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
