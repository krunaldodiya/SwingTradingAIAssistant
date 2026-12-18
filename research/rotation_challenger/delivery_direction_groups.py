"""Daily research only: derive groups from trailing EQ return signs."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_absolute_control as base
import signal_funnel
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_direction_groups_v1.json")


def groups(order, series, calendar, end, uncertain, counts):
    window = calendar[max(0, end - 60) : end + 1]
    blocked = set().union(*(uncertain.get(d, ()) for d in window))
    anchors = []
    labels = {}
    for name in order:
        status, returns = (
            ("uncertain", ())
            if name in blocked
            else signal_funnel.aligned_eq_returns(series.get(name), window)
        )
        counts[status] += 1
        labels[name] = "solo:" + name
        if not returns:
            continue
        up = sum(1 << i for i, v in enumerate(returns) if v > 0)
        down = sum(1 << i for i, v in enumerate(returns) if v < 0)
        best = 41
        selected = None
        for leader, positive, negative in anchors:
            match = ((positive & up) | (negative & down)).bit_count()
            if match > best:
                selected = leader
                best = match
        if selected is None:
            anchors.append((name, up, down))
            selected = name
        labels[name] = "group:" + selected
    size = Counter(labels.values())
    counts["grouped_three_plus"] += sum(n for n in size.values() if n >= 3)
    return labels


def prepare(args, independent):
    engine = args[0]
    panel, features, orders, absolute, regimes, _ = independent
    calendar = features[1][0]
    index = {day: i for i, day in enumerate(calendar)}
    counts = Counter()
    daily = {}
    ranks = {}
    trial = {}
    for i, day in enumerate(panel[-1]):
        labels = groups(
            absolute[i], features[0], calendar, index[day], args[9][8], counts
        )
        daily[day] = labels

        def overlay(model, scores, _unused, _day, i=i, labels=labels):
            result = engine.rotation.peer_relative_rank(scores, labels)
            if model == "breadth":
                ranks[i] = sorted(result, key=lambda key: (-result[key], key))
            return result

        source = (*features[:2], labels, *features[3:])
        target = engine.rotation.targets(
            source, i, raw_series=panel[0], rank_overlay=overlay
        )
        if set(absolute[i]) != set(ranks[i]) or list(
            target["breadth"]
        ) != engine.rotation.choose(ranks[i], labels):
            raise ValueError("eligible universe changed")
        trial[i] = {**orders[i], "breadth": target["breadth"]}
        counts["changed_dates"] += list(target["breadth"]) != list(orders[i]["breadth"])
        counts["selected"] += len(target["breadth"])
        counts["isolated_missing_selected"] += sum(
            labels[s].startswith("solo:") for s in target["breadth"]
        )
    if regimes != engine.daily_retention_decision_regimes(features, trial):
        raise ValueError("regime mismatch")
    return trial, ranks, daily, counts


def verify_reviews(days, schedule, phases, reviewed):
    expected = [d for phase in phases for d in days if schedule[d] == phase]
    if (
        len(expected) != len(days)
        or len(set(expected)) != len(days)
        or reviewed != expected
    ):
        raise ValueError("review mismatch")


def run(replay, args, independent, prepared):
    engine = args[0]
    panel, features, _, _, regimes, _ = independent
    orders, ranks, daily, counts = prepared
    indices = {day: i for i, day in enumerate(panel[-1])}
    changed = []
    reviewed = []

    def review(day, book, weights):
        reviewed.append(day)
        policy = base.NATIVE_REVIEW(
            True, changed, engine, ranks, indices, regimes, daily[day], args[9][4]
        )
        return policy(day, book, weights)

    account = replay(engine, panel, features, orders, *args[4:-2], review, args[-1])
    if account["status"] == "VERIFIED":
        verify_reviews(panel[-1], args[4], engine.rotation.PHASES, reviewed)
    elif account["status"] not in {"INVALID_ACTION_OR_IDENTITY", "INVALID_VALUATION"}:
        raise ValueError("unexpected account status")
    return {"counts": counts, "weak_changes": len(changed), "account": account}


def main(original):
    reference = json.loads(base.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(base.__file__)) != reference["runner"]:
        raise ValueError("changed control or existing receipt")
    native = base.arm
    results = []
    cached = []

    def arm(replay, args, prepared):
        control = native(replay, args, prepared)
        if not cached:
            cached.append(prepare(args, prepared))
        results.append(run(replay, args, prepared, cached[0]))
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(base, "arm", arm),
    ):
        base.main(original)
        if json.loads(base.OUTPUT.read_bytes()) != reference or len(results) != 2:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(base.OUTPUT),
                "returns_source": checksum(Path(signal_funnel.__file__)),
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
