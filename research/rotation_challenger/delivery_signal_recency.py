"""First shortlist appearance after 20 absent closes versus returning signals."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_signal_calibration as base
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_signal_recency_v1.json")


def classify(orders, days):
    seen = {}
    for i, day in enumerate(days):
        for rank, name in enumerate(orders[i]["breadth"], 1):
            fresh = i - seen.get(name, -21) > 20
            seen[name] = i
            if i >= 20:
                yield day, i, name, rank, fresh


def paired(rows):
    common = [v for v in rows.values() if v[True] and v[False]]
    result = {"dates": len(common)}
    for key, flag in (("fresh", True), ("repeat", False)):
        if common:
            result[key] = {
                "mean_pct": mean(mean(v[flag]) for v in common),
                "wins_pct": 100 * mean(mean(x > 0 for x in v[flag]) for v in common),
            }
    return result


def compare(days, prepared, labels):
    groups = defaultdict(lambda: defaultdict(lambda: {True: [], False: []}))
    training = []
    counts = Counter()
    for day, i, name, rank, fresh in classify(prepared[1], days):
        if i + 21 >= len(days):
            continue
        end = days[i + 21]
        reason, value = labels[day, name]
        counts[("fresh/" if fresh else "repeat/") + reason] += 1
        if value is None:
            continue
        if fresh:
            training.append((day, end, rank <= 5, prepared[3][day][0], int(value > 0)))
        if day.year >= 2016 and end.year <= 2025:
            groups["decade"][day][fresh].append(value)
            groups[f"offset_{i % 21}"][day][fresh].append(value)
            if end.year <= 2020:
                groups["early"][day][fresh].append(value)
            if day.year >= 2021:
                groups["late"][day][fresh].append(value)
    return {
        "counts": counts,
        "paired": {k: paired(v) for k, v in groups.items()},
        "fresh_scores": base.summarize(training),
    }


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    source = base.OUTPUT
    results = {}
    original_run = base.run
    label = base.label

    def run(args, prepared, cost):
        labels = {}

        def capture(raw, span, name, *rest):
            result = label(raw, span, name, *rest)
            labels[span[0], name] = result[:2]
            return result

        with patch.object(base, "label", capture):
            control = original_run(args, prepared, cost)
        results[str(cost)] = compare(args[1][-1], prepared, labels)
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(base, "run", run),
    ):
        base.main(original)
        if json.loads(base.OUTPUT.read_bytes()) != json.loads(source.read_bytes()):
            raise ValueError("signal replay changed")
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "source": checksum(source),
                "runner": checksum(Path(__file__)),
                "results": results,
            },
            out,
            indent=2,
            allow_nan=False,
        )
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
