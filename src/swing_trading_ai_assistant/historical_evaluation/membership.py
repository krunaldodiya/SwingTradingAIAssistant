"""Point-in-time Nifty universe membership evidence with explicit fallback."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Final, cast

SCHEMA: Final = "nifty-point-in-time-universe@v1"
SNAPSHOT_DIRECTORY: Final = Path("universe_snapshots") / "point-in-time"
POINT_IN_TIME: Final = "POINT_IN_TIME_SNAPSHOTS"
POINT_IN_TIME_THIRD_PARTY: Final = "POINT_IN_TIME_THIRD_PARTY_DERIVED"
CURRENT_BIASED: Final = "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED"


@dataclass(frozen=True, slots=True)
class MembershipSnapshot:
    effective_from: date
    effective_to: date
    members: frozenset[str]
    source: str
    retrieved_at: datetime
    identity_sha256: str
    evidence_quality: str

    def covers(self, session: date) -> bool:
        return self.effective_from <= session <= self.effective_to


@dataclass(frozen=True, slots=True)
class MembershipEvidence:
    basis: str
    snapshots: tuple[MembershipSnapshot, ...]
    reason: str | None = None
    identity_sha256: str | None = None
    quality: str | None = None

    def snapshot_for(self, session: date) -> MembershipSnapshot | None:
        for snapshot in self.snapshots:
            if snapshot.covers(session):
                return snapshot
        return None

    def is_member(self, symbol: str, session: date) -> bool | None:
        snapshot = self.snapshot_for(session)
        if snapshot is None:
            return None
        return symbol in snapshot.members


def _parse_snapshot(path: Path) -> MembershipSnapshot:
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict):
        raise ValueError("membership snapshot is invalid")
    value = cast(dict[str, object], payload)
    source = value.get("source")
    retrieved_at_raw = value.get("retrieved_at")
    members = value.get("members")
    member_list = cast(list[str], members) if isinstance(members, list) else []
    if (
        value.get("schema") != SCHEMA
        or not isinstance(source, str)
        or not source
        or not isinstance(retrieved_at_raw, str)
        or not member_list
        or any(not item for item in member_list)
        or len(set(member_list)) != len(member_list)
    ):
        raise ValueError("membership snapshot is invalid")
    retrieved_at = datetime.fromisoformat(retrieved_at_raw.replace("Z", "+00:00"))
    if retrieved_at.tzinfo is None:
        raise ValueError("membership snapshot time is invalid")
    return MembershipSnapshot(
        effective_from=date.fromisoformat(str(value.get("effective_from"))),
        effective_to=date.fromisoformat(str(value.get("effective_to"))),
        members=frozenset(member_list),
        source=source,
        retrieved_at=retrieved_at,
        identity_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        evidence_quality=str(value.get("evidence_quality") or "UNSPECIFIED"),
    )


def load_membership_evidence(  # noqa: C901 - explicit coverage validation
    storage_root: Path, *, start: date, end: date
) -> MembershipEvidence:
    """Load complete point-in-time coverage or return explicit current fallback."""
    if start > end:
        raise ValueError("membership window is invalid")
    directory = storage_root / SNAPSHOT_DIRECTORY
    if not directory.is_dir():
        return MembershipEvidence(
            basis=CURRENT_BIASED,
            snapshots=(),
            reason="NO_POINT_IN_TIME_SNAPSHOTS",
        )
    snapshots: list[MembershipSnapshot] = []
    try:
        for path in sorted(directory.glob("*.json")):
            snapshot = _parse_snapshot(path)
            if snapshot.effective_from > snapshot.effective_to:
                raise ValueError("membership snapshot window is invalid")
            snapshots.append(snapshot)
    except (OSError, ValueError, TypeError):
        return MembershipEvidence(
            basis=CURRENT_BIASED,
            snapshots=(),
            reason="POINT_IN_TIME_SNAPSHOTS_INVALID",
        )
    if not snapshots:
        return MembershipEvidence(
            basis=CURRENT_BIASED,
            snapshots=(),
            reason="NO_POINT_IN_TIME_SNAPSHOTS",
        )
    ordered = sorted(snapshots, key=lambda item: item.effective_from)
    cursor = start
    for snapshot in ordered:
        if snapshot.effective_to < cursor:
            continue
        if snapshot.effective_from > cursor:
            return MembershipEvidence(
                basis=CURRENT_BIASED,
                snapshots=tuple(ordered),
                reason="POINT_IN_TIME_COVERAGE_GAP",
            )
        cursor = snapshot.effective_to + timedelta(days=1)
        if cursor > end:
            break
    if cursor <= end:
        return MembershipEvidence(
            basis=CURRENT_BIASED,
            snapshots=tuple(ordered),
            reason="POINT_IN_TIME_COVERAGE_INCOMPLETE",
        )
    identity = hashlib.sha256(
        "\n".join(snapshot.identity_sha256 for snapshot in ordered).encode("ascii")
    ).hexdigest()
    quality = (
        "THIRD_PARTY_DERIVED"
        if any(
            snapshot.evidence_quality == "THIRD_PARTY_DERIVED" for snapshot in ordered
        )
        else None
    )
    return MembershipEvidence(
        basis=POINT_IN_TIME_THIRD_PARTY if quality else POINT_IN_TIME,
        snapshots=tuple(ordered),
        identity_sha256=identity,
        quality=quality,
    )
