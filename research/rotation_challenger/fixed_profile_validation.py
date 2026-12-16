"""Continuous fixed-profile replay with nonoverlapping chronological score folds."""

import hashlib
import json
import sys
from pathlib import Path

import precommitted_controls
import regime_metrics
import rotation
import study

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared
from swing_trading_ai_assistant.historical_evaluation import strategy_report

PROFILE = shared.PROFILE


def score_folds(days, curve):
    """Slice an uninterrupted account. No reset or selection at fold boundaries."""
    if len(curve) != len(days) + 1:
        raise ValueError("equity and session lengths disagree")
    folds = []
    for year in sorted({day.year for day in days}):
        positions = [i for i, day in enumerate(days) if day.year == year]
        start, end = positions[0], positions[-1]
        first, last = days[start], days[end]
        folds.append(
            {
                "year": year,
                "first_session": first.isoformat(),
                "last_session": last.isoformat(),
                "complete_calendar_year": year < 2026,
                "sessions": len(positions),
                **rotation.summary(curve[start : end + 2], (last - first).days + 1),
            }
        )
    return folds


def main():
    data, cross, sectors, membership, all_days = study.load(Path(sys.argv[1]))
    ranks = {}
    for i, day in enumerate(cross[0]):
        if study.START <= day <= study.END:
            ranks[day] = shared.rankings(
                data, cross, i, study.cohort(data, membership, day), profiles=(PROFILE,)
            )
            ranks[day]["regime"] = study.regime(cross, day)
    runs = []
    for start in (study.START,):
        days = [day for day in all_days if day >= start]
        for bps in (25, 50, 100):
            curve, _, ledger, metrics = precommitted_controls.replay(
                data, cross[0], ranks, sectors, PROFILE, start, study.END, bps
            )
            runs.append(
                {
                    "start": start.isoformat(),
                    "bps": bps,
                    "metrics": metrics,
                    "folds": score_folds(days, curve),
                    "regimes": regime_metrics.summarize(days, curve, cross),
                    "closed_trade_count": len(ledger),
                }
            )
    code = [
        Path(shared.__file__),
        Path(strategy_report.__file__),
        Path(strategy_report.decision_identity.__file__),
        Path(strategy_report.fresh_universe.__file__),
        Path(shared.w.__file__),
        Path(precommitted_controls.__file__),
    ]
    payload = {
        "profile": PROFILE,
        "scheduled_decision_version": strategy_report.version(),
        "profile_config": shared.RULES,
        "profile_config_sha256": hashlib.sha256(
            json.dumps(shared.RULES, sort_keys=True, default=list).encode()
        ).hexdigest(),
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in code
        },
        "data_sha256": study.META["sha256"],
        "status": "insufficient_history_for_walk_forward",
        "missing_prehistory": "2009-2013 development, 2014 validation and preceding 252 sessions for a 2015-2024 scored window",
        "score_start": None,
        "score_end": None,
        "observed_end": str(study.END),
        "complete_score_years": 0,
        "partial_year": 2026,
        "execution": "prior close commitment, 3% limit, adjusted historical prices",
        "membership": "current cohort before retained 2021 snapshots, partial historical coverage",
        "safety": "historical live quote and event evidence unavailable; assumed eligible",
        "runs": runs,
    }
    (study.HERE / "fixed_profile_standard_2015.json").write_text(
        json.dumps(payload, indent=2, default=list) + "\n"
    )


if __name__ == "__main__":
    main()
