"""Compare daily delivery with the Nifty 500 TRI using lagged account weights."""

import hashlib
import json
from datetime import date
from math import isfinite, prod
from pathlib import Path

import portfolio_research as research

ROOT = Path(__file__).parent


def window(rows, levels, start, end):
    if len(rows) != len(levels):
        raise ValueError("index misalignment")
    if not rows or rows[0][0] > f"{start - 1}-12-31" or rows[-1][0] < f"{end}-12-31":
        raise ValueError("missing boundary")
    changes = []
    for i in range(1, len(rows)):
        prev, now = rows[i - 1], rows[i]
        if now[0] <= prev[0]:
            raise ValueError("unordered sessions")
        if not start <= int(now[0][:4]) <= end:
            continue
        v = prev[1] + prev[2]
        equity = now[1] + now[2]
        if not all(
            isfinite(x) and x > 0 for x in (levels[i], levels[i - 1], v, equity)
        ) or not all(isfinite(x) and x >= 0 for x in (*prev[1:3], *now[1:3], now[9])):
            raise ValueError("invalid ledger")
        market = levels[i] / levels[i - 1]
        changes.append(
            (market, 1 + prev[2] / v * (market - 1), (equity + now[9]) / v, equity / v)
        )
    years = end - start + 1
    if not changes:
        raise ValueError("empty window")
    tri, exposure, gross, net = [
        100 * (prod(x) ** (1 / years) - 1) for x in zip(*changes, strict=True)
    ]
    return {
        "start": start,
        "end": end,
        "sessions": len(changes),
        "tri": tri,
        "prior_weight_tri": exposure,
        "gross": gross,
        "net": net,
        "exposure_effect": exposure - tri,
        "residual": gross - exposure,
        "fee_effect": net - gross,
    }


def main():
    source = ROOT / "official_nifty500_tri.json"
    ledger = ROOT / "nifty500_daily_delivery_closeout_v1.json"
    accounts = json.loads(ledger.read_bytes())["accounts"]
    result = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, ledger)
    }
    if [a["extra_round_trip_bps"] for a in accounts] != [0, 25]:
        raise ValueError("cost scenarios missing or duplicated")
    for a in accounts:
        rows = a["daily"]
        if a["daily_fields"][:10] != [
            "date",
            "cash",
            "invested",
            "exit_fees",
            "fraction_excluded",
            "net",
            "opening_net",
            "realized",
            "unrealized_change",
            "paid_fees",
        ]:
            raise ValueError("unexpected ledger schema")
        if abs(sum(row[9] for row in rows) - a["full"]["paid_fees_inr"]) > 0.01:
            raise ValueError("fee mismatch")
        days = [date.fromisoformat(r[0]) for r in rows]
        if len(days) != 2961 or len(set(days)) != len(days):
            raise ValueError("unexpected coverage")
        levels = research.official_nifty500_total_return(
            days, source, allowed_extra=set()
        )
        result[str(a["extra_round_trip_bps"])] = [
            window(rows, levels, x, y)
            for x, y in [
                (2016, 2025),
                (2016, 2020),
                (2021, 2025),
                *((y, y) for y in range(2016, 2026)),
            ]
        ]
    (ROOT / "nifty500_daily_delivery_attribution_v1.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
