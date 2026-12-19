"""Extend the original 2 notices in a separate offline replay context."""

import json
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import patch

import delivery_membership_exceptions as trace
import delivery_notice_supplement as original
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_april_notice_v1.json")
PIN = "8bfaa22775ab3c237a31df1a378365fd27601f171ad04f27de87191c10abcbc4"
SOURCE = "20af5fec246c1ca200781cf3d644de075ea187a4d94eae012023966f5cc90e80"
ADDITIONAL = (
    (
        "2021-04-22",
        "2021-04-29",
        "GHCL",
        "INE539A01019",
        "BURGERKING",
        "INE07T201019",
        PIN,
    ),
    (
        "2021-04-22",
        "2021-04-29",
        "TATASTLBSL",
        "INE824B01021",
        "INFIBEAM",
        "INE483S01020",
        PIN,
    ),
)


@contextmanager
def supplement():
    if len(original.EVENTS) != 2:
        raise ValueError("unexpected original ledger")
    with patch.object(original, "EVENTS", original.EVENTS + ADDITIONAL):
        yield


def calculate():
    engine = trace.study.audit.engine
    file = OUTPUT.with_name("delivery_between_reports_v1.json")
    if checksum(file) != SOURCE:
        raise ValueError("changed purchase audit")
    (event,) = [
        r
        for r in json.loads(file.read_bytes())["events"]
        if r["symbol"] == "TATASTLBSL" and r["state"] == "neither"
    ]
    with supplement():
        schedule = original.verify(engine)
    _, ex, name, code, *_ = ADDITIONAL[1]
    decision = event["decision"]
    affected = [d for d, row in schedule.items() if row.get("roster_day", d) < ex <= d]
    if decision not in affected:
        raise ValueError("unexpected roster timing")
    provider = engine.NseBhavcopyProvider(storage_root=original.ROOT)
    archive = json.loads(
        original.COVER.with_name("universe_sources.json").read_bytes()
    )["archive_digests"]
    for d in (decision, event["fill"]):
        day = date.fromisoformat(d)
        if provider._read_cached_session(day).sha256 != archive[
            d
        ] or engine.monthly_report_identity(provider, day, {name}) != {
            name: (code, "EQ")
        }:
            raise ValueError("changed trading identity")
    episodes = {}
    for account, history in trace.study.history.accounts().items():
        i = next(i for i, r in enumerate(history) if r["date"] == event["fill"])
        ep = trace.episode(history, i, code)
        if (
            ep["decision"] != decision
            or ep["flat"] >= event["right"]
            or ep["entry"] != event["fill"]
        ):
            raise ValueError("unexpected holding dates")
        episodes[account] = ep
    return {
        "source": SOURCE,
        "announcement": PIN,
        "runner": checksum(Path(__file__)),
        "roster": schedule[decision]["roster_day"],
        "affected_sessions": len(affected),
        "first": min(affected),
        "last": max(affected),
        "frozen": episodes,
    }


if __name__ == "__main__":
    result = calculate()
    print(result)
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")
