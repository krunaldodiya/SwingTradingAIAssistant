"""Require both a positive average and a strict majority of down-day wins."""

import argparse
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_resilience as baseline
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_downside_consistency_v1.json")
average = baseline.resilient


def consistent(returns, benchmark):
    if any(not isfinite(r) for r in returns) or any(
        b is not None and not isfinite(b) for b in benchmark
    ):
        return None
    positive = average(returns, benchmark)
    if positive is not True:
        return positive
    weak = [
        r - b
        for r, b in zip(returns, benchmark, strict=True)
        if b is not None and b < 0
    ]
    return 2 * sum(x > 1e-12 for x in weak) > len(weak)


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    expected = json.loads(baseline.OUTPUT.read_bytes())
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(baseline, "OUTPUT", Path(tmp) / "result.json"),
        patch.object(baseline, "resilient", consistent),
    ):
        baseline.main(original)
        data = json.loads(baseline.OUTPUT.read_bytes())
    if {k: v for k, v in data.items() if k != "results"} != {
        k: v for k, v in expected.items() if k != "results"
    }:
        raise ValueError("resilience sources changed")
    data["signal"] = checksum(Path(__file__))
    with OUTPUT.open("x") as out:
        json.dump(data, out, allow_nan=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
