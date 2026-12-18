"""Cross the two ranked target lists with the two incumbent priorities."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_resilience as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_resilience_parts_v1.json")


def check_ranks(original, revised):
    if original.keys() != revised.keys() or any(
        sorted(row[:20]) != sorted(revised[i][:20]) or row[20:] != revised[i][20:]
        for i, row in original.items()
    ):
        raise ValueError("pool changed")


def variants(original, targets, native, changed):
    return [("shortlist", targets, native), ("retention", original, changed)]


def mixed(args, prepared, ranks, targets, revised):
    check_ranks(ranks, revised)
    engine, panel = args[:2]
    features, orders, _, regimes, indices, inputs, _ = prepared
    results = []
    for name, weights, priority in variants(orders, targets, ranks, revised):
        for extra in (0, 25):
            print(name, extra, flush=True)
            review = study.framework.NATIVE_REVIEW(
                True, [], engine, priority, indices, regimes, features[2], inputs[4]
            )
            row = study.framework.NATIVE_REPLAY(
                engine,
                panel,
                features,
                weights,
                args[4],
                args[5],
                "bear_hold",
                extra,
                True,
                inputs,
                args[10],
                review,
                args[-1],
            )
            if row["status"] != "VERIFIED":
                raise ValueError(row["status"])
            results.append({"arm": name, "account": row})
    return results


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    expected = json.loads(study.OUTPUT.read_bytes())
    framework = study.framework
    trial = framework.experiment
    review = framework.NATIVE_REVIEW
    replay = framework.NATIVE_REPLAY
    saved = []

    def capture(args, prepared, ranks):
        with (
            patch.object(framework, "NATIVE_REVIEW", wraps=review) as reviews,
            patch.object(framework, "NATIVE_REPLAY", wraps=replay) as accounts,
        ):
            result = trial(args, prepared, ranks)
            if reviews.call_count != 2 or accounts.call_count != 2:
                raise ValueError("unexpected trial count")
            saved.append(
                (
                    args,
                    prepared,
                    ranks,
                    accounts.call_args.args[3],
                    reviews.call_args.args[3],
                )
            )
            return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "paired.json"),
        patch.object(framework, "experiment", capture),
    ):
        study.main(original)
        if json.loads(study.OUTPUT.read_bytes()) != expected or len(saved) != 1:
            raise ValueError("joint control mismatch")
    results = mixed(*saved.pop())
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(study.OUTPUT),
                "results": results,
            },
            handle,
            indent=2,
            allow_nan=False,
        )
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
