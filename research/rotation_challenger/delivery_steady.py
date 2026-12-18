"""Steady momentum ranking comparison using the same split-corrected inputs."""

import argparse
import json
from collections import Counter
from math import prod
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_split_controls as split
import signal_funnel
from delivery_reference_diagnostic import checksum

NATIVE_REVIEW = split.study.retention_review
NATIVE_REPLAY = split.study.replay
OUTPUT = Path(__file__).with_name("delivery_steady_v1.json")


def sustained(series, window):
    _, rs = signal_funnel.aligned_eq_returns(series, window)
    if not rs:
        return None
    return prod(1 + r for r in sorted(rs)[:-3]) > 1 + 1e-12


def reorder(ranked, flags):
    known = [s for s in ranked[:20] if flags.get(s) is not None]
    reordered = iter(sorted(known, key=lambda s: not flags[s]))
    return [
        next(reordered) if i < 20 and flags.get(s) is not None else s
        for i, s in enumerate(ranked)
    ]


def experiment(args, prepared, ranks):
    engine, panel = args[:2]
    features, orders, _, regimes, indices, inputs, _ = prepared
    data, cross, labels = features[:3]
    calendar = cross[0]
    positions = {d: i for i, d in enumerate(calendar)}
    counts = Counter()
    revised = {}
    targets = {}
    for day, i in indices.items():
        end = positions[day]
        window = calendar[max(0, end - 60) : end + 1]
        unknown = set().union(*(inputs[8].get(d, ()) for d in window))
        flags = {
            s: sustained(data.get(s), window) for s in ranks[i][:20] if s not in unknown
        }
        revised[i] = reorder(ranks[i], flags)
        native = orders[i]["breadth"]
        chosen = engine.rotation.choose(revised[i], labels)
        if len(chosen) != len(native):
            revised[i] = ranks[i]
            chosen = list(native)
            counts["size_fallback"] += 1
        counts["reviews"] += 1
        counts["changed_set"] += set(chosen) != set(native)
        counts["changed_order"] += chosen != list(native)
        counts["promoted"] += len(set(chosen) - set(native))
        counts["unavailable"] += sum(flags.get(s) is None for s in ranks[i][:20])
        targets[i] = {
            **orders[i],
            "breadth": dict(zip(chosen, native.values(), strict=True)),
        }
    results = []
    for extra in (0, 25):
        review = NATIVE_REVIEW(
            True, [], engine, revised, indices, regimes, labels, inputs[4]
        )
        result = NATIVE_REPLAY(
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
        results.append({"account": result, "counts": counts})
    return results


def main(original):
    reference = json.loads(split.OUTPUT.read_bytes())
    if (
        OUTPUT.exists()
        or checksum(Path(split.__file__)) != reference["runner"]
        or checksum(split.AUDIT) != reference["audit"]
    ):
        raise ValueError("changed controls or existing receipt")
    prepare = split.prepare
    results = []

    saved = []

    def capture(args, cases):
        prepared = prepare(args, cases)
        saved.append((args, prepared))
        return prepared

    def compare(args, prepared):
        engine, panel = args[:2]
        orders, ranks = engine.rank_first_order_provenance(
            prepared[0], panel[0], review_indices=range(len(panel[-1]))
        )
        if any(
            list(orders[i]["breadth"].items())
            != list(prepared[1][i]["breadth"].items())
            for i in orders
        ):
            raise ValueError("rank differs from corrected control")
        results.extend(experiment(args, prepared, ranks))

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(split, "OUTPUT", Path(tmp) / "reference.json"),
        patch.object(split, "prepare", capture),
    ):
        split.main(original)
        if json.loads(split.OUTPUT.read_bytes()) != reference or len(saved) != 1:
            raise ValueError("corrected reference mismatch")
    compare(*saved.pop())
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(split.OUTPUT),
                "returns": checksum(Path(signal_funnel.__file__)),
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
