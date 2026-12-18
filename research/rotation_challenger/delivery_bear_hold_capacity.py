"""Replay the frozen bear-hold rule with the isolated delivery capacity v2."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from functools import partial
from math import isclose
from pathlib import Path
from unittest.mock import patch

import delivery_bear_hold
import delivery_costs
import delivery_reference_capacity as capacity
import portfolio_research as research
import precommitted
from delivery_reference_diagnostic import checksum

OUTPUT = capacity.HERE / "delivery_bear_hold_capacity_v2.json"
BEAR_RECEIPT = "delivery_bear_hold_v1.json"
CONTROL_RECEIPT = "delivery_reference_capacity_v2.json"
RECEIPTS = {
    BEAR_RECEIPT: "7e310291d55b1a2421c3ed07f2c306c1a533743c0f4677b6802d2a04f70a094f",
    CONTROL_RECEIPT: "a437f3e1e932d3910366ccbac0c0ef7e198526e9e83ede63a69ff7ecfb7bd3cc",
}


def frozen_receipts(original):
    paths = (original / BEAR_RECEIPT, capacity.HERE / CONTROL_RECEIPT)
    for path in paths:
        if checksum(path) != RECEIPTS[path.name]:
            raise ValueError(f"changed study receipt: {path.name}")
    bear, control = (json.loads(path.read_bytes()) for path in paths)
    if checksum(Path(delivery_bear_hold.__file__)) != bear["runner"]:
        raise ValueError("candidate decision source differs")
    for name, expected in control["versioned_source_sha256"].items():
        if checksum(capacity.HERE / name) != expected:
            raise ValueError(f"versioned execution source differs: {name}")
    return bear, control


def match_account(actual, expected):
    if any(actual[k] != expected[k] for k in ("nav_sha256", "fills_sha256", "metrics")):
        raise ValueError("matched delivery control or uncapped candidate differs")


def annual_balances(days, curve, fills, terminal):
    daily_flow = defaultdict(float)
    for day, _, _, side, quantity, price, fee, _ in fills:
        value = quantity * price
        daily_flow[day] += (value if side == "SELL" else -value) - fee
    cash = curve[0]
    rows = {}
    for i, (day, nav) in enumerate(zip(days, curve[1:], strict=True), start=1):
        cash += daily_flow.pop(day, 0)
        if i == len(days) or days[i].year != day.year:
            rows[str(day.year)] = {
                "through": str(day),
                "ending_nav_inr": nav,
                "ending_cash_inr": cash,
                "marked_holdings_inr": nav - cash,
            }
    if daily_flow or not isclose(
        cash, sum(row["cash_inr"] for row in terminal.values()), abs_tol=0.01, rel_tol=0
    ):
        raise ValueError("year-end cash does not reconcile to actual completed fills")
    return rows


def closing_queue(day, budget, terminal, raw, marks):
    """Mark queued shares at the cutoff without booking any sale or proceeds."""
    if budget is None:
        return None
    queued = defaultdict(float)
    checked = set()
    for order in budget.terminal:
        sleeve, symbol = order["sleeve"], order["symbol"]
        quantity = order["quantity"]
        key = sleeve, symbol
        if (
            date.fromisoformat(order["session"]) != day
            or key in checked
            or not 0 < quantity <= terminal[sleeve]["holdings"].get(symbol, 0)
        ):
            raise ValueError("deferred sale does not match live simulated holdings")
        checked.add(key)
        queued[symbol] += quantity
    basis = Counter()
    marked = 0.0
    for symbol, quantity in queued.items():
        series = raw[symbol]
        if day in series.date_to_idx:
            price = series.bars[series.date_to_idx[day]].close
            basis["same_day_eq_close"] += 1
        else:
            price = marks[day][symbol]
            basis["separately_verified_valuation_only_close"] += 1
        marked += quantity * price
    return {
        "through": str(day),
        "sleeve_orders": len(checked),
        "distinct_instruments": len(queued),
        "shares": sum(queued.values()),
        "marked_value_inr": marked,
        "mark_basis_by_instrument": dict(basis),
    }


def replay(
    engine,
    panel,
    features,
    orders,
    schedule,
    capital,
    cohort,
    extra,
    capped,
    inputs,
    security_ids,
    review,
    prior,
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
    terminal = {}
    fees = delivery_costs.DeliveryExecution([], security_ids, extra_bps=extra)
    budget = capacity.AuditedBudget(prior) if capped else None
    verified_marks = capacity.VerifiedMarks(marks, verified) if capped else marks
    try:
        curve, fills = engine.matrix_account(
            panel,
            features,
            {},
            orders,
            "breadth_buffer",
            0,
            capital,
            actions,
            locks,
            entry_blocked=blocked,
            gap_marks=verified_marks,
            announced_exits=announced,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            terminal_state=terminal,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            selection_events=[],
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=fees,
            delivery_capacity_v2=capped,
        )
    except capacity.UnverifiedMark as error:
        row = {
            "status": "INVALID_VALUATION",
            "first_unverified_close_encountered": str(error.day),
            "affected_instrument_sha256": error.instrument_sha256,
            "valuation_blocker": error.reason,
        }
    else:
        row = capacity.audit_run(
            engine,
            panel,
            curve,
            fills,
            fees,
            terminal,
            budget,
            (actions, cross, transfers, uncertain, verified, verified_marks),
        )
        if row["status"] == "VERIFIED":
            row["annual_balances"] = annual_balances(panel[-1], curve, fills, terminal)
            row["closing_queue"] = closing_queue(
                panel[-1][-1], budget, terminal, panel[0], verified_marks
            )
            if capped:
                row["capacity"].pop("liquidity_surcharge_inr")
    return {
        "cohort": cohort,
        "extra_round_trip_bps": extra,
        "cap_fraction": capacity.PARTICIPATION if capped else None,
        "participation_attempts": budget.counts() if budget is not None else None,
        **row,
    }


def retention_review(
    enabled,
    changed,
    engine,
    rankings,
    indexes,
    regimes,
    sectors,
    announced,
):
    def review(day, book, weights):
        rank = rankings[indexes[day]]
        veto = set((announced or {}).get(day, ()))
        regime = regimes[day]
        native = engine.daily_chronology_weights(
            regime, book, weights, rank, sectors, veto
        )
        if not enabled:
            return native
        adjusted = delivery_bear_hold.adjust(
            regime[-1], book, rank, native, sectors, veto
        )
        if list(adjusted.items()) != list(native.items()):
            changed.append(day)
        return adjusted

    return review


def compare(engine, panel, features, *inputs, fee_context, receipts, **options):
    bear, control = receipts
    frozen, digest = engine.daily_switching_frozen_source()
    days = panel[-1]
    if (
        digest != control["review_policy_sha256"]
        or len(days) != control["sessions"]
        or [str(days[0]), str(days[-1])] != control["window"]
        or control["cap_fraction"] != capacity.PARTICIPATION
    ):
        raise ValueError("changed baseline dates, policy or participation cap")
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(day), *row] for day, row in regimes.items()] != frozen[
        "decision_regime_evidence"
    ]:
        raise ValueError("changed decision regimes")
    schedule = engine.daily_rank_first_schedule(days)
    indexes = {day: i for i, day in enumerate(days)}
    prior = precommitted.prior_traded_value(panel[0], features[1][0])
    known_bear = {
        r["delivery_extra_bps"]: r for r in bear["results"] if r["arm"] == "bear_hold"
    }
    known_capped = {
        r["extra_round_trip_bps"]: r
        for r in control["results"]
        if r["cap_fraction"] == capacity.PARTICIPATION
    }
    results = []
    for extra in (0, 25):
        for cohort, capped in (
            ("bear_hold", False),
            ("original", True),
            ("bear_hold", True),
        ):
            changed = []
            review = retention_review(
                cohort == "bear_hold",
                changed,
                engine,
                rankings,
                indexes,
                regimes,
                features[2],
                inputs[4],
            )
            print(f"Running {cohort}, +{extra} bps, cap={capped}.", flush=True)
            row = replay(
                engine,
                panel,
                features,
                orders,
                schedule,
                frozen["capital_inr"],
                cohort,
                extra,
                capped,
                inputs,
                fee_context["security_ids"],
                review,
                prior,
            )
            row["changed_review_count"] = len(changed)
            if not capped or cohort == "original":
                if row["status"] != "VERIFIED":
                    raise ValueError("required comparator was not verified")
                expected = known_capped[extra] if capped else known_bear[extra]
                match_account(row, expected)
                if not capped and len(changed) != expected["changed_review_count"]:
                    raise ValueError("uncapped candidate rule activation differs")
            results.append(row)
            print(row["status"], flush=True)
    evidence = {
        "window": control["window"],
        "sessions": control["sessions"],
        "profile_receipts_sha256": RECEIPTS,
        "study_sha256": checksum(Path(__file__)),
        "execution_sha256": control["versioned_source_sha256"],
        "bear_hold_source_sha256": bear["runner"],
        "results": results,
    }
    with OUTPUT.open("x") as handle:
        json.dump(evidence, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")


def main(original_repo):
    original = original_repo.resolve(strict=True) / "research/rotation_challenger"
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    receipts = frozen_receipts(original)
    with (
        capacity.retained_index_evidence(original),
        patch.object(delivery_costs, "run_study", partial(compare, receipts=receipts)),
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
