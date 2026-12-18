"""Historical synchronized runner only. Use the frozen delivery v3 checkout."""

import argparse
import json
from collections import Counter
from math import isfinite
from pathlib import Path
from statistics import fmean, pstdev
from tempfile import TemporaryDirectory
from unittest.mock import patch

from delivery_peak_budget import marked_total


def stretched(series, window):
    if series is None or len(window) != 20:
        return None
    end = series.date_to_idx.get(window[-1], -1)
    if end < 19:
        return None
    bars = series.bars[end - 19 : end + 1]
    if [b.session for b in bars] != list(window):
        return None
    prices = [float(b.close) for b in bars]
    if any(not isfinite(p) or p <= 0 for p in prices):
        return None
    return prices[-1] > fmean(prices) + 2 * pstdev(prices)


def screen(states, buys, issuer, measure, counts):
    held = {
        issuer(s)
        for state in states
        for side in (state["book"], state["pending"][0])
        for s in side
    }
    pending = Counter(issuer(s) for state in states for s in state["pending"][1])
    if None in held or None in pending:
        raise ValueError("unresolved issuer")
    result = {}
    for name, order in buys.items():
        key = issuer(name)
        if key in held or pending[key] > 1:
            counts["protected"] += 1
        else:
            counts["first"] += 1
            skip = measure(name)
            if skip is None:
                counts["unavailable"] += 1
            elif skip:
                counts["skipped"] += 1
                continue
        result[name] = order
    return result


def main(original):
    import delivery_weak_new_issuer_v3 as v  # noqa: PLC0415 - isolated simulator only

    output = Path(__file__).with_name("delivery_extension_v1.json")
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
        calendar = context[2][1][0]
        indices = {d: i for i, d in enumerate(calendar)}
        counts = Counter()

        def close(states, day, sleeve, callback):
            if day != context[1][-1][len(curve) - 1]:
                raise ValueError("session order")
            curve.append(marked_total(states, day, context, counts))
            end = indices[day]
            window = calendar[max(0, end - 19) : end + 1]

            def decide(*args):
                buys = callback(*args)
                if not trial or not buys:
                    return buys
                unknown = set().union(*(context[5][8].get(d, ()) for d in window))
                kept = screen(
                    states,
                    buys,
                    lambda s: observer.issuer(day, s),
                    lambda s: (
                        None
                        if s in unknown
                        else stretched(context[2][0].get(s), window)
                    ),
                    counts,
                )
                counts["changed_closes"] += kept != buys
                return kept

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
                "valuation": v.checksum(
                    Path(__file__).with_name("delivery_peak_budget.py")
                ),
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
