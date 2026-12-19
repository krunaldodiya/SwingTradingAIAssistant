"""Trace the first selective fill and issuer-level losses after closing a trade."""

import json
from collections import Counter, defaultdict
from math import fsum, isclose
from pathlib import Path

import delivery_carried_quotes as source
import delivery_sideways_exposure as trial
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_reentry_losses_v1.json")
START = source.patterns.START


def boundary(a, b, states, flags):
    days = [r["date"] for r in a]
    if days != list(flags) or days != [r["date"] for r in b] or len(states) != len(a):
        raise ValueError("date drift")
    warm = next(i for i, v in enumerate(states) if v is not None)
    eligible = next((i for i, d in enumerate(days) if flags[d]), len(days))
    i = next(j for j, d in enumerate(days) if a[j]["orders"] != b[j]["orders"])
    if not warm <= eligible < i or not flags[days[i - 1]] or a[:i] != b[:i]:
        raise ValueError("unexplained first difference")
    return {
        "first_ready": days[warm],
        "first_eligible": days[eligible],
        "preceding_close": days[i - 1],
        "first_fill": days[i],
        "identical_sessions": i,
        "daily_orders": len(a[i]["orders"]),
        "trial_orders": len(b[i]["orders"]),
    }


def group(last, i):
    if last is None:
        return "first"
    j, pnl = last
    return ("recent" if i - j <= 20 else "older") + ("_loss" if pnl < 0 else "_other")


def marks(row):
    values, flow = Counter(), Counter()
    for _, _, issuer, q, p in row["book"]:
        if not issuer or q <= 0 or p <= 0:
            raise ValueError("invalid mark")
        values[issuer] += p * q
    for _, _, issuer, q, p, f in row["orders"]:
        if not issuer or not q or p <= 0 or f < 0:
            raise ValueError("invalid order")
        flow[issuer] -= p * q + f
    return values, flow


def history(rows, initial):
    previous = Counter()
    active, closed = {}, {}
    output, trips = [], []
    nav = initial
    for i, row in enumerate(rows):
        values, flow = marks(row)
        profit, capital = Counter(), Counter()
        companies = defaultdict(dict)
        for s in sorted(previous.keys() | values.keys() | flow.keys()):
            if s not in previous:
                if s not in values or flow[s] >= 0:
                    raise ValueError("unbound acquisition")
                active[s] = (i, group(closed.get(s), i), 0, 0)
            j, label, total, exposure = active[s]
            delta = values[s] - previous[s] + flow[s]
            companies[label][s] = delta
            profit[label] += delta
            capital[label] += values[s]
            total += delta
            if s in values:
                active[s] = (j, label, total, exposure + values[s])
            else:
                if flow[s] == 0:
                    raise ValueError("missing exit")
                del active[s]
                closed[s] = (i, total)
                trips.append((j, i, label, total, exposure))
        if not isclose(
            nav + fsum(profit.values()), row["nav"], abs_tol=0.005, rel_tol=0
        ):
            raise ValueError("daily balance mismatch")
        output.append({k: (v, capital[k], companies[k]) for k, v in profit.items()})
        nav = row["nav"]
        previous = values
    return output, trips


def window(rows, daily, trips, start, end):
    first = rows[start - 1]["nav"] if start else START
    gains, capital = Counter(), Counter()
    companies = defaultdict(Counter)
    for record in daily[start : end + 1]:
        for label, (v, b, by_name) in record.items():
            companies[label].update(by_name)
            gains[label] += v
            capital[label] += b
    if not isclose(
        first + fsum(gains.values()), rows[end]["nav"], abs_tol=0.005, rel_tol=0
    ):
        raise ValueError("window mismatch")
    outcomes = defaultdict(list)
    for i, j, k, v, _ in trips:
        if start <= i <= j <= end:
            outcomes[k].append(v)
    result = {}
    for k, v in gains.items():
        values = outcomes[k]
        if not isclose(fsum(companies[k].values()), v, rel_tol=0, abs_tol=0.005):
            raise ValueError("issuer attribution mismatch")
        positive = sorted((x for x in companies[k].values() if x > 0), reverse=True)
        result[k] = {
            "contribution_pp": 100 * v / first,
            "issuers": len(companies[k]),
            "ex_top3_pp": 100 * (v - fsum(positive[:3])) / first,
            "ex_top3_bp_per_session": 10000 * (v - fsum(positive[:3])) / capital[k]
            if capital[k]
            else None,
            "exposure_share_pct": 100 * capital[k] / sum(capital.values()),
            "bp_per_session": 10000 * v / capital[k] if capital[k] else None,
            "completed": len(values),
            "wins": sum(x > 0 for x in values),
            "win_pct": 100 * sum(x > 0 for x in values) / len(values)
            if values
            else None,
            "closed_net": fsum(values),
        }
    return {
        "from": rows[start]["date"],
        "through": rows[end]["date"],
        "sessions": end - start + 1,
        "return_pct": 100 * (rows[end]["nav"] / first - 1),
        "groups": result,
    }


def analyze(rows):
    daily, trips = history(rows, START)
    days = [r["date"] for r in rows]
    nav = [r["nav"] for r in rows]
    _, episodes = source.patterns.gap.recovery.drawdowns(nav)
    top = sorted(episodes, key=lambda t: nav[t[1]] / nav[t[0]])[:3]
    windows = {days[i]: window(rows, daily, trips, i + 1, j) for i, j, _ in top}
    for lo, hi in [
        (2015, 2026),
        (2016, 2025),
        (2016, 2020),
        (2021, 2025),
        (2022, 2025),
    ]:
        i = next(i for i, d in enumerate(days) if d >= str(lo))
        j = max(i for i, d in enumerate(days) if d[:4] <= str(hi))
        windows[f"{lo}-{hi}"] = window(rows, daily, trips, i, j)
    return windows


def calculate():
    if source.patterns.calculate() != json.loads(source.patterns.OUTPUT.read_bytes()):
        raise ValueError("different control")
    accounts = source.accounts()
    flags = trial.load_flags()
    controls = json.loads(
        (trial.vol.runs.source.PRIVATE / "accounts.json").read_bytes()
    )["records"]
    timing = {}
    results = {k: analyze(rows) for k, rows in accounts.items()}
    for extra, f in flags.items():
        (ref,) = [a for a in controls if a["label"] == "daily" and a["extra"] == extra]
        states = trial.vol.classifications(ref["daily"], ref["capital"])
        daily, selective = f"daily_{extra}", f"selective_{extra}"
        rows = accounts[daily]
        t = boundary(rows, accounts[selective], states, f)
        episode = results[daily]["2015-08-19"]
        if (
            episode != results[selective]["2015-08-19"]
            or episode["through"] >= t["first_eligible"]
        ):
            raise ValueError("different common decline")
        anchors = {r["date"]: r["nav"] for r in rows}
        peak = anchors["2015-08-19"]
        t["from_peak_pct"] = {
            name: 100 * (anchors[t[name]] / peak - 1)
            for name in ("first_ready", "first_eligible", "preceding_close")
        }
        timing[str(extra)] = t
    return {
        "runner": checksum(Path(__file__)),
        "source": source.SOURCE,
        "timing": timing,
        "accounts": results,
    }


if __name__ == "__main__":
    evidence = calculate()
    with OUTPUT.open("x") as file:
        json.dump(evidence, file, allow_nan=False, indent=2)
        file.write("\n")
