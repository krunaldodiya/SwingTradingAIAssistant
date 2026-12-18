"""Read-only funding waterfall over frozen capped portfolios."""

import argparse
import json
from collections import Counter, defaultdict, deque
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_capacity_drawdowns as loss
import delivery_cash_sources as cash
from delivery_accounting import price_book
from delivery_costs import buy_total, reserve_delivery
from delivery_reference_diagnostic import checksum

REF = "430939e1675c5774850e8127450d69e11abacdd6d8b5d778d54c7fcc32c42c83"
OUTPUT = Path(__file__).with_name("delivery_funding_v2.json")


def classify(company, held, sleeve):
    if company is None:
        return "unknown"
    if company in held:
        return "same" if sleeve in held[company] else "other"
    return "unknown" if None in held else "new"


def compare_budget(requests, balance, stress):
    # Fixed requested shares in the original priority order. Close pricing is
    # diagnostic only. It is never passed to next-open execution.
    budgets = [Decimal(str(balance))] * 2
    for symbol, wanted, limit, close, reserved in requests:
        amounts = []
        for i, price in enumerate((limit, close)):
            count, paid = reserve_delivery(
                budgets[i], Decimal(str(price)), wanted, stress=stress
            )
            budgets[i] -= paid
            amounts.append(count)
        if amounts[0] != reserved:
            raise ValueError("reservation differs")
        yield symbol, wanted, reserved, amounts[1], close


def advance(day, holdings, actions, transfers, today, issuer, balances):
    for key, lots in holdings.items():
        factor = actions.get(day, {}).get(key[1], 1)
        holdings[key] = deque((label, qty * factor) for label, qty in lots)
    loss.process_open(day, today, holdings, (issuer, {}, False), None)
    for _, _, _, side, q, p, f, s in today:
        balances[str(s)] += (q * p if side == "SELL" else -q * p) - f
    loss.custody_close(day, holdings, transfers.get(day, {}), issuer, None)


def headroom(balances, holdings, prices, sleeve, targets, exposure):
    """Only consider spare cash beyond both last reviewed and current targets."""
    nav = Counter(balances)
    for (owner, name), lots in holdings.items():
        nav[str(owner)] += sum(q for _, q in lots) * prices[name]
    spare = 0
    for owner, value in balances.items():
        if owner != sleeve:
            cap = min(targets.get(owner, 0), exposure, 1)
            spare += max(0, value - nav[owner] * (1 - cap))
    return spare, nav[sleeve]


def full_cost(plans, stress):
    return sum(
        float(buy_total(Decimal(str(limit)), qty, stress))
        for _, qty, limit, _, _ in plans
    )


def held_by_owner(day, holdings, issuer):
    held = defaultdict(set)
    for owner, name in holdings:
        held[issuer(day, name)].add(str(owner))
    return held


def funding_check(
    day, sleeve, plans, records, inputs, holdings, balances, targets, raw, stress
):
    if raw is None:
        return {}
    _, balance, equity, weight, _, _, denied = records[day]
    targets[sleeve] = weight
    prices = price_book({s: 1 for _, s in holdings}, raw, day, inputs[3], inputs[9])
    spare, nav = headroom(balances, holdings, prices, sleeve, targets, weight)
    if abs(nav - equity) > 0.01:
        raise ValueError("review NAV differs")
    if not denied:
        return {}
    deficit = full_cost(plans[day], stress) - balance
    if deficit <= 0:
        raise ValueError("no funding deficit")
    return {
        "with_spare": int(spare > 0.01),
        "covered_after_targets": int(spare >= deficit),
        "deficit_inr": deficit,
        "covered_inr": min(spare, deficit),
    }


def measure(
    days, schedule, records, fills, plans, inputs, issuer, capital, stress, raw=None
):
    targets = {}
    actions, transfers = inputs[0], inputs[6]
    holdings = {}
    flows = defaultdict(list)
    for fill in fills:
        flows[fill[0]].append(fill)
    balances = {
        str(k): capital / len(set(schedule.values())) for k in set(schedule.values())
    }
    result = defaultdict(Counter)
    checks = Counter()
    for i, day in enumerate(days):
        advance(day, holdings, actions, transfers, flows.pop(day, []), issuer, balances)
        sleeve = str(schedule[day])
        held = held_by_owner(day, holdings, issuer)
        regime, balance, _, _, _, _, denied = records[day]
        if abs(balances[sleeve] - balance) > 0.01:
            raise ValueError("sleeve cash mismatch")
        if i == len(days) - 1:
            break
        checks.update(
            funding_check(
                day,
                sleeve,
                plans,
                records,
                inputs,
                holdings,
                balances,
                targets,
                raw,
                stress,
            )
        )
        totals = Counter()
        for name, wanted, reserved, at_close, price in compare_budget(
            plans[day], balance, stress
        ):
            kind = classify(issuer(day, name), held, sleeve)
            delta = wanted - reserved
            totals["short"] += int(delta > 0)
            totals["gap"] += delta * price
            totals["new"] += int(kind == "new" and delta > 0)
            for group in ("all", regime):
                result[group + "/" + kind].update(
                    requests=1,
                    short=int(delta > 0),
                    zero=int(not reserved),
                    partial=int(0 < reserved < wanted),
                    short_at_close=int(at_close < wanted),
                    gap_inr=delta * price,
                    gap_at_close_inr=(wanted - at_close) * price,
                )
        if bool(totals["short"]) != denied:
            raise ValueError("denial mismatch")
        if denied:
            other = sum(v for k, v in balances.items() if k != sleeve)
            checks.update(
                short_days=1,
                new_short_days=int(totals["new"] > 0),
                other_cash_ge_close_gap=int(other >= totals["gap"]),
            )
    if flows or set(plans) != set(days):
        raise ValueError("incomplete ledger")
    return {"by_request": result, "days": checks}


def main(original):
    if OUTPUT.exists() or checksum(cash.OUTPUT) != REF:
        raise ValueError("receipt or output mismatch")
    expected = json.loads(cash.OUTPUT.read_bytes())
    prior = cash.study.replay
    audit = cash.audit
    results = []
    state = {}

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
        ids,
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
            ids,
        )
        if not capped:
            return prior(*args, review, volume)
        plans = {}
        state.update(
            raw=panel[0],
            plans=plans,
            inputs=inputs,
            capital=capital,
            cohort=cohort,
            extra=extra,
            issuer=engine.dated_retry_issuer_lookup(
                panel[0], {v: k for k, v in ids.items()}
            ),
        )
        planner = cash.DeliveryExecution.planner
        context = []

        def observe(day, book, weights):
            context.append(day)
            return review(day, book, weights)

        def track(instance, native):
            plan = planner(instance, native)

            def wrapped(book, balance, weights, closes, equity, *args, **kwargs):
                outcome = plan(book, balance, weights, closes, equity, *args, **kwargs)
                requested = kwargs["requested"]
                plans[context.pop()] = [
                    (s, *requested[s], closes[s], outcome[1].get(s, (0,))[0])
                    for s in weights
                    if s in requested
                ]
                return outcome

            return wrapped

        with patch.object(cash.DeliveryExecution, "planner", track):
            return prior(*args, observe, volume)

    def observer(days, schedule, records, fills):
        groups = audit(days, schedule, records, fills)
        cohort = state.pop("cohort")
        extra = state.pop("extra")
        report = measure(
            days, schedule, records, fills, **state, stress=Decimal(extra) / 20000
        )
        if report["days"]["short_days"] != groups["all"]["underfunded"]:
            raise ValueError("funding mismatch")
        results.append({"cohort": cohort, "extra": extra, **report})
        state.clear()
        return groups

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as temp,
        patch.object(cash, "OUTPUT", Path(temp) / "cash.json"),
        patch.object(cash.study, "replay", replay),
        patch.object(cash, "audit", observer),
    ):
        cash.main(original)
        if json.loads(cash.OUTPUT.read_bytes()) != expected or len(results) != 4:
            raise ValueError("cash comparison differs")
    with OUTPUT.open("x") as handle:
        json.dump(
            {"source": REF, "runner": checksum(Path(__file__)), "accounts": results},
            handle,
            indent=2,
            allow_nan=False,
        )
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
