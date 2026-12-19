"""Recompute both daily strategies with the 2 dated notice pairs."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_notice_supplement as notices
import delivery_sideways_exposure as sizing
import delivery_steady as framework
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_notice_trial_v1.json")
study = framework.split.study


def simulate(args, prepared, features, extra, flags=None):
    engine, panel = args[:2]
    _, _, _, _, indices, inputs, _ = prepared
    days = panel[-1]
    orders, ranks = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    native = framework.NATIVE_REVIEW(
        True, [], engine, ranks, indices, regimes, features[2], inputs[4]
    )
    stats = Counter()

    def review(day, book, weights):
        base = native(day, book, weights)
        return sizing.selective(
            base, flags is not None and flags[str(day)], stats, sizing.base.full_target
        )

    annual = study.annual_balances
    shadow = {}

    def capture(calendar, curve, fills, terminal):
        history = [
            [str(d), nav, 0, 0, regimes[d][0]]
            for d, nav in zip(calendar, curve[1:], strict=True)
        ]
        shadow.update(sizing.eligibility({"capital": curve[0], "daily": history}))
        stats["cairn_buys_after_removal"] = sum(
            args[10][s] == "INE910H01017" and str(d) >= "2016-11-16" and side == "BUY"
            for d, _, s, side, *_ in fills
        )
        return annual(calendar, curve, fills, terminal)

    with patch.object(study, "annual_balances", capture):
        result = framework.NATIVE_REPLAY(
            engine,
            panel,
            features,
            orders,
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
    if (
        result["status"] != "VERIFIED"
        or len(shadow) != len(days)
        or stats["reviews"] != len(days)
    ):
        raise ValueError(f"incomplete run {result['status']}")
    print(extra, flags is not None, stats, result["metrics"]["cagr"], flush=True)
    return result, stats, shadow


def experiment(args, prepared, ranks):
    original = prepared[0]
    modified, changes = notices.rebuild(args[0], original, args[10], args[1][0])
    print(changes, flush=True)
    references = json.loads(sizing.OUTPUT.read_bytes())["results"]
    frozen = sizing.load_flags()
    results = []
    for extra in (0, 25):
        original_run, before, base_flags = simulate(args, prepared, original, extra)
        if base_flags != frozen[extra]:
            raise ValueError("different shadow decisions")
        selective, _, _ = simulate(args, prepared, original, extra, base_flags)
        (reference,) = [r["trial"] for r in references if r["extra"] == extra]
        if any(selective[k] != reference[k] for k in ("nav_sha256", "fills_sha256")):
            raise ValueError("selective control drift")
        daily, after, flags = simulate(args, prepared, modified, extra)
        trial, counts, _ = simulate(args, prepared, modified, extra, flags)
        if (
            not before["cairn_buys_after_removal"]
            or after["cairn_buys_after_removal"]
            or counts["cairn_buys_after_removal"]
        ):
            raise ValueError("unexpected CAIRN purchases")
        results.append(
            {
                "extra": extra,
                "overlay": changes,
                "daily_control": original_run,
                "selective_control": selective,
                "daily": daily,
                "selective": trial,
                "before": before,
                "after": after,
                "selective_counts": counts,
            }
        )
    return results


def main(repo):
    if OUTPUT.exists():
        raise ValueError("existing output")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(repo)
        doc = json.loads(framework.OUTPUT.read_bytes())
    doc.update(
        trial=checksum(Path(__file__)),
        supplement=checksum(Path(notices.__file__)),
        coverage=notices.PIN,
    )
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
