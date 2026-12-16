"""Append outcomes derived from already-admitted five-session evidence.

Callers must verify the identity, calendar, price and action source bytes before
constructing the typed evidence. This module does not admit external evidence.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import strategy_report
from .contracts import (
    FiveSessionOutcomeEvidenceV1,
    FiveSessionOutcomeRequestV1,
    calculate_five_session_outcome_v1,
)


def retain_outcome(
    directory: Path,
    retained: dict[str, Any],
    request: FiveSessionOutcomeRequestV1,
    evidence: FiveSessionOutcomeEvidenceV1,
) -> str:
    """Link one decision to an evidence-bound observation, without overwriting."""
    if (
        retained.get("schema") != "strategy-research-decision@v1"
        or retained.get("probability") is not None
    ):
        raise ValueError("invalid retained research decision")
    decision = retained["decision"]
    payload = dict(decision)
    digest = payload.pop("digest")
    if digest != strategy_report.seal(payload):
        raise ValueError("invalid decision digest")
    anchor = request.eligible_anchor
    if (
        anchor.symbol not in payload["research_watch"]
        or anchor.decision_session.trade_date.isoformat() != payload["session"]
    ):
        raise ValueError("outcome is not bound to decision")
    observed = datetime.fromisoformat(retained["observed_at"])
    if (
        observed.utcoffset() is None
        or observed < anchor.decision_cutoff
        or observed >= request.resolved_official_sessions.sessions[1].open_at
    ):
        raise ValueError("decision was not recorded before entry")
    if request.observation_cutoff > datetime.now(UTC):
        raise ValueError("observation cutoff is in the future")
    outcome = calculate_five_session_outcome_v1(request, evidence)
    record = {
        "schema": "verified-strategy-outcome@v1",
        "decision_digest": digest,
        "symbol": anchor.symbol,
        "decision_recorded_at": observed.isoformat(),
        "observation": json.loads(outcome.canonical_json_bytes()),
        "evidence": json.loads(outcome.evidence_canonical_json),
    }
    encoded = json.dumps(
        record, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    identity = hashlib.sha256(encoded).hexdigest()
    if directory.is_symlink() or directory.stat().st_uid != os.geteuid():
        raise ValueError("unsafe outcome directory")
    target = directory / f"{identity}.json"
    try:
        fd = os.open(
            target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
    except FileExistsError:
        if target.is_symlink() or target.read_bytes() != encoded:
            raise ValueError("conflicting outcome record") from None
        return identity
    with os.fdopen(fd, "wb") as file:
        file.write(encoded)
        file.flush()
        os.fsync(file.fileno())
    return identity
