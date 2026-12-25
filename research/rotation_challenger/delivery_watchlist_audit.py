"""Offline historical replay of retained legacy watchlist-only projections.

Scheduled writers retired the legacy projections on 25 December 2026; retained
files remain read-only history and no new scheduled quantity source is claimed.
"""

import argparse
import json
import os
import stat
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import portfolio_research as engine

IST = timezone(timedelta(hours=5, minutes=30))
MAX_BYTES = 512_000


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def projection(root, kind, day, now):
    directory = root / "daily-scan"
    path = directory / f"rank-first-{kind}-{day}.json"
    if directory.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("missing or unsafe projection")
    info = path.stat()
    if (
        info.st_uid != os.geteuid()
        or not stat.S_ISREG(info.st_mode)
        or not 0 < info.st_size <= MAX_BYTES
    ):
        raise ValueError("unsafe projection")
    stamp = datetime.fromtimestamp(info.st_mtime, UTC)
    if stamp > now or stamp.astimezone(IST).date() != day:
        raise ValueError("wrong projection date")

    def identity(st):
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as file:
        if identity(os.fstat(file.fileno())) != identity(info):
            raise ValueError("projection replaced")
        raw = file.read(MAX_BYTES + 1)
    if (
        len(raw) != info.st_size
        or identity(path.lstat()) != identity(info)
        or path.is_symlink()
    ):
        raise ValueError("projection changed")
    row = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(row, dict) or row.get("status") != "WATCHLIST_ONLY":
        raise ValueError("projection unavailable or active custody")
    return row, stamp


def require_watchlist(root, day):
    account = engine.paper_daily_directory(root)
    for path in (account / "inception.json", account / f"evening-{day}.json"):
        if path.exists() or path.is_symlink():
            raise ValueError("watchlist-only audit cannot assess custody")


def unchanged(root, kind, day, current, expected, recorded):
    row, stamp = projection(root, kind, day, current)
    if stamp != recorded or engine.paper_digest(row) != engine.paper_digest(expected):
        raise ValueError("changed during audit")


def audit(root, day, following=None, *, now=None):
    current = now or datetime.now(UTC)
    require_watchlist(root, day)
    evening, stamp = projection(root, "evening", day, current)
    calendar = tuple(
        row for row in engine.verified_paper_schedules(root) if row[0] <= stamp
    )
    _, watch, header, sealed, closed = engine.paper_daily_source(
        root, day, calendar, stamp, ranked_source=True
    )
    expected = {
        **engine.paper_ranked_report(watch, header),
        "status": "WATCHLIST_ONLY",
        "next_session": watch["next_session"],
        "custody_blocker": "NO_VERIFIED_DAILY_INCEPTION",
        "forward_calendar_blocker": None,
        "entry_assessment": None,
        "observed_purchases": 0,
        "forecast": None,
    }
    checks = engine.watchlist_checks(
        root,
        watch,
        sealed,
        closed,
        date.fromisoformat(watch["next_session"]) if watch["next_session"] else None,
        sealed,
    )
    # Only the already archived first projection predates per-stock checks.
    if (
        "watchlist_checks" in evening
        or header["receipt_digest"]
        != "ebb4e20702e34a95c453d93183706dc2f6dcf008816a920519ab85b223dc260f"
    ):
        expected["watchlist_checks"] = checks
    if engine.paper_digest(evening) != engine.paper_digest(expected):
        raise ValueError("evening projection differs")
    result = {
        "status": "EVENING_MATCH_ONLY",
        "reconstructed_evening_checks": checks,
        "research_only": True,
        "session": str(day),
        "verified_closes": sum(
            row["price_status"] == "PRICE_VERIFIED" for row in checks["rows"]
        ),
        "ranked": evening["ranked_pool_count"],
        "shortlisted": len(evening["shortlist"]),
        "watchlist_receipt_digest": evening["watchlist_receipt_digest"],
        "confirmed_paper_limits": [],
    }
    if following is not None:
        morning, when = projection(root, "morning", following, current)
        if when <= stamp or following <= day:
            raise ValueError("nonchronological projection")
        reproduced = engine.paper_daily_morning(
            root, following, now=when, ranked_source=True
        )
        if engine.paper_digest(morning) != engine.paper_digest(
            reproduced
        ) or engine.paper_digest(morning["ranking"]) != engine.paper_digest(
            engine.paper_ranked_report(watch, header)
        ):
            raise ValueError("morning projection differs")
        # Retrospective contradiction only. Never use a later price file
        # to authorize a session or reconstruct an earlier decision.
        provider = engine.NseBhavcopyProvider(storage_root=root)
        for offset in range(1, (following - day).days):
            skipped = day + timedelta(days=offset)
            archive = provider._read_cached_session(skipped)
            if archive is not None and any(
                row.series == "EQ" and row.volume > 0 for row in archive.rows
            ):
                raise ValueError(f"intervening equity session on {skipped}")
        result.update(status="WATCHLIST_PAIR_MATCH", for_session=str(following))
        result["verified_morning_checks"] = morning["watchlist_checks"]
        unchanged(root, "morning", following, current, morning, when)
    unchanged(root, "evening", day, current, evening, stamp)
    require_watchlist(root, day)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evening", type=date.fromisoformat)
    parser.add_argument("--morning", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                audit(
                    Path.home() / "SwingTradingAIAssistantData",
                    args.evening,
                    args.morning,
                ),
                allow_nan=False,
            )
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
    ):
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "research_only": True,
                    "confirmed_paper_limits": [],
                }
            )
        )
        raise SystemExit(1) from None
