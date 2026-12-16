"""Compare a pre-existing leadership breakout setup under fixed V3/V4 risk."""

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
from swing_trading_ai_assistant.historical_evaluation import walkforward_eval as w


def breakout_ranking(data, cross, i, members, profile):
    dates, b20, b60, p20, p50 = cross
    day = dates[i]
    cfg = w.WALKFORWARD_PROFILES[profile]
    _, healthy = w.regime_for_bar(
        i,
        dates,
        p20,
        p50,
        b20.get(day),
        bull_trend_regime=bool(cfg["bull_trend_regime"]),
        bear_sitout_regime=bool(cfg.get("bear_sitout_regime")),
        bear_sitout_slope_regime=bool(cfg.get("bear_sitout_slope_regime")),
    )
    if not healthy:
        return []
    scores = []
    for symbol in members:
        series = data[symbol]
        j = series.date_to_idx.get(day)
        if j is None or j < 119 or series.bars[j - 119].session != dates[i - 119]:
            continue
        if not w.strategy_triggered(
            "leadership_20d_bm20", series, j, b20.get(day), b60.get(day), True
        ):
            continue
        ext, _ = w.tight_measures("leadership_20d_bm20", series, j)
        if ext is not None:
            scores.append(
                (ext, -w.signal_rs_score(series, j, b20.get(day), b60.get(day)), symbol)
            )
    return [row[2] for row in sorted(scores)]


def main():
    data, cross, sectors, membership, days = study.load(Path(sys.argv[1]))
    profiles = ("swing-growth-v3", "swing-growth-v4")
    baseline = {}
    alternate = {}
    for i, day in enumerate(cross[0]):
        if study.START <= day <= study.END:
            members = study.cohort(data, membership, day)
            baseline[day] = shared.rankings(data, cross, i, members, profiles=profiles)
            alternate[day] = {
                p: breakout_ranking(data, cross, i, members, p) for p in profiles
            }
            baseline[day]["regime"] = alternate[day]["regime"] = study.regime(
                cross, day
            )
    results = []
    for profile in profiles:
        for variant, ranks in [
            ("original", baseline),
            ("leadership_breakout", alternate),
        ]:
            counts = {
                "ranked_rows": sum(len(r[profile]) for r in ranks.values()),
                "signal_sessions": sum(bool(r[profile]) for r in ranks.values()),
            }
            for cost in (25, 50, 100):
                curve, _, ledger, metrics = controls.replay(
                    data,
                    cross[0],
                    ranks,
                    sectors,
                    profile,
                    study.START,
                    study.END,
                    cost,
                )
                metrics.update(
                    rotation.summary(curve, (study.END - study.START).days + 1)
                )
                results.append(
                    {
                        "profile": profile,
                        "variant": variant,
                        "bps": cost,
                        "signal_counts": counts,
                        "metrics": metrics,
                        "closed": len(ledger),
                        "regimes": regime_metrics.summarize(days, curve, cross),
                        "return_quality": return_quality.summarize(curve),
                    }
                )
    (study.HERE / "setup_ablation.json").write_text(
        json.dumps(
            {
                "status": "retrospective_exploratory_not_promotable",
                "setup": "leadership_20d_bm20",
                "data_sha256": study.META["sha256"],
                "source_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
