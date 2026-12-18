"""Separate same-evening substitution outcomes by pre-existing close regimes."""

import argparse
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_shortlist_pairs as pairs
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_pair_regimes_v1.json")
BASE = pairs.evaluate
COLLECT = pairs.collect


def labels(regime, breadth):
    if regime not in {"unknown", "bear", "rally", "sideways"}:
        raise ValueError("invalid market classification")
    if breadth is None:
        participation = "missing"
    elif not isfinite(breadth) or not 0 <= breadth <= 100:
        raise ValueError("invalid breadth")
    else:
        participation = "thin" if breadth < 50 else "broad"
    return regime, participation, f"{regime}/{participation}"


def split(groups, day, span, i, row, tags):
    COLLECT(groups, day, span, i, row)
    for start, end in ((2016, 2025), (2016, 2020), (2021, 2025), (2023, 2025)):
        if start <= day.year and span[-1].year <= end:
            for tag in tags:
                groups[f"market/{start}-{end}/{tag}"].append(row)


def evaluate(args, prepared, *rest):
    regimes = prepared[3]
    breadth = prepared[0][1][4]

    def collect(groups, day, span, i, row):
        split(groups, day, span, i, row, labels(regimes[day][0], breadth.get(day)))

    with patch.object(pairs, "collect", collect):
        return BASE(args, prepared, *rest)


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    source = pairs.OUTPUT
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(pairs, "OUTPUT", Path(tmp) / "matched.json"),
        patch.object(pairs, "evaluate", evaluate),
    ):
        pairs.main(original)
        data = json.loads(pairs.OUTPUT.read_bytes())
    result = {}
    for arm in data["results"]:
        rows = arm["groups"]
        result[str(arm["extra"])] = {
            k: rows.pop(k) for k in list(rows) if k.startswith("market/")
        }
    if data != json.loads(source.read_bytes()):
        raise ValueError("paired results changed")
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(source),
                "groups": result,
            },
            out,
            allow_nan=False,
            indent=2,
        )
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
