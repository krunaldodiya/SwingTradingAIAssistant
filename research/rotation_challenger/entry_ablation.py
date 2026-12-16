"""Offline causal entry filters, identical V3/V4 portfolio rules and execution."""

import hashlib
import json
import sys
from pathlib import Path

import precommitted_controls as controls
import regime_metrics
import return_quality
import rotation
import study

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared


def filter_ranked(ranked, data, day, benchmark60, variant):
    if variant == "original":
        return ranked
    result = []
    for symbol in ranked:
        series = data[symbol]
        i = series.date_to_idx[day]
        if variant == "relative60_5":
            if (
                benchmark60 is not None
                and series.ret60[i] is not None
                and series.ret60[i] - benchmark60 >= 5
            ):
                result.append(symbol)
        elif variant == "above200":
            if series.sma200[i] is not None and series.bars[i].close > series.sma200[i]:
                result.append(symbol)
        else:
            raise ValueError("unknown filter")
    return result


def main():
    data, cross, sectors, membership, days = study.load(Path(sys.argv[1]))
    profile_ids = ("swing-growth-v3", "swing-growth-v4")
    rank_cache = {}
    for i, day in enumerate(cross[0]):
        if study.START <= day <= study.END:
            rank_cache[day] = shared.rankings(
                data,
                cross,
                i,
                study.cohort(data, membership, day),
                profiles=profile_ids,
            )
            rank_cache[day]["regime"] = study.regime(cross, day)
    results = []
    for profile in profile_ids:
        for variant in ("original", "relative60_5", "above200"):
            ranked = {
                day: {
                    **row,
                    profile: filter_ranked(
                        row[profile], data, day, cross[2].get(day), variant
                    ),
                }
                for day, row in rank_cache.items()
            }
            counts = {
                "ranked_rows": sum(len(row[profile]) for row in ranked.values()),
                "signal_sessions": sum(bool(row[profile]) for row in ranked.values()),
            }
            for bps in (25, 50, 100):
                curve, _, ledger, metrics = controls.replay(
                    data,
                    cross[0],
                    ranked,
                    sectors,
                    profile,
                    study.START,
                    study.END,
                    bps,
                )
                metrics.update(
                    rotation.summary(curve, (study.END - study.START).days + 1)
                )
                results.append(
                    {
                        "profile": profile,
                        "variant": variant,
                        "bps": bps,
                        "signal_counts": counts,
                        "metrics": metrics,
                        "closed": len(ledger),
                        "regimes": regime_metrics.summarize(days, curve, cross),
                        "return_quality": return_quality.summarize(curve),
                    }
                )
    payload = {
        "status": "retrospective_exploratory_not_for_promotion",
        "hypotheses": {
            "relative60_5": "stock 60-session return exceeds cohort median by at least five percentage points",
            "above200": "stock close strictly above 200-session average",
        },
        "limitations": [
            "filters chosen after prior results were examined",
            "survivor-biased membership and current sectors",
            "adjusted prices and unresolved corporate actions",
            "live safety eligibility unavailable",
        ],
        "data_sha256": study.META["sha256"],
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "results": results,
    }
    (study.HERE / "entry_ablation.json").write_text(
        json.dumps(payload, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
