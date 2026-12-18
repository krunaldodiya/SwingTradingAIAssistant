"""Historical synchronized runner only. Use the frozen delivery v3 checkout."""

import argparse
import json
from math import isclose, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def equity_total(states, verified=False):
    if (
        len(states) != 4
        or {s["sleeve"] for s in states} != {0, 5, 10, 15}
        or any(
            (s["missing"] and not verified)
            or not isfinite(s["equity"])
            or s["equity"] < 0
            for s in states
        )
    ):
        raise ValueError("incomplete closing valuation")
    return sum(s["equity"] for s in states)


def verify_marks(states, day, data, marks, verified):
    for state in states:
        if not state["missing"]:
            continue
        value = 0
        for name, qty in state["book"].items():
            series = data[name]
            if day in series.date_to_idx:
                price = series.bars[series.date_to_idx[day]].close
            else:
                price = marks[day][name]
                if price <= 0 or verified.get(day, {}).get(name) != price:
                    raise ValueError("unverified alternate close")
            value += qty * price
        if not isclose(
            value + state["cash"], state["equity"], abs_tol=0.005, rel_tol=0
        ):
            raise ValueError("alternate close valuation mismatch")


def reduce_buys(orders, nav, peak):
    if nav > 0.875 * peak:
        return orders.copy()
    return {s: (int(q) // 2, p) for s, (q, p) in orders.items() if q >= 2}


def marked_total(states, day, context, counts):
    gaps = any(s["missing"] for s in states)
    if gaps:
        verify_marks(states, day, context[1][0], context[5][3], context[5][-1])
        counts["alternate_close_days"] = counts.get("alternate_close_days", 0) + 1
    return equity_total(states, verified=gaps)


def main(original):
    import delivery_weak_new_issuer_v3 as v  # noqa: PLC0415 - isolated simulator only

    output = Path(__file__).with_name("delivery_peak_budget_v1.json")
    if output.exists():
        raise FileExistsError(output.name)
    reference = json.loads(v.OUTPUT.read_bytes())
    replay = v.replay
    observe = v.research.observe_delivery_capacity_close
    runs = []

    def run(context, extra, observer):
        if observer is None:
            return replay(context, extra, None)
        trial = observer.enabled
        observer.enabled = False
        curve = [context[6]]
        peak = context[6]
        counts = {"below": 0, "affected": 0, "orders_reduced": 0}

        def close(states, day, sleeve, callback):
            nonlocal peak
            if day != context[1][-1][len(curve) - 1]:
                raise ValueError("session order")
            nav = marked_total(states, day, context, counts)
            curve.append(nav)
            peak = max(peak, nav)

            def decide(*args):
                buys = callback(*args)
                if not trial:
                    return buys
                new = reduce_buys(buys, nav, peak)
                counts["below"] += nav <= 0.875 * peak
                counts["affected"] += new != buys
                counts["orders_reduced"] += sum(
                    new.get(s) != x for s, x in buys.items()
                )
                return new

            observe(states, day, sleeve, decide)

        with patch.object(v.research, "observe_delivery_capacity_close", close):
            result = replay(context, extra, observer)
        if curve != result["curve"]:
            raise ValueError("observed close differs")
        runs.append(
            {
                "trial": trial,
                "extra_bps": extra,
                "counts": counts,
                "account": result["account"],
                **v.aggregate_periods(context, result, observer),
            }
        )
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(v, "OUTPUT", Path(tmp) / "scratch.json"),
        patch.object(v, "replay", run),
    ):
        v.main(original)
        scratch = json.loads(v.OUTPUT.read_bytes())
        if [r for r in scratch["results"] if r["arm"] == "synchronized_control"] != [
            r for r in reference["results"] if r["arm"] == "synchronized_control"
        ] or len(runs) != 4:
            raise ValueError("control mismatch")
    with output.open("x") as handle:
        json.dump(
            {
                "runner": v.checksum(Path(__file__)),
                "source": v.checksum(v.OUTPUT),
                "engine": scratch["current_sources_sha256"],
                "results": runs,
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
