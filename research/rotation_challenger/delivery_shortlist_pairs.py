"""Matched next-open outcomes for stocks entering and leaving the alternative shortlist."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_resilience_parts as parts
from delivery_daytime import label
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_shortlist_pairs_v1.json")


def delta(native, changed):
    if len(native) != len(changed):
        raise ValueError("unequal shortlist sizes")
    return {
        "added": sorted(set(changed) - set(native)),
        "displaced": sorted(set(native) - set(changed)),
    }


def summary(rows):
    result = {"dates": len(rows)}
    for key in ("added", "displaced"):
        result[key] = {
            "return_pct": mean(mean(r[key]) for r in rows),
            "win_pct": 100 * mean(mean(v > 0 for v in r[key]) for r in rows),
        }
    result["edge_pp"] = (
        result["added"]["return_pct"] - result["displaced"]["return_pct"]
    )
    return result


def collect(groups, day, span, i, row):
    groups["all"].append(row)
    if day.year >= 2016 and span[-1].year <= 2025:
        groups["decade"].append(row)
        groups[f"offset_{i % 21}"].append(row)
        if day.year == span[-1].year:
            groups[str(day.year)].append(row)
        for start, end in ((2016, 2020), (2021, 2025), (2023, 2025)):
            if start <= day.year and span[-1].year <= end:
                groups[f"{start}-{end}"].append(row)


def evaluate(args, prepared, ranks, targets, revised):
    parts.check_ranks(ranks, revised)
    panel = args[1]
    days = panel[-1]
    orders = prepared[1]
    results = []
    for cost in (0, 25):
        counts = Counter()
        groups = defaultdict(list)
        for day, i in sorted(prepared[4].items()):
            if days[i] != day:
                raise ValueError("misaligned review")
            changes = delta(orders[i]["breadth"], targets[i]["breadth"])
            if not changes["added"]:
                continue
            counts["changed"] += 1
            span = days[i : i + 22]
            if len(span) != 22:
                counts["terminal"] += 1
                continue
            row = {"added": [], "displaced": []}
            for side, names in changes.items():
                for name in names:
                    reason, value, _ = label(
                        panel[0],
                        span,
                        name,
                        prepared[5],
                        args[-1],
                        Decimal(cost) / 20000,
                    )
                    counts[side + "_" + reason] += 1
                    if value is not None:
                        row[side].append(value)
            if any(len(row[s]) != len(changes[s]) for s in changes):
                counts["incomplete"] += 1
                continue
            collect(groups, day, span, i, row)
        results.append(
            {
                "extra": cost,
                "counts": counts,
                "groups": {k: summary(v) for k, v in groups.items()},
            }
        )
    return results


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(parts, "OUTPUT", Path(tmp) / "study.json"),
        patch.object(parts, "mixed", evaluate),
    ):
        parts.main(original)
        data = json.loads(parts.OUTPUT.read_bytes())
    data["framework"] = data.pop("runner")
    data["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as out:
        json.dump(data, out, indent=2, allow_nan=False)
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
