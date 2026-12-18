"""Offline daily shortlist priority by previous twenty-session traded value."""

import argparse
import json
from collections import Counter
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_steady as framework
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_liquid_priority_v1.json")


def priority(ranks, members, lookup, day, counts):
    observed = {s: lookup(s, day) for s in members}
    values = {s: v for s, v in observed.items() if isfinite(v) and v > 0}
    amounts = sorted(values.values(), reverse=True)
    if len(amounts) <= 200 or amounts[199] == amounts[200]:
        counts["indeterminate"] += 1
        return {}
    counts["usable"] += 1
    return {s: values[s] >= amounts[199] for s in ranks[:20] if s in values}


def experiment(args, prepared, ranks):
    engine, panel = args[:2]
    features, orders, _, regimes, indices, inputs, _ = prepared
    labels = features[2]
    membership = features[3]
    counts = Counter()
    targets = {}
    for day, i in indices.items():
        snap = membership.snapshot_for(day)
        if snap is None:
            raise ValueError("missing historical pool")
        members = panel[0].keys() & snap.members
        flags = priority(ranks[i], members, args[-1], day, counts)
        revised = framework.reorder(ranks[i], flags)
        chosen = engine.rotation.choose(revised, labels)
        native = orders[i]["breadth"]
        if len(chosen) != len(native):
            counts["size_fallback"] += 1
            chosen = list(native)
        counts["changed_set"] += set(chosen) != set(native)
        counts["changed_order"] += chosen != list(native)
        counts["promoted"] += len(set(chosen) - set(native))
        counts["original_liquid_in_top20"] += sum(bool(flags.get(s)) for s in native)
        counts["new_liquid_in_top20"] += sum(bool(flags.get(s)) for s in chosen)
        targets[i] = {
            **orders[i],
            "breadth": dict(zip(chosen, native.values(), strict=True)),
        }
    results = []
    for extra in (0, 25):
        review = framework.NATIVE_REVIEW(
            True, [], engine, ranks, indices, regimes, labels, inputs[4]
        )
        result = framework.NATIVE_REPLAY(
            engine,
            panel,
            features,
            targets,
            args[4],
            args[5],
            "bear_hold",
            extra,
            True,
            inputs,
            args[10],
            review,
            args[-1],
        )
        if result["status"] != "VERIFIED" or not counts["changed_set"]:
            raise ValueError(result["status"])
        results.append({"counts": counts, "account": result})
    return results


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "accounts.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(original)
        data = json.loads(framework.OUTPUT.read_bytes())
    data["framework"] = data.pop("runner")
    data["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
