"""Isolated weak-market retention trial using frozen delivery controls."""

from pathlib import Path
from unittest.mock import patch

import delivery_costs
import delivery_small_add_study as study
import portfolio_research as research


def adjust(median, book, ranking, weights, sectors, veto):
    if median is None or median >= -2 or not weights:
        return weights
    kept = research.daily_rank_first_retention(book, ranking, weights, sectors, veto)
    return dict(list(kept.items())[: len(weights)])


def compare(
    engine,
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified,
    *,
    fee_context,
    **options,
):
    baseline, freeze, reference = study.freeze_study()
    days = panel[-1]
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    frozen, digest = engine.daily_switching_frozen_source()
    if (
        digest != baseline["control_sha256"]
        or [[str(d), *r] for d, r in regimes.items()]
        != frozen["decision_regime_evidence"]
    ):
        raise ValueError("regime evidence drifted")
    inputs = (
        panel,
        features,
        orders,
        actions,
        locks,
        blocked,
        marks,
        announced,
        cross,
        transfers,
        bonus,
        uncertain,
        verified,
    )
    schedule = engine.daily_rank_first_schedule(days)
    indexes = {day: i for i, day in enumerate(days)}
    results = []
    for extra in freeze["round_trip_stress_bps"]:
        for trial in (False, True):
            account = delivery_costs.DeliveryExecution(
                [], fee_context["security_ids"], extra_bps=extra
            )
            changed = []

            def review(day, book, weights, enabled=trial, events=changed):
                rank = rankings[indexes[day]]
                veto = set((announced or {}).get(day, ()))
                regime = regimes[day]
                native = engine.daily_chronology_weights(
                    regime, book, weights, rank, features[2], veto
                )
                if not enabled:
                    return native
                new = adjust(regime[-1], book, rank, native, features[2], veto)
                if list(new.items()) != list(native.items()):
                    events.append(str(day))
                return new

            row = study.replay_arm(
                engine,
                inputs,
                "bear_hold" if trial else "baseline",
                account,
                extra,
                review,
                schedule,
            )
            if not trial:
                expected = next(
                    r for r in baseline["results"] if r["delivery_extra_bps"] == extra
                )
                if any(
                    row[key] != expected[key]
                    for key in (
                        "nav_sha256",
                        "fills_sha256",
                        "metrics",
                        "components",
                        "ending_equity",
                        "valid",
                    )
                ):
                    raise ValueError("control mismatch")
            row["changed_review_count"] = len(changed)
            results.append(row)
            print(extra, row["arm"], row["valid"], flush=True)
    study.stable_json(
        engine.study.HERE / "delivery_bear_hold_v1.json",
        {
            "reference_freeze": reference,
            "runner": study.file_sha(Path(__file__)),
            "results": results,
        },
    )


def main():
    with patch.object(delivery_costs, "run_study", compare):
        research.run_historical_quote_recovery(
            Path.home() / "SwingTradingAIAssistantData",
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial="daily_delivery_replay",
        )


if __name__ == "__main__":
    main()
