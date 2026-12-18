"""Equal-notional diagnostic on actual daily same-industry retention decisions."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from math import isfinite
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_costs import delivery_charges
from delivery_funding_outcomes import excluded
from delivery_reference_capacity import PARTICIPATION
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_switch_v1.json")


def choices(book, native, revised, industries, veto):
    pairs = []
    for new, old in zip(native, revised, strict=True):
        if new == old:
            continue
        if (
            not book.get(old)
            or book.get(new)
            or old in veto
            or new in veto
            or industries[old] != industries[new]
            or native[new] != revised[old]
        ):
            raise ValueError("invalid replacement")
        pairs.append((old, new, int(book[old])))
    return pairs


def charge(price, q, side, stress):
    value = Decimal(str(price)) * q
    fees = sum(delivery_charges(value, side, debit=side == "SELL", quantity=q).values())
    return float(fees / value) + stress


def payoff(old, new, extra):
    a, b, q = old
    x, y, n = new
    stress = extra / 20000
    keep = b / a - 1
    swap = y / x - 1
    keep_cost = b / a * charge(b, q, "SELL", stress)
    swap_cost = (
        charge(a, q, "SELL", stress)
        + charge(x, n, "BUY", stress)
        + y / x * charge(y, n, "SELL", stress)
    )
    return {
        "keep": 100 * (keep - keep_cost),
        "switch": 100 * (swap - swap_cost),
        "gross_edge": 100 * (keep - swap),
        "fee_edge": 100 * (swap_cost - keep_cost),
        "net_edge": 100 * (keep - swap + swap_cost - keep_cost),
    }


def quote(series, day, field):
    idx = series.date_to_idx.get(day)
    if idx is None:
        return None
    bar = series.bars[idx]
    price = getattr(bar, field)
    return price if bar.volume > 0 and isfinite(price) and price > 0 else None


def sample(pair, span, raw, inputs, volume, extra):
    if len(span) != 22:
        return "incomplete", None
    old, new, held = pair
    end = span[-1]
    legs = []
    for name in (old, new):
        if excluded(name, span[1:], inputs):
            return "event_or_block", None
        close = quote(raw[name], span[0], "close")
        start = quote(raw[name], span[1], "open")
        finish = quote(raw[name], end, "open")
        if not all((close, start, finish)):
            return "missing", None
        if name == new and start > close * 1.03:
            return "above_limit", None
        if name == old:
            budget = min(25000, held * close)
            quantity = min(held, int(25000 / close))
        else:
            quantity = int(budget / (close * 1.03))
        if quantity < 1:
            return "size", None
        if any(
            quantity * p > PARTICIPATION * volume(name, d)
            for p, d in ((start, span[1]), (finish, end))
        ):
            return "capacity", None
        legs.append((start, finish, quantity))
    return "measured", payoff(*legs, extra)


def summary(groups):
    rows = [
        {k: mean(item[k] for item in items) for k in items[0]}
        for items in groups.values()
    ]
    edges = [r["net_edge"] for r in rows]
    return {
        "dates": len(rows),
        "pairs": sum(map(len, groups.values())),
        "positive": sum(v > 0 for v in edges),
        "median_pp": median(edges),
        **{k: mean(r[k] for r in rows) for k in rows[0]},
    }


def measure(args, events):
    raw, days = args[1][0], args[1][-1]
    groups = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    last = {}
    for i, d in enumerate(days):
        for pair in events[d]:
            key = pair[:2]
            fresh = i - last.get(key, -100) > 20
            last[key] = i
            reason, item = sample(
                pair, days[i : i + 22], raw, args[9], args[-1], args[7]
            )
            counts[reason] += 1
            if item is None:
                continue
            labels = ["all", f"offset_{i % 21}"]
            if fresh:
                labels.append("fresh")
            if d.year >= 2016 and days[i + 21].year <= 2020:
                labels.append("early")
            if d.year >= 2021 and days[i + 21].year <= 2025:
                labels.append("late")
            for k in labels:
                groups[k][d].append(item)
    return {
        "extra": args[7],
        "counts": counts,
        "results": {k: summary(g) for k, g in groups.items()},
    }


def main(original):
    ref = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != ref["runner"]:
        raise ValueError("source or output changed")
    factory = peer.conditional
    prior = peer.study.replay
    reports = []
    pending = {}

    def conditional(review, *args):
        native = {}
        events = {}

        def observe(day, book, weights):
            native[day] = review(day, book, weights)
            return native[day]

        decide = factory(observe, *args)

        def tagged(day, book, weights):
            revised = decide(day, book, weights)
            events[day] = choices(
                book, native.pop(day), revised, args[3], (args[4] or {}).get(day, ())
            )
            return revised

        pending[tagged] = events
        return tagged

    def replay(*args):
        account = prior(*args)
        if args[-2] in pending:
            reports.append(measure(args, pending.pop(args[-2])))
        return account

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(peer, "conditional", conditional),
        patch.object(peer.study, "replay", replay),
    ):
        peer.main(original)
        if pending or json.loads(peer.OUTPUT.read_bytes()) != ref:
            raise ValueError("trial changed")
    for r, t in zip(reports, ref["trials"], strict=True):
        if (
            sum(r["counts"].values()) != t["counts"]["avoided_targets"]
            or r["extra"] != t["account"]["extra_round_trip_bps"]
        ):
            raise ValueError("missing decisions")
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(peer.OUTPUT),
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
