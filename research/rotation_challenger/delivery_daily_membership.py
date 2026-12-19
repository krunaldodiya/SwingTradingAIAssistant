"""Audit dated membership evidence against both daily industry shortlists."""

import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import groupby
from pathlib import Path

import delivery_peer_outcomes as panel
import portfolio_research as engine
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_daily_membership_v1.json"
SOURCE = "875d0cd5ac12d223343076b116530275cc5eb6c2bf9a17107f7fce48ac884260"


def boundary(events, day, following):
    return {
        s
        for (s, d, _), (pub, action, _) in events.items()
        if pub < day
        and ((action == "add" and d == day) or (action == "remove" and d == following))
    }


def bind(names, anchor):
    ids = {anchor[s][0] if s in anchor else s for s in names}
    if len(ids) != len(names) or not all(engine._valid_isin(x) for x in ids):
        raise ValueError("unbound or duplicate security")
    return ids


def longest(flags):
    return max((len(list(group)) for ok, group in groupby(flags) if ok), default=0)


def evidence(root, days, archive, notices):
    records, captures = engine.admitted_archived_constituents(root, days)
    provider = engine.NseBhavcopyProvider(storage_root=root)
    events = engine.membership_notices(notices)["nifty500"]
    potential = {d for _, d, _ in events}
    direct = {}
    for i, day in enumerate(days):
        following = days[i + 1] if i + 1 < len(days) else None
        if day not in potential and following not in potential:
            continue
        visible = engine.membership_notices(notices, as_of=day - timedelta(days=1))[
            "nifty500"
        ]
        symbols = boundary(visible, day, following)
        if not symbols:
            continue
        source = provider._read_cached_session(day)
        if source is None or source.sha256 != archive[str(day)]:
            raise ValueError("changed notice boundary quotes")
        quoted = engine.monthly_report_identity(provider, day, symbols)
        direct[day] = set(
            engine.exact_notice_members(visible, {day: (quoted, {})}, day, following)
        )
    return records, captures, direct


def summarize(rows, days, anchor, captures, direct):
    annual = defaultdict(Counter)
    summary = Counter()
    captured = []
    full = []
    clean = []
    for r, day in zip(rows, days, strict=True):
        roster = captures.get(day, set())
        notices = direct.get(day, set())
        same = day in captures
        missing = notices - roster if same else set()
        clean.append(same and not missing)
        supported = set() if missing else roster | notices
        full.append(same)
        count = Counter(
            sessions=1,
            capture_days=int(same),
            boundary_days=int(bool(notices)),
            conflicted_days=int(bool(missing)),
            absent_notice_ids=len(missing),
        )
        for label in ("pool", "native", "trial"):
            names = bind(r[label], anchor)
            count[label + "_total"] = len(names)
            count[label + "_capture"] = len(names & roster)
            count[label + "_boundary"] = len(names & notices)
            count[label + "_notice_absent_from_capture"] = len(names & missing)
            count[label + "_supported"] = len(names & supported)
            count[label + "_complete_days"] = int(bool(names) and names <= supported)
        if roster:
            captured.append({"day": str(day), "roster_size": len(roster), **count})
        annual[day.year].update(count)
        summary.update(count)
    return {
        "total": dict(summary),
        "years": dict(annual),
        "captures": captured,
        "longest_capture_run": longest(full),
        "longest_uncontested_capture_run": longest(clean),
    }


def main():
    path, rows = panel.load()
    root = Path.home() / "SwingTradingAIAssistantData"
    notices = HERE / "historical_membership_notices.csv"
    old = json.loads((HERE / "nifty500_membership_evidence.json").read_bytes())
    if (
        checksum(panel.OUTPUT) != SOURCE
        or checksum(path) != json.loads(panel.OUTPUT.read_bytes())["private"]
        or checksum(notices) != old["notice_ledger_sha256"]
    ):
        raise ValueError("source mismatch")
    frozen = json.loads((HERE / "universe_sources.json").read_bytes())
    anchor, meta = engine.snapshot(root, "nifty500", "nifty100-nifty500.json", 501)
    archive = frozen["archive_digests"]
    extra = engine.calendar_restoration_receipt(root)
    archive[extra["candidate_session"]] = extra["candidate_bhavcopy_sha256"]
    days = [date.fromisoformat(r["day"]) for r in rows]
    if meta != frozen["snapshots"]["nifty500"] or list(map(str, days)) != sorted(
        d for d in archive if d >= "2015-01-01"
    ):
        raise ValueError("anchor or session mismatch")
    records, captures, direct = evidence(root, days, archive, notices)
    if records != old["archived_constituent_lists"]:
        raise ValueError("changed capture inventory")
    doc = summarize(rows, days, anchor, captures, direct)
    doc.update(
        source=SOURCE,
        runner=checksum(Path(__file__)),
        notice_sha256=checksum(notices),
        archive_count=len(records),
        anchor_sha256=meta["sha256"],
        adapter=checksum(Path(engine.__file__)),
    )
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    main()
