"""Nifty 500 notice supplement for isolated historical sensitivity runs."""

import json
from collections import Counter
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from delivery_reference_diagnostic import checksum

ROOT = Path.home() / "SwingTradingAIAssistantData"
COVER = Path(__file__).with_name("nifty500_membership_successor_replay.json")
PIN = "d3add9f7af5c7867bc929dcedf3612d08d9b4cb52bcb2f81069123c281e713ca"
EVENTS = (
    (
        "2016-10-17",
        "2016-11-15",
        "CAIRN",
        "INE910H01017",
        "CROMPTON",
        "INE299U01018",
        "e3ad170876e6278ad7a1e99cc924ba610c3f8be4ef0dc85cd2c146e2152ca4ea",
    ),
    (
        "2018-08-31",
        "2018-09-28",
        "KPIT",
        "INE836A01035",
        "SHILPAMED",
        "INE790G01031",
        "187044ebd7fb2cd2252ea73dfc4d66fe68441e719a2a7662d65a17f4eb840095",
    ),
)


def verify(engine):
    provider = engine.NseBhavcopyProvider(storage_root=ROOT)
    digests = json.loads(COVER.with_name("universe_sources.json").read_bytes())[
        "archive_digests"
    ]
    days = sorted(digests)
    if checksum(COVER) != PIN:
        raise ValueError("coverage changed")
    for pub, ex, old, a, new, b, pin in EVENTS:
        filename = date.fromisoformat(pub).strftime("ind_prs%d%m%Y.pdf")
        path = ROOT / "universe_snapshots" / "nifty500-notice-supplement-v1" / filename
        if path.is_symlink() or checksum(path) != pin or not pub < ex:
            raise ValueError("unverified announcement")
        for d in (days[days.index(ex) - 1], ex):
            day = date.fromisoformat(d)
            if provider._read_cached_session(day).sha256 != digests[
                d
            ] or engine.monthly_report_identity(provider, day, {old, new}) != {
                old: (a, "EQ"),
                new: (b, "EQ"),
            }:
                raise ValueError("boundary identity changed")
    return {r["day"]: r for r in json.loads(COVER.read_bytes())["coverage_by_session"]}


def overlay(day, source, members, keys, available, stats):
    result = set(members)
    for pub, ex, old, a, new, b, _ in EVENTS:
        if day < ex or day <= pub or not source or source.get("roster_day", day) >= ex:
            continue
        if source["activation"] > day or source["day"] != day:
            raise ValueError("future roster")
        stats[old + "_sessions"] += 1
        if keys.get(a) in result:
            result.remove(keys[a])
            stats[old + "_removed"] += 1
        if keys.get(b) not in result:
            if b in keys and available(keys[b]):
                result.add(keys[b])
                stats[new + "_added"] += 1
            else:
                stats[new + "_unavailable"] += 1
    return result


def rebuild(engine, features, ids, raw):
    data, cross, sectors, original, days = features
    schedule = verify(engine)
    keys = {v: k for k, v in ids.items()}
    if len(keys) != len(ids):
        raise ValueError("duplicate identifiers")
    stats = Counter()
    changes = {}
    calendar = cross[0]
    for i, d in enumerate(calendar):

        def ready(s, i=i):
            return (
                s in data
                and s in raw
                and i >= 240
                and all(day in raw[s].date_to_idx for day in calendar[i - 240 : i + 1])
            )

        members = engine.study.cohort(data, original, d)
        updated = overlay(str(d), schedule.get(str(d)), members, keys, ready, stats)
        if updated != members:
            changes[d] = SimpleNamespace(members=updated)
    if not stats["CAIRN_removed"] or not stats["KPIT_removed"]:
        raise ValueError(f"inactive notices {stats}")

    def snapshot_for(day):
        return changes[day] if day in changes else original.snapshot_for(day)

    mem = SimpleNamespace(snapshot_for=snapshot_for)
    return engine.membership_cross_section((data, cross, sectors, mem, days)), stats
