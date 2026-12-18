"""Count valuation-only coverage, without substituting prices in features or fills."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_missing_control as control
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_missing_marks_v1.json")


def coverage(name, series, window, inputs):
    data = series.get(name)
    missing = [day for day in window if data is None or day not in data.date_to_idx]
    if len(window) != 61 or not missing:
        return "other"
    for d in missing:
        mark = inputs[3].get(d, {}).get(name)
        if not mark or mark <= 0 or inputs[9].get(d, {}).get(name) != mark:
            return "unverified"
    if any(
        name in inputs[0].get(d, {})
        or name in inputs[6].get(d, {})
        or name in inputs[6].get(d, {}).values()
        for d in window
    ):
        return "conversion_window"
    return "verified_marks"


def tally(buys, held, identity, counts, observed, stats):
    if counts["unknown"]:
        if counts["unknown"] != counts["held_only"]:
            raise ValueError("unexpected candidate cause")
        affected = {
            s
            for s in held
            if s in observed and any(identity(s) != identity(b) for b in buys)
        }
        if not affected:
            raise ValueError("unexplained block")
        for s in affected:
            stats["/".join(observed[s])] += 1
        if all(observed[s][1] == "verified_marks" for s in affected):
            stats["verified_days"] += 1
            stats["verified_requests"] += counts["unknown"]
        else:
            stats["other_days"] += 1
            stats["other_requests"] += counts["unknown"]


def main(original, sync):
    ref = json.loads(control.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(control.__file__)) != ref["runner"]:
        raise ValueError("driver or output changed")
    run = control.run
    cause = control.cause
    audit = control.audit
    reports = []

    def tracked(context, extra, lookup, active):
        stats = Counter()
        observed = {}

        def tag(name, identity, series, window, uncertain):
            reason = cause(name, identity, series, window, uncertain)
            if reason != "measurable":
                observed[name] = (reason, coverage(name, series, window, context[5]))
            return reason

        def record(buys, held, identity, reasons, counts):
            result = audit(buys, held, identity, reasons, counts)
            tally(buys, held, identity, counts, observed, stats)
            observed.clear()
            return result

        with (
            patch.object(control, "cause", tag),
            patch.object(control, "audit", record),
        ):
            result = run(context, extra, lookup, active)
        if (
            stats["verified_requests"] + stats["other_requests"]
            != result["counts"]["unknown"]
        ):
            raise ValueError("unreconciled")
        reports.append({"extra": extra, "combined": active, "stats": stats})
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(control, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(control, "run", tracked),
    ):
        control.main(original, sync)
        if json.loads(control.OUTPUT.read_bytes()) != ref or len(reports) != 4:
            raise ValueError("replay mismatch")
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "source": checksum(control.OUTPUT),
                "runner": checksum(Path(__file__)),
                "reports": reports,
            },
            out,
            indent=2,
            allow_nan=False,
        )
        out.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo, sync)
