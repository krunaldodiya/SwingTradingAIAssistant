"""Offline settlement of verified simulated fills into the next review."""

from collections import Counter, defaultdict
from math import isfinite

import precommitted
from delivery_costs import DeliveryExecution
from delivery_fill_bridge import balance


def transfer(book, transfers):
    for old, new in transfers.items():
        if old in book:
            book[new] = book.get(new, 0) + book.pop(old)


def settle(
    states, day, fills, opens, security_ids, reference, extra, actions, transfers
):
    if [s["sleeve"] for s in states] != [0, 5, 10, 15]:
        raise ValueError("allocation order")
    pending = defaultdict(list)
    for row in fills:
        pending[row[-1]].append(row)
    execution = DeliveryExecution([], security_ids, extra_bps=extra)
    execute = execution.executor(precommitted.execute)
    capacity = precommitted.LiquidityBudget(reference, 0.005)
    result = {}
    for state in states:
        sleeve = state["sleeve"]
        book = dict(state["book"])
        cash = state["cash"]
        if not isfinite(cash) or cash < 0:
            raise ValueError("invalid carried cash")
        for s in set(actions) & book.keys():
            book[s] *= actions[s]
        sells, buys = {}, {}
        orders = pending.pop(str(sleeve), [])
        for row in orders:
            verify_fill(row, day, opens, state, actions, capacity)
            _, _, symbol, side, q, price, _, _ = row
            if side == "SELL":
                sells[symbol] = q
            else:
                buys[symbol] = (q, price)
            execution.fills.append((*row[:6], 0, row[7]))
        start = execution.cursor
        cash, _ = execute(book, cash, sells, buys, opens, 0)
        if execution.fills[start:] != orders:
            raise ValueError("fill fee mismatch")
        transfer(book, transfers)
        balance(
            state["book"], book, [r[2:5] for r in orders], actions, transfers, Counter()
        )
        result[sleeve] = (cash, book)
    if pending:
        raise ValueError("unknown allocation")
    return result


def verify_fill(row, day, opens, state, actions, capacity):
    date, kind, symbol, side, q, price, fee, _ = row
    if (
        date != day
        or kind != "OPEN"
        or symbol in actions
        or side not in ("BUY", "SELL")
        or not isfinite(price)
        or price <= 0
        or opens.get(symbol) != price
        or not isfinite(fee)
        or fee < 0
        or isinstance(q, bool)
        or int(q) != q
        or q <= 0
    ):
        raise ValueError("invalid simulated opening fill")
    if side == "BUY":
        allowed, limit = state["pending"][1].get(symbol, (0, 0))
        if q > allowed or price > limit:
            raise ValueError("outside buy reservation")
    elif q > state["book"].get(symbol, 0):
        raise ValueError("sale exceeds inventory")
    if capacity.take(day, symbol, side, q, price) != q:
        raise ValueError("capacity exceeded")


def audit(history, account, context, extra):
    days = context[1][-1]
    grouped = defaultdict(list)
    for fill in account["fills"]:
        grouped[fill[0]].append(fill)
    counts = Counter()
    for prior, day in zip(days[:-1], days[1:], strict=True):
        fills = grouped.pop(day, [])
        data = context[1][0]
        opens = {
            s: data[s].bars[data[s].date_to_idx[day]].open
            for s in {r[2] for r in fills}
        }
        result = settle(
            history[prior],
            day,
            fills,
            opens,
            context[8],
            context[7],
            extra,
            context[5][0].get(day, {}),
            context[5][6].get(day, {}),
        )
        for state in history[day]:
            cash, book = result[state["sleeve"]]
            if abs(cash - state["cash"]) > 1e-6 or book != state["book"]:
                raise ValueError("next close mismatch")
            counts["allocation_checks"] += 1
        counts["fill_days" if fills else "no_fill_days"] += 1
        counts["fills"] += len(fills)
    if grouped:
        raise ValueError("unmatched fills")
    return counts
