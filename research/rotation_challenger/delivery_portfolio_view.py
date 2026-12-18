"""Aggregate hypothetical closing requests across all four daily allocations."""

from collections import Counter, defaultdict


def group(states, issuer):
    if len(states) != 4 or {s["sleeve"] for s in states} != {0, 5, 10, 15}:
        raise ValueError("missing or duplicate allocation")
    quantities = defaultdict(Counter)
    aliases = defaultdict(set)
    for state in states:
        sells, buys = state["pending"]
        book = state["book"]
        if any(q > book.get(s, 0) for s, q in sells.items()):
            raise ValueError("oversold allocation")
        for kind, orders in (
            ("held", book),
            ("sell", sells),
            ("buy", {s: r[0] for s, r in buys.items()}),
        ):
            for symbol, qty in orders.items():
                key = issuer(symbol)
                if not key or isinstance(qty, bool) or qty <= 0 or int(qty) != qty:
                    raise ValueError("invalid issuer or share count")
                aliases[key].add(symbol)
                quantities[key][kind] += int(qty)
    return quantities, aliases


def view(states, issuer):
    quantities, aliases = group(states, issuer)
    rows = {}
    for key, qty in quantities.items():
        held, buy, sell = qty["held"], qty["buy"], qty["sell"]
        if len(aliases[key]) != 1 or (buy and sell):
            rows[key] = {"action": "RECONCILE", "delta": None}
            continue
        if buy:
            action = "ADD" if held else "BUY"
        elif sell:
            action = "EXIT" if sell == held else "TRIM"
        else:
            action = "UNCHANGED"
        rows[key] = {
            "action": action,
            "held": held,
            "delta": buy - sell,
            "if_filled": held + buy - sell,
        }
    return rows


def count_close(states, issuer, tally):
    rows = view(states, issuer)
    tally["sessions"] += 1
    tally.update(r["action"] for r in rows.values())
    for state in states:
        sells, buys = state["pending"]
        for symbol in buys.keys() - state["book"].keys():
            tally["allocation_buy_" + rows[issuer(symbol)]["action"]] += 1
        for symbol, qty in sells.items():
            if qty == state["book"][symbol]:
                tally["allocation_exit_" + rows[issuer(symbol)]["action"]] += 1
