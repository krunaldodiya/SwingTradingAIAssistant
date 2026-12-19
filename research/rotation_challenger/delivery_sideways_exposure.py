"""Test a selective target change in a separate matched historical account."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_exposure_volatility as vol
import delivery_exposure_windows as windows
import delivery_full_target as base
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_sideways_exposure_v1.json")
INVENTORY = "5eb6bce8ae98b6ab88c3dda25bfd367e344be8fef80f987f115f37766d2cf07f"
MODEL = "2601f458e5085ec2311caeaf28ad20effc445c8b097223b4cdfee189397902aa"
DRIVER = "cb24c99c5fba1dfb4b6ba98dffa352f77759b2287d8827a603c15017cc63d8f8"


def eligibility(account):
    daily = account["daily"]
    states = vol.classifications(daily, account["capital"])
    return {
        row[0]: state == "elevated" and row[4] == "sideways"
        for row, state in zip(daily, states, strict=True)
    }


def load_flags():
    source = vol.runs
    path = source.source.PRIVATE / "accounts.json"
    if (
        checksum(source.OUTPUT) != INVENTORY
        or checksum(path) != json.loads(source.OUTPUT.read_bytes())["private_sha256"]
    ):
        raise ValueError("shadow source changed")
    flags = {}
    reference = json.loads(windows.CONTROL.read_bytes())["results"]
    for account in json.loads(path.read_bytes())["records"]:
        if account["label"] != "daily":
            continue
        extra = account["extra"]
        (ref,) = [
            r
            for r in reference
            if r["cohort"] == "bear_hold"
            and r["cap_fraction"]
            and r["extra_round_trip_bps"] == extra
        ]
        curve = [account["capital"], *(row[1] for row in account["daily"])]
        if extra in flags or source.paper_digest(curve) != ref["nav_sha256"]:
            raise ValueError("shadow balances changed")
        flags[extra] = eligibility(account)
    if set(flags) != {0, 25}:
        raise ValueError("missing reference")
    return flags


def selective(weights, eligible, stats, full):
    stats["reviews"] += 1
    if not eligible:
        return weights
    stats["eligible"] += 1
    if set(weights.values()) - {0.05, 0.1}:
        raise ValueError("unexpected sideways sizing")
    result = full(weights)
    stats["changed"] += int(weights != result)
    return result


def main(repo):
    if (
        OUTPUT.exists()
        or checksum(Path(vol.__file__)) != MODEL
        or checksum(Path(base.__file__)) != DRIVER
    ):
        raise ValueError("existing output or changed dependency")
    flags = load_flags()
    original = base.study.replay
    full = base.full_target
    counts = {k: Counter() for k in flags}

    def replay(*args):
        extra = args[7]
        if args[6] != "bear_hold" or not args[8]:
            return original(*args)
        if [str(d) for d in args[1][-1]] != list(flags[extra]):
            raise ValueError("unaligned shadow dates")

        def review(day, book, weights):
            def resize(selected):
                return selective(selected, flags[extra][str(day)], counts[extra], full)

            with patch.object(base, "full_target", resize):
                return args[11](day, book, weights)

        return original(*args[:11], review, args[12])

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(base, "OUTPUT", Path(folder) / "trial.json"),
        patch.object(base.study, "replay", replay),
    ):
        base.main(repo)
        doc = json.loads(base.OUTPUT.read_bytes())
        doc["windows"] = windows.paired()
    for arm in doc["results"]:
        k = arm["extra"]
        stats = counts[k]
        if (
            stats["reviews"] != len(flags[k])
            or stats["eligible"] != sum(flags[k].values())
            or stats["changed"] != arm["counts"]["changed"]
        ):
            raise ValueError("review mismatch")
        arm["counts"]["eligible"] = stats["eligible"]
    doc.update(
        inventory=INVENTORY,
        model=MODEL,
        sizing=checksum(Path(__file__)),
        periods=checksum(Path(windows.__file__)),
    )
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
