"""Angel One NSE cash delivery sensitivity, tariff observed 2026-12-17.

https://www.angelone.in/exchange-transaction-charges
One call per executed order, after aggregating partial fills. DP is per
actual ISIN debit. No intraday netting, promotional pricing or income tax.
Retain unrounded estimates until reporting, not contract-note settlement.
"""

import hashlib
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

D = Decimal
ZERO = D(0)
TARIFF = "angel-one-nse-delivery-2026-12-17"


def delivery_charges(
    value: Decimal, side: str, *, debit: bool, quantity: int
) -> dict[str, Decimal]:
    if (
        side not in ("BUY", "SELL")
        or type(debit) is not bool
        or (side == "BUY" and debit)
    ):
        raise ValueError("invalid delivery side or debit")
    if not value.is_finite() or value <= 0:
        raise ValueError("positive executed order value required")
    brokerage = min(D(20), max(D(5), value * D("0.001")))
    if type(quantity) is not int or quantity < 1:
        raise ValueError("positive whole shares required")
    brokerage = min(brokerage, max(value * D("0.025"), quantity * D("0.25")))
    fees = {
        "brokerage": brokerage,
        "exchange": value * D("0.000030699"),
        "ipft": value * D("0.000000001"),
        "sebi": value * D("0.000001"),
        "demat": D(20 if debit else 0),
    }
    fees["gst"] = sum(fees.values()) * D("0.18")
    fees["stt"] = value * D("0.001")
    fees["stamp"] = value * D("0.00015") if side == "BUY" else D(0)
    return fees


def buy_total(price: Decimal, quantity: int, stress: Decimal = ZERO) -> Decimal:
    value = price * quantity
    return value * (1 + stress) + sum(
        delivery_charges(value, "BUY", debit=False, quantity=quantity).values()
    )


def reserve_delivery(
    cash: Decimal, limit: Decimal, requested: int, *, stress: Decimal = ZERO
) -> tuple[int, Decimal]:
    """Largest whole quantity within the original limit and unreserved cash."""
    if not (
        cash.is_finite()
        and cash >= 0
        and limit.is_finite()
        and limit > 0
        and type(requested) is int
        and requested >= 0
        and stress >= 0
    ):
        raise ValueError("invalid delivery reservation")
    low, high = 0, min(requested, int(cash / limit))
    while low < high:
        mid = (low + high + 1) // 2
        if buy_total(limit, mid, stress) <= cash:
            low = mid
        else:
            high = mid - 1
    return low, buy_total(limit, low, stress) if low else D(0)


def audit_delivery_orders(rows, bps):
    """Reprice frozen sleeve orders. Flag offsets rather than inferring intraday fills."""

    if bps not in (25, 50):
        raise ValueError("unknown reference cost")
    orders = set()
    observed = {}
    totals = Counter()
    original = turnover = D(0)
    sales = debits = 0
    for row in rows:
        key = date.fromisoformat(row["date"]), row["security_id"]
        side = row["side"]
        order = key, row["allocation"]
        if not key[1] or not order[1] or order in orders:
            raise ValueError("missing identity or ambiguous sleeve order")
        orders.add(order)
        sides = observed.setdefault(key, set())
        debit = side == "SELL" and side not in sides
        sides.add(side)
        sales += side == "SELL"
        debits += debit
        value = D(str(row["traded_value_inr"]))
        paid = D(str(row["original_fee_inr"]))
        shares = D(str(row["shares"]))
        if not shares.is_finite() or shares != int(shares):
            raise ValueError("fractional or invalid exchange quantity")
        fees = delivery_charges(value, side, debit=debit, quantity=int(shares))
        if not paid.is_finite() or abs(paid - value * bps / 20000) > D("0.0000001"):
            raise ValueError("reference fee mismatch")
        original += paid
        turnover += value
        totals.update(fees)
    if not orders:
        raise ValueError("missing evidence")
    return {
        "orders": len(orders),
        "sales": sales,
        "debit_groups": debits,
        "mixed_sides": sum(len(s) > 1 for s in observed.values()),
        "turnover": turnover,
        "reference": original,
        "components": dict(totals),
        "delivery": sum(totals.values()),
    }


class DeliveryExecution:
    """Process-local adapter for the daily-only, whole-share research replay.

    The native engine runs with zero proportional fees. Only its raw fills and
    daily marked equity are consumed. Reconstruct episode P&L from net fills.
    """

    def __init__(self, fills, security_ids, *, extra_bps=0, chronology_days=None):
        self.chronology_days = (
            None if chronology_days is None else tuple(chronology_days)
        )
        if extra_bps not in (0, 25):
            raise ValueError("unsupported extra round-trip stress")
        self.stress = D(extra_bps) / 20000
        self.fills = fills
        self.cursor = 0
        self.security_ids = security_ids
        self.debits = set()
        self.orders = set()
        self.sides = {}
        self.components = Counter()

    def planner(self, native):
        def plan(book, cash, weights, closes, equity, fee, limit_buffer=0.03, **kwargs):
            if (
                fee
                or not kwargs.get("whole_shares")
                or not kwargs.get("reserve_by_rank")
            ):
                raise ValueError(
                    "requires zero flat fee and daily whole-share rank priority"
                )
            requested = kwargs.setdefault("requested", {})
            sells, _ = native(
                book, cash, weights, closes, equity, fee, limit_buffer, **kwargs
            )
            budget = D(str(cash))
            buys = {}
            for symbol in weights:
                if symbol not in requested:
                    continue
                target, limit = requested[symbol]
                qty, amount = reserve_delivery(
                    budget, D(str(limit)), target, stress=self.stress
                )
                if qty:
                    budget -= amount
                    buys[symbol] = (qty, limit)
            return sells, buys

        return plan

    def price_fill(self, index):
        day, phase, name, side, qty, price, paid, sleeve = self.fills[index]
        key = day, self.security_ids[name]
        order = key, sleeve
        if phase != "OPEN" or paid or order in self.orders or int(qty) != qty:
            raise ValueError("invalid daily order")
        self.orders.add(order)
        self.sides.setdefault(key, set()).add(side)
        debit = side == "SELL" and key not in self.debits
        if debit:
            self.debits.add(key)
        value = D(str(price)) * int(qty)
        costs = delivery_charges(value, side, debit=debit, quantity=int(qty))
        costs["stress"] = value * self.stress
        self.components.update(costs)
        charge = float(sum(costs.values()))
        self.fills[index] = (day, phase, name, side, qty, price, charge, sleeve)
        return charge

    def executor(self, native):
        def execute(book, cash, sells, buys, opens, fee):
            if fee:
                raise ValueError("delivery rates cannot stack with flat fees")
            spent = 0.0
            charges = 0.0
            while self.cursor < len(self.fills):
                charge = self.price_fill(self.cursor)
                _, _, _, side, qty, price, _, _ = self.fills[self.cursor]
                if side == "BUY":
                    spent += qty * price + charge
                charges += charge
                self.cursor += 1
            if spent > cash + 1e-6:
                raise ValueError("delivery purchases require opening sale proceeds")
            cash, turnover = native(book, cash, sells, buys, opens, fee)
            if cash < charges - 1e-6:
                raise ValueError("delivery costs exceed available cash")
            return cash - charges, turnover

        return execute


def compare_accounts(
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
    """Reproduce flat controls before applying cash-aware charges on the same panel."""

    frozen, digest = engine.daily_switching_frozen_source()
    days = panel[-1]
    if (
        len(days) != frozen["sessions"]
        or [str(days[0]), str(days[-1])] != frozen["window"]
    ):
        raise ValueError("mismatched delivery calendar")
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    schedule = engine.daily_rank_first_schedule(days)
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(day), *row] for day, row in regimes.items()] != frozen[
        "decision_regime_evidence"
    ]:
        raise ValueError("changed regime evidence")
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

    results = []
    for bps, extra in ((25, None), (50, None), (0, 0), (0, 25)):
        fills = []
        account = DeliveryExecution(
            fills, fee_context["security_ids"], extra_bps=extra or 0
        )
        curve, fills = engine.matrix_account(
            panel,
            features,
            {},
            orders,
            "breadth_buffer",
            bps,
            frozen["capital_inr"],
            actions,
            locks,
            delivery_execution=account if extra is not None else None,
            entry_blocked=blocked,
            gap_marks=marks,
            announced_exits=announced,
            reserve_by_rank=True,
            whole_shares=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            selection_events=[],
            review_schedule=schedule,
            rebalance_weights=retain,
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
        common = [curve[0], *(row["cash"] + row["invested"] for row in daily)]
        if any(
            abs(rebuilt - original - row["invested"] * bps / 20000) > 0.01
            for rebuilt, original, row in zip(common[1:], curve[1:], daily, strict=True)
        ):
            raise ValueError("unmatched gross marks")
        hashes = {
            "nav_sha256": engine.paper_digest(curve),
            "fills_sha256": engine.paper_digest(
                [[str(day), *row] for day, *row in fills]
            ),
        }
        if extra is None:
            ref = next(
                r
                for r in frozen["results"]
                if r["arm"] == "daily_top20_sideways_bear_80" and r["bps"] == bps
            )
            if any(ref[k] != v for k, v in hashes.items()):
                raise ValueError("unmatched downside control")
        elif (
            account.cursor != len(fills)
            or abs(float(sum(account.components.values())) - metrics["fees_inr"]) > 0.01
        ):
            raise ValueError("unreconciled execution fees")
        conflicts = engine.unresolved_positions_during_replay(
            days, fills, actions, uncertain, transfers
        )
        results.append(
            {
                **hashes,
                "flat_round_trip_bps": bps,
                "delivery_extra_bps": extra,
                "metrics": metrics,
                "ending_equity": curve[-1],
                "gross_mark_after_paid_fees": {
                    **engine.rotation.summary(common, (days[-1] - days[0]).days + 1),
                    "ending_equity": common[-1],
                    "recovery": engine.peak_drawdown_recovery(days, common),
                },
                "order_count": len(fills),
                "minimum_cash": min(row["cash"] for row in daily),
                "recovery": engine.peak_drawdown_recovery(days, curve),
                "debit_groups": len(account.debits),
                "mixed_sides": sum(len(v) > 1 for v in account.sides.values()),
                "components": {k: float(v) for k, v in account.components.items()},
                "unresolved": conflicts,
                "valid": not conflicts and not metrics["held_unpriced_sessions"],
            }
        )
    return {
        "tariff": TARIFF,
        "control_sha256": digest,
        "window": frozen["window"],
        "results": results,
    }


def run_study(engine, *args, **kwargs):
    payload = compare_accounts(engine, *args, **kwargs)
    payload["sources"] = {
        Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
        for path in (
            __file__,
            engine.__file__,
            engine.precommitted.__file__,
            engine.buffer.__file__,
        )
    }
    path = engine.study.HERE / "nifty500_daily_angel_one_delivery_v1.json"
    content = json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n"
    try:
        with path.open("x") as stream:
            stream.write(content)
    except FileExistsError:
        if path.read_text() != content:
            raise ValueError("delivery results differ from existing evidence") from None
