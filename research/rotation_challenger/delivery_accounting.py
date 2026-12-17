"""Independent liquidation and participation checks for the daily delivery comparison."""

from collections import defaultdict
from decimal import Decimal
from math import isclose
from pathlib import Path
from unittest.mock import patch

import delivery_costs
import delivery_small_add_study as study
import portfolio_research as research
import precommitted


def liquidation_reserve(book, prices, sold, extra):
    """One hypothetical delivery sale per security. Unsettled fractions have no cash credit."""
    cost = Decimal(0)
    fractional = Decimal(0)
    for name, shares in book.items():
        price = Decimal(str(prices[name]))
        if shares < 0 or not price.is_finite() or price <= 0:
            raise ValueError("invalid held quantity or liquidation mark")
        qty = int(shares)
        fractional += (Decimal(str(float(shares))) - qty) * price
        if qty:
            value = qty * price
            cost += sum(
                delivery_costs.delivery_charges(
                    value, "SELL", debit=name not in sold, quantity=qty
                ).values()
            )
            cost += value * extra / 20000
    return float(cost), float(fractional)


def price_book(book, data, day, gaps, verified):
    prices = {}
    for symbol in book:
        series = data[symbol]
        if day in series.date_to_idx:
            prices[symbol] = series.bars[series.date_to_idx[day]].close
        elif symbol in (verified or {}).get(day, {}):
            prices[symbol] = gaps[day][symbol]
        else:
            raise ValueError("unverified close for held security")
    return prices


def group_fills(fills):
    grouped = defaultdict(list)
    for day, phase, name, side, qty, price, fee, _ in fills:
        if (
            phase != "OPEN"
            or side not in ("BUY", "SELL")
            or qty <= 0
            or int(qty) != qty
        ):
            raise ValueError("invalid delivery fill")
        grouped[day].append((name, side, qty, price, fee))
    return grouped


def apply_orders(book, basis, entries):
    sold = set()
    fees = flow = realized = 0.0
    for name, side, qty, price, fee in entries:
        fees += fee
        if side == "SELL":
            sold.add(name)
            if qty > book.get(name, 0):
                raise ValueError("sale exceeds settled book")
            allocated = basis[name] * qty / book[name]
            basis[name] -= allocated
            realized += qty * price - allocated
            book[name] -= qty
            flow += qty * price
            if not book[name]:
                del book[name], basis[name]
        else:
            book[name] = book.get(name, 0) + qty
            basis[name] = basis.get(name, 0) + qty * price
            flow -= qty * price
    return sold, fees, flow, realized


def closeout(days, data, curve, fills, extra, actions, transfers, gaps, verified):
    grouped = group_fills(fills)
    cash = curve[0]
    net = [cash]
    ledger = []
    book, basis = {}, {}
    prior_unrealized = prior_reserve = 0.0
    peak = cash
    for day, nav in zip(days, curve[1:], strict=True):
        for symbol, multiplier in (actions or {}).get(day, {}).items():
            if symbol in book:
                book[symbol] *= multiplier
        sold, fees, flow, realized = apply_orders(book, basis, grouped.pop(day, []))
        cash += flow - fees
        for old, new in (transfers or {}).get(day, {}).items():
            precommitted.transfer_position(book, old, new)
            precommitted.transfer_position(basis, old, new)
        prices = price_book(book, data, day, gaps, verified)
        invested = sum(book[name] * price for name, price in prices.items())
        if cash < -0.01 or not isclose(cash + invested, nav, abs_tol=0.01, rel_tol=0):
            raise ValueError("marked holdings and cash do not reconcile")
        reserve, fraction = liquidation_reserve(book, prices, sold, extra)
        net.append(nav - reserve - fraction)
        unrealized = invested - sum(basis.values())
        movement = unrealized - prior_unrealized
        reserve_change = reserve + fraction - prior_reserve
        peak = max(peak, net[-1])
        expected = net[-2] + realized + movement - fees - reserve_change
        if net[-1] <= 0 or abs(expected - net[-1]) > 0.01:
            raise ValueError("net change does not reconcile")
        ledger.append(
            [
                str(day),
                cash,
                invested,
                reserve,
                fraction,
                net[-1],
                net[-2],
                realized,
                movement,
                fees,
                reserve_change,
                peak,
                len(book),
            ]
        )
        prior_unrealized = unrealized
        prior_reserve = reserve + fraction
    if grouped:
        raise ValueError("orders outside scored window")
    return net, ledger


def audit_account(days, net, ledger, fills, reference):
    turnover = sum(qty * price for _, _, _, _, qty, price, _, _ in fills)
    participation = research.capacity_fill_audit(fills, reference, None, turnover)
    stop = max(i for i, day in enumerate(days, 1) if day.year < days[-1].year)

    def window(end):
        return {
            **research.rotation.summary(
                net[: end + 1], (days[end - 1] - days[0]).days + 1
            ),
            "through": str(days[end - 1]),
            "net_inr": net[end],
            "exit_fee_inr": ledger[end - 1][3],
            "holding_count": ledger[end - 1][12],
            "cash_inr": ledger[end - 1][1],
            "invested_inr": ledger[end - 1][2],
            "paid_fees_inr": sum(r[9] for r in ledger[:end]),
            "gross_realized_pnl_inr": sum(r[7] for r in ledger[:end]),
            "gross_unrealized_pnl_inr": sum(r[8] for r in ledger[:end]),
            "recovery": research.peak_drawdown_recovery(days[:end], net[: end + 1]),
        }

    return {
        "full": window(len(days)),
        "complete_years": window(stop),
        "daily_sha256": research.paper_digest(ledger),
        "daily_fields": [
            "date",
            "cash",
            "invested",
            "exit_fees",
            "fraction_excluded",
            "net",
            "opening_net",
            "realized",
            "unrealized_change",
            "paid_fees",
            "reserve_change",
            "peak",
            "holding_count",
        ],
        "daily": [[row[0], *(round(x, 8) for x in row[1:])] for row in ledger],
        "fractional_sessions": sum(row[4] > 1e-7 for row in ledger),
        "maximum_exit_fees": max(row[3] for row in ledger),
        "participation": participation,
    }


def verify_accounts(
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
    """Audit the immutable controls in an isolated offline invocation."""
    baseline, freeze, digest = study.freeze_study()
    reference = precommitted.prior_traded_value(panel[0], features[1][0])
    original = engine.matrix_account
    checks = []

    def measured(*args, **kwargs):
        curve, fills = original(*args, **kwargs)
        account = kwargs.get("delivery_execution")
        if account is not None:
            extra = int(account.stress * 20000)
            net, ledger = closeout(
                panel[-1],
                panel[0],
                curve,
                fills,
                extra,
                actions,
                transfers,
                marks,
                verified,
            )
            checks.append(
                {
                    "extra_round_trip_bps": extra,
                    **audit_account(panel[-1], net, ledger, fills, reference),
                }
            )
        return curve, fills

    with patch.object(engine, "matrix_account", measured):
        actual = delivery_costs.compare_accounts(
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
            fee_context=fee_context,
            **options,
        )
    if [row["extra_round_trip_bps"] for row in checks] != [
        0,
        25,
    ] or engine.paper_digest(actual["results"]) != engine.paper_digest(
        baseline["results"]
    ):
        raise ValueError("delivery results differ from published controls")
    study.stable_json(
        engine.study.HERE / "nifty500_daily_delivery_closeout_v1.json",
        {
            "study_freeze_sha256": digest,
            "baseline_sha256": freeze["baseline_sha256"],
            "audit_sha256": study.file_sha(Path(__file__)),
            "accounts": checks,
        },
    )


def audit(data_root):
    with patch.object(delivery_costs, "run_study", verify_accounts):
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
