"""Test avoiding within-industry replacement of top-20 incumbents during rallies."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_cash_sources import REFERENCE
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_sector_hold_v1.json")


def keep_peer(book, ranking, targets, industries, veto):
    """Use one eligible incumbent per new slot without moving its industry or weight."""
    available = [
        s
        for s in ranking[:20]
        if book.get(s, 0) > 0
        and s not in targets
        and s not in veto
        and industries.get(s)
    ]
    result = {}
    for name, weight in targets.items():
        chosen = name
        if not book.get(name, 0) and name not in veto:
            peer = next(
                (s for s in available if industries[s] == industries.get(name)), None
            )
            if peer is not None:
                available.remove(peer)
                chosen = peer
        result[chosen] = weight
    if [(industries[s], w) for s, w in result.items()] != [
        (industries[s], w) for s, w in targets.items()
    ]:
        raise ValueError("industry weights changed")
    return result


def conditional(review, rankings, indexes, regimes, industries, announced, counts):
    def decide(day, book, weights):
        counts["reviews"] += 1
        native = review(day, book, weights)
        if regimes[day][0] != "rally":
            return native
        counts["rally_reviews"] += 1
        revised = keep_peer(
            book,
            rankings[indexes[day]],
            native,
            industries,
            set((announced or {}).get(day, ())),
        )
        counts["avoided_targets"] += len(native.keys() - revised.keys())
        counts["changed_reviews"] += revised != native
        return revised

    return decide


def main(original):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("output exists or reference changed")
    ref = json.loads(study.OUTPUT.read_bytes())
    prior = study.replay
    review = study.retention_review
    trials = []
    isolated = []

    def factory(enabled, changed, *args):
        if isolated:
            raise ValueError("review order mismatch")
        isolated.append((review(enabled, [], *args), args[1:]))
        return review(enabled, changed, *args)

    def replay(*args):
        trial_review, context = isolated.pop()
        control = prior(*args)
        if args[6] != "bear_hold" or not args[8]:
            return control
        counts = Counter()

        dated = conditional(trial_review, *context, counts)
        trial = prior(*args[:-2], dated, args[-1])
        if (
            counts["reviews"] != len(args[1][-1])
            or not counts["changed_reviews"]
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
