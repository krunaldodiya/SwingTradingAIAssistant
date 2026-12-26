#!/usr/bin/env python3
"""Seal the current completed session's ranked Nifty 500 watchlist only.

The scheduled Rotation-4 review reads the immutable ranked watchlist retained
under ``paper-observations-v1/rank-first-daily/ranked-watchlists``. This helper
creates/verifies that evidence without initializing or projecting any paper
account, simulation or custody state. It prints only sanitized digests.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RESEARCH_DIR = REPO_ROOT / "research" / "rotation_challenger"
for _path in (str(REPO_ROOT), str(RESEARCH_DIR), str(REPO_ROOT / "src")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import portfolio_research as research  # noqa: E402

HEX64 = re.compile(r"[0-9a-f]{64}\Z")


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def _validate_root(root: Path) -> None:
    if not root.is_absolute() or root.is_symlink():
        raise ValueError("RANKING_ROOT_INVALID")
    try:
        info = root.lstat()
    except OSError:
        raise ValueError("RANKING_ROOT_INVALID") from None
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("RANKING_ROOT_INVALID")


def _validate_directory(root: Path, directory: Path) -> None:
    try:
        relative = directory.relative_to(root)
    except ValueError:
        raise ValueError("RANKING_DIRECTORY_UNSAFE") from None
    current = root
    for part in relative.parts:
        current = current / part
        try:
            info = current.lstat()
        except OSError:
            raise ValueError("RANKING_DIRECTORY_UNSAFE") from None
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
        ):
            raise ValueError("RANKING_DIRECTORY_UNSAFE")


def _ensure_ranked_directory(root: Path) -> Path:
    current = root
    for part in ("paper-observations-v1", "rank-first-daily", "ranked-watchlists"):
        current = current / part
        if current.is_symlink():
            raise ValueError("RANKING_DIRECTORY_UNSAFE")
        if not current.exists():
            with suppress(FileExistsError):
                current.mkdir(mode=0o700)
        _validate_directory(root, current)
    return current


def _reject_inception_markers(root: Path, directory: Path) -> None:
    parent = root / "paper-observations-v1" / "rank-first-daily"
    markers = (
        parent / "inception.json",
        directory / "inception.json",
        directory / "paper-rank-first-inception.json",
    )
    for marker in markers:
        if marker.exists() or marker.is_symlink():
            raise ValueError("RANKING_INCEPTION_PRESENT")


def seal_ranking(root: Path, day: date) -> dict[str, str]:
    root = Path(root)
    _validate_root(root)
    ranked = _ensure_ranked_directory(root)
    directory = research.paper_daily_ranked_directory(root, create=True)
    _validate_directory(root, directory)
    if directory.resolve() != ranked.resolve():
        raise ValueError("RANKING_DIRECTORY_UNSAFE")
    _reject_inception_markers(root, directory)
    row = research.paper_watchlist(root, day, directory, ranked_source=True)
    now = datetime.now(UTC)
    calendar = tuple(
        schedule
        for schedule in research.verified_paper_schedules(root)
        if schedule[0] <= now
    )
    _, verified, header, _stamp, _closed = research.paper_daily_source(
        root, day, calendar, now, ranked_source=True
    )
    path = directory / f"paper-rank-first-{day.isoformat()}.json"
    envelope = research.paper_record_envelope(path)
    if (
        not isinstance(row, dict)
        or not isinstance(verified, dict)
        or row.get("session") != day.isoformat()
        or row.get("status") != "WATCHLIST_ONLY"
        or verified != row
        or envelope.get("decision") != row
        or header != envelope
    ):
        raise ValueError("RANKING_SEAL_MISMATCH")
    digest = verified.get("digest")
    receipt = envelope.get("receipt_digest")
    if not _is_hex64(digest) or not _is_hex64(receipt):
        raise ValueError("RANKING_DIGEST_INVALID")
    return {
        "status": "RANKING_SEALED",
        "session": day.isoformat(),
        "watchlist_digest": digest,
        "watchlist_receipt_digest": receipt,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seal the current session ranked Nifty 500 watchlist only."
    )
    parser.add_argument("--storage-root", required=True)
    parser.add_argument("--session", required=True)
    args = parser.parse_args(argv)
    try:
        day = date.fromisoformat(args.session)
        if day.isoformat() != args.session:
            raise ValueError("invalid date")
        result = seal_ranking(Path(args.storage_root), day)
    except Exception:  # noqa: BLE001 - sanitized boundary must not print private data
        print(
            json.dumps(
                {"status": "REJECTED", "error": "RANKING_SEAL_FAILED"},
                sort_keys=True,
            )
        )
        return 3
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
