"""Retrospective exception tracing. Never feed later rosters to a decision."""

import json
from datetime import date
from math import fsum, isfinite
from pathlib import Path
from unittest.mock import patch

import delivery_monthly_identity as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_membership_exceptions_v1.json")
COVER = study.HERE / "nifty500_membership_successor_replay.json"
PIN = "d3add9f7af5c7867bc929dcedf3612d08d9b4cb52bcb2f81069123c281e713ca"


def bounds(rows, i, key):
    def qty(j):
        return sum(o[3] for o in rows[j]["book"] if o[1] == key)

    if qty(i) <= 0:
        raise ValueError("unheld exception")
    start = i
    while start and qty(start - 1) > 0:
        start -= 1
    end = i
    while end < len(rows) and qty(end) > 0:
        end += 1
    if not start or end == len(rows):
        raise ValueError("incomplete episode")
    return start, end, qty


def episode(rows, i, key):
    start, end, qty = bounds(rows, i, key)
    buys = []
    flows = []
    fees = []
    for j in range(start, end + 1):
        orders = [o for o in rows[j]["orders"] if o[1] == key]
        if qty(j - 1) + sum(o[3] for o in orders) != qty(j):
            raise ValueError("unexplained inventory transition")
        if any(o[3] > 0 for o in orders):
            buys.append((rows[j - 1]["date"], rows[j]["date"]))
        for _, _, _, q, p, f in orders:
            if not q or p <= 0 or f < 0 or not all(map(isfinite, (q, p, f))):
                raise ValueError("invalid execution")
            flows.append(-q * p)
            fees.append(f)
    return {
        "decision": buys[0][0],
        "entry": buys[0][1],
        "last_buy": buys[-1][1],
        "buy_days": len(buys),
        "flat": rows[end]["date"],
        "net_inr": round(fsum(flows) - fsum(fees), 2),
    }


def inputs():
    saved = json.loads(study.OUTPUT.read_bytes())
    if checksum(COVER) != PIN:
        raise ValueError("changed roster calendar")
    monthly = study.archive.monthly()
    with patch.object(study.archive, "monthly", return_value=monthly):
        if study.calculate() != saved:
            raise ValueError("different exceptions")
    dated = {m["report_date"]: set(bound) for m, bound, _ in monthly.values()}
    schedule = {
        r["day"]: r for r in json.loads(COVER.read_bytes())["coverage_by_session"]
    }
    root = study.archive.archive.ROOT.parents[1]
    engine = study.audit.engine
    provider = engine.NseBhavcopyProvider(storage_root=root)
    anchor, meta = engine.snapshot(root, "nifty500", "nifty100-nifty500.json", 501)
    frozen = json.loads((study.HERE / "universe_sources.json").read_bytes())
    if meta != frozen["snapshots"]["nifty500"]:
        raise ValueError("anchor drift")

    def ticker(d, code):
        session = provider._read_cached_session(date.fromisoformat(d))
        if not session or session.sha256 != frozen["archive_digests"][d]:
            raise ValueError("changed market record")
        (symbol,) = [
            r.symbol for r in session.rows if r.isin == code and r.series == "EQ"
        ]
        if engine.monthly_report_identity(
            provider, date.fromisoformat(d), {symbol}
        ) != {symbol: (code, "EQ")}:
            raise ValueError("ambiguous identity")
        return symbol

    return saved, monthly, dated, schedule, anchor, ticker


def calculate():
    saved, monthly, dated, schedule, anchor, ticker = inputs()
    accounts = study.history.accounts()
    results = {}
    for d, row in saved["months"].items():
        if not any(x["unmatched"] for x in row["accounts"].values()):
            continue
        record, roster, _ = monthly[date.fromisoformat(d)]
        if record["matched"] != record["total"]:
            raise ValueError("incomplete reference")
        traces = {}
        codes = set()
        for name, h in accounts.items():
            i = next(i for i, r in enumerate(h) if r["date"] == d)
            keys = {x[1] for x in h[i]["book"]}
            (key,) = [
                k for k in keys if not study.audit.bind([k], anchor) <= roster.keys()
            ]
            (code,) = study.audit.bind([key], anchor)
            codes.add(code)
            trace = episode(h, i, key)
            traces[name] = trace
            signal = trace["decision"]
            lag = schedule[signal]
            ref = lag["roster_day"]
            if (
                lag["source"] != "assumed_pdf_lag"
                or not ref < lag["activation"] <= signal
            ):
                raise ValueError("unverified reference")
            previous = max(x for x in dated if x < signal)
            trace.update(
                entry_symbol=ticker(trace["entry"], code),
                decision_symbol=ticker(signal, code),
                assumed_report=ref,
                in_assumed_report=code in dated[ref],
                prior_report=previous,
                in_prior_report=code in dated[previous],
            )
        (code,) = codes
        results[d] = {
            "symbol": ticker(d, code),
            "observations": traces,
            "nearby_rosters": {
                x: code in dated[x]
                for x in sorted(dated)
                if min(t["assumed_report"] for t in traces.values())
                <= x
                <= record["report_date"]
            },
        }
    return {
        "reference": checksum(study.OUTPUT),
        "schedule": PIN,
        "runner": checksum(Path(__file__)),
        "cases": results,
    }


if __name__ == "__main__":
    result = calculate()
    with OUTPUT.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
