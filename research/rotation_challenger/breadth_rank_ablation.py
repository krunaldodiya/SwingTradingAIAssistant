"""Reverse eligible breadth momentum ranks with identical portfolio mechanics."""

import json
import sys
from bisect import bisect_left
from datetime import date
from pathlib import Path
from statistics import mean, pstdev

import precommitted
import regime_metrics
import return_quality
import rotation
import study


def reverse_breadth(panel, n):
    data, cross, sectors, membership, days = panel
    day = days[n]
    scores = {}
    for x in sorted(study.cohort(data, membership, day)):
        series = data[x]
        i = series.date_to_idx.get(day)
        bars = series.bars
        if (
            i is None
            or i < 240
            or bars[i - 240].session != cross[0][bisect_left(cross[0], day) - 240]
            or not study.w.passes_common_safety(bars, i)
        ):
            continue
        if bars[i].close <= series.sma200[i]:
            continue
        if (
            pstdev(bars[j].close / bars[j - 1].close - 1 for j in range(i - 59, i + 1))
            <= 0
        ):
            continue
        slow = mean(bars[i - 20].close / bars[i - k].close - 1 for k in (120, 240))
        if slow > 0:
            scores[x] = slow
    names = rotation.choose(sorted(scores, key=lambda x: (scores[x], x)), sectors)
    scale = 0.5 if cross[4][day] < 50 else 1
    return dict.fromkeys(names, scale / 10)


def main():
    panel = study.load(Path(sys.argv[1]))
    days = panel[-1]
    normal = {i: rotation.targets(panel, i) for i in range(0, len(days), 5)}
    reverse = {i: {"breadth": reverse_breadth(panel, i)} for i in normal}
    results = []
    for ordering, orders in [("original", normal), ("reverse", reverse)]:
        for bps in (25, 50, 100):
            parts = [
                precommitted.simulate(panel, orders, "breadth", phase, bps, {})
                for phase in rotation.PHASES
            ]
            curve = [sum(v) for v in zip(*(x[0] for x in parts), strict=True)]
            episodes = [v for x in parts for v in x[3]]
            results.append(
                {
                    "ordering": ordering,
                    "bps": bps,
                    **rotation.summary(curve, (study.END - date(2015, 1, 1)).days + 1),
                    "win_rate_pct": 100 * sum(v > 0 for v in episodes) / len(episodes),
                    "closed_episodes": len(episodes),
                    "quality": return_quality.summarize(curve),
                    "regimes": regime_metrics.summarize(days, curve, panel[1]),
                }
            )
    (study.HERE / "breadth_rank_ablation.json").write_text(
        json.dumps(
            {
                "status": "retrospective_ordering_experiment_not_promotion",
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
