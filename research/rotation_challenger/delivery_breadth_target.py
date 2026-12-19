"""Test native breadth sizing with the daily weak-market holding rule unchanged."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_exposure_windows as windows
import delivery_full_target as base

SOURCE = "cb24c99c5fba1dfb4b6ba98dffa352f77759b2287d8827a603c15017cc63d8f8"
OUTPUT = Path(__file__).with_name("delivery_breadth_target_v1.json")


def restore_breadth(weights):
    """Invert exactly the four possible native outputs, without filling vacant slots."""
    if not weights:
        return {}
    native = {0.1: 0.1, 0.05: 0.05, 0.1 * 0.8: 0.1, 0.05 * 0.8: 0.05}
    weight = next(iter(weights.values()))
    if len(weights) > 10 or weight not in native or len(set(weights.values())) != 1:
        raise ValueError("unexpected exposure regime")
    return dict.fromkeys(weights, native[weight])


def main(repo):
    if OUTPUT.exists() or base.audit.checksum(Path(base.__file__)) != SOURCE:
        raise ValueError("changed runner or existing evidence")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(base, "OUTPUT", Path(folder) / "trial.json"),
        patch.object(base, "full_target", restore_breadth),
    ):
        base.main(repo)
        doc = json.loads(base.OUTPUT.read_bytes())
        doc["windows"] = windows.paired()
    doc["sizing_source"] = base.audit.checksum(Path(__file__))
    doc["period_source"] = base.audit.checksum(Path(windows.__file__))
    with OUTPUT.open("x") as f:
        json.dump(doc, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
