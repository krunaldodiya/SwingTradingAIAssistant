"""One closing recheck of unreserved demand after simulated sales. Offline only."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import delivery_costs
import delivery_exposure_windows as windows
import delivery_full_target as target
import precommitted
from delivery_accounting import price_book
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_sale_retry_v1.json")


def reserve(state, prior, current, demand, proceeds, risk, veto, stress, stats):
    if state["missing"] or any(state["pending"]) or not proceeds > 0:
        return {}
    cap = min(sum(prior.values()), sum(current.values()), 1)
    equity = state["equity"]
    room = state["cash"] - (1 - cap) * equity
    budget = Decimal(str(max(0, min(proceeds, room))))
    allowed = {}
    groups, companies, members, nav, industries, identity = risk
    slots = set(state["book"])
    for name in current:
        if name not in demand or name in veto or name not in prior:
            continue
        short, limit, close = demand[name]
        sector, key = industries.get(name), identity(name)
        if not sector or not key or close > limit or close <= 0:
            continue
        if name not in slots and len(slots) >= 10:
            continue
        if key not in members[sector] and len(members[sector]) >= 2:
            stats["industry_slots"] += 1
            continue
        price = min(limit, close * 1.03)
        qty = min(
            short,
            int(equity * min(prior[name], current[name]) / close)
            - state["book"].get(name, 0),
            int((nav * 0.10 - companies[key]) / price),
            int((nav * 0.25 - groups[sector]) / price),
        )
        count, cost = delivery_costs.reserve_delivery(
            budget, Decimal(str(price)), max(0, int(qty)), stress=stress
        )
        if count:
            allowed[name] = (count, price)
            budget -= cost
            groups[sector] += count * price
            companies[key] += count * price
            members[sector].add(key)
            slots.add(name)
    return allowed


def snapshot(states, raw, day, inputs, industries, identity):
    names = {n for state in states for n in state["book"]}
    marks = price_book(names, raw, day, inputs[3], inputs[9])
    groups, companies, members = Counter(), Counter(), defaultdict(set)
    nav = sum(s["equity"] for s in states)
    for state in states:
        total = state["cash"] + sum(marks[n] * q for n, q in state["book"].items())
        if abs(total - state["equity"]) > 0.01:
            raise ValueError("valuation mismatch")
        for n, (q, p) in [
            *((n, (q, marks[n])) for n, q in state["book"].items()),
            *state["pending"][1].items(),
        ]:
            group, key = industries.get(n), identity(n)
            if not group or not key:
                return None
            groups[group] += p * q
            companies[key] += p * q
            members[group].add(key)
    return groups, companies, members, nav, industries, identity


def opportunities(raw, day, prior, event, inputs):
    demand = {}
    for name, requested in event["requested"].items():
        short = requested - event["reserved"].get(name, 0)
        bars = raw[name]
        if short <= 0 or day not in bars.date_to_idx:
            continue
        if any(
            precommitted.pullback_veto(
                d, name, inputs[0], inputs[1], inputs[2], inputs[4]
            )
            for d in (prior, day)
        ):
            continue
        old = bars.bars[bars.date_to_idx[prior]].close
        demand[name] = (short, old * 1.03, bars.bars[bars.date_to_idx[day]].close)
    return demand


def trial_run(sync, ctx, extra, lookup):  # noqa: C901 - keep simulation hooks local to this replay
    engine, panel, features, _, schedule, inputs, *_ = ctx
    days = panel[-1]
    original = engine.observe_delivery_capacity_close
    matrix = engine.matrix_account
    events = []
    fills = []
    weights = {}
    stats = Counter()
    reservations = {}
    cursor = 0

    def capture(*args, **kw):
        nonlocal events, fills
        events = kw["selection_events"]
        fills = kw["delivery_execution"].fills
        return matrix(*args, **kw)

    def review(day, book, initial):
        selected = ctx[-1](day, book, initial)
        weights[day] = dict(selected)
        return selected

    def observe(states, day, sleeve, observer):
        nonlocal cursor
        original(states, day, sleeve, observer)
        i = stats["reviews"]
        stats["reviews"] += 1
        today = fills[cursor:]
        cursor = len(fills)
        if len(events) != i + 1 or days[i] != day or any(r[0] != day for r in today):
            raise ValueError("inconsistent decision chronology")
        if not i or i + 1 == len(days):
            return
        previous = days[i - 1]
        owner = schedule[previous]
        prior = events[-2]
        if (
            prior["review"] != previous
            or prior["sleeve"] != str(owner)
            or owner == sleeve
        ):
            raise ValueError("unbound allocation")
        proceeds = sum(
            q * p - fee
            for _, _, _, side, q, p, fee, s in today
            if side == "SELL" and s == str(owner)
        )
        if proceeds <= 0:
            return
        stats["sale_dates"] += 1
        risk = snapshot(
            states, panel[0], day, inputs, features[2], lambda n: lookup(day, n)
        )
        if risk is None:
            stats["unknown"] += 1
            return
        state = next(s for s in states if s["sleeve"] == owner)
        demand = opportunities(panel[0], day, previous, prior, inputs)
        veto = {n for s in states for side in s["pending"] for n in side}
        orders = reserve(
            state,
            weights[previous],
            weights[day],
            demand,
            proceeds,
            risk,
            veto,
            Decimal(extra) / 20000,
            stats,
        )
        for name, order in orders.items():
            reservations[days[i + 1], name, str(owner)] = order
        state["pending"][1].update(orders)
        stats["reservations"] += len(orders)
        stats["retry_dates"] += bool(orders)

    def unchanged(states, day, sleeve):
        return next(s["pending"][1] for s in states if s["sleeve"] == sleeve)

    with (
        patch.object(engine, "matrix_account", capture),
        patch.object(engine, "observe_delivery_capacity_close", observe),
    ):
        result = sync.replay((*ctx[:-1], review), extra, unchanged)
    stats["fills"] = verify_fills(
        result["fills"], days, schedule, reservations, inputs[4]
    )
    return result, stats


def verify_fills(fills, days, schedule, reservations, announced):
    normal = {
        d: str(schedule[prev]) for prev, d in zip(days[:-1], days[1:], strict=True)
    }
    count = 0
    for day, _, name, side, q, p, _, s in fills:
        if side != "BUY" or s == normal[day]:
            continue
        requested, limit = reservations[day, name, s]
        if q > requested or p > limit or name in (announced or {}).get(day, ()):
            raise ValueError("invalid supplementary execution")
        count += 1
    return count


def compare(sync, engine, panel, features, *inputs, fee_context, frozen, **options):
    days = panel[-1]
    fixed, control_hash = engine.daily_switching_frozen_source()
    if (
        frozen["window"] != [str(days[0]), str(days[-1])]
        or frozen["sessions"] != len(days)
        or control_hash
        != "9dcc29e42ebcf0294e73c5ac7db5065ee86ed540f195ac045657ba79e6fe2cc1"
    ):
        raise ValueError("changed date grid or strategy freeze")
    schedule = engine.daily_rank_first_schedule(days)
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(d), *e] for d, e in regimes.items()] != fixed["decision_regime_evidence"]:
        raise ValueError("changed weak-market decision regime evidence")
    changed = []
    review = sync.bear.retention_review(
        True,
        changed,
        engine,
        rankings,
        {day: i for i, day in enumerate(days)},
        regimes,
        features[2],
        inputs[4],
    )
    prior = precommitted.prior_traded_value(panel[0], features[1][0])
    identity = engine.dated_retry_issuer_lookup(
        panel[0], {isin: name for name, isin in fee_context["security_ids"].items()}
    )
    context = (
        engine,
        panel,
        features,
        orders,
        schedule,
        inputs,
        fixed["capital_inr"],
        prior,
        fee_context["security_ids"],
        review,
    )
    references = {
        r["extra_round_trip_bps"]: r
        for r in frozen["results"]
        if r["cohort"] == "bear_hold"
        and r["cap_fraction"] == sync.capacity.PARTICIPATION
    }
    results = []
    for extra in (0, 25):
        print("Checking synchronized reference", extra, flush=True)
        base = sync.replay(context, extra, None)
        sync.bear.match_account(base["account"], references[extra])
        control = sync.replay(
            context,
            extra,
            sync.ClosingObserver(identity, regimes, Decimal(extra) / 20000, False),
        )
        sync.assert_parity(base, control)
        if base["account"]["closing_queue"] != references[extra]["closing_queue"]:
            raise ValueError("closing queue differs")
        tested, stats = trial_run(sync, context, extra, identity)
        account = tested["account"]
        account["annual_balances"] = sync.bear.annual_balances(
            days, tested["curve"], tested["fills"], tested["terminal"]
        )
        use = target.utilization(days, tested["curve"], tested["fills"])
        if (
            stats["reviews"] != len(days)
            or abs(use["mean"] - account["metrics"]["mean_exposure_pct"]) > 1e-7
        ):
            raise ValueError("account exposure mismatch")
        results.append(
            {
                "extra": extra,
                "counts": stats,
                "trial": account,
                "use": use,
                "periods": windows.windows(account),
                **target.compare_metrics(
                    base["account"]["metrics"], account["metrics"]
                ),
            }
        )
    with OUTPUT.open("x") as fp:
        json.dump(
            {
                "source": sync.scope.CONTROL_SHA,
                "runner": checksum(Path(__file__)),
                "engine": {
                    n: checksum(sync.HERE / n)
                    for n in (*sync.ENGINE_V3, "delivery_weak_new_issuer_v3.py")
                },
                "results": results,
            },
            fp,
            indent=2,
            allow_nan=False,
        )
        fp.write("\n")


if __name__ == "__main__":
    from functools import partial

    import delivery_weak_new_issuer_v3 as synchronized

    p = argparse.ArgumentParser()
    p.add_argument("--original-repo", type=Path, required=True)
    with (
        patch.object(synchronized, "OUTPUT", OUTPUT),
        patch.object(synchronized, "compare", partial(compare, synchronized)),
    ):
        synchronized.main(p.parse_args().original_repo)
