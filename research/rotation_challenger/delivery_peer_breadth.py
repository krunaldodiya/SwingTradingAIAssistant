"""Pair concentrated versus other held capital after the open by preceding breadth."""

import argparse
import json
from collections import Counter, defaultdict
from math import fsum, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_peer_concentration as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_breadth_v1.json")


def pair(row):
    def rate(names):
        value = fsum(row["day_value_" + name] for name in names)
        pnl = fsum(row["day_" + name] for name in names)
        if not isfinite(value) or not isfinite(pnl) or value < 0 or (not value and pnl):
            raise ValueError("inconsistent exposure")
        return 10000 * pnl / value if value else None

    low = rate(("single", "two"))
    high = rate(("three", "four"))
    return None if low is None or high is None else (low, high)


def breakdown(days, rows, breadth, start, end):
    if len(days) != len(rows) or not 0 <= start < end <= len(days):
        raise ValueError("invalid window")
    counts = Counter()
    groups = defaultdict(list)
    for i in range(start, end):
        prior = breadth.get(days[i - 1]) if i else None
        if prior is None:
            counts["no_prior"] += 1
            continue
        if not 0 <= prior <= 100:
            raise ValueError("invalid market breadth")
        bucket = "thin" if prior < 50 else "broad"
        result = pair(rows[i])
        if result is None:
            counts[bucket + "_unpaired"] += 1
        else:
            groups[bucket].append(result)
    output = {}
    for key, pairs in groups.items():
        a, b = zip(*pairs, strict=True)
        n = len(a)
        output[key] = {
            "n": n,
            "one_two_bps": fsum(a) / n,
            "three_four_bps": fsum(b) / n,
            "difference_bps": fsum(y - x for x, y in pairs) / n,
            "three_four_better": sum(y > x for x, y in pairs),
        }
    return {
        "first": str(days[start]),
        "last": str(days[end - 1]),
        "skipped": dict(counts),
        "groups": output,
    }


def windows(days, curve, rows, breadth):
    positions = {d.year: i + 1 for i, d in enumerate(days)}
    spans = {
        "all": (0, len(days)),
        "early": (positions[2015], positions[2020]),
        "late": (positions[2020], positions[2025]),
    }
    for i, (a, b, *_) in enumerate(study.base.timing.top_episodes(curve)):
        spans[f"decline_{i + 1}"] = (a, b)
    return {
        name: breakdown(days, rows, breadth, a, b) for name, (a, b) in spans.items()
    }


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    reference = json.loads(study.OUTPUT.read_bytes())
    reports = []
    breadth = {}
    replay = study.base.peer.study.replay
    original_summary = study.summarize

    def tracked(*args):
        current = args[2][1][4]
        if breadth and breadth != current:
            raise ValueError("breadth mismatch")
        breadth.update(current)
        return replay(*args)

    def summary(days, curve, rows, start, end):
        if start == 0 and end == len(rows):
            reports.append(windows(days, curve, rows, breadth))
        return original_summary(days, curve, rows, start, end)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "concentration.json"),
        patch.object(study, "summarize", summary),
        patch.object(study.base.peer.study, "replay", tracked),
    ):
        study.main(original)
        result = json.loads(study.OUTPUT.read_bytes())
        if (
            result["pairs"] != reference["pairs"]
            or result["source"] != reference["source"]
            or len(reports) != 4
        ):
            raise ValueError("changed accounts")
    pairs = [
        {"extra": r["extra"], "control": reports[2 * i], "trial": reports[2 * i + 1]}
        for i, r in enumerate(reference["pairs"])
    ]
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(study.OUTPUT),
                "concentration_runner": checksum(Path(study.__file__)),
                "pairs": pairs,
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
