"""Offline Rank-First Daily open reconstruction with explicit carry between sessions."""

from collections import Counter
from math import isfinite

import precommitted
from delivery_cash_carry import settle
from delivery_costs import DeliveryExecution


def prepare(state, day, previous, actions, bonuses):
    deferred = dict(previous.get("deferred", {}))
    restricted = {
        s: pair for s, pair in previous.get("restricted", {}).items() if day < pair[0]
    }
    for s in state["book"].keys() & actions.keys():
        if s in deferred:
            deferred[s] = int(deferred[s] * actions[s])
        if s in bonuses:
            listing, tradable = bonuses[s]
            if s in restricted or listing <= day or not 0 < tradable < actions[s]:
                raise ValueError("invalid bonus restriction")
            restricted[s] = (listing, state["book"][s] * (actions[s] - tradable))
    return deferred, restricted


def instructions(state, deferred, restricted, actions, locks, blocked, announced):
    book = state["book"]
    sells, buys = map(dict, state["pending"])
    for s in book.keys() & set(announced):
        sells[s] = book[s]
        buys.pop(s, None)
    for s, q in deferred.items():
        if q > book.get(s, 0):
            raise ValueError("deferred sale exceeds book")
        sells[s] = max(sells.get(s, 0), q)
        buys.pop(s, None)
    for s in set(locks) | set(actions):
        sells.pop(s, None)
        buys.pop(s, None)
    for s in blocked:
        buys.pop(s, None)
    result = {}
    for s, q in sells.items():
        if q <= 0 or q > book.get(s, 0) or s in buys:
            raise ValueError("invalid sale")
        free = book[s] - restricted.get(s, (None, 0))[1]
        if free < 0:
            raise ValueError("invalid restricted balance")
        if min(int(q), free) >= 1:
            result[s] = int(min(int(q), free))
    return result, buys


def execute(day, phase, sells, buys, opens, budget, deferred, execution):
    for name, q in sells.items():
        price = opens.get(name)
        filled = budget.take(day, name, "SELL", q, price) if price is not None else 0
        if filled:
            execution.fills.append(
                (day, "OPEN", name, "SELL", filled, price, 0, str(phase))
            )
        if filled < q:
            deferred[name] = q - filled
        else:
            deferred.pop(name, None)
    for name, (q, limit) in buys.items():
        if q <= 0 or int(q) != q or not isfinite(limit) or limit <= 0:
            raise ValueError("invalid reserved buy")
        price = opens.get(name)
        if price is None or price > limit:
            continue
        filled = budget.take(day, name, "BUY", q, price)
        if filled:
            execution.fills.append(
                (day, "OPEN", name, "BUY", filled, price, 0, str(phase))
            )


def project(states, day, carry, opens, ids, prior, extra, events):
    actions, locks, blocked, announced, transfers, bonuses = events
    if any(not isfinite(p) or p <= 0 for p in opens.values()):
        raise ValueError("invalid open")
    if set(carry) != {0, 5, 10, 15}:
        raise ValueError("missing carry")
    budget = precommitted.LiquidityBudget(prior, 0.005)
    execution = DeliveryExecution([], ids, extra_bps=extra)
    next_carry = {}
    for state in states:
        phase = state["sleeve"]
        deferred, restricted = prepare(state, day, carry[phase], actions, bonuses)
        sells, buys = instructions(
            state, deferred, restricted, actions, locks, blocked, announced
        )
        execute(day, phase, sells, buys, opens, budget, deferred, execution)
        for old, new in transfers.items():
            for ledger in (deferred, restricted):
                if old in ledger:
                    if new in ledger:
                        raise ValueError("conflicting successor")
                    ledger[new] = ledger.pop(old)
        next_carry[phase] = {"deferred": deferred, "restricted": restricted}
    for index in range(len(execution.fills)):
        execution.price_fill(index)
    result = settle(
        states, day, execution.fills, opens, ids, prior, extra, actions, transfers
    )
    return result, next_carry, execution.fills


def audit(history, account, context, extra):
    days = context[1][-1]
    data = context[1][0]
    carry = {k: {} for k in (0, 5, 10, 15)}
    fills = []
    stats = Counter()
    for prior, day in zip(days[:-1], days[1:], strict=True):
        states = history[prior]
        symbols = {
            s
            for state in states
            for side in (state["book"], *state["pending"])
            for s in side
        }
        opens = {
            s: data[s].bars[data[s].date_to_idx[day]].open
            for s in symbols
            if day in data[s].date_to_idx
        }
        events = tuple(context[5][i].get(day, {}) for i in (0, 1, 2, 4, 6, 7))
        result, carry, rows = project(
            states, day, carry, opens, context[8], context[7], extra, events
        )
        fills.extend(rows)
        for state in history[day]:
            cash, book = result[state["sleeve"]]
            if abs(cash - state["cash"]) > 1e-6 or book != state["book"]:
                raise ValueError(f"cash or inventory differs on {day}")
        stats["sessions"] += 1
        stats["fills"] += len(rows)
        stats["days_with_deferred"] += any(r["deferred"] for r in carry.values())
        stats["days_with_restricted"] += any(r["restricted"] for r in carry.values())
    # Frozen v3 groups by allocation only after all chronological fee accounting.
    fills.sort(key=lambda row: int(row[-1]))
    if fills != account["fills"]:
        raise ValueError("fill stream differs")
    stats["end_deferred"] = sum(len(r["deferred"]) for r in carry.values())
    return stats
