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


def validate_capture(daily, flags, cases, stats, reference, note):
    days = [r[0] for r in daily]
    if dict(stats) != reference["selective_counts"]:
        raise ValueError(f"different selective counts {stats}")
    if days != list(flags) or len(days) != stats["reviews"]:
        raise ValueError(f"Daily calendar mismatch {len(days)} vs {len(flags)}")
    if note["results"] != {"captured": len(days) - 1, "terminal": 1}:
        raise ValueError(f"missing plans {note}")
    if len(cases) != len(days) - 1:
        raise ValueError(f"case count mismatch {len(cases)} vs {len(days) - 1}")
    # The simulator visits each allocation separately. Align by the recorded
    # date only after capture, without changing the ordering inside a plan.
    cases.sort(key=lambda row: row["case"]["session"])
    for i, row in enumerate(cases):
        case = row["case"]
        if [case["session"], case["following"]] != days[i : i + 2]:
            raise ValueError(f"plan calendar mismatch at index {i}")


def capture(args, prepared, features, reference, ranks):
    audit = loader()
    extra = reference["extra"]
    notes = []
    cases = []
    framework = trial.framework
    eligibility = trial.sizing.eligibility
    daily = []

    def record(account):
        if daily or account["capital"] != args[5]:
            raise ValueError("unexpected Daily history")
        daily.extend(account["daily"])
        return eligibility(account)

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
        with patch.object(trial.sizing, "eligibility", record):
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
    validate_capture(daily, flags, cases, stats, reference, note)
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
    return [capture(args, prepared, features, r, ranks) for r in doc["results"]]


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
