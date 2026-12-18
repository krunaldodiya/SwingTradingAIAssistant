"""Reconcile every marked NAV change with opening inventory, trades and closing marks."""

import argparse
import json
from collections import Counter, defaultdict
from math import fsum, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_accounting import price_book
from delivery_capacity_drawdowns import top_episodes
from delivery_cash_sources import REFERENCE
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_loss_timing_v1.json")
FIELDS = ("overnight", "held_intraday", "buy_intraday", "unresolved", "fees")


def opening(raw, symbol, d):
    i = raw[symbol].date_to_idx.get(d)
    if i is None:
        return None
    bar = raw[symbol].bars[i]
    return bar.open if bar.volume > 0 and isfinite(bar.open) and bar.open > 0 else None


def transition(book, prices, actions, moves):
    carried = {}
    for s, qty in book.items():
        name = moves.get(s, s)
        if name in carried:
            raise ValueError("overlapping identifiers")
        carried[name] = (s, qty * actions.get(s, 1), qty * prices[s])
    return carried


def session(d, raw, carried, fills, gaps, verified):
    booked = Counter()
    buys = Counter()
    for day, phase, s, side, q, p, fee, _ in fills:
        if (
            day != d
            or phase != "OPEN"
            or side not in {"BUY", "SELL"}
            or q <= 0
            or p != opening(raw, s, d)
        ):
            raise ValueError("unsupported or mismatched trade")
        booked["fees"] -= fee
        if side == "BUY":
            buys[s] += q
        else:
            if s not in carried or carried[s][0] != s:
                raise ValueError("sale without prior inventory")
            booked[("sold", s)] += q
    marks = price_book(
        dict.fromkeys(carried.keys() | buys.keys(), 1), raw, d, gaps, verified
    )
    remaining = Counter(buys)
    for s, (old, q, value) in carried.items():
        sold = booked[("sold", s)]
        if sold > q + 1e-6:
            raise ValueError("oversold")
        left = max(0, q - sold)
        remaining[s] += left
        op = opening(raw, s, d) if old == s else None
        if op is None:
            booked["unresolved"] += q * marks[s] - value
            booked["missing"] += 1
        else:
            booked["overnight"] += q * op - value
            booked["held_intraday"] += left * (marks[s] - op)
    for s, q in buys.items():
        booked["buy_intraday"] += q * (marks[s] - opening(raw, s, d))
    return (
        {s: q for s, q in remaining.items() if q > 1e-7},
        marks,
        {k: booked[k] for k in (*FIELDS, "missing")},
    )


def summarize(days, curve, tri, rows, start, end):
    if not 0 <= start < end <= len(days):
        raise ValueError("bad range")
    subset = rows[start:end]
    pp = {k: 100 * fsum(r[k] for r in subset) / curve[start] for k in FIELDS}
    change = 100 * (curve[end] / curve[start] - 1)
    if abs(fsum(pp.values()) - change) > 1e-5:
        raise ValueError("period drift")
    return {
        "from_close": str(days[start - 1]) if start else None,
        "through": str(days[end - 1]),
        "sessions": end - start,
        "missing_days": sum(bool(r["missing"]) for r in subset),
        "contributions_pp": pp,
        "net_pct": change,
        "index_tri_pct": 100 * (tri[end - 1] / tri[start - 1] - 1) if start else None,
    }


def measure(panel, curve, fills, inputs, fees):
    raw, days = panel[0], panel[-1]
    actions, _, moves, _, verified, gaps = inputs
    tri = study.research.official_nifty500_total_return(
        days, OUTPUT.parent / "official_nifty500_tri.json", allowed_extra=set()
    )
    history = defaultdict(list)
    for fill in fills:
        history[fill[0]].append(fill)
    book, prices = {}, {}
    rows = []
    for i, d in enumerate(days):
        carried = transition(book, prices, actions.get(d, {}), moves.get(d, {}))
        book, prices, row = session(d, raw, carried, history.pop(d, []), gaps, verified)
        if abs(fsum(row[k] for k in FIELDS) - (curve[i + 1] - curve[i])) > 0.01:
            raise ValueError(f"NAV mismatch on {d}")
        rows.append(row)
    if history or abs(fsum(r["fees"] for r in rows) + fees) > 0.01:
        raise ValueError("trade ledger mismatch")
    ends = {d.year: i + 1 for i, d in enumerate(days)}

    def report(start, end):
        return summarize(days, curve, tri, rows, start, end)

    return {
        "full": report(0, len(days)),
        "early": report(ends[2015], ends[2020]),
        "late": report(ends[2020], ends[2025]),
        "drawdowns": [report(a, b) for a, b, *_ in top_episodes(curve)],
        "annual": {str(y): report(ends.get(y - 1, 0), i) for y, i in ends.items()},
    }


def main(original):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("changed reference or output exists")
    ref = json.loads(study.OUTPUT.read_bytes())
    expected = {
        (a["nav_sha256"], a["fills_sha256"]): a
        for a in ref["results"]
        if a["cap_fraction"]
    }
    prior = study.capacity.audit_run
    results = []

    def audit(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = prior(engine, panel, curve, fills, account, terminal, budget, inputs)
        if budget is not None:
            a = expected.pop((row["nav_sha256"], row["fills_sha256"]))
            result = measure(panel, curve, fills, inputs, a["metrics"]["fees_inr"])
            if abs(result["drawdowns"][0]["net_pct"] - a["metrics"]["dd"]) > 1e-6:
                raise ValueError("drawdown mismatch")
            results.append(
                {"cohort": a["cohort"], "extra": a["extra_round_trip_bps"], **result}
            )
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(study.capacity, "audit_run", audit),
    ):
        study.main(original)
        if expected or json.loads(study.OUTPUT.read_bytes()) != ref:
            raise ValueError("changed controls")
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "source": REFERENCE,
                "runner": checksum(Path(__file__)),
                "accounts": results,
            },
            handle,
            indent=2,
            allow_nan=False,
        )
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
