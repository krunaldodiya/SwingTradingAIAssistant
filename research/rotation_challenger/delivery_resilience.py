"""Relative strength on declining sessions using preceding dated membership."""

import argparse
import json
from math import fsum, isfinite
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_steady as framework
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_resilience_v1.json")


def market(data, membership, previous, day, unknown):
    snapshot = membership.snapshot_for(previous)
    if snapshot is None:
        return None
    changes = []
    for name in (data.keys() & snapshot.members) - unknown:
        series = data[name]
        end = series.date_to_idx.get(day, -1)
        if end < 1 or series.date_to_idx.get(previous) != end - 1:
            continue
        a, b = series.bars[end - 1].close, series.bars[end].close
        if a > 0 and b > 0 and isfinite(a) and isfinite(b):
            changes.append(b / a - 1)
    return median(changes) if len(changes) >= 100 else None


def resilient(returns, benchmark):
    if len(returns) != 60 or len(benchmark) != 60:
        return None
    gaps = [
        a - b
        for a, b in zip(returns, benchmark, strict=True)
        if b is not None and b < 0
    ]
    return fsum(gaps) > 1e-12 if len(gaps) >= 10 else None


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    original_trial = framework.experiment

    def experiment(args, prepared, ranks):
        data, cross, _, membership, _ = prepared[0]
        calendar = cross[0]
        uncertain = prepared[5][8]
        medians = {
            day: market(
                data,
                membership,
                prev,
                day,
                set(uncertain.get(day, ())) | set(uncertain.get(prev, ())),
            )
            for prev, day in zip(calendar[:-1], calendar[1:], strict=True)
        }

        def filter_stock(series, window):
            _, rs = framework.signal_funnel.aligned_eq_returns(series, window)
            return resilient(rs, [medians[d] for d in window[1:]])

        with patch.object(framework, "sustained", filter_stock):
            results = original_trial(args, prepared, ranks)
        for row in results:
            row["benchmark_days"] = len(medians)
            row["usable_days"] = sum(m is not None for m in medians.values())
        return results

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "accounts.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(original)
        data = json.loads(framework.OUTPUT.read_bytes())
    data["framework"] = data.pop("runner")
    data["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as out:
        json.dump(data, out, allow_nan=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
