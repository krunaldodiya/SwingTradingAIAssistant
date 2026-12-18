"""Paired block uncertainty and annual sensitivity of the rally peer experiment."""

import argparse
import json
from collections import Counter
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bear_reliability as reliability
import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_reliability_v1.json")


def sensitivity(days, curves, accounts, regimes):
    if list(days) != sorted(set(days)) or set(curves) != {
        (cost, arm) for cost in (0, 25) for arm in ("native", "peer")
    }:
        raise ValueError("incomplete comparison")
    complete = sorted({d.year for d in days if d.year < 2026})
    if complete != list(range(2015, 2026)):
        raise ValueError("incomplete year grid")
    annual = {}
    for key, curve in curves.items():
        reliability.verify_curve(curve, accounts[key], len(days))
        annual[key] = {}
        for year in complete:
            indexes = [i for i, d in enumerate(days) if d.year == year]
            value = 100 * (curve[indexes[-1] + 1] / curve[indexes[0]] - 1)
            if (
                abs(value - accounts[key]["metrics"]["annual_return_pct"][str(year)])
                > 1e-6
            ):
                raise ValueError("annual mismatch")
            annual[key][year] = value
    periods = {}
    for label, start, stop in (
        ("full", 2015, 2026),
        ("complete", 2015, 2025),
        ("benchmark", 2016, 2025),
    ):
        indexes = [i for i, d in enumerate(days) if start <= d.year <= stop]
        a, b = indexes[0], indexes[-1]
        paths = {key: v[a : b + 2] for key, v in curves.items()}
        labels = [regimes[days[i - 1]][0] if i else "initial" for i in indexes]
        periods[label] = {
            "first": str(days[a]),
            "last": str(days[b]),
            "sessions": len(indexes),
            "episodes": dict(Counter(k for k, _ in groupby(labels))),
            "intervals": peer.study.research.paired_retry_block_intervals(
                paths, (days[b] - days[a]).days + 1
            ),
        }
    return {
        "annual": {
            str(c): reliability.compare_years(annual[c, "native"], annual[c, "peer"])
            for c in (0, 25)
        },
        "periods": periods,
    }


def main(original):
    source = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != source["runner"]:
        raise ValueError("changed source or existing output")
    controls = json.loads(peer.study.OUTPUT.read_bytes())["results"]
    accounts = {
        (r["extra_round_trip_bps"], "native"): r
        for r in controls
        if r["cohort"] == "bear_hold" and r["cap_fraction"]
    }
    accounts.update(
        {
            (r["account"]["extra_round_trip_bps"], "peer"): r["account"]
            for r in source["trials"]
        }
    )
    keys = {r["nav_sha256"]: k for k, r in accounts.items()}
    curves = {}
    days = []
    regimes = {}
    prior = peer.study.capacity.audit_run
    original_review = peer.conditional

    def factory(review, rankings, indexes, labels, *args):
        regimes.update(labels)
        return original_review(review, rankings, indexes, labels, *args)

    def capture(engine, panel, curve, *args):
        result = prior(engine, panel, curve, *args)
        if not days:
            days.extend(panel[-1])
        if days != list(panel[-1]):
            raise ValueError("calendar mismatch")
        if result["nav_sha256"] in keys:
            key = keys.pop(result["nav_sha256"])
            peer.study.match_account(result, accounts[key])
            curves[key] = list(curve)
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(peer, "conditional", factory),
        patch.object(peer.study.capacity, "audit_run", capture),
    ):
        peer.main(original)
        if keys or json.loads(peer.OUTPUT.read_bytes()) != source:
            raise ValueError("replay mismatch")
    result = sensitivity(days, curves, accounts, regimes)
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(peer.OUTPUT),
                "runner": checksum(Path(__file__)),
                **result,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
