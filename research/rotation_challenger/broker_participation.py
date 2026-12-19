"""Pre-open sensitivity only, with the same instrument budget as paper settlement."""

from math import isfinite

import delivery_session_plan as planner
import precommitted

PARTICIPATION = 0.005


def attach(inputs, day, following, rows, ids):
    modeled = scenarios(inputs, day, following, rows, ids)
    for row in rows:
        row["participation_scenario"] = modeled.get(row["symbol"])


def scenarios(inputs, day, following, rows, ids):
    """One net request per security. The actual open and fills are unknown."""
    changes = {}
    names = set()
    for row in rows:
        name, delta = row["symbol"], row["modeled_delta"]
        if name in names or (delta is not None and type(delta) is not int):
            raise ValueError("duplicate or invalid share change")
        names.add(name)
        if delta:
            if row["action_evidence"] != planner.CLEAR or name not in ids:
                raise ValueError("unverified share change")
            changes[name] = ids[name]
    if not changes:
        return {}
    if len(set(changes.values())) != len(changes):
        raise ValueError("ambiguous security")
    values = planner._liquidity(inputs, day, following, changes)
    budget = precommitted.LiquidityBudget(lambda s, _: values[s], PARTICIPATION)
    return {
        row["symbol"]: _check(row, inputs[1], day, following, values, budget)
        for row in rows
        if row["symbol"] in changes
    }


def _check(row, raw, day, following, values, budget):
    symbol = row["symbol"]
    delta = row["modeled_delta"]
    buy = delta > 0
    actions = ("BUY", "ADD") if buy else ("TRIM", "EXIT")
    mark = raw[symbol].bars[-1]
    price = row["maximum_modeled_open_inr"] if buy else mark.close
    value = values[symbol]
    if (
        row["assessment"] not in actions
        or mark.session != day
        or type(price) not in (int, float)
        or not isfinite(price)
        or price <= 0
        or not isfinite(value)
        or value < 0
    ):
        raise ValueError("invalid participation inputs")
    qty = budget.take(following, symbol, "BUY" if buy else "SELL", abs(delta), price)
    return {
        "scenario_only": True,
        "price_basis": "BUY_LIMIT" if buy else "PRIOR_CLOSE",
        "assumed_price_inr": price,
        "turnover_budget_inr": value * PARTICIPATION,
        "scenario_delta": qty if buy else -qty,
        "unfilled_in_scenario": abs(delta) - qty,
        "observed_fill": None,
    }
