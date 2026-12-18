"""Historical planner parity under hypothetical clear action states. No paper evidence."""

import argparse
import importlib.util
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_costs import DeliveryExecution, buy_total
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_historical_handoff_v3.json"
REFERENCE = "1bbdefc60957327b32844e390eb68008dcae6b1ec1bf31e169a7c39226f8d3c8"


def compare(shadow, case, profile, weights, result, stress):
    evening = shadow.evening(case, profile=profile)
    morning = shadow.morning(evening, case, case["action_states"], profile=profile)
    sells, buys = result
    plan = evening["plan"]
    if evening["targets"] != list(weights):
        return "target_difference"
    if plan["reductions"] != [{"symbol": s, "shares": q} for s, q in sells.items()]:
        return "sale_difference"
    expected = [
        {
            "symbol": s,
            "shares": q,
            "maximum_modeled_open_inr": p,
            "maximum_reserved_inr": float(buy_total(Decimal(str(p)), q, stress)),
        }
        for s, (q, p) in buys.items()
    ]
    if plan["additions"] != expected or morning["additions"] != expected:
        return "purchase_difference"
    if abs(morning["cash_reserved_inr"] - plan["cash_reserved_inr"]) > 0.005:
        return "cash_difference"
    if expected:
        states = case["action_states"].copy()
        del states[expected[0]["symbol"]]
        reduced = shadow.morning(evening, case, states, profile=profile)
        if reduced["additions"] != expected[1:]:
            return "veto_difference"
    return "matched"


def check(
    engine,
    panel,
    features,
    orders,
    schedule,
    extra,
    security_ids,
    state,
    planner,
    shadow,
    profile,
    day,
    book,
    cash,
    weights,
    closes,
    result,
    stress,
):
    i = state["index"][day]
    if i + 1 >= len(panel[-1]):
        return "terminal"
    rank = state["rank"][i]
    median = state["regime"][day][-1]
    if median is None:
        return "no_median"
    if any(int(q) != q for q in book.values()):
        return "fractional"
    if set(state["veto"].get(day, ())).intersection(set(rank) | book.keys()):
        return "announcement"
    names = set(rank) | book.keys()
    breadth = features[1][4][day]
    case = {
        "phase": schedule[day],
        "session": str(day),
        "following": str(panel[-1][i + 1]),
        "median_pct": median,
        "breadth_pct": breadth,
        "target_pct": 50 if breadth < 50 else 100,
        "ranking": rank,
        "shortlist": list(orders[i]["breadth"]),
        "symbols": {s: (security_ids[s], state["sectors"].get(s)) for s in names},
        "valuation_only": state["valuation_only"],
        "holdings": {s: int(q) for s, q in book.items()},
        "cash": cash,
        "pending_cash": 0,
        "extra_bps": extra,
        "closes": {s: closes[s] for s in set(weights) | book.keys() if s in closes},
        "source_digest": engine.paper_digest(rank),
        "account_digest": engine.paper_digest([book, cash]),
        "action_states": dict.fromkeys(names, "ACTION_COVERAGE_VERIFIED"),
    }
    with patch.object(DeliveryExecution, "planner", planner):
        return compare(shadow, case, profile, weights, result, stress)


def classify(*args):
    try:
        return check(*args)
    except ValueError as exc:
        status = "rejected"
        if str(exc) in (
            "invalid sealed delivery inputs",
            "sealed daily selection mismatch",
            "delivery reductions diverged",
        ):
            status = str(exc)
    return status


def validate_quoted(full, quoted, closes):
    if quoted != {k: q for k, q in full.items() if k in closes}:
        raise ValueError("changed quoted positions")


def reconcile(status, full, quoted, closes, equity, cash, result, counts, requested):
    validate_quoted(full, quoted, closes)
    missing = full.keys() - quoted.keys()
    visible = cash + sum(q * closes[s] for s, q in quoted.items())
    if missing:
        if visible >= equity:
            raise ValueError("missing position lacks positive valuation")
        counts["incomplete_" + status] += 1
        return "blocked_incomplete_book"
    if abs(visible - equity) > 0.005:
        raise ValueError("unexplained equity")
    if status == "matched":
        counts["with_holdings"] += bool(full)
        counts["with_veto_test"] += bool(result[1])
        counts["cash_constrained"] += any(
            result[1].get(s, (0,))[0] < q for s, (q, _) in requested.items()
        )
    return status


def observers(accounts, shadow):
    original_factory = study.retention_review
    state = {}

    def factory(
        enabled, changed, engine, rankings, indexes, regimes, sectors, announced
    ):
        state.update(
            rank=rankings,
            index=indexes,
            regime=regimes,
            sectors=sectors,
            veto=announced or {},
        )
        return original_factory(
            enabled, changed, engine, rankings, indexes, regimes, sectors, announced
        )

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
        marks = study.capacity.VerifiedMarks(inputs[3], inputs[9])
        records = {}
        counts = Counter()
        profile = shadow.RETENTION if cohort == "bear_hold" else shadow.ORIGINAL

        context = []

        def observe(day, book, weights):
            context.append((day, dict(book)))
            return review(day, book, weights)

        executions = []

        def track(instance, native):
            plan = planner(instance, native)
            executions.append(instance)

            def wrapped(book, cash, weights, closes, equity, *args, **kwargs):
                result = plan(book, cash, weights, closes, equity, *args, **kwargs)
                day, full = context.pop()
                if day in records:
                    raise ValueError("duplicate review")
                validate_quoted(full, book, closes)
                missing = full.keys() - book.keys()
                values = {s: marks[day][s] for s in missing}
                state["valuation_only"] = values
                counts["marked_reviews"] += bool(values)
                status = classify(
                    engine,
                    panel,
                    features,
                    orders,
                    schedule,
                    extra,
                    security_ids,
                    state,
                    planner,
                    shadow,
                    profile,
                    day,
                    full,
                    cash,
                    weights,
                    closes,
                    result,
                    instance.stress,
                )
                counts["marked_matches"] += bool(values) and status == "matched"
                records[day] = reconcile(
                    status,
                    full,
                    full,
                    closes | values,
                    equity,
                    cash,
                    result,
                    counts,
                    kwargs["requested"],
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
                "reviews": len(records),
                "results": dict(Counter(records.values())),
                "matched_cases": dict(counts),
            }
        )
        return row

    return factory, replay


def main(original_repo):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("existing output or changed reference")
    base = json.loads(study.OUTPUT.read_bytes())
    accounts = []
    source = original_repo / "research/rotation_challenger/delivery_paper_preview.py"
    digest = checksum(source)
    spec = importlib.util.spec_from_file_location("main_preview", source)
    shadow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shadow)
    factory, replay = observers(accounts, shadow)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as temp,
        patch.object(study, "OUTPUT", Path(temp) / "comparison.json"),
        patch.object(study, "replay", replay),
        patch.object(study, "retention_review", factory),
    ):
        study.main(original_repo)
        if json.loads(study.OUTPUT.read_bytes()) != base or len(accounts) != 4:
            raise ValueError("control mismatch")
    if checksum(source) != digest:
        raise ValueError("changed preview")
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "source": REFERENCE,
                "main_preview": digest,
                "hypothetical_clear_actions": True,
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
