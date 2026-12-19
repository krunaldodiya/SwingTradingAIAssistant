"""Did an allocation sell with no funded incoming holding? Diagnostic only."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_switch_funding_v1.json")
REF = "caede25cd1e994a39899afce1ef20a2bd287d6868baee327a8882873e3e5bf65"


def funding(event):
    incoming = set(event["requested"]) - event["held"]
    reserved = set(event["reserved"]) & incoming
    if not incoming:
        return "none_requested", reserved
    if not reserved:
        return "none_funded", reserved
    if any(event["requested"][n] > event["reserved"].get(n, 0) for n in incoming):
        return "part_funded", reserved
    return "fully_funded", reserved


def classify(reason, symbol, plan):
    if reason != "basket_removal":
        return reason
    if plan is None or symbol not in plan["sells"]:
        return "outside_review"
    if symbol in plan["veto"]:
        return "event"
    if plan["change"] is None or plan["change"] < -1e-9:
        return "first_or_lower_target"
    if symbol not in plan["eligible"]:
        return "outside_top_twenty"
    return "eligible_removal"


def audit(days, plans, fills, reasons):  # noqa: C901 - aligned daily fill and signal reconciliation
    if set(plans) != set(days):
        raise ValueError("incomplete reviews")
    batches = defaultdict(list)
    for row, reason in zip(fills, reasons, strict=True):
        day, _, name, side, q, p, fee, owner = row
        if reason[:-1] != (day, name, side, q, p) or day not in plans or day == days[0]:
            raise ValueError("unmatched execution")
        batches[day, owner].append((name, side, q * p - fee, reason[-1]))
    totals = Counter()
    groups = defaultdict(Counter)
    for prev, day in zip(days[:-1], days[1:], strict=True):
        plan = plans[prev]
        owner = plan["event"]["sleeve"]
        batch = batches.pop((day, owner), [])
        tag, reserved = funding(plan["event"])
        incoming = {
            n
            for n, side, _, _ in batch
            if side == "BUY" and n not in plan["event"]["held"]
        }
        if not incoming.issubset(reserved):
            raise ValueError("unexpected entry")
        amounts = [
            value
            for n, side, value, reason in batch
            if side == "SELL" and classify(reason, n, plan) == "eligible_removal"
        ]
        if amounts:
            stats = groups[tag]
            stats["dates"] += 1
            stats["sales"] += len(amounts)
            stats["proceeds_inr"] += sum(amounts)
            stats["dates_without_new_fill"] += int(not incoming)
            stats["dates_without_any_buy"] += int(not any(r[1] == "BUY" for r in batch))
        for n, side, _, reason in batch:
            if side == "SELL":
                totals[classify(reason, n, plan)] += 1
    for rows in batches.values():
        for n, side, _, reason in rows:
            if side != "SELL":
                raise ValueError("off-cycle purchase")
            totals[classify(reason, n, None)] += 1
    if (
        sum(totals.values()) != sum(r[3] == "SELL" for r in fills)
        or sum(g["sales"] for g in groups.values()) != totals["eligible_removal"]
    ):
        raise ValueError("sale reconciliation")
    return {"sales": totals, "eligible_by_funding": groups}


def observe(context, extra, observer, replay):
    engine, panel, features, orders, schedule, inputs, *_ = context
    days = panel[-1]
    matrix = engine.matrix_account
    events = []
    reasons = []
    opened = []
    plans = {}
    prior = {}
    _, ranking = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )

    def capture(*args, **kw):
        nonlocal events, reasons, opened
        events = kw["selection_events"]
        reasons = kw["fill_reasons"]
        result = matrix(*args, **kw)
        opened = list(kw["delivery_execution"].fills)
        return result

    def review(day, book, weights):
        targets = context[-1](day, book, weights)
        owner = schedule[day]
        level = sum(targets.values())
        change = level - prior[owner] if owner in prior else None
        prior[owner] = level
        plans[day] = {
            "change": change,
            "eligible": set(ranking[len(plans)][:20]),
            "veto": set().union(
                *((inputs[i] or {}).get(day, ()) for i in (0, 1, 2, 4))
            ),
        }
        return targets

    def hook(states, day, owner):
        event = events[-1]
        if event["review"] != day or event["sleeve"] != str(owner):
            raise ValueError("misaligned decision")
        sells = next(s["pending"][0] for s in states if s["sleeve"] == owner)
        plans[day].update(sells=set(sells), event=event)
        return observer(states, day, owner)

    with patch.object(engine, "matrix_account", capture):
        account = replay((*context[:-1], review), extra, hook)
    results = audit(days, plans, opened, reasons)
    if sum(results["sales"].values()) != len(account["sell_reasons"]):
        raise ValueError("unmatched sales count")
    return account, {"extra": extra, **results}


def main(sync, repo):
    if OUTPUT.exists() or checksum(sync.OUTPUT) != REF:
        raise ValueError("changed inputs or existing output")
    expected = json.loads(sync.OUTPUT.read_bytes())
    samples = []
    replay = sync.replay

    def run(ctx, extra, observer):
        if observer is None or observer.enabled:
            return replay(ctx, extra, observer)
        result, stats = observe(ctx, extra, observer, replay)
        samples.append(stats)
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(sync, "OUTPUT", Path(tmp) / "check.json"),
        patch.object(sync, "replay", run),
    ):
        sync.main(repo)
        if json.loads(sync.OUTPUT.read_bytes()) != expected or [
            r["extra"] for r in samples
        ] != [0, 25]:
            raise ValueError("reference mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {"reference": REF, "runner": checksum(Path(__file__)), "results": samples},
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(sync, parser.parse_args().original_repo)
