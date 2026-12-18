"""Factorial attribution of static industry rank and slot effects, research only."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_absolute_control as base
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_industry_components_v1.json")


def component(args, independent, *, cap):
    engine, panel, features, original = args[:4]
    rotation = engine.rotation
    relative = rotation.peer_relative_rank
    labels = features[2]
    if not cap:
        panel, features = independent[:2]

    def rank(scores, _groups):
        if cap:
            return rotation.percentiles(scores)
        return relative(scores, labels)

    days = panel[-1]
    with patch.object(rotation, "peer_relative_rank", rank):
        orders, rankings = engine.rank_first_order_provenance(
            features, panel[0], review_indices=range(len(days))
        )
    if cap and rankings != independent[3]:
        raise ValueError("absolute ranking changed")
    for i in range(len(days)):
        names = rotation.choose(rankings[i], labels) if cap else rankings[i][:10]
        if list(orders[i]["breadth"]) != names:
            raise ValueError("industry limit mismatch")
        if not cap and rotation.choose(rankings[i], labels) != list(
            original[i]["breadth"]
        ):
            raise ValueError("peer ranking failed to reconstruct control")
    if engine.daily_retention_decision_regimes(features, orders) != independent[4]:
        raise ValueError("regime drift")
    changes = sum(
        list(orders[i]["breadth"]) != list(original[i]["breadth"]) for i in rankings
    )
    return panel, features, orders, rankings, independent[4], changes


def main(original):
    reference = json.loads(base.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(base.__file__)) != reference["runner"]:
        raise ValueError("changed control or existing receipt")
    native = base.arm
    results = []
    cached = {}

    def arm(replay, args, prepared):
        control = native(replay, args, prepared)
        for cap in (True, False):
            if cap not in cached:
                cached[cap] = component(args, prepared, cap=cap)
            result = native(replay, args, cached[cap])
            results.append({"industry_limit": cap, "peer_rank": not cap, **result})
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(base, "arm", arm),
    ):
        base.main(original)
        if json.loads(base.OUTPUT.read_bytes()) != reference or len(results) != 4:
            raise ValueError("independent control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(base.OUTPUT),
                "results": results,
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
