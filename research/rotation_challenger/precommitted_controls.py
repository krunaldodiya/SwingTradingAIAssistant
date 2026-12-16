"""Instrumented copy of scripts/replay_shared.py. Outputs verified against its original curve."""

from dataclasses import dataclass

from precommitted import transfer_position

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
    partial_pnl: float = 0.0
    partial_gross: float = 0.0


def successor_trailing_lows(features, data, old, new, previous, day):
    old_idx = data[old].date_to_idx[previous]
    new_idx = data[new].date_to_idx[day]
    old_scale = features[old].bars[old_idx].close / data[old].bars[old_idx].close
    new_scale = features[new].bars[new_idx].close / data[new].bars[new_idx].close
    return [
        bar.low * new_scale / old_scale
        for bar in features[old].bars[max(0, old_idx - 14) : old_idx + 1]
    ]


def trailing_floor(series, index, predecessor_lows):
    lows = [bar.low for bar in series.bars[max(0, index - 15) : index]]
    if predecessor_lows and index < 15:
        lows = predecessor_lows[-(15 - index) :] + lows
    return min(lows)


def replay(  # noqa: C901 - chronological portfolio simulation
    data,
    days,
    ranks,
    sectors,
    profile,
    start,
    end,
    bps,
    capital=1_000_000.0,
    fills=None,
    diagnostics=None,
    share_actions=None,
    feature_data=None,
    locked_symbols=None,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
    position_transfers=None,
    bonus_trade_restrictions=None,
):
    features = data if feature_data is None else feature_data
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
    inherited_lows = {}
    restricted = {}

    for n, day in enumerate(days):
        if day < start or day > end:
            continue
        restricted = {
            symbol: detail for symbol, detail in restricted.items() if day < detail[0]
        }
        prior = days[n - 1]
        today_actions = (share_actions or {}).get(day, {})
        locked = (locked_symbols or {}).get(day, ())
        ineligible = (entry_blocked or {}).get(day, ())
        scheduled_exit = (announced_exits or {}).get(day, frozenset())
        turnover = 0.0
        paid = 0.0
        if n and prior >= start:
            ranked = ranks[prior][profile]
            selected = s.decision(ranked, sectors, set(ranked), set(portfolio))[
                "shortlist"
            ]
            if diagnostics is not None:
                diagnostics.append(
                    (
                        prior,
                        "portfolio",
                        "SIGNAL",
                        len(ranked),
                        len(selected),
                        len(portfolio),
                        0.0,
                    )
                )
            # Commit integer quantities and cash at the prior close. Use a
            # 3% buy limit and the limit price to bound position and stop risk.
            reservations = cash
            plans = []
            for x in selected:
                series = data[x]
                i = series.date_to_idx[prior]
                close = series.bars[i].close
                limit = close * 1.03
                feature = features[x]
                ratio = feature.bars[i].close / close
                stop = max(
                    min(bar.low for bar in feature.bars[i - 9 : i + 1]) / ratio,
                    close - w.DEFAULT_MAX_STOP_ATR * feature.med_range20[i] / ratio,
                )
                risk = limit - stop
                if not 0.01 <= risk / limit <= 0.15:
                    continue
                qty = int(
                    min(
                        equity * scale * s.RULES["risk_per_trade"] / 100 / risk,
                        equity * scale * s.RULES["max_position_pct"] / 100 / limit,
                        reservations / (limit * (1 + fee)),
                    )
                )
                if qty < 1:
                    continue
                reservations -= qty * limit * (1 + fee)
                plans.append((x, qty, limit, stop))
            if diagnostics is not None:
                diagnostics.append(
                    (prior, "portfolio", "PLAN", len(selected), len(plans), 0, 0.0)
                )
            for x, planned_qty, limit, stop in plans:
                if (
                    x in today_actions
                    or x in locked
                    or x in ineligible
                    or x in scheduled_exit
                ):
                    continue
                series = data[x]
                if day not in series.date_to_idx:
                    if diagnostics is not None:
                        diagnostics.append(
                            (day, "portfolio", "MISSING_OPEN", 1, 0, 0, 0.0)
                        )
                    continue
                price = series.bars[series.date_to_idx[day]].open
                if price > limit or price <= stop:
                    if diagnostics is not None:
                        diagnostics.append(
                            (day, "portfolio", "GAP_OR_STOP_REJECT", 1, 0, 0, 0.0)
                        )
                    continue
                qty = (
                    planned_qty
                    if liquidity is None
                    else liquidity.take(day, x, "BUY", planned_qty, price)
                )
                if qty == 0:
                    continue
                risk = price - stop
                turnover += qty * price
                paid += qty * price * fee
                entry_regime[x] = ranks[prior].get("regime", "unclassified")
                cash -= qty * price * (1 + fee)
                if fills is not None:
                    fills.append(
                        (
                            day,
                            "OPEN",
                            x,
                            "BUY",
                            qty,
                            price,
                            qty * price * fee,
                            "portfolio",
                        )
                    )
                portfolio[x] = Holding(
                    qty, price, stop, price + s.RULES["target_r"] * risk, n
                )
        market = 0.0
        for x, h in list(portfolio.items()):
            multiplier = today_actions.get(x)
            if multiplier is not None:
                restriction = (bonus_trade_restrictions or {}).get(day, {}).get(x)
                if restriction is not None:
                    listed, tradable_per_old = restriction
                    if (
                        listed <= day
                        or not 0 < tradable_per_old < multiplier
                        or x in restricted
                    ):
                        raise ValueError(
                            "invalid control bonus quantity or listing date"
                        )
                    restricted[x] = (listed, h.qty * (multiplier - tradable_per_old))
                h.qty *= multiplier
                h.entry /= multiplier
                h.stop /= multiplier
                h.target /= multiplier
                if liquidity is None:
                    h.sell = False
            successor = (position_transfers or {}).get(day, {}).get(x)
            if successor is not None:
                if x not in locked or successor not in locked or multiplier is not None:
                    raise ValueError(
                        "successor transition requires both raw codes locked and a separate split"
                    )
                inherited_lows[successor] = successor_trailing_lows(
                    features, data, x, successor, prior, day
                )
                transfer_position(portfolio, x, successor)
                transfer_position(entry_regime, x, successor)
                transfer_position(restricted, x, successor)
                successor_index = data[successor].date_to_idx[day]
                successor_bar = data[successor].bars[successor_index]
                successor_features = features[successor]
                market += h.qty * successor_bar.close
                h.armed |= successor_bar.high >= 2 * h.entry - h.stop
                h.sell = (
                    h.sell
                    or n - h.start + 1 >= s.RULES["max_hold"]
                    or (
                        h.armed
                        and successor_features.bars[successor_index].close
                        < trailing_floor(
                            successor_features,
                            successor_index,
                            inherited_lows[successor],
                        )
                    )
                )
                continue
            series = data[x]
            i = series.date_to_idx.get(day)
            if i is None:
                if gap_marks is None:
                    raise ValueError(f"Missing held bar {day} {x}")
                market += h.qty * gap_marks[day][x]
                h.sell = True
                continue
            b = series.bars[i]
            if n > h.start and abs(b.close / series.bars[i - 1].close - 1) > 0.35:
                gaps += 1
            exit_at_open = h.sell or x in scheduled_exit
            sale = (
                None
                if multiplier is not None or x in locked
                else b.open
                if exit_at_open
                else s.fill_exit(b.open, b.high, b.low, h.stop, h.target)
            )
            if sale is not None:
                available = h.qty - restricted.get(x, (day, 0))[1]
                sold = (
                    available
                    if liquidity is None
                    else liquidity.take(day, x, "SELL", available, sale)
                )
                if not sold:
                    market += h.qty * b.close
                    h.sell = True
                    continue
                if fills is not None:
                    phase = (
                        "OPEN"
                        if exit_at_open or b.open <= h.stop or b.open >= h.target
                        else "INTRADAY"
                    )
                    fills.append(
                        (
                            day,
                            phase,
                            x,
                            "SELL",
                            sold,
                            sale,
                            sold * sale * fee,
                            "portfolio",
                        )
                    )
                cash += sold * sale * (1 - fee)
                turnover += sold * sale
                paid += sold * sale * fee
                h.partial_pnl += sold * (sale * (1 - fee) - h.entry * (1 + fee))
                h.partial_gross += sold * (sale - h.entry)
                h.qty -= sold
                if h.qty:
                    market += h.qty * b.close
                    h.sell = True
                    continue
                trades.append(h.partial_pnl)
                if x in scheduled_exit:
                    reason = "announced_market_exit"
                elif h.sell:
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
                        h.partial_gross,
                    )
                )
                del portfolio[x]
                inherited_lows.pop(x, None)
            else:
                market += h.qty * b.close
                h.armed |= b.high >= 2 * h.entry - h.stop
                h.sell = (
                    (liquidity is not None and h.sell)
                    or n - h.start + 1 >= s.RULES["max_hold"]
                    or (
                        h.armed
                        and features[x].bars[i].close
                        < trailing_floor(features[x], i, inherited_lows.get(x))
                    )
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
    if liquidity is not None:
        liquidity.pending_at_cutoff(
            end, "portfolio", {x: h.qty for x, h in portfolio.items() if h.sell}
        )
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
            "win_rate": 100 * sum(t > 0 for t in trades) / len(trades)
            if trades
            else None,
            "exposure": round(100 * sum(invested) / len(invested), 1),
            "large_moves": gaps,
        },
    )
