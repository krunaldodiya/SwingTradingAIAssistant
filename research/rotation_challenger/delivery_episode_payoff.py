"""Retrospective closed-position payoffs. Never used for orders."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_episode_rank as previous
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_episode_payoff_v1.json")


def summarize(rows):
    profits = sorted((r[0] for r in rows), reverse=True)
    gains = sum(max(p, 0) for p in profits)
    losses = sum(min(p, 0) for p in profits)
    wins = sum(p > 0 for p in profits)
    capital = sum(r[2] for r in rows)
    return {
        "count": len(rows),
        "wins": wins,
        "net": sum(profits),
        "fees": sum(r[3] for r in rows),
        "mean_win": gains / wins if wins else None,
        "mean_nonwin": losses / (len(rows) - wins) if wins < len(rows) else None,
        "median_pct": median(p / b * 100 for p, b, _, _ in rows),
        "net_ex_top_five": sum(profits[5:]),
        "rupee_sessions": capital,
        "bps_per_session": sum(profits) * 10000 / capital,
    }


def measure(days, orders, raw, normalized, ledger):
    index = {d: i for i, d in enumerate(days)}
    groups = defaultdict(list)
    for old, new in zip(raw, normalized, strict=True):
        day, phase, symbol, side, q, p, fee, _ = new
        if phase != "OPEN" or old[0] != day or old[3] != side or index[day] == 0:
            raise ValueError("unexpected execution")
        groups[index[day], symbol].append((old[2], side, q, p, fee))
    trips = iter(ledger["round_trips"])
    active = {}
    buckets = defaultdict(list)
    for (i, s), fills in sorted(groups.items()):
        if s not in active:
            names = list(orders[i - 1]["breadth"])
            ranks = {names.index(o) for o, a, *_ in fills if a == "BUY"}
            if len(ranks) != 1:
                raise ValueError("ambiguous entry")
            active[s] = (
                i,
                i,
                0,
                0,
                0,
                0,
                0,
                0,
                "first_five" if ranks.pop() < 5 else "remaining",
            )
        start, last, qty, basis, spent, received, fees, capital, rank = active[s]
        capital += basis * (i - last)
        delta = sum(q if a == "BUY" else -q for _, a, q, _, _ in fills)
        buys = sum(q * p + f for _, a, q, p, f in fills if a == "BUY")
        sales = sum(q * p - f for _, a, q, p, f in fills if a == "SELL")
        spent += buys
        received += sales
        fees += sum(f for *_, f in fills)
        basis = basis * (qty + delta) / qty if delta < 0 else basis + buys - sales
        qty += delta
        if qty:
            active[s] = (start, i, qty, basis, spent, received, fees, capital, rank)
            continue
        del active[s]
        t = next(trips)
        profit = received - spent
        if (
            (s, str(days[start]), str(days[i])) != (t["symbol"], t["entry"], t["exit"])
            or abs(profit - t["net_pnl"]) > 0.01
            or capital <= 0
        ):
            raise ValueError("closed mismatch")
        period = "1-5" if i - start <= 5 else "6-20" if i - start <= 20 else "21+"
        for key in ("all", rank, period, rank + "/" + period, str(days[i].year)):
            buckets[key].append((profit, spent, capital, fees))
        if days[i].year <= 2025:
            buckets["through_2025"].append((profit, spent, capital, fees))
    outstanding = reconcile_open(trips, active, ledger)
    return {
        "open_net": outstanding,
        "closed": {k: summarize(v) for k, v in buckets.items()},
    }


def reconcile_open(trips, active, ledger):
    if next(trips, None) or set(active) != {
        t["symbol"] for t in ledger["open_positions"]
    }:
        raise ValueError("coverage mismatch")
    outstanding = 0
    for t in ledger["open_positions"]:
        _, _, q, b, spent, received, *_ = active[t["symbol"]]
        if (
            q != t["quantity"]
            or abs(b - t["basis"]) > 0.01
            or abs(received - spent + b - t["partial_realized"]) > 0.01
        ):
            raise ValueError("open mismatch")
        outstanding += received - spent + t["estimated_liquidation_value"]
    return outstanding


def main(original):
    reference = json.loads(previous.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(previous.__file__)) != reference["runner"]:
        raise ValueError("existing receipt or changed source")
    reports = []
    prior = previous.episodes
    module = previous.peer.study.research.round_trips
    aggregate = module.aggregate

    def capture(panel, curve, fills, inputs, orders, metrics):
        def inspect(normalized, *args, **kwargs):
            ledger = aggregate(normalized, *args, **kwargs)
            report = measure(panel[-1], orders, fills, normalized, ledger)
            if (
                abs(
                    report["closed"]["all"]["net"]
                    + report["open_net"]
                    + curve[0]
                    - curve[-1]
                )
                > 0.01
            ):
                raise ValueError("wealth mismatch")
            reports.append(report)
            return ledger

        with patch.object(module, "aggregate", inspect):
            return prior(panel, curve, fills, inputs, orders, metrics)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(previous, "OUTPUT", Path(tmp) / "rank.json"),
        patch.object(previous, "episodes", capture),
    ):
        previous.main(original)
        if json.loads(previous.OUTPUT.read_bytes()) != reference:
            raise ValueError("reference mismatch")
    for report, ref in zip(reports, reference["reports"], strict=True):
        report.update(arm=ref["arm"], extra=ref["extra"])
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "source": checksum(previous.OUTPUT),
                "runner": checksum(Path(__file__)),
                "reports": reports,
            },
            out,
            indent=2,
            allow_nan=False,
        )
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
