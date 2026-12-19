"""Capture only the verified selective sizing accounts for private analysis."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sideways_books as books
import delivery_sideways_exposure as trial
import delivery_streak_replay as storage
from delivery_reference_diagnostic import checksum

SOURCE = "0da42a00accb8c2525cabb30afd2c76ddef3c5c74b5284940fff626c62b4f377"
PRIVATE = storage.PRIVATE.parent / "selective-history-v1"


def main(repo):
    ref = json.loads(trial.OUTPUT.read_bytes())
    if (
        checksum(trial.OUTPUT) != SOURCE
        or checksum(Path(trial.__file__)) != ref["sizing"]
    ):
        raise ValueError("changed selective trial")
    study = trial.base.study
    original = study.replay
    audit = study.capacity.audit_run
    records = []
    targets = {r["trial"]["nav_sha256"]: r["trial"] for r in ref["results"]}

    def replay(*args):
        if args[6] != "bear_hold" or not args[8]:
            return original(*args)
        issuer = args[0].dated_retry_issuer_lookup(
            args[1][0], {isin: name for name, isin in args[10].items()}
        )

        def capture(engine, panel, curve, fills, account, terminal, budget, inputs):
            row = audit(engine, panel, curve, fills, account, terminal, budget, inputs)
            expected = targets.pop(row["nav_sha256"], None)
            if expected is not None:
                if (
                    row["fills_sha256"] != expected["fills_sha256"]
                    or args[7] != expected["extra_round_trip_bps"]
                ):
                    raise ValueError("changed trial fills")
                records.append(
                    {
                        "extra": args[7],
                        "rows": books.history(panel, curve, fills, inputs, issuer),
                    }
                )
            return row

        with patch.object(study.capacity, "audit_run", capture):
            return original(*args)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(trial, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(study, "replay", replay),
    ):
        trial.main(repo)
        if targets or len(records) != 2 or json.loads(trial.OUTPUT.read_bytes()) != ref:
            raise ValueError("selective trial mismatch")
    with (
        patch.object(storage, "SOURCE", SOURCE),
        patch.object(storage, "PRIVATE", PRIVATE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(records)
    print("Verified selective histories at both costs", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
