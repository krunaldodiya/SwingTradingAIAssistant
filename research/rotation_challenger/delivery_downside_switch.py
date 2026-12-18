"""Retrospective rally switch comparison using the same split-corrected inputs."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
import delivery_split_controls as split
import signal_funnel
from delivery_reference_diagnostic import checksum

NATIVE_REVIEW = split.study.retention_review
NATIVE_REPLAY = split.study.replay
OUTPUT = Path(__file__).with_name("delivery_downside_switch_v1.json")


def downside(series, window):
    _, values = signal_funnel.aligned_eq_returns(series, window)
    if not values:
        return None
    return sum(min(0, r) ** 2 for r in values) / len(values)


def choose(book, ranking, targets, labels, veto, measure, counts):
    labels = dict.fromkeys(targets) | labels
    kept = peer.keep_peer(book, ranking, targets, labels, veto)
    result = {}
    for new, old in zip(targets, kept, strict=True):
        chosen = new
        if old != new:
            counts["possible"] += 1
            if measure is None:
                chosen = old
            else:
                a, b = measure(old), measure(new)
                if a is None or b is None:
                    counts["incomplete"] += 1
                elif a < b:
                    chosen = old
            counts["kept"] += chosen == old
        result[chosen] = targets[new]
    if len(result) != len(targets) or [
        (labels.get(s), w) for s, w in targets.items()
    ] != [(labels.get(s), w) for s, w in result.items()]:
        raise ValueError("target weights or industries changed")
    return result


def experiment(args, prepared, ranks, extra, filtered):
    engine, panel = args[:2]
    features, orders, _, regimes, indices, inputs, _ = prepared
    data, cross, industries = features[:3]
    labels = {
        s: g for s, g in industries.items() if engine.rotation.has_industry_label(g)
    }
    native = NATIVE_REVIEW(
        True, [], engine, ranks, indices, regimes, industries, inputs[4]
    )
    calendar = cross[0]
    positions = {d: i for i, d in enumerate(calendar)}
    counts = Counter()

    def review(day, book, weights):
        counts["reviews"] += 1
        original = native(day, book, weights)
        if regimes[day][0] != "rally":
            return original
        end = positions[day]
        window = calendar[max(0, end - 60) : end + 1]
        unknown = set().union(*(inputs[8].get(d, ()) for d in window))

        def measure(name):
            return None if name in unknown else downside(data.get(name), window)

        revised = choose(
            book,
            ranks[indices[day]],
            original,
            labels,
            set((inputs[4] or {}).get(day, ())),
            measure if filtered else None,
            counts,
        )
        counts["changed_dates"] += original != revised
        return revised

    result = NATIVE_REPLAY(
        engine,
        panel,
        features,
        orders,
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
    if (
        counts["reviews"] != len(indices)
        or not counts["kept"]
        or result["status"] != "VERIFIED"
    ):
        raise ValueError("incomplete replay " + result["status"])
    return {"lower_downside_required": filtered, "counts": counts, "account": result}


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
        for extra in (0, 25):
            for filtered in (False, True):
                print("peer replay", extra, filtered, flush=True)
                results.append(experiment(args, prepared, ranks, extra, filtered))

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
                "peer": checksum(Path(peer.__file__)),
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
