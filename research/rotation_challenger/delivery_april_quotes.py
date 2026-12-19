"""Trace raw exchange coverage for the April additions without substituting series."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

import delivery_april_replay as replay
import portfolio_research as engine
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_april_quotes_v1.json")
PIN = "4dfa6d3eaf6994f2c2459ac8a474ced1717685049432c72bcd69fb249dbf9f6a"


def classify(archive, symbol, isin):
    if {symbol, isin} & archive.invalid_keys:
        raise ValueError("unresolved identifier")
    rows = [r for r in archive.rows if r.symbol == symbol or r.isin == isin]
    if not rows:
        return "missing"
    if len(rows) != 1 or (rows[0].symbol, rows[0].isin) != (symbol, isin):
        raise ValueError("ambiguous historical identity")
    row = rows[0]
    if row.volume <= 0 or row.close <= 0 or not row.series:
        raise ValueError("unusable quote")
    return row.series


def windows(days, values):
    if len(days) != len(values) or len(days) < 241 or days != sorted(set(days)):
        raise ValueError("incomplete calendar")
    totals = [values[i - 240 : i + 1].count("EQ") for i in range(240, len(days))]
    return {
        "sessions": len(totals),
        "complete": totals.count(241),
        "min_eq": min(totals),
        "max_eq": max(totals),
        "all_dates": dict(Counter(values)),
        "transitions": [
            [d, v]
            for i, (d, v) in enumerate(zip(days, values, strict=True))
            if not i or v != values[i - 1]
        ],
    }


def calculate():
    notices = replay.april.original
    evidence = replay.verified_json(replay.april.OUTPUT, replay.EVIDENCE)
    sources = replay.verified_json(
        notices.COVER.with_name("universe_sources.json"), PIN
    )
    archive = sources["archive_digests"]
    days = sorted(archive)
    selected = days[
        days.index(evidence["first"]) - 240 : days.index(evidence["last"]) + 1
    ]
    if len(selected) != 240 + evidence["affected_sessions"]:
        raise ValueError("changed coverage interval")
    provider = engine.NseBhavcopyProvider(storage_root=notices.ROOT)
    additions = {r[4]: r[5] for r in replay.april.ADDITIONAL}
    history = {s: [] for s in additions}
    for d in selected:
        actual = provider._read_cached_session(date.fromisoformat(d))
        if actual.sha256 != archive[d]:
            raise ValueError("unmatched archive")
        for s, isin in additions.items():
            history[s].append(classify(actual, s, isin))
    return {
        "runner": checksum(Path(__file__)),
        "archive": PIN,
        "notice": replay.EVIDENCE,
        "days": len(selected),
        "stocks": {s: windows(selected, v) for s, v in history.items()},
    }


if __name__ == "__main__":
    result = calculate()
    print(result["stocks"])
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")
