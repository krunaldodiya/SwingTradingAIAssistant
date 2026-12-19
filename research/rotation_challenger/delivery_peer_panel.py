"""Private retrospective panel. Keep event labels separate from decision information."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_daytime as daytime
import delivery_funding_outcomes as forward_model
import delivery_peer_drawdown as trial
import delivery_streak_replay as storage
from delivery_reference_diagnostic import checksum

PRIVATE = storage.PRIVATE.parent / "peer-panel-v1"
SOURCE = "c02af152380ee499cf26c2063df9b7f8ed7d1df31367964c2642cc711c68fdda"


def universe(rank, old, new):
    if (
        len(old) != len(new)
        or len(set(rank)) != len(rank)
        or not set(old + new) <= set(rank)
    ):
        raise ValueError("invalid ranking")
    return list(dict.fromkeys(rank[:20] + old + new))


def forward(days, i, name, raw, inputs, volume):
    span = days[i : i + 22]
    if len(span) != 22:
        return {"exit": None, "outcomes": {}}
    values = {}
    for cost in (0, 25):
        reason, value, _ = daytime.label(
            raw, span, name, inputs, volume, Decimal(cost) / 20000
        )
        values[str(cost)] = [reason, value]
    return {"exit": str(span[-1]), "outcomes": values}


def build(args, prepared, ranks, targets):
    features, orders, _, regimes, indices, inputs, _ = prepared
    days = args[1][-1]
    data, cross, labels = features[:3]
    calendar = cross[0]
    pos = {d: j for j, d in enumerate(calendar)}
    records = []
    for day, i in sorted(indices.items()):
        if days[i] != day or i != len(records):
            raise ValueError("misaligned dates")
        old = list(orders[i]["breadth"])
        new = list(targets[i]["breadth"])
        names = universe(ranks[i], old, new)
        end = pos[day]
        window = calendar[max(0, end - 60) : end + 1]
        unknown = set().union(*(inputs[8].get(d, ()) for d in window))
        scores = {s: trial.loss(data.get(s), window) for s in names if s not in unknown}
        if list(trial.select(ranks[i], orders[i]["breadth"], labels, scores)) != new:
            raise ValueError("selection drift")
        records.append(
            {
                "day": str(day),
                "market": regimes[day][0],
                "native": old,
                "trial": new,
                "pool": ranks[i][:20],
                "labels": {s: labels.get(s) for s in names},
                "loss": scores,
            }
        )
    for i, row in enumerate(records):
        row["future"] = {
            s: forward(days, i, s, args[1][0], inputs, args[-1]) for s in row["labels"]
        }
    return records


def main(repo):
    if checksum(trial.OUTPUT) != SOURCE:
        raise ValueError("changed report")
    ref = json.loads(trial.OUTPUT.read_bytes())
    original = trial.trial
    replay = trial.framework.NATIVE_REPLAY
    saved = []

    def capture(args, prepared, ranks):
        def observe(*params):
            if params[7] == 0:
                saved.append((args, prepared, ranks, params[3]))
            return replay(*params)

        with patch.object(trial.framework, "NATIVE_REPLAY", observe):
            return original(args, prepared, ranks)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(trial, "OUTPUT", Path(folder) / "trial.json"),
        patch.object(trial, "trial", capture),
    ):
        trial.main(repo)
        if json.loads(trial.OUTPUT.read_bytes()) != ref or len(saved) != 1:
            raise ValueError("portfolio mismatch")
    print("Matched peer accounts", flush=True)
    rows = build(*saved.pop())
    with (
        patch.object(storage, "SOURCE", SOURCE),
        patch.object(storage, "PRIVATE", PRIVATE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(
            {
                "sessions": rows,
                "label": checksum(Path(daytime.__file__)),
                "outcome": checksum(Path(forward_model.__file__)),
            }
        )
    print("Saved", len(rows), "sessions", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
