"""Fixed independent profile accounts, no annual switching."""

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import fixed_profile_validation as fixed
import precommitted
import precommitted_controls
import regime_metrics
import return_quality
import rotation
import study

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared


def main():
    data, cross, sectors, membership, days = study.load(Path(sys.argv[1]))
    panels = {
        year: (data, cross, sectors, membership, [d for d in days if d.year >= year])
        for year in (2015,)
    }
    orders = {
        year: {i: rotation.targets(panel, i) for i in range(0, len(panel[-1]), 5)}
        for year, panel in panels.items()
    }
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
    results = []
    for year, panel in panels.items():
        start = date(year, 1, 1)
        for bps in (25, 50, 100):
            for profile in (
                "swing-growth-v3",
                "swing-growth-v4",
                "fast",
                "breadth",
                "defensive",
            ):
                if profile.startswith("swing-growth"):
                    curve, _, ledger, metrics = precommitted_controls.replay(
                        data, cross[0], ranks, sectors, profile, start, study.END, bps
                    )
                    count = len(ledger)
                else:
                    parts = [
                        precommitted.simulate(
                            panel, orders[year], profile, phase, bps, {}
                        )
                        for phase in rotation.PHASES
                    ]
                    curve = [
                        sum(v) for v in zip(*(part[0] for part in parts), strict=True)
                    ]
                    trades = [v for part in parts for v in part[3]]
                    losses = -sum(v for v in trades if v < 0)
                    metrics = {
                        "win_rate": 100 * sum(v > 0 for v in trades) / len(trades)
                        if trades
                        else None,
                        "pf": sum(v for v in trades if v > 0) / losses
                        if losses
                        else None,
                    }
                    count = len(trades)
                metrics.update(rotation.summary(curve, (study.END - start).days + 1))
                results.append(
                    {
                        "model": profile,
                        "start": str(start),
                        "bps": bps,
                        "metrics": metrics,
                        "return_quality": return_quality.summarize(curve),
                        "closed_episodes": count,
                        "regimes": regime_metrics.summarize(panel[-1], curve, cross),
                        "folds": fixed.score_folds(panel[-1], curve),
                    }
                )
    sources = (
        Path(__file__),
        Path(precommitted.__file__),
        Path(precommitted_controls.__file__),
        Path(shared.__file__),
    )
    result = {
        "status": "retrospective_fixed_accounts_not_independent_validation",
        "end": str(study.END),
        "data_sha256": study.META["sha256"],
        "source_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sources
        },
        "limitations": [
            "adjusted historical prices",
            "survivorship and incomplete membership",
            "all periods previously inspected",
            "rotation sleeves count overlapping issuers separately",
        ],
        "results": results,
    }
    (study.HERE / "fixed_all_profiles_standard_2015.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
