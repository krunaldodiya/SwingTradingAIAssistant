"""Test retaining industry peers only outside the leading five native targets."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_protected_slots_v1.json")
ORIGINAL = peer.keep_peer


def protect(book, ranking, targets, industries, veto):
    top = list(targets)[:5]
    revised = ORIGINAL(book, ranking, targets, industries, set(veto).union(top))
    if list(revised.items())[:5] != list(targets.items())[:5]:
        raise ValueError("protected target changed")
    return revised


def main(original):
    reference = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != reference["runner"]:
        raise ValueError("output exists or reference changed")
    native = peer.conditional
    prior = peer.study.replay
    trials = []
    candidate = []

    def capture(review, *args):
        counts = Counter()
        candidate.append((native(review, *args[:-1], counts), counts))
        return native(review, *args)

    def replay(*args):
        result = prior(*args)
        if candidate:
            decide, counts = candidate.pop()
            peer.study.match_account(
                result, reference["trials"][len(trials)]["account"]
            )
            with patch.object(peer, "keep_peer", protect):
                row = prior(*args[:-2], decide, args[-1])
            if (
                row["status"] != "VERIFIED"
                or counts["reviews"] != len(args[1][-1])
                or not counts["changed_reviews"]
            ):
                raise ValueError("missing protected trial")
            trials.append({"account": row, "counts": counts})
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "peer.json"),
        patch.object(peer, "conditional", capture),
        patch.object(peer.study, "replay", replay),
    ):
        peer.main(original)
        if (
            candidate
            or len(trials) != 2
            or json.loads(peer.OUTPUT.read_bytes()) != reference
        ):
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(peer.OUTPUT),
                "runner": checksum(Path(__file__)),
                "trials": trials,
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
