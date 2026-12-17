"""Frozen 2021 cash start with delivery costs and the original absolute phase."""

import argparse
import json
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import patch

import delivery_costs
import delivery_small_add_study as study
import portfolio_research as research
from delivery_bear_hold import adjust

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "delivery_chronology_v1.json"
INDEX_EVIDENCE = {
    "official_nifty500_price.json": "235a05955323d974bad5f5a63b6beb5a5c7a5e133bd43652c55cde33467b678f",
    "official_nifty500_tri.json": "761de1ca2f2db35d6871a4f72849a40e3aaf6fd4b06fd5934a203e7793bbcf4c",
    "official_nifty500_special_session.json": "a9a4d195fefe0a303418ac47f20eced0b5b13263bde0c4b7925cb78079233845",
}


@contextmanager
def retained_index_evidence(original):
    """Supply only verified read-only inputs to the historical runner's fixed paths."""
    links = []
    try:
        for name, digest in INDEX_EVIDENCE.items():
            source = original / name
            link = HERE / name
            if study.file_sha(source) != digest:
                raise ValueError(f"original index evidence differs: {name}")
            if link.exists():
                if study.file_sha(link) != digest:
                    raise ValueError(f"local index evidence differs: {name}")
            else:
                link.symlink_to(source)
                links.append((link, source))
        yield
    finally:
        for link, source in links:
            if link.is_symlink() and link.readlink() == source:
                link.unlink()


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

    full = panel[-1]
    first = date(2021, 1, 1)
    days = [d for d in full if d >= first]
    panel = (*panel[:-1], days)
    features = (*features[:-1], days)
    schedule = engine.daily_chronology_schedule(full, days)
    ref = json.loads((HERE / "nifty500_daily_chronology_2021_v1.json").read_bytes())
    probe = delivery_costs.DeliveryExecution([], {}, chronology_days=full)
    if engine.delivery_review_schedule(probe, days) != schedule:
        raise ValueError("calendar mismatch")
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)

    if engine.paper_digest(orders) != ref["daily_native_targets_sha256"]:
        raise ValueError("daily decisions differ from frozen chronology")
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

    indexes = {d: i for i, d in enumerate(days)}

    def native(day, book, weights):
        return engine.daily_chronology_weights(
            regimes[day],
            book,
            weights,
            rankings[indexes[day]],
            features[2],
            set((announced or {}).get(day, ())),
        )

    def retain(day, book, weights):
        return adjust(
            regimes[day][-1],
            book,
            rankings[indexes[day]],
            native(day, book, weights),
            features[2],
            set((announced or {}).get(day, ())),
        )

    controls, results = [], []
    with patch.object(engine.study, "START", first):
        for bps in (25, 50):
            expected = next(
                r
                for r in ref["results"]
                if r["profile"] == "daily_sideways_bear_80" and r["bps"] == bps
            )
            curve, fills = engine.matrix_account(
                panel,
                features,
                {},
                orders,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                whole_shares=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                review_schedule=schedule,
                selection_events=[],
                rebalance_weights=native,
            )
            record = {
                "bps": bps,
                "nav_sha256": engine.paper_digest(curve),
                "fills_sha256": engine.paper_digest(
                    [[str(day), *row] for day, *row in fills]
                ),
            }
            if any(expected[k] != value for k, value in record.items()):
                raise ValueError(f"chronology reference drift at {bps} bps")
            controls.append(record)
        for extra in (0, 25):
            for label, rule in (("baseline", native), ("bear_hold", retain)):
                account = delivery_costs.DeliveryExecution(
                    [],
                    fee_context["security_ids"],
                    extra_bps=extra,
                    chronology_days=full,
                )
                row = study.replay_arm(
                    engine, inputs, label, account, extra, rule, schedule
                )
                if (
                    not row["valid"]
                    or not row["complete_years"]["valid"]
                    or row["mixed_sides"]
                    or any(fill[0] == first for fill in account.fills)
                ):
                    raise ValueError(f"invalid fresh account {label} {extra}")
                results.append(row)
    study.stable_json(
        OUTPUT,
        {
            "controls": controls,
            "results": results,
            "window": ref["window"],
            "true_unseen_years": 0,
            "complete_retrospective_years": 5,
            "absolute_daily_schedule_sha256": ref["absolute_daily_schedule_sha256"],
            "source_sha256": {
                name: study.file_sha(HERE / name)
                for name in (
                    "delivery_chronology.py",
                    "portfolio_research.py",
                    "delivery_costs.py",
                    "delivery_small_add_study.py",
                    "delivery_bear_hold.py",
                )
            },
        },
    )


def main(original_repo):
    original = original_repo.resolve(strict=True) / "research/rotation_challenger"
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        retained_index_evidence(original),
        patch.object(delivery_costs, "run_study", compare),
    ):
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
