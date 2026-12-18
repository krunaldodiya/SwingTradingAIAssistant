"""Ablate size ceilings while preserving synchronized two-issuer entry checks."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_group_cap as group
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_count_only_v1.json")


def inventory(states, sleeve, identity, industries):
    held = set()
    members = defaultdict(set)
    after = defaultdict(set)

    def add(name, remaining):
        key = identity(name)
        sector = industries.get(name)
        if key is None or not sector:
            raise ValueError("missing classification")
        members[sector].add(key)
        if remaining:
            after[sector].add(key)

    for state in states:
        sales, buys = state["pending"]
        for s, q in state["book"].items():
            if q > 0:
                held.add(identity(s))
                add(s, sales.get(s, 0) < q)
        if state["sleeve"] != sleeve:
            for s, (q, _) in buys.items():
                if q > 0:
                    add(s, True)
    return held, members, after


def screen(states, sleeve, identity, industries, orders, counts):
    held, members, after = inventory(states, sleeve, identity, industries)
    result = {}
    blocked = False
    for name, order in orders.items():
        key = identity(name)
        sector = industries.get(name)
        if key is None or not sector:
            raise ValueError("unknown candidate")
        kind = "addition" if key in held else "new"
        counts[kind] += 1
        if key not in members[sector] and len(members[sector]) >= 2:
            counts[kind + "_blocked"] += 1
            counts["pending_exit_room"] += len(after[sector]) < 2
            blocked = True
            continue
        members[sector].add(key)
        after[sector].add(key)
        result[name] = order
    counts["affected_days"] += blocked
    return result


def main(original, sync):
    ref = json.loads(group.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(group.__file__)) != ref["runner"]:
        raise ValueError("driver changed or output exists")
    prior = group.base.evaluate
    size = group.base.size
    rows = []

    def evaluate(context, extra, identity, expected):
        def arm(mode):
            stats = Counter()
            closing = Counter()
            industries = context[2][2]

            def resize(states, sleeve, lookup, prices, nav, counts):
                raw = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
                orders = (
                    raw
                    if mode == "count"
                    else size(states, sleeve, lookup, prices, nav, counts)
                )
                limited = group.grouped(
                    states,
                    sleeve,
                    lookup,
                    prices,
                    nav,
                    industries,
                    orders,
                    "issuer" if mode == "count" else "weight",
                    closing,
                )
                return screen(states, sleeve, lookup, industries, limited, stats)

            with patch.object(group.base, "size", resize):
                row = prior(context, extra, identity, expected)
            if closing["count_over"] or closing["sessions"] != len(context[1][-1]):
                raise ValueError("entry count violation")
            rows.append({"mode": mode, "closing": closing, "flow": stats, **row})
            return row

        match = next(
            r for r in ref["rows"] if r["mode"] == "two" and r["extra"] == extra
        )
        check = arm("combined")
        if (
            json.loads(json.dumps(check["trial"])) != match["trial"]
            or rows[-1]["flow"]["new_blocked"] + rows[-1]["flow"]["addition_blocked"]
            != match["closing"]["count_blocked"]
        ):
            raise ValueError("combined result mismatch")
        return arm("count")

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(group.base, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(group.base, "evaluate", evaluate),
    ):
        group.base.main(original, sync)
        if len(rows) != 4:
            raise ValueError("missing account")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(group.OUTPUT),
                "runner": checksum(Path(__file__)),
                "rows": rows,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo, sync)
