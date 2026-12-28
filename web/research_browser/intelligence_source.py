"""Fail-closed Phase 7F qualified intelligence and monitoring snapshot loaders."""

from __future__ import annotations

import re
from typing import Any

from .snapshot_source import (
    SnapshotLoadError,
    load_fixed_json_snapshot,
    require_bool,
    require_code,
    require_iso_instant,
    require_list,
    require_mapping,
    require_string,
)

INTELLIGENCE_SCHEMA = "intelligence-snapshot@v1"
MONITORING_SCHEMA = "monitoring-snapshot@v1"
_GATE_QUALIFICATIONS = {
    "events_news_conditions": "#571",
    "regime_signal_decay_monitoring": "#567",
}
_ALL_CAPABILITIES = frozenset(_GATE_QUALIFICATIONS) | {"general_research"}
_SAFE_ID = re.compile(r"[A-Z0-9][A-Z0-9_.:-]{0,63}\Z")
_ALERT_SEVERITIES = frozenset({"INFO", "WARNING", "CRITICAL"})
_MONITORING_STATUSES = frozenset({"OK", "WARNING", "STALE", "UNAVAILABLE"})

DEFAULT_INTELLIGENCE_GATES = (
    {
        "capability": "events_news_conditions",
        "qualification": "#571",
        "status": "UNAVAILABLE",
        "reason_code": "PHASE5_QUALIFICATION_UNAVAILABLE",
        "label": "Events, news and conditions (#571) are not qualified yet.",
        "detail": "Phase 4-5 qualification is unavailable by default; no qualified event/news evidence is displayed.",
    },
    {
        "capability": "regime_signal_decay_monitoring",
        "qualification": "#567",
        "status": "UNAVAILABLE",
        "reason_code": "PHASE5_QUALIFICATION_UNAVAILABLE",
        "label": "Regime and signal-decay monitoring (#567) is not qualified yet.",
        "detail": "Monitoring remains unavailable by default until Phases 4-5 qualify it.",
    },
)
DEFAULT_MONITORING_GATE = {
    "capability": "regime_signal_decay_monitoring",
    "qualification": "#567",
    "status": "UNAVAILABLE",
    "reason_code": "PHASE5_QUALIFICATION_UNAVAILABLE",
    "label": "Regime and signal-decay monitoring (#567) is not qualified yet.",
    "detail": "Monitoring statuses stay unavailable by default until Phases 4-5 qualify them.",
}


def _require_id(value: object) -> str:
    if type(value) is not str or _SAFE_ID.fullmatch(value) is None:
        raise ValueError("invalid identifier")
    return value


def _default_gates() -> list[dict[str, Any]]:
    return [dict(item) for item in DEFAULT_INTELLIGENCE_GATES]


def _default_monitoring_gate() -> dict[str, Any]:
    return dict(DEFAULT_MONITORING_GATE)


def _validate_gate(value: object) -> dict[str, Any]:
    row = require_mapping(
        value,
        ("capability", "qualification", "status", "reason_code", "label", "detail"),
    )
    capability = row["capability"]
    if type(capability) is not str or capability not in _GATE_QUALIFICATIONS:
        raise ValueError("unsupported capability")
    if row["qualification"] != _GATE_QUALIFICATIONS[capability]:
        raise ValueError("qualification mismatch")
    status = row["status"]
    if type(status) is not str or status not in {"QUALIFIED", "UNAVAILABLE"}:
        raise ValueError("invalid gate status")
    return {
        "capability": capability,
        "qualification": _GATE_QUALIFICATIONS[capability],
        "status": status,
        "reason_code": require_code(row["reason_code"]),
        "label": require_string(row["label"], maximum=300),
        "detail": require_string(row["detail"], maximum=500),
    }


def _validate_gates(value: object) -> list[dict[str, Any]]:
    gates = [_validate_gate(item) for item in require_list(value, maximum=8)]
    if {item["capability"] for item in gates} != set(_GATE_QUALIFICATIONS) or len(
        gates
    ) != len(_GATE_QUALIFICATIONS):
        raise ValueError("both qualification gates are required")
    gates.sort(key=lambda item: item["capability"])
    return gates


def _gate_qualified(gates: list[dict[str, Any]], capability: str) -> bool:
    if capability == "general_research":
        return True
    for gate in gates:
        if gate["capability"] == capability:
            return gate["status"] == "QUALIFIED"
    return False


def _validate_evidence(
    value: object, gates: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    rows = require_list(value, maximum=200)
    kept: list[dict[str, Any]] = []
    withheld = 0
    for item in rows:
        row = require_mapping(
            item,
            (
                "id",
                "capability",
                "title",
                "summary",
                "observed_at",
                "source_label",
                "qualified",
            ),
        )
        capability = row["capability"]
        if type(capability) is not str or capability not in _ALL_CAPABILITIES:
            raise ValueError("invalid capability")
        parsed = {
            "id": _require_id(row["id"]),
            "capability": capability,
            "title": require_string(row["title"], maximum=200),
            "summary": require_string(row["summary"], maximum=1000),
            "observed_at": require_iso_instant(row["observed_at"]),
            "source_label": require_string(row["source_label"], maximum=200),
            "qualified": require_bool(row["qualified"]),
        }
        if parsed["qualified"] and _gate_qualified(gates, capability):
            kept.append(parsed)
        else:
            withheld += 1
    return kept, withheld


def _validate_explanations(
    value: object, gates: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    rows = require_list(value, maximum=200)
    kept: list[dict[str, Any]] = []
    withheld = 0
    for item in rows:
        row = require_mapping(
            item,
            ("id", "capability", "topic", "explanation", "evidence_refs", "qualified"),
        )
        capability = row["capability"]
        if type(capability) is not str or capability not in _ALL_CAPABILITIES:
            raise ValueError("invalid capability")
        refs = require_list(row["evidence_refs"], maximum=20)
        parsed = {
            "id": _require_id(row["id"]),
            "capability": capability,
            "topic": require_string(row["topic"], maximum=200),
            "explanation": require_string(row["explanation"], maximum=1000),
            "evidence_refs": [_require_id(ref) for ref in refs],
            "qualified": require_bool(row["qualified"]),
        }
        if parsed["qualified"] and _gate_qualified(gates, capability):
            kept.append(parsed)
        else:
            withheld += 1
    return kept, withheld


def _validate_alerts(
    value: object, gates: list[dict[str, Any]] | None
) -> tuple[list[dict[str, Any]], int]:
    rows = require_list(value, maximum=200)
    kept: list[dict[str, Any]] = []
    withheld = 0
    for item in rows:
        row = require_mapping(
            item,
            ("id", "severity", "title", "detail", "observed_at", "qualified")
            + (("capability",) if gates is not None else ()),
        )
        severity = row["severity"]
        if type(severity) is not str or severity not in _ALERT_SEVERITIES:
            raise ValueError("invalid alert severity")
        if gates is not None:
            capability = row["capability"]
            if type(capability) is not str or capability not in _ALL_CAPABILITIES:
                raise ValueError("invalid capability")
            allowed = _gate_qualified(gates, capability)
        else:
            capability = None
            allowed = True
        parsed: dict[str, Any] = {
            "id": _require_id(row["id"]),
            "severity": severity,
            "title": require_string(row["title"], maximum=200),
            "detail": require_string(row["detail"], maximum=1000),
            "observed_at": require_iso_instant(row["observed_at"]),
            "qualified": require_bool(row["qualified"]),
        }
        if capability is not None:
            parsed["capability"] = capability
        if parsed["qualified"] and allowed:
            kept.append(parsed)
        else:
            withheld += 1
    return kept, withheld


def validate_intelligence_snapshot(value: object) -> dict[str, Any]:
    raw = require_mapping(
        value,
        (
            "schema",
            "classification",
            "as_of",
            "disclosure",
            "gates",
            "evidence",
            "alternative_explanations",
            "alerts",
        ),
    )
    if raw["schema"] != INTELLIGENCE_SCHEMA:
        raise ValueError("unsupported intelligence schema")
    if type(raw["classification"]) is not str or raw["classification"] not in {
        "SANITIZED_SYNTHETIC_FIXTURE",
        "RETAINED_QUALIFIED_SNAPSHOT",
    }:
        raise ValueError("invalid classification")
    gates = _validate_gates(raw["gates"])
    evidence, withheld_evidence = _validate_evidence(raw["evidence"], gates)
    explanations, withheld_explanations = _validate_explanations(
        raw["alternative_explanations"], gates
    )
    alerts, withheld_alerts = _validate_alerts(raw["alerts"], gates)
    return {
        "schema": INTELLIGENCE_SCHEMA,
        "classification": raw["classification"],
        "as_of": require_iso_instant(raw["as_of"]),
        "disclosure": require_string(raw["disclosure"], maximum=1000),
        "gates": gates,
        "evidence": evidence,
        "alternative_explanations": explanations,
        "alerts": alerts,
        "withheld_counts": {
            "evidence": withheld_evidence,
            "alternative_explanations": withheld_explanations,
            "alerts": withheld_alerts,
        },
    }


def validate_monitoring_snapshot(value: object) -> dict[str, Any]:
    raw = require_mapping(
        value,
        (
            "schema",
            "classification",
            "as_of",
            "disclosure",
            "gate",
            "statuses",
            "alerts",
        ),
    )
    if raw["schema"] != MONITORING_SCHEMA:
        raise ValueError("unsupported monitoring schema")
    if type(raw["classification"]) is not str or raw["classification"] not in {
        "SANITIZED_SYNTHETIC_FIXTURE",
        "RETAINED_QUALIFIED_SNAPSHOT",
    }:
        raise ValueError("invalid classification")
    gate = _validate_gate(raw["gate"])
    if gate["capability"] != "regime_signal_decay_monitoring":
        raise ValueError("monitoring gate must cover #567")
    gate_ready = gate["status"] == "QUALIFIED"
    statuses: list[dict[str, Any]] = []
    withheld_statuses = 0
    for item in require_list(raw["statuses"], maximum=200):
        row = require_mapping(
            item, ("id", "name", "status", "observed_at", "detail", "qualified")
        )
        status = row["status"]
        if type(status) is not str or status not in _MONITORING_STATUSES:
            raise ValueError("invalid monitoring status")
        parsed_status = {
            "id": _require_id(row["id"]),
            "name": require_string(row["name"], maximum=200),
            "status": status,
            "observed_at": require_iso_instant(row["observed_at"]),
            "detail": require_string(row["detail"], maximum=1000),
            "qualified": require_bool(row["qualified"]),
        }
        if parsed_status["qualified"] and gate_ready:
            statuses.append(parsed_status)
        else:
            withheld_statuses += 1
    alerts, withheld_alerts = _validate_alerts(raw["alerts"], None)
    if not gate_ready:
        withheld_alerts += len(alerts)
        alerts = []
    return {
        "schema": MONITORING_SCHEMA,
        "classification": raw["classification"],
        "as_of": require_iso_instant(raw["as_of"]),
        "disclosure": require_string(raw["disclosure"], maximum=1000),
        "gate": gate,
        "statuses": statuses,
        "alerts": alerts,
        "withheld_counts": {
            "statuses": withheld_statuses,
            "alerts": withheld_alerts,
        },
    }


def load_intelligence_snapshot() -> dict[str, Any]:
    try:
        raw = load_fixed_json_snapshot(
            directory_setting="SWING_WEB_INTELLIGENCE_DIR",
            filename="intelligence.json",
            max_bytes_setting="SWING_WEB_INTELLIGENCE_MAX_BYTES",
            default_max_bytes=2_000_000,
            missing_code="NO_RETAINED_INTELLIGENCE",
            malformed_code="MALFORMED_INTELLIGENCE_SNAPSHOT",
            unavailable_code="UNAVAILABLE_INTELLIGENCE_SNAPSHOT",
        )
        snapshot = validate_intelligence_snapshot(raw)
        return {
            "status": "AVAILABLE",
            "reason": None,
            "snapshot": snapshot,
            "gates": snapshot["gates"],
        }
    except (SnapshotLoadError, ValueError) as exc:
        reason = (
            exc.code
            if isinstance(exc, SnapshotLoadError)
            else "MALFORMED_INTELLIGENCE_SNAPSHOT"
        )
        return {
            "status": "UNAVAILABLE",
            "reason": reason,
            "snapshot": None,
            "gates": _default_gates(),
        }


def load_monitoring_snapshot() -> dict[str, Any]:
    try:
        raw = load_fixed_json_snapshot(
            directory_setting="SWING_WEB_INTELLIGENCE_DIR",
            filename="monitoring.json",
            max_bytes_setting="SWING_WEB_INTELLIGENCE_MAX_BYTES",
            default_max_bytes=2_000_000,
            missing_code="NO_RETAINED_MONITORING",
            malformed_code="MALFORMED_MONITORING_SNAPSHOT",
            unavailable_code="UNAVAILABLE_MONITORING_SNAPSHOT",
        )
        snapshot = validate_monitoring_snapshot(raw)
        return {
            "status": "AVAILABLE",
            "reason": None,
            "snapshot": snapshot,
            "gates": [snapshot["gate"]],
        }
    except (SnapshotLoadError, ValueError) as exc:
        reason = (
            exc.code
            if isinstance(exc, SnapshotLoadError)
            else "MALFORMED_MONITORING_SNAPSHOT"
        )
        return {
            "status": "UNAVAILABLE",
            "reason": reason,
            "snapshot": None,
            "gates": [_default_monitoring_gate()],
        }


__all__ = [
    "DEFAULT_INTELLIGENCE_GATES",
    "DEFAULT_MONITORING_GATE",
    "INTELLIGENCE_SCHEMA",
    "MONITORING_SCHEMA",
    "load_intelligence_snapshot",
    "load_monitoring_snapshot",
    "validate_intelligence_snapshot",
    "validate_monitoring_snapshot",
]
