"""Reproduce both frozen accounts and measure company-level flat-to-long gaps."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from delivery_peak_budget import marked_total
from delivery_turtle_trail import overlay, trail_break


def gaps(days, held, fills, issuer):  # noqa: C901 - reconcile transitions chronologically
    if list(held) != list(days):
        raise ValueError("session mismatch")
    pairs = defaultdict(set)
    for day, _, symbol, side, *_ in fills:
        pairs[day, side].add(issuer(day, symbol))
    counts = Counter()
    waiting = {}
    for i, day in enumerate(days):
        current, unknown = held[day]
        if not i:
            continue
        prior, prior_unknown = held[days[i - 1]]
        if unknown or prior_unknown:
            counts["unknown_sessions"] += 1
            counts["interrupted"] += len(waiting)
            waiting.clear()
            continue
        for key in prior - current:
            if key not in pairs[day, "SELL"]:
                counts["unmatched_disappearances"] += 1
                continue
            counts["exits"] += 1
            waiting[key] = i
        for key in current - prior:
            if key not in waiting:
                continue
            lag = i - waiting.pop(key)
            if key not in pairs[day, "BUY"]:
                counts["unmatched_returns"] += 1
                continue
            counts["reentries"] += 1
            for n in (1, 5, 10, 20):
                counts[f"within_{n}"] += lag <= n
                counts[f"eligible_{n}"] += i - lag + n < len(days)
                counts[f"fast_complete_{n}"] += lag <= n and i - lag + n < len(days)
    counts["still_out"] = len(waiting)
    for n in (1, 5, 10, 20):
        counts[f"eligible_{n}"] += sum(
            start + n < len(days) for start in waiting.values()
        )
    if counts["exits"] != sum(
        counts[k]
        for k in ("still_out", "reentries", "interrupted", "unmatched_returns")
    ):
        raise ValueError("unbalanced exits")
    return dict(counts)


def main(original):
    import delivery_weak_new_issuer_v3 as v  # noqa: PLC0415 - isolated simulator only

    output = Path(__file__).with_name("delivery_turtle_trail_v1.json")
    saved = json.loads(output.read_bytes())
    evidence = output
    output = Path(__file__).with_name("delivery_reentry_v1.json")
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
            observe(states, day, sleeve, callback)
            if not trial:
                return
            end = indices[day]
            window = calendar[max(0, end - 10) : end + 1]
            unknown = set().union(*(context[5][8].get(d, ()) for d in window))
            overlay(
                states,
                lambda s: (
                    None if s in unknown else trail_break(context[2][0].get(s), window)
                ),
                counts,
            )

        with patch.object(v.research, "observe_delivery_capacity_close", close):
            result = replay(context, extra, observer)
        if curve != result["curve"]:
            raise ValueError("observed close differs")
        if result["account"] != saved["results"][len(runs)]["account"]:
            raise ValueError("historical account mismatch")
        runs.append(
            {
                "trial": trial,
                "extra_bps": extra,
                "gaps": gaps(
                    context[1][-1], observer.held, result["fills"], observer.issuer
                ),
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
                "source": v.checksum(evidence),
                "trail": v.checksum(
                    Path(__file__).with_name("delivery_turtle_trail.py")
                ),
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
