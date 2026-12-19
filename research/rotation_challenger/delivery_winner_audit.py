"""Rebuild each allocation's profit tags and verify the retention scorecard."""

import json
from collections import Counter, defaultdict
from math import isclose
from pathlib import Path

import delivery_sale_outcomes as sales
import delivery_winner_delay as trial
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_winner_audit_v1.json")


def check(rows):
    sales.verify_nav(rows)
    engine = trial.Review.__new__(trial.Review)
    engine.days = [r["date"] for r in rows]
    engine.indices = {d: i for i, d in enumerate(engine.days)}
    engine.schedule = {
        d: str(trial.rotation.PHASES[i % 4]) for d, i in engine.indices.items()
    }
    engine.books = defaultdict(trial.Book)
    engine.cursor = 0
    engine.queue = defaultdict(list)
    engine.inputs = [{} for _ in range(7)]
    for k, field in ((0, "actions"), (6, "transfers")):
        engine.inputs[k] = {r["date"]: r[field] for r in rows}
    basis = {}
    fills = []
    counts = Counter()
    for row in rows:
        day = row["date"]
        a = engine.schedule[day]
        for sleeve, s, _, q, p, fee in row["orders"]:
            fills.append(
                (day, "OPEN", s, "BUY" if q > 0 else "SELL", abs(q), p, fee, sleeve)
            )
        basis = sales.settle(basis, row)
        qty = {s: n for (phase, s), (n, _, _) in basis.items() if phase == a}
        state = engine.reconcile(day, qty, fills)
        counts["reviews"] += 1
        for s, n in qty.items():
            _, cost, p = basis[a, s]
            if not isclose(state.cost[s], cost, abs_tol=0.005, rel_tol=0) or (
                n * p > state.cost[s]
            ) != (n * p > cost):
                raise ValueError("profit label differs")
            counts.update(positions=1, profitable=n * p > cost)
    return dict(counts)


def qualifies(original, new):
    return new["dd"] >= -25 and all(
        new[k] - original[k] >= 1 for k in ("cagr", "win_rate_pct")
    )


def verify_control(control, rows):
    digest = trial.framework.split.study.research.paper_digest
    curve = [1_000_000.0] + [r["nav"] for r in rows]
    fills = [
        [r["date"], "OPEN", s, "BUY" if q > 0 else "SELL", abs(q), p, f, phase]
        for r in rows
        for phase, s, _, q, p, f in r["orders"]
    ]
    # The frozen engine exhausts each allocation in phase order.
    fills.sort(key=lambda r: int(r[-1]))
    if (
        digest(curve) != control["nav_sha256"]
        or digest(fills) != control["fills_sha256"]
    ):
        raise ValueError("different control balances or trades")


def compare(control, experiment, rows):
    verify_control(control, rows)
    account = experiment["account"]
    cost = control["extra_round_trip_bps"]
    if (
        account["extra_round_trip_bps"] != cost
        or account["status"] != "VERIFIED"
        or account["cap_fraction"] != control["cap_fraction"]
        or experiment["windows"] != trial.windows.windows(account)
        or len(rows) != experiment["counts"]["reviews"]
    ):
        raise ValueError("unmatched inputs")
    for row in rows:
        annual = control["annual_balances"][row["date"][:4]]
        if row["date"] == annual["through"] and not isclose(
            annual["ending_nav_inr"], row["nav"], abs_tol=0.005, rel_tol=0
        ):
            raise ValueError("unmatched year end")
    a, b = control["metrics"], account["metrics"]
    base = trial.windows.windows(control)
    delta = [
        v - u
        for u, v in zip(
            base["rolling_five"], experiment["windows"]["rolling_five"], strict=True
        )
    ]
    return {
        "extra": cost,
        "basis_control": check(rows),
        "control_windows": base,
        "rolling_gaps_pp": delta,
        "passes": qualifies(a, b),
        "changes": {
            k: b[k] - a[k]
            for k in (
                "cagr",
                "win_rate_pct",
                "dd",
                "mean_exposure_pct",
                "closed_round_trips",
                "turnover_inr",
            )
        },
    }


def main():
    ref = trial.framework.split.OUTPUT
    doc = json.loads(trial.OUTPUT.read_bytes())
    peer = sales.peer.panel.trial.OUTPUT
    if checksum(peer) != sales.peer.panel.SOURCE:
        raise ValueError("changed rotation reference")
    rotation_pin = json.loads(peer.read_bytes())["rotation"]
    if (
        doc["source"] != checksum(ref)
        or doc["runner"] != checksum(Path(trial.__file__))
        or doc["framework"] != checksum(Path(trial.framework.__file__))
        or rotation_pin != checksum(Path(trial.rotation.__file__))
    ):
        raise ValueError("unbound trial")
    controls = [
        r["account"]
        for r in json.loads(ref.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
    ]
    records = {r["extra"]: r["rows"] for r in sales.paths.books()}
    if [r["extra_round_trip_bps"] for r in controls] != [0, 25]:
        raise ValueError("missing control")
    results = [
        compare(c, e, records[c["extra_round_trip_bps"]])
        for c, e in zip(controls, doc["results"], strict=True)
    ]
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "trial": checksum(trial.OUTPUT),
                "rotation_reference": rotation_pin,
                "passed": all(r["passes"] for r in results),
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
