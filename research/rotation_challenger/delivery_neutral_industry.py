"""Ablate artificial peer comparisons while retaining the unknown-bucket slot ceiling."""

import argparse
import json
from collections import Counter
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

NATIVE_REVIEW = peer.study.retention_review
OUTPUT = Path(__file__).with_name("delivery_neutral_industry_v1.json")


def neutral(original, valid, scores, sectors):
    return original(scores, {s: label for s, label in sectors.items() if valid(label)})


def rules(args):
    engine, panel, features = args[:3]
    days = panel[-1]
    rotation = engine.rotation
    rank = partial(neutral, rotation.peer_relative_rank, rotation.has_industry_label)
    with patch.object(rotation, "peer_relative_rank", rank):
        orders, rankings = engine.rank_first_order_provenance(
            features, panel[0], review_indices=range(len(days))
        )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if regimes != engine.daily_retention_decision_regimes(features, args[3]):
        raise ValueError("regimes differ")
    changes = sum(
        list(orders[i]["breadth"]) != list(args[3][i]["breadth"])
        for i in range(len(days))
    )
    return orders, rankings, regimes, changes


def arm(replay, args, prepared, remove_matching):
    engine, panel, features = args[:3]
    orders, rankings, regimes, changes = prepared
    sectors = features[2]
    indices = {d: i for i, d in enumerate(panel[-1])}
    announced = args[9][4]
    native = NATIVE_REVIEW(
        True, [], engine, rankings, indices, regimes, sectors, announced
    )
    eligible = (
        {
            s: v if engine.rotation.has_industry_label(v) else None
            for s, v in sectors.items()
        }
        if remove_matching
        else sectors
    )
    stats = Counter()
    review = peer.conditional(
        native, rankings, indices, regimes, eligible, announced, stats
    )
    output = replay(*args[:3], orders, *args[4:-2], review, args[-1])
    if output["status"] != "VERIFIED" or stats["reviews"] != len(indices):
        raise ValueError("unscored account")
    return {
        "rank_changed_dates": changes,
        "exclude_unknown_matching": remove_matching,
        "counts": stats,
        "account": output,
    }


def main(original):
    ref = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != ref["runner"]:
        raise ValueError("source or output differs")
    prior = peer.study.replay
    prepared = []
    results = []
    seen = set()

    def replay(*args):
        control = prior(*args)
        if args[6] == "bear_hold" and args[8] and args[7] not in seen:
            seen.add(args[7])
            if not prepared:
                prepared.append(rules(args))
            results.extend(
                arm(prior, args, prepared[0], remove) for remove in (False, True)
            )
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "original.json"),
        patch.object(peer.study, "replay", replay),
    ):
        peer.main(original)
        if json.loads(peer.OUTPUT.read_bytes()) != ref or len(results) != 4:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(peer.OUTPUT),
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
