"""Separate 25% industry and two-issuer entry limits after the 10% issuer ceiling."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_entry_cap as base
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_group_cap_v1.json")


def grouped(states, sleeve, identity, prices, nav, industries, orders, mode, stats):
    amounts = Counter()
    companies = Counter()
    members = defaultdict(set)

    def add(s, value):
        industry = industries.get(s)
        key = identity(s)
        if not industry or key is None or value < 0:
            raise ValueError("unknown risk input")
        if value:
            amounts[industry] += value
            companies[key] += value
            members[industry].add(key)

    for state in states:
        for s, q in state["book"].items():
            add(s, Decimal(str(q)) * Decimal(str(prices[s])))
    record(stats, amounts, companies, members, nav)
    if mode == "issuer":
        return orders
    for state in states:
        if state["sleeve"] != sleeve:
            for s, (q, limit) in state["pending"][1].items():
                add(s, Decimal(str(q)) * Decimal(str(limit)))
    return restrict(
        orders,
        industries,
        identity,
        amounts,
        members,
        Decimal(str(nav)) / 4,
        mode,
        stats,
    )


def record(stats, amounts, companies, members, nav):
    sector = 100 * float(max(amounts.values(), default=0)) / nav
    company = 100 * float(max(companies.values(), default=0)) / nav
    stats["sessions"] += 1
    stats["max_industry_pct"] = max(stats["max_industry_pct"], sector)
    stats["max_issuer_pct"] = max(stats["max_issuer_pct"], company)
    stats["industry_over"] += sector > 25 + 1e-8
    stats["issuer_over"] += company > 10 + 1e-8
    stats["count_over"] += any(len(v) > 2 for v in members.values())


def restrict(orders, industries, identity, amounts, members, cap, mode, stats):
    result = {}
    for s, (q, limit) in orders.items():
        group = industries.get(s)
        key = identity(s)
        if not group or key is None:
            raise ValueError("unknown proposal")
        price = Decimal(str(limit))
        allowed = min(q, int(max(0, cap - amounts[group]) / price))
        if allowed < q:
            stats["weight_reduced" if allowed else "weight_blocked"] += 1
        if (
            allowed
            and mode == "two"
            and key not in members[group]
            and len(members[group]) >= 2
        ):
            stats["count_blocked"] += 1
            continue
        if allowed:
            result[s] = (allowed, limit)
            members[group].add(key)
            amounts[group] += allowed * price
            if amounts[group] > cap:
                raise ValueError("industry limit exceeded")
    return result


def main(original, sync):
    ref = json.loads(base.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(base.__file__)) != ref["runner"]:
        raise ValueError("existing output or changed source")
    rows = []
    prior = base.evaluate
    size = base.size

    def evaluate(context, extra, identity, expected):
        def arm(mode):
            stats = Counter()

            def resize(states, sleeve, lookup, prices, nav, counts):
                buys = size(states, sleeve, lookup, prices, nav, counts)
                return grouped(
                    states,
                    sleeve,
                    lookup,
                    prices,
                    nav,
                    context[2][2],
                    buys,
                    mode,
                    stats,
                )

            with patch.object(base, "size", resize):
                row = prior(context, extra, identity, expected)
            if stats["sessions"] != len(context[1][-1]):
                raise ValueError("incomplete coverage")
            rows.append({"mode": mode, "closing": stats, **row})
            return row

        control = arm("issuer")
        arm("weight")
        arm("two")
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "issuer.json"),
        patch.object(base, "evaluate", evaluate),
    ):
        base.main(original, sync)
        if json.loads(base.OUTPUT.read_bytes()) != ref or len(rows) != 6:
            raise ValueError("changed issuer control")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(base.OUTPUT),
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
