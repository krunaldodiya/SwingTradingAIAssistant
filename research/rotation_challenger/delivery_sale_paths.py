"""Private equal-horizon quotes for actual Rank-First Daily fills."""

import argparse
import json
from collections import Counter
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sideways_gap as gap
import delivery_split_controls as split
import delivery_streak_replay as storage
from delivery_funding_outcomes import excluded
from delivery_peer_switch import quote
from delivery_reference_capacity import PARTICIPATION
from delivery_reference_diagnostic import checksum

PRIVATE = storage.PRIVATE.parent / "daily-sale-paths-v1"
SOURCE = "c431689d6bac2cfe31a7ee4616aecc38ecb06057d20719fbc2a96695474300a1"


def books():
    path = gap.source.PRIVATE / "accounts.json"
    if (
        checksum(gap.OUTPUT) != SOURCE
        or checksum(path) != json.loads(gap.OUTPUT.read_bytes())["private"]
    ):
        raise ValueError("changed books")
    records = json.loads(path.read_bytes())["records"]
    selected = [r for r in records if r["label"] == "daily"]
    if sorted(r["extra"] for r in selected) != [0, 25]:
        raise ValueError("incomplete controls")
    return selected


def measure(name, price, qty, span, raw, inputs, volume):
    if len(span) != 21:
        return "incomplete", None
    start = quote(raw[name], span[0], "open")
    if not start or not isclose(start, price, rel_tol=0, abs_tol=1e-6):
        raise ValueError("opening price mismatch")
    if excluded(name, span, inputs):
        return "event", None
    end = quote(raw[name], span[-1], "open")
    if not end:
        return "missing", None
    if qty * end > PARTICIPATION * volume(name, span[-1]):
        return "capacity", None
    return "measured", end


def capture(engine, panel, features, *inputs, fee_context, **options):
    cases = json.loads(split.AUDIT.read_bytes())["cases"]
    adjusted, _, _ = split.adjust(panel, inputs, fee_context["security_ids"], cases)
    volume = split.study.precommitted.prior_traded_value(panel[0], features[1][0])
    days = panel[-1]
    results = {}
    for account in books():
        rows = []
        for i, (day, row) in enumerate(zip(days, account["rows"], strict=True)):
            if str(day) != row["date"]:
                raise ValueError("misaligned session")
            total = Counter()
            for _, s, _, q, *_ in row["orders"]:
                total[s] += abs(q)
            rows.append(
                [
                    measure(
                        s, p, total[s], days[i : i + 21], panel[0], adjusted, volume
                    )
                    for _, s, _, _, p, _ in row["orders"]
                ]
            )
        results[str(account["extra"])] = rows
    with (
        patch.object(storage, "PRIVATE", PRIVATE),
        patch.object(storage, "SOURCE", SOURCE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(results)
    print("Verified both historical fill panels", flush=True)


def main(repo):
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(split.study, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(split.study, "compare", capture),
    ):
        split.study.main(repo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
