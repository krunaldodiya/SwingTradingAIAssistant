"""Capture isolated corrected planner inputs and expected results for offline parity."""

import argparse
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import delivery_notice_trial as trial
import delivery_streak_replay as storage
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
HANDOFF = HERE / "delivery_historical_handoff.py"
PRIVATE = storage.PRIVATE.parent / "selective-notice-cases-v1"
OUTPUT = HERE / "delivery_selective_cases_v1.json"
SOURCE = "24febea89b582f9cff1a375268e3d4de72b7c9552556320814452e7d3750a824"


def loader():
    spec = importlib.util.spec_from_file_location("corrected_handoff", HANDOFF)
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    if audit.study is not trial.study:
        raise ValueError("different account engines")
    return audit


def matched(actual, expected):
    if actual["status"] != "VERIFIED" or any(
        actual[k] != expected[k]
        for k in ("nav_sha256", "fills_sha256", "annual_balances", "metrics")
    ):
        raise ValueError("changed corrected account")


def capture(args, prepared, features, reference, ranks, regimes):
    audit = loader()
    extra = reference["extra"]
    notes = []
    cases = []
    framework = trial.framework
    annual = trial.study.annual_balances
    daily = []

    def record(days, curve, fills, terminal):
        daily.extend(
            [str(d), nav, 0, 0, regimes[d][0]]
            for d, nav in zip(days, curve[1:], strict=True)
        )
        return annual(days, curve, fills, terminal)

    def collect(_shadow, case, _profile, weights, result, stress):
        sales, buys = result
        cases.append(
            {
                "case": case,
                "weights": list(weights.items()),
                "sales": list(sales.items()),
                "buys": list(buys.items()),
                "stress": str(stress),
            }
        )
        return "captured"

    factory, replay = audit.observers(notes, SimpleNamespace(RETENTION="selective"))
    engine = args[0]
    with patch.object(engine, "rank_first_order_provenance", return_value=ranks):
        with patch.object(trial.study, "annual_balances", record):
            base, _, flags = trial.simulate(args, prepared, features, extra)
        matched(base, reference["daily"])
        with (
            patch.object(audit, "compare", collect),
            patch.object(framework, "NATIVE_REVIEW", factory),
            patch.object(framework, "NATIVE_REPLAY", replay),
        ):
            result, stats, _ = trial.simulate(args, prepared, features, extra, flags)
    matched(result, reference["selective"])
    (note,) = notes
    if (
        stats != reference["selective_counts"]
        or note["results"] != {"captured": len(daily) - 1, "terminal": 1}
        or [row["case"]["session"] for row in cases] != list(flags)[:-1]
        or [r[0] for r in daily] != list(flags)
    ):
        raise ValueError(f"missing plans {note}")
    records = {
        "extra": extra,
        "capital": args[5],
        "daily": daily,
        "cases": cases,
        "flags": flags,
    }
    folder = PRIVATE / str(extra)
    with (
        patch.object(storage, "PRIVATE", folder),
        patch.object(storage, "SOURCE", SOURCE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(records)
    return {
        "extra": extra,
        "private": checksum(folder / "accounts.json"),
        "cases": len(cases),
        "marked": note["matched_cases"]["marked_reviews"],
    }


def experiment(args, prepared, _ranks):
    engine, panel = args[:2]
    doc = json.loads(trial.OUTPUT.read_bytes())
    features, counts = trial.notices.rebuild(engine, prepared[0], args[10], panel[0])
    if any(r["overlay"] != counts for r in doc["results"]):
        raise ValueError("different roster")
    ranks = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(panel[-1]))
    )
    regimes = engine.daily_retention_decision_regimes(features, ranks[0])
    return [
        capture(args, prepared, features, r, ranks, regimes) for r in doc["results"]
    ]


def main(repo):
    if OUTPUT.exists() or checksum(trial.OUTPUT) != SOURCE:
        raise ValueError("existing output or changed corrected replay")
    framework = trial.framework
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if PRIVATE.is_symlink() or PRIVATE.stat().st_mode & 0o077:
        raise ValueError("unsafe private folder")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "corrected.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(repo)
        results = json.loads(framework.OUTPUT.read_bytes())["results"]
    receipt = {
        "runner": checksum(Path(__file__)),
        "handoff": checksum(HANDOFF),
        "source": SOURCE,
        "results": results,
    }
    with OUTPUT.open("x") as fp:
        json.dump(receipt, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
