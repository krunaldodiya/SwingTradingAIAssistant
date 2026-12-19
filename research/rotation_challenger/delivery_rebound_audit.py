"""Reconcile the matched rebound run against both cost-level controls."""

import json
from datetime import date
from math import isclose
from pathlib import Path

import delivery_exposure_windows as periods
import delivery_rebound as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_rebound_audit_v1.json")


def verify(a, extra):
    m = a["metrics"]
    if (
        a["status"] != "VERIFIED"
        or a["extra_round_trip_bps"] != extra
        or a["cap_fraction"] != 0.005
        or a["cohort"] != "bear_hold"
        or m["sessions"] != 2961
        or not isclose(-m["dd"], a["recovery"]["max_drawdown_pct"], abs_tol=1e-8)
    ):
        raise ValueError("invalid account")
    start = 1_000_000
    for y in map(str, range(2015, 2027)):
        annual = a["annual"][y]
        closing = a["annual_balances"][y]
        end = closing["ending_nav_inr"]
        if annual["last"] != closing["through"] or not isclose(
            start * (1 + annual["period_return_pct"] / 100),
            end,
            rel_tol=0,
            abs_tol=0.01,
        ):
            raise ValueError("annual mismatch")
        start = end
    days = (
        date.fromisoformat(a["annual"]["2026"]["last"])
        - date.fromisoformat(a["annual"]["2015"]["first"])
    ).days + 1
    if days != 4366 or not isclose(
        100 * ((start / 1e6) ** (365.25 / days) - 1), m["cagr"], abs_tol=1e-8
    ):
        raise ValueError("calendar or CAGR mismatch")
    return periods.windows(a)


def gates(growth, wins, reduction, depth):
    return {
        "risk_gain": reduction >= 1,
        "joint": depth <= 25 and min(growth, wins) >= 1,
    }


def compare(a, b, extra):
    u, v = verify(a, extra), verify(b, extra)
    if any(
        a["annual"][y][k] != b["annual"][y][k]
        for y in a["annual"]
        for k in ("first", "last")
    ):
        raise ValueError("different intervals")
    delta = {
        k: b["metrics"][k] - a["metrics"][k]
        for k in ("cagr", "win_rate_pct", "dd", "mean_exposure_pct")
    }
    return {
        "extra": extra,
        "daily": u,
        "rebound": v,
        "delta_pp": delta,
        **gates(delta["cagr"], delta["win_rate_pct"], delta["dd"], -b["metrics"]["dd"]),
    }


def main():
    framework = study.peer.framework
    doc = json.loads(study.OUTPUT.read_bytes())
    pins = {
        "source": framework.split.OUTPUT,
        "runner": study.__file__,
        "framework": framework.__file__,
        "rotation": study.peer.rotation.__file__,
        "peer_engine": study.peer.__file__,
        "returns": framework.signal_funnel.__file__,
    }
    if any(doc[k] != checksum(Path(p)) for k, p in pins.items()):
        raise ValueError("unbound files")
    daily = [
        r["account"]
        for r in json.loads(framework.split.OUTPUT.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
    ]
    if doc["results"][0]["counts"] != doc["results"][1]["counts"]:
        raise ValueError("different closing signals")
    results = [
        compare(a, b["account"], k)
        for k, a, b in zip((0, 25), daily, doc["results"], strict=True)
    ]
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(study.OUTPUT),
                "runner": checksum(Path(__file__)),
                "results": results,
            },
            f,
            allow_nan=False,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
