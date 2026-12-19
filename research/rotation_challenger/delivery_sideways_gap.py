"""Reconcile broader minus selective exposure via signed FIFO differences."""

import json
from collections import Counter, defaultdict, deque
from math import isclose
from pathlib import Path

import delivery_sideways_books as source
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_sideways_gap_v1.json")
START = "2015-08-19"
LOW = "2016-06-24"


def trade(queue, amount, price, kind, realized, opened):
    while queue and amount * queue[0][0] < 0:
        qty, basis, label = queue.popleft()
        closed = min(abs(qty), abs(amount)) * (1 if qty > 0 else -1)
        realized[label] += closed * (price - basis)
        amount += closed
        if abs(qty - closed) > 1e-8:
            queue.appendleft((qty - closed, basis, label))
    if abs(amount) > 1e-8:
        queue.append((amount, price, kind))
        opened[kind] += abs(amount) * price


def differences(old, new, prior, lots, realized, opened, match):
    held = {x[2] for x in prior["book"]}
    delta = Counter()
    prices = {}
    fees = 0
    for sign, row in ((-1, old), (1, new)):
        for sleeve, s, issuer, q, p, fee in row["orders"]:
            if not p > 0 or prices.setdefault(s, p) != p:
                raise ValueError("inconsistent fill prices")
            delta[sleeve, s, issuer, q > 0] += sign * q
            fees -= sign * fee
    for (sleeve, s, issuer, buy), q in delta.items():
        if not q:
            continue
        if buy:
            kind = "addition" if issuer in held else "new_buy"
            if issuer is None or (None in held and issuer not in held):
                kind = "unknown_buy"
            if q < 0:
                kind = "fewer_buys"
        else:
            kind = "fewer_sales" if q > 0 else "extra_sales"
        match(lots[sleeve, s], q, prices[s], kind, realized, opened)
    return fees


def mark(old, new, lots):
    expected = Counter()
    prices = {}
    for sign, row in ((-1, old), (1, new)):
        for a, s, _, qty, p in row["book"]:
            if not p > 0 or prices.setdefault(s, p) != p:
                raise ValueError("conflicting marks")
            expected[a, s] += qty * sign
    pnl = Counter()
    for key in sorted(set(expected) | set(lots)):
        queue = lots.get(key, ())
        if not isclose(
            sum(x[0] for x in queue), expected[key], abs_tol=1e-7, rel_tol=0
        ):
            raise ValueError("share mismatch")
        for qty, basis, kind in queue:
            pnl[kind] += qty * (prices[key[1]] - basis)
    return pnl


def transfer(lots, changes):
    for old, new in changes.items():
        for key in list(lots):
            if key[1] == old:
                if lots.get((key[0], new)) and lots[key]:
                    raise ValueError("conflicting custody transfer")
                lots[key[0], new].extend(lots.pop(key))


def newest_first(queue, amount, price, kind, realized, opened):
    if queue and queue[0][0] * amount < 0:
        queue.reverse()
        trade(queue, amount, price, kind, realized, opened)
        queue.reverse()
    else:
        trade(queue, amount, price, kind, realized, opened)


def compare(daily, broad, match=trade):
    if len(daily) < 2 or daily[0] != broad[0]:
        raise ValueError("unmatched start")
    start = daily[0]["nav"]
    lots = defaultdict(deque)
    realized = Counter()
    opened = Counter()
    fees = 0
    first = None
    for i, (a, b) in enumerate(zip(daily[1:], broad[1:], strict=True)):
        if (
            any(a[k] != b[k] for k in ("date", "actions", "transfers"))
            or a["date"] <= daily[i]["date"]
        ):
            raise ValueError("misaligned account")
        if first is None and a["orders"] != b["orders"]:
            first = a["date"]
        for key, queue in lots.items():
            scale = a["actions"].get(key[1], 1)
            if scale != 1:
                lots[key] = deque((q * scale, p / scale, k) for q, p, k in queue)
        fees += differences(a, b, broad[i], lots, realized, opened, match)
        transfer(lots, a["transfers"])
        gross = realized.copy()
        gross.update(mark(a, b, lots))
        gap = b["nav"] - a["nav"]
        if not isclose(sum(gross.values()) + fees, gap, abs_tol=0.01, rel_tol=0):
            raise ValueError("unbalanced gap")
    return {
        "sessions": len(daily) - 1,
        "first_fill_difference": first,
        "start_nav": start,
        "daily_pct": 100 * (daily[-1]["nav"] / start - 1),
        "broad_pct": 100 * (broad[-1]["nav"] / start - 1),
        "gap_pp": 100 * gap / start,
        "gross_inr": dict(gross),
        "fees_effect_inr": fees,
        "opened_difference_inr": dict(opened),
    }


def main():
    path = source.PRIVATE / "accounts.json"
    data = json.loads(path.read_bytes())
    if (
        data["source"] != source.SOURCE
        or data["runner"] != checksum(Path(source.__file__))
        or checksum(source.trial.OUTPUT) != source.SOURCE
    ):
        raise ValueError("changed source")
    flags = source.trial.study.load_flags()
    accounts = {
        (r["label"], r["extra"]): [x for x in r["rows"] if START <= x["date"] <= LOW]
        for r in data["records"]
    }
    results = []
    for extra in (0, 25):
        a, b = accounts["daily", extra], accounts["broad", extra]
        if (
            a[0]["date"] != START
            or a[-1]["date"] != LOW
            or any(v for d, v in flags[extra].items() if d < LOW)
        ):
            raise ValueError("cannot substitute control through trough")
        result = compare(a, b)
        result["newest_first_gross_inr"] = compare(a, b, newest_first)["gross_inr"]
        (ref,) = [
            r["trial"]["recovery"]
            for r in json.loads(source.trial.OUTPUT.read_bytes())["results"]
            if r["extra"] == extra
        ]
        if (ref["peak"], ref["trough"]) != (START, LOW) or abs(
            ref["max_drawdown_pct"] + result["broad_pct"]
        ) > 1e-7:
            raise ValueError("wrong decline")
        results.append({"extra": extra, **result})
    with OUTPUT.open("x") as fp:
        json.dump(
            {
                "start": START,
                "end": LOW,
                "private": checksum(path),
                "runner": checksum(Path(__file__)),
                "results": results,
            },
            fp,
            indent=2,
            allow_nan=False,
        )
        fp.write("\n")


if __name__ == "__main__":
    main()
