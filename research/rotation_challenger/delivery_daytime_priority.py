"""Prioritize weaker trailing daytime strength only within native requests."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_cash_sources import REFERENCE
from delivery_costs import DeliveryExecution
from delivery_daytime import strength
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_daytime_priority_v1.json")


def paired_plan(plan, raw, window, counts):
    def compare(book, cash, weights, closes, equity, *args, **kwargs):
        original = plan(book, cash, weights, closes, equity, *args, **kwargs)
        requested = kwargs["requested"]
        span = window.pop()
        names = [s for s in weights if s in requested]
        counts["reviews"] += 1
        if len(names) < 2:
            return original
        scores = {s: strength(raw[s], span) for s in names}
        if None in scores.values():
            counts["missing"] += 1
            return original
        ranked = sorted(names, key=scores.get)
        if ranked == names:
            return original
        counts["reordered"] += 1
        revised = {s: weights[s] for s in ranked}
        revised.update(weights)
        same = {}
        trial = plan(
            book, cash, revised, closes, equity, *args, **{**kwargs, "requested": same}
        )
        if same != requested or trial[0] != original[0] or revised != weights:
            raise ValueError("selection, targets or sale plan changed")
        if trial[1] == original[1]:
            return original
        counts["different_reservations"] += 1
        return trial

    return compare


def bind(trial_review, windows, pending):
    def dated(day, book, weights):
        if pending:
            raise ValueError("unconsumed close")
        pending.append(windows[day])
        return trial_review(day, book, weights)

    return dated


def main(original):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("output exists or reference changed")
    ref = json.loads(study.OUTPUT.read_bytes())
    prior = study.replay
    review = study.retention_review
    planner = DeliveryExecution.planner
    trials = []
    isolated = []

    def factory(enabled, changed, *args):
        if isolated:
            raise ValueError("review order mismatch")
        isolated.append(review(enabled, [], *args))
        return review(enabled, changed, *args)

    def replay(*args):
        trial_review = isolated.pop()
        control = prior(*args)
        if args[6] != "bear_hold" or not args[8]:
            return control
        counts = Counter()

        raw, days = args[1][0], args[1][-1]
        windows = {d: days[max(0, i - 59) : i + 1] for i, d in enumerate(days)}
        pending = []

        dated = bind(trial_review, windows, pending)

        def trial_planner(instance, native):
            return paired_plan(planner(instance, native), raw, pending, counts)

        with patch.object(DeliveryExecution, "planner", trial_planner):
            trial = prior(*args[:-2], dated, args[-1])
        if (
            pending
            or counts["reviews"] != len(days)
            or not counts["different_reservations"]
            or trial["status"] != "VERIFIED"
        ):
            raise ValueError("trial failed or rule never triggered")
        trials.append({"counts": counts, "account": trial})
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "comparison.json"),
        patch.object(study, "retention_review", factory),
        patch.object(study, "replay", replay),
    ):
        study.main(original)
        if isolated or len(trials) != 2 or json.loads(study.OUTPUT.read_bytes()) != ref:
            raise ValueError("reference changed")
    with OUTPUT.open("x") as handle:
        json.dump(
            {"source": REFERENCE, "runner": checksum(Path(__file__)), "trials": trials},
            handle,
            allow_nan=False,
            indent=2,
        )
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
