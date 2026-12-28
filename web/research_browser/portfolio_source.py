"""Fail-closed read-only loader for the Phase 7D private portfolio snapshot."""

from __future__ import annotations

import re
from typing import Any

from .snapshot_source import (
    SnapshotLoadError,
    load_fixed_json_snapshot,
    optional_int,
    optional_number,
    require_code,
    require_iso_instant,
    require_list,
    require_mapping,
    require_string,
    require_symbol,
)

PORTFOLIO_SCHEMA = "portfolio-snapshot@v1"
PORTFOLIO_KEYS = (
    "schema",
    "classification",
    "as_of",
    "disclosure",
    "evidence_gate",
    "strategy_holdings",
    "external_holdings",
    "commitments",
    "stock_blockers",
    "withheld_quantities",
)
GATE_STATUSES = frozenset({"VERIFIED", "BLOCKED", "UNPROVEN", "UNAVAILABLE"})
QUANTITY_STATUSES = frozenset({"VERIFIED", "WITHHELD", "UNAVAILABLE"})
_SCOPES = frozenset({"STRATEGY", "EXTERNAL"})
_ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_SAFE_TOKEN_RE = re.compile(r"[A-Z0-9][A-Z0-9_]{0,31}\Z")
_LOT_RE = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,31}\Z")


def _require_enum(value: object, allowed: frozenset[str]) -> str:
    if type(value) is not str or value not in allowed:
        raise ValueError("invalid enum")
    return value


def _require_token(value: object, pattern: re.Pattern[str] = _SAFE_TOKEN_RE) -> str:
    if type(value) is not str or pattern.fullmatch(value) is None:
        raise ValueError("invalid token")
    return value


def _validate_blockers(value: object) -> list[str]:
    items = require_list(value, maximum=8)
    return [require_code(item) for item in items]


def _validate_quantity(
    quantity: object, quantity_status: object
) -> tuple[int | None, str]:
    status = _require_enum(quantity_status, QUANTITY_STATUSES)
    parsed = optional_int(quantity, minimum=0, maximum=1_000_000_000)
    if status == "VERIFIED" and parsed is None:
        raise ValueError("verified quantity required")
    if status != "VERIFIED" and parsed is not None:
        raise ValueError("withheld quantity must be null")
    return parsed, status


def _validate_evidence_gate(value: object) -> dict[str, Any]:
    gate = require_mapping(
        value,
        (
            "phase",
            "issue",
            "status",
            "label",
            "reason_code",
            "checked_at",
            "details",
        ),
    )
    if gate["phase"] != "PHASE_1" or gate["issue"] != "#561":
        raise ValueError("unexpected phase-1 evidence gate")
    details = require_list(gate["details"], maximum=20)
    return {
        "phase": "PHASE_1",
        "issue": "#561",
        "status": _require_enum(gate["status"], GATE_STATUSES),
        "label": require_string(gate["label"], maximum=300),
        "reason_code": require_code(gate["reason_code"]),
        "checked_at": require_iso_instant(gate["checked_at"]),
        "details": [require_string(item, maximum=500) for item in details],
    }


def _validate_strategy_holding(value: object) -> dict[str, Any]:
    row = require_mapping(
        value,
        (
            "symbol",
            "isin",
            "allocation",
            "quantity",
            "quantity_status",
            "avg_cost_inr",
            "market_value_inr",
            "unrealized_pnl_inr",
            "weight_percent",
            "gate_status",
            "blockers",
        ),
    )
    quantity, quantity_status = _validate_quantity(
        row["quantity"], row["quantity_status"]
    )
    isin = row["isin"]
    if type(isin) is not str or _ISIN_RE.fullmatch(isin) is None:
        raise ValueError("invalid ISIN")
    return {
        "symbol": require_symbol(row["symbol"]),
        "isin": isin,
        "allocation": _require_token(row["allocation"]),
        "quantity": quantity,
        "quantity_status": quantity_status,
        "avg_cost_inr": optional_number(row["avg_cost_inr"], minimum=0),
        "market_value_inr": optional_number(row["market_value_inr"], minimum=0),
        "unrealized_pnl_inr": optional_number(row["unrealized_pnl_inr"]),
        "weight_percent": optional_number(
            row["weight_percent"], minimum=0, maximum=100
        ),
        "gate_status": _require_enum(row["gate_status"], GATE_STATUSES),
        "blockers": _validate_blockers(row["blockers"]),
    }


def _validate_external_holding(value: object) -> dict[str, Any]:
    row = require_mapping(
        value,
        (
            "symbol",
            "lot_id",
            "ownership",
            "managed_by",
            "action",
            "status",
            "quantity",
            "quantity_status",
            "avg_cost_inr",
            "market_value_inr",
            "unrealized_pnl_inr",
            "note",
            "blockers",
        ),
    )
    if (
        row["ownership"] != "EXTERNAL"
        or row["managed_by"] != "EXTERNAL"
        or row["action"] != "HOLD_EXTERNAL"
        or row["status"] != "EXTERNAL_MANAGED"
    ):
        raise ValueError("unexpected external holding classification")
    quantity, quantity_status = _validate_quantity(
        row["quantity"], row["quantity_status"]
    )
    return {
        "symbol": require_symbol(row["symbol"]),
        "lot_id": _require_token(row["lot_id"], _LOT_RE),
        "ownership": "EXTERNAL",
        "managed_by": "EXTERNAL",
        "action": "HOLD_EXTERNAL",
        "status": "EXTERNAL_MANAGED",
        "quantity": quantity,
        "quantity_status": quantity_status,
        "avg_cost_inr": optional_number(row["avg_cost_inr"], minimum=0),
        "market_value_inr": optional_number(row["market_value_inr"], minimum=0),
        "unrealized_pnl_inr": optional_number(row["unrealized_pnl_inr"]),
        "note": require_string(row["note"], maximum=500),
        "blockers": _validate_blockers(row["blockers"]),
    }


def _validate_commitment(value: object) -> dict[str, Any]:
    row = require_mapping(
        value,
        (
            "kind",
            "ref_id",
            "symbol",
            "side",
            "quantity",
            "quantity_status",
            "status",
            "managed_by",
            "note",
        ),
    )
    if type(row["kind"]) is not str or row["kind"] not in {"GTT", "COMMITMENT"}:
        raise ValueError("invalid commitment kind")
    if type(row["side"]) is not str or row["side"] not in {"BUY", "SELL"}:
        raise ValueError("invalid commitment side")
    if type(row["managed_by"]) is not str or row["managed_by"] not in {
        "STRATEGY",
        "EXTERNAL",
    }:
        raise ValueError("invalid commitment manager")
    if type(row["status"]) is not str or row["status"] not in {
        "ACTIVE",
        "TRIGGERED",
        "EXTERNAL_UNVERIFIED",
        "UNKNOWN",
        "CANCELLED",
    }:
        raise ValueError("invalid commitment status")
    quantity, quantity_status = _validate_quantity(
        row["quantity"], row["quantity_status"]
    )
    return {
        "kind": row["kind"],
        "ref_id": _require_token(row["ref_id"], _LOT_RE),
        "symbol": require_symbol(row["symbol"]),
        "side": row["side"],
        "quantity": quantity,
        "quantity_status": quantity_status,
        "status": row["status"],
        "managed_by": row["managed_by"],
        "note": require_string(row["note"], maximum=500),
    }


def _validate_blocker(value: object) -> dict[str, Any]:
    row = require_mapping(
        value, ("symbol", "scope", "severity", "reason_code", "detail")
    )
    return {
        "symbol": require_symbol(row["symbol"]),
        "scope": _require_enum(row["scope"], _SCOPES),
        "severity": _require_enum(row["severity"], frozenset({"BLOCKER", "WARNING"})),
        "reason_code": require_code(row["reason_code"]),
        "detail": require_string(row["detail"], maximum=500),
    }


def _validate_withheld(value: object) -> dict[str, Any]:
    row = require_mapping(
        value, ("symbol", "scope", "reason_code", "detail", "quantity")
    )
    if row["quantity"] is not None:
        raise ValueError("withheld quantity must be null")
    return {
        "symbol": require_symbol(row["symbol"]),
        "scope": _require_enum(row["scope"], _SCOPES),
        "reason_code": require_code(row["reason_code"]),
        "detail": require_string(row["detail"], maximum=500),
        "quantity": None,
    }


def validate_portfolio_snapshot(value: object) -> dict[str, Any]:
    raw = require_mapping(value, PORTFOLIO_KEYS)
    if raw["schema"] != PORTFOLIO_SCHEMA:
        raise ValueError("unsupported portfolio schema")
    if type(raw["classification"]) is not str or raw["classification"] not in {
        "SANITIZED_SYNTHETIC_FIXTURE",
        "RETAINED_PRIVATE_SNAPSHOT",
    }:
        raise ValueError("invalid classification")
    if type(raw["disclosure"]) is not str or not 1 <= len(raw["disclosure"]) <= 1000:
        raise ValueError("invalid disclosure")
    strategy = [
        _validate_strategy_holding(item)
        for item in require_list(raw["strategy_holdings"], maximum=100)
    ]
    external = [
        _validate_external_holding(item)
        for item in require_list(raw["external_holdings"], maximum=100)
    ]
    commitments = [
        _validate_commitment(item)
        for item in require_list(raw["commitments"], maximum=100)
    ]
    blockers = [
        _validate_blocker(item)
        for item in require_list(raw["stock_blockers"], maximum=200)
    ]
    withheld = [
        _validate_withheld(item)
        for item in require_list(raw["withheld_quantities"], maximum=200)
    ]
    if len({row["symbol"] for row in strategy}) != len(strategy):
        raise ValueError("duplicate strategy symbol")
    if len({(row["symbol"], row["lot_id"]) for row in external}) != len(external):
        raise ValueError("duplicate external lot")
    if len({row["ref_id"] for row in commitments}) != len(commitments):
        raise ValueError("duplicate commitment ref")
    if len(
        {(row["symbol"], row["scope"], row["reason_code"]) for row in blockers}
    ) != len(blockers):
        raise ValueError("duplicate blocker")
    if len(
        {(row["symbol"], row["scope"], row["reason_code"]) for row in withheld}
    ) != len(withheld):
        raise ValueError("duplicate withheld row")
    return {
        "schema": PORTFOLIO_SCHEMA,
        "classification": raw["classification"],
        "as_of": require_iso_instant(raw["as_of"]),
        "disclosure": raw["disclosure"],
        "evidence_gate": _validate_evidence_gate(raw["evidence_gate"]),
        "strategy_holdings": strategy,
        "external_holdings": external,
        "commitments": commitments,
        "stock_blockers": blockers,
        "withheld_quantities": withheld,
    }


def load_portfolio_snapshot() -> dict[str, Any]:
    try:
        raw = load_fixed_json_snapshot(
            directory_setting="SWING_WEB_PORTFOLIO_DIR",
            filename="portfolio.json",
            max_bytes_setting="SWING_WEB_PORTFOLIO_MAX_BYTES",
            default_max_bytes=2_000_000,
            missing_code="NO_RETAINED_PORTFOLIO",
            malformed_code="MALFORMED_PORTFOLIO_SNAPSHOT",
            unavailable_code="UNAVAILABLE_PORTFOLIO_SNAPSHOT",
        )
        portfolio = validate_portfolio_snapshot(raw)
        if portfolio["evidence_gate"]["status"] != "VERIFIED":
            return {
                "status": "UNAVAILABLE",
                "reason": "PHASE1_GATE_NOT_VERIFIED",
                "portfolio": None,
            }
        return {"status": "AVAILABLE", "reason": None, "portfolio": portfolio}
    except (SnapshotLoadError, ValueError) as exc:
        reason = (
            exc.code
            if isinstance(exc, SnapshotLoadError)
            else "MALFORMED_PORTFOLIO_SNAPSHOT"
        )
        return {"status": "UNAVAILABLE", "reason": reason, "portfolio": None}


__all__ = [
    "PORTFOLIO_SCHEMA",
    "load_portfolio_snapshot",
    "validate_portfolio_snapshot",
]
