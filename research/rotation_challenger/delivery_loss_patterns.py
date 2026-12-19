"""Entry-time warning signs and monthly losses in reconciled continuous accounts."""

import json
from collections import defaultdict
from math import fsum, isfinite
from pathlib import Path
from statistics import fmean

import delivery_loss_runs as runs
import delivery_restart_gap as gap
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_loss_patterns_v1.json")
FLAGS = ("bear", "sideways", "rally", "down3", "down20", "prior_negative_month")
START = gap.years.START


def signals(rows, labels):
    history = []
    result = {}
    last = ""
    streak = 0
    month_start = START
    previous_loss = False
    for row in rows:
        day, nav = row["date"], row["nav"]
        if (
            day <= last
            or not isfinite(nav)
            or nav <= 0
            or labels.get(day) not in FLAGS[:3]
        ):
            raise ValueError("invalid daily record")
        if last:
            if last[:7] != day[:7]:
                previous_loss = history[-1] < month_start
                month_start = history[-1]
            flags = {labels[last]}
            if previous_loss:
                flags.add("prior_negative_month")
            if streak >= 3:
                flags.add("down3")
            if len(history) >= 21 and history[-1] < history[-21]:
                flags.add("down20")
            result[day] = flags
        streak = streak + 1 if history and nav < history[-1] else 0
        history.append(nav)
        last = day
    return result


def months(rows, trips):
    ends = {r["date"][:7]: r["nav"] for r in rows}
    days = {r["date"] for r in rows}
    closed = defaultdict(list)
    for t in trips:
        if (
            not t["entry"] <= t["exit"]
            or {t["entry"], t["exit"]} - days
            or not isfinite(t["net_pnl"])
        ):
            raise ValueError("invalid trade")
        closed[t["exit"][:7]].append(t["net_pnl"])
    out = []
    prev, streak = START, 0
    for m, end in ends.items():
        profit = end - prev
        streak = streak + 1 if profit < 0 else 0
        values = closed[m]
        out.append(
            {
                "month": m,
                "net_pct": 100 * profit / prev,
                "loss_run": streak,
                "closed": len(values),
                "losses": sum(v < 0 for v in values),
                "wins": sum(v > 0 for v in values),
                "closed_inr": fsum(values),
                "residual_inr": profit - fsum(values),
                "partial": m == "2026-12",
            }
        )
        prev = end
    return out


def stats(values):
    return {
        "n": len(values),
        "wins": sum(x > 0 for x in values),
        "losses": sum(x < 0 for x in values),
        "gross_wins_pp": fsum(x for x in values if x > 0),
        "gross_losses_pp": fsum(x for x in values if x < 0),
        "mean_bp": fmean(values) * 100 if values else None,
    }


def compare(trades, flag):
    buckets = defaultdict(lambda: ([], []))
    groups = ([], [])
    for m, flags, pnl in trades:
        i = int(flag in flags)
        buckets[m][i].append(pnl)
        groups[i].append(pnl)
    pairs = [(a, b) for a, b in buckets.values() if a and b]
    gaps = [fmean(b) - fmean(a) for a, b in pairs]
    win = [100 * (fmean(x > 0 for x in b) - fmean(x > 0 for x in a)) for a, b in pairs]
    return {
        "flagged": stats(groups[1]),
        "others": stats(groups[0]),
        "matched_months": len(pairs),
        "matched_gap_pp": fmean(gaps) if gaps else None,
        "worse_months": sum(x < 0 for x in gaps),
        "win_gap_pp": fmean(win) if win else None,
    }


def reconcile(row, total, cash):
    marks = {(a, s): (q, p) for a, s, _, q, p in row["book"]}
    if marks.keys() != total.keys() or any(
        abs(total[k] - q) > 1e-7 for k, (q, _) in marks.items()
    ):
        raise ValueError("different holding")
    prior_value = fsum(q * p for q, p in marks.values())
    if abs(cash + prior_value - row["nav"]) > 0.01:
        raise ValueError("different balance")
    return marks, prior_value


def transfer(row, total, old):
    for src, dst in row["transfers"].items():
        for key in list(total):
            if key[1] == src:
                total[key[0], dst] += total.pop(key)
                old[key[0], dst] += old.pop(key, 0)


def carried(rows):
    """Mark opening lots separately, prorating sales within each allocation."""
    out = {}
    total, old = defaultdict(float), defaultdict(float)
    cash, prior_value = START, 0
    month = None
    for row in rows:
        if month != row["date"][:7]:
            month = row["date"][:7]
            old = total.copy()
            proceeds = -prior_value
        for key in list(total):
            factor = row["actions"].get(key[1], 1)
            total[key] *= factor
            old[key] *= factor
        for part, symbol, _, q, price, fee in row["orders"]:
            key = part, symbol
            if q < 0:
                if total[key] <= 0 or total[key] + q < -1e-7:
                    raise ValueError("oversale")
                ratio = old[key] / total[key]
                proceeds += ratio * (-q * price - fee)
                old[key] += ratio * q
            total[key] += q
            cash -= q * price + fee
            if abs(total[key]) < 1e-7:
                del total[key]
                old.pop(key, None)
        transfer(row, total, old)
        marks, prior_value = reconcile(row, total, cash)
        out[month] = proceeds + fsum(old[k] * p for k, (_, p) in marks.items())
    return out


def analyze(rows, ref, labels):
    trips = gap.ledger(rows, ref)
    if [r["date"] for r in rows] != list(labels):
        raise ValueError("different calendar")
    flags = signals(rows, labels)
    nav = {
        r["date"]: prev
        for r, prev in zip(rows, [START] + [s["nav"] for s in rows[:-1]], strict=True)
    }
    monthly = months(rows, trips)
    if len(monthly) != 144 or not monthly[-1]["partial"]:
        raise ValueError("incomplete history")
    trades = [
        (t["entry"][:7], flags[t["entry"]], 100 * t["net_pnl"] / nav[t["entry"]])
        for t in trips
    ]
    periods = {}
    for a, b in [(2015, 2026), (2016, 2020), (2021, 2025), (2016, 2025)]:
        cohort = [
            v
            for t, v in zip(trips, trades, strict=True)
            if str(a) <= t["entry"][:4] and t["exit"][:4] <= str(b)
        ]
        periods[f"{a}-{b}"] = {f: compare(cohort, f) for f in FLAGS}
    opening = carried(rows)
    start = START
    ends = {r["date"][:7]: r["nav"] for r in rows}
    first = {r["date"][:7]: r["date"] for r in reversed(rows)}
    for m in monthly:
        m["prior_flags"] = sorted(flags.get(first[m["month"]], set()))
        m["carried_pp"] = 100 * opening[m["month"]] / start
        m["carried_inr"] = opening[m["month"]]
        m["bought_inr"] = ends[m["month"]] - start - m["carried_inr"]
        start = ends[m["month"]]
        subset = [v for v in trades if v[0] == m["month"]]
        m["entry_count"] = len(subset)
        m["entry_losses"] = sum(v < 0 for _, _, v in subset)
        m["flags"] = {
            f: [
                sum(f in s and v < 0 for _, s, v in subset),
                sum(f in s and v > 0 for _, s, v in subset),
            ]
            for f in FLAGS
        }
    return {
        "months": monthly,
        "periods": periods,
        "open_excluded": ref["metrics"]["open_instruments"],
    }


def calculate():
    market = runs.source.PRIVATE / "accounts.json"
    private = gap.recovery.history.PRIVATE / "accounts.json"
    controls, reference = gap.years.framework.split.OUTPUT, gap.years.selective.OUTPUT
    trial = json.loads(gap.years.OUTPUT.read_bytes())
    if (
        checksum(market) != json.loads(runs.OUTPUT.read_bytes())["private_sha256"]
        or checksum(private) != json.loads(gap.recovery.OUTPUT.read_bytes())["private"]
        or trial["control"] != checksum(controls)
        or trial["selective"] != checksum(reference)
    ):
        raise ValueError("changed input")
    regimes = [
        {d: label for d, _, _, _, label in a["daily"]}
        for a in json.loads(market.read_bytes())["records"]
    ]
    if len(regimes) != 4 or any(x != regimes[0] for x in regimes):
        raise ValueError("inconsistent labels")
    base = {
        r["account"]["extra_round_trip_bps"]: r["account"]
        for r in json.loads(controls.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
    }
    sized = {
        r["extra"]: r["trial"] for r in json.loads(reference.read_bytes())["results"]
    }
    out = {}
    for p, items, refs in (
        ("daily", gap.recovery.audit.sales.paths.books(), base),
        ("selective", json.loads(private.read_bytes())["records"], sized),
    ):
        if sorted(r["extra"] for r in items) != [0, 25]:
            raise ValueError("missing scenario")
        for r in items:
            out[f"{p}_{r['extra']}"] = analyze(r["rows"], refs[r["extra"]], regimes[0])
    return {
        "runner": checksum(Path(__file__)),
        "sources": [
            checksum(x) for x in (runs.OUTPUT, gap.recovery.OUTPUT, controls, reference)
        ],
        "accounts": out,
    }


if __name__ == "__main__":
    result = calculate()
    with OUTPUT.open("x") as fh:
        json.dump(result, fh, allow_nan=False, separators=(",", ":"))
        fh.write("\n")
