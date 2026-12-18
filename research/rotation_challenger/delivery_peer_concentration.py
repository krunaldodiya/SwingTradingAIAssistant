"""Attribute close-to-open and post-fill losses by concurrent sleeve count."""

import argparse
import json
from collections import Counter, defaultdict
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_peer_attribution as base
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_concentration_v1.json")
GROUPS = ("single", "two", "three", "four")


def classify(rows, spot):
    result = Counter()
    for s, values in rows.items():
        group = GROUPS[len(values) - 1]
        result[spot + "_" + group] += fsum(v for _, v in values)
        result[spot + "_value_" + group] += fsum(c for c, _ in values)
    return result


def exposure(traces):
    opening = defaultdict(list)
    overnight = defaultdict(list)
    result = Counter()
    for carried, trades, marks, raw, day in traces:
        units = Counter()
        for s, (old, q, value) in carried.items():
            p = base.timing.opening(raw, s, day) if old == s else None
            if p is None:
                result["unresolved"] += q * marks[s] - value
                result["unresolved_value"] += value
            else:
                overnight[s].append((value, p * q - value))
                units[s] = q
        for _, _, s, side, q, _, fee, _ in trades:
            result["fees"] -= fee
            units[s] += q if side == "BUY" else -q
        for s, q in units.items():
            if q < 0:
                raise ValueError("negative quantity")
            if q:
                p = base.timing.opening(raw, s, day)
                opening[s].append((p * q, q * (marks[s] - p)))
    result.update(classify(overnight, "night"))
    result.update(classify(opening, "day"))
    return result


def summarize(days, curve, rows, start, end):
    part = rows[start:end]
    result = {
        "first": str(days[start]),
        "last": str(days[end - 1]),
        "sessions": len(part),
    }
    net = 100 * (curve[end] / curve[start] - 1)
    result["net_pp"] = net
    components = []
    for key in ("fees", "unresolved"):
        result[key] = 100 * fsum(r[key] for r in part) / curve[start]
        components.append(result[key])
    for spot in ("night", "day"):
        groups = {}
        for group in GROUPS:
            value = fsum(r[spot + "_value_" + group] for r in part)
            pnl = fsum(r[spot + "_" + group] for r in part)
            pp = 100 * pnl / curve[start]
            groups[group] = {
                "pp": pp,
                "capital_days": value,
                "bps_per_rupee_session": 10000 * pnl / value if value else None,
            }
            components.append(pp)
        result[spot] = groups
    if abs(fsum(components) - net) > 1e-6:
        raise ValueError("window mismatch")
    return result


def capture(reports):
    original = base.measure
    native = base.partition

    def measure(panel, curve, fills, inputs, changes):
        rows = []
        traces = []

        def partition(carried, trades, marks, raw, day, tags):
            if day != panel[-1][len(rows)]:
                raise ValueError("wrong review day")
            traces.append((carried, trades, marks, raw, day))
            if len(traces) == 4:
                rows.append(exposure(traces))
                traces.clear()
            return native(carried, trades, marks, raw, day, tags)

        with patch.object(base, "partition", partition):
            result = original(panel, curve, fills, inputs, changes)
        if traces or len(rows) != len(curve) - 1:
            raise ValueError("missing sleeve")
        verify(rows, curve)
        spans = [
            (0, len(rows)),
            *((a, b) for a, b, *_ in base.timing.top_episodes(curve)),
        ]
        reports.append([summarize(panel[-1], curve, rows, a, b) for a, b in spans])
        return result

    return measure


def verify(rows, curve):
    for i, r in enumerate(rows):
        pnl = (
            r["fees"]
            + r["unresolved"]
            + fsum(r[spot + "_" + g] for spot in ("night", "day") for g in GROUPS)
        )
        if abs(pnl - (curve[i + 1] - curve[i])) > 0.01:
            raise ValueError("daily mismatch")


def main(original):
    reference = json.loads(base.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(base.__file__)) != reference["runner"]:
        raise ValueError("existing report or source mismatch")
    reports = []
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "audit.json"),
        patch.object(base, "measure", capture(reports)),
    ):
        base.main(original)
        if json.loads(base.OUTPUT.read_bytes()) != reference or len(reports) != 4:
            raise ValueError("changed accounts")
    pairs = [
        {"extra": r["extra"], "control": reports[2 * i], "trial": reports[2 * i + 1]}
        for i, r in enumerate(reference["pairs"])
    ]
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(base.OUTPUT),
                "pairs": pairs,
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
