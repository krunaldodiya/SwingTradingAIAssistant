"""Account-level close intentions versus next open and actual closing inventory."""

from collections import Counter, defaultdict

from delivery_portfolio_view import group, view


def freeze(states):
    return [
        {
            "book": dict(s["book"]),
            "sleeve": s["sleeve"],
            "pending": tuple(map(dict, s["pending"])),
        }
        for s in states
    ]


def balance(before, after, orders, multipliers, transfers, tally):
    inventory = Counter(before)
    for name in inventory.keys() & multipliers.keys():
        inventory[name] *= multipliers[name]
        tally["unit_adjustments"] += 1
    for symbol, side, q in orders:
        if q <= 0 or side not in ("BUY", "SELL") or symbol in multipliers:
            raise ValueError("invalid execution")
        inventory[symbol] += q if side == "BUY" else -q
        if inventory[symbol] < 0:
            raise ValueError("negative position")
    for old, new in transfers.items():
        if inventory[old]:
            inventory[new] += inventory.pop(old)
            tally["transfers"] += 1
    if inventory != Counter(after):
        raise ValueError("closing inventory mismatch")
    tally["sleeve_checks"] += 1


def compare(plan, actual, qty, stats):
    for company in plan.keys() | actual.keys():
        row = plan.get(company, {"action": "UNCHANGED"})
        side = row["action"]
        buy, sell = actual[company]["BUY"], actual[company]["SELL"]
        if side == "RECONCILE":
            reason = (
                "opposed" if qty[company]["buy"] and qty[company]["sell"] else "aliases"
            )
            effect = (
                "both"
                if buy and sell
                else "buy"
                if buy
                else "sell"
                if sell
                else "neither"
            )
            stats[f"{reason}_{effect}"] += 1
        elif side == "UNCHANGED":
            if buy or sell:
                stats["other_sales" if not buy else "other_buys"] += 1
        else:
            delta = row["delta"]
            result = "different"
            if not buy and not sell:
                result = "unfilled"
            elif not (buy and sell) and delta == buy - sell:
                result = "exact"
            stats[f"{side}_{result}"] += 1


def reconcile(history, account, context, issuer):
    days = context[1][-1]
    fills = defaultdict(list)
    for day, _, symbol, side, quantity, _, _, phase in account["fills"]:
        fills[day, int(phase)].append((symbol, side, quantity))
    tally = Counter()
    for prior, day in zip(days[:-1], days[1:], strict=True):
        states = history[prior]

        def key(s, at=prior):
            return issuer(at, s)

        plan = view(states, key)
        qty, _ = group(states, key)
        end = {s["sleeve"]: s["book"] for s in history[day]}
        actual = defaultdict(Counter)
        for state in states:
            phase = state["sleeve"]
            orders = fills.pop((day, phase), [])
            balance(
                state["book"],
                end[phase],
                orders,
                context[5][0].get(day, {}),
                context[5][6].get(day, {}),
                tally,
            )
            for symbol, side, q in orders:
                identity = key(symbol)
                if not identity:
                    raise ValueError("missing identity")
                actual[identity][side] += q
                tally["fills"] += 1
        compare(plan, actual, qty, tally)
    if fills or tally["fills"] != len(account["fills"]):
        raise ValueError("unmatched fill")
    return tally
