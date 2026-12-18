"""Diagnostic only. Reconcile evening cash and next-open spending by reviewed sleeve."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_costs import DeliveryExecution, buy_total
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_cash_sources_v1.json"
REFERENCE = "1bbdefc60957327b32844e390eb68008dcae6b1ec1bf31e169a7c39226f8d3c8"


def split(cash, equity, weight, reserved, spent, empty):
    if (
        equity <= 0
        or not 0 <= weight <= 1.000001
        or not -0.01 <= spent <= reserved + 0.01
        or not 0 <= reserved <= cash + 0.01
    ):
        raise ValueError("unreconciled budget")
    free = max(0, cash - reserved)
    # Attribute only the uncommitted balance up to policy target cash.
    target = 0 if empty else min(free, equity * max(0, 1 - weight))
    return {
        "cash": cash,
        "spent": spent,
        "limit_release": reserved - spent,
        "target_cash": target,
        "no_target": free if empty else 0,
        "other_free": 0 if empty else free - target,
    }


def audit(days, schedule, records, fills):
    if set(records) != set(days):
        raise ValueError("review coverage")
    purchases = defaultdict(float)
    for day, _, _, side, qty, price, fee, sleeve in fills:
        if side == "BUY":
            purchases[day, str(sleeve)] += qty * price + fee
    totals = defaultdict(Counter)
    for i, day in enumerate(days[:-1]):
        regime, cash, equity, weight, reserved, empty, denied = records[day]
        spent = purchases.pop((days[i + 1], str(schedule[day])), 0)
        amounts = split(cash, equity, weight, reserved, spent, empty)
        for group in ["all", regime]:
            row = totals[group]
            row.update(
                reviews=1,
                empty=int(empty),
                underfunded=int(denied),
                reserved_days=int(reserved > 0),
                buy_days=int(spent > 0),
                no_fill_days=int(reserved > 0 and not spent),
            )
            row.update({k + "_pct": 100 * v / equity for k, v in amounts.items()})
    if purchases:
        raise ValueError("unmatched buys")
    for row in totals.values():
        for key in row:
            if key.endswith("_pct"):
                row[key] /= row["reviews"]
    return totals


def main(original_repo):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("existing output or changed reference")
    base = json.loads(study.OUTPUT.read_bytes())
    accounts = []
    prior = study.replay
    planner = DeliveryExecution.planner

    def replay(
        engine,
        panel,
        features,
        orders,
        schedule,
        capital,
        cohort,
        extra,
        capped,
        inputs,
        security_ids,
        review,
        volume,
    ):
        args = (
            engine,
            panel,
            features,
            orders,
            schedule,
            capital,
            cohort,
            extra,
            capped,
            inputs,
            security_ids,
        )
        if not capped:
            return prior(*args, review, volume)
        records = {}
        regimes = engine.daily_retention_decision_regimes(features, orders)
        context = []

        def observe(day, book, weights):
            context.append(day)
            return review(day, book, weights)

        executions = []

        def track(instance, native):
            plan = planner(instance, native)
            executions.append(instance)

            def wrapped(book, cash, weights, closes, equity, *args, **kwargs):
                result = plan(book, cash, weights, closes, equity, *args, **kwargs)
                day = context.pop()
                if day in records:
                    raise ValueError("duplicate review")
                buys = result[1]
                reserved = fsum(
                    float(buy_total(Decimal(str(limit)), q, instance.stress))
                    for q, limit in buys.values()
                )
                denied = any(
                    buys.get(s, (0,))[0] < q
                    for s, (q, _) in kwargs["requested"].items()
                )
                records[day] = (
                    regimes[day][0],
                    cash,
                    equity,
                    fsum(weights.values()),
                    reserved,
                    not weights,
                    denied,
                )
                return result

            return wrapped

        with patch.object(DeliveryExecution, "planner", track):
            row = prior(*args, observe, volume)
        (instance,) = executions
        if context:
            raise ValueError("unplanned review")
        accounts.append(
            {
                "cohort": cohort,
                "extra": extra,
                "groups": audit(panel[-1], schedule, records, instance.fills),
            }
        )
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as temp,
        patch.object(study, "OUTPUT", Path(temp) / "comparison.json"),
        patch.object(study, "replay", replay),
    ):
        study.main(original_repo)
        if json.loads(study.OUTPUT.read_bytes()) != base or len(accounts) != 4:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "source": REFERENCE,
                "runner": checksum(Path(__file__)),
                "accounts": accounts,
            },
            handle,
            indent=2,
            allow_nan=False,
        )
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
