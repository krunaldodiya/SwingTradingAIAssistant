"""Append fail-closed five-session research outcome availability records.

No outcome is scored until a separate corporate-action admission path exists.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TypeGuard, cast

from ..market_data import scan_decision_opportunity_grading as grade
from . import bounded_actions, outcome_evidence_adapter, strategy_report


def _symbols(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(
        isinstance(v, str) for v in cast(list[object], value)
    )


def _official_open(root: Path, calendar: grade._Calendar, day: date) -> datetime:  # pyright: ignore[reportPrivateUsage]  # Reuse the scanner’s evidence reader.
    """Resolve an agreed opening time from digest-verified calendar records."""
    openings: set[datetime] = set()
    for coverage in calendar.coverage:
        if (
            not coverage.covered_from <= day <= coverage.covered_to
            or not coverage.digest
        ):
            continue
        path = root / "calendar-schedules" / "sha256" / f"{coverage.digest}.json"
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != coverage.digest:
            raise ValueError("calendar digest mismatch")
        payload = json.loads(raw)
        for row in payload.get("sessions", []):
            if row.get("trade_date") == day.isoformat():
                value = datetime.fromisoformat(row["open_at"].replace("Z", "+00:00"))
                if value.utcoffset() is None:
                    raise ValueError("unaware official open")
                openings.add(value.astimezone(UTC))
    if len(openings) != 1:
        raise ValueError("official opening time unavailable or conflicting")
    return openings.pop()


def update(root: Path, directory: Path, as_of: date) -> int:  # noqa: C901 - explicit fail-closed evidence checks
    """Inspect retained decisions and append availability revisions without network."""
    journal = directory / "strategy-research-decisions"
    if not journal.is_dir() or journal.is_symlink():
        return 0
    calendar = grade._read_calendar(root)  # pyright: ignore[reportPrivateUsage]  # Reuse the scanner’s evidence reader.
    destination = directory / "strategy-research-outcomes"
    destination.mkdir(mode=0o700, exist_ok=True)
    if destination.is_symlink() or destination.stat().st_uid != os.geteuid():
        raise ValueError("unsafe outcomes directory")
    written = 0
    opening_cache: dict[date, datetime | None] = {}
    action_cache: dict[tuple[date, date], dict[str, Any] | None] = {}
    action_requests = 0
    paths = sorted(journal.glob("*.json"))
    if paths:
        offset = as_of.toordinal() % len(paths)
        paths = paths[offset:] + paths[:offset]
    for path in paths:
        if path.is_symlink() or path.stat().st_size > 1024 * 1024:
            continue
        try:
            retained = json.loads(path.read_bytes())
            snapshot = retained["decision"]
            payload: dict[str, Any] = dict(snapshot)
            digest = payload.pop("digest")
            if digest != path.stem or digest != strategy_report.seal(payload):
                continue
            observed = datetime.fromisoformat(retained["observed_at"])
            if observed.utcoffset() is None:
                continue
            decision_day = date.fromisoformat(payload["session"])
            names: object = payload["research_watch"]
            if not _symbols(names) or len(names) > 200 or len(set(names)) != len(names):
                continue
            available = tuple(
                d
                for d in grade._window_sessions(calendar, decision_day)  # pyright: ignore[reportPrivateUsage]
                if d <= as_of
            )
            symbol_evidence: dict[str, dict[str, Any]] | None = None
            if not available:
                state = "PENDING_FIVE_SESSIONS"
                source = None
            else:
                if available[0] not in opening_cache:
                    try:
                        opening_cache[available[0]] = _official_open(
                            root, calendar, available[0]
                        )
                    except (OSError, ValueError, KeyError, TypeError):
                        opening_cache[available[0]] = None
                next_open = opening_cache[available[0]]
                if next_open is None:
                    state = "UNAVAILABLE_OFFICIAL_OPEN"
                    source = None
                elif observed >= next_open:
                    state = "UNAVAILABLE_LATE_DECISION"
                    source = None
                elif len(available) < 5:
                    state = "PENDING_FIVE_SESSIONS"
                    source = None
                else:
                    try:
                        source = outcome_evidence_adapter.inspect_prices(
                            root,
                            tuple(names),
                            decision_day,
                            available[:5],
                            calendar.sessions[available[4]],
                        )
                    except (OSError, ValueError, KeyError, TypeError):
                        source = None
                    identity_data: dict[str, Any] = payload.get("identity_evidence", {})
                    if not isinstance(payload.get("identity_evidence"), dict):
                        identity_data = {}
                    identity_map_raw: object = (
                        identity_data.get("symbols", {})
                        if identity_data.get("status") == "VERIFIED_SAME_SESSION_SOURCE"
                        else {}
                    )
                    identity_map = (
                        cast(dict[str, str], identity_map_raw)
                        if isinstance(identity_map_raw, dict)
                        else {}
                    )
                    symbol_evidence = {}
                    bounded = None
                    can_check = source is not None and any(
                        isinstance(source.get(symbol), dict)
                        and source[symbol].get("isin") == identity_map.get(symbol)
                        and identity_map.get(symbol) is not None
                        for symbol in names
                    )
                    if can_check:
                        key = (available[0], available[4])
                        if key not in action_cache and action_requests < 3:
                            action_requests += 1
                            try:
                                action_cache[key] = bounded_actions.capture(root, *key)
                            except (OSError, ValueError, TypeError):
                                action_cache[key] = None
                        bounded = action_cache.get(key)
                    for symbol in names:
                        price = None if source is None else source.get(symbol)
                        if not isinstance(price, dict) or price.get(
                            "state", ""
                        ).startswith("UNAVAILABLE"):
                            symbol_evidence[symbol] = {
                                "state": "UNAVAILABLE_PRICE_EVIDENCE"
                            }
                        elif symbol not in identity_map:
                            symbol_evidence[symbol] = {
                                "state": "UNAVAILABLE_DECISION_IDENTITY"
                            }
                        elif price.get("isin") != identity_map[symbol]:
                            symbol_evidence[symbol] = {
                                "state": "UNAVAILABLE_IDENTITY_MISMATCH"
                            }
                        else:
                            action = outcome_evidence_adapter.inspect_actions(
                                root,
                                identity_map[symbol],
                                decision_day,
                                available[4],
                                calendar.sessions[available[4]],
                            )
                            matches = (
                                []
                                if bounded is None
                                else [
                                    row
                                    for row in bounded["rows"]
                                    if row.get("isin") == identity_map[symbol]
                                    or row.get("symbol") == symbol
                                ]
                            )
                            if matches:
                                action["state"] = "UNAVAILABLE_ACTION_IN_WINDOW"
                            symbol_evidence[symbol] = {
                                "state": action["state"],
                                "action_evidence": action,
                                "bounded_source_identity": None
                                if bounded is None
                                else bounded["identity"],
                                "bounded_completeness": "UNAVAILABLE"
                                if bounded is None
                                else bounded["manifest"]["completeness"],
                                "bounded_matching_rows": len(matches),
                            }
                    state = "UNAVAILABLE_PER_SYMBOL_EVIDENCE"

            record = {
                "schema": "strategy-outcome-availability@v1",
                "decision_digest": digest,
                "decision_session": str(decision_day),
                "window": [str(x) for x in available[:5]],
                "state": state,
                "price_revisions": source,
                "symbol_evidence": symbol_evidence,
                "outcomes": None,
            }
            encoded = json.dumps(
                record, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
            identity = hashlib.sha256(encoded).hexdigest()
            target = destination / f"{identity}.json"
            try:
                fd = os.open(
                    target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
                )
            except FileExistsError:
                continue
            with os.fdopen(fd, "w") as output:
                json.dump(
                    {
                        "identity": identity,
                        "observed_at": datetime.now(UTC).isoformat(),
                        "record": record,
                    },
                    output,
                    sort_keys=True,
                )
                output.flush()
                os.fsync(output.fileno())
            written += 1
        except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
            continue
    return written
