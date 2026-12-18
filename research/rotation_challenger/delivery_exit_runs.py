"""Group consecutive EXIT plans for each issuer, without inferring fills from plans."""

from collections import Counter, defaultdict

from delivery_portfolio_view import group, view


def summarize(rows):
    stats = Counter()
    active = {}
    for day in rows:
        for issuer in active.keys() - day.keys():
            stats["interrupted"] += 1
            del active[issuer]
        for issuer, (result, reason) in day.items():
            length = active.get(issuer, 0) + 1
            kind = "first" if length == 1 else "retry"
            stats[kind + "_" + result] += 1
            stats["longest"] = max(stats["longest"], length)
            if result == "exact":
                active.pop(issuer, None)
            else:
                stats[kind + "_" + result + "_" + reason] += 1
                active[issuer] = length
    stats["open_at_end"] = len(active)
    if sum(stats["first_" + r] for r in ("exact", "different", "unfilled")) != (
        stats["first_exact"] + stats["retry_exact"] + stats["interrupted"] + len(active)
    ):
        raise ValueError("exit run imbalance")
    return stats


def evidence(context, day, symbol, clips):
    series = context[1][0].get(symbol)
    index = series.date_to_idx.get(day) if series is not None else None
    if (str(day), symbol) in clips:
        return "volume_clip"
    if index is None or not series.bars[index].open:
        return "no_open"
    return "other"


def outcomes(plan, symbols, actual, history, day, context, clips):
    row = {}
    for company, request in plan.items():
        if request["action"] != "EXIT":
            continue
        (symbol,) = symbols[company]
        executed = actual[company]
        if executed["BUY"]:
            raise ValueError("unexpected purchase during exit")
        sold = executed["SELL"]
        if sold == request["held"]:
            if any(s["book"].get(symbol, 0) for s in history[day]):
                raise ValueError("symbol still held after exact sale")
            row[company] = ("exact", None)
        else:
            row[company] = (
                "different" if sold else "unfilled",
                evidence(context, day, symbol, clips),
            )
    return row


def audit(history, account, context, issuer, reference):
    days = context[1][-1]
    clips = {(d, s) for d, s, _, _, _ in account["budget"].sell_attempts}
    fills = defaultdict(list)
    for d, _, s, side, q, *_ in account["fills"]:
        fills[d].append((s, side, q))
    rows = []
    for prior, day in zip(days[:-1], days[1:], strict=True):

        def key(symbol, at=prior):
            return issuer(at, symbol)

        plan = view(history[prior], key)
        _, symbols = group(history[prior], key)
        actual = defaultdict(Counter)
        for symbol, side, q in fills[day]:
            actual[key(symbol)][side] += q
        rows.append(outcomes(plan, symbols, actual, history, day, context, clips))
    result = summarize(rows)
    for state in ("exact", "different", "unfilled"):
        if (
            result["first_" + state] + result["retry_" + state]
            != reference["EXIT_" + state]
        ):
            raise ValueError("exit count mismatch")
    return result
