"""Run the fixed-cohort study against retained adjusted NSE bars, stdout only."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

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


def replay(data, days, ranks, sectors, profile, start, end, bps):  # noqa: C901 - chronological execution ledger
    scale = 0.5 if profile == "defensive" else 1.0
    fee = bps / 20000
    equity = cash = 1_000_000.0
    portfolio = {}
    trades = []
    curve = [equity]
    invested = []
    gaps = 0
    for n, day in enumerate(days):
        if day < start or day > end:
            continue
        prior = days[n - 1]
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
        curve.append(equity)
        invested.append(market / (cash + market))
    loss = -sum(t for t in trades if t < 0)
    return s.metrics(curve, (end - start).days + 1) | {
        "closed": len(trades),
        "open": len(portfolio),
        "pf": round(sum(t for t in trades if t > 0) / loss, 2) if loss else None,
        "exposure": round(100 * sum(invested) / len(invested), 1),
        "large_moves": gaps,
    }


def run(root, universe="NIFTY_500"):  # noqa: C901 - fixed study windows and provenance
    symbols, scope = w.resolve_evaluation_symbols(root, None, universe=universe)
    if not symbols or scope != universe:
        raise ValueError("requested universe evidence unavailable")
    bars = w.load_provider_daily_bars(root, symbols, provider="nse-bhavcopy")
    sectors = w.load_sector_map(root, universe=universe)
    if set(bars) != symbols or not symbols <= sectors.keys():
        raise ValueError("incomplete universe")
    digest = hashlib.sha256()
    jumps = 0
    for x, rows in sorted(bars.items()):
        s.validate(rows)
        digest.update(repr((x, sectors[x], rows)).encode())
        jumps += sum(
            abs(b.close / a.close - 1) > 0.35
            for a, b in zip(rows, rows[1:], strict=False)
        )
    data = {x: w.prepare_symbol_series(rows) for x, rows in bars.items()}
    cross = w.compute_daily_cross_section(data)
    days = cross[0]
    end = date(2026, 12, 14)
    if end not in days or days[0] != date(2013, 12, 2):
        raise ValueError("unexpected history")
    membership = w.evaluation_membership(root, scope, start=days[0], end=end)
    print(
        json.dumps(
            {
                "bars": sum(map(len, bars.values())),
                "universe": scope,
                "membership_basis": membership.basis,
                "jumps": jumps,
                "sha256": digest.hexdigest(),
                "first": str(days[0]),
                "last": str(end),
                "sessions": len(days),
                "snapshots": [
                    (
                        str(m.effective_from),
                        len(m.members),
                        len(m.members & symbols),
                        m.identity_sha256,
                    )
                    for m in membership.snapshots
                ],
            }
        ),
        flush=True,
    )
    ranks = {}
    for n, day in enumerate(days):
        if n < 120 or day > end:
            continue
        snap = membership.snapshot_for(day)
        ranks[day] = s.rankings(
            data,
            cross,
            n,
            symbols if snap is None else symbols & snap.members,
            experiments=True,
        )
    for start, finish in [
        (date(2015, 1, 1), date(2020, 12, 31)),
        (date(2021, 1, 1), date(2024, 12, 31)),
        (date(2025, 1, 1), end),
        (date(2015, 1, 1), end),
        (days[120], end),
        (date(2021, 1, 1), date(2026, 12, 11)),
        (date(2021, 1, 1), date(2022, 12, 31)),
        (date(2023, 1, 1), end),
    ] + [(date(y, 1, 1), min(end, date(y, 12, 31))) for y in range(2015, 2027)]:
        for bps in (25, 50):
            for p in s.PROFILES + s.EXPERIMENTS:
                result = replay(data, days, ranks, sectors, p, start, finish, bps)
                print(
                    json.dumps(
                        {
                            "start": str(start),
                            "end": str(finish),
                            "profile": p,
                            "bps": bps,
                        }
                        | result
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--universe", choices=("NIFTY_500", "NIFTY_200"), default="NIFTY_500"
    )
    args = parser.parse_args()
    run(args.root, args.universe)
