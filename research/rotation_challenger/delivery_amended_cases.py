"""Capture 3-notice planner decisions separately from frozen 2-notice cases."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_april_replay as amendment
from delivery_reference_diagnostic import checksum

capture = amendment.controls
framework = amendment.framework
SOURCE = "cca35ae1380d09ffd880d0566fdfdf1c6bedbe9026bcce4474c90d325828c080"
PRIVATE = capture.PRIVATE.with_name("selective-april-cases-v1")
OUTPUT = Path(__file__).with_name("delivery_amended_cases_v1.json")


def references():
    doc = amendment.verified_json(amendment.OUTPUT, SOURCE)
    rows = [r for r in doc["results"] if r["revised"]]
    if (
        doc["controls"] != capture.SOURCE
        or doc["amendment"] != checksum(Path(amendment.__file__))
        or doc["evidence"] != amendment.EVIDENCE
        or [r["extra"] for r in rows] != [0, 25]
        or any(r[n]["removed_buys"] for r in rows for n in ("daily", "selective"))
    ):
        raise ValueError("unexpected amendment")
    return [
        {
            "extra": r["extra"],
            "overlay": r["overlay"],
            "daily": r["daily"]["account"],
            "selective": r["selective"]["account"],
            "selective_counts": r["selective"]["counts"],
        }
        for r in rows
    ]


def experiment(args, prepared, _ranks):
    engine, panel = args[:2]
    refs = references()
    with amendment.april.supplement():
        features, counts = amendment.trial.notices.rebuild(
            engine, prepared[0], args[10], panel[0]
        )
    if any(dict(counts) != r["overlay"] for r in refs):
        raise ValueError("changed April membership")
    ranks = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(panel[-1]))
    )
    with (
        patch.object(capture, "PRIVATE", PRIVATE),
        patch.object(capture, "SOURCE", SOURCE),
    ):
        return [capture.capture(args, prepared, features, r, ranks) for r in refs]


def main(repo):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    references()
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if PRIVATE.is_symlink() or PRIVATE.stat().st_mode & 0o077:
        raise ValueError("unsafe April directory")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "replay.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(repo)
        results = json.loads(framework.OUTPUT.read_bytes())["results"]
    receipt = {
        "source": SOURCE,
        "driver": checksum(Path(__file__)),
        "runner": checksum(Path(capture.__file__)),
        "handoff": checksum(capture.HANDOFF),
        "results": results,
    }
    with OUTPUT.open("x") as fp:
        json.dump(receipt, fp, allow_nan=False, indent=2)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
