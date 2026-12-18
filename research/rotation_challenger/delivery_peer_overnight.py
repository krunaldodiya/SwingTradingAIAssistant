"""Reconcile overnight P&L by instrument and sleeve, never treating a missing open as a return."""

import argparse
import json
from collections import Counter, defaultdict
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_peer_attribution as base
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_overnight_v1.json")


def record(rows, carried, raw, day, sleeve, scale):
    for s, (old, q, value) in carried.items():
        op = base.timing.opening(raw, s, day) if old == s else None
        if op is not None:
            rows[day, s, sleeve] = (scale * (q * op - value), scale * value)


def split(left, right, expected):
    totals = Counter()
    by_symbol = Counter()
    days = Counter()
    for key in sorted(left.keys() | right.keys()):
        group = (
            "shared"
            if key in left and key in right
            else "trial_only"
            if key in right
            else "control_only"
        )
        x, a = left.get(key, (0, 0))
        y, b = right.get(key, (0, 0))
        if group == "shared" and abs(x / a - y / b) > 1e-8:
            raise ValueError("mismatched instrument returns")
        totals[group + "_pp"] += y - x
        totals[group + "_observations"] += 1
        totals[group + "_control_value_days"] += a
        totals[group + "_trial_value_days"] += b
        by_symbol[key[1]] += y - x
        days[str(key[0])[:4]] += y - x
    if abs(fsum(by_symbol.values()) - expected) > 1e-7:
        raise ValueError("overnight gap mismatch")
    losses = by_symbol.most_common()[::-1][:5]
    return {
        "components": dict(totals),
        "year_pp": dict(days),
        "largest_negative_pp": [v for _, v in losses if v < 0],
        "net_pp": fsum(by_symbol.values()),
    }


def combine(rows):
    total = defaultdict(Counter)
    for (d, s, _), (pnl, capital) in rows.items():
        total[d, s].update(pnl=pnl, capital=capital)
    return {k: (v["pnl"], v["capital"]) for k, v in total.items()}


def capture(books):
    measure = base.measure
    partition = base.partition

    def observe(panel, curve, fills, inputs, changes):
        days = panel[-1]
        scale = 100 / curve[days.index(base.START) + 1]
        # Reconstruct the exact same iteration order as the per-sleeve measurement.
        phases = list(
            set(base.peer.study.research.daily_rank_first_schedule(days).values())
        )
        calls = Counter()
        rows = {}

        def trace(carried, trades, marks, raw, day, tags):
            sleeve = phases[calls[day]]
            calls[day] += 1
            if any(str(t[-1]) != str(sleeve) for t in trades):
                raise ValueError("changed sleeve order")
            if base.START < day <= base.END:
                record(rows, carried, raw, day, sleeve, scale)
            return partition(carried, trades, marks, raw, day, tags)

        with patch.object(base, "partition", trace):
            result = measure(panel, curve, fills, inputs, changes)
        if (
            abs(
                fsum(p for p, _ in rows.values())
                - result["contributions_pp"]["overnight"]
            )
            > 1e-7
        ):
            raise ValueError("overnight balance")
        books.append(rows)
        return result

    return observe


def main(original):
    reference = json.loads(base.OUTPUT.read_bytes())
    if OUTPUT.exists() or reference["runner"] != checksum(Path(base.__file__)):
        raise ValueError("existing output or changed reference")
    books = []
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "audit.json"),
        patch.object(base, "measure", capture(books)),
    ):
        base.main(original)
        if json.loads(base.OUTPUT.read_bytes()) != reference or len(books) != 4:
            raise ValueError("changed attribution")
    pairs = []
    for i, pair in enumerate(reference["pairs"]):
        gap = (
            pair["trial"]["contributions_pp"]["overnight"]
            - pair["control"]["contributions_pp"]["overnight"]
        )
        a, b = books[2 * i : 2 * i + 2]
        pairs.append(
            {
                "extra": pair["extra"],
                "whole": split(combine(a), combine(b), gap),
                "sleeve": split(a, b, gap),
            }
        )
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(base.OUTPUT),
                "runner": checksum(Path(__file__)),
                "pairs": pairs,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
