"""Retrospective, isolated, same-evening comparisons. No orders or ranking changes."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_funding as base
from delivery_costs import buy_total, delivery_charges
from delivery_reference_capacity import PARTICIPATION
from delivery_reference_diagnostic import checksum

REF = "b2264329892f0a370eaeee037937a55abf25877f439d8d57dbd7d398130a4b96"
OUTPUT = Path(__file__).with_name("delivery_funding_outcomes_v1.json")


def roundtrip(q, entry, exit_price, stress):
    paid = buy_total(Decimal(str(entry)), q, stress)
    value = Decimal(str(exit_price)) * q
    fees = sum(delivery_charges(value, "SELL", debit=True, quantity=q).values())
    return float(100 * ((value * (1 - stress) - fees) / paid - 1))


def excluded(name, span, inputs):
    for d in span:
        for k in (0, 1, 4, 6, 7, 8):
            if name in (inputs[k] or {}).get(d, ()):
                return True
        if name in (inputs[6] or {}).get(d, {}).values():
            return True
    return name in (inputs[2] or {}).get(span[0], ())


def outcome(request, span, inputs, raw, volume, used, stress):
    name, q, limit, _, _ = request
    if len(span) != 21:
        return "incomplete", None
    if excluded(name, span, inputs):
        return "event_or_block", None
    prices = []
    for d in (span[0], span[-1]):
        idx = raw[name].date_to_idx.get(d)
        if idx is None or raw[name].bars[idx].volume <= 0:
            return "missing_quote", None
        price = raw[name].bars[idx].open
        if price <= 0:
            return "missing_quote", None
        if not prices and price > limit:
            return "above_limit", None
        # Replace the recorded entry with the full requested order. Retain
        # every other order at entry and all recorded turnover at exit.
        side = "SELL" if not prices else "ALL"
        if q * price + used.get((d, name, side), 0) > PARTICIPATION * volume(name, d):
            return "capacity", None
        prices.append(price)
    return "measured", roundtrip(q, *prices, stress)


def compare(groups):
    pairs = []
    for day, rows in groups.items():
        if rows.get("full") and rows.get("short"):
            pairs.append((day, mean(rows["full"]), mean(rows["short"])))
    if not pairs:
        return {"dates": 0}
    spreads = [short - full for _, full, short in pairs]
    return {
        "dates": len(pairs),
        "full_pct": mean(r[1] for r in pairs),
        "short_pct": mean(r[2] for r in pairs),
        "spread_pp": mean(spreads),
        "median_spread_pp": median(spreads),
        "short_better": sum(v > 0 for v in spreads),
        "full_win_pct": 100
        * mean(mean(v > 0 for v in groups[d]["full"]) for d, _, _ in pairs),
        "short_win_pct": 100
        * mean(mean(v > 0 for v in groups[d]["short"]) for d, _, _ in pairs),
    }


def samples(
    days, schedule, records, fills, plans, inputs, issuer, capital, stress, raw, volume
):
    flows = defaultdict(list)
    used = Counter()
    for row in fills:
        d, _, s, side, q, p, _, _ = row
        flows[d].append(row)
        used[d, s, side] += q * p
        used[d, s, "ALL"] += q * p
    positions = {}
    cash = Counter()
    seen = {}
    counts = defaultdict(Counter)
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for i, d in enumerate(days[:-1]):
        base.advance(d, positions, inputs[0], inputs[6], flows[d], issuer, cash)
        held = base.held_by_owner(d, positions, issuer)
        for request in plans[d]:
            name, q, _, _, reserved = request
            company = issuer(d, name)
            if base.classify(company, held, str(schedule[d])) != "new":
                continue
            bucket = "short" if reserved < q else "full"
            fresh = i - seen.get(company, -100) > 20
            seen[company] = i
            reason, result = outcome(
                request, days[i + 1 : i + 22], inputs, raw, volume, used, stress
            )
            counts[bucket][reason] += 1
            if result is None:
                continue
            labels = [
                "all",
                records[d][0],
                "through_2020" if d.year <= 2020 else "after_2020",
            ]
            if fresh:
                labels.append("fresh")
            if reserved == 0 or reserved == q:
                labels.append("zero_vs_full")
            if days[i + 21].year < 2026:
                labels.append("complete_through_2025")
            for label in labels:
                groups[label][d][bucket].append(result)
    return {"counts": counts, "matched": {k: compare(g) for k, g in groups.items()}}


def main(original):
    if checksum(base.OUTPUT) != REF or OUTPUT.exists():
        raise ValueError("input or output differs")
    expected = json.loads(base.OUTPUT.read_bytes())
    prior = base.cash.study.replay
    original_measure = base.measure
    context = []
    results = []

    def replay(*args):
        if args[8]:
            context.append((args[6], args[7], args[-1]))
        return prior(*args)

    def measure(*args, **kwargs):
        report = original_measure(*args, **kwargs)
        cohort, extra, volume = context.pop()
        data = samples(*args, **kwargs, volume=volume)
        reference = report["by_request"]["all/new"]
        counts = data["counts"]
        if (
            sum(counts["short"].values()) != reference["short"]
            or sum(counts["full"].values())
            != reference["requests"] - reference["short"]
        ):
            raise ValueError("new issuer coverage mismatch")
        results.append({"cohort": cohort, "extra": extra, **data})
        return report

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "funding.json"),
        patch.object(base.cash.study, "replay", replay),
        patch.object(base, "measure", measure),
    ):
        base.main(original)
        if (
            context
            or len(results) != 4
            or json.loads(base.OUTPUT.read_bytes()) != expected
        ):
            raise ValueError("funding reference changed")
    with OUTPUT.open("x") as fp:
        json.dump(
            {"source": REF, "runner": checksum(Path(__file__)), "accounts": results},
            fp,
            indent=2,
            allow_nan=False,
        )
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
