"""Isolated matched Angel One study of a minimum voluntary add notional."""

import hashlib
import json
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from math import isclose
from pathlib import Path
from unittest.mock import patch

import delivery_costs
import portfolio_research as research

THRESHOLD = Decimal(10_000)
NAME = "nifty500_daily_angel_one_small_add_v1"
BASELINE = "nifty500_daily_angel_one_delivery_v1.json"
BASELINE_SHA256 = "3f7012cc907c5e7697143aa15db8ba652d1c8dacd7bf0b274b719ccbe1ba1b9a"


def filter_small_adds(book, orders):
    """Split an already funded plan without resizing or replacing anything."""
    kept, skipped = {}, {}
    for symbol, (quantity, limit) in orders.items():
        under_minimum = quantity * Decimal(str(limit)) < THRESHOLD
        target = skipped if book.get(symbol, 0) > 0 and under_minimum else kept
        target[symbol] = (quantity, limit)
    return kept, skipped


class MinAddExecution(delivery_costs.DeliveryExecution):
    """Drop qualifying buys only after the original tariff planner has funded all slots."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.review = None
        self.review_audit = {}

    def planner(self, native):
        reserve = super().planner(native)

        def reserved_amount(orders):
            return sum(
                (
                    delivery_costs.buy_total(Decimal(str(limit)), quantity, self.stress)
                    for quantity, limit in orders.values()
                ),
                Decimal(0),
            )

        def plan(book, cash, weights, closes, equity, fee, limit_buffer=0.03, **kwargs):
            if self.review is None or self.review in self.review_audit:
                raise ValueError(
                    "minimum add requires one stamped funded plan per review"
                )
            sells, before = reserve(
                book, cash, weights, closes, equity, fee, limit_buffer, **kwargs
            )
            buys, skipped = filter_small_adds(book, before)
            self.review_audit[self.review] = {
                "cash": Decimal(str(cash)),
                "before_reserved": reserved_amount(before),
                "after_reserved": reserved_amount(buys),
                "skipped_reserved": reserved_amount(skipped),
                "skipped": skipped,
            }
            self.review = None
            return sells, buys

        return plan


def stable_json(path, data):
    text = json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n"
    try:
        with path.open("x") as output:
            output.write(text)
    except FileExistsError:
        if path.read_text() != text:
            raise ValueError(f"existing study evidence differs: {path.name}") from None
    return hashlib.sha256(text.encode()).hexdigest()


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_study():
    path = research.study.HERE / BASELINE
    if file_sha(path) != BASELINE_SHA256:
        raise ValueError("published Angel One delivery baseline digest differs")
    baseline = json.loads(path.read_bytes())
    sources = {
        Path(raw).name: file_sha(Path(raw))
        for raw in (
            delivery_costs.__file__,
            research.__file__,
            research.precommitted.__file__,
            research.buffer.__file__,
            research.utilization.__file__,
            __file__,
        )
    }
    if any(sources.get(name) != digest for name, digest in baseline["sources"].items()):
        raise ValueError("published Angel One execution sources differ")
    freeze = {
        "status": "predeclared_retrospective",
        "sources_sha256": sources,
        "baseline_sha256": BASELINE_SHA256,
        "flat_control_sha256": baseline["control_sha256"],
        "tariff": baseline["tariff"],
        "window": baseline["window"],
        "round_trip_stress_bps": [0, 25],
        "starting_cash_inr": 1_000_000,
        "minimum_add_limit_notional_inr": int(THRESHOLD),
        "threshold_applies_below_not_at_limit": True,
        "filter_stage": "after_funding_all_native_reservations_without_refunding_later_slots",
        "eligibility": "voluntary_BUY_of_security_already_held_in_the_reviewed_sleeve",
    }
    digest = stable_json(research.study.HERE / f"{NAME}_freeze.json", freeze)
    return baseline, freeze, digest


def audit_skipped(
    account, engine, panel, schedule, fills, plans, actions, locks, blocked, announced
):
    days = panel[-1]
    next_day = dict(zip(days[:-1], days[1:], strict=True))
    stamps = {(str(day), str(schedule[day])) for day in days}
    if account.review is not None or account.review_audit.keys() != stamps:
        raise ValueError(
            "filtered plans do not cover the complete daily review schedule"
        )
    filled = {
        (day, sleeve, name)
        for day, _, name, side, _, _, _, sleeve in fills
        if side == "BUY"
    }
    reservations = {
        (str(row["review"]), row["sleeve"]): row["reserved"] for row in plans
    }
    by_year = {}
    cutoff = max(day for day in days if day.year < days[-1].year)
    complete = Counter()
    total = Counter()
    for (review, sleeve), row in account.review_audit.items():
        if row["before_reserved"] - row["cash"] > Decimal("0.00000001") or abs(
            row["before_reserved"] - row["after_reserved"] - row["skipped_reserved"]
        ) > Decimal("0.00000001"):
            raise ValueError("skipped reserves failed close cash reconciliation")
        skips = row["skipped"]
        if any(symbol in reservations[review, sleeve] for symbol in skips):
            raise ValueError("filtered add survived in the evening reservation")
        review_day = date.fromisoformat(review)
        opening = next_day.get(review_day)
        after_cutoff = opening is None
        bucket = Counter(
            {
                "reviews": 1,
                "reviews_with_skips": bool(skips),
                "skipped_reservations": len(skips),
                "skipped_limit_notional_inr": sum(
                    qty * limit for qty, limit in skips.values()
                ),
                "unspent_reservation_inr": float(row["skipped_reserved"]),
            }
        )
        for name, (_, limit) in skips.items():
            if (opening, sleeve, name) in filled:
                raise ValueError("filtered add executed")
            veto = engine.precommitted.pullback_veto(
                opening, name, actions, locks, blocked, announced
            )
            status = (
                "after_cutoff"
                if after_cutoff
                else engine.precommitted.pullback_open(
                    panel[0][name], opening, limit, veto
                )[0]
            )
            bucket[
                "limit_and_known_checks_passed" if status == "filled" else status
            ] += 1
        year = by_year.setdefault(str(review_day.year), Counter())
        year.update(bucket)
        total.update(bucket)
        if review_day <= cutoff:
            complete.update(bucket)
    return {
        "full": dict(total),
        "complete_years": dict(complete),
        "by_review_year": by_year,
    }


def replay_arm(engine, inputs, strategy, account, extra, regime_weights, schedule):
    (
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
    ) = inputs
    days = panel[-1]
    plans, daily, yearly, reasons = [], [], [], []

    def review(day, book, weights):
        if strategy == "skip_small_adds":
            account.review = str(day), str(schedule[day])
        return regime_weights(day, book, weights)

    curve, fills = engine.matrix_account(
        panel,
        features,
        {},
        orders,
        "breadth_buffer",
        0,
        1_000_000,
        actions,
        locks,
        delivery_execution=account,
        entry_blocked=blocked,
        gap_marks=marks,
        announced_exits=announced,
        reserve_by_rank=True,
        whole_shares=True,
        position_transfers=transfers,
        bonus_trade_restrictions=bonus,
        selection_events=plans,
        review_schedule=schedule,
        rebalance_weights=review,
        fill_reasons=reasons,
    )
    engine.check_eq_chronology_fills(fills, verified, control_exits=False)
    review_checks = engine.audit_daily_rank_first_reviews(
        days, schedule, panel[0], plans, fills
    )
    metrics, _ = engine.summarize(
        panel,
        curve,
        fills,
        0,
        cross,
        share_actions=actions,
        gap_marks=marks,
        position_transfers=transfers,
        verified_close_marks=verified,
        daily_audit=daily,
        audit_rows=yearly,
    )
    if (
        account.cursor != len(fills)
        or not isclose(
            float(sum(account.components.values())),
            metrics["fees_inr"],
            abs_tol=0.01,
            rel_tol=0,
        )
        or any(
            not isclose(row["cash"] + row["invested"], nav, abs_tol=0.01, rel_tol=0)
            or row["cash"] < -0.01
            for row, nav in zip(daily, curve[1:], strict=True)
        )
    ):
        raise ValueError("daily delivery cash, marks or charges failed reconciliation")
    conflicts = engine.unresolved_positions_during_replay(
        days, fills, actions, uncertain, transfers
    )
    last_full = max(day for day in days if day.year < days[-1].year)
    stop = days.index(last_full) + 1
    prefix_fills = [fill for fill in fills if fill[0] <= last_full]
    complete, _ = engine.execution_closeout(
        (*panel[:-1], days[:stop]),
        curve[: stop + 1],
        prefix_fills,
        0,
        cross,
        actions,
        transfers,
        marks,
        verified,
    )
    complete_conflicts = engine.unresolved_positions_during_replay(
        days[:stop], prefix_fills, actions, uncertain, transfers
    )
    result = {
        "arm": strategy,
        "delivery_extra_bps": extra,
        "valid": not conflicts and not metrics["held_unpriced_sessions"],
        "unresolved": conflicts,
        "metrics": metrics,
        "nav_sha256": engine.paper_digest(curve),
        "fills_sha256": engine.paper_digest([[str(day), *row] for day, *row in fills]),
        "ending_equity": curve[-1],
        "net_profit_inr": curve[-1] - curve[0],
        "closing_cash_inr": daily[-1]["cash"],
        "minimum_cash": min(row["cash"] for row in daily),
        "recovery": engine.peak_drawdown_recovery(days, curve),
        "components": {key: float(value) for key, value in account.components.items()},
        "debit_groups": len(account.debits),
        "mixed_sides": sum(len(v) > 1 for v in account.sides.values()),
        "order_count": len(fills),
        "daily_review_checks": review_checks,
        "buy_frequency": engine.daily_buy_frequency(days, fills),
        "fill_reasons": dict(Counter(row[-1] for row in reasons)),
        "complete_years": {
            "window": [str(days[0]), str(last_full)],
            "metrics": complete,
            "valid": not complete_conflicts and not complete["held_unpriced_sessions"],
            "unresolved": complete_conflicts,
            "ending_equity": curve[stop],
            "closing_cash_inr": daily[stop - 1]["cash"],
            "net_profit_inr": curve[stop] - curve[0],
            "recovery": engine.peak_drawdown_recovery(days[:stop], curve[: stop + 1]),
        },
        "partial_2026": {
            **yearly[-2],
            "recovery": engine.peak_drawdown_recovery(days[stop:], curve[stop:]),
        },
        "by_calendar_year": yearly[:-1],
    }
    if strategy == "skip_small_adds":
        result["missed_adds"] = audit_skipped(
            account,
            engine,
            panel,
            schedule,
            fills,
            plans,
            actions,
            locks,
            blocked,
            announced,
        )
    return result


def run_study(
    baseline,
    freeze,
    freeze_sha,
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
    source, digest = engine.daily_switching_frozen_source()
    days = panel[-1]
    if (
        digest != baseline["control_sha256"]
        or list(map(str, (days[0], days[-1]))) != freeze["window"]
        or len(days) != source["sessions"]
        or source["capital_inr"] != freeze["starting_cash_inr"]
    ):
        raise ValueError("study calendar or reference capital changed")
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(day), *row] for day, row in regimes.items()] != source[
        "decision_regime_evidence"
    ]:
        raise ValueError(
            "study decision regime evidence differs from the verified delivery baseline"
        )
    indexes = {day: i for i, day in enumerate(days)}
    schedule = engine.daily_rank_first_schedule(days)

    def regime_weights(day, book, weights):
        return engine.daily_chronology_weights(
            regimes[day],
            book,
            weights,
            rankings[indexes[day]],
            features[2],
            set((announced or {}).get(day, ())),
        )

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
    results = []
    for extra in freeze["round_trip_stress_bps"]:
        for arm, execution in (
            ("baseline", delivery_costs.DeliveryExecution),
            ("skip_small_adds", MinAddExecution),
        ):
            account = execution([], fee_context["security_ids"], extra_bps=extra)
            row = replay_arm(
                engine, inputs, arm, account, extra, regime_weights, schedule
            )
            if arm == "baseline":
                expected = next(
                    r for r in baseline["results"] if r["delivery_extra_bps"] == extra
                )
                exact = (
                    "nav_sha256",
                    "fills_sha256",
                    "ending_equity",
                    "metrics",
                    "components",
                    "minimum_cash",
                    "order_count",
                    "mixed_sides",
                    "debit_groups",
                    "unresolved",
                    "valid",
                    "recovery",
                )
                differences = [
                    key
                    for key in exact
                    if engine.paper_digest(row[key])
                    != engine.paper_digest(expected[key])
                ]
                if differences:
                    raise ValueError(
                        f"Angel One {extra} bps frozen control differs: {differences}"
                    )
            results.append(row)
            print(
                f"Angel One {extra} bps stress {arm}: reconciled, valid={row['valid']}",
                flush=True,
            )
    result = {
        "status": "retrospective_research",
        "freeze_sha256": freeze_sha,
        "baseline_sha256": BASELINE_SHA256,
        "window": freeze["window"],
        "tariff": freeze["tariff"],
        "incomplete_years": [str(days[-1].year)],
        "results": results,
    }
    stable_json(engine.study.HERE / f"{NAME}.json", result)


def main(data_root):
    baseline, freeze, digest = freeze_study()

    def compare(engine, *args, **kwargs):
        return run_study(baseline, freeze, digest, engine, *args, **kwargs)

    with patch.object(delivery_costs, "run_study", compare):
        research.run_historical_quote_recovery(
            data_root,
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial="daily_delivery_replay",
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
