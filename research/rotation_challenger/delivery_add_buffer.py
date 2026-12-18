"""Predeclared 3% sleeve addition threshold, no change to trims or exits."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_cash_sources import REFERENCE
from delivery_costs import DeliveryExecution
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_add_buffer_v1.json")


def guarded(native, counts):
    """Filter native requests before the existing rank-ordered delivery reservation."""

    def plan(book, cash, weights, closes, equity, *args, **kwargs):
        sells, buys = native(book, cash, weights, closes, equity, *args, **kwargs)
        requests = kwargs["requested"]
        for name in tuple(requests):
            if book.get(name, 0) <= 0:
                continue
            shortfall = weights[name] * equity - book[name] * closes[name]
            if 0 < shortfall < 0.03 * equity:
                qty, _ = requests.pop(name)
                counts.update(filtered_requests=1, requested_shares=qty)
                buys.pop(name, None)
        return sells, buys

    return plan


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

        def trial_planner(instance, native):
            return planner(instance, guarded(native, counts))

        with patch.object(DeliveryExecution, "planner", trial_planner):
            trial = prior(*args[:-2], trial_review, args[-1])
        if not counts or trial["status"] != "VERIFIED":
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
