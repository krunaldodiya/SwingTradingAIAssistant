"""Predeclared 2% turnover buffer and volatility-adjusted Breadth rank."""

import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import precommitted
import regime_metrics
import return_quality
import rotation
import study


def buffered_plan(book, cash, weights, close, equity, fee, limit_buffer=0.03, **kwargs):
    adjusted = dict(weights)
    for symbol in book.keys() & weights.keys():
        if symbol not in close:
            continue
        current = book.get(symbol, 0) * close[symbol]
        target = weights.get(symbol, 0) * equity
        if abs(target - current) < 0.02 * equity:
            if book.get(symbol, 0):
                adjusted[symbol] = (book[symbol] + 0.000001) * close[symbol] / equity
            else:
                adjusted.pop(symbol, None)
    return ORIGINAL_PLAN(
        book, cash, adjusted, close, equity, fee, limit_buffer, **kwargs
    )


def retain_near_cutoff(ranking, held, sectors):
    """Prefer eligible sleeve incumbents by two rank places before applying caps."""
    ordered = sorted(
        enumerate(ranking),
        key=lambda row: (
            row[0] - 2 if row[1] in held else row[0],
            row[1] not in held,
            row[0],
        ),
    )
    return rotation.choose([symbol for _, symbol in ordered], sectors)


ORIGINAL_PLAN = precommitted.plan


def main():
    panel = study.load(Path(sys.argv[1]))
    days = panel[-1]
    orders = {i: rotation.targets(panel, i) for i in range(0, len(days), 5)}
    adjusted = {}
    for i, row in orders.items():
        scale = 0.5 if panel[1][4][days[i]] < 50 else 1.0
        adjusted[i] = {
            **row,
            "breadth": {
                symbol: weight * scale for symbol, weight in row["adjusted"].items()
            },
        }
    results = []
    for model, order, buffer in [
        ("breadth", orders, False),
        ("buffer2", orders, True),
        ("vol_rank", adjusted, False),
        ("vol_rank_buffer2", adjusted, True),
    ]:
        for bps in (25, 50, 100):
            with patch.object(
                precommitted, "plan", buffered_plan if buffer else ORIGINAL_PLAN
            ):
                parts = [
                    precommitted.simulate(panel, order, "breadth", phase, bps, {})
                    for phase in rotation.PHASES
                ]
            curve = [sum(x) for x in zip(*(part[0] for part in parts), strict=True)]
            trades = [x for part in parts for x in part[3]]
            turnover = sum(sum(part[1]) for part in parts)
            metrics = rotation.summary(curve, (study.END - study.START).days + 1)
            results.append(
                {
                    "model": model,
                    "bps": bps,
                    "metrics": metrics,
                    "closed_episodes": len(trades),
                    "win_rate_pct": 100 * sum(x > 0 for x in trades) / len(trades)
                    if trades
                    else None,
                    "gross_turnover_inr": turnover,
                    "quality": return_quality.summarize(curve),
                    "regimes": regime_metrics.summarize(days, curve, panel[1]),
                }
            )
    payload = {
        "status": "retrospective_hypotheses_not_independent",
        "predeclared_rules": {
            "buffer2": "ignore adjustment below 2% of sleeve equity only for names retained in target; never buffer a removal",
            "vol_rank": "rank 120/240-session momentum divided by 60-session daily volatility, retain breadth sizing",
        },
        "limitations": [
            "survivor-biased cohort and stale sectors",
            "adjusted prices and unbooked actions",
            "retrospective parameter selection and overlapping sleeves",
        ],
        "data_sha256": study.META["sha256"],
        "source_sha256": {
            Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for p in (
                __file__,
                precommitted.__file__,
                rotation.__file__,
                study.__file__,
                study.w.__file__,
                study.s.__file__,
                return_quality.__file__,
                regime_metrics.__file__,
            )
        },
        "results": results,
    }
    (study.HERE / "breadth_buffer_study.json").write_text(
        json.dumps(payload, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
