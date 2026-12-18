"""Isolate the predeclared weak-close reservation rule and verify engine compatibility."""

import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from math import isfinite
from pathlib import Path
from types import SimpleNamespace

import delivery_costs
import delivery_reference_capacity as capacity
import portfolio_research as research
import precommitted
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "delivery_weak_new_issuer_scope_v1.json"
CONTROL = HERE / "delivery_bear_hold_capacity_v2.json"
CONTROL_SHA = "1bbdefc60957327b32844e390eb68008dcae6b1ec1bf31e169a7c39226f8d3c8"
PRD_COMMIT = "09d6b295c205691915c3e87c0c9d04469e23129c"
CAP_SCOPE_ERROR = "delivery capacity v2 requires a daily whole-share sleeve"


def halve_new_reservations(
    states, review, reviewed_sleeve, median, issuer_at_close, stress
):
    """Return adjusted reservations only after checking all four closing allocations."""
    if {state["sleeve"] for state in states} != set(research.rotation.PHASES) or len(
        states
    ) != 4:
        raise ValueError("weak-close sizing requires all four closing allocations")
    source = next(state for state in states if state["sleeve"] == reviewed_sleeve)
    buys = source["pending"][1]
    if median is None:
        return buys.copy(), {"regime": "UNAVAILABLE", "halved": 0}
    if not isfinite(median):
        raise ValueError("invalid decision-close cohort median")
    if median >= -2 or not buys:
        return buys.copy(), {"regime": "WEAK" if median < -2 else "OTHER", "halved": 0}

    occupied, unknown = precommitted.issuer_retry_snapshot(
        states, review, issuer_at_close
    )
    if unknown:
        raise ValueError("weak-close issuer attribution is inconclusive")
    pending = Counter(
        issuer_at_close(review, symbol)
        for state in states
        for symbol in state["pending"][1]
    )
    adjusted = {}
    audit = Counter()
    released = Decimal(0)
    for name, (qty, limit) in buys.items():
        company = issuer_at_close(review, name)
        flags = occupied[company]
        if int(qty) != qty or qty < 1 or not isfinite(limit) or limit <= 0:
            raise ValueError("unsupported close reservation quantity or limit")
        if flags & {"held", "pending_sale"} or pending[company] > 1:
            adjusted[name] = (qty, limit)
            audit["existing_or_other_pending"] += 1
            continue
        half = int(qty) // 2
        price = Decimal(str(limit))
        reserved = delivery_costs.buy_total(price, int(qty), stress)
        remaining = (
            delivery_costs.buy_total(price, half, stress) if half else Decimal(0)
        )
        released += reserved - remaining
        audit["halved"] += 1
        audit["rounded_to_zero"] += half == 0
        audit["released_shares"] += int(qty) - half
        if half:
            adjusted[name] = (half, limit)
    return adjusted, {"regime": "WEAK", **audit, "released_cash_inr": str(released)}


def verify_synchronized_control(reference, synchronized):
    """Ignore fill ordering only; require the exact dated fees and exit evidence."""
    ref_curve, ref_fills, ref_exits = reference
    curve, fills, exits = synchronized
    if ref_curve != curve:
        raise ValueError("synchronized control daily NAV differs")
    if sorted(ref_fills) != sorted(fills):
        raise ValueError("synchronized control dated fills, sleeve or paid fees differ")
    if sorted(ref_exits) != sorted(exits):
        raise ValueError("synchronized control dated exit obligations differ")


def synthetic_fixture():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(8)]

    def series(source, price):
        return research.study.w.prepare_symbol_series(
            [
                research.study.w.DailyBar(day, price, price, price, price, 3000)
                for day in source
            ]
        )

    data = {
        "OLD": series(days[:4], 100),
        "NEXT": series(days[4:], 100),
        "OTHER": series(days, 50),
    }
    panel = data, (days,), {}, SimpleNamespace(), days
    orders = {
        i: {"breadth": {"OTHER": 0.1} if i in (0, 1, 2, 3) else {}}
        for i in range(len(days))
    }
    return panel, orders


def run_probe(extra, *, capped, synchronized):
    panel, orders = synthetic_fixture()
    days = panel[-1]
    fills, reasons, plans, decisions = [], [], [], []
    account = delivery_costs.DeliveryExecution(
        fills,
        {"OLD": "old-isin", "NEXT": "new-isin", "OTHER": "other-isin"},
        extra_bps=extra,
    )
    budget = capacity.AuditedBudget(lambda *_: 300_000) if capped else None
    try:
        curve = research.run_rotation(
            panel,
            orders,
            "breadth_buffer",
            0,
            fills,
            None,
            capital=400_000,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            fill_reasons=reasons,
            selection_events=plans,
            review_schedule=research.daily_rank_first_schedule(days),
            locked_symbols={days[4]: {"OLD", "NEXT"}},
            position_transfers={days[4]: {"OLD": "NEXT"}},
            delivery_execution=account,
            delivery_capacity_v2=capped,
            daily_issuer_audit=(lambda day, symbol: symbol, False, decisions)
            if synchronized
            else None,
        )
    except ValueError as error:
        if (
            not capped
            or not synchronized
            or str(error) != CAP_SCOPE_ERROR
            or fills
            or plans
            or decisions
            or budget.used
            or account.cursor
        ):
            raise
        return {"status": "BLOCKED_BEFORE_FIRST_CLOSE", "native_error": str(error)}
    if capped and synchronized:
        raise ValueError("recorded native scope blocker no longer applies")
    return curve, fills, reasons


def main():
    if checksum(CONTROL) != CONTROL_SHA:
        raise ValueError("frozen capped baseline evidence differs")
    source = json.loads(CONTROL.read_bytes())
    for name, digest in source["execution_sha256"].items():
        if checksum(HERE / name) != digest:
            raise ValueError(f"frozen execution source differs: {name}")
    rows = []
    for extra in (0, 25):
        uncapped = run_probe(extra, capped=False, synchronized=False)
        observed = run_probe(extra, capped=False, synchronized=True)
        verify_synchronized_control(uncapped, observed)
        capped = run_probe(extra, capped=True, synchronized=False)
        tagged = run_probe(extra, capped=True, synchronized=True)
        rows.append(
            {
                "extra_round_trip_bps": extra,
                "uncapped_synthetic_matched": True,
                "uncapped_synthetic_fill_order_changed": uncapped[1] != observed[1],
                "uncapped_synthetic_fills": len(uncapped[1]),
                "capped_unsynchronized_synthetic_fills": len(capped[1]),
                "capped_synchronized_synthetic": tagged,
                "historical_candidate": "UNSCORED",
            }
        )
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "predeclared_prd_commit": PRD_COMMIT,
                "matched_baseline_receipt_sha256": CONTROL_SHA,
                "diagnostic_sha256": checksum(Path(__file__)),
                "engine_sha256": source["execution_sha256"],
                "synthetic_scope_probes": rows,
            },
            handle,
            indent=2,
            sort_keys=True,
        )
        handle.write("\n")


if __name__ == "__main__":
    main()
