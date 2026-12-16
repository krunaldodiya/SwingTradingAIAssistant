"""Instrumented copy of scripts/replay_shared.py. Outputs verified against its original curve."""

from dataclasses import dataclass

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as s
from swing_trading_ai_assistant.historical_evaluation import walkforward_eval as w


@dataclass
class Holding:
    qty: int
    entry: float
    stop: float
    target: float
    start: int
    armed: bool = False
    sell: bool = False


def replay(data, days, ranks, sectors, profile, start, end, bps, capital=1_000_000.0):  # noqa: C901 - chronological execution ledger
    scale = 0.5 if profile == "defensive" else 1.0
    fee = bps / 20000
    equity = cash = capital
    portfolio = {}
    trades = []
    curve = [equity]
    invested = []
    gaps = 0
    history = []
    ledger = []
    entry_regime = {}

    for n, day in enumerate(days):
        if day < start or day > end:
            continue
        prior = days[n - 1]
        turnover = 0.0
        paid = 0.0
        if n and prior >= start:
            ranked = ranks[prior][profile]
            selected = s.decision(ranked, sectors, set(ranked), set(portfolio))[
                "shortlist"
            ]
            # No proceeds from this morning's sales or today's close used to size.
            for x in selected:
                series = data[x]
                i = series.date_to_idx[prior]
                if day not in series.date_to_idx:
                    continue
                price = series.bars[series.date_to_idx[day]].open
                stop = max(
                    min(b.low for b in series.bars[i - 9 : i + 1]),
                    price - w.DEFAULT_MAX_STOP_ATR * series.med_range20[i],
                )
                risk = price - stop
                if not 0.01 <= risk / price <= 0.15:
                    continue
                qty = int(
                    min(
                        equity * scale * s.RULES["risk_per_trade"] / 100 / risk,
                        equity * scale * s.RULES["max_position_pct"] / 100 / price,
                        cash / (price * (1 + fee)),
                    )
                )
                if qty < 1:
                    continue
                turnover += qty * price
                paid += qty * price * fee
                entry_regime[x] = ranks[prior].get("regime", "unclassified")
                cash -= qty * price * (1 + fee)
                portfolio[x] = Holding(
                    qty, price, stop, price + s.RULES["target_r"] * risk, n
                )
        market = 0.0
        for x, h in list(portfolio.items()):
            series = data[x]
            i = series.date_to_idx.get(day)
            if i is None:
                raise ValueError(f"Missing held bar {day} {x}")
            b = series.bars[i]
            if n > h.start and abs(b.close / series.bars[i - 1].close - 1) > 0.35:
                gaps += 1
            sale = (
                b.open
                if h.sell
                else s.fill_exit(b.open, b.high, b.low, h.stop, h.target)
            )
            if sale is not None:
                cash += h.qty * sale * (1 - fee)
                trades.append(h.qty * (sale * (1 - fee) - h.entry * (1 + fee)))
                turnover += h.qty * sale
                paid += h.qty * sale * fee
                if h.sell:
                    reason = "time" if n - h.start >= 35 else "trail"
                elif sale <= h.stop:
                    reason = "gap_stop" if b.open < h.stop else "stop"
                else:
                    reason = "target"
                ledger.append(
                    (
                        day,
                        reason,
                        entry_regime.pop(x),
                        n - h.start + 1,
                        trades[-1],
                        h.qty * (sale - h.entry),
                    )
                )
                del portfolio[x]
            else:
                market += h.qty * b.close
                h.armed |= b.high >= 2 * h.entry - h.stop
                h.sell = n - h.start + 1 >= s.RULES["max_hold"] or (
                    h.armed and b.close < min(v.low for v in series.bars[i - 15 : i])
                )
        if cash < -0.00001:
            raise ArithmeticError("negative cash")
        equity = cash + market * (1 - fee)
        history.append(
            (
                day,
                equity,
                turnover,
                paid,
                market * fee,
                sum(h.qty * h.entry for h in portfolio.values()),
                market,
            )
        )
        curve.append(equity)
        invested.append(market / (cash + market))
    loss = -sum(t for t in trades if t < 0)
    return (
        curve,
        history,
        ledger,
        s.metrics(curve, (end - start).days + 1)
        | {
            "closed": len(trades),
            "open": len(portfolio),
            "pf": round(sum(t for t in trades if t > 0) / loss, 2) if loss else None,
            "exposure": round(100 * sum(invested) / len(invested), 1),
            "large_moves": gaps,
        },
    )
