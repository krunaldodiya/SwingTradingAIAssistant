"""Prequential twenty-session probabilities for native shortlisted companies."""

import argparse
import json
from collections import Counter, defaultdict, deque
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_split_controls as split
from delivery_daytime import label
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_signal_calibration_v1.json")


def forecasts(rows):
    history = defaultdict(Counter)
    dates = defaultdict(set)
    pending = deque()
    previous = None
    for day, end, rank, market, y in rows:
        if (
            end <= day
            or y not in (0, 1)
            or (previous and (day < previous[0] or end < previous[1]))
        ):
            raise ValueError("invalid horizon")
        previous = day, end
        while pending and pending[0][1] < day:
            start, _, keys, win = pending.popleft()
            for key in keys:
                history[key].update(n=1, wins=win)
                dates[key].add(start)
        keys = {"pool": "all", "rank": ("rank", rank), "market": ("market", market)}
        pending.append((day, end, tuple(keys.values()), y))
        if all(history[k]["n"] >= 100 and len(dates[k]) >= 10 for k in keys.values()):
            yield (
                day,
                end,
                y,
                {
                    model: history[k]["wins"] / history[k]["n"]
                    for model, k in keys.items()
                },
            )


def summarize(rows):
    stats = defaultdict(Counter)
    for day, end, y, p in forecasts(rows):
        if day.year < 2016 or end.year > 2025:
            continue
        groups = ["decade"]
        if end.year <= 2020:
            groups.append("early")
        if day.year >= 2021:
            groups.append("late")
        for group in groups:
            for model, prob in p.items():
                for key in (
                    group + "/" + model,
                    group + "/" + model + "/" + str(int(prob * 10)),
                ):
                    stats[key].update(
                        n=1, wins=y, predicted=prob, brier=(prob - y) ** 2
                    )
    return {
        k: {
            field: v if field in ("n", "wins") else v / r["n"] for field, v in r.items()
        }
        for k, r in stats.items()
    }


def run(args, prepared, cost):
    raw = args[1][0]
    days = args[1][-1]
    _, orders, _, regimes, indices, inputs, _ = prepared
    counts = Counter()
    rows = []
    for day, i in sorted(indices.items()):
        if days[i] != day:
            raise ValueError("misaligned date")
        span = days[i : i + 22]
        for rank, name in enumerate(orders[i]["breadth"], 1):
            counts["appearances"] += 1
            if len(span) != 22:
                counts["terminal"] += 1
                continue
            reason, value, _ = label(
                raw, span, name, inputs, args[-1], Decimal(cost) / 20000
            )
            counts[reason] += 1
            if value is not None:
                rows.append((day, span[-1], rank <= 5, regimes[day][0], int(value > 0)))
    return {"coverage": counts, "scores": summarize(rows)}


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    source = split.OUTPUT
    saved = []
    prepare = split.prepare

    def capture(args, cases):
        data = prepare(args, cases)
        saved.append((args, data))
        return data

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(split, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(split, "prepare", capture),
    ):
        split.main(original)
        if (
            json.loads(source.read_bytes()) != json.loads(split.OUTPUT.read_bytes())
            or len(saved) != 1
        ):
            raise ValueError("split control changed")
    result = {str(cost): run(*saved[0], cost) for cost in (0, 25)}
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "source": checksum(source),
                "runner": checksum(Path(__file__)),
                "results": result,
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
