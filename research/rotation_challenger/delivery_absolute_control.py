"""Measure daily weak-market retention with industry inputs removed."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

NATIVE_REVIEW = peer.study.retention_review
OUTPUT = Path(__file__).with_name("delivery_absolute_control_v1.json")


def independent(panel, features):
    labels = {symbol: f"singleton-{n}" for n, symbol in enumerate(features[0])}

    def replace(source):
        return (*source[:2], labels, *source[3:])

    return replace(panel), replace(features)


def rules(args):
    engine = args[0]
    panel, features = independent(*args[1:3])
    days = panel[-1]
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    for i, ranking in rankings.items():
        if list(orders[i]["breadth"]) != ranking[:10]:
            raise ValueError("singleton industry restricted selection")
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if regimes != engine.daily_retention_decision_regimes(args[2], args[3]):
        raise ValueError("regimes differ")
    changes = sum(
        list(orders[i]["breadth"]) != list(args[3][i]["breadth"])
        for i in range(len(days))
    )
    return panel, features, orders, rankings, regimes, changes


def arm(replay, args, prepared):
    engine = args[0]
    panel, features, orders, rankings, regimes, changes = prepared
    indices = {d: i for i, d in enumerate(panel[-1])}
    changed = []
    review = NATIVE_REVIEW(
        True, changed, engine, rankings, indices, regimes, features[2], args[9][4]
    )
    output = replay(engine, panel, features, orders, *args[4:-2], review, args[-1])
    if output["status"] != "VERIFIED":
        raise ValueError("unscored account")
    return {
        "rank_changed_dates": changes,
        "weak_retention_changes": len(changed),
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
            results.append(arm(prior, args, prepared[0]))
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "original.json"),
        patch.object(peer.study, "replay", replay),
    ):
        peer.main(original)
        if (
            json.loads(peer.OUTPUT.read_bytes()) != ref
            or seen != {0, 25}
            or len(results) != 2
        ):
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
