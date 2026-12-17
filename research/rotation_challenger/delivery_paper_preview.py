"""Offline parity check for an already filtered sleeve. Never writes a paper receipt."""

from decimal import Decimal

import delivery_costs as delivery
import portfolio_research as research


def preview(shortlist, industries, closes, holdings, cash, target_pct, *, extra_bps=0):
    if any(type(q) is not int or q <= 0 for q in holdings.values()):
        raise ValueError("unresolved paper holding")
    # Inherit the same caps, close validation and turnover buffer as the sealed preview.
    report = research.paper_sleeve_preview(
        shortlist, industries, closes, holdings, cash, target_pct, bps=0
    )
    execution = delivery.DeliveryExecution([], {}, extra_bps=extra_bps)
    planner = execution.planner(research.buffer.buffered_plan)
    requested = {}
    equity = cash + sum(q * closes[s] for s, q in holdings.items())
    sells, buys = planner(
        holdings,
        cash,
        dict.fromkeys(shortlist, target_pct / 1000),
        closes,
        equity,
        0,
        whole_shares=True,
        reserve_by_rank=True,
        requested=requested,
    )
    if report["reductions"] != [{"symbol": s, "shares": q} for s, q in sells.items()]:
        raise ValueError("delivery reductions diverged")
    remaining = Decimal(str(cash))
    additions = []
    for symbol, (qty, limit) in buys.items():
        cost = delivery.buy_total(Decimal(str(limit)), qty, execution.stress)
        remaining -= cost
        if remaining < 0:
            raise ValueError("reservation exceeded paper cash")
        additions.append(
            {
                "symbol": symbol,
                "shares": qty,
                "maximum_modeled_open_inr": limit,
                "maximum_reserved_inr": float(cost),
            }
        )
    report.pop("modeled_round_trip_bps")
    report.update(
        tariff=delivery.TARIFF,
        extra_round_trip_bps=extra_bps,
        shadow_only=True,
        additions=additions,
        cash_after_reservation_inr=float(remaining),
        cash_reserved_inr=float(Decimal(str(cash)) - remaining),
        unreserved_demand={
            s: q - buys.get(s, (0, None))[0]
            for s, (q, _) in requested.items()
            if q > buys.get(s, (0, None))[0]
        },
    )
    return report
