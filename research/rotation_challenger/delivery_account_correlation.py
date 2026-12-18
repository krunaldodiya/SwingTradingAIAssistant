"""PRD R3: no incremental purchases with positive correlation >=0.85 across issuers."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import correlation
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_overlap_trim as base
import signal_funnel
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_account_correlation_v1.json")


def screen(buys, held, issuer, returns, counts):
    selected = {}
    peers = sorted(set(held))
    for name, order in buys.items():
        counts["proposed"] += 1
        key = issuer(name)
        others = [s for s in peers if issuer(s) != key]
        values = returns(name)
        if (
            key is None
            or not values
            or any(issuer(s) is None or not returns(s) for s in others)
        ):
            counts["unknown"] += 1
        elif any(correlation(values, returns(s)) >= 0.85 for s in others):
            counts["correlated"] += 1
        else:
            selected[name] = order
            if name not in peers:
                peers.append(name)
    return selected


def evaluate(context, extra, identity, expected):
    counts = Counter()
    features = context[2]
    series = features[0]
    days = features[1][0]
    index = {day: i for i, day in enumerate(days)}
    uncertain = context[5][8]

    def observer(states, day, sleeve):
        counts["reviews"] += 1
        buys = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
        if not buys:
            return {}
        end = index[day]
        window = days[max(0, end - 60) : end + 1]
        missing = set().union(*(uncertain.get(d, ()) for d in window))
        held = {s for state in states for s, q in state["book"].items() if q > 0}
        data = {
            s: ()
            if s in missing
            else signal_funnel.aligned_eq_returns(series.get(s), window)[1]
            for s in held | buys.keys()
        }
        return screen(buys, held, lambda s: identity(day, s), data.get, counts)

    def unchanged(states, day, sleeve):
        return next(s["pending"][1] for s in states if s["sleeve"] == sleeve)

    baseline = base.sync.replay(context, extra, unchanged)["account"]
    base.sync.bear.match_account(baseline, expected)
    if baseline["closing_queue"] != expected["closing_queue"]:
        raise ValueError("queue mismatch")
    trial = base.sync.replay(context, extra, observer)["account"]
    if counts["reviews"] != len(context[1][-1]):
        raise ValueError("coverage mismatch")
    return {"extra": extra, "counts": counts, "trial": trial}


def main(original, sync):
    reference = json.loads(base.OUTPUT.read_bytes())
    if (
        OUTPUT.exists()
        or checksum(Path(base.__file__))
        != "18d80b8e7b3bb984d084cf0336986a3a86909eefcde232b96fda8c5130a44afd"
    ):
        raise ValueError("driver changed or output exists")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "sync", sync, create=True),
        patch.object(base, "evaluate", evaluate),
        patch.object(base, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(sync, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(sync, "compare", base.compare),
    ):
        sync.main(original)
        report = json.loads(base.OUTPUT.read_bytes())
    if (
        report["engine"] != reference["engine"]
        or report["source"] != reference["source"]
    ):
        raise ValueError("reference mismatch")
    report["driver"] = report["runner"]
    report["runner"] = checksum(Path(__file__))
    report["signal_funnel"] = checksum(Path(signal_funnel.__file__))
    with OUTPUT.open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo, sync)
