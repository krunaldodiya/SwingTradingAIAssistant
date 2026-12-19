"""Record changed evening reservations and later outcomes separately in private storage."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sideways_books as books
import delivery_streak_replay as storage
import delivery_winner_delay as trial
from delivery_reference_diagnostic import checksum
from delivery_sale_paths import PARTICIPATION, excluded, quote

PRIVATE = storage.PRIVATE.parent / "winner-delay-history-v1"
SOURCE = "f2ea076cfa06df95e607c39156987196400e3db0056283a0828e3bb0deef3a61"


def change(sales, buys, after, remaining):
    if not after.keys() <= sales.keys() or not remaining.items() <= buys.items():
        raise ValueError("unexpected new orders")
    held = {s: q - after.get(s, 0) for s, q in sales.items() if q != after.get(s)}
    removed = {s: v for s, v in buys.items() if s not in remaining}
    if len(held) != len(removed) or any(q <= 0 for q in held.values()):
        raise ValueError("unmatched change")
    return held, removed


def path(name, qty, limit, days, horizon, raw, inputs, volume):
    span = days[: horizon + 1]
    if len(span) != horizon + 1:
        return "censored", None, None
    if excluded(name, span, inputs):
        return "event", None, None
    a, b = (quote(raw[name], d, "open") for d in (span[0], span[-1]))
    if not a or not b:
        return "quote", None, None
    if limit is not None and a > limit:
        return "above_limit", None, None
    if any(
        qty * p > PARTICIPATION * volume(name, d)
        for d, p in [(span[0], a), (span[-1], b)]
    ):
        return "capacity", None, None
    return "measured", a, b


def attach(events, args):
    raw, days = args[1][0], args[1][-1]
    for event in events:
        i = event["index"]
        for side in ("held", "removed"):
            for s, leg in event[side].items():
                leg["paths"] = {
                    str(h): path(
                        s,
                        leg["qty"],
                        leg["limit"],
                        days[i + 1 : i + 22],
                        h,
                        raw,
                        args[9],
                        args[-1],
                    )
                    for h in (4, 20)
                }


def replay(records, original, *args):
    events = []
    native = trial.Review.adjust
    capacity = trial.framework.split.study.capacity
    audit = capacity.audit_run
    issuer = args[0].dated_retry_issuer_lookup(
        args[1][0], {isin: s for s, isin in args[10].items()}
    )

    def observe(self, fills, prices, sales, buys):
        day, book = self.pending
        final = native(self, fills, prices, sales, buys)
        kept, removed = change(sales, buys, *final)
        if kept:
            events.append(
                {
                    "index": self.indices[day],
                    "date": str(day),
                    "phase": str(self.schedule[day]),
                    "held": {
                        s: {
                            "qty": q,
                            "before": book[s],
                            "limit": None,
                            "price": prices[s],
                        }
                        for s, q in kept.items()
                    },
                    "removed": {
                        s: {"qty": q, "limit": limit, "price": prices[s]}
                        for s, (q, limit) in removed.items()
                    },
                }
            )
        return final

    def keep(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = audit(engine, panel, curve, fills, account, terminal, budget, inputs)
        attach(events, args)
        records.append(
            {
                "extra": args[7],
                "events": sorted(events, key=lambda e: e["index"]),
                "rows": books.history(panel, curve, fills, inputs, issuer),
            }
        )
        return row

    with (
        patch.object(trial.Review, "adjust", observe),
        patch.object(capacity, "audit_run", keep),
    ):
        return original(*args)


def main(repo):
    ref = json.loads(trial.OUTPUT.read_bytes())
    if (
        checksum(trial.OUTPUT) != SOURCE
        or checksum(Path(trial.__file__)) != ref["runner"]
    ):
        raise ValueError("changed source")
    records = []
    original = trial.framework.NATIVE_REPLAY
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(trial, "OUTPUT", Path(tmp) / "delay.json"),
        patch.object(
            trial.framework, "NATIVE_REPLAY", lambda *a: replay(records, original, *a)
        ),
    ):
        trial.main(repo)
        if json.loads(trial.OUTPUT.read_bytes()) != ref or len(records) != 2:
            raise ValueError("changed trial")
    with (
        patch.object(storage, "SOURCE", SOURCE),
        patch.object(storage, "PRIVATE", PRIVATE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(records)
    print("Matched both retention accounts and recorded decisions", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--original-repo", type=Path, required=True)
    main(p.parse_args().original_repo)
