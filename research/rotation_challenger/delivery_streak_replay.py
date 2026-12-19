"""Private source for losing-run diagnostics. Reconstruct matched daily account histories."""

import argparse
import contextlib
import json
import os
from collections import Counter
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_full_target as full
from delivery_reference_diagnostic import checksum

PRIVATE = Path.home() / "SwingTradingAIAssistantData/reports/daily-loss-runs-v1"
SOURCE = "d9601e51e051eb2f7dc2d0c8b9512c5a8653b6b54e78f19725dad9f1c69352a6"


def reconstruct(engine, panel, curve, fills, inputs, metrics):
    actions, _, moves, _, _, gaps = inputs
    days = panel[-1]
    marks = {
        s: v.bars[v.date_to_idx[days[-1]]].close
        for s, v in panel[0].items()
        if days[-1] in v.date_to_idx
    }
    marks.update(gaps.get(days[-1], {}))
    converted = engine.terminal_unit_fills(fills, actions, moves)
    ledger = engine.round_trips.aggregate(converted, marks, 0, starting_equity=curve[0])
    trips = ledger["round_trips"]
    if (
        len(trips) != metrics["closed_round_trips"]
        or abs(
            sum(t["net_pnl"] > 0 for t in trips) * 100 / len(trips)
            - metrics["win_rate_pct"]
        )
        > 1e-7
        or abs(ledger["nav"] - curve[-1]) > 0.01
    ):
        raise ValueError("position mismatch")
    fees = Counter()
    flow = Counter()
    for day, _, _, side, q, p, fee, _ in fills:
        flow[day] += (1 if side == "SELL" else -1) * q * p - fee
        fees[day] += fee
    fixed, _ = engine.daily_switching_frozen_source()
    evidence = {d: label for d, label, *_ in fixed["decision_regime_evidence"]}
    cash = curve[0]
    rows = []
    for day, nav in zip(days, curve[1:], strict=True):
        cash += flow.pop(day, 0)
        if not -0.01 <= cash <= nav + 0.01 or nav <= 0:
            raise ValueError("invalid close")
        rows.append([str(day), nav, cash, fees[day], evidence[str(day)]])
    if flow or not isclose(
        sum(fees.values()), metrics["fees_inr"], abs_tol=0.01, rel_tol=0
    ):
        raise ValueError("cash-flow mismatch")
    return {
        "capital": curve[0],
        "daily": rows,
        "trips": trips,
        "open_count": len(ledger["open_positions"]),
    }


def main(repo):
    if checksum(full.OUTPUT) != SOURCE:
        raise ValueError("changed comparison")
    ref = json.loads(full.OUTPUT.read_bytes())
    original = json.loads(full.study.OUTPUT.read_bytes())
    keys = {
        r["nav_sha256"]: ("daily", r["extra_round_trip_bps"])
        for r in original["results"]
        if r["cap_fraction"] and r["cohort"] == "bear_hold"
    }
    keys.update(
        {r["trial"]["nav_sha256"]: ("full", r["extra"]) for r in ref["results"]}
    )
    records = []
    audit = full.study.capacity.audit_run

    def capture(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = audit(engine, panel, curve, fills, account, terminal, budget, inputs)
        if row["nav_sha256"] in keys:
            label, extra = keys.pop(row["nav_sha256"])
            records.append(
                {
                    "label": label,
                    "extra": extra,
                    "nav_sha256": row["nav_sha256"],
                    "fills_sha256": row["fills_sha256"],
                    **reconstruct(engine, panel, curve, fills, inputs, row["metrics"]),
                }
            )
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(full, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(full.study.capacity, "audit_run", capture),
    ):
        full.main(repo)
        if keys or len(records) != 4 or json.loads(full.OUTPUT.read_bytes()) != ref:
            raise ValueError("replay drift")
    save(records)
    print("Matched all 4 histories", flush=True)


def save(records):
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if (
        PRIVATE.is_symlink()
        or PRIVATE.stat().st_mode & 0o077
        or PRIVATE.stat().st_uid != os.getuid()
    ):
        raise ValueError("unsafe directory")
    data = json.dumps(
        {"source": SOURCE, "runner": checksum(Path(__file__)), "records": records},
        allow_nan=False,
        sort_keys=True,
    )
    path = PRIVATE / "accounts.json"
    if not path.exists():
        with TemporaryDirectory(dir=PRIVATE) as staging:
            temp = Path(staging) / "accounts.json"
            temp.touch(mode=0o600, exist_ok=False)
            temp.write_text(data)
            with contextlib.suppress(FileExistsError):
                os.link(temp, path)
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_mode & 0o077
        or path.read_text() != data
    ):
        raise ValueError("conflicting private history")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--original-repo", type=Path, required=True)
    main(p.parse_args().original_repo)
