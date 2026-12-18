"""Retrospective risk-only continuity for two verified five-for-one conversions."""

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_account_correlation as gate
import delivery_predecessor_check as evidence
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_predecessor_risk_v1.json")


def join(window, transition, before, after):
    if len(window) != 61 or not window[0] < transition <= window[-1]:
        return ()
    prices = []
    split = window.index(transition) - 1
    for i, d in enumerate(window):
        source = before if d < transition else after
        if d not in source or not source[d] > 0:
            return ()
        prices.append(float(source[d]) * (5 if i >= split else 1))
    return tuple(y / x - 1 for x, y in zip(prices[:-1], prices[1:], strict=True))


def bridges(context):
    raw = context[1][0]
    ids = {v: k for k, v in context[8].items()}
    result = {}
    for _name, old, new, day, expected in evidence.CASES:
        t = date.fromisoformat(day)
        a, b = ids[old], ids[new]
        if context[5][6].get(t, {}).get(a) != b:
            raise ValueError("transfer not verified")
        prices = [{r.session: r.close for r in raw[s].bars} for s in (a, b)]
        last = sorted(d for d in prices[0] if d < t)[-2:]
        if context[5][0].get(last[-1], {}).get(a) != 5:
            raise ValueError("unverified split factor")
        if [float(prices[0][d]) for d in last] + [float(prices[1][t])] != list(
            map(float, expected)
        ):
            raise ValueError("transition prices differ")
        result[b] = (t, a, *prices)
    return result


def trial(context, extra, identity):
    features = context[2]
    days = features[1][0]
    index = {d: i for i, d in enumerate(days)}
    inputs = context[5]
    verified = bridges(context)
    counts = Counter()

    def review(states, d, sleeve):
        counts["reviews"] += 1
        buys = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
        if not buys:
            return {}
        window = days[max(0, index[d] - 60) : index[d] + 1]
        missing = set().union(*(inputs[8].get(day, ()) for day in window))
        held = {s for state in states for s, q in state["book"].items() if q > 0}
        data = {
            s: ()
            if s in missing
            else gate.signal_funnel.aligned_eq_returns(features[0].get(s), window)[1]
            for s in held | buys.keys()
        }
        for s in held & verified.keys() - missing:
            t, old, before, after = verified[s]
            if (
                not data[s]
                and old not in missing
                and not any(s in inputs[0].get(day, {}) for day in window)
            ):
                data[s] = join(window, t, before, after)
                counts["linked"] += bool(data[s])
        return gate.screen(buys, held, lambda name: identity(d, name), data.get, counts)

    row = gate.base.sync.replay(context, extra, review)["account"]
    if counts["reviews"] != len(context[1][-1]) or not counts["linked"]:
        raise ValueError("no transfer coverage")
    return {"extra": extra, "counts": counts, "trial": row}


def main(original, sync):
    ref = json.loads(gate.OUTPUT.read_bytes())
    check = json.loads(evidence.OUTPUT.read_bytes())
    if (
        OUTPUT.exists()
        or checksum(Path(evidence.__file__)) != check["runner"]
        or checksum(Path(gate.__file__)) != ref["runner"]
    ):
        raise ValueError("changed sources or output exists")
    rows = []
    prior = gate.evaluate

    def evaluate(context, extra, identity, expected):
        baseline = prior(context, extra, identity, expected)
        rows.append(trial(context, extra, identity))
        return baseline

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(gate, "OUTPUT", Path(tmp) / "combined.json"),
        patch.object(gate, "evaluate", evaluate),
    ):
        gate.main(original, sync)
        if json.loads(gate.OUTPUT.read_bytes()) != ref or len(rows) != 2:
            raise ValueError("controls differ")
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(gate.OUTPUT),
                "verification": checksum(evidence.OUTPUT),
                "rows": rows,
            },
            out,
            allow_nan=False,
            indent=2,
        )
        out.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo, sync)
