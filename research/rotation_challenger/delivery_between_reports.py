"""Retrospective membership checks across all frozen buy fills, including intramonth exits."""

import json
from bisect import bisect_left
from collections import Counter
from pathlib import Path

import delivery_membership_exceptions as trace
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_between_reports_v1.json")


def evidence(d, code, dates, rosters):
    i = bisect_left(dates, d)
    if i < len(dates) and dates[i] == d:
        return ("same_present" if code in rosters[d] else "same_missing"), d, d
    if i == 0 or i == len(dates):
        return "outside", None, None
    lday, rday = dates[i - 1 : i + 1]
    seen = code in rosters[lday], code in rosters[rday]
    return (
        {
            (True, True): "both",
            (True, False): "left_only",
            (False, True): "right_only",
            (False, False): "neither",
        }[seen],
        lday,
        rday,
    )


def summarize(rows, anchor, rosters):
    dates = sorted(rosters)
    counts = Counter()
    exceptions = []
    for i, row in enumerate(rows):
        if i and rows[i - 1]["date"] >= row["date"]:
            raise ValueError("calendar drift")
        for _, key, issuer, q, *_ in row["orders"]:
            if q < 0:
                continue
            if not i or not q or not issuer:
                raise ValueError("missing decision or invalid fill")
            previous = rows[i - 1]
            d = previous["date"]
            (code,) = trace.study.audit.bind([key], anchor)
            state, left, right = evidence(d, code, dates, rosters)
            counts[state] += 1
            if state in ("outside", "both", "same_present"):
                continue
            carried = any(x[2] == issuer for x in previous["book"])
            held = any(
                x[1] == key
                for x in rows[bisect_left(rows, right, key=lambda r: r["date"])]["book"]
            )
            exceptions.append((d, row["date"], code, state, left, right, carried, held))
    return dict(counts), exceptions


def calculate():
    _, monthly, _, _, anchor, ticker = trace.inputs()
    rosters = {str(day): set(bound) for day, (_, bound, _) in monthly.items()}
    histories = trace.study.history.accounts()
    counts = {}
    events = {}
    for name, h in histories.items():
        counts[name], exceptions = summarize(h, anchor, rosters)
        for d, fill, code, state, left, right, carried, held in exceptions:
            k = (d, code)
            if k not in events:
                events[k] = {
                    "decision": d,
                    "fill": fill,
                    "symbol": ticker(fill, code),
                    "state": state,
                    "left": left,
                    "right": right,
                    "accounts": {},
                }
            event = events[k]
            if event["fill"] != fill or event["state"] != state:
                raise ValueError("inconsistent calendar")
            entry = event["accounts"].setdefault(
                name, {"fills": 0, "held_before": carried, "held_at_right": held}
            )
            entry["fills"] += 1
    return {
        "runner": checksum(Path(__file__)),
        "reference": checksum(trace.study.OUTPUT),
        "counts": counts,
        "events": [events[k] for k in sorted(events)],
    }


if __name__ == "__main__":
    result = calculate()
    print(result["counts"], len(result["events"]))
    with OUTPUT.open("x") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
        stream.write("\n")
