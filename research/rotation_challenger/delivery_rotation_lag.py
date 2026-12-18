"""Measure lag after exposure changes without modifying historical decisions."""

import argparse
import json
from collections import defaultdict
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_funding as base
from delivery_funding_outcomes import REF
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_rotation_lag_v1.json")


def cap(breadth, regime):
    return (0.5 if breadth < 50 else 1.0) * (0.8 if regime == "bear" else 1.0)


def lag_value(invested, nav, prior, current):
    # Credit at most the difference between targets, excluding price drift above the old target.
    return max(0.0, min(invested, prior * nav) - current * nav)


def intraday(items, raw, day, inputs):
    moves = []
    for name, q in items:
        if any(name in (inputs[k] or {}).get(day, ()) for k in (0, 1, 4, 6, 7, 8)):
            return None
        idx = raw[name].date_to_idx.get(day)
        if idx is None:
            return None
        bar = raw[name].bars[idx]
        if min(bar.volume, bar.open, bar.close) <= 0:
            return None
        moves.append(q * (bar.close - bar.open))
    return fsum(moves)


def snapshot(holdings, balances, prices, prior, current, active, mark):
    groups = defaultdict(list)
    for (owner, name), lots in holdings.items():
        groups[str(owner)].append((name, fsum(q for _, q in lots)))
    nav = fsum(balances.values())
    lag = 0.0
    pnl = []
    for sleeve, items in groups.items():
        invested = fsum(prices[s] * q for s, q in items)
        nav += invested
        if sleeve == active:
            continue
        amount = lag_value(
            invested, balances[sleeve] + invested, prior.get(sleeve, current), current
        )
        if amount > 0.01:
            lag += amount
            change = mark(items)
            pnl.append(None if change is None else change * amount / invested)
    return nav, 100 * lag / nav, None if None in pnl else 10000 * fsum(pnl) / nav


def summarize(rows):
    active = [r for r in rows if r[2] > 0]
    measured = [r[3] for r in active if r[3] is not None]
    longest = run = 0
    for r in rows:
        run = run + 1 if r[2] > 0 else 0
        longest = max(longest, run)
    return {
        "decisions": len(rows),
        "lag_days": len(active),
        "max_run": longest,
        "max_lag_pct": max((r[2] for r in rows), default=0),
        "mean_when_lag_pct": fsum(r[2] for r in active) / len(active)
        if active
        else None,
        "measured": len(measured),
        "negative": sum(x < 0 for x in measured),
        "gross_bp_sum": fsum(measured),
        "worst_bp": min(measured, default=None),
        "best_bp": max(measured, default=None),
    }


def observe(
    days,
    schedule,
    records,
    fills,
    plans,
    inputs,
    issuer,
    capital,
    stress,
    raw,
    *,
    context,
):
    breadth, curve, cohort, extra = context
    accounts = {
        str(k): capital / len(set(schedule.values())) for k in set(schedule.values())
    }
    history = defaultdict(list)
    for row in fills:
        history[row[0]].append(row)
    book = {}
    targets = {}
    rows = []
    for i, d in enumerate(days[:-1]):
        base.advance(d, book, inputs[0], inputs[6], history[d], issuer, accounts)
        prices = base.price_book(
            {name: 1 for _, name in book}, raw, d, inputs[3], inputs[9]
        )
        current = cap(breadth[d], records[d][0])
        if records[d][3] > current + 1e-7:
            raise ValueError("review target above market rule")
        sleeve = str(schedule[d])
        nav, lag, move = snapshot(
            book,
            accounts,
            prices,
            targets,
            current,
            sleeve,
            lambda items, tomorrow=days[i + 1]: intraday(items, raw, tomorrow, inputs),
        )
        if abs(nav - curve[i + 1]) > 0.01:
            raise ValueError("ledger NAV mismatch")
        rows.append((str(d), str(days[i + 1]), lag, move))
        targets[sleeve] = current
    return {
        "cohort": cohort,
        "extra": extra,
        "all": summarize(rows),
        "early": summarize([x for x in rows if "2016" <= x[1] < "2021"]),
        "late": summarize([x for x in rows if "2021" <= x[1] < "2026"]),
        "daily": rows,
    }


def main(original):
    if OUTPUT.exists() or checksum(base.OUTPUT) != REF:
        raise ValueError("changed funding or existing output")
    expected = json.loads(base.OUTPUT.read_bytes())
    study = base.cash.study
    replay = study.replay
    measure = base.measure
    audit = study.capacity.audit_run
    results = []
    context = []

    def capture(*args):
        if args[6] is not None:
            context.append(args[2][:])
        return audit(*args)

    def run(*args):
        row = replay(*args)
        if args[8]:
            curve = context.pop()
            context.append((args[2][1][4], curve, args[6], args[7]))
        return row

    def counted(*args, **kwargs):
        matched = measure(*args, **kwargs)
        results.append(observe(*args, **kwargs, context=context.pop()))
        return matched

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "matched.json"),
        patch.object(study, "replay", run),
        patch.object(study.capacity, "audit_run", capture),
        patch.object(base, "measure", counted),
    ):
        base.main(original)
        if (
            context
            or len(results) != 4
            or json.loads(base.OUTPUT.read_bytes()) != expected
        ):
            raise ValueError("funding mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {"source": REF, "runner": checksum(Path(__file__)), "accounts": results},
            f,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
