"""Isolated comparison of the original five-session and plain daily schedules."""

import argparse
import json
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from unittest.mock import patch

import delivery_costs as costs
import delivery_reference_capacity as capacity
import portfolio_research as research
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "nifty500_rank_first_daily_only_2026-12-17_v1.json"
OUTPUT = HERE / "delivery_schedule_bridge_v1.json"


def five_execution(
    engine,
    expected,
    grid,
    plan,
    delivery_execution,
    bps,
    model,
    fills,
    review_schedule,
    days,
):
    if (
        delivery_execution is not expected
        or bps
        or model != "breadth_buffer"
        or fills is not expected.fills
        or review_schedule is not None
        or list(days) != list(grid)
    ):
        raise ValueError("outside exact five-session delivery comparison")
    return expected.planner(plan), expected.executor(engine.precommitted.execute)


def match(row, ref):
    if (
        not row["valid"]
        or not ref["valid"]
        or any(row[k] != ref[k] for k in ("nav_sha256", "fills_sha256"))
    ):
        raise ValueError("saved daily balances or fills differ")


def account(
    engine, panel, features, inputs, ids, orders, schedule, capital, bps, extra
):
    (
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
    ) = inputs
    days = panel[-1]
    book = costs.DeliveryExecution([], ids, extra_bps=extra or 0)
    override = nullcontext()
    if schedule is None and extra is not None:
        override = patch.object(
            engine, "rotation_execution", partial(five_execution, engine, book, days)
        )
    with override:
        curve, fills = engine.matrix_account(
            panel,
            features,
            {},
            orders,
            "breadth_buffer",
            bps,
            capital,
            actions,
            locks,
            delivery_execution=book if extra is not None else None,
            entry_blocked=blocked,
            gap_marks=marks,
            announced_exits=announced,
            reserve_by_rank=True,
            whole_shares=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            selection_events=[],
            review_schedule=schedule,
        )
    engine.check_eq_chronology_fills(fills, verified, control_exits=False)
    daily = []
    metrics, _ = engine.summarize(
        panel,
        curve,
        fills,
        bps,
        cross,
        share_actions=actions,
        gap_marks=marks,
        position_transfers=transfers,
        verified_close_marks=verified,
        daily_audit=daily,
    )
    for row, nav in zip(daily, curve[1:], strict=True):
        if (
            row["cash"] < -0.01
            or abs(row["cash"] + row["invested"] * (1 - bps / 20000) - nav) > 0.01
        ):
            raise ValueError("cash or holdings mismatch")
    if extra is not None and (
        book.cursor != len(fills)
        or abs(float(sum(book.components.values())) - metrics["fees_inr"]) > 0.01
        or any(len(v) > 1 for v in book.sides.values())
    ):
        raise ValueError("fee reconciliation or mixed sides")
    if metrics["held_unpriced_sessions"] or engine.unresolved_positions_during_replay(
        days, fills, actions, uncertain, transfers
    ):
        raise ValueError("unresolved event or price")
    return {
        "valid": True,
        "flat_bps": bps,
        "extra_bps": extra,
        "metrics": metrics,
        "ending": curve[-1],
        "orders": len(fills),
        "recovery": engine.peak_drawdown_recovery(days, curve),
        "nav_sha256": engine.paper_digest(curve),
        "fills_sha256": engine.paper_digest([[str(day), *row] for day, *row in fills]),
    }


def compare(engine, panel, features, *inputs, fee_context, **_):
    ref = json.loads(SOURCE.read_bytes())
    days = panel[-1]
    if len(days) != ref["sessions"] or [str(days[0]), str(days[-1])] != ref["window"]:
        raise ValueError("calendar mismatch")
    native, _ = engine.rank_first_order_provenance(features, panel[0])
    daily, _ = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    if any(daily[i] != order for i, order in native.items()):
        raise ValueError("common close rankings differ")
    results = []
    for bps, extra in ((25, None), (50, None), (0, 0), (0, 25)):
        for arm, orders, schedule in [
            ("native_five_session", native, None),
            ("daily", daily, engine.daily_rank_first_schedule(days)),
        ]:
            print(arm, bps, extra, flush=True)
            row = account(
                engine,
                panel,
                features,
                inputs,
                fee_context["security_ids"],
                orders,
                schedule,
                ref["capital_inr"],
                bps,
                extra,
            )
            if extra is None:
                match(
                    row,
                    next(
                        r for r in ref["results"] if r["bps"] == bps and r["arm"] == arm
                    ),
                )
            results.append({"arm": arm, **row})
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "window": ref["window"],
                "source": checksum(SOURCE),
                "runner": checksum(Path(__file__)),
                "engine": checksum(Path(engine.__file__)),
                "costs": checksum(Path(costs.__file__)),
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    folder = (
        parser.parse_args().original_repo.resolve(strict=True)
        / "research/rotation_challenger"
    )
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        capacity.retained_index_evidence(folder),
        patch.object(costs, "run_study", compare),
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
