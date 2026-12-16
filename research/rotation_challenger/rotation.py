"""Diversified rotation, comparison and rolling window engine. No timer imports."""

import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import mean, median, pstdev

import study as st

MODELS = ("liquid", "long", "breadth", "adjusted", "fast", "lowvol")
PHASES = (0, 5, 10, 15)


def trade_targets(book, cash, weights, prices, equity, fee):
    if any(x not in prices for x in book):
        raise ValueError("no opening mark for holding")
    proceeds = fees = notional = 0.0
    for x in list(weights) + sorted(book.keys() - weights.keys()):
        if x not in prices:
            continue
        price = prices[x]
        old = book.get(x, 0)
        delta = int(weights.get(x, 0) * equity / price) - old
        if delta > 0:
            delta = min(delta, int(cash / (price * (1 + fee))))
            cash -= delta * price * (1 + fee)
        elif delta < 0:
            proceeds -= delta * price * (1 - fee)
        fees += abs(delta) * price * fee
        notional += abs(delta) * price
        if old + delta:
            book[x] = old + delta
        else:
            book.pop(x, None)
    if cash < -0.00001:
        raise ArithmeticError("negative cash")
    return cash + proceeds, fees, notional


def choose(order, sectors, *, sector_cap=2):
    counts = Counter()
    names = []
    for x in order:
        if sectors.get(x) and counts[sectors[x]] < sector_cap:
            names.append(x)
            counts[sectors[x]] += 1
            if len(names) == 10:
                break
    return names


def percentiles(table):
    values = sorted(table.values())
    size = len(values)
    return {
        name: (bisect_left(values, score) + bisect_right(values, score) - 1)
        / (2 * (size - 1))
        if size > 1
        else 0.5
        for name, score in table.items()
    }


def peer_relative_rank(scores, sectors):
    """Blend absolute momentum percentile with the same-industry percentile."""
    absolute = percentiles(scores)
    groups = defaultdict(dict)
    for name, score in scores.items():
        industry = sectors.get(name)
        if industry and industry != "Unknown":
            groups[industry][name] = score
    for group in groups.values():
        if len(group) >= 3:
            for name, rank in percentiles(group).items():
                absolute[name] = (absolute[name] + rank) / 2
    return absolute


def has_industry_label(label):
    return bool(
        label
        and label.strip().casefold()
        not in {
            "",
            "-",
            "n/a",
            "na",
            "none",
            "unknown",
            "unclassified",
            "unassigned",
        }
    )


def industry_leadership_rank(scores, sectors, trend_votes):
    """Add broad industry strength to the existing stock rank."""
    rank = peer_relative_rank(scores, sectors)
    counts = Counter()
    positive = Counter()
    for name, supports in trend_votes.items():
        label = sectors.get(name)
        if has_industry_label(label):
            counts[label] += 1
            positive[label] += supports
    for name in rank:
        label = sectors.get(name)
        other_peers = counts[label] - (name in trend_votes)
        if other_peers >= 4:
            strength = (positive[label] - trend_votes.get(name, False)) / other_peers
            rank[name] = 0.75 * rank[name] + 0.25 * strength
    return rank


def industry_sensitivity_map(sectors, *, strict):
    """Normalize missing peer labels while retaining the shared concentration cap."""
    marker = "" if strict else "Unknown"
    return {
        name: label if has_industry_label(label) else marker
        for name, label in sectors.items()
    }


def rotation_entry_index(series, calendar, day, raw_series):
    i = series.date_to_idx.get(day)
    bars = series.bars
    market_index = bisect_left(calendar, day)
    if (
        i is None
        or i < 240
        or market_index < 240
        or bars[i - 240].session != calendar[market_index - 240]
    ):
        return None
    if not st.w.passes_common_safety(bars, i):
        return None
    if raw_series is not None:
        raw_index = raw_series.date_to_idx.get(day)
        if raw_index is None or raw_series.bars[raw_index].close < 50:
            return None
    return i


def slow_momentum(bars, i):
    return mean(bars[i - 20].close / bars[i - k].close - 1 for k in (120, 240))


def close_return_volatility(bars, i):
    return pstdev(bars[j].close / bars[j - 1].close - 1 for j in range(i - 59, i + 1))


def still_breadth_eligible(featured, raw, day, symbol):
    data, cross, sectors, membership, _ = featured
    snapshot = membership.snapshot_for(day)
    if not sectors.get(symbol) or (
        snapshot is not None and symbol not in snapshot.members
    ):
        return False
    series = data[symbol]
    i = rotation_entry_index(series, cross[0], day, raw[symbol])
    return (
        i is not None
        and series.bars[i].close > series.sma200[i]
        and slow_momentum(series.bars, i) > 0
        and close_return_volatility(series.bars, i) > 0
    )


def targets(  # noqa: C901 - fixed model-specific entry rules
    panel,
    n,
    *,
    downside_rank=False,
    raw_series=None,
    persistence=False,
    sector_cap=2,
    peer_relative=False,
    rank_overlay=None,
    industry_leadership=False,
):
    data, cross, sectors, mem, days = panel
    day = days[n]
    scores = {key: {} for key in MODELS}
    trend_votes = {}
    for x in sorted(st.cohort(data, mem, day)):
        series = data[x]
        i = rotation_entry_index(
            series, cross[0], day, None if raw_series is None else raw_series[x]
        )
        bars = series.bars
        if i is None:
            continue
        scores["liquid"][x] = 0
        price = bars[i].close
        if industry_leadership:
            trend_votes[x] = price > series.sma200[i] and slow_momentum(bars, i) > 0
        if price <= series.sma200[i]:
            continue
        if persistence and any(price <= bars[i - k].close for k in (20, 60, 120)):
            continue
        vol = close_return_volatility(bars, i)
        if vol <= 0:
            continue
        scores["lowvol"][x] = -vol
        slow = slow_momentum(bars, i)
        fast = mean(price / bars[i - k].close - 1 for k in (60, 120))
        if slow > 0:
            scores["long"][x] = scores["breadth"][x] = slow
            scores["adjusted"][x] = slow / vol
        if fast > 0:
            scores["fast"][x] = fast
        if downside_rank:
            downside = sqrt(
                mean(
                    min(0.0, bars[j].close / bars[j - 1].close - 1) ** 2
                    for j in range(i - 59, i + 1)
                )
            )
            for key in ("breadth", "fast"):
                if x in scores[key]:
                    scores[key][x] /= max(0.005, downside)
    result = {}
    for key, table in scores.items():
        ranking = table
        if key in {"fast", "breadth"}:
            if industry_leadership and key == "breadth":
                ranking = industry_leadership_rank(table, sectors, trend_votes)
            elif rank_overlay is not None:
                ranking = rank_overlay(key, table, sectors, day)
            elif peer_relative:
                ranking = peer_relative_rank(table, sectors)
        order = sorted(ranking, key=lambda x: (-ranking[x], x))
        names = (
            order
            if key == "liquid"
            else (
                choose(order, sectors)
                if sector_cap == 2
                else choose(order, sectors, sector_cap=sector_cap)
            )
        )
        scale = 0.5 if key == "breadth" and cross[4][day] < 50 else 1
        result[key] = {
            x: scale / (len(names) if key == "liquid" else 10) for x in names
        }
    return result


def rotate(panel, orders, key, phase, cost, capital, lag=0, report=None):
    data, _, _, _, days = panel
    fee = cost / 20000
    curve = [capital]
    cash = capital
    book = {}
    turnovers = []
    exposures = []
    jumps = 0
    for i, day in enumerate(days):
        turnover = 0.0
        before = book.copy() if report is not None else {}
        if i > phase + lag and (i - 1 - phase - lag) % 20 in (0, 1):
            # Sell at first open, invest remaining sale cash one open later.
            anchor = i - 1 - lag - (i - 1 - phase - lag) % 20
            weights = orders[anchor][key]
            prices = {
                x: data[x].bars[data[x].date_to_idx[day]].open
                for x in book.keys() | weights.keys()
                if day in data[x].date_to_idx
            }
            if anchor == i - 2 - lag:
                # Second pass adds only missing units, never sells or changes rank.
                weights = {x: v for x, v in weights.items() if x in prices}
                for x, q in book.items():
                    if x not in prices:
                        raise ValueError("missing held open")
                    weights[x] = max(
                        weights.get(x, 0), (q + 0.00001) * prices[x] / curve[-1]
                    )
            cash, _, turnover = trade_targets(
                book, cash, weights, prices, curve[-1], fee
            )
        market = 0.0
        for x, q in book.items():
            j = data[x].date_to_idx[day]
            rows = data[x].bars
            market += q * rows[j].close
            jumps += int(abs(rows[j].close / rows[j - 1].close - 1) > 0.35)
        if report is not None:
            for x in before.keys() | book.keys():
                rows = data[x].bars
                j = data[x].date_to_idx[day]
                if abs(rows[j].close / rows[j - 1].close - 1) > 0.35:
                    pnl = before.get(x, 0) * (
                        rows[j].open - rows[j - 1].close
                    ) + book.get(x, 0) * (rows[j].close - rows[j].open)
                    report.append((day, x, pnl, phase))
        curve.append(cash + market * (1 - fee))
        exposures.append(market / (cash + market))
        turnovers.append(turnover)
    return curve, turnovers, 100 * mean(exposures), jumps


def summary(values, length):
    peak = values[0]
    dd = 0.0
    for v in values:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    return {
        "cagr": 100 * ((values[-1] / values[0]) ** (365.25 / length) - 1),
        "dd": 100 * dd,
    }


def rolling(days, curve, months):
    starts = {}
    ends = {}
    for i, d in enumerate(days):
        k = d.year * 12 + d.month
        starts.setdefault(k, i)
        ends[k] = i
    out = []
    for k, i in starts.items():
        last = ends.get(k + months - 1)
        if last is not None:
            out.append(
                dict(
                    start=days[i],
                    end=days[last],
                    **summary(curve[i : last + 2], 365.25 * months / 12),
                )
            )
    return out


def combined(parts):
    return (
        [sum(row) for row in zip(*(r[0] for r in parts), strict=True)],
        [sum(row) for row in zip(*(r[1] for r in parts), strict=True)],
        mean(r[2] for r in parts),
        sum(r[3] for r in parts),
    )


def analyze(days, books, prefix=""):
    tables = []
    windows = []
    eras = []
    daily = []
    for (model, cost), (curve, turn, exposure, jumps) in books.items():
        common = {"model": model, "bps": cost}
        if model in ("swing-growth-v3", "swing-growth-v4", "fast", "breadth"):
            daily.extend(
                {
                    **common,
                    "session": day,
                    "opening_equity": curve[i],
                    "closing_equity": curve[i + 1],
                    "turnover": turn[i],
                }
                for i, day in enumerate(days)
            )
        metrics = summary(curve, (st.END - st.START).days + 1)
        for m in (36, 60):
            series = rolling(days, curve, m)
            windows.extend([{**common, "months": m, **row} for row in series])
            for what, fn in [
                ("min", min),
                ("median", median),
                ("positive", lambda v: 100 * mean(x > 0 for x in v)),
            ]:
                metrics[f"{what}_{m}"] = fn([r["cagr"] for r in series])
        metrics["exposure"] = exposure
        metrics["large_moves"] = jumps
        metrics["fees"] = sum(turn) * cost / 20000
        metrics["annual_two_way_turnover"] = (
            sum(t / v for t, v in zip(turn, curve[:-1], strict=True))
            * 365.25
            / ((st.END - st.START).days + 1)
        )
        tables.append({**common, **metrics})
        for y, z in [(2015, 2020), (2021, 2024), (2025, 2026), (2021, 2026)] + [
            (y, y) for y in range(2015, 2027)
        ]:
            positions = [i for i, d in enumerate(days) if y <= d.year <= z]
            values = curve[positions[0] : positions[-1] + 2]
            length = (min(st.END, date(z, 12, 31)) - date(y, 1, 1)).days + 1
            eras.append(
                {
                    **common,
                    "era": f"{y}-{z}",
                    "total": 100 * (values[-1] / values[0] - 1),
                    **summary(values, length),
                }
            )
    st.write_csv(st.HERE / (prefix + "daily.csv"), daily)
    st.write_csv(st.HERE / (prefix + "rotation.csv"), tables)
    st.write_csv(st.HERE / (prefix + "rolling.csv"), windows)
    st.write_csv(st.HERE / (prefix + "periods.csv"), eras)


def run(root):
    panel = st.load(root)
    books = st.references(panel)
    days = panel[-1]
    orders = {i: targets(panel, i) for i in range(0, len(days), 5)}
    for cost in (25, 50, 100):
        for key in MODELS:
            for phase in PHASES:
                books[f"{key}_{phase}", cost] = rotate(
                    panel, orders, key, phase, cost, 1_000_000
                )
            books[key, cost] = combined(
                [rotate(panel, orders, key, p, cost, 250_000) for p in PHASES]
            )
    analyze(days, books)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
