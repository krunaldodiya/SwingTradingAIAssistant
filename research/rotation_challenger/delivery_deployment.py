"""Measure whole-account closing deployment against the frozen capacity replay."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean, median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_reference_diagnostic import checksum

REFERENCE = "1bbdefc60957327b32844e390eb68008dcae6b1ec1bf31e169a7c39226f8d3c8"
OUTPUT = Path(__file__).with_name("delivery_deployment_v1.json")


def summarize(days, curve, fills, orders):
    flows = defaultdict(float)
    buys = defaultdict(set)
    for day, _, name, side, q, p, fee, _ in fills:
        if side not in ("BUY", "SELL"):
            raise ValueError("invalid side")
        flows[day] += (1 if side == "SELL" else -1) * q * p - fee
        if side == "BUY":
            buys[day].add(name)
    cash = curve[0]
    samples = []
    initial = []
    counts = Counter()
    for day, nav, order in zip(
        days, curve[1:], (orders[i] for i in range(len(days))), strict=True
    ):
        cash += flows.pop(day, 0)
        if not nav > 0 or not -0.01 <= cash <= nav + 0.01:
            raise ValueError("invalid account")
        percent = 100 * cash / nav
        samples.append(percent)
        counts[len(order["breadth"])] += 1
        if len(initial) < 6:
            initial.append(
                {
                    "day": str(day),
                    "buy_symbols": len(buys[day]),
                    "cash_pct": percent,
                    "nav": nav,
                    "cash": cash,
                }
            )
    if flows:
        raise ValueError("off-calendar trade")
    return {
        "sessions": len(days),
        "initial": initial,
        "mean_cash_pct": fmean(samples),
        "median_cash_pct": median(samples),
        "at_least_75pct_cash": sum(x >= 75 for x in samples),
        "shortlist_sizes": dict(sorted(counts.items())),
    }


def main(repo):
    if checksum(study.OUTPUT) != REFERENCE or OUTPUT.exists():
        raise ValueError("changed controls or existing report")
    reference = json.loads(study.OUTPUT.read_bytes())
    original = study.replay
    annual = study.annual_balances
    accounts = []

    def replay(*args):
        cohort, extra, capped = args[6:9]

        def audit(days, curve, fills, terminal):
            result = annual(days, curve, fills, terminal)
            if capped:
                accounts.append(
                    dict(
                        cohort=cohort,
                        extra=extra,
                        **summarize(days, curve, fills, args[3]),
                    )
                )
            return result

        with patch.object(study, "annual_balances", audit):
            return original(*args)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(study, "OUTPUT", Path(folder) / "comparison.json"),
        patch.object(study, "replay", replay),
    ):
        study.main(repo)
        if json.loads(study.OUTPUT.read_bytes()) != reference or len(accounts) != 4:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as fp:
        json.dump(
            {
                "source": REFERENCE,
                "runner": checksum(Path(__file__)),
                "accounts": accounts,
            },
            fp,
            indent=2,
            allow_nan=False,
        )
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
