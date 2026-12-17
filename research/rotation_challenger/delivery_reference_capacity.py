"""Frozen daily delivery comparison with an account-wide 0.5% EQ participation cap."""

import json
from collections import defaultdict
from math import isclose
from pathlib import Path
from unittest.mock import patch

import delivery_costs
import delivery_reference_diagnostic as reference_audit
import portfolio_research as research
import precommitted

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "delivery_reference_capacity_v1.json"
PARTICIPATION = 0.005
TRANSFER_SCOPE_ERROR = "position transfers are scoped to the buffered research replay"


def transfer_blocker(error, budget, transfers):
    if budget is None or not transfers or str(error) != TRANSFER_SCOPE_ERROR:
        return None
    return {
        "status": "BLOCKED_NATIVE_TRANSFER_SCOPE",
        "native_error": str(error),
        "verified_transfer_sessions": sum(bool(rows) for rows in transfers.values()),
        "verified_transfer_events": sum(len(rows) for rows in transfers.values()),
        "first_verified_transfer": str(
            min(day for day, rows in transfers.items() if rows)
        ),
    }


class UnverifiedMark(Exception):
    def __init__(self, day):
        self.day = day
        super().__init__(str(day))


class VerifiedMarks(dict):
    """Admit existing separately verified closes only, without creating gap values."""

    def __init__(self, marks, verification):
        super().__init__(
            {
                day: VerifiedSession(day, marks.get(day, {}), observed)
                for day, observed in verification.items()
            }
        )

    def __missing__(self, day):
        raise UnverifiedMark(day)


class VerifiedSession(dict):
    def __init__(self, day, marks, observed):
        super().__init__({name: marks[name] for name in observed if name in marks})
        self.day = day

    def __missing__(self, symbol):
        raise UnverifiedMark(self.day)


class AuditedBudget(precommitted.LiquidityBudget):
    """Observe native clipping without making an execution decision."""

    def __init__(self, reference):
        super().__init__(reference, PARTICIPATION)
        self.missing = defaultdict(set)
        self.clipped = defaultdict(set)

    def take(self, day, symbol, side, quantity, price):
        filled = super().take(day, symbol, side, quantity, price)
        if filled < quantity:
            self.clipped[side].add((day, symbol))
        if self.reference(symbol, day) == 0:
            if filled:
                raise ValueError("positive fill without a reference")
            self.missing[side].add((day, symbol))
        return filled

    def counts(self):
        return {
            "clipped_instrument_days_by_side": {
                side: len(self.clipped[side]) for side in ("BUY", "SELL")
            },
            "missing_reference_instrument_days_by_side": {
                side: len(self.missing[side]) for side in ("BUY", "SELL")
            },
            "native_clipping_stats": dict(self.stats),
        }


def cash_reconciliation(fills, days, starting_equity, terminal):
    """Check cash separately for each sleeve before and after every traded open."""
    before = {sleeve: starting_equity / len(terminal) for sleeve in terminal}
    flows = defaultdict(lambda: [0.0, 0.0])
    for day, phase, _, side, qty, price, fee, sleeve in fills:
        if phase != "OPEN" or qty <= 0 or int(qty) != qty or fee <= 0:
            raise ValueError("invalid delivery execution in capacity account")
        if side == "BUY":
            flows[day, sleeve][0] += qty * price + fee
        elif side == "SELL":
            flows[day, sleeve][1] += qty * price - fee
        else:
            raise ValueError("invalid delivery side")
    lowest = min(before.values())
    for day in days:
        for sleeve, cash in before.items():
            buys, sales = flows.pop((day, sleeve), (0.0, 0.0))
            if buys > cash + 0.01:
                raise ValueError("opening sale proceeds were used for buys")
            before[sleeve] = cash - buys + sales
            lowest = min(lowest, before[sleeve])
    if flows or any(
        not isclose(cash, terminal[sleeve]["cash_inr"], abs_tol=0.01, rel_tol=0)
        for sleeve, cash in before.items()
    ):
        raise ValueError("terminal sleeve cash differs from actual fill cash flows")
    return lowest


def annual_metrics(days, curve):
    result = {}
    first = 0
    for end, day in enumerate(days, start=1):
        if end != len(days) and day.year == days[end].year:
            continue
        values = curve[first : end + 1]
        result[str(day.year)] = {
            "period_return_pct": 100 * (values[-1] / values[0] - 1),
            "drawdown_pct": -research.rotation.summary(values, len(values) - 1)["dd"],
            "first": str(days[first]),
            "last": str(day),
        }
        first = end
    return result


def audit_run(engine, panel, curve, fills, account, terminal, capacity, inputs):
    actions, cross, transfers, uncertain, verified, marks = inputs
    days = panel[-1]
    engine.check_eq_chronology_fills(fills, verified, control_exits=False)
    minimum_cash = cash_reconciliation(fills, days, curve[0], terminal)
    conflicts = engine.unresolved_positions_during_replay(
        days, fills, actions, uncertain, transfers
    )
    digest = {
        "nav_sha256": engine.paper_digest(curve),
        "fills_sha256": engine.paper_digest([[str(day), *row] for day, *row in fills]),
    }
    if conflicts:
        return {
            **digest,
            "status": "INVALID_ACTION_OR_IDENTITY",
            "conflict_days": sorted({day for day, _ in conflicts}),
            "conflict_instrument_days": len(set(conflicts)),
        }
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
    )
    if metrics["held_unpriced_sessions"]:
        return {
            **digest,
            "status": "INVALID_VALUATION",
            "unpriced_sessions": metrics["held_unpriced_sessions"],
        }
    if account.cursor != len(fills) or not isclose(
        float(sum(account.components.values())),
        metrics["fees_inr"],
        abs_tol=0.01,
        rel_tol=0,
    ):
        raise ValueError("charged delivery fees differ from actual fill fees")
    audit = None
    if capacity is not None:
        audit = engine.capacity_fill_audit(
            fills, capacity.reference, capacity, metrics["turnover_inr"]
        )
        if audit["traded_instrument_sessions_without_prior_reference"]:
            raise ValueError("capacity audit found a fill without a prior reference")
        audit["queued_exits_at_cutoff"] = {
            "sleeve_orders": len(capacity.terminal),
            "distinct_instruments": len({row["symbol"] for row in capacity.terminal}),
            "shares": sum(row["quantity"] for row in capacity.terminal),
        }
    complete = max(i for i, day in enumerate(days, 1) if day.year < days[-1].year)
    return {
        **digest,
        "status": "VERIFIED",
        "metrics": metrics,
        "total_fills": len(fills),
        "minimum_sleeve_cash_inr": minimum_cash,
        "ending_nav_inr": curve[-1],
        "ending_cash_inr": sum(row["cash_inr"] for row in terminal.values()),
        "recovery": engine.peak_drawdown_recovery(days, curve),
        "annual": annual_metrics(days, curve),
        "complete_years": engine.rotation.summary(
            curve[: complete + 1], (days[complete - 1] - days[0]).days + 1
        ),
        "capacity": audit,
    }


def compare(  # noqa: C901 - preserve matched account and typed failure reporting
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
    baseline, _ = reference_audit.references()
    frozen, frozen_hash = engine.daily_switching_frozen_source()
    days = panel[-1]
    if (
        frozen_hash != baseline["control_sha256"]
        or len(days) != frozen["sessions"]
        or [str(days[0]), str(days[-1])] != baseline["window"]
    ):
        raise ValueError("mismatched delivery calendar or strategy freeze")
    schedule = engine.daily_rank_first_schedule(days)
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(day), *row] for day, row in regimes.items()] != frozen[
        "decision_regime_evidence"
    ]:
        raise ValueError("changed decision regimes")
    indexes = {day: i for i, day in enumerate(days)}

    def retain(day, book, weights):
        return engine.daily_chronology_weights(
            regimes[day],
            book,
            weights,
            rankings[indexes[day]],
            features[2],
            set((announced or {}).get(day, ())),
        )

    prior = precommitted.prior_traded_value(panel[0], features[1][0])
    guard = VerifiedMarks(marks, verified)
    results = []
    for extra in (0, 25):
        expected = next(
            row for row in baseline["results"] if row["delivery_extra_bps"] == extra
        )
        for capped in (False, True):
            terminal = {}
            fee_book = delivery_costs.DeliveryExecution(
                [], fee_context["security_ids"], extra_bps=extra
            )
            budget = AuditedBudget(prior) if capped else None
            mark_source = guard if capped else marks
            print(
                f"Running {'capped' if capped else 'uncapped'} delivery at +{extra} bps.",
                flush=True,
            )
            try:
                curve, fills = engine.matrix_account(
                    panel,
                    features,
                    {},
                    orders,
                    "breadth_buffer",
                    0,
                    frozen["capital_inr"],
                    actions,
                    locks,
                    entry_blocked=blocked,
                    gap_marks=mark_source,
                    announced_exits=announced,
                    liquidity=budget,
                    reserve_by_rank=True,
                    whole_shares=True,
                    terminal_state=terminal,
                    position_transfers=transfers,
                    bonus_trade_restrictions=bonus,
                    selection_events=[],
                    review_schedule=schedule,
                    rebalance_weights=retain,
                    delivery_execution=fee_book,
                )
            except UnverifiedMark as error:
                if not capped:
                    raise
                row = {
                    "status": "INVALID_VALUATION",
                    "first_unverified_close_encountered": str(error.day),
                }
            except ValueError as error:
                row = transfer_blocker(error, budget, transfers)
                if row is None:
                    raise
            else:
                row = audit_run(
                    engine,
                    panel,
                    curve,
                    fills,
                    fee_book,
                    terminal,
                    budget,
                    (actions, cross, transfers, uncertain, verified, mark_source),
                )
            if not capped and (
                row["status"] != "VERIFIED"
                or any(
                    row[key] != expected[key] for key in ("nav_sha256", "fills_sha256")
                )
            ):
                raise ValueError("uncapped delivery control does not exactly match")
            results.append(
                {
                    "extra_round_trip_bps": extra,
                    "cap_fraction": PARTICIPATION if capped else None,
                    "attempts": budget.counts() if budget is not None else None,
                    **row,
                }
            )
            print(
                f"Result at +{extra} bps, capped={capped}: {row['status']}", flush=True
            )
    payload = {
        "window": baseline["window"],
        "sessions": len(days),
        "review_policy_sha256": frozen_hash,
        "frozen_receipts": reference_audit.BASELINES,
        "diagnostic_sha256": reference_audit.checksum(Path(__file__)),
        "cap_fraction": PARTICIPATION,
        "results": results,
    }
    with OUTPUT.open("x") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main():
    reference_audit.references()
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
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
