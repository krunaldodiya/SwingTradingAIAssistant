"""Trace unresolved held security-session keys without modifying risk inputs."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_missing_marks as prior
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_window_gaps_v1.json")


def unresolved(name, series, window, inputs):
    data = series.get(name)
    for d in window:
        if data and d in data.date_to_idx:
            continue
        mark = inputs[3].get(d, {}).get(name)
        if not mark or mark <= 0 or inputs[9].get(d, {}).get(name) != mark:
            yield d


def main(original, sync):
    ref = json.loads(prior.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(prior.__file__)) != ref["runner"]:
        raise ValueError("source or output changed")
    reports = []
    run = prior.control.run
    coverage = prior.coverage

    def tracked(context, extra, lookup, active):
        gaps = defaultdict(set)

        def capture(name, series, window, inputs):
            value = coverage(name, series, window, inputs)
            if value == "unverified":
                for day in unresolved(name, series, window, inputs):
                    gaps[name, day].add(window[-1])
            return value

        with patch.object(prior, "coverage", capture):
            result = run(context, extra, lookup, active)
        issuer = context[8]
        for (s, d), dates in sorted(gaps.items()):
            print(
                extra,
                active,
                s,
                issuer.get(s),
                d,
                len(dates),
                min(dates),
                max(dates),
                flush=True,
            )
        reports.append(
            {
                "extra": extra,
                "combined": active,
                "sessions": len({d for _, d in gaps}),
                "securities": len({s for s, _ in gaps}),
                "security_sessions": len(gaps),
                "affected_dates": len(set().union(*gaps.values())),
                "occurrences": sum(map(len, gaps.values())),
            }
        )
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(prior, "OUTPUT", Path(tmp) / "marks.json"),
        patch.object(prior.control, "run", tracked),
    ):
        prior.main(original, sync)
        if json.loads(prior.OUTPUT.read_bytes()) != ref:
            raise ValueError("marks mismatch")
    for row, account in zip(reports, ref["reports"], strict=True):
        if row["affected_dates"] != account["stats"]["other_days"]:
            raise ValueError("date coverage differs")
    with OUTPUT.open("x") as out:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(prior.OUTPUT),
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
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo, sync)
