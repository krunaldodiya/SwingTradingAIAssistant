"""Recalculate sideways buy targets without weakening the same-book sell plan."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sideways_only as broad
from delivery_reference_diagnostic import checksum

base = broad.study.base
OUTPUT = Path(__file__).with_name("delivery_sideways_buys_v1.json")
SOURCE = "975bbebf1083c66e2772e747aed9dffe068d9ac464a81904b22e25ba4571db48"


def replan(plan, stats, args, kwargs):
    if kwargs["requested"]:
        raise ValueError("stale requests")
    prior = {}
    sales, buys = plan(*args, **{**kwargs, "requested": prior})
    weights = args[2]
    if set(weights.values()) - {0.05, 0.1} or not prior.keys() <= weights.keys():
        raise ValueError("invalid targets")
    revised = {s: 0.1 if s in prior else w for s, w in weights.items()}
    new_sales, new_buys = plan(*args[:2], revised, *args[3:], **kwargs)
    new = kwargs["requested"]
    if sales != new_sales:
        raise ValueError("changed sale")
    if prior.keys() != new.keys() or any(
        new[s][0] < q or new[s][1] != limit for s, (q, limit) in prior.items()
    ):
        raise ValueError("changed buy set or limit")
    stats["eligible"] += 1
    stats["sales_checked"] += len(sales)
    stats["weight_changes"] += int(weights != revised)
    stats["changed_reservations"] += int(buys != new_buys)
    stats["displaced_reservations"] += len(buys.keys() - new_buys.keys())
    return new_sales, new_buys


def run_with_planner(original, args, flags, stats):
    execution = base.study.delivery_costs.DeliveryExecution
    make = execution.planner
    pending = []

    def planner(self, native):
        plan = make(self, native)

        def wrapper(*params, **kwargs):
            if pending and pending.pop():
                return replan(plan, stats, params, kwargs)
            return plan(*params, **kwargs)

        return wrapper

    def review(day, book, weights):
        def defer(selected):
            if pending:
                raise ValueError("unconsumed plan")
            pending.append(flags[str(day)])
            stats["reviews"] += 1
            return selected

        with patch.object(base, "full_target", defer):
            return args[11](day, book, weights)

    with patch.object(execution, "planner", planner):
        row = original(*args[:11], review, args[12])
    if pending:
        raise ValueError("missing last plan")
    return row


def main(repo):
    if OUTPUT.exists() or checksum(broad.OUTPUT) != SOURCE:
        raise ValueError("changed reference or existing evidence")
    ref = json.loads(broad.OUTPUT.read_bytes())
    if (
        checksum(Path(broad.__file__)) != ref["ablation"]
        or checksum(Path(base.__file__)) != ref["runner"]
    ):
        raise ValueError("changed source")
    with patch.object(broad.study, "eligibility", broad.sideways):
        flags = broad.study.load_flags()
    original = base.study.replay
    counts = {k: Counter() for k in flags}

    def replay(*args):
        if args[6] != "bear_hold" or not args[8]:
            return original(*args)
        fee = args[7]
        if [str(d) for d in args[1][-1]] != list(flags[fee]):
            raise ValueError("calendar mismatch")
        return run_with_planner(original, args, flags[fee], counts[fee])

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(base, "OUTPUT", Path(folder) / "trial.json"),
        patch.object(base.study, "replay", replay),
    ):
        base.main(repo)
        doc = json.loads(base.OUTPUT.read_bytes())
        doc["windows"] = broad.study.windows.paired()
    for arm, old in zip(doc["results"], ref["results"], strict=True):
        stats = counts[arm["extra"]]
        if (
            stats["reviews"] != arm["counts"]["reviews"]
            or stats["eligible"] != old["counts"]["eligible"]
            or arm["counts"]["changed"]
        ):
            raise ValueError("plan count mismatch")
        arm["counts"]["pre_planner_changes"] = arm["counts"].pop("changed")
        arm["counts"].update(stats)
        arm["versus_broad_pp"] = broad.compare(old, arm)
    doc.update(broader=SOURCE, planner=checksum(Path(__file__)))
    with OUTPUT.open("x") as f:
        json.dump(doc, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
