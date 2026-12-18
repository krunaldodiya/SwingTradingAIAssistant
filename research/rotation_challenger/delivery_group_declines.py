"""Evaluate all industry policies on the union of their worst dated declines."""

import argparse
import json
from math import prod
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_group_cap as base
from delivery_capacity_drawdowns import top_episodes
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_group_declines_v1.json")


def interval(curve, a, b):
    if not 0 <= a < b < len(curve):
        raise ValueError("invalid window")
    relative = 100 * (curve[b] / curve[a] - 1)
    peak = curve[a]
    loss = 0
    for x in curve[a + 1 : b + 1]:
        peak = max(peak, x)
        loss = max(loss, 100 * (1 - x / peak))
    return {"return_pct": relative, "max_decline_pct": loss}


def periods(days, curve, annual):
    ends = {d.year: i for i, d in enumerate(days, 1)}
    for year, i in ends.items():
        v = 100 * (curve[i] / curve[ends.get(year - 1, 0)] - 1)
        if abs(v - annual[str(year)]) > 1e-6:
            raise ValueError("annual mismatch")
    out = {}
    for a, b in ((2016, 2020), (2021, 2025), (2016, 2025)):
        start, end = ends[a - 1], ends[b]
        growth = prod(1 + annual[str(y)] / 100 for y in range(a, b + 1))
        if abs(growth - curve[end] / curve[start]) > 1e-7:
            raise ValueError("compounding mismatch")
        out[str(a) + "-" + str(b)] = {
            **interval(curve, start, end),
            "cagr": 100 * (growth ** (1 / (b - a + 1)) - 1),
        }
    return out


def main(original, sync):
    ref = json.loads(base.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(base.__file__)) != ref["runner"]:
        raise ValueError("source or output changed")
    keys = {r["trial"]["nav_sha256"]: r for r in ref["rows"]}
    curves = {}
    calendar = []
    prior = sync.replay

    def capture(context, extra, observer):
        row = prior(context, extra, observer)
        digest = row["account"]["nav_sha256"]
        if digest in keys:
            days = list(context[1][-1])
            if calendar and calendar != days:
                raise ValueError("calendar mismatch")
            calendar[:] = days
            curves[digest] = list(row["curve"])
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(base, "OUTPUT", Path(tmp) / "groups.json"),
        patch.object(sync, "replay", capture),
    ):
        base.main(original, sync)
        if (
            json.loads(base.OUTPUT.read_bytes()) != ref
            or set(curves) != set(keys)
            or len(curves) != 6
        ):
            raise ValueError("accounts differ")
    windows = sorted(
        {(a, b) for curve in curves.values() for a, b, *_ in top_episodes(curve)}
    )
    reports = []
    for key, row in keys.items():
        curve = curves[key]
        annual = row["trial"]["metrics"]["annual_return_pct"]
        reports.append(
            {
                "mode": row["mode"],
                "extra": row["extra"],
                "periods": periods(calendar, curve, annual),
                "windows": [
                    {
                        "peak": str(calendar[a - 1]) if a else "initial",
                        "trough": str(calendar[b - 1]),
                        **interval(curve, a, b),
                    }
                    for a, b in windows
                ],
            }
        )
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(base.OUTPUT),
                "runner": checksum(Path(__file__)),
                "reports": reports,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo, sync)
