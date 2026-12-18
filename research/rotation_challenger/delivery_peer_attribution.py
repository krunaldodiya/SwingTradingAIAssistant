"""Matched peak-to-trough attribution using actual daily account fills."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_loss_timing as timing
import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_peer_attribution_v1.json"
START = date(2024, 2, 8)
END = date(2025, 4, 7)


def partition(carried, fills, marks, raw, day, tags):
    totals = Counter()
    quantities = Counter()
    for s, (old, q, value) in carried.items():
        op = timing.opening(raw, s, day) if old == s else None
        if op is None:
            totals["unresolved"] += q * marks[s] - value
        else:
            totals["overnight"] += q * op - value
            quantities[s] = q
    for _, _, s, side, q, _, fee, _ in fills:
        totals["fees"] -= fee
        quantities[s] += q if side == "BUY" else -q
    for s, q in quantities.items():
        label = tags.get(s, "other")
        op = timing.opening(raw, s, day)
        if q < 0 or op is None:
            raise ValueError("invalid intraday inventory")
        totals[label] += q * (marks[s] - op)
        totals[label + "_capital"] += q * op
    return totals


def summarize(days, curve, rows):
    start, end = days.index(START) + 1, days.index(END) + 1
    period = rows[start:end]
    keys = ["overnight", "unresolved", "fees", "retained", "displaced", "other"]
    contributions = {k: 100 * fsum(r[k] for r in period) / curve[start] for k in keys}
    net = 100 * (curve[end] / curve[start] - 1)
    if abs(net - fsum(contributions.values())) > 1e-6:
        raise ValueError("window mismatch")
    exposure = {
        k: 100
        * fsum(r[k + "_capital"] / curve[i] for i, r in enumerate(period, start))
        / len(period)
        for k in keys[-3:]
    }
    return {
        "net_pct": net,
        "sessions": len(period),
        "contributions_pp": contributions,
        "average_open_value_pct_prior_nav": exposure,
    }


def measure(panel, curve, fills, inputs, changes):
    raw, days = panel[0], panel[-1]
    actions, _, moves, _, verified, gaps = inputs
    schedule = peer.study.research.daily_rank_first_schedule(days)
    history = defaultdict(list)
    for f in fills:
        history[f[0], str(f[-1])].append(f)
    books = {str(s): {} for s in set(schedule.values())}
    prices = {}
    tags = {s: {} for s in books}
    rows = []
    for i, d in enumerate(days):
        if i:
            prior = days[i - 1]
            tags[str(schedule[prior])] = changes[prior]
        totals = Counter()
        next_prices = {}
        for sleeve, book in books.items():
            carried = timing.transition(
                book, prices, actions.get(d, {}), moves.get(d, {})
            )
            trades = history.pop((d, sleeve), [])
            books[sleeve], marks, _ = timing.session(
                d, raw, carried, trades, gaps, verified
            )
            next_prices.update(marks)
            totals.update(partition(carried, trades, marks, raw, d, tags[sleeve]))
        pnl = fsum(v for k, v in totals.items() if not k.endswith("_capital"))
        if abs(pnl - (curve[i + 1] - curve[i])) > 0.01:
            raise ValueError(f"balance mismatch {d}")
        rows.append(totals)
        prices = next_prices
    if history:
        raise ValueError("unmatched fills")
    return summarize(days, curve, rows)


def capture(changes):
    factory = peer.conditional

    def conditional(review, *args):
        changes.clear()
        for_decision = {}

        def observe(day, book, weights):
            native = review(day, book, weights)
            for_decision[day] = set(native)
            return native

        decide = factory(observe, *args)

        def tagged(day, book, weights):
            revised = decide(day, book, weights)
            native = for_decision.pop(day)
            changes[day] = dict.fromkeys(
                revised.keys() - native, "retained"
            ) | dict.fromkeys(native - revised.keys(), "displaced")
            return revised

        return tagged

    return conditional


def main(original):
    reference = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != reference["runner"]:
        raise ValueError("source changed or existing output")
    prior = peer.study.capacity.audit_run
    changes = {}
    pairs = []
    control = []
    expected = {
        r["nav_sha256"]
        for r in json.loads(peer.study.OUTPUT.read_bytes())["results"]
        if r["cohort"] == "bear_hold" and r["cap_fraction"]
    }

    def audit(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = prior(engine, panel, curve, fills, account, terminal, budget, inputs)
        if row["nav_sha256"] in expected:
            expected.remove(row["nav_sha256"])
            control.append((panel, list(curve), list(fills), inputs))
        elif control:
            trial = reference["trials"][len(pairs)]["account"]
            peer.study.match_account(row, trial)
            pairs.append(
                {
                    "extra": trial["extra_round_trip_bps"],
                    "control": measure(*control.pop(), changes),
                    "trial": measure(panel, curve, fills, inputs, changes),
                }
            )
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(peer, "conditional", capture(changes)),
        patch.object(peer.study.capacity, "audit_run", audit),
    ):
        peer.main(original)
        if (
            expected
            or control
            or len(pairs) != 2
            or json.loads(peer.OUTPUT.read_bytes()) != reference
        ):
            raise ValueError("changed accounts")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "start_close": str(START),
                "end_close": str(END),
                "source": checksum(peer.OUTPUT),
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
