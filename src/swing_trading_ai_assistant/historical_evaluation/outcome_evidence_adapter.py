"""Read retained five-session price evidence without assuming action coverage."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..market_data import scan_decision_opportunity_grading as grade
from ..market_data.bharatstock_capture import read_bharatstock_capture_revision_v2
from ..market_data.corporate_actions import (
    CorporateActionCorruptError,
    CorporateActionSnapshotV1,
)


def inspect_prices(
    root: Path,
    symbols: tuple[str, ...],
    decision: date,
    window: tuple[date, ...],
    fifth_close: datetime,
) -> dict[str, dict[str, Any]]:
    """Verify captured revision and extract exact raw entry and terminal prices.

    This is price evidence only. It does not assert current identity, exchange
    calendar completeness or absence of corporate actions.
    """
    if (
        len(window) != 5
        or tuple(sorted(set(window))) != window
        or window[0] <= decision
        or fifth_close.utcoffset() is None
        or fifth_close.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
        != window[-1]
        or fifth_close > datetime.now(UTC)
    ):
        raise ValueError("invalid five-session window")
    sources = grade._read_revision_bars(  # pyright: ignore[reportPrivateUsage]  # Reuse the scanner’s evidence reader.
        root, symbols, decision, window, provider_source="nse-bhavcopy-cm@v1"
    )
    output: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        source = sources.get(symbol)
        identity = getattr(source, "identity", None)
        if identity is None:
            output[symbol] = {"state": "UNAVAILABLE_PRICE_EVIDENCE"}
            continue
        try:
            revision = read_bharatstock_capture_revision_v2(
                root, identity, historical=True
            )
            members = [m for m in revision.members if m.member.symbol == symbol]
            if len(members) != 1:
                raise ValueError("identity or history unavailable")
            member = members[0]
            if member.history is None:
                raise ValueError("history unavailable")
            rows = {r.session: r for r in member.history.rows}
            if any(day not in rows for day in window):
                raise ValueError("missing daily bars")
            if (
                revision.observed_at.utcoffset() is None
                or revision.observed_at > datetime.now(UTC)
                or revision.observed_at < fifth_close
            ):
                raise ValueError("revision timestamp invalid")
            entry = rows[window[0]].open
            terminal = rows[window[-1]].close
            if entry <= 0 or terminal <= 0:
                raise ValueError("invalid raw prices")
            output[symbol] = {
                "state": "PRICE_EVIDENCE_PRESENT_IDENTITY_AND_ACTION_COVERAGE_UNVERIFIED",
                "isin": member.member.isin,
                "revision_sha256": identity,
                "revision_observed_at": revision.observed_at.isoformat(),
                "raw_entry_open": str(entry),
                "raw_terminal_close": str(terminal),
            }
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            output[symbol] = {
                "state": "UNAVAILABLE_PRICE_OR_IDENTITY_EVIDENCE",
                "revision_sha256": identity,
            }
    return output


def inspect_actions(
    root: Path, isin: str, decision: date, end: date, fifth_close: datetime
) -> dict[str, Any]:
    """Admit retained snapshots for known events, never infer coverage from absence."""
    if (
        re.fullmatch(r"INE[A-Z0-9]{9}", isin) is None
        or not decision < end
        or fifth_close.utcoffset() is None
    ):
        raise ValueError("invalid action window")
    base = root / "corporate_action_snapshots" / f"isin={isin}"
    if base.is_symlink() or not base.is_dir():
        return {"state": "UNAVAILABLE_ACTION_SNAPSHOT"}
    snapshots: list[tuple[datetime, str, CorporateActionSnapshotV1]] = []
    for path in base.glob("sha256=*/snapshot.json"):
        digest = path.parent.name.removeprefix("sha256=")
        try:
            if (
                path.is_symlink()
                or path.parent.is_symlink()
                or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                or path.stat().st_size > 4_000_000
            ):
                continue
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                continue
            snapshot = CorporateActionSnapshotV1.from_canonical_json_bytes(raw)
            if snapshot.isin != isin or snapshot.retrieved_at > datetime.now(UTC):
                continue
            snapshots.append((snapshot.retrieved_at, digest, snapshot))
        except (OSError, ValueError, TypeError, CorporateActionCorruptError):
            continue
    if not snapshots:
        return {"state": "UNAVAILABLE_ACTION_SNAPSHOT"}
    snapshots.sort(key=lambda item: (item[0], item[1]))
    available = [item for item in snapshots if item[0] >= fifth_close]
    if not available:
        return {"state": "UNAVAILABLE_STALE_ACTION_SNAPSHOT"}
    observed = sorted(
        {
            event.event_digest_sha256
            for _, _, snapshot in available
            for event in snapshot.events
            if decision < event.effective_date <= end
        }
    )
    latest = available[-1]
    return {
        "state": "UNAVAILABLE_ACTION_IN_WINDOW"
        if observed
        else "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN",
        "snapshot_sha256": latest[1],
        "retrieved_at": latest[0].isoformat(),
        "observed_event_digests": observed,
    }
