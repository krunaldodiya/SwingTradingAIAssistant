"""Instrument-wide flat-to-flat accounting, grouping simultaneous fills."""

from collections import defaultdict


def aggregate(fills, marks, fee_rate, starting_equity=1_000_000):  # noqa: C901 - explicit portfolio accounting
    groups = defaultdict(list)
    cash = starting_equity
    for day, phase, symbol, side, qty, price, fee, sleeve in fills:
        if (
            qty <= 0
            or price <= 0
            or fee < 0
            or side not in ("BUY", "SELL")
            or phase not in ("OPEN", "INTRADAY")
        ):
            raise ValueError("invalid fill")
        groups[(day, phase, symbol)].append((side, qty, price, fee, sleeve))
        cash += (-qty * price - fee) if side == "BUY" else (qty * price - fee)
    books = {}
    trips = []
    realized_total = 0.0
    ordered = sorted(groups, key=lambda k: (k[0], 0 if k[1] == "OPEN" else 1, k[2]))
    for day, phase, symbol in ordered:
        rows = groups[day, phase, symbol]
        buys = sum(q for side, q, _, _, _ in rows if side == "BUY")
        sells = sum(q for side, q, _, _, _ in rows if side == "SELL")
        buy_cost = sum(q * p + fee for side, q, p, fee, _ in rows if side == "BUY")
        sale_proceeds = sum(
            q * p - fee for side, q, p, fee, _ in rows if side == "SELL"
        )
        q, basis, episode, start = books.get(symbol, (0, 0.0, 0.0, day))
        net = buys - sells
        if q + net < 0:
            raise ValueError("aggregate short position")
        if net > 0:
            basis += buy_cost - sale_proceeds
            q += net
        elif net < 0:
            sold = -net
            if q == 0:
                raise ValueError("sale from flat position")
            allocated = basis * sold / q
            profit = sale_proceeds - buy_cost - allocated
            basis -= allocated
            q -= sold
            realized_total += profit
            episode += profit
        else:
            if q == 0 and rows:
                raise ValueError("simultaneous transfer without an existing holding")
            basis += buy_cost - sale_proceeds
        if q == 0:
            if abs(basis) > 1e-6:
                raise ValueError("nonzero basis after close")
            trips.append(
                {
                    "symbol": symbol,
                    "entry": start.isoformat(),
                    "exit": day.isoformat(),
                    "net_pnl": episode,
                }
            )
            books.pop(symbol, None)
        else:
            books[symbol] = (q, basis, episode, start)
    unrealized = 0.0
    opened = []
    for symbol, (qty, basis, episode, start) in sorted(books.items()):
        if symbol not in marks:
            raise ValueError("missing final holding mark")
        value = qty * marks[symbol] * (1 - fee_rate)
        unrealized += value - basis
        opened.append(
            {
                "symbol": symbol,
                "quantity": qty,
                "basis": basis,
                "estimated_liquidation_value": value,
                "partial_realized": episode,
                "entry": start.isoformat(),
            }
        )
    nav = cash + sum(row["estimated_liquidation_value"] for row in opened)
    bridge = starting_equity + realized_total + unrealized
    if abs(nav - bridge) > 0.01:
        raise ValueError("wealth bridge does not reconcile")
    return {
        "cash": cash,
        "nav": nav,
        "realized_pnl": realized_total,
        "unrealized_pnl": unrealized,
        "round_trips": trips,
        "open_positions": opened,
        "bridge_error": nav - bridge,
    }
