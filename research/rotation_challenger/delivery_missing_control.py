"""Isolate the complete-history requirement on identical synchronized replays."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_account_correlation as gate
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_missing_control_v1.json")


def cause(name, identity, series, window, uncertain):
    if identity(name) is None:
        return "issuer"
    if name in uncertain:
        return "uncertain"
    bars = series.get(name)
    if bars is None or window[-1] not in bars.date_to_idx:
        return "absent_today"
    return gate.signal_funnel.aligned_eq_returns(bars, window)[0]


def audit(buys, held, identity, reasons, counts):
    unknown = {s for s in held if reasons[s] != "measurable"}
    selected = {}
    blocked = set()
    counts["funding_days"] += 1
    for name, order in buys.items():
        counts["proposed"] += 1
        own = reasons[name] != "measurable"
        peers = {s for s in unknown if identity(s) != identity(name)}
        if not own and not peers:
            selected[name] = order
            continue
        counts["unknown"] += 1
        counts[
            "both" if own and peers else "candidate_only" if own else "held_only"
        ] += 1
        if own:
            counts["candidate_" + reasons[name]] += 1
        blocked.update(peers)
    if len(selected) < len(buys):
        counts["affected_days"] += 1
        counts["fully_blocked_days"] += not selected
    for s in blocked:
        counts["held_days_" + reasons[s]] += 1
    return selected


def run(context, extra, lookup, active):
    series, cross, *_ = context[2]
    calendar = cross[0]
    indexes = {d: i for i, d in enumerate(calendar)}
    uncertain = context[5][8]
    counts = Counter()
    years = {}

    def review(states, day, sleeve):
        counts["reviews"] += 1
        buys = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
        if not buys:
            return {}
        end = indexes[day]
        window = calendar[max(0, end - 60) : end + 1]
        flags = set().union(*(uncertain.get(d, ()) for d in window))
        held = {s for state in states for s, q in state["book"].items() if q > 0}

        def identity(s):
            return lookup(day, s)

        reasons = {
            s: cause(s, identity, series, window, flags) for s in held | buys.keys()
        }
        daily = Counter()
        approved = audit(buys, held, identity, reasons, daily)
        counts.update(daily)
        years.setdefault(str(day.year), Counter()).update(daily)
        if not active:
            return approved
        data = {
            s: ()
            if s in flags
            else gate.signal_funnel.aligned_eq_returns(series.get(s), window)[1]
            for s in reasons
        }
        check = Counter()
        selected = gate.screen(buys, held, identity, data.get, check)
        if (
            check["unknown"] != daily["unknown"]
            or not selected.keys() <= approved.keys()
        ):
            raise ValueError("unknown classification mismatch")
        counts["correlated"] += check["correlated"]
        return selected

    row = gate.base.sync.replay(context, extra, review)["account"]
    if counts["reviews"] != len(context[1][-1]) or counts["unknown"] != sum(
        counts[k] for k in ("held_only", "candidate_only", "both")
    ):
        raise ValueError("coverage mismatch")
    return {"counts": counts, "years": years, "trial": row}


def main(original, sync):
    ref = json.loads(gate.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(gate.__file__)) != ref["runner"]:
        raise ValueError("changed source or output exists")
    rows = []

    def evaluate(context, extra, identity, expected):
        current = run(context, extra, identity, True)
        match = next(r for r in ref["rows"] if r["extra"] == extra)
        if json.loads(json.dumps(current["trial"], allow_nan=False)) != match[
            "trial"
        ] or any(current["counts"][k] != v for k, v in match["counts"].items()):
            raise ValueError("combined account mismatch")
        control = run(context, extra, identity, False)
        rows.append(
            {
                "extra": extra,
                "combined_counts": current["counts"],
                "combined_years": current["years"],
                "missing_only": control,
            }
        )
        return match

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(gate, "OUTPUT", Path(tmp) / "combined.json"),
        patch.object(gate, "evaluate", evaluate),
    ):
        gate.main(original, sync)
        if json.loads(gate.OUTPUT.read_bytes()) != ref or len(rows) != 2:
            raise ValueError("driver mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(gate.OUTPUT),
                "runner": checksum(Path(__file__)),
                "rows": rows,
            },
            f,
            allow_nan=False,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo, sync)
