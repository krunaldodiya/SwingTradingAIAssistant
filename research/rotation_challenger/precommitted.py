"""Research-only rotation with quantities fixed at the preceding close."""

import csv
import json
import sys
from collections import Counter, defaultdict, deque
from datetime import date
from functools import cache
from pathlib import Path
from statistics import median

import regime_metrics
import rotation
import study

START = date(2015, 1, 1)
END = study.END


def prior_traded_value(data, sessions):
    """Median close times volume for the 20 preceding exchange sessions."""

    @cache
    def history(symbol):
        result = {}
        past = deque(maxlen=20)
        series = data[symbol]
        for day in sessions:
            result[day] = median(past) if len(past) == 20 else 0.0
            idx = series.date_to_idx.get(day)
            past.append(
                0.0 if idx is None else series.bars[idx].close * series.bars[idx].volume
            )
        return result

    def lookup(symbol, day):
        return history(symbol)[day]

    return lookup


class LiquidityBudget:
    """One gross instrument/session budget shared by all account sleeves."""

    def __init__(self, reference, participation):
        self.reference = reference
        self.participation = participation
        self.used = defaultdict(float)
        self.stats = Counter()
        self.terminal = []

    def take(self, day, symbol, side, quantity, price):
        key = day, symbol
        budget = self.participation * self.reference(symbol, day)
        available = max(0.0, budget - self.used[key])
        filled = min(quantity, int(available / price))
        self.used[key] += filled * price
        if filled < quantity:
            self.stats[f"{side.lower()}_clipped_attempts"] += 1
            self.stats[f"{side.lower()}_partial_attempts"] += filled > 0
            self.stats[f"{side.lower()}_clipped_attempt_notional_inr"] += (
                quantity - filled
            ) * price
        return filled

    def pending_at_cutoff(self, day, sleeve, pending):
        self.terminal.extend(
            {
                "session": str(day),
                "sleeve": str(sleeve),
                "symbol": symbol,
                "quantity": quantity,
            }
            for symbol, quantity in sorted(pending.items())
            if quantity > 0
        )


def plan(book, cash, weights, close, equity, fee, limit_buffer=0.03):
    """Reserve cash using a maximum buy price before the next open."""
    if any(x not in close for x in book):
        raise ValueError("missing held close")
    sells, buys = {}, {}
    for symbol in sorted(book.keys() | weights.keys()):
        if symbol not in close:
            continue
        target = int(weights.get(symbol, 0) * equity / close[symbol])
        delta = target - book.get(symbol, 0)
        if delta < 0:
            sells[symbol] = -delta
        elif delta > 0:
            limit = close[symbol] * (1 + limit_buffer)
            qty = min(delta, int(cash / (limit * (1 + fee))))
            if qty:
                buys[symbol] = (qty, limit)
                cash -= qty * limit * (1 + fee)
    return sells, buys


def execute(book, cash, sells, buys, opens, fee):
    turnover = 0.0
    for symbol, qty in sells.items():
        if symbol not in opens:
            continue
        price = opens[symbol]
        cash += qty * price * (1 - fee)
        turnover += qty * price
        book[symbol] -= qty
        if not book[symbol]:
            del book[symbol]
    for symbol, (qty, limit) in buys.items():
        if symbol not in opens or opens[symbol] > limit:
            continue
        price = opens[symbol]
        cash -= qty * price * (1 + fee)
        turnover += qty * price
        book[symbol] = book.get(symbol, 0) + qty
    if cash < -1e-6:
        raise ValueError("negative cash")
    return cash, turnover


def select_by_year(path):
    """Prior calendar year, 25 bps, choose highest CAGR among DD <= 25%."""
    groups = defaultdict(list)
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row["model"] in ("fast", "breadth") and row["bps"] == "25":
                groups[(int(row["session"][:4]), row["model"])].append(row)
    selected = {}
    for year in range(2021, 2027):
        options = []
        for model in ("fast", "breadth"):
            rows = groups[(year - 1, model)]
            if len(rows) < 200:
                continue
            curve = [float(rows[0]["opening_equity"])] + [
                float(r["closing_equity"]) for r in rows
            ]
            metrics = rotation.summary(curve, 365)
            if metrics["dd"] >= -25:
                options.append((metrics["cagr"], model))
        selected[year] = max(options)[1] if options else "cash"
    return selected


def select_from_curves(days, curves):
    selected = {}
    for year in range(2021, 2027):
        indices = [i for i, day in enumerate(days) if day.year == year - 1]
        options = []
        if len(indices) >= 200:
            for model, curve in curves.items():
                segment = curve[indices[0] : indices[-1] + 2]
                result = rotation.summary(segment, 365)
                if result["dd"] >= -25:
                    options.append((result["cagr"], model))
        selected[year] = max(options)[1] if options else "cash"
    return selected


def below_sma50(series, day):
    index = series.date_to_idx.get(day)
    if index is None:
        return True
    average = series.sma50[index]
    return average is None or series.bars[index].close < average


def simulate(  # noqa: C901 - chronological portfolio simulation
    panel,
    orders,
    policy,
    phase,
    bps,
    selected,
    fills=None,
    rebalance_interval=20,
    diagnostics=None,
    exit_below_sma50=False,
    capital=250_000.0,
    share_actions=None,
    peak_exit_features=None,
    locked_symbols=None,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
):
    data, cross, _, _, days = panel
    cash = capital
    book = {}
    fee = bps / 20000
    curve = [cash]
    turnover = []
    basis = {}
    realized = []
    episodes = []
    episode_pnl = {}
    pending = ({}, {})
    peaks = {}
    gap_exits = set()
    deferred = {}
    for i, day in enumerate(days):
        # An ex-date changes the held unit count. Research treats orders
        # affected by the event as canceled, with no synthetic execution.
        if share_actions:
            for symbol, multiplier in share_actions.get(day, {}).items():
                if symbol in book:
                    book[symbol] *= multiplier
                    if symbol in deferred:
                        deferred[symbol] *= multiplier
                pending[0].pop(symbol, None)
                pending[1].pop(symbol, None)
        eligible_exits = book.keys() - (share_actions or {}).get(day, {}).keys()
        for symbol in (announced_exits or {}).get(day, frozenset()) & eligible_exits:
            pending[0][symbol] = book[symbol]
            pending[1].pop(symbol, None)
        for symbol, quantity in deferred.items():
            if symbol in eligible_exits:
                pending[0][symbol] = max(pending[0].get(symbol, 0), quantity)
                pending[1].pop(symbol, None)
        for symbol in (locked_symbols or {}).get(day, ()):
            pending[0].pop(symbol, None)
            pending[1].pop(symbol, None)
        for symbol in (entry_blocked or {}).get(day, ()):
            pending[1].pop(symbol, None)
        symbols = set(book) | set(pending[0]) | set(pending[1])
        opens = {
            x: data[x].bars[data[x].date_to_idx[day]].open
            for x in symbols
            if day in data[x].date_to_idx
        }
        if diagnostics is not None and pending[1]:
            diagnostics.append(
                (
                    day,
                    str(phase),
                    "EXECUTION",
                    len(pending[1]),
                    sum(x not in opens for x in pending[1]),
                    sum(
                        x in opens and opens[x] > limit
                        for x, (_, limit) in pending[1].items()
                    ),
                    0.0,
                )
            )
        if liquidity is not None:
            executed_sells, executed_buys = {}, {}
            for symbol, quantity in pending[0].items():
                filled = (
                    liquidity.take(day, symbol, "SELL", quantity, opens[symbol])
                    if symbol in opens
                    else 0
                )
                if filled:
                    executed_sells[symbol] = filled
                if filled < quantity:
                    deferred[symbol] = quantity - filled
                else:
                    deferred.pop(symbol, None)
            for symbol, (quantity, limit) in pending[1].items():
                if symbol in opens and opens[symbol] <= limit:
                    filled = liquidity.take(day, symbol, "BUY", quantity, opens[symbol])
                    if filled:
                        executed_buys[symbol] = (filled, limit)
            pending = executed_sells, executed_buys
        for symbol, qty in pending[0].items():
            if symbol in opens:
                if fills is not None:
                    fills.append(
                        (
                            day,
                            "OPEN",
                            symbol,
                            "SELL",
                            qty,
                            opens[symbol],
                            qty * opens[symbol] * fee,
                            str(phase),
                        )
                    )
                allocated = basis[symbol] * qty / book[symbol]
                gain = qty * opens[symbol] * (1 - fee) - allocated
                realized.append(gain)
                episode_pnl[symbol] = episode_pnl.get(symbol, 0.0) + gain
                basis[symbol] -= allocated
                if qty == book[symbol]:
                    del basis[symbol]
                    episodes.append(episode_pnl.pop(symbol))
        for symbol, (qty, limit) in pending[1].items():
            if symbol in opens and opens[symbol] <= limit:
                if fills is not None:
                    fills.append(
                        (
                            day,
                            "OPEN",
                            symbol,
                            "BUY",
                            qty,
                            opens[symbol],
                            qty * opens[symbol] * fee,
                            str(phase),
                        )
                    )
                basis[symbol] = basis.get(symbol, 0) + qty * opens[symbol] * (1 + fee)
        cash, traded = execute(book, cash, *pending, opens, fee)
        marks = {
            x: data[x].bars[data[x].date_to_idx[day]].close
            for x in book
            if day in data[x].date_to_idx
        }
        missing = book.keys() - marks.keys()
        if missing and gap_marks is None:
            raise ValueError(f"missing held mark on {day}")
        for symbol in missing:
            marks[symbol] = gap_marks[day][symbol]
        gap_exits.intersection_update(book)
        gap_exits.update(missing)
        equity = cash + sum(book[x] * marks[x] * (1 - fee) for x in book)
        curve.append(equity)
        turnover.append(traded)
        pending = ({}, {})
        exit_names = set()
        if peak_exit_features is not None:
            peaks = {x: peak for x, peak in peaks.items() if x in book}
            for x in book:
                history = peak_exit_features[x]
                feature_close = history.bars[history.date_to_idx[day]].close
                peaks[x] = max(peaks.get(x, feature_close), feature_close)
                if feature_close <= 0.85 * peaks[x]:
                    exit_names.add(x)
        if exit_below_sma50:
            exit_names = {x for x in book if below_sma50(data[x], day)}
        if i % rebalance_interval == phase:
            model = (
                selected.get(day.year, "cash")
                if policy == "annual_selector"
                else policy
            )
            if model == "cash":
                weights = {}
            else:
                key = "breadth" if model in ("breadth", "defensive") else "fast"
                weights = orders[i][key].copy()
                if model == "defensive":
                    weights = {x: w * 0.5 for x, w in weights.items()}
            if exit_below_sma50:
                weights = {
                    x: weight
                    for x, weight in weights.items()
                    if not below_sma50(data[x], day)
                }
            if exit_names:
                weights = {
                    x: weight for x, weight in weights.items() if x not in exit_names
                }
            names = set(book) | set(weights)
            closes = {
                x: data[x].bars[data[x].date_to_idx[day]].close
                for x in names
                if day in data[x].date_to_idx
            }
            quoted_book = {x: q for x, q in book.items() if x in closes}
            pending = plan(quoted_book, cash, weights, closes, equity, fee)
            if diagnostics is not None:
                desired = sum(
                    int(weight * equity / closes[x]) > book.get(x, 0)
                    for x, weight in weights.items()
                    if x in closes
                )
                diagnostics.append(
                    (
                        day,
                        str(phase),
                        "REVIEW",
                        len(weights),
                        desired,
                        len(pending[1]),
                        sum(weights.values()),
                    )
                )
        elif exit_names:
            pending = ({x: book[x] for x in sorted(exit_names)}, {})
        for symbol in sorted(gap_exits):
            pending[0][symbol] = book[symbol]
            pending[1].pop(symbol, None)
    if liquidity is not None:
        liquidity.pending_at_cutoff(days[-1], phase, deferred)
    return curve, turnover, realized, episodes


def main():
    panel = study.load(Path(sys.argv[1]))
    days = panel[-1]
    panels = {
        year: (*panel[:-1], [d for d in days if d.year >= year])
        for year in (2015, 2021)
    }
    cached = {
        year: {i: rotation.targets(p, i) for i in range(0, len(p[-1]), 5)}
        for year, p in panels.items()
    }
    selections = {}
    rows = []
    for bps in (25, 50, 100):
        curves = {}
        selected = {}
        for policy in ("fast", "breadth", "defensive"):
            if policy == "annual_selector":
                selected = select_from_curves(days, curves)
                selections[str(bps)] = selected
            start = 2021 if policy == "annual_selector" else 2015
            subpanel, suborders = panels[start], cached[start]
            parts = [
                simulate(subpanel, suborders, policy, phase, bps, selected)
                for phase in rotation.PHASES
            ]
            curve = [sum(x) for x in zip(*(p[0] for p in parts), strict=True)]
            if policy in ("fast", "breadth"):
                curves[policy] = curve
            first = date(start, 1, 1)
            realized = [value for part in parts for value in part[2]]
            episodes = [value for part in parts for value in part[3]]
            round_gains = sum(value for value in episodes if value > 0)
            round_losses = -sum(value for value in episodes if value < 0)
            gains = sum(value for value in realized if value > 0)
            losses = -sum(value for value in realized if value < 0)
            rows.append(
                {
                    "model": policy,
                    "bps": bps,
                    "start": str(first),
                    "regimes": regime_metrics.summarize(
                        subpanel[-1], curve, subpanel[1]
                    ),
                    "closed_episodes": len(episodes),
                    "closed_win_rate_pct": 100
                    * sum(v > 0 for v in episodes)
                    / len(episodes)
                    if episodes
                    else None,
                    "closed_profit_factor": round_gains / round_losses
                    if round_losses
                    else None,
                    "realized_sale_events": len(realized),
                    "sale_win_rate_pct": 100
                    * sum(value > 0 for value in realized)
                    / len(realized)
                    if realized
                    else None,
                    "realized_profit_factor": gains / losses if losses else None,
                    **rotation.summary(curve, (END - first).days + 1),
                }
            )
    result = {
        "status": "exploratory_retrospective_no_independent_holdout",
        "selection_by_bps": selections,
        "results": rows,
        "limitations": [
            "adjusted prices used for execution",
            "survivorship and membership coverage gaps",
            "no partial fills or market impact",
            "selection uses precommitted shadow accounts and a retrospective fixed rule",
            "all years have been inspected",
            "sale-event wins include partial exits, are not independent trades and are not directly comparable to closed V3 trades",
        ],
    }
    (study.HERE / "precommitted_standard_2015.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
