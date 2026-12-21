"""Verified 4-session Selective Sizing portfolio review and manual basket preparation.

Research-only, read-only and manual.  This module never places, modifies or cancels a
broker order, never writes an order file and never persists broker credentials or raw
broker payloads.  Private ledger files are explicit caller-supplied paths.
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_CEILING, Decimal
from math import isfinite
from pathlib import Path
from statistics import stdev
from typing import Any
from zoneinfo import ZoneInfo

import delivery_bear_hold
import delivery_costs
import delivery_full_target
import delivery_sideways_exposure as sideways
import portfolio_research as research
import rotation

from swing_trading_ai_assistant.portfolio.accounts import (
    identity_matches,
    list_accounts,
)
from swing_trading_ai_assistant.portfolio.brokers import open_connector
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

IST = ZoneInfo("Asia/Kolkata")
PHASES = (0, 5, 10, 15)
PHASE_KEYS = tuple(str(p) for p in PHASES)
POLICY_VERSION = "nifty500-selective-sizing-rotation4@2026-12-21"
TARIFF_VERSION = delivery_costs.TARIFF
LEDGER_SCHEMA = "rotation4-readiness-ledger@v1"
REPORT_SCHEMA = "rotation4-readiness-report@v1"
MAX_TARGETS = 10
MAX_PER_INDUSTRY = 2
TICK_PAISE = 5
TICK = Decimal("0.05")
LIMIT_BUFFER = Decimal("0.03")
INCUMBENT_BUFFER = Decimal("0.02")
PARTICIPATION = Decimal("0.005")
STRESS_BPS_BY_COST = {25: 0, 50: 25}
SECONDARY_COVERAGE = "SECONDARY_COVERAGE_UNVERIFIED"
DEFAULT_OPENING_CASH_PAISE = 100_000_000
CLEAR_ACTION = "ACTION_COVERAGE_VERIFIED"
QUOTE_MAX_AGE = timedelta(minutes=15)
TERMINAL_ORDER_STATES = {"REJECTED", "CANCELLED", "COMPLETE", "FILLED", "EXPIRED"}
ACTIVE_RULE_STATES = {
    "ACTIVE",
    "OPEN",
    "PENDING",
    "TRIGGERED",
    "OCO",
    "GTT",
    "AWAITING",
}


class ReadinessError(ValueError):
    """Typed fail-closed validation error for the review and ledger."""

    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(f"{code}: {message}" if message else code)


def _now_aware(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ReadinessError("INVALID_TIMESTAMP", f"{label} must be timezone-aware")
    return value


def _iso_parse(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ReadinessError("INVALID_TIMESTAMP", label) from exc
    return _now_aware(parsed, label)


def _date_parse(value: str, label: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ReadinessError("INVALID_DATE", label) from exc
    if str(parsed) != value:
        raise ReadinessError("INVALID_DATE", label)
    return parsed


def _int_paise(value: Any, label: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ReadinessError(
            "INVALID_PAISE", f"{label} must be an integer paise >= {minimum}"
        )
    return value


def format_inr(paise: int | None) -> str:
    if paise is None:
        return "-"
    sign = "-" if paise < 0 else ""
    amount = abs(paise) // 100
    fraction = abs(paise) % 100
    text = str(amount)
    if len(text) > 3:
        head, tail = text[:-3], text[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        text = ",".join((*groups, tail))
    return f"{sign}₹{text}.{fraction:02d}"


def canonical_digest(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
            allow_nan=False,
        ).encode()
    ).hexdigest()


def valid_isin(code: Any) -> bool:
    if not isinstance(code, str) or not re.fullmatch(r"IN[E9][A-Z0-9]{9}", code):
        return False
    digits = []
    for char in code:
        if char.isdigit():
            digits.append(int(char))
        else:
            value = ord(char) - 55
            digits.extend((value // 10, value % 10))
    total = 0
    for index, original in enumerate(reversed(digits)):
        value = original * 2 if index % 2 else original
        if value > 9:
            value -= 9
        total += value
    return total % 10 == 0


def issuer_key(code: Any) -> str | None:
    if not valid_isin(code):
        return None
    return str(code)[3:7]


@dataclass(frozen=True)
class Security:
    symbol: str
    isin: str
    industry: str
    exchange: str = "NSE"
    series: str = "EQ"


def _validate_security(security: Security) -> None:
    if (
        not isinstance(security.symbol, str)
        or not security.symbol
        or security.symbol != security.symbol.strip().upper()
        or not valid_isin(security.isin)
        or not isinstance(security.industry, str)
        or not security.industry.strip()
        or security.exchange != "NSE"
        or security.series != "EQ"
    ):
        raise ReadinessError("INVALID_SECURITY", str(security))


# ---------------------------------------------------------------------------
# Read-only broker snapshot and delivery-cash verification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SectionRead:
    """One broker read with an explicit confirmed-empty vs failure state."""

    status: str  # OK, CONFIRMED_EMPTY, NULL, FAILED, TRUNCATED
    rows: tuple[Mapping[str, Any], ...] = ()
    limitation: str | None = None
    pagination_complete: bool = True


@dataclass(frozen=True)
class FundsSnapshot:
    provider_status: str = "OK"  # OK, CONFIRMED_EMPTY, NULL, FAILED, TRUNCATED
    available_paise: int = 0
    net_paise: int = 0
    utilised_payout_paise: int | None = None
    payout_status: str = (
        "NONE"  # NONE, PENDING, COMPLETED, CANCELLED, CONFLICT, UNKNOWN
    )
    payout_resolved: bool = False
    payout_reference: str | None = None
    unsettled_credit_paise: int = 0
    blocked_paise: int = 0
    reservation_paise: int = 0
    borrowed_paise: int = 0
    collateral_paise: int = 0
    semantics: Mapping[str, bool] | None = None
    observed_at: str | None = None
    statement_reference: str | None = None
    failure_code: str | None = None


@dataclass(frozen=True)
class BrokerSnapshot:
    account_id: str
    observed_at: datetime
    funds: FundsSnapshot
    holdings: SectionRead
    positions: SectionRead
    orders: SectionRead
    trades: SectionRead
    gtts: SectionRead
    returned_account_ids: tuple[str, ...] = ()

    def digest(self) -> str:
        return canonical_digest(
            {
                "account_id": self.account_id,
                "observed_at": self.observed_at.isoformat(),
                "funds": self.funds.__dict__,
                "sections": {
                    name: {
                        "status": section.status,
                        "rows": section.rows,
                        "limitation": section.limitation,
                        "pagination_complete": section.pagination_complete,
                    }
                    for name, section in _snapshot_sections(self).items()
                },
            }
        )


def _snapshot_sections(snapshot: BrokerSnapshot) -> dict[str, SectionRead]:
    return {
        "holdings": snapshot.holdings,
        "positions": snapshot.positions,
        "orders": snapshot.orders,
        "trades": snapshot.trades,
        "gtts": snapshot.gtts,
    }


_SEMANTICS_KEYS = (
    "available_includes_unsettled_credits",
    "available_includes_blocked",
    "available_includes_reservations",
    "available_includes_borrowings",
    "available_includes_collateral",
)


def verify_delivery_cash(funds: FundsSnapshot) -> dict[str, Any]:  # noqa: C901
    """Verify usable delivery cash.  Unknown payout or semantics fail closed."""
    blockers: list[str] = []
    notes: list[str] = []
    if funds.provider_status != "OK":
        blockers.append(f"FUNDS_PROVIDER_{funds.provider_status}")
    for label, value in (
        ("available", funds.available_paise),
        ("net", funds.net_paise),
        ("unsettled_credit", funds.unsettled_credit_paise),
        ("blocked", funds.blocked_paise),
        ("reservation", funds.reservation_paise),
        ("borrowed", funds.borrowed_paise),
        ("collateral", funds.collateral_paise),
    ):
        if type(value) is not int or value < 0:
            blockers.append(f"INVALID_FUNDS_{label.upper()}")
    if funds.utilised_payout_paise is None:
        blockers.append("PAYOUT_FIELD_MISSING")
    elif (
        type(funds.utilised_payout_paise) is not int or funds.utilised_payout_paise < 0
    ):
        blockers.append("INVALID_PAYOUT_FIELD")
    if funds.payout_status != "NONE" or (funds.utilised_payout_paise not in (0, None)):
        if not (
            funds.payout_status in {"COMPLETED", "CANCELLED"}
            and funds.payout_resolved is True
            and isinstance(funds.payout_reference, str)
            and bool(funds.payout_reference.strip())
        ):
            blockers.append("PAYOUT_AMBIGUOUS")
        else:
            notes.append("payout_resolved_already_reflected_in_reported_fields")
    semantics = funds.semantics
    if (
        not isinstance(semantics, Mapping)
        or set(semantics) != set(_SEMANTICS_KEYS)
        or any(type(semantics[key]) is not bool for key in _SEMANTICS_KEYS)
    ):
        blockers.append("FUNDS_SEMANTICS_UNVERIFIED")
        semantics = {}
    if not funds.observed_at or not isinstance(funds.observed_at, str):
        blockers.append("FUNDS_OBSERVATION_TIME_MISSING")
    else:
        try:
            _iso_parse(funds.observed_at, "funds observed_at")
        except ReadinessError:
            blockers.append("FUNDS_OBSERVATION_TIME_INVALID")
    ceiling = max(0, min(funds.available_paise, funds.net_paise))
    deductions: dict[str, int] = {}
    component_values = {
        "available_includes_unsettled_credits": funds.unsettled_credit_paise,
        "available_includes_blocked": funds.blocked_paise,
        "available_includes_reservations": funds.reservation_paise,
        "available_includes_borrowings": funds.borrowed_paise,
        "available_includes_collateral": funds.collateral_paise,
    }
    deductions = {
        key: amount
        for key, amount in component_values.items()
        if semantics.get(key) is True and type(amount) is int and amount > 0
    }
    usable = ceiling - sum(deductions.values())
    if usable < 0:
        blockers.append("NEGATIVE_USABLE_CASH")
    checklist = [
        {
            "check": "funds_available_vs_net",
            "status": "PASS" if not blockers else "BLOCKED",
            "source": "registered read-only broker funds",
            "observed_at": funds.observed_at,
            "effect": "usable cash is minimum of available and net less documented included exclusions",
            "resolution": "provide coherent dated broker funds semantics",
        },
        {
            "check": "payout_semantics",
            "status": "PASS"
            if "PAYOUT_AMBIGUOUS" not in blockers
            and "PAYOUT_FIELD_MISSING" not in blockers
            else "BLOCKED",
            "source": "funds payout field and dated broker confirmation",
            "observed_at": funds.observed_at,
            "effect": "unknown or nonzero unresolved payout blocks verified delivery cash",
            "resolution": "dated broker payout statement or documented zero payout semantics",
        },
    ]
    return {
        "status": "VERIFIED" if not blockers else "BLOCKED",
        "blockers": sorted(set(blockers)),
        "usable_paise": usable if not blockers else None,
        "ceiling_paise": ceiling,
        "deductions_paise": deductions,
        "notes": notes,
        "checklist": checklist,
    }


def verify_snapshot(  # noqa: C901
    snapshot: BrokerSnapshot, expected_account_id: str | None = None
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    if not isinstance(snapshot.account_id, str) or not snapshot.account_id.strip():
        blockers.append("ACCOUNT_ID_MISSING")
    if expected_account_id is not None and snapshot.account_id != expected_account_id:
        blockers.append("ACCOUNT_MISMATCH")
    if any(
        returned != snapshot.account_id for returned in snapshot.returned_account_ids
    ):
        blockers.append("RETURNED_ACCOUNT_MISMATCH")
    _now_aware(snapshot.observed_at, "snapshot observed_at")
    sections = _snapshot_sections(snapshot)
    confirmed_empty: dict[str, bool] = {}
    for name, section in sections.items():
        if section.status not in {
            "OK",
            "CONFIRMED_EMPTY",
            "NULL",
            "FAILED",
            "TRUNCATED",
        }:
            blockers.append(f"SECTION_STATUS_INVALID_{name.upper()}")
        if section.status in {"NULL", "FAILED", "TRUNCATED"}:
            blockers.append(f"SECTION_{section.status}_{name.upper()}")
        if not section.pagination_complete:
            blockers.append(f"PAGINATION_INCOMPLETE_{name.upper()}")
        if section.status == "CONFIRMED_EMPTY" and section.rows:
            blockers.append(f"EMPTY_SECTION_HAS_ROWS_{name.upper()}")
        if section.limitation:
            blockers.append(str(section.limitation))
        confirmed_empty[name] = section.status == "CONFIRMED_EMPTY"
    cash = verify_delivery_cash(snapshot.funds)
    blockers.extend(cash["blockers"])
    holdings = [dict(row) for row in snapshot.holdings.rows]
    holdings_by_symbol: dict[str, dict[str, Any]] = {}
    holdings_by_isin: dict[str, str] = {}
    holdings_total = 0
    for row in holdings:
        symbol = row.get("symbol")
        isin = row.get("isin")
        settled = row.get("settled_shares")
        unsettled = row.get("unsettled_shares", 0)
        if (
            not isinstance(symbol, str)
            or not symbol
            or not valid_isin(isin)
            or type(settled) is not int
            or settled < 0
            or type(unsettled) is not int
            or unsettled < 1 - 1
        ):
            blockers.append("INVALID_HOLDING_ROW")
            continue
        if symbol in holdings_by_symbol or isin in holdings_by_isin:
            blockers.append("HOLDING_IDENTITY_CONFLICT")
            continue
        holdings_by_symbol[symbol] = row
        holdings_by_isin[str(isin)] = symbol
        holdings_total += settled
    flags: dict[str, set[str]] = defaultdict(set)
    for row in holdings:
        symbol = str(row.get("symbol", ""))
        if row.get("settled_shares", 0) == 0:
            flags[symbol].add("zero_balance")
        if row.get("unsettled_shares", 0) > 0:
            flags[symbol].add("unsettled")
        if row.get("settled_shares", 0) == 0 and row.get("unsettled_shares", 0) > 0:
            flags[symbol].add("unsettled_only")
    for row in snapshot.positions.rows:
        if row.get("quantity", 0):
            flags[str(row.get("symbol", ""))].add("position")
        if (
            row.get("exchange") not in (None, "NSE")
            or row.get("symbol")
            and not str(row.get("symbol")).endswith("-EQ")
        ):
            flags[str(row.get("symbol", ""))].add("identity_unverified")
    trade_ids: set[str] = set()
    order_ids: set[str] = set()
    for row in snapshot.orders.rows:
        order_id = str(row.get("order_id", ""))
        if not order_id or order_id in order_ids:
            blockers.append("DUPLICATE_OR_INVALID_ORDER_ID")
        order_ids.add(order_id)
        status = str(row.get("status") or "").upper()
        pending = row.get("pending_quantity", 0)
        if status not in TERMINAL_ORDER_STATES or pending > 0:
            flag = str(row.get("symbol", ""))
            flags[flag].add("open_order")
            if str(row.get("side", "")).upper() == "BUY":
                flags[flag].add("contingent_cash")
    for row in snapshot.trades.rows:
        trade_id = str(row.get("trade_id", ""))
        if not trade_id or trade_id in trade_ids:
            blockers.append("DUPLICATE_OR_INVALID_TRADE_ID")
        trade_ids.add(trade_id)
        if row.get("order_id") not in order_ids:
            blockers.append("TRADE_WITHOUT_ORDER")
        flags[str(row.get("symbol", ""))].add("recent_fill")
    active_gtts = 0
    for row in snapshot.gtts.rows:
        rule_id = str(row.get("rule_id", ""))
        if not rule_id:
            blockers.append("INVALID_GTT_ID")
        status = str(row.get("status") or "").upper()
        if not status:
            blockers.append("GTT_STATUS_UNAVAILABLE")
        if status in ACTIVE_RULE_STATES or row.get("active") is True:
            active_gtts += 1
            symbol = str(row.get("symbol", ""))
            flags[symbol].add("standing_instruction")
            if str(row.get("side", "")).upper() != "SELL":
                flags[symbol].add("contingent_cash")
    for labels in flags.values():
        blockers.extend(
            reason.upper()
            for reason in (
                "open_order",
                "contingent_cash",
                "standing_instruction",
                "identity_unverified",
                "unsettled",
            )
            if reason in labels and reason != "unsettled"
        )
    checklist = [
        {
            "check": "sections_confirmed_or_failed_distinctly",
            "status": "PASS"
            if not any("SECTION_" in b or "PAGINATION" in b for b in blockers)
            else "BLOCKED",
            "source": "registered read-only adapter sections",
            "resolution": "retry bounded transient failures; confirm empty explicitly",
        },
        {
            "check": "open_orders_and_gtt",
            "status": "PASS"
            if active_gtts == 0
            and not any("ORDER" in b or "GTT" in b for b in blockers)
            else "BLOCKED",
            "source": "orders, trades, positions, GTT list and detail",
            "resolution": "authoritative final state or dated broker confirmation",
        },
    ]
    return {
        "status": "VERIFIED" if not blockers else "BLOCKED",
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "flags": {key: sorted(value) for key, value in sorted(flags.items())},
        "holdings_by_symbol": holdings_by_symbol,
        "holdings_by_isin": holdings_by_isin,
        "confirmed_empty": confirmed_empty,
        "active_gtt_count": active_gtts,
        "cash": cash,
        "short_holdings_total": holdings_total,
        "checklist": checklist + cash["checklist"],
    }


# ---------------------------------------------------------------------------
# Ownership, opening inventory and persistent rotation ledger
# ---------------------------------------------------------------------------


def split_opening_cash(total_paise: int) -> dict[str, int]:
    total = _int_paise(total_paise, "opening cash")
    base, remainder = divmod(total, len(PHASES))
    return {
        key: base + (1 if index < remainder else 0)
        for index, key in enumerate(PHASE_KEYS)
    }


def _proposal_payload(
    account_id: str,
    opening_session: str,
    policy_version: str,
    cash_verification: Mapping[str, Any],
    holdings: Sequence[Mapping[str, Any]],
    strategy_assignments: Sequence[Mapping[str, Any]],
    external_holdings: Sequence[Mapping[str, Any]],
    external_gtts: Sequence[Mapping[str, Any]],
    ambiguous_holdings: Sequence[Mapping[str, Any]],
    source_receipts: Sequence[str],
) -> dict[str, Any]:
    return {
        "schema": "rotation4-opening-proposal@v1",
        "account_id": account_id,
        "opening_session": opening_session,
        "policy_version": policy_version,
        "opening_cash_paise": cash_verification.get("usable_paise"),
        "allocations_paise": split_opening_cash(cash_verification["usable_paise"])
        if cash_verification.get("usable_paise") is not None
        else None,
        "broker_holdings": [dict(row) for row in holdings],
        "strategy_assignments": [dict(row) for row in strategy_assignments],
        "external_holdings": [dict(row) for row in external_holdings],
        "external_gtts": [dict(row) for row in external_gtts],
        "ambiguous_holdings": [dict(row) for row in ambiguous_holdings],
        "source_receipts": list(source_receipts),
        "cash_verification": dict(cash_verification),
        "status": "AWAITING_OWNER_CONFIRMATION"
        if cash_verification.get("usable_paise") is not None and not ambiguous_holdings
        else "BLOCKED",
    }


def propose_opening_inventory(  # noqa: C901
    *,
    account_id: str,
    opening_session: str,
    snapshot: BrokerSnapshot,
    expected_account_id: str | None = None,
    strategy_assignments: Sequence[Mapping[str, Any]] = (),
    external_holdings: Sequence[Mapping[str, Any]] = (),
    external_gtts: Sequence[Mapping[str, Any]] = (),
    ambiguous_fills: Sequence[Mapping[str, Any]] = (),
    source_receipts: Sequence[str] = (),
    policy_version: str = POLICY_VERSION,
) -> dict[str, Any]:
    """Propose the one-time opening inventory for owner confirmation."""
    _date_parse(opening_session, "opening_session")
    snapshot_check = verify_snapshot(snapshot, expected_account_id or account_id)
    blockers = list(snapshot_check["blockers"])
    if not source_receipts:
        blockers.append("SOURCE_RECEIPTS_MISSING")
    assignments: list[dict[str, Any]] = []
    assigned_by_symbol: Counter[str] = Counter()
    seen_lots: set[str] = set()
    valid_isins = set(snapshot_check["holdings_by_isin"])
    for raw in strategy_assignments:
        lot_id = raw.get("lot_id")
        symbol = raw.get("symbol")
        isin = raw.get("isin")
        allocation = str(raw.get("allocation"))
        shares = raw.get("shares")
        if (
            not isinstance(lot_id, str)
            or not lot_id
            or lot_id in seen_lots
            or not isinstance(symbol, str)
            or not valid_isin(isin)
            or allocation not in PHASE_KEYS
            or type(shares) is not int
            or shares <= 0
            or isin not in valid_isins
            or snapshot_check["holdings_by_symbol"].get(str(symbol), {}).get("isin")
            != isin
        ):
            raise ReadinessError("INVALID_OPENING_ASSIGNMENT", str(lot_id))
        seen_lots.add(lot_id)
        assigned_by_symbol[str(symbol)] += shares
        assignments.append(
            {
                "lot_id": lot_id,
                "symbol": symbol,
                "isin": isin,
                "allocation": allocation,
                "shares": shares,
                "origin": "opening_statement",
                "managed_by": "STRATEGY",
            }
        )
    external: list[dict[str, Any]] = []
    for raw in external_holdings:
        lot_id = raw.get("lot_id")
        symbol = raw.get("symbol")
        isin = raw.get("isin")
        shares = raw.get("shares")
        if (
            not isinstance(lot_id, str)
            or not lot_id
            or lot_id in seen_lots
            or not isinstance(symbol, str)
            or not valid_isin(isin)
            or type(shares) is not int
            or shares <= 0
            or isin not in valid_isins
            or snapshot_check["holdings_by_symbol"].get(str(symbol), {}).get("isin")
            != isin
        ):
            raise ReadinessError("INVALID_EXTERNAL_HOLDING", str(lot_id))
        seen_lots.add(lot_id)
        external.append(
            {
                "lot_id": lot_id,
                "symbol": symbol,
                "isin": isin,
                "shares": shares,
                "managed_by": "EXTERNAL",
                "origin": "manual_statement",
                "source_receipt": raw.get("source_receipt"),
            }
        )
    gtts = [dict(row, managed_by="EXTERNAL") for row in external_gtts]
    ambiguous: list[dict[str, Any]] = [dict(row) for row in ambiguous_fills]
    for symbol, row in sorted(snapshot_check["holdings_by_symbol"].items()):
        assigned = assigned_by_symbol.get(symbol, 0)
        external_qty = sum(
            int(item["shares"]) for item in external if item["symbol"] == symbol
        )
        settled = int(row.get("settled_shares", 0))
        if settled != assigned + external_qty:
            ambiguous.append(
                {
                    "symbol": symbol,
                    "isin": row.get("isin"),
                    "broker_settled_shares": settled,
                    "strategy_assigned": assigned,
                    "external_assigned": external_qty,
                    "reason": "UNASSIGNED_OR_MISMATCHED_HOLDING",
                }
            )
    if ambiguous:
        blockers.append("AMBIGUOUS_OPENING_HOLDINGS")
    for row in snapshot.holdings.rows:
        if row.get("unsettled_shares", 0) > 0:
            blockers.append("UNSETTLED_OPENING_HOLDING")
        if row.get("settled_shares", 0) == 0 and row.get("unsettled_shares", 0) > 0:
            blockers.append("UNSETTLED_ONLY_POSITION")
    if snapshot_check["active_gtt_count"]:
        blockers.append("EXTERNAL_GTT_COMMITMENT_UNRESOLVED")
    cash = snapshot_check["cash"]
    payload = _proposal_payload(
        account_id,
        opening_session,
        policy_version,
        cash,
        snapshot.holdings.rows,
        assignments,
        external,
        gtts,
        ambiguous,
        source_receipts,
    )
    payload["blockers"] = sorted(set(blockers)) + list(cash["blockers"])
    payload["snapshot_digest"] = snapshot.digest()
    payload["proposal_digest"] = canonical_digest(payload)
    if payload["blockers"]:
        payload["status"] = "BLOCKED"
    return payload


@dataclass(frozen=True)
class Confirmation:
    approved: bool
    proposal_digest: str
    confirmed_by: str
    confirmed_at: datetime
    reference: str


def _ledger_validate(ledger: Mapping[str, Any]) -> None:  # noqa: C901
    if ledger.get("schema") != LEDGER_SCHEMA:
        raise ReadinessError("LEDGER_SCHEMA_INVALID")
    if ledger.get("policy_version") != POLICY_VERSION:
        raise ReadinessError("LEDGER_POLICY_MISMATCH")
    if not isinstance(ledger.get("account_id"), str) or not ledger["account_id"]:
        raise ReadinessError("LEDGER_ACCOUNT_INVALID")
    allocations = ledger.get("allocations")
    if not isinstance(allocations, dict) or set(allocations) != set(PHASE_KEYS):
        raise ReadinessError("LEDGER_ALLOCATIONS_INVALID")
    for key in PHASE_KEYS:
        part = allocations[key]
        if not isinstance(part, dict):
            raise ReadinessError("LEDGER_ALLOCATION_INVALID", key)
        _int_paise(part.get("cash_paise"), f"allocation {key} cash")
        _int_paise(part.get("unsettled_cash_paise", 0), f"allocation {key} unsettled")
        _int_paise(part.get("reservations_paise", 0), f"allocation {key} reservations")
        if not isinstance(part.get("pending_sales", []), list):
            raise ReadinessError("LEDGER_PENDING_SALES_INVALID", key)
    if not isinstance(ledger.get("strategy_lots"), list):
        raise ReadinessError("LEDGER_STRATEGY_LOTS_INVALID")
    if not isinstance(ledger.get("external_holdings", []), list):
        raise ReadinessError("LEDGER_EXTERNAL_HOLDINGS_INVALID")
    if not isinstance(ledger.get("external_gtts", []), list):
        raise ReadinessError("LEDGER_EXTERNAL_GTTS_INVALID")
    if not isinstance(ledger.get("processed_sessions", []), list):
        raise ReadinessError("LEDGER_PROCESSED_SESSIONS_INVALID")
    if not isinstance(ledger.get("processed_fills", {}), dict):
        raise ReadinessError("LEDGER_PROCESSED_FILLS_INVALID")
    if not isinstance(ledger.get("processed_cash_changes", {}), dict):
        raise ReadinessError("LEDGER_CASH_CHANGES_INVALID")
    if not isinstance(ledger.get("reviews", []), list):
        raise ReadinessError("LEDGER_REVIEWS_INVALID")
    if not isinstance(ledger.get("orders", []), list):
        raise ReadinessError("LEDGER_ORDERS_INVALID")
    for key in ("opening_allocations_paise", "opening_strategy_lots"):
        if key in ledger and not isinstance(ledger[key], (dict, list)):
            raise ReadinessError("LEDGER_OPENING_STATE_INVALID", key)
    for key in (
        "fill_events",
        "settlement_events",
        "cash_change_events",
        "external_events",
    ):
        if key in ledger and not isinstance(ledger[key], list):
            raise ReadinessError("LEDGER_EVENT_LOG_INVALID", key)


def initialize_ledger(
    proposal: Mapping[str, Any],
    confirmation: Confirmation,
    *,
    path: Path,
) -> dict[str, Any]:
    """Confirm the proposed opening inventory once and atomically persist it."""
    if path.exists() or path.is_symlink():
        raise ReadinessError("LEDGER_ALREADY_EXISTS")
    if proposal.get("status") != "AWAITING_OWNER_CONFIRMATION":
        raise ReadinessError("PROPOSAL_NOT_CONFIRMABLE", str(proposal.get("status")))
    if not confirmation.approved:
        raise ReadinessError("OWNER_CONFIRMATION_REQUIRED")
    if confirmation.proposal_digest != proposal.get("proposal_digest"):
        raise ReadinessError("PROPOSAL_DIGEST_MISMATCH")
    if (
        not isinstance(confirmation.confirmed_by, str)
        or not confirmation.confirmed_by.strip()
    ):
        raise ReadinessError("CONFIRMATION_ACTOR_MISSING")
    if (
        not isinstance(confirmation.reference, str)
        or not confirmation.reference.strip()
    ):
        raise ReadinessError("CONFIRMATION_REFERENCE_MISSING")
    confirmed = _now_aware(confirmation.confirmed_at, "confirmed_at")
    opening_session = proposal.get("opening_session")
    _date_parse(str(opening_session), "opening_session")
    allocations = proposal.get("allocations_paise")
    if not isinstance(allocations, dict) or set(allocations) != set(PHASE_KEYS):
        raise ReadinessError("OPENING_ALLOCATION_INVALID")
    if sum(allocations.values()) != proposal.get("opening_cash_paise"):
        raise ReadinessError("OPENING_CASH_TOTAL_MISMATCH")
    ledger: dict[str, Any] = {
        "schema": LEDGER_SCHEMA,
        "policy_version": proposal["policy_version"],
        "account_id": proposal["account_id"],
        "opening_session": opening_session,
        "phase_zero": opening_session,
        "created_at": confirmed.isoformat(),
        "confirmation": {
            "confirmed_by": confirmation.confirmed_by,
            "confirmed_at": confirmed.isoformat(),
            "reference": confirmation.reference,
            "proposal_digest": proposal["proposal_digest"],
            "snapshot_digest": proposal["snapshot_digest"],
        },
        "source_receipts": list(proposal.get("source_receipts", [])),
        "allocations": {
            key: {
                "cash_paise": int(allocations[key]),
                "unsettled_cash_paise": 0,
                "reservations_paise": 0,
                "pending_sales": [],
            }
            for key in PHASE_KEYS
        },
        "strategy_lots": [
            {
                "lot_id": item["lot_id"],
                "symbol": item["symbol"],
                "isin": item["isin"],
                "allocation": str(item["allocation"]),
                "shares": int(item["shares"]),
                "origin": item.get("origin", "opening_statement"),
                "opened_session": opening_session,
                "managed_by": "STRATEGY",
            }
            for item in proposal["strategy_assignments"]
        ],
        "external_holdings": [
            dict(item, managed_by="EXTERNAL") for item in proposal["external_holdings"]
        ],
        "external_gtts": [dict(item) for item in proposal["external_gtts"]],
        "external_events": [],
        "pending_external_markers": list(proposal.get("ambiguous_holdings", [])),
        "processed_sessions": [],
        "processed_cash_changes": {},
        "processed_fills": {},
        "processed_external_events": {},
        "settled_sales": {},
        "orders": [],
        "reviews": [],
        "opening_allocations_paise": {key: int(allocations[key]) for key in PHASE_KEYS},
        "opening_strategy_lots": [
            {
                "lot_id": item["lot_id"],
                "symbol": item["symbol"],
                "isin": item["isin"],
                "allocation": str(item["allocation"]),
                "shares": int(item["shares"]),
                "origin": item.get("origin", "opening_statement"),
                "opened_session": opening_session,
                "managed_by": "STRATEGY",
            }
            for item in proposal["strategy_assignments"]
        ],
        "opening_external_holdings": [
            dict(item, managed_by="EXTERNAL") for item in proposal["external_holdings"]
        ],
        "fill_events": [],
        "settlement_events": [],
        "cash_change_events": [],
        "revision": 0,
    }
    _ledger_validate(ledger)
    save_ledger(path, ledger)
    return ledger


@contextmanager
def _ledger_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    if lock_path.is_symlink():
        raise ReadinessError("UNSAFE_LEDGER_LOCK_PATH")
    lock_fd = os.open(
        lock_path,
        os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        os.fchmod(lock_fd, 0o600)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def save_ledger(path: Path, ledger: Mapping[str, Any]) -> None:
    """Atomic private JSON write (0600, fsync file + directory)."""
    path = Path(path)
    if path.is_symlink():
        raise ReadinessError("UNSAFE_LEDGER_PATH")
    replay = replay_ledger(ledger)
    if replay["status"] != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH", ",".join(replay["differences"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        ledger, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    fd, temp_name = tempfile.mkstemp(
        prefix=".rotation4-", suffix=".tmp", dir=path.parent
    )
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
        os.chmod(path, 0o600)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        with suppress(OSError):
            os.unlink(temp_name)
        raise


def load_ledger(path: Path) -> dict[str, Any]:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ReadinessError("LEDGER_UNAVAILABLE")
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise ReadinessError("LEDGER_PERMISSIONS_UNSAFE")
    try:
        ledger = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ReadinessError("LEDGER_CORRUPT") from exc
    _ledger_validate(ledger)
    return ledger


def allocation_totals(ledger: Mapping[str, Any]) -> dict[str, Any]:
    strategy: Counter[str] = Counter()
    by_symbol_strategy: dict[str, Counter[str]] = defaultdict(Counter)
    for lot in ledger["strategy_lots"]:
        if (
            lot.get("managed_by") != "STRATEGY"
            or lot["allocation"] not in PHASE_KEYS
            or type(lot["shares"]) is not int
            or lot["shares"] <= 0
        ):
            raise ReadinessError("LEDGER_STRATEGY_LOT_INVALID", str(lot.get("lot_id")))
        strategy[lot["allocation"]] += lot["shares"]
        by_symbol_strategy[lot["symbol"]][lot["allocation"]] += lot["shares"]
    external: Counter[str] = Counter()
    for lot in ledger.get("external_holdings", []):
        if (
            lot.get("managed_by") != "EXTERNAL"
            or type(lot.get("shares")) is not int
            or lot["shares"] <= 0
        ):
            raise ReadinessError("LEDGER_EXTERNAL_LOT_INVALID", str(lot.get("lot_id")))
        external[lot["symbol"]] += lot["shares"]
    settled_cash = sum(
        int(ledger["allocations"][key]["cash_paise"]) for key in PHASE_KEYS
    )
    unsettled = sum(
        int(ledger["allocations"][key].get("unsettled_cash_paise", 0))
        for key in PHASE_KEYS
    )
    return {
        "strategy_shares_by_allocation": dict(strategy),
        "strategy_symbol_shares": {k: dict(v) for k, v in by_symbol_strategy.items()},
        "external_shares_by_symbol": dict(external),
        "broker_settled_shares_by_symbol": {
            symbol: sum(by_alloc.values()) + external.get(symbol, 0)
            for symbol, by_alloc in by_symbol_strategy.items()
        }
        | {
            symbol: qty
            for symbol, qty in external.items()
            if symbol not in by_symbol_strategy
        },
        "settled_cash_paise": settled_cash,
        "unsettled_cash_paise": unsettled,
    }


def reconcile_ledger_to_snapshot(
    ledger: Mapping[str, Any], snapshot: BrokerSnapshot
) -> dict[str, Any]:
    snapshot_check = verify_snapshot(snapshot, ledger["account_id"])
    totals = allocation_totals(ledger)
    broker_holdings = snapshot_check["holdings_by_symbol"]
    differences: list[dict[str, Any]] = []
    symbols = sorted(
        set(totals["broker_settled_shares_by_symbol"]) | set(broker_holdings)
    )
    for symbol in symbols:
        ledger_qty = int(totals["broker_settled_shares_by_symbol"].get(symbol, 0))
        row = broker_holdings.get(symbol, {})
        broker_qty = int(row.get("settled_shares", 0))
        if ledger_qty != broker_qty:
            differences.append(
                {
                    "symbol": symbol,
                    "ledger_shares": ledger_qty,
                    "broker_settled_shares": broker_qty,
                    "reason": "SHARES_DIFFER",
                }
            )
        if row and row.get("isin") is not None:
            known_isins = {
                lot["isin"]
                for lot in [
                    *ledger["strategy_lots"],
                    *ledger.get("external_holdings", []),
                ]
                if lot["symbol"] == symbol
            }
            if known_isins and row["isin"] not in known_isins:
                differences.append(
                    {
                        "symbol": symbol,
                        "ledger_isin": sorted(known_isins),
                        "broker_isin": row["isin"],
                        "reason": "IDENTITY_MISMATCH",
                    }
                )
    cash_difference = totals["settled_cash_paise"] - int(
        snapshot_check["cash"]["ceiling_paise"]
    )
    issuers: dict[str, set[str]] = defaultdict(set)
    for lot in [*ledger["strategy_lots"], *ledger.get("external_holdings", [])]:
        key = issuer_key(lot["isin"])
        if key:
            issuers[key].add(f"{lot['symbol']}:{lot['managed_by']}")
        else:
            differences.append(
                {
                    "symbol": lot["symbol"],
                    "isin": lot["isin"],
                    "reason": "ISSUER_IDENTITY_UNVERIFIED",
                }
            )
    issuer_overlaps = {
        key: sorted(symbols) for key, symbols in issuers.items() if len(symbols) > 1
    }
    blockers = list(snapshot_check["blockers"])
    if differences:
        blockers.append("LEDGER_BROKER_MISMATCH")
    if cash_difference != 0:
        blockers.append("LEDGER_CASH_MISMATCH")
    if issuer_overlaps:
        blockers.append("ISSUER_RECONCILIATION_REQUIRED")
    return {
        "status": "VERIFIED" if not blockers else "BLOCKED",
        "blockers": sorted(set(blockers)),
        "snapshot_check": snapshot_check,
        "differences": differences,
        "cash_difference_paise": cash_difference,
        "issuer_overlaps": issuer_overlaps,
        "totals": totals,
    }


def apply_settled_cash_changes(  # noqa: C901
    ledger: dict[str, Any],
    changes: Sequence[Mapping[str, Any]],
    *,
    request_time: datetime,
    expected_broker_cash_paise: int | None = None,
) -> dict[str, Any]:
    """Apply documented settled deposits/withdrawals once in strict time order."""
    now = _now_aware(request_time, "request_time")
    last_time = (
        _iso_parse(ledger["confirmation"]["confirmed_at"], "confirmation")
        if ledger.get("confirmation", {}).get("confirmed_at")
        else datetime.combine(
            _date_parse(ledger["opening_session"], "opening_session"),
            time(15, 30),
            tzinfo=IST,
        )
    )
    applied: list[str] = []
    skipped: list[str] = []
    for raw in changes:
        reference = raw.get("reference")
        if (
            not isinstance(reference, str)
            or not reference.strip()
            or reference.strip() != reference
        ):
            raise ReadinessError("INVALID_CASH_CHANGE_REFERENCE")
        digest = canonical_digest(dict(raw))
        processed = ledger["processed_cash_changes"]
        if reference in processed:
            if processed[reference].get("digest") != digest:
                raise ReadinessError("DUPLICATE_CASH_CHANGE_CONFLICT", reference)
            skipped.append(reference)
            continue
        if raw.get("account_id") != ledger["account_id"]:
            raise ReadinessError("CASH_CHANGE_ACCOUNT_MISMATCH", reference)
        if raw.get("kind") not in {"SETTLED_DEPOSIT", "SETTLED_WITHDRAWAL"}:
            raise ReadinessError("CASH_CHANGE_KIND_INVALID", reference)
        amount = _int_paise(raw.get("amount_paise"), "cash change amount", minimum=1)
        allocations = raw.get("allocations_paise")
        if (
            not isinstance(allocations, Mapping)
            or set(allocations) != set(PHASE_KEYS)
            or any(type(v) is not int or v < 0 for v in allocations.values())
            or sum(allocations.values()) != amount
        ):
            raise ReadinessError("CASH_CHANGE_ALLOCATION_INVALID", reference)
        settled_at = _iso_parse(str(raw.get("settled_at")), "settled_at")
        if settled_at <= last_time or settled_at > now:
            raise ReadinessError("CASH_CHANGE_TIME_OUT_OF_ORDER", reference)
        after = raw.get("balance_after_paise")
        _int_paise(after, "balance_after_paise")
        new_cash = {}
        for key in PHASE_KEYS:
            delta = (
                allocations[key]
                if raw["kind"] == "SETTLED_DEPOSIT"
                else -allocations[key]
            )
            updated = int(ledger["allocations"][key]["cash_paise"]) + delta
            if updated < 0:
                raise ReadinessError("CASH_CHANGE_OVERDRAWS_ALLOCATION", key)
            new_cash[key] = updated
        total = sum(new_cash.values())
        if total != after:
            raise ReadinessError("CASH_CHANGE_BALANCE_MISMATCH", reference)
        if (
            expected_broker_cash_paise is not None
            and total != expected_broker_cash_paise
        ):
            raise ReadinessError("CASH_CHANGE_BROKER_MISMATCH", reference)
        for key in PHASE_KEYS:
            ledger["allocations"][key]["cash_paise"] = new_cash[key]
        processed[reference] = {
            "digest": digest,
            "settled_at": settled_at.isoformat(),
            "amount_paise": amount,
            "kind": raw["kind"],
        }
        ledger.setdefault("cash_change_events", []).append(
            {
                "reference": reference,
                "settled_at": settled_at.isoformat(),
                "kind": raw["kind"],
                "allocations_paise": {key: int(allocations[key]) for key in PHASE_KEYS},
                "balance_after_paise": int(after),
            }
        )
        last_time = settled_at
        applied.append(reference)
        ledger["revision"] = int(ledger.get("revision", 0)) + 1
    return {"applied": applied, "skipped_duplicate": skipped}


def _strategy_lots_for(
    ledger: Mapping[str, Any], allocation: str, symbol: str
) -> list[dict[str, Any]]:
    return [
        lot
        for lot in ledger["strategy_lots"]
        if lot["allocation"] == allocation and lot["symbol"] == symbol
    ]


def strategy_shares(ledger: Mapping[str, Any], allocation: str, symbol: str) -> int:
    return sum(
        int(lot["shares"]) for lot in _strategy_lots_for(ledger, allocation, symbol)
    )


def reconcile_fill(  # noqa: C901
    ledger: dict[str, Any],
    fill: Mapping[str, Any],
) -> dict[str, Any]:
    """Only a reconciled broker fill changes strategy lots or allocation cash."""
    fill_id = fill.get("fill_id")
    if not isinstance(fill_id, str) or not fill_id.strip():
        raise ReadinessError("INVALID_FILL_ID")
    processed = ledger["processed_fills"]
    digest = canonical_digest(dict(fill))
    if fill_id in processed:
        if processed[fill_id].get("digest") != digest:
            raise ReadinessError("DUPLICATE_FILL_CONFLICT", fill_id)
        return {"status": "DUPLICATE_FILL_IGNORED", "fill_id": fill_id}
    if fill.get("reconciled") is not True:
        raise ReadinessError("UNRECONCILED_FILL_REJECTED", fill_id)
    order_id = fill.get("order_id")
    orders = {row["order_id"]: row for row in ledger["orders"]}
    if order_id not in orders:
        raise ReadinessError("FILL_ORDER_UNKNOWN", str(order_id))
    order = orders[order_id]
    if order.get("status") in {"REJECTED", "CANCELLED", "EXPIRED"}:
        raise ReadinessError("ORDER_NOT_FILLABLE", order_id)
    if (
        fill.get("allocation") != order["allocation"]
        or fill.get("symbol") != order["symbol"]
        or fill.get("isin") != order["isin"]
        or fill.get("side") != order["side"]
    ):
        raise ReadinessError("FILL_ORDER_MISMATCH", fill_id)
    shares = fill.get("shares")
    if type(shares) is not int or shares <= 0:
        raise ReadinessError("INVALID_FILL_SHARES", fill_id)
    if int(order.get("filled_shares", 0)) + shares > int(order["quantity"]):
        raise ReadinessError("FILL_EXCEEDS_ORDER", fill_id)
    price = _int_paise(fill.get("price_paise"), "fill price", minimum=1)
    if order["side"] == "BUY" and price > int(order["limit_price_paise"]):
        raise ReadinessError("FILL_ABOVE_LIMIT", fill_id)
    net_cash = _int_paise(fill.get("net_cash_paise"), "fill net cash", minimum=1)
    allocation = order["allocation"]
    book = ledger["allocations"][allocation]
    if order["side"] == "BUY":
        reservation_for_order = _order_reservation_paise(order)
        available_cash = (
            int(book["cash_paise"])
            - int(book.get("reservations_paise", 0))
            + reservation_for_order
        )
        if available_cash < net_cash:
            raise ReadinessError("INSUFFICIENT_SETTLED_CASH", fill_id)
        book["cash_paise"] -= net_cash
        lot_id = fill.get("lot_id") or f"fill:{fill_id}"
        ledger["strategy_lots"].append(
            {
                "lot_id": lot_id,
                "symbol": order["symbol"],
                "isin": order["isin"],
                "allocation": allocation,
                "shares": shares,
                "origin": "reconciled_fill",
                "opened_session": str(fill.get("session")),
                "managed_by": "STRATEGY",
                "fill_id": fill_id,
            }
        )
    else:
        lots = _strategy_lots_for(ledger, allocation, order["symbol"])
        available = sum(int(lot["shares"]) for lot in lots)
        if available < shares:
            raise ReadinessError("SELL_EXCEEDS_STRATEGY_SHARES", fill_id)
        remaining = shares
        for lot in sorted(lots, key=lambda row: row.get("opened_session", "")):
            take = min(remaining, int(lot["shares"]))
            lot["shares"] -= take
            remaining -= take
            if remaining == 0:
                break
        ledger["strategy_lots"] = [
            lot for lot in ledger["strategy_lots"] if int(lot.get("shares", 0)) > 0
        ]
        book["unsettled_cash_paise"] += net_cash
        book["pending_sales"].append(
            {
                "fill_id": fill_id,
                "symbol": order["symbol"],
                "shares": shares,
                "net_cash_paise": net_cash,
                "session": str(fill.get("session")),
                "settled": False,
            }
        )
    order["filled_shares"] = int(order.get("filled_shares", 0)) + shares
    order["status"] = (
        "FILLED" if order["filled_shares"] == order["quantity"] else "PARTIALLY_FILLED"
    )
    order.setdefault("fills", []).append(fill_id)
    _recompute_reservations(ledger)
    processed[fill_id] = {
        "digest": digest,
        "net_cash_paise": net_cash,
        "fill": dict(fill),
    }
    ledger.setdefault("fill_events", []).append(
        {
            "fill_id": fill_id,
            "order_id": order_id,
            "allocation": allocation,
            "symbol": order["symbol"],
            "isin": order["isin"],
            "side": order["side"],
            "shares": shares,
            "price_paise": price,
            "net_cash_paise": net_cash,
            "session": str(fill.get("session")),
            "lot_id": fill.get("lot_id") or f"fill:{fill_id}",
        }
    )
    ledger["revision"] = int(ledger.get("revision", 0)) + 1
    return {"status": "RECONCILED_FILL_APPLIED", "fill_id": fill_id}


def settle_pending_sale(
    ledger: dict[str, Any],
    *,
    fill_id: str,
    settlement_reference: str,
    settled_at: datetime,
) -> dict[str, Any]:
    stamp = _now_aware(settled_at, "settled_at")
    if not isinstance(settlement_reference, str) or not settlement_reference.strip():
        raise ReadinessError("SETTLEMENT_REFERENCE_MISSING")
    seen = ledger["settled_sales"]
    if fill_id in seen:
        if seen[fill_id].get("settlement_reference") != settlement_reference:
            raise ReadinessError("SETTLEMENT_CONFLICT", fill_id)
        return {"status": "DUPLICATE_SETTLEMENT_IGNORED", "fill_id": fill_id}
    for key in PHASE_KEYS:
        book = ledger["allocations"][key]
        for item in list(book["pending_sales"]):
            if item["fill_id"] != fill_id:
                continue
            if stamp <= _iso_parse(
                str(item.get("session")) + "T15:30:00+05:30", "sale"
            ):
                raise ReadinessError("SETTLEMENT_BEFORE_SALE", fill_id)
            book["pending_sales"].remove(item)
            book["unsettled_cash_paise"] -= item["net_cash_paise"]
            book["cash_paise"] += item["net_cash_paise"]
            seen[fill_id] = {
                "settlement_reference": settlement_reference,
                "settled_at": stamp.isoformat(),
                "net_cash_paise": item["net_cash_paise"],
                "allocation": key,
            }
            ledger.setdefault("settlement_events", []).append(
                {
                    "fill_id": fill_id,
                    "allocation": key,
                    "settlement_reference": settlement_reference,
                    "settled_at": stamp.isoformat(),
                    "net_cash_paise": item["net_cash_paise"],
                }
            )
            ledger["revision"] = int(ledger.get("revision", 0)) + 1
            return {
                "status": "SETTLEMENT_APPLIED",
                "fill_id": fill_id,
                "allocation": key,
            }
    raise ReadinessError("PENDING_SALE_NOT_FOUND", fill_id)


def apply_external_activity(
    ledger: dict[str, Any], activity: Mapping[str, Any]
) -> dict[str, Any]:
    """Acknowledge an externally managed manual trade without touching strategy lots."""
    event_id = activity.get("event_id")
    if not isinstance(event_id, str) or not event_id.strip():
        raise ReadinessError("EXTERNAL_EVENT_ID_MISSING")
    digest = canonical_digest(dict(activity))
    processed = ledger.setdefault("processed_external_events", {})
    if event_id in processed:
        if processed[event_id].get("digest") != digest:
            raise ReadinessError("DUPLICATE_EXTERNAL_EVENT_CONFLICT", event_id)
        return {"status": "DUPLICATE_EXTERNAL_EVENT_IGNORED", "event_id": event_id}
    if activity.get("managed_by") != "EXTERNAL":
        raise ReadinessError("EXTERNAL_ACTIVITY_REQUIRES_EXTERNAL_OWNER")
    side = str(activity.get("side", "")).upper()
    symbol = activity.get("symbol")
    isin = activity.get("isin")
    shares = activity.get("shares")
    if (
        side not in {"BUY", "SELL"}
        or not isinstance(symbol, str)
        or not valid_isin(isin)
        or type(shares) is not int
        or shares <= 0
        or not isinstance(activity.get("source_receipt"), str)
        or not activity["source_receipt"].strip()
    ):
        raise ReadinessError("INVALID_EXTERNAL_ACTIVITY")
    existing = [
        lot
        for lot in ledger["external_holdings"]
        if lot["symbol"] == symbol and lot["isin"] == isin
    ]
    held = sum(int(lot["shares"]) for lot in existing)
    if side == "SELL":
        if held < shares:
            raise ReadinessError("EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS")
        remaining = shares
        for lot in sorted(existing, key=lambda row: row.get("lot_id", "")):
            take = min(remaining, int(lot["shares"]))
            lot["shares"] -= take
            remaining -= take
            if remaining == 0:
                break
        ledger["external_holdings"] = [
            lot for lot in ledger["external_holdings"] if int(lot.get("shares", 0)) > 0
        ]
    else:
        ledger["external_holdings"].append(
            {
                "lot_id": activity.get("lot_id") or f"external:{event_id}",
                "symbol": symbol,
                "isin": isin,
                "shares": shares,
                "managed_by": "EXTERNAL",
                "origin": "reconciled_external_trade",
                "source_receipt": activity["source_receipt"],
            }
        )
    processed[event_id] = {"digest": digest, "side": side, "shares": shares}
    ledger.setdefault("external_events", []).append(dict(activity))
    ledger["revision"] = int(ledger.get("revision", 0)) + 1
    return {"status": "EXTERNAL_ACTIVITY_APPLIED", "event_id": event_id}


def replay_ledger(ledger: Mapping[str, Any]) -> dict[str, Any]:  # noqa: C901
    """Reconstruct cash, lots and external holdings from opening state and events."""
    if (
        "opening_allocations_paise" not in ledger
        or "opening_strategy_lots" not in ledger
    ):
        raise ReadinessError("LEDGER_REPLAY_BASELINE_MISSING")
    allocations = {
        key: {
            "cash_paise": int(value),
            "unsettled_cash_paise": 0,
            "reservations_paise": 0,
            "pending_sales": [],
        }
        for key, value in ledger["opening_allocations_paise"].items()
    }
    lots = copy.deepcopy(list(ledger["opening_strategy_lots"]))
    external = copy.deepcopy(list(ledger.get("opening_external_holdings", [])))
    for change in ledger.get("cash_change_events", []):
        sign = 1 if change["kind"] == "SETTLED_DEPOSIT" else -1
        for key in PHASE_KEYS:
            allocations[key]["cash_paise"] += sign * int(
                change["allocations_paise"][key]
            )
    for fill in ledger.get("fill_events", []):
        book = allocations[fill["allocation"]]
        if fill["side"] == "BUY":
            book["cash_paise"] -= int(fill["net_cash_paise"])
            lots.append(
                {
                    "lot_id": fill.get("lot_id") or f"fill:{fill['fill_id']}",
                    "symbol": fill["symbol"],
                    "isin": fill["isin"],
                    "allocation": fill["allocation"],
                    "shares": int(fill["shares"]),
                    "origin": "reconciled_fill",
                    "opened_session": fill["session"],
                    "managed_by": "STRATEGY",
                    "fill_id": fill["fill_id"],
                }
            )
        else:
            remaining = int(fill["shares"])
            for lot in sorted(lots, key=lambda row: row.get("opened_session", "")):
                if (
                    lot["allocation"] != fill["allocation"]
                    or lot["symbol"] != fill["symbol"]
                ):
                    continue
                take = min(remaining, int(lot["shares"]))
                lot["shares"] = int(lot["shares"]) - take
                remaining -= take
                if remaining == 0:
                    break
            if remaining:
                raise ReadinessError("LEDGER_REPLAY_SELL_EXCEEDS_LOTS")
            lots = [lot for lot in lots if int(lot.get("shares", 0)) > 0]
            book["unsettled_cash_paise"] += int(fill["net_cash_paise"])
            book["pending_sales"].append(
                {
                    "fill_id": fill["fill_id"],
                    "symbol": fill["symbol"],
                    "shares": int(fill["shares"]),
                    "net_cash_paise": int(fill["net_cash_paise"]),
                    "session": fill["session"],
                    "settled": False,
                }
            )
    for settlement in ledger.get("settlement_events", []):
        book = allocations[settlement["allocation"]]
        book["unsettled_cash_paise"] -= int(settlement["net_cash_paise"])
        book["cash_paise"] += int(settlement["net_cash_paise"])
        book["pending_sales"] = [
            item
            for item in book["pending_sales"]
            if item["fill_id"] != settlement["fill_id"]
        ]
    for activity in ledger.get("external_events", []):
        symbol = activity["symbol"]
        isin = activity["isin"]
        shares = int(activity["shares"])
        if activity["side"] == "SELL":
            remaining = shares
            for lot in sorted(external, key=lambda row: row.get("lot_id", "")):
                if lot["symbol"] != symbol or lot["isin"] != isin:
                    continue
                take = min(remaining, int(lot["shares"]))
                lot["shares"] = int(lot["shares"]) - take
                remaining -= take
                if remaining == 0:
                    break
            if remaining:
                return {
                    "status": "REPLAY_MISMATCH",
                    "differences": ["external_sell_exceeds_holdings"],
                }
            external = [lot for lot in external if int(lot.get("shares", 0)) > 0]
        else:
            external.append(
                {
                    "lot_id": activity.get("lot_id")
                    or f"external:{activity['event_id']}",
                    "symbol": symbol,
                    "isin": isin,
                    "shares": shares,
                    "managed_by": "EXTERNAL",
                    "origin": "reconciled_external_trade",
                    "source_receipt": activity.get("source_receipt"),
                }
            )
    differences: list[str] = []
    expected_reservations = dict.fromkeys(PHASE_KEYS, 0)
    for order in ledger.get("orders", []):
        allocation_key = order.get("allocation")
        if allocation_key in expected_reservations:
            expected_reservations[allocation_key] += _order_reservation_paise(order)
    for key in PHASE_KEYS:
        if allocations[key]["cash_paise"] != ledger["allocations"][key]["cash_paise"]:
            differences.append(f"cash:{key}")
        if allocations[key]["unsettled_cash_paise"] != ledger["allocations"][key].get(
            "unsettled_cash_paise", 0
        ):
            differences.append(f"unsettled:{key}")
        if expected_reservations[key] != ledger["allocations"][key].get(
            "reservations_paise", 0
        ):
            differences.append(f"reservations:{key}")
    if lots != ledger["strategy_lots"]:
        differences.append("strategy_lots")
    if external != ledger.get("external_holdings", []):
        differences.append("external_holdings")
    return {
        "status": "REPLAY_MATCH" if not differences else "REPLAY_MISMATCH",
        "differences": differences,
        "events": len(ledger.get("fill_events", []))
        + len(ledger.get("settlement_events", []))
        + len(ledger.get("cash_change_events", [])),
    }


def _order_reservation_paise(order: Mapping[str, Any]) -> int:
    if order.get("side") != "BUY" or order.get("status") not in {
        "ACKNOWLEDGED",
        "UNKNOWN",
        "PARTIALLY_FILLED",
    }:
        return 0
    limit = order.get("limit_price_paise")
    remaining = int(order.get("quantity", 0)) - int(order.get("filled_shares", 0))
    if type(limit) is not int or limit <= 0 or remaining <= 0:
        return 0
    return _buy_cost_paise(limit, remaining, 0)


def _recompute_reservations(ledger: dict[str, Any]) -> None:
    totals = dict.fromkeys(PHASE_KEYS, 0)
    for order in ledger["orders"]:
        allocation = order.get("allocation")
        if allocation in totals:
            totals[allocation] += _order_reservation_paise(order)
    for key in PHASE_KEYS:
        book = ledger["allocations"][key]
        if totals[key] > int(book["cash_paise"]):
            raise ReadinessError("RESERVATIONS_EXCEED_CASH", key)
        book["reservations_paise"] = totals[key]


def submit_simulated_order(
    ledger: dict[str, Any],
    *,
    order_id: str,
    allocation: str,
    symbol: str,
    isin: str,
    side: str,
    quantity: int,
    limit_price_paise: int | None,
    session: str,
) -> dict[str, Any]:
    if not isinstance(order_id, str) or not order_id.strip():
        raise ReadinessError("INVALID_ORDER_ID")
    if any(row["order_id"] == order_id for row in ledger["orders"]):
        raise ReadinessError("DUPLICATE_ORDER_ID", order_id)
    if (
        allocation not in PHASE_KEYS
        or not isinstance(symbol, str)
        or not valid_isin(isin)
    ):
        raise ReadinessError("INVALID_ORDER")
    side = side.upper()
    if side not in {"BUY", "SELL"} or type(quantity) is not int or quantity <= 0:
        raise ReadinessError("INVALID_ORDER")
    if side == "BUY":
        if limit_price_paise is None:
            raise ReadinessError("INVALID_ORDER_LIMIT_REQUIRED")
        _int_paise(limit_price_paise, "limit price", minimum=1)
        book = ledger["allocations"][allocation]
        required = _buy_cost_paise(limit_price_paise, quantity, 0)
        if required > int(book["cash_paise"]) - int(book.get("reservations_paise", 0)):
            raise ReadinessError("INSUFFICIENT_UNRESERVED_CASH", allocation)
    elif limit_price_paise is not None:
        _int_paise(limit_price_paise, "limit price", minimum=1)
    _date_parse(session, "order session")
    order = {
        "order_id": order_id,
        "allocation": allocation,
        "symbol": symbol,
        "isin": isin,
        "side": side,
        "quantity": quantity,
        "limit_price_paise": limit_price_paise,
        "session": session,
        "status": "ACKNOWLEDGED",
        "filled_shares": 0,
        "fills": [],
        "retry_of": None,
    }
    ledger["orders"].append(order)
    _recompute_reservations(ledger)
    ledger["revision"] = int(ledger.get("revision", 0)) + 1
    return dict(order)


def update_order_status(
    ledger: dict[str, Any], *, order_id: str, status: str
) -> dict[str, Any]:
    allowed = {
        "ACKNOWLEDGED",
        "REJECTED",
        "CANCELLED",
        "UNKNOWN",
        "PARTIALLY_FILLED",
        "FILLED",
    }
    if status not in allowed:
        raise ReadinessError("INVALID_ORDER_STATUS", status)
    for order in ledger["orders"]:
        if order["order_id"] == order_id:
            if (
                order["status"] in {"FILLED", "REJECTED", "CANCELLED"}
                and status != order["status"]
            ):
                raise ReadinessError("TERMINAL_ORDER_STATUS")
            order["status"] = status
            order["broker_status_updated"] = True
            _recompute_reservations(ledger)
            ledger["revision"] = int(ledger.get("revision", 0)) + 1
            return dict(order)
    raise ReadinessError("ORDER_NOT_FOUND", order_id)


def retry_order(
    ledger: dict[str, Any], *, order_id: str, new_order_id: str, session: str
) -> dict[str, Any]:
    for order in ledger["orders"]:
        if order["order_id"] != order_id:
            continue
        if order["status"] not in {"REJECTED", "CANCELLED", "UNKNOWN"}:
            raise ReadinessError("ORDER_NOT_RETRYABLE", order["status"])
        retried = submit_simulated_order(
            ledger,
            order_id=new_order_id,
            allocation=order["allocation"],
            symbol=order["symbol"],
            isin=order["isin"],
            side=order["side"],
            quantity=order["quantity"],
            limit_price_paise=order["limit_price_paise"],
            session=session,
        )
        for row in ledger["orders"]:
            if row["order_id"] == new_order_id:
                row["retry_of"] = order_id
                ledger["revision"] = int(ledger.get("revision", 0)) + 1
                return dict(row)
        return retried
    raise ReadinessError("ORDER_NOT_FOUND", order_id)


# ---------------------------------------------------------------------------
# Market evidence, Selective Sizing reference and allocation planning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    symbol: str
    isin: str
    exchange: str
    series: str
    trading_status: str
    bid_paise: int
    ask_paise: int
    last_paise: int
    lower_circuit_paise: int
    upper_circuit_paise: int
    quoted_at: datetime
    retrieved_at: datetime


@dataclass(frozen=True)
class ActionCheck:
    symbol: str
    isin: str
    coverage: str  # VERIFIED, WARNINGS_ONLY, MISSING, IDENTITY_UNVERIFIED
    checked_through: str
    events: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    revision: str | None = None
    cancelled_revision: str | None = None
    unsupported_terms: tuple[str, ...] = ()


@dataclass(frozen=True)
class SessionScan:
    session: str
    receipt: str
    ranking: tuple[str, ...]
    shortlist: tuple[str, ...]
    securities: Mapping[str, Security]
    closes_paise: Mapping[str, int]
    breadth_pct: float
    median_pct: float
    reference_returns: tuple[float, ...]
    liquidity_reference_paise: Mapping[str, int]
    action_checks: Mapping[str, ActionCheck]
    calendar_verified: bool = True

    def digest(self) -> str:
        return canonical_digest(
            {
                "session": self.session,
                "receipt": self.receipt,
                "ranking": self.ranking,
                "shortlist": self.shortlist,
                "securities": {k: v.__dict__ for k, v in self.securities.items()},
                "closes_paise": self.closes_paise,
                "breadth_pct": self.breadth_pct,
                "median_pct": self.median_pct,
                "reference_returns": self.reference_returns,
                "liquidity_reference_paise": self.liquidity_reference_paise,
                "action_checks": {k: v.__dict__ for k, v in self.action_checks.items()},
                "calendar_verified": self.calendar_verified,
            }
        )


@dataclass(frozen=True)
class MarketEvidence:
    request_time: datetime
    market_state: str  # AFTER_CLOSE, PREOPEN, OPEN, CLOSED, UNKNOWN
    calendar_verified: bool
    latest_completed_session: str | None
    current_session_open: datetime | None
    current_session_close: datetime | None
    scans: Mapping[str, SessionScan]
    quotes: Mapping[str, Quote] = None  # type: ignore[assignment]
    quote_provider_error: str | None = None
    stale_context: bool = False
    exchange_sessions: tuple[str, ...] | None = None

    def digest(self) -> str:
        quotes = self.quotes or {}
        return canonical_digest(
            {
                "request_time": self.request_time.isoformat(),
                "market_state": self.market_state,
                "calendar_verified": self.calendar_verified,
                "exchange_sessions": self.exchange_sessions,
                "latest_completed_session": self.latest_completed_session,
                "current_session_open": self.current_session_open.isoformat()
                if self.current_session_open
                else None,
                "current_session_close": self.current_session_close.isoformat()
                if self.current_session_close
                else None,
                "scans": {key: value.digest() for key, value in self.scans.items()},
                "quotes": {key: value.__dict__ for key, value in quotes.items()},
                "quote_provider_error": self.quote_provider_error,
                "stale_context": self.stale_context,
            }
        )


def reference_volatility_state(returns: Sequence[float]) -> str | None:
    """Return elevated/calm only with 252 valid returns."""
    values = list(returns)
    if len(values) < 252:
        return None
    window = values[-252:]
    if any(not isfinite(v) or v <= -1 for v in window):
        raise ReadinessError("REFERENCE_RETURNS_INVALID")
    return "elevated" if stdev(window[-20:]) > stdev(window) else "calm"


def _validate_action_checks(
    scan: SessionScan, required_symbols: set[str], request_date: date
) -> tuple[list[str], dict[str, Any]]:
    blockers: list[str] = []
    rows: dict[str, Any] = {}
    for symbol in sorted(required_symbols):
        check = scan.action_checks.get(symbol)
        security = scan.securities.get(symbol)
        if check is None or security is None:
            blockers.append("ACTION_COVERAGE_MISSING")
            rows[symbol] = {"coverage": "MISSING", "warnings": [], "events": []}
            continue
        warnings = list(check.warnings)
        row: dict[str, Any] = {
            "symbol": symbol,
            "isin": check.isin,
            "coverage": check.coverage,
            "checked_through": check.checked_through,
            "events": list(check.events),
            "warnings": warnings,
            "revision": check.revision,
            "cancelled_revision": check.cancelled_revision,
            "unsupported_terms": list(check.unsupported_terms),
        }
        try:
            action_current = (
                _date_parse(check.checked_through, "action checked_through")
                >= request_date
            )
        except ReadinessError:
            blockers.append("ACTION_CHECK_DATE_INVALID")
            row["status"] = "INVALID_DATE"
            rows[symbol] = row
            continue
        if check.isin != security.isin:
            blockers.append("ACTION_IDENTITY_UNVERIFIED")
            row["status"] = "IDENTITY_UNVERIFIED"
        elif check.coverage != "VERIFIED":
            blockers.append("ACTION_COVERAGE_UNVERIFIED")
            row["status"] = "COVERAGE_UNVERIFIED"
        elif (
            check.events
            or check.unsupported_terms
            or check.revision
            or check.cancelled_revision
        ):
            blockers.append("KNOWN_CORPORATE_ACTION")
            row["status"] = "KNOWN_ACTION"
        elif not action_current:
            blockers.append("ACTION_CHECK_STALE")
            row["status"] = "STALE"
        else:
            row["status"] = "VERIFIED_ABSENCE"
        rows[symbol] = row
    return sorted(set(blockers)), rows


def _validate_quote(  # noqa: C901
    quote: Quote | None,
    security: Security,
    request_time: datetime,
    session_open: datetime | None,
    original_limit_paise: int | None,
) -> tuple[list[str], dict[str, Any]]:
    issues: list[str] = []
    if quote is None:
        return ["QUOTE_UNAVAILABLE"], {"status": "UNAVAILABLE"}
    try:
        _now_aware(quote.quoted_at, "quote_time")
        retrieved = _now_aware(quote.retrieved_at, "retrieved_at")
        _now_aware(request_time, "request_time")
    except ReadinessError:
        return ["QUOTE_TIMESTAMP_INVALID"], {"status": "INVALID_TIMESTAMP"}
    if (
        quote.symbol != security.symbol
        or quote.isin != security.isin
        or quote.exchange != security.exchange
        or quote.series != security.series
    ):
        issues.append("QUOTE_IDENTITY_MISMATCH")
    if quote.trading_status.upper() not in {"ACTIVE", "TRADING", "OPEN"}:
        issues.append("QUOTE_TRADING_STATUS_BLOCKED")
    if not (
        quote.lower_circuit_paise
        < quote.bid_paise
        <= quote.ask_paise
        < quote.upper_circuit_paise
    ):
        issues.append("QUOTE_CIRCUIT_OR_CROSSED")
    if quote.last_paise <= 0 or not (
        quote.lower_circuit_paise < quote.last_paise < quote.upper_circuit_paise
    ):
        issues.append("QUOTE_LAST_OUTSIDE_CIRCUIT")
    if (
        request_time - quote.quoted_at > QUOTE_MAX_AGE
        or request_time - quote.retrieved_at > QUOTE_MAX_AGE
    ):
        issues.append("QUOTE_STALE")
    if quote.quoted_at > quote.retrieved_at or retrieved > request_time + timedelta(
        seconds=1
    ):
        issues.append("QUOTE_TIME_ROLLBACK")
    if session_open is not None and request_time < session_open:
        issues.append("QUOTE_BEFORE_OPEN")
    if original_limit_paise is not None and quote.ask_paise > original_limit_paise:
        issues.append("QUOTE_ABOVE_ORIGINAL_LIMIT")
    row = {
        "status": "VERIFIED" if not issues else "BLOCKED",
        "symbol": quote.symbol,
        "isin": quote.isin,
        "bid_paise": quote.bid_paise,
        "ask_paise": quote.ask_paise,
        "last_paise": quote.last_paise,
        "quoted_at": quote.quoted_at.isoformat(),
        "retrieved_at": quote.retrieved_at.isoformat(),
        "issues": issues,
    }
    return issues, row


def verify_market_evidence(  # noqa: C901
    evidence: MarketEvidence, *, required_symbols: set[str] | None = None
) -> dict[str, Any]:
    request_time = _now_aware(evidence.request_time, "request_time")
    blockers: list[str] = []
    warnings: list[str] = []
    checklist: list[dict[str, Any]] = []
    if not evidence.calendar_verified:
        blockers.append("CALENDAR_UNVERIFIED")
    state = evidence.market_state
    if state not in {"AFTER_CLOSE", "PREOPEN", "OPEN"}:
        blockers.append("MARKET_STATE_UNVERIFIED")
    if evidence.stale_context:
        blockers.append("STALE_CONTEXT_NOT_LIVE")
    if evidence.exchange_sessions is not None:
        sessions = tuple(evidence.exchange_sessions)
        try:
            valid_sessions = (
                bool(sessions)
                and len(set(sessions)) == len(sessions)
                and list(sessions) == sorted(sessions)
                and all(
                    isinstance(day, str)
                    and _date_parse(day, "exchange session").isoformat() == day
                    for day in sessions
                )
            )
        except ReadinessError:
            valid_sessions = False
        if not valid_sessions or (
            evidence.latest_completed_session is not None
            and evidence.latest_completed_session not in sessions
        ):
            blockers.append("CALENDAR_SESSIONS_INVALID")
    scan = None
    session = evidence.latest_completed_session
    if session:
        scan = evidence.scans.get(session)
    if scan is None:
        blockers.append("LATEST_SCAN_MISSING")
    else:
        if scan.session != session or not scan.calendar_verified:
            blockers.append("LATEST_SCAN_INVALID")
        today_ist = request_time.astimezone(IST).date()
        if state == "AFTER_CLOSE" and scan.session != str(today_ist):
            blockers.append("TODAY_CLOSE_SCAN_REQUIRED")
        if state == "PREOPEN":
            if evidence.current_session_open is None:
                blockers.append("OPENING_TIME_MISSING")
            elif request_time >= evidence.current_session_open:
                blockers.append("PREOPEN_EXPIRED_AT_OPEN")
        if state == "OPEN":
            if (
                evidence.current_session_open is None
                or evidence.current_session_close is None
            ):
                blockers.append("SESSION_BOUNDARY_MISSING")
            elif not (
                evidence.current_session_open
                <= request_time
                < evidence.current_session_close
            ):
                blockers.append("SESSION_BOUNDARY_CHANGED")
    if state == "OPEN" and not evidence.quotes and evidence.quote_provider_error:
        blockers.append("QUOTE_PROVIDER_UNAVAILABLE")
    if scan is not None:
        required = (
            required_symbols if required_symbols is not None else set(scan.shortlist)
        )
        if not scan.receipt or len(scan.receipt) < 16:
            blockers.append("SCAN_RECEIPT_INVALID")
        if len(scan.shortlist) > MAX_TARGETS or len(set(scan.shortlist)) != len(
            scan.shortlist
        ):
            blockers.append("SHORTLIST_INVALID")
        for symbol in scan.ranking:
            security = scan.securities.get(symbol)
            if security is None:
                blockers.append("SECURITY_UNIVERSE_INCOMPLETE")
                break
            try:
                _validate_security(security)
            except ReadinessError:
                blockers.append("SECURITY_IDENTITY_INVALID")
                break
        if tuple(scan.shortlist) != tuple(
            rotation.choose(
                list(scan.ranking),
                {s: v.industry for s, v in scan.securities.items()},
            )
        ):
            blockers.append("SHORTLIST_OR_CAP_MISMATCH")
        missing_close = [
            s for s in required | set(scan.shortlist) if s not in scan.closes_paise
        ]
        if missing_close:
            blockers.append("MISSING_CLOSE_MARK")
        if any(type(v) is not int or v <= 0 for v in scan.closes_paise.values()):
            blockers.append("INVALID_CLOSE_MARK")
        try:
            volatility_state = reference_volatility_state(scan.reference_returns)
        except ReadinessError:
            blockers.append("REFERENCE_RETURNS_INVALID")
        else:
            if volatility_state is None:
                blockers.append("REFERENCE_HISTORY_INSUFFICIENT")
        action_blockers, action_rows = _validate_action_checks(
            scan, required, request_time.astimezone(IST).date()
        )
        blockers.extend(action_blockers)
        quote_rows: dict[str, Any] = {}
        if state == "OPEN":
            quote_rows = {}
            for symbol in sorted(required | set(scan.shortlist)):
                security = scan.securities.get(symbol)
                if security is None:
                    continue
                close = scan.closes_paise.get(symbol)
                limit = _tick_limit(close) if close else None
                issues, row = _validate_quote(
                    (evidence.quotes or {}).get(symbol),
                    security,
                    request_time,
                    evidence.current_session_open,
                    limit if symbol in scan.shortlist else None,
                )
                quote_rows[symbol] = row
                blockers.extend(issues)
        elif state == "PREOPEN" and evidence.quotes:
            warnings.append("PREOPEN_QUOTES_OBSERVED_NOT_USED_FOR_QUANTITIES")
        warnings.extend(
            f"{symbol}:{row.get('status')}"
            for symbol, row in action_rows.items()
            if row.get("status") != "VERIFIED_ABSENCE"
        )
    else:
        action_rows = {}
        quote_rows = {}
    checklist.append(
        {
            "check": "market_session_and_latest_scan",
            "status": "PASS" if not blockers else "BLOCKED",
            "source": "official dated exchange calendar and completed scan",
            "effect": "missing latest scan never falls back to a stale ranking",
            "resolution": "wait for sealed latest scan or provide verified calendar and scan",
        }
    )
    checklist.append(
        {
            "check": "corporate_action_coverage",
            "status": "PASS"
            if not any("ACTION_" in b or "CORPORATE_ACTION" in b for b in blockers)
            else "BLOCKED",
            "source": "dated authoritative exchange corporate-action release with verified coverage contract",
            "effect": "unverified coverage or a known event withholds dependent quantities and preserves warnings",
            "resolution": "provide revised verified coverage or manually resolve the event, then rerun",
        }
    )
    if state == "OPEN":
        checklist.append(
            {
                "check": "open_quotes_and_circuits",
                "status": "PASS"
                if not any(b.startswith("QUOTE_") for b in blockers)
                else "BLOCKED",
                "source": "registered read-only broker quote with exchange circuit limits",
                "effect": "stale, crossed, halted or above-limit quotes block quantities and manual entry",
                "resolution": "retry with a fresh quote within 15 minutes while the market is open",
            }
        )
    return {
        "status": "VERIFIED" if not blockers else "BLOCKED",
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "scan": scan,
        "action_rows": action_rows,
        "quote_rows": quote_rows,
        "checklist": checklist,
    }


def selective_targets(
    *,
    scan: SessionScan,
    holdings_by_symbol: Mapping[str, int],
    veto: set[str],
) -> dict[str, Any]:
    """Reuse the exact reference rules for four-session Selective Sizing."""
    if reference_volatility_state(scan.reference_returns) is None:
        raise ReadinessError("REFERENCE_HISTORY_INSUFFICIENT")
    ranking = list(scan.ranking)
    industries = {s: v.industry for s, v in scan.securities.items()}
    shortlist = list(scan.shortlist)
    if shortlist != rotation.choose(ranking, industries):
        raise ReadinessError("SHORTLIST_OR_CAP_MISMATCH")
    if not 0 <= scan.breadth_pct <= 100 or not isfinite(scan.median_pct):
        raise ReadinessError("REGIME_METRICS_INVALID")
    label = (
        "bear"
        if scan.median_pct < -2
        else "rally"
        if scan.median_pct > 2
        else "sideways"
    )
    base_target_pct = 50 if scan.breadth_pct < 50 else 100
    base = dict.fromkeys(shortlist, base_target_pct / 1000)
    regime = (label, 0, 0, float(scan.median_pct))
    native = research.daily_chronology_weights(
        regime, dict(holdings_by_symbol), base, ranking, industries, set(veto)
    )
    adjusted = delivery_bear_hold.adjust(
        float(scan.median_pct),
        dict(holdings_by_symbol),
        ranking,
        native,
        industries,
        set(veto),
    )
    state = reference_volatility_state(scan.reference_returns)
    eligible = state == "elevated" and label == "sideways"
    counts: Counter[str] = Counter()
    final = sideways.selective(
        adjusted, eligible, counts, delivery_full_target.full_target
    )
    return {
        "weights": {str(k): float(v) for k, v in final.items()},
        "base_weights": {str(k): float(v) for k, v in native.items()},
        "label": label,
        "breadth_pct": float(scan.breadth_pct),
        "base_target_pct": base_target_pct,
        "reference_state": state,
        "eligible": eligible,
        "resized": final != adjusted,
        "review_counts": dict(counts),
    }


def _tick_round_up(value_paise: Decimal) -> int:
    units = (Decimal(value_paise) / Decimal(TICK_PAISE)).to_integral_value(
        rounding=ROUND_CEILING
    )
    return int(units) * TICK_PAISE


def _tick_limit(close_paise: int) -> int:
    return _tick_round_up(Decimal(close_paise) * (1 + LIMIT_BUFFER))


def _buy_cost_paise(limit_price_paise: int, quantity: int, stress_bps: int) -> int:
    if quantity <= 0:
        return 0
    stress = Decimal(stress_bps) / Decimal(20000)
    price = Decimal(limit_price_paise) / 100
    total = delivery_costs.buy_total(price, quantity, stress)
    return int((total * 100).to_integral_value(rounding=ROUND_CEILING))


def _sell_charges_paise(price_paise: int, quantity: int, stress_bps: int) -> int:
    value = Decimal(price_paise) * quantity / 100
    if value <= 0:
        return 0
    charges = sum(
        delivery_costs.delivery_charges(
            value, "SELL", debit=True, quantity=quantity
        ).values()
    )
    stress = value * Decimal(stress_bps) / Decimal(20000)
    return int(((charges + stress) * 100).to_integral_value(rounding=ROUND_CEILING))


def _max_affordable(
    limit_paise: int, requested: int, cash_paise: int, stress_bps: int
) -> tuple[int, int]:
    if requested <= 0 or cash_paise <= 0:
        return 0, 0
    low, high = 0, requested
    while low < high:
        mid = (low + high + 1) // 2
        if _buy_cost_paise(limit_paise, mid, stress_bps) <= cash_paise:
            low = mid
        else:
            high = mid - 1
    return low, _buy_cost_paise(limit_paise, low, stress_bps)


def plan_active_allocation(  # noqa: C901
    *,
    allocation: str,
    strategy_holdings: Mapping[str, int],
    cash_paise: int,
    weights: Mapping[str, float],
    closes_paise: Mapping[str, int],
    liquidity_reference_paise: Mapping[str, int],
    stress_bps: int,
    reserved_cash_paise: int = 0,
    quotes: Mapping[str, Quote] | None = None,
    market_state: str = "AFTER_CLOSE",
) -> dict[str, Any]:
    """Apply target weights, buffers, liquidity caps, tick limits and exact fees."""
    if market_state == "OPEN" and quotes is None:
        raise ReadinessError("QUOTE_UNAVAILABLE")
    _int_paise(cash_paise, "cash", minimum=0)
    _int_paise(reserved_cash_paise, "reserved cash", minimum=0)
    if reserved_cash_paise > cash_paise:
        raise ReadinessError("RESERVATIONS_EXCEED_CASH", allocation)
    all_symbols = sorted(set(strategy_holdings) | set(weights))
    missing_marks = [
        s for s in all_symbols if s not in closes_paise or closes_paise[s] <= 0
    ]
    if missing_marks:
        raise ReadinessError("MISSING_CLOSE_MARK", ",".join(missing_marks))
    equity = cash_paise + sum(
        shares * closes_paise[s] for s, shares in strategy_holdings.items()
    )
    adjusted = {s: float(w) for s, w in weights.items()}
    for symbol in sorted(strategy_holdings.keys() & weights.keys()):
        close = closes_paise[symbol]
        current = strategy_holdings.get(symbol, 0) * close
        target = Decimal(str(weights[symbol])) * equity
        if abs(target - current) < Decimal(INCUMBENT_BUFFER) * equity:
            adjusted[symbol] = float(
                (strategy_holdings[symbol] + 0.000001) * close / equity
            )
    rows: dict[str, dict[str, Any]] = {}
    requested_buys: list[tuple[str, int, int]] = []
    requested_sells: dict[str, int] = {}
    priority_symbols = list(
        dict.fromkeys(
            [
                *weights.keys(),
                *sorted((set(adjusted) | set(strategy_holdings)) - set(weights.keys())),
            ]
        )
    )
    for symbol in priority_symbols:
        close = closes_paise.get(symbol)
        if close is None:
            continue
        held = int(strategy_holdings.get(symbol, 0))
        target_shares = int(Decimal(str(adjusted.get(symbol, 0.0))) * equity / close)
        requested = target_shares - held
        rows[symbol] = {
            "symbol": symbol,
            "allocation": allocation,
            "held_shares": held,
            "target_shares": target_shares,
            "requested_change": requested,
            "close_paise": close,
            "limit_price_paise": _tick_limit(close),
        }
        if requested < 0:
            requested_sells[symbol] = -requested
        elif requested > 0:
            requested_buys.append((symbol, requested, close))
        else:
            rows[symbol].update(
                {
                    "execution_price_paise": close,
                    "volume_limited_change": 0,
                    "planned_change": 0,
                    "resulting_quantity": held,
                    "estimated_cash_effect_paise": 0,
                    "estimated_fees_paise": 0,
                    "action": "HOLD",
                    "reason": "TARGET_OR_RETAINED_HOLD",
                }
            )
    available_cash = cash_paise - reserved_cash_paise
    for symbol, requested, close in requested_buys:
        price = _tick_limit(close)
        reference = int(liquidity_reference_paise.get(symbol, 0))
        liquidity_cap = int(Decimal(reference) * PARTICIPATION / Decimal(price))
        if liquidity_cap <= 0:
            rows[symbol].update(
                {
                    "volume_limited_change": 0,
                    "planned_change": 0,
                    "resulting_quantity": rows[symbol]["held_shares"],
                    "limit_price_paise": price,
                    "estimated_cash_effect_paise": 0,
                    "estimated_fees_paise": 0,
                    "action": "BLOCKED",
                    "reason": "LIQUIDITY_CAP_ZERO",
                }
            )
            continue
        volume_limited = min(requested, liquidity_cap)
        exit_price = price
        if market_state == "OPEN" and quotes is not None:
            quote = quotes.get(symbol)
            if quote is None:
                raise ReadinessError("QUOTE_UNAVAILABLE", symbol)
            if quote.ask_paise > price:
                raise ReadinessError("QUOTE_ABOVE_ORIGINAL_LIMIT", symbol)
            exit_price = quote.ask_paise
        qty, cost = _max_affordable(
            exit_price, volume_limited, available_cash, stress_bps
        )
        available_cash -= cost
        fees = _buy_cost_paise(exit_price, qty, stress_bps) - exit_price * qty
        if fees < 0:
            fees = 0
        if qty == 0:
            action = "BLOCKED"
            reason = "INSUFFICIENT_CASH"
        elif rows[symbol]["held_shares"] == 0:
            action = "BUY"
            reason = "TARGET_NEW_POSITION"
        else:
            action = "ADD"
            reason = "TARGET_ADDITION"
        rows[symbol].update(
            {
                "execution_price_paise": exit_price,
                "volume_limited_change": qty,
                "planned_change": qty,
                "resulting_quantity": rows[symbol]["held_shares"] + qty,
                "limit_price_paise": price,
                "estimated_cash_effect_paise": -cost,
                "estimated_fees_paise": fees,
                "reserved_cost": cost,
                "action": action,
                "reason": reason,
            }
        )
        if qty < volume_limited:
            rows[symbol]["reason"] = "CASH_RESERVATION_LIMIT"
    for symbol, requested in requested_sells.items():
        row = rows[symbol]
        close = int(row["close_paise"])
        reference = int(liquidity_reference_paise.get(symbol, 0))
        price = close
        if market_state == "OPEN" and quotes is not None:
            quote = quotes.get(symbol)
            if quote is None:
                raise ReadinessError("QUOTE_UNAVAILABLE", symbol)
            price = quote.bid_paise
        liquidity_cap = int(Decimal(reference) * PARTICIPATION / Decimal(max(1, price)))
        volume_limited = min(requested, max(0, liquidity_cap))
        fees = _sell_charges_paise(price, volume_limited, stress_bps)
        gross = price * volume_limited
        resulting = row["held_shares"] - volume_limited
        rows[symbol].update(
            {
                "execution_price_paise": price,
                "volume_limited_change": -volume_limited,
                "planned_change": -volume_limited,
                "resulting_quantity": resulting,
                "estimated_cash_effect_paise": gross - fees,
                "estimated_fees_paise": fees,
                "action": "EXIT"
                if resulting == 0 and volume_limited > 0
                else "TRIM"
                if volume_limited > 0
                else "BLOCKED",
                "reason": "LIQUIDITY_CAP_ZERO"
                if liquidity_cap <= 0
                else "TARGET_REDUCTION"
                if volume_limited == requested
                else "LIQUIDITY_CAPPED",
            }
        )
    # Add unchanged targets and HOLD rows.
    for symbol in sorted(set(weights) | set(strategy_holdings)):
        if symbol in rows:
            continue
        close = closes_paise.get(symbol, 0)
        rows[symbol] = {
            "symbol": symbol,
            "allocation": allocation,
            "held_shares": int(strategy_holdings.get(symbol, 0)),
            "target_shares": int(
                Decimal(str(weights.get(symbol, 0.0))) * equity / close
            )
            if close
            else 0,
            "requested_change": 0,
            "volume_limited_change": 0,
            "planned_change": 0,
            "resulting_quantity": int(strategy_holdings.get(symbol, 0)),
            "close_paise": close,
            "limit_price_paise": _tick_limit(close) if close else None,
            "execution_price_paise": close or None,
            "estimated_cash_effect_paise": 0,
            "estimated_fees_paise": 0,
            "action": "HOLD",
            "reason": "TARGET_OR_RETAINED_HOLD",
        }
    for row in rows.values():
        row.setdefault("execution_price_paise", row.get("close_paise"))
        row.setdefault("estimated_cash_effect_paise", 0)
        row.setdefault("estimated_fees_paise", 0)
        if (
            row["action"] == "HOLD"
            and row["held_shares"] == 0
            and row["symbol"] not in weights
        ):
            row["action"] = "NO_ACTION"
            row["reason"] = "NOT_HELD_NOT_TARGET"
    return {
        "allocation": allocation,
        "equity_paise": equity,
        "settled_cash_paise": cash_paise,
        "reserved_cash_paise": reserved_cash_paise,
        "starting_cash_paise": cash_paise - reserved_cash_paise,
        "reserved_buy_cost_paise": sum(
            int(r.get("reserved_cost", 0)) for r in rows.values()
        ),
        "cash_after_reservation_paise": available_cash,
        "unsettled_sale_proceeds_not_reinvested": sum(
            int(r["estimated_cash_effect_paise"])
            for r in rows.values()
            if int(r["estimated_cash_effect_paise"]) > 0
        ),
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Review assembly, idempotent recording, report and synthetic fixture
# ---------------------------------------------------------------------------


def _phase_for_session(
    ledger: Mapping[str, Any], sessions: Sequence[str], latest: str
) -> tuple[int, int]:
    try:
        opening_index = list(sessions).index(str(ledger["phase_zero"]))
        latest_index = list(sessions).index(latest)
    except ValueError as exc:
        raise ReadinessError("CALENDAR_UNVERIFIED") from exc
    if latest_index < opening_index:
        raise ReadinessError("SESSION_BEFORE_OPENING")
    phase_index = (latest_index - opening_index) % len(PHASES)
    return PHASES[phase_index], phase_index


def _ledger_strategy_holdings_for(
    ledger: Mapping[str, Any], allocation: str
) -> dict[str, int]:
    holdings: Counter[str] = Counter()
    for lot in ledger["strategy_lots"]:
        if lot["allocation"] == allocation:
            holdings[lot["symbol"]] += int(lot["shares"])
    return dict(holdings)


def run_review(  # noqa: C901
    ledger: Mapping[str, Any],
    snapshot: BrokerSnapshot,
    evidence: MarketEvidence,
    *,
    request_time: datetime,
    cost_bps: int = 25,
    recheck: Callable[[], tuple[BrokerSnapshot, MarketEvidence]] | None = None,
) -> dict[str, Any]:
    """Produce a timestamped read-only review.  No state changes are performed here."""
    now = _now_aware(request_time, "request_time")
    evidence_time = _now_aware(evidence.request_time, "evidence request_time")
    snapshot_observed = _now_aware(snapshot.observed_at, "snapshot observed_at")
    request_blockers: list[str] = []
    if evidence_time != now:
        request_blockers.append("EVIDENCE_TIME_MISMATCH")
    if snapshot_observed > now + timedelta(seconds=1):
        request_blockers.append("ACCOUNT_OBSERVATION_IN_FUTURE")
    elif (
        snapshot_observed.astimezone(IST).date() != now.astimezone(IST).date()
        or evidence.market_state == "OPEN"
        and now - snapshot_observed > QUOTE_MAX_AGE
    ):
        request_blockers.append("ACCOUNT_SNAPSHOT_STALE")
    if cost_bps not in STRESS_BPS_BY_COST:
        raise ReadinessError("UNSUPPORTED_COST_SCENARIO")
    stress_bps = STRESS_BPS_BY_COST[cost_bps]
    reconcile = reconcile_ledger_to_snapshot(ledger, snapshot)
    required_symbols: set[str] = {lot["symbol"] for lot in ledger["strategy_lots"]}
    for lot in ledger.get("external_holdings", []):
        required_symbols.add(lot["symbol"])
    pre_scan = (
        evidence.scans.get(str(evidence.latest_completed_session))
        if evidence.latest_completed_session
        else None
    )
    if pre_scan is not None:
        required_symbols |= set(pre_scan.shortlist)
    market = verify_market_evidence(evidence, required_symbols=required_symbols)
    blockers = sorted(
        set(request_blockers) | set(reconcile["blockers"]) | set(market["blockers"])
    )
    scan = market["scan"]
    if scan is not None:
        required_symbols |= set(scan.shortlist)
    allocation_phase = None
    plan = None
    target_info = None
    action_rows = market.get("action_rows", {})
    if (
        "CALENDAR_UNVERIFIED" not in blockers
        and "CALENDAR_SESSIONS_INVALID" not in blockers
        and scan is not None
        and scan.calendar_verified
    ):
        if evidence.exchange_sessions is None:
            blockers.append("CALENDAR_SESSIONS_UNVERIFIED")
        else:
            verified_sessions = tuple(
                day for day in evidence.exchange_sessions if day <= scan.session
            )
            try:
                allocation_phase, _ = _phase_for_session(
                    ledger, verified_sessions, scan.session
                )
            except ReadinessError as exc:
                blockers.append(exc.code)
    if not blockers and allocation_phase is not None and scan is not None:
        active_key = str(allocation_phase)
        active_book = ledger["allocations"][active_key]
        holdings = _ledger_strategy_holdings_for(ledger, active_key)
        veto = {
            symbol
            for symbol in set(holdings) | set(scan.shortlist)
            if (action_rows.get(symbol) or {}).get("status") != "VERIFIED_ABSENCE"
        }
        try:
            target_info = selective_targets(
                scan=scan,
                holdings_by_symbol=holdings,
                veto=veto,
            )
            plan = plan_active_allocation(
                allocation=active_key,
                strategy_holdings=holdings,
                cash_paise=int(active_book["cash_paise"]),
                reserved_cash_paise=int(active_book.get("reservations_paise", 0)),
                weights=target_info["weights"],
                closes_paise=scan.closes_paise,
                liquidity_reference_paise=scan.liquidity_reference_paise,
                stress_bps=stress_bps,
                quotes=(evidence.quotes or {})
                if evidence.market_state == "OPEN"
                else None,
                market_state=evidence.market_state,
            )
        except ReadinessError as exc:
            blockers.append(exc.code)
    blockers = sorted(set(blockers))
    if recheck is not None:
        second_snapshot, second_evidence = recheck()
        if (
            second_snapshot.digest() != snapshot.digest()
            or second_evidence.digest() != evidence.digest()
        ):
            blockers.append("EVIDENCE_CHANGED_DURING_CALCULATION")
        elif (
            second_evidence.current_session_open is not None
            and second_evidence.market_state == "PREOPEN"
            and _now_aware(second_evidence.request_time, "recheck time")
            >= second_evidence.current_session_open
        ):
            blockers.append("PREOPEN_EXPIRED_AT_OPEN")
    if (
        scan is not None
        and evidence.current_session_open is not None
        and evidence.market_state == "PREOPEN"
        and now >= evidence.current_session_open
    ):
        blockers.append("PREOPEN_EXPIRED_AT_OPEN")
    if (
        scan is not None
        and evidence.market_state == "OPEN"
        and evidence.current_session_close is not None
        and now >= evidence.current_session_close
    ):
        blockers.append("SESSION_BOUNDARY_CHANGED")
    blockers = sorted(set(blockers))
    blocked = bool(blockers)
    allocation_key = str(allocation_phase) if allocation_phase is not None else None
    strategy_rows: list[dict[str, Any]] = []
    external_rows: list[dict[str, Any]] = []
    if allocation_key is not None and plan is not None and not blocked:
        for symbol, row in sorted(plan["rows"].items()):
            security = scan.securities.get(symbol) if scan else None
            origins = sorted(
                {
                    str(lot.get("origin", "opening_statement"))
                    for lot in ledger.get("strategy_lots", [])
                    if lot.get("allocation") == allocation_key
                    and lot.get("symbol") == symbol
                }
            )
            row_report = {
                **row,
                "symbol": symbol,
                "exchange": security.exchange if security else "NSE",
                "isin": security.isin if security else None,
                "industry": security.industry if security else None,
                "ownership": "STRATEGY",
                "ledger_origins": origins,
                "simulated_ledger_component": "reconciled_fill" in origins,
                "status": "VERIFIED"
                if row["action"] not in {"BLOCKED", "NO_ACTION"}
                else "ILLUSTRATIVE"
                if row["action"] == "NO_ACTION"
                else "BLOCKED",
            }
            strategy_rows.append(row_report)
    strategy_symbol_totals = reconcile["totals"]["strategy_symbol_shares"]
    for symbol in sorted(strategy_symbol_totals):
        if any(r["symbol"] == symbol for r in strategy_rows):
            continue
        security = scan.securities.get(symbol) if scan else None
        by_alloc = strategy_symbol_totals[symbol]
        strategy_rows.append(
            {
                "symbol": symbol,
                "exchange": security.exchange if security else "NSE",
                "isin": security.isin if security else None,
                "industry": security.industry if security else None,
                "allocation": None,
                "held_shares": sum(by_alloc.values()),
                "target_shares": None,
                "requested_change": None,
                "volume_limited_change": None,
                "planned_change": None,
                "resulting_quantity": None,
                "ownership": "STRATEGY",
                "allocations": by_alloc,
                "status": "BLOCKED" if blocked else "ILLUSTRATIVE",
                "action": "HOLD",
                "reason": "OTHER_ALLOCATION_NOT_IN_ACTIVE_REVIEW"
                if not blocked
                else "BLOCKED_EVIDENCE",
            }
        )
    external_rows = [
        {
            "symbol": lot["symbol"],
            "isin": lot["isin"],
            "lot_id": lot["lot_id"],
            "shares": int(lot["shares"]),
            "ownership": "EXTERNAL",
            "managed_by": "EXTERNAL",
            "action": "HOLD_EXTERNAL",
            "status": "EXTERNAL_MANAGED",
            "reason": "EXTERNAL_MANUAL_HOLDING_NEVER_TRADED_BY_STRATEGY",
        }
        for lot in sorted(
            ledger.get("external_holdings", []),
            key=lambda r: (str(r.get("symbol")), str(r.get("lot_id"))),
        )
    ]
    candidate_rows: list[dict[str, Any]] = []
    if scan is not None:
        for rank, symbol in enumerate(scan.shortlist, start=1):
            security = scan.securities.get(symbol)
            row = next((r for r in strategy_rows if r["symbol"] == symbol), None)
            candidate_rows.append(
                {
                    "rank": rank,
                    "symbol": symbol,
                    "isin": security.isin if security else None,
                    "industry": security.industry if security else None,
                    "close_paise": scan.closes_paise.get(symbol),
                    "in_active_strategy_allocation": row is not None,
                    "action": (row or {}).get(
                        "action", "BLOCKED" if blocked else "NO_ACTION"
                    ),
                    "requested_change": (row or {}).get("requested_change"),
                    "planned_change": (row or {}).get("planned_change"),
                    "status": (row or {}).get(
                        "status", "BLOCKED" if blocked else "ILLUSTRATIVE"
                    ),
                    "per_stock_warnings": action_rows.get(symbol, {}),
                }
            )
    off_list_actions = [
        row
        for row in strategy_rows
        if scan is not None
        and row["symbol"] not in set(scan.shortlist)
        and row.get("held_shares", 0) > 0
    ]
    manual_rows = []
    for row in strategy_rows:
        if row.get("allocation") != allocation_key or blocked:
            continue
        if row.get("action") in {"BUY", "ADD", "TRIM", "EXIT"}:
            manual_rows.append(
                {
                    "action": row["action"],
                    "symbol": row["symbol"],
                    "exchange": row.get("exchange", "NSE"),
                    "isin": row.get("isin"),
                    "allocation": allocation_key,
                    "side": "BUY" if row["planned_change"] > 0 else "SELL",
                    "quantity": abs(int(row["planned_change"])),
                    "limit_price_paise": row.get("limit_price_paise"),
                    "reference_price_paise": row.get("execution_price_paise"),
                    "estimated_cash_effect_paise": row.get(
                        "estimated_cash_effect_paise"
                    ),
                    "estimated_fees_paise": row.get("estimated_fees_paise"),
                    "reason": row.get("reason"),
                    "status": row.get("status"),
                }
            )
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "policy_version": POLICY_VERSION,
        "profile": "Nifty 500 Selective Sizing - 4 rotating allocations (original rules)",
        "tariff_version": TARIFF_VERSION,
        "requested_at_ist": now.astimezone(IST).isoformat(),
        "generated_at_ist": now.astimezone(IST).isoformat(),
        "account_observed_at": snapshot.observed_at.isoformat(),
        "evidence_cutoff": evidence.request_time.isoformat(),
        "pricing_basis": "VERIFIED_OPEN_QUOTES"
        if evidence.market_state == "OPEN"
        else "COMPLETED_CLOSE_REFERENCE",
        "freshness": "FRESH_VERIFIED" if not blocked else "BLOCKED_STALE_OR_INCOMPLETE",
        "research_only": True,
        "live_trading_enabled": False,
        "manual_execution_only": True,
        "orders_submitted": 0,
        "account_id": ledger["account_id"],
        "assessment_status": "BLOCKED" if blocked else "VERIFIED_REVIEW",
        "blockers": blockers,
        "ranking_session": scan.session if scan else None,
        "ranking_receipt": scan.receipt if scan else None,
        "market_state": evidence.market_state,
        "expiry": (
            evidence.current_session_open.isoformat()
            if evidence.current_session_open and evidence.market_state == "PREOPEN"
            else evidence.current_session_close.isoformat()
            if evidence.current_session_close and evidence.market_state == "OPEN"
            else "NEW_EVIDENCE_OR_NEXT_SESSION_CHANGE"
        ),
        "cost_scenario_bps": cost_bps,
        "stress_extra_bps": stress_bps,
        "active_allocation": allocation_key,
        "cash": {
            "verified_cash": reconcile["snapshot_check"]["cash"],
            "settled_cash_paise": reconcile["totals"]["settled_cash_paise"],
            "unsettled_cash_paise": reconcile["totals"]["unsettled_cash_paise"],
            "allocations": {
                key: {
                    **dict(ledger["allocations"][key]),
                    "active": key == allocation_key,
                    "eligible_cash_paise": int(ledger["allocations"][key]["cash_paise"])
                    - int(ledger["allocations"][key].get("reservations_paise", 0)),
                }
                for key in PHASE_KEYS
            },
            "broker_ceiling_paise": reconcile["snapshot_check"]["cash"][
                "ceiling_paise"
            ],
        },
        "account_reconciliation": {
            "checklist": reconcile["snapshot_check"]["checklist"],
            "differences": reconcile["differences"],
            "issuer_overlaps": reconcile["issuer_overlaps"],
            "flags": reconcile["snapshot_check"]["flags"],
            "snapshot_digest": snapshot.digest(),
        },
        "strategies": {
            "name": "Nifty 500 Selective Sizing",
            "allocations": 4,
            "rotation_phases": list(PHASES),
        },
        "selective_sizing": target_info if not blocked else None,
        "allocation_plan": plan if plan is not None and not blocked else None,
        "holdings": strategy_rows,
        "external_holdings": external_rows,
        "shortlist_candidates": candidate_rows,
        "off_list_strategy_actions": off_list_actions,
        "manual_entry_table": manual_rows,
        "action_checks": action_rows,
        "quotes": market.get("quote_rows", {}),
        "warnings": sorted(set(market.get("warnings", []))),
        "evidence_checklist": market.get("checklist", []),
        "simulation": {
            "mode": "SIMULATED_LEDGER_ONLY",
            "orders_submitted": 0,
            "orders_file": None,
            "status": "NOT_SUBMITTED_MANUAL_ONLY",
            "orders": [
                {
                    "row_type": "SIMULATED",
                    "order_id": order.get("order_id"),
                    "allocation": order.get("allocation"),
                    "symbol": order.get("symbol"),
                    "side": order.get("side"),
                    "quantity": order.get("quantity"),
                    "filled_shares": order.get("filled_shares", 0),
                    "limit_price_paise": order.get("limit_price_paise"),
                    "status": order.get("status"),
                    "session": order.get("session"),
                }
                for order in ledger.get("orders", [])
            ],
            "strategy_lots": [
                {
                    "lot_id": lot.get("lot_id"),
                    "symbol": lot.get("symbol"),
                    "allocation": lot.get("allocation"),
                    "shares": lot.get("shares"),
                    "origin": lot.get("origin"),
                }
                for lot in ledger.get("strategy_lots", [])
            ],
        },
    }
    report["report_digest"] = canonical_digest(report)
    report["review_id"] = report["report_digest"][:16]
    report["status"] = report["assessment_status"]
    return report


def record_review(
    ledger_path: Path,
    review: Mapping[str, Any],
) -> dict[str, Any]:
    """Append review metadata without funding, rotating or rewriting prior reviews."""
    with _ledger_lock(ledger_path):
        ledger = load_ledger(ledger_path)
        if review.get("account_id") != ledger["account_id"]:
            raise ReadinessError("REVIEW_ACCOUNT_MISMATCH")
        session = str(review.get("ranking_session"))
        _date_parse(session, "ranking_session")
        phase = review.get("active_allocation")
        if phase is not None and str(phase) not in PHASE_KEYS:
            raise ReadinessError("REVIEW_ALLOCATION_INVALID")
        existing = next(
            (
                row
                for row in ledger["reviews"]
                if row.get("session") == session
                and row.get("report_digest") == review.get("report_digest")
            ),
            None,
        )
        if existing is not None:
            return {
                "status": "DUPLICATE_REVIEW_REFRESH",
                "review_id": existing["review_id"],
                "ledger": ledger,
            }
        recorded = {
            "review_id": review.get("review_id"),
            "session": session,
            "allocation": str(phase) if phase is not None else None,
            "report_digest": review.get("report_digest"),
            "recorded_at": datetime.now(UTC).isoformat(),
            "assessment_status": review.get("assessment_status"),
            "expires_at": review.get("expiry"),
        }
        ledger["reviews"].append(recorded)
        ledger["revision"] = int(ledger.get("revision", 0)) + 1
        save_ledger(ledger_path, ledger)
        return {
            "status": "REVIEW_RECORDED",
            "review_id": recorded["review_id"],
            "ledger": ledger,
        }


def dated_statement_review(
    *,
    request_time: datetime,
    statement_date: str,
    statement_receipt: str,
    reason: str,
    max_age_days: int = 7,
) -> dict[str, Any]:
    """Explicit stale dated-statement path when live API access is unavailable."""
    now = _now_aware(request_time, "request_time")
    day = _date_parse(statement_date, "statement_date")
    if not statement_receipt or not reason:
        raise ReadinessError("STATEMENT_EVIDENCE_MISSING")
    age = (now.astimezone(IST).date() - day).days
    if age < 0 or age > max_age_days:
        raise ReadinessError("STATEMENT_EXPIRED")
    return {
        "schema": "rotation4-dated-statement-review@v1",
        "research_only": True,
        "live_trading_enabled": False,
        "assessment_status": "DATED_STATEMENT_ONLY_STALE",
        "live_quantities_available": False,
        "requested_at_ist": now.astimezone(IST).isoformat(),
        "statement_date": statement_date,
        "statement_age_days": age,
        "freshness_limit_days": max_age_days,
        "statement_receipt_sha256": hashlib.sha256(
            statement_receipt.encode()
        ).hexdigest(),
        "reason": reason,
        "blockers": ["LIVE_ACCESS_UNAVAILABLE", "STALE_STATEMENT_NO_LIVE_QUANTITIES"],
        "manual_entry_table": [],
        "orders_submitted": 0,
    }


def render_report_text(report: Mapping[str, Any]) -> str:  # noqa: C901
    """Render a human-readable private report with a manual Angel One entry table."""
    sections: list[str] = []
    sections.append(
        "# Rotation-4 Selective Sizing private review (research only, manual execution)"
    )
    sections.append(
        f"Status: {report.get('assessment_status')}  Review: {report.get('review_id')}"
    )
    sections.append(
        f"Requested (IST): {report.get('requested_at_ist')}  Ranking session: {report.get('ranking_session')}"
    )
    sections.append(
        f"Market state: {report.get('market_state')}  Pricing basis: {report.get('pricing_basis')}  "
        f"Expiry: {report.get('expiry')}  Freshness: {report.get('freshness')}"
    )
    sections.append(
        f"Active allocation: {report.get('active_allocation')}  Cost scenario: {report.get('cost_scenario_bps')} bps  "
        f"Account observed: {report.get('account_observed_at')}  Evidence cutoff: {report.get('evidence_cutoff')}"
    )
    sections.append(f"Ranking receipt: {report.get('ranking_receipt')}")
    sections.append("")
    if report.get("blockers"):
        sections.append("Blockers: " + ", ".join(report["blockers"]))
    cash = report.get("cash", {})
    sections.append(
        f"Verified cash: {format_inr((cash.get('verified_cash') or {}).get('usable_paise'))}; "
        f"settled ledger: {format_inr(cash.get('settled_cash_paise'))}; "
        f"unsettled: {format_inr(cash.get('unsettled_cash_paise'))}"
    )
    sections.append("")
    sections.append("## Allocation cash")
    allocation_rows = [
        [
            str(key),
            format_inr(part.get("cash_paise")),
            format_inr(part.get("unsettled_cash_paise")),
            format_inr(part.get("reservations_paise")),
            str(len(part.get("pending_sales") or [])),
            "ACTIVE" if part.get("active") else "HOLD",
        ]
        for key, part in (cash.get("allocations") or {}).items()
    ]
    sections.append(
        _table(
            [
                "Phase",
                "Cash ₹",
                "Unsettled ₹",
                "Reservations ₹",
                "Pending sales",
                "Review",
            ],
            allocation_rows,
        )
        if allocation_rows
        else "No ledger allocations."
    )
    plan = report.get("allocation_plan")
    if plan:
        sections.append(
            "Active plan: "
            f"equity {format_inr(plan.get('equity_paise'))}; "
            f"settled cash {format_inr(plan.get('settled_cash_paise'))}; "
            f"existing reservations {format_inr(plan.get('reserved_cash_paise'))}; "
            f"new buy reservations {format_inr(plan.get('reserved_buy_cost_paise'))}; "
            f"cash after new reservations {format_inr(plan.get('cash_after_reservation_paise'))}; "
            f"unsettled sale proceeds not reinvested {format_inr(plan.get('unsettled_sale_proceeds_not_reinvested'))}"
        )
    sections.append("")
    sections.append("## Manual Angel One entry table (active allocation)")
    headers = [
        "Action",
        "Symbol",
        "Exchange",
        "ISIN",
        "Qty",
        "Limit ₹",
        "Ref ₹",
        "Est. cash ₹",
        "Status",
        "Reason",
    ]
    if report.get("manual_entry_table"):
        rows = [
            [
                str(row["action"]),
                str(row["symbol"]),
                str(row["exchange"]),
                str(row.get("isin") or "-"),
                str(row["quantity"]),
                format_inr(row.get("limit_price_paise"))
                if row.get("limit_price_paise") is not None
                else "-",
                format_inr(row.get("reference_price_paise")),
                format_inr(row.get("estimated_cash_effect_paise")),
                str(row.get("status")),
                str(row.get("reason")),
            ]
            for row in report["manual_entry_table"]
        ]
        sections.append(_table(headers, rows))
    else:
        sections.append(
            "No verified manual entry rows (blocked, no change, or manual-only review)."
        )
    sections.append("")
    sections.append("## Holdings")
    headers = [
        "Symbol",
        "ISIN",
        "Ownership",
        "Action",
        "Held",
        "Target",
        "Requested",
        "Planned",
        "Result",
        "Status",
    ]
    rows = []
    for row in report.get("holdings", []):
        rows.append(
            [
                str(row.get("symbol")),
                str(row.get("isin") or "-"),
                str(row.get("ownership")),
                str(row.get("action")),
                str(row.get("held_shares", "-")),
                str(row.get("target_shares", "-")),
                str(row.get("requested_change", "-")),
                str(row.get("planned_change", "-")),
                str(row.get("resulting_quantity", "-")),
                str(row.get("status")),
            ]
        )
    for row in report.get("external_holdings", []):
        rows.append(
            [
                str(row.get("symbol")),
                str(row.get("isin") or "-"),
                "EXTERNAL",
                "HOLD_EXTERNAL",
                str(row.get("shares")),
                "-",
                "-",
                "-",
                str(row.get("shares")),
                "EXTERNAL_MANAGED",
            ]
        )
    sections.append(_table(headers, rows) if rows else "No holdings.")
    sections.append("")
    sections.append("## Shortlist candidates (up to 10)")
    headers = [
        "Rank",
        "Symbol",
        "ISIN",
        "Industry",
        "Close ₹",
        "Action",
        "Planned",
        "Status",
    ]
    rows = [
        [
            str(row.get("rank")),
            str(row.get("symbol")),
            str(row.get("isin") or "-"),
            str(row.get("industry") or "-"),
            format_inr(row.get("close_paise")),
            str(row.get("action")),
            str(row.get("planned_change", "-")),
            str(row.get("status")),
        ]
        for row in report.get("shortlist_candidates", [])
    ]
    sections.append(_table(headers, rows) if rows else "No verified shortlist.")
    sections.append("")
    if report.get("off_list_strategy_actions"):
        sections.append("## Off-list strategy actions")
        off_rows = [
            [
                str(row.get("symbol")),
                str(row.get("action")),
                str(row.get("held_shares")),
                str(row.get("planned_change", "-")),
                str(row.get("reason")),
            ]
            for row in report["off_list_strategy_actions"]
        ]
        sections.append(
            _table(["Symbol", "Action", "Held", "Planned", "Reason"], off_rows)
        )
        sections.append("")
    if report.get("quotes"):
        sections.append("## Verified quote observations")
        quote_rows = [
            [
                str(symbol),
                str(row.get("status")),
                format_inr(row.get("bid_paise")),
                format_inr(row.get("ask_paise")),
                format_inr(row.get("last_paise")),
                str(row.get("quoted_at") or "-"),
                ",".join(row.get("issues") or []) or "-",
            ]
            for symbol, row in sorted(report["quotes"].items())
        ]
        sections.append(
            _table(
                ["Symbol", "Status", "Bid ₹", "Ask ₹", "Last ₹", "Quoted at", "Issues"],
                quote_rows,
            )
        )
        sections.append("")
    simulated_orders = (report.get("simulation") or {}).get("orders") or []
    if simulated_orders:
        sections.append("## Simulated ledger orders (never submitted to broker)")
        simulated_rows = [
            [
                str(row.get("order_id")),
                str(row.get("allocation")),
                str(row.get("symbol")),
                str(row.get("side")),
                str(row.get("quantity")),
                str(row.get("filled_shares")),
                format_inr(row.get("limit_price_paise"))
                if row.get("limit_price_paise") is not None
                else "-",
                str(row.get("status")),
                str(row.get("row_type")),
            ]
            for row in simulated_orders
        ]
        sections.append(
            _table(
                [
                    "Order",
                    "Phase",
                    "Symbol",
                    "Side",
                    "Qty",
                    "Filled",
                    "Limit ₹",
                    "Status",
                    "Row type",
                ],
                simulated_rows,
            )
        )
        sections.append("")
    if report.get("warnings"):
        sections.append("Warnings: " + "; ".join(report["warnings"]))
    if report.get("evidence_checklist"):
        sections.append("")
        sections.append("## Evidence checklist")
        sections.extend(
            f"- {item.get('check')}: {item.get('status')} ({item.get('source')}); {item.get('resolution')}"
            for item in report["evidence_checklist"]
        )
    sections.append("")
    sections.append(
        "Research only. No order was placed, modified or cancelled. Manual Angel One entry only. "
        "Never use stale evidence as a live assessment."
    )
    return "\n".join(sections) + "\n"


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))
    lines = [
        " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
        "-+-".join("-" * w for w in widths),
    ]
    lines.extend(
        " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) for row in rows
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Existing registered read-only adapter bridge and CLI
# ---------------------------------------------------------------------------


def _decimal_paise(value: Any, label: str) -> int:
    try:
        amount = Decimal(str(value))
    except Exception as exc:
        raise ReadinessError("INVALID_BROKER_AMOUNT", label) from exc
    if not amount.is_finite() or amount < 0:
        raise ReadinessError("INVALID_BROKER_AMOUNT", label)
    paise = amount * 100
    if paise != paise.to_integral_value():
        raise ReadinessError("FRACTIONAL_PAISE_IN_BROKER_AMOUNT", label)
    return int(paise)


def snapshot_from_angel_one_client(  # noqa: C901
    client: Any,
    *,
    account_id: str,
    observed_at: datetime,
    expected_account_id: str | None = None,
    payout_status: str | None = None,
    payout_resolved: bool = False,
    payout_reference: str | None = None,
    funds_semantics: Mapping[str, bool] | None = None,
    returned_account_ids: tuple[str, ...] = (),
) -> BrokerSnapshot:
    """Map the existing read-only AngelOneClient into the fail-closed snapshot model.

    The default semantics and payout status remain deliberately unverified: a live
    caller must supply documented broker semantics or the review stays blocked.
    """
    observed = _now_aware(observed_at, "observed_at")
    try:
        funds_evidence = client.funds_evidence()
        keys = [name for name in dir(funds_evidence) if not name.startswith("_")]
        if not {"available", "net", "payout"}.issubset(keys):
            raise ReadinessError("FUNDS_CONTRACT_INVALID")
        available = _decimal_paise(funds_evidence.available, "available")
        net = _decimal_paise(funds_evidence.net, "net")
        payout_value = funds_evidence.payout
        if payout_value is None:
            utilised = None
            status = payout_status or "UNKNOWN"
        else:
            utilised = _decimal_paise(payout_value, "payout")
            status = payout_status or ("NONE" if utilised == 0 else "UNKNOWN")
    except PortfolioError as exc:
        available = net = 0
        utilised = None
        status = "UNKNOWN"
        funds = FundsSnapshot(provider_status="FAILED", failure_code=exc.code)
    else:
        funds = FundsSnapshot(
            provider_status="OK",
            available_paise=available,
            net_paise=net,
            utilised_payout_paise=utilised,
            payout_status=status,
            payout_resolved=payout_resolved,
            payout_reference=payout_reference,
            semantics=funds_semantics,
            observed_at=observed.isoformat(),
        )

    def section(
        name: str, reader: Callable[[], Any], mapper: Callable[[Any], dict[str, Any]]
    ):
        try:
            snapshot = reader()
            rows = tuple(mapper(row) for row in snapshot.rows)
            limitations = tuple(getattr(snapshot, "limitations", ()))
            if limitations:
                joined = ",".join(str(item) for item in limitations)
                status = "TRUNCATED" if "TRUNCATED" in joined else "FAILED"
                return SectionRead(status=status, rows=rows, limitation=joined)
            return SectionRead(
                status="CONFIRMED_EMPTY" if not rows else "OK", rows=rows
            )
        except PortfolioError as exc:
            return SectionRead(status="FAILED", limitation=exc.code)

    def norm_symbol(value: Any) -> str:
        return str(value).upper().removesuffix("-EQ")

    def whole_quantity(value: Any, label: str, *, positive: bool = False) -> int:
        try:
            amount = Decimal(str(value))
        except Exception as exc:
            raise ReadinessError("INVALID_BROKER_QUANTITY", label) from exc
        if not amount.is_finite() or amount != amount.to_integral_value():
            raise ReadinessError("INVALID_BROKER_QUANTITY", label)
        if positive and amount <= 0:
            raise ReadinessError("INVALID_BROKER_QUANTITY", label)
        return int(amount)

    def holdings_map(row: Any) -> dict[str, Any]:
        return {
            "symbol": norm_symbol(row.symbol),
            "isin": getattr(row, "isin", None),
            "settled_shares": whole_quantity(row.quantity, "holding quantity"),
            "unsettled_shares": whole_quantity(
                getattr(row, "t1_quantity", 0), "holding t1 quantity"
            ),
        }

    holdings = section("holdings", client.holdings, holdings_map)
    positions = section(
        "positions",
        client.positions,
        lambda row: {
            "symbol": norm_symbol(row.symbol),
            "exchange": getattr(row, "exchange", None),
            "quantity": whole_quantity(row.quantity, "position quantity"),
        },
    )
    orders = section(
        "orders",
        client.orders,
        lambda row: {
            "order_id": row.order_id,
            "symbol": norm_symbol(row.symbol),
            "side": row.side,
            "status": row.status,
            "quantity": whole_quantity(row.quantity, "order quantity"),
            "filled_quantity": whole_quantity(
                row.filled_quantity, "order filled quantity"
            ),
            "pending_quantity": whole_quantity(
                row.pending_quantity, "order pending quantity"
            ),
            "exchange": getattr(row, "exchange", None),
        },
    )
    trades = section(
        "trades",
        client.trades,
        lambda row: {
            "trade_id": row.trade_id,
            "order_id": row.order_id,
            "symbol": norm_symbol(row.symbol),
            "side": row.side,
            "quantity": whole_quantity(row.quantity, "trade quantity"),
        },
    )
    gtts = section(
        "gtts",
        getattr(client, "checked_gtt_rules", None) or client.gtt_rules,
        lambda row: {
            "rule_id": row.rule_id,
            "symbol": norm_symbol(row.symbol),
            "side": row.side,
            "status": row.status,
            "quantity": whole_quantity(row.quantity, "gtt quantity", positive=True),
        },
    )
    if expected_account_id is not None and account_id != expected_account_id:
        raise ReadinessError("ACCOUNT_MISMATCH")
    return BrokerSnapshot(
        account_id=account_id,
        observed_at=observed,
        funds=funds,
        holdings=holdings,
        positions=positions,
        orders=orders,
        trades=trades,
        gtts=gtts,
        returned_account_ids=returned_account_ids,
    )


def read_registered_broker_snapshot(
    root: Path,
    *,
    observed_at: datetime,
    expected_account_id: str | None = None,
    payout_status: str | None = None,
    payout_resolved: bool = False,
    payout_reference: str | None = None,
    funds_semantics: Mapping[str, bool] | None = None,
) -> BrokerSnapshot:
    """Use the existing registered read-only Angel One client; never writes orders.

    Run only with authorized private credential injection and no terminal logging.
    """
    accounts = list_accounts(root)
    if len(accounts) != 1:
        raise ReadinessError("REGISTERED_ACCOUNT_COUNT_INVALID")
    account = accounts[0]
    if expected_account_id is not None and account.account_id != expected_account_id:
        raise ReadinessError("ACCOUNT_MISMATCH")
    identity, client = open_connector(account.broker, account.credential_prefix)
    if not identity_matches(root, account_id=account.account_id, client_code=identity):
        raise ReadinessError("ACCOUNT_IDENTITY_MISMATCH")
    try:
        client.login()
    except PortfolioError as exc:
        raise ReadinessError("BROKER_AUTH_FAILED", exc.code) from exc
    returned = getattr(client, "authenticated_client_code", None)
    if returned is not None and returned != identity:
        raise ReadinessError("ACCOUNT_IDENTITY_MISMATCH")
    return snapshot_from_angel_one_client(
        client,
        account_id=account.account_id,
        observed_at=observed_at,
        expected_account_id=expected_account_id,
        payout_status=payout_status,
        payout_resolved=payout_resolved,
        payout_reference=payout_reference,
        funds_semantics=funds_semantics,
        returned_account_ids=(str(returned),) if returned else (),
    )


def synthetic_demo_fixture() -> tuple[dict[str, Any], BrokerSnapshot, MarketEvidence]:
    """Build an unmistakably synthetic private demo ledger and verified review input."""
    symbols = [
        "SYNRELIANCE",
        "SYNTCS",
        "SYNINFY",
        "SYNHDFCBANK",
        "SYNICICIBANK",
        "SYNSBIN",
        "SYNITC",
        "SYNLT",
        "SYNBHARTI",
        "SYNAXIS",
        "SYNHINDUNI",
        "SYNKOTAK",
    ]
    industries = [
        "SyntheticEnergy",
        "SyntheticIT",
        "SyntheticIT",
        "SyntheticBank",
        "SyntheticBank",
        "SyntheticFinancial",
        "SyntheticFMCG",
        "SyntheticInfra",
        "SyntheticTelecom",
        "SyntheticAuto",
        "SyntheticFMCG",
        "SyntheticPower",
    ]
    securities: dict[str, Security] = {}
    for index, symbol in enumerate(symbols):
        for check in "0123456789":
            isin = f"INE{9000 + index:04X}A010{check}"
            if valid_isin(isin):
                securities[symbol] = Security(symbol, isin, industries[index])
                break
        if symbol not in securities:
            raise ReadinessError("DEMO_FIXTURE_FAILURE")
    ranking = tuple(symbols)
    shortlist = tuple(
        rotation.choose(list(ranking), {s: v.industry for s, v in securities.items()})
    )
    closes = {symbol: (index + 1) * 12_345 for index, symbol in enumerate(symbols)}
    action_checks = {
        symbol: ActionCheck(
            symbol=symbol,
            isin=sec.isin,
            coverage="VERIFIED",
            checked_through="2026-12-18",
        )
        for symbol, sec in securities.items()
    }
    returns = [0.01 if i % 2 else -0.009 for i in range(232)] + [
        0.06 if i % 2 else -0.06 for i in range(20)
    ]
    scan = SessionScan(
        session="2026-12-18",
        receipt="synthetic-scan-receipt-2026-12-18",
        ranking=ranking,
        shortlist=shortlist,
        securities=securities,
        closes_paise=closes,
        breadth_pct=45.0,
        median_pct=0.0,
        reference_returns=tuple(returns),
        liquidity_reference_paise=dict.fromkeys(symbols, 10**11),
        action_checks=action_checks,
        calendar_verified=True,
    )
    holdings_rows = (
        {
            "symbol": symbols[0],
            "isin": securities[symbols[0]].isin,
            "settled_shares": 25,
            "unsettled_shares": 0,
        },
        {
            "symbol": symbols[10],
            "isin": securities[symbols[10]].isin,
            "settled_shares": 5,
            "unsettled_shares": 0,
        },
        {
            "symbol": symbols[11],
            "isin": securities[symbols[11]].isin,
            "settled_shares": 7,
            "unsettled_shares": 0,
        },
    )
    snapshot = BrokerSnapshot(
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
        funds=FundsSnapshot(
            available_paise=DEFAULT_OPENING_CASH_PAISE,
            net_paise=DEFAULT_OPENING_CASH_PAISE,
            utilised_payout_paise=0,
            payout_status="NONE",
            semantics={
                "available_includes_unsettled_credits": False,
                "available_includes_blocked": False,
                "available_includes_reservations": False,
                "available_includes_borrowings": False,
                "available_includes_collateral": False,
            },
            observed_at="2026-12-18T15:45:00+05:30",
            statement_reference="synthetic-statement",
        ),
        holdings=SectionRead(status="OK", rows=holdings_rows),
        positions=SectionRead(status="CONFIRMED_EMPTY"),
        orders=SectionRead(status="CONFIRMED_EMPTY"),
        trades=SectionRead(status="CONFIRMED_EMPTY"),
        gtts=SectionRead(status="CONFIRMED_EMPTY"),
    )
    proposal = propose_opening_inventory(
        account_id="synthetic-account",
        opening_session="2026-12-18",
        snapshot=snapshot,
        strategy_assignments=[
            {
                "lot_id": "synthetic-open-1",
                "symbol": symbols[0],
                "isin": securities[symbols[0]].isin,
                "allocation": "0",
                "shares": 25,
            },
            {
                "lot_id": "synthetic-open-2",
                "symbol": symbols[10],
                "isin": securities[symbols[10]].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "synthetic-external-1",
                "symbol": symbols[11],
                "isin": securities[symbols[11]].isin,
                "shares": 7,
                "source_receipt": "synthetic-manual-statement",
            }
        ],
        source_receipts=["synthetic-statement-receipt"],
    )
    if proposal["status"] != "AWAITING_OWNER_CONFIRMATION":
        raise ReadinessError("DEMO_SETUP_NOT_CONFIRMABLE", str(proposal["blockers"]))
    with tempfile.TemporaryDirectory(prefix="rotation4-demo-") as folder:
        path = Path(folder) / "ledger.json"
        ledger = initialize_ledger(
            proposal,
            Confirmation(
                approved=True,
                proposal_digest=proposal["proposal_digest"],
                confirmed_by="synthetic-owner",
                confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
                reference="synthetic-confirmation",
            ),
            path=path,
        )
    evidence = MarketEvidence(
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session="2026-12-18",
        current_session_open=None,
        current_session_close=None,
        scans={"2026-12-18": scan},
        quotes={},
        exchange_sessions=("2026-12-18",),
    )
    return ledger, snapshot, evidence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only 4-session Selective Sizing portfolio review and manual basket preparation"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo")
    demo.add_argument("--output", type=Path, required=True)
    statement = commands.add_parser("statement-review")
    statement.add_argument("--requested-at", required=True)
    statement.add_argument("--statement-date", required=True)
    statement.add_argument("--statement-receipt", required=True)
    statement.add_argument("--reason", required=True)
    statement.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            ledger, snapshot, evidence = synthetic_demo_fixture()
            review = run_review(
                ledger,
                snapshot,
                evidence,
                request_time=evidence.request_time,
                cost_bps=25,
                recheck=lambda: (snapshot, evidence),
            )
            args.output.mkdir(parents=True, exist_ok=True)
            json_path = args.output / "rotation4_synthetic_review.json"
            text_path = args.output / "rotation4_synthetic_review.txt"
            json_path.write_text(
                json.dumps(review, indent=2, sort_keys=True, allow_nan=False) + "\n"
            )
            text_path.write_text(render_report_text(review))
            os.chmod(json_path, 0o600)
            os.chmod(text_path, 0o600)
            print(
                json.dumps(
                    {
                        "status": review["assessment_status"],
                        "review_id": review["review_id"],
                        "json": str(json_path),
                        "text": str(text_path),
                    }
                )
            )
            return 0
        requested = _iso_parse(args.requested_at, "requested_at")
        result = dated_statement_review(
            request_time=requested,
            statement_date=args.statement_date,
            statement_receipt=args.statement_receipt,
            reason=args.reason,
        )
        encoded = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output is not None:
            args.output.write_text(encoded)
            os.chmod(args.output, 0o600)
        else:
            print(encoded, end="")
        return 0
    except ReadinessError as exc:
        print(json.dumps({"status": "BLOCKED", "error": exc.code, "detail": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
