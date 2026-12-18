"""R3 isolated ten percent issuer entry limit on synchronized funded buys."""

import argparse
import json
from collections import Counter
from decimal import Decimal
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_overlap_trim as base
from delivery_accounting import price_book
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_entry_cap_v1.json")


def standing(states, sleeve, identity, prices):
    exposure = Counter()
    buys = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
    for s in states:
        for name, q in s["book"].items():
            exposure[identity(name)] += Decimal(str(prices[name])) * Decimal(str(q))
        if s["sleeve"] != sleeve:
            for name, (q, limit) in s["pending"][1].items():
                exposure[identity(name)] += Decimal(str(limit)) * Decimal(str(q))
    return exposure, buys


def size(states, sleeve, identity, prices, nav, counts):
    exposure, buys = standing(states, sleeve, identity, prices)
    if None in exposure or nav <= 0:
        raise ValueError("unverified account")
    maximum = Decimal(str(nav)) / 10
    result = {}
    for name, (q, limit) in buys.items():
        key = identity(name)
        price = Decimal(str(limit))
        if key is None or price <= 0 or q != int(q):
            raise ValueError("unknown order")
        counts["proposals"] += 1
        allowed = min(int(q), int(max(0, maximum - exposure[key]) / price))
        if allowed < q:
            counts["partial" if allowed else "blocked"] += 1
        if allowed:
            result[name] = (allowed, limit)
            exposure[key] += allowed * price
            if exposure[key] > maximum:
                raise ValueError("issuer cap exceeded")
    return result


def reconcile(states, prices):
    for state in states:
        value = state["cash"] + sum(prices[s] * q for s, q in state["book"].items())
        if not isfinite(value) or abs(value - state["equity"]) > 0.01:
            raise ValueError("closing balance mismatch")
    return sum(s["equity"] for s in states)


def evaluate(context, extra, identity, expected):
    engine = context[0]
    original = engine.observe_delivery_capacity_close
    counts = Counter()
    nav = {}

    def observe(states, day, sleeve, observer):
        names = {name for state in states for name in state["book"]}
        prices = price_book(names, context[1][0], day, context[5][3], context[5][9])
        nav[day] = reconcile(states, prices)
        counts["valuation_days"] += any(s["missing"] for s in states)
        original(states, day, sleeve, observer)

    def resize(states, day, sleeve):
        counts["reviews"] += 1
        names = {name for state in states for name in state["book"]}
        prices = price_book(names, context[1][0], day, context[5][3], context[5][9])
        return size(
            states, sleeve, lambda s: identity(day, s), prices, nav[day], counts
        )

    def unchanged(states, day, sleeve):
        return next(s["pending"][1] for s in states if s["sleeve"] == sleeve)

    baseline = base.sync.replay(context, extra, unchanged)["account"]
    base.sync.bear.match_account(baseline, expected)
    if baseline["closing_queue"] != expected["closing_queue"]:
        raise ValueError("queue mismatch")
    with patch.object(engine, "observe_delivery_capacity_close", observe):
        result = base.sync.replay(context, extra, resize)
    if list(nav) != list(context[1][-1]) or counts["reviews"] != len(nav):
        raise ValueError("session mismatch")
    return {"extra": extra, "counts": counts, "trial": result["account"]}


def main(original, sync):
    reference = json.loads(base.OUTPUT.read_bytes())
    if (
        OUTPUT.exists()
        or checksum(Path(base.__file__))
        != "18d80b8e7b3bb984d084cf0336986a3a86909eefcde232b96fda8c5130a44afd"
    ):
        raise ValueError("driver changed or output exists")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "sync", sync, create=True),
        patch.object(base, "evaluate", evaluate),
        patch.object(base, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(sync, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(sync, "compare", base.compare),
    ):
        sync.main(original)
        report = json.loads(base.OUTPUT.read_bytes())
    if (
        report["engine"] != reference["engine"]
        or report["source"] != reference["source"]
    ):
        raise ValueError("reference mismatch")
    report["driver"] = report["runner"]
    report["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo, sync)
