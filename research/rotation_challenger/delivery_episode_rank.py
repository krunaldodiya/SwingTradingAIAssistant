"""Retrospective, conditional-on-fill probabilities for actual completed positions."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_episode_rank_v1.json")


def score(rows):
    pending = iter(sorted(rows, key=lambda x: x[1]))
    ready = next(pending, None)
    stats = defaultdict(Counter)
    history = defaultdict(Counter)
    dates = defaultdict(set)
    for decision, exit_day, group, win in sorted(rows):
        if exit_day <= decision or win not in (0, 1):
            raise ValueError("invalid episode")
        while ready and ready[1] < decision:
            for name in ("pool", ready[2]):
                history[name].update(n=1, wins=ready[3])
                dates[name].add(ready[0])
            ready = next(pending, None)
        if history[group]["n"] < 100 or len(dates[group]) < 10:
            continue
        for segment in ("all", group, str(decision.year)):
            bucket = stats[segment]
            bucket.update(n=1, wins=win)
            for label in ("pool", group):
                probability = history[label]["wins"] / history[label]["n"]
                model = "pool" if label == "pool" else "rank"
                bucket[model + "_expected"] += probability
                bucket[model + "_brier"] += (probability - win) ** 2
    return {
        s: {k: v if k in {"n", "wins"} else v / r["n"] for k, v in r.items()}
        for s, r in stats.items()
    }


def episodes(panel, curve, fills, inputs, orders, metrics):
    engine = peer.study.research
    actions, _, moves, _, _, gaps = inputs
    days = panel[-1]
    previous = {
        day: (days[i], list(orders[i]["breadth"])) for i, day in enumerate(days[1:])
    }
    marks = {
        s: v.bars[v.date_to_idx[days[-1]]].close
        for s, v in panel[0].items()
        if days[-1] in v.date_to_idx
    }
    marks.update(gaps.get(days[-1], {}))
    normalized = engine.terminal_unit_fills(fills, actions, moves)
    ledger = engine.round_trips.aggregate(
        normalized, marks, 0, starting_equity=curve[0]
    )
    mapping = {}
    for raw, converted in zip(fills, normalized, strict=True):
        if raw[3] != "BUY":
            continue
        day, names = previous[raw[0]]
        if raw[2] not in names:
            continue
        key = (str(raw[0]), converted[2])
        if key in mapping:
            raise ValueError("ambiguous buy")
        mapping[key] = (day, "first_five" if names.index(raw[2]) < 5 else "remaining")
    rows = []
    for trip in ledger["round_trips"]:
        day, group = mapping[trip["entry"], trip["symbol"]]
        rows.append(
            (day, date.fromisoformat(trip["exit"]), group, int(trip["net_pnl"] > 0))
        )
    wins = sum(r[-1] for r in rows)
    if (
        len(rows) != metrics["closed_round_trips"]
        or abs(wins * 100 / len(rows) - metrics["win_rate_pct"]) > 1e-7
        or abs(ledger["nav"] - curve[-1]) > 0.01
    ):
        raise ValueError("ledger mismatch")
    return {
        "closed": len(rows),
        "wins": wins,
        "open_excluded": len(ledger["open_positions"]),
        "scores": score(rows),
    }


def main(original):
    source = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != source["runner"]:
        raise ValueError("changed experiment or existing output")
    ref = json.loads(peer.study.OUTPUT.read_bytes())["results"]
    keys = {
        r["nav_sha256"]: (r["extra_round_trip_bps"], "control")
        for r in ref
        if r["cap_fraction"] and r["cohort"] == "bear_hold"
    }
    keys.update(
        {
            r["account"]["nav_sha256"]: (r["account"]["extra_round_trip_bps"], "peer")
            for r in source["trials"]
        }
    )
    reports = []
    replay = peer.study.replay
    audit = peer.study.capacity.audit_run

    def tracked(*args):
        def capture(engine, panel, curve, fills, account, terminal, budget, inputs):
            row = audit(engine, panel, curve, fills, account, terminal, budget, inputs)
            if row["nav_sha256"] in keys:
                extra, arm = keys.pop(row["nav_sha256"])
                reports.append(
                    {
                        "extra": extra,
                        "arm": arm,
                        **episodes(
                            panel, curve, fills, inputs, args[3], row["metrics"]
                        ),
                    }
                )
            return row

        with patch.object(peer.study.capacity, "audit_run", capture):
            return replay(*args)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(peer.study, "replay", tracked),
    ):
        peer.main(original)
        if keys or json.loads(peer.OUTPUT.read_bytes()) != source:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(peer.OUTPUT),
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
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
