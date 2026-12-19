"""Partition closing cash by elapsed buying opportunities under fixed historical fills."""

import argparse
import json
from collections import Counter, defaultdict
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_full_target as base

OUTPUT = Path(__file__).with_name("delivery_cash_wait_v1.json")
SOURCE = "d9601e51e051eb2f7dc2d0c8b9512c5a8653b6b54e78f19725dad9f1c69352a6"
PHASES = ("0", "5", "10", "15")


def _opening_flows(fills):
    flows = defaultdict(Counter)
    for d, stage, _, side, q, p, fee, key in fills:
        if key not in PHASES or stage != "OPEN" or side not in ("BUY", "SELL"):
            raise ValueError("unexpected fill")
        flows[d][key, side] += q * p + fee if side == "BUY" else q * p - fee
    return flows


def measure(days, curve, fills, terminal):
    flows = _opening_flows(fills)
    balances = dict.fromkeys(PHASES, curve[0] / 4)
    waiting = Counter()
    unstarted = set(PHASES)
    total = Counter()
    for i, (day, nav) in enumerate(zip(days, curve[1:], strict=True)):
        active = PHASES[(i - 1) % 4] if i else None
        if active is not None:
            waiting[active] = 0.0
            unstarted.discard(active)
        today = flows.pop(day, Counter())
        recent = 0.0
        for phase in PHASES:
            buy = today[phase, "BUY"]
            sale = today[phase, "SELL"]
            if (buy and phase != active) or buy > balances[phase] + 0.01:
                raise ValueError("unexpected funding")
            balances[phase] += sale - buy
            if balances[phase] < -0.01:
                raise ValueError("cash deficit")
            waiting[phase] = min(
                max(waiting[phase] + sale, 0.0), max(balances[phase], 0.0)
            )
            recent += max(sale, 0.0)
        cash = sum(balances.values())
        if not nav > 0 or cash > nav + 0.01:
            raise ValueError("equity mismatch")
        initial = sum(balances[k] for k in unstarted)
        pending = sum(waiting.values())
        if pending + initial > cash + 0.01 or recent > pending + 0.01:
            raise ValueError("overlapping cash buckets")
        total.update(
            {
                "cash": cash / nav,
                "initial": initial / nav,
                "sales_today": recent / nav,
                "earlier_sales_waiting": (pending - recent) / nav,
                "other": (cash - initial - pending) / nav,
                "sale_wait_over_five": int(pending / nav > 0.05 + 1e-10),
            }
        )
    if (
        flows
        or set(terminal) != set(PHASES)
        or any(
            not isclose(balances[k], terminal[k]["cash_inr"], abs_tol=0.01, rel_tol=0)
            for k in PHASES
        )
    ):
        raise ValueError("unmatched settlement")
    count = total.pop("sale_wait_over_five")
    return {
        "sessions": len(days),
        "sale_wait_over_five": count,
        "mean_pct": {k: 100 * v / len(days) for k, v in total.items()},
    }


def main(repo):
    if OUTPUT.exists() or base.audit.checksum(base.OUTPUT) != SOURCE:
        raise ValueError("existing evidence or changed input")
    ref = json.loads(base.OUTPUT.read_bytes())
    control = json.loads(base.study.OUTPUT.read_bytes())
    annual = base.study.annual_balances
    captured = []

    def record(days, curve, fills, terminal):
        captured.append(measure(days, curve, fills, terminal))
        return annual(days, curve, fills, terminal)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as temp,
        patch.object(base, "OUTPUT", Path(temp) / "full.json"),
        patch.object(base.study, "annual_balances", record),
    ):
        base.main(repo)
        if json.loads(base.OUTPUT.read_bytes()) != ref or len(captured) != 8:
            raise ValueError("trial drift")
    rows = []
    for i, arm in enumerate(ref["results"]):
        baseline = control["results"][i * 3 + 2]
        for position, label, account in (
            (2, "baseline", baseline),
            (3, "full", arm["trial"]),
        ):
            sample = captured[i * 4 + position]
            if not isclose(
                sample["mean_pct"]["cash"],
                account["metrics"]["mean_cash_pct"],
                abs_tol=1e-7,
            ):
                raise ValueError("cash mismatch")
            rows.append({"extra": arm["extra"], "arm": label, **sample})
    with OUTPUT.open("x") as fp:
        json.dump(
            {
                "source": SOURCE,
                "runner": base.audit.checksum(Path(__file__)),
                "rows": rows,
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
