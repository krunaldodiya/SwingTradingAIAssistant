"""Run with the pinned historical handoff on the frozen capacity checkout."""

import importlib.util
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_decisions as decisions

HERE = Path(__file__).parent


def main(original):
    spec = importlib.util.spec_from_file_location(
        "main_handoff", HERE / "delivery_historical_handoff.py"
    )
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    prior = json.loads(audit.OUTPUT.read_bytes())
    original_compare = audit.compare
    counts = defaultdict(Counter)

    def compare(shadow, case, profile, weights, result, stress):
        outcome = original_compare(shadow, case, profile, weights, result, stress)
        if outcome != "matched":
            raise AssertionError(outcome)
        receipt = shadow.evening(case, profile=profile)
        states = case["action_states"]
        report = decisions.project(shadow, receipt, case, states, profile=profile)
        sells, buys = result
        tally = counts[f"{profile}_{case['extra_bps']}"]
        tally["reviews"] += 1
        expected = {s: q for s, (q, _) in buys.items()}
        expected.update({s: -q for s, q in sells.items()})
        rows = report["decisions"]
        if {r["symbol"] for r in rows} != case["holdings"].keys() | buys.keys():
            raise AssertionError("missing positions")
        for row in rows:
            if (row["share_delta"] or 0) != expected.get(row["symbol"], 0):
                raise AssertionError("wrong direction or quantity")
            tally[row["action"]] += 1
        if sells:
            veto = next(iter(sells))
            changed = dict(states)
            del changed[veto]
            blocked = decisions.project(shadow, receipt, case, changed, profile=profile)
            if (
                blocked["reductions"]
                != [{"symbol": s, "shares": q} for s, q in sells.items() if s != veto]
                or blocked["additions"] != report["additions"]
            ):
                raise AssertionError("sale veto changed other reservations")
            tally["sale_vetoes"] += 1
        return outcome

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(audit, "OUTPUT", Path(tmp) / "results.json"),
        patch.object(audit, "compare", compare),
    ):
        audit.main(original)
        if json.loads(audit.OUTPUT.read_bytes()) != prior or len(counts) != 4:
            raise ValueError("historical replay mismatch")
    with (HERE / "delivery_decisions_v1.json").open("x") as f:
        json.dump(
            {
                "accounts": counts,
                "base": audit.checksum(audit.OUTPUT),
                "classifier": audit.checksum(Path(decisions.__file__)),
                "runner": audit.checksum(Path(__file__)),
            },
            f,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
