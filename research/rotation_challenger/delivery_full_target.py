"""Counterfactual only. Remove exposure scaling for the currently reviewed book."""

import argparse
import json
from collections import Counter
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_deployment as audit

study = audit.study
OUTPUT = Path(__file__).with_name("delivery_full_target_v1.json")


def full_target(weights):
    if len(weights) > 10 or any(
        not isfinite(w) or not 0 < w <= 0.1 for w in weights.values()
    ):
        raise ValueError("unexpected daily weights")
    return dict.fromkeys(weights, 0.1)


def compare_metrics(control, trial):
    gains = {k: trial[k] - control[k] for k in ("cagr", "win_rate_pct")}
    if not all(map(isfinite, [*gains.values(), trial["dd"]])) or trial["dd"] > 0:
        raise ValueError("invalid comparison")
    return {
        "gains_pp": gains,
        "primary_dd_pass": trial["dd"] >= -25,
        "conditional_screen": trial["dd"] >= -30 and min(gains.values()) >= 3,
    }


def utilization(days, curve, fills):
    cash = curve[0]
    flows = Counter()
    for d, _, _, side, q, p, fee, _ in fills:
        if side not in ("SELL", "BUY"):
            raise ValueError("invalid direction")
        flows[d] += (1 if side == "SELL" else -1) * q * p - fee
    levels = []
    for day, value in zip(days, curve[1:], strict=True):
        cash += flows.pop(day, 0)
        if not value > 0 or not -0.01 <= cash <= value + 0.01:
            raise ValueError("inconsistent cash")
        levels.append(100 * (1 - cash / value))
    if flows or not levels:
        raise ValueError("calendar mismatch")
    return {
        "sessions": len(levels),
        "mean": sum(levels) / len(levels),
        "in_band": sum(x >= 95 - 1e-10 for x in levels),
    }


def main(repo):  # noqa: C901 - keep the frozen control hooks scoped to one replay
    if audit.checksum(study.OUTPUT) != audit.REFERENCE or OUTPUT.exists():
        raise ValueError("control changed or report exists")
    reference = json.loads(study.OUTPUT.read_bytes())
    original = study.replay
    results = []
    factory = study.retention_review
    annual = study.annual_balances
    reviews = {}

    def capture(enabled, changed, *rest):
        native = factory(enabled, changed, *rest)
        reviews[native] = factory(enabled, [], *rest)
        return native

    def measure(args):
        samples = []

        def record(days, curve, fills, terminal):
            result = annual(days, curve, fills, terminal)
            samples.append(utilization(days, curve, fills))
            return result

        with patch.object(study, "annual_balances", record):
            row = original(*args)
        if (
            len(samples) != 1
            or abs(samples[0]["mean"] - row["metrics"]["mean_exposure_pct"]) > 1e-7
        ):
            raise ValueError("exposure mismatch")
        return row, samples[0]

    def replay(*args):
        if args[6] != "bear_hold" or not args[8]:
            return original(*args)
        row, base_use = measure(args)
        stats = Counter()

        def target(day, book, weights):
            selected = reviews[args[11]](day, book, weights)
            revised = full_target(selected)
            stats["reviews"] += 1
            stats["changed"] += int(revised != selected)
            stats["sparse"] += int(len(selected) < 10)
            return revised

        trial, trial_use = measure((*args[:11], target, args[12]))
        if trial["status"] != "VERIFIED" or stats["reviews"] != len(args[1][-1]):
            raise ValueError("incomplete simulation")
        results.append(
            dict(
                extra=args[7],
                counts=stats,
                trial=trial,
                baseline_use=base_use,
                trial_use=trial_use,
                **compare_metrics(row["metrics"], trial["metrics"]),
            )
        )
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(study, "replay", replay),
        patch.object(study, "retention_review", capture),
    ):
        study.main(repo)
        if json.loads(study.OUTPUT.read_bytes()) != reference or [
            r["extra"] for r in results
        ] != [0, 25]:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": audit.REFERENCE,
                "runner": audit.checksum(Path(__file__)),
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--original-repo", type=Path, required=True)
    main(p.parse_args().original_repo)
