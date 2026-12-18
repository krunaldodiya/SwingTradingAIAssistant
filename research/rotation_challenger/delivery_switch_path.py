"""Interim marks for the pre-existing same-industry retention pairs."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_peer_switch as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_switch_path_v1.json")


def path(series, span):
    if len(span) != 22:
        raise ValueError("incomplete horizon")
    entry = study.quote(series, span[1], "open")
    marks = [study.quote(series, d, "close") for d in span[1:-1]]
    marks.append(study.quote(series, span[-1], "open"))
    if not entry or not all(marks):
        return None
    peak = entry
    fall = 0
    for p in marks:
        peak = max(peak, p)
        fall = max(fall, 1 - p / peak)
    return {
        "adverse": 100 * max(0, 1 - min(marks) / entry),
        "drawdown": 100 * fall,
        "below": 100 * sum(p < entry for p in marks[:-1]) / 20,
        "loss10": 100 * int(min(marks) <= 0.9 * entry),
    }


def cohorts(day, end, prior, i, breadth):
    if breadth is None:
        state = "unknown"
    elif 0 <= breadth <= 100:
        state = "thin" if breadth < 50 else "broad"
    else:
        raise ValueError("invalid breadth")
    kind = "fresh" if prior is None or i - prior > 20 else "repeat"
    labels = ["all", state, kind, kind + "/" + state]
    if day.year >= 2016 and end.year <= 2020:
        labels.extend("early/" + k for k in labels.copy())
    elif day.year >= 2021 and end.year <= 2025:
        labels.extend("late/" + k for k in labels.copy())
    return labels


def compare(args, events, expected):
    raw, days = args[1][0], args[1][-1]
    breadth = args[2][1][4]
    groups = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    last = {}
    for i, d in enumerate(days):
        for pair in events[d]:
            key = pair[:2]
            prior = last.get(key)
            last[key] = i
            span = days[i : i + 22]
            reason, item = study.sample(pair, span, raw, args[9], args[-1], args[7])
            counts[reason] += 1
            if item is None:
                continue
            keep, switch = (path(raw[s], span) for s in key)
            if keep is None or switch is None:
                counts["missing_path"] += 1
                continue
            for k in keep:
                item["keep_" + k] = keep[k]
                item["switch_" + k] = switch[k]
                item["reduction_" + k] = switch[k] - keep[k]
            for k in cohorts(d, span[-1], prior, i, breadth.get(d)):
                groups[k][d].append(item)
    if counts["measured"] != expected["counts"]["measured"]:
        raise ValueError("sample differs")
    results = {k: study.summary(g) for k, g in groups.items()}
    if results["all"]["pairs"] + counts["missing_path"] != counts["measured"]:
        raise ValueError("incomplete path accounting")
    return {"extra": args[7], "counts": counts, "results": results}


def main(original):
    ref = json.loads(study.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(study.__file__)) != ref["runner"]:
        raise ValueError("changed source or output already exists")
    reports = []
    prior = study.measure

    def capture(args, events):
        row = prior(args, events)
        reports.append(compare(args, events, row))
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "comparison.json"),
        patch.object(study, "measure", capture),
    ):
        study.main(original)
        if json.loads(study.OUTPUT.read_bytes()) != ref or len(reports) != 2:
            raise ValueError("reproduction failed")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(study.OUTPUT),
                "runner": checksum(Path(__file__)),
                "reports": reports,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
