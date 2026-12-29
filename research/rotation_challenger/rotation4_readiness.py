"""Verified 4-session Selective Sizing portfolio review and manual basket preparation.

Research-only, read-only and manual.  This module never places, modifies or cancels a
broker order, never writes an order file and never persists broker credentials or raw
broker payloads.  Private ledger files are explicit caller-supplied paths.
"""

from __future__ import annotations

import argparse
import base64
import copy
import csv
import fcntl
import gzip
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_CEILING, Decimal, localcontext
from email.utils import parsedate_to_datetime
from math import isfinite
from pathlib import Path
from statistics import stdev
from typing import Any
from zoneinfo import ZoneInfo

import delivery_bear_hold
import delivery_costs
import delivery_full_target
import delivery_paper_preview as shadow
import delivery_session_plan as session_plan
import delivery_sideways_exposure as sideways
import portfolio_research as research
import rotation

from swing_trading_ai_assistant.portfolio.accounts import (
    identity_matches,
    list_accounts,
)
from swing_trading_ai_assistant.portfolio.angel_one import parse_rms_funds_evidence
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
ACCOUNT_ISSUER_CAP = Decimal("0.10")
ACCOUNT_SECTOR_CAP = Decimal("0.25")
CONCENTRATION_TOLERANCE = Decimal("0.0005")
STRESS_BPS_BY_COST = {25: 0, 50: 25}
SECONDARY_COVERAGE = "SECONDARY_COVERAGE_UNVERIFIED"
DEFAULT_OPENING_CASH_PAISE = 100_000_000
CLEAR_ACTION = "ACTION_COVERAGE_VERIFIED"
QUOTE_MAX_AGE = timedelta(minutes=15)
UPSTOX_MARKET_STATUS_URL = "https://api.upstox.com/v2/market/status/NSE"
UPSTOX_SUSPENDED_INSTRUMENTS_URL = (
    "https://assets.upstox.com/market-quote/instruments/exchange/"
    "suspended-instrument.json.gz"
)
QUOTE_STATUS_MAX_FILE_AGE = timedelta(hours=24)
QUOTE_STATUS_MAX_COMPRESSED_BYTES = 4_000_000
QUOTE_STATUS_MAX_DECOMPRESSED_BYTES = 50_000_000
TERMINAL_ORDER_STATES = {"REJECTED", "CANCELLED", "COMPLETE", "FILLED", "EXPIRED"}
ACTIVE_GTT_STATUSES = frozenset({"NEW"})
TERMINAL_GTT_STATUSES = frozenset(
    {"CANCELLED", "CANCELED", "TRIGGERED", "TRIGGERED_EXECUTED", "EXPIRED"}
)
_LEDGER_OPEN_ORDER_STATES = frozenset({"ACKNOWLEDGED", "UNKNOWN", "PARTIALLY_FILLED"})
_SYNCABLE_GTT_STATUSES = frozenset({"NEW"}) | TERMINAL_GTT_STATUSES
_BROKER_OPEN_ORDER_STATUSES = frozenset(
    {
        "ACKNOWLEDGED",
        "OPEN",
        "PENDING",
        "MODIFY_PENDING",
        "CANCEL_PENDING",
        "MODIFY_REQ_RECEIVED",
        "CANCEL_REQ_RECEIVED",
        "AMO_REQ_RECEIVED",
    }
)
_GTT_EVENT_KEYS = frozenset(
    {
        "event_id",
        "rule_id",
        "kind",
        "observed_at",
        "snapshot_digest",
        "source_receipt",
        "gtt",
        "digest",
    }
)
_GTT_KEYS = frozenset({"rule_id", "symbol", "side", "quantity", "status", "managed_by"})
_GTT_EVENT_DIFF_CODES = {
    "EXTERNAL_GTT_EVENT_DIGEST_MISMATCH": "external_gtt_event_digest",
    "EXTERNAL_GTT_UNKNOWN_RULE": "external_gtt_unknown_rule",
    "EXTERNAL_GTT_TERMINAL_RESURRECTION": "external_gtt_terminal_resurrection",
    "EXTERNAL_GTT_COMMITMENT_MISMATCH": "external_gtt_commitment_mismatch",
    "EXTERNAL_GTT_ALREADY_REGISTERED": "external_gtt_already_registered",
}
_SETTLEMENT_EVIDENCE_SCHEMA = "rotation4-settlement-evidence@v1"
_SETTLEMENT_EVIDENCE_KEYS = frozenset(
    {
        "schema",
        "account_id",
        "statement_reference",
        "statement_date",
        "settled_at",
        "purchase_settlements",
        "sale_settlements",
    }
)
_ACTION_COVERAGE_SCHEMA = "rotation4-action-coverage@v1"
_ACTION_COVERAGE_DRAFT_SCHEMA = "rotation4-action-coverage-draft@v1"
_ACTION_CONTRACT_SCHEMA = "rotation4-action-source-contract@v1"
_ACTION_COVERAGE_REPORT_SCHEMA = "rotation4-action-coverage-report@v1"
_ACTION_COVERAGE_EVENT_TYPES = frozenset(
    {
        "DIVIDEND",
        "SPLIT",
        "BONUS",
        "RIGHTS",
        "MERGER",
        "DEMERGER",
        "SUSPENSION",
        "DELISTING",
        "SYMBOL_CHANGE",
    }
)
_ACTION_COVERAGE_SOURCE_KINDS = frozenset(
    {"NSE_CLEARING_COMPLETE_REPORT", "NSE_CM_ORDERED_ACTION_FEED"}
)
_ACTION_COVERAGE_OUTCOMES = (
    "CONFLICT",
    "FAILED_LOOKUP",
    "KNOWN_ACTION",
    "NO_MATCHING_EVENT",
    "RECONCILED_EVENT",
    "UNSUPPORTED_IDENTITY",
    "VERIFIED_ABSENCE",
)
_ACTION_CONTRACT_KEYS = frozenset(
    {
        "schema",
        "contract_id",
        "provider",
        "source_kind",
        "product_code",
        "contract_version",
        "publisher",
        "authentication_method",
        "provenance_note",
        "issued_at",
        "valid_from",
        "valid_through",
        "exchange",
        "segment",
        "covered_series",
        "covered_instruments",
        "member_exposure_limited",
        "event_types_covered",
        "release_chain_model",
        "record_model",
        "effective_date_basis",
        "identity_binding",
        "pagination_model",
        "zero_event_semantics",
        "empty_release_certifies_absence",
        "amendments_covered",
        "cancellations_covered",
        "cancellation_policy",
        "ambiguous_cancellation_fails_closed",
        "watermark_semantics",
        "watermark_max_age_seconds",
        "max_publication_lag_seconds",
        "terms_support_policy",
        "license",
    }
)
_ACTION_LICENSE_KEYS = frozenset(
    {
        "license_id",
        "license_ref",
        "terms_sha256",
        "valid_from",
        "valid_through",
        "local_personal_use_permitted",
    }
)
_ACTION_RELEASE_KEYS = frozenset(
    {
        "release_seq",
        "release_kind",
        "previous_release_sha256",
        "since_watermark",
        "watermark",
        "issued_at",
        "published_at",
        "retrieved_at",
        "effective_from",
        "effective_through",
        "contract_sha256",
        "page_count",
        "pages",
        "declared_row_count",
        "control_total",
        "payload_sha256",
        "source_artifact_sha256",
        "provenance_receipt",
    }
)
_ACTION_DRAFT_RELEASE_KEYS = _ACTION_RELEASE_KEYS - {
    "previous_release_sha256",
    "contract_sha256",
    "payload_sha256",
}
_ACTION_PAGE_KEYS = frozenset({"page_index", "row_count", "events", "page_sha256"})
_ACTION_DRAFT_PAGE_KEYS = frozenset({"page_index", "row_count", "events"})
_ACTION_EVENT_KEYS = frozenset(
    {
        "record_id",
        "record_kind",
        "event_id",
        "isin",
        "symbol",
        "series",
        "action_type",
        "ex_date",
        "announced_at",
        "terms",
        "terms_sha256",
        "unsupported_terms",
        "terms_complete",
    }
)
_ACTION_SUMMARY_KEYS = frozenset(
    {
        "schema",
        "chain_status",
        "all_required_absence",
        "window_from",
        "window_through",
        "checked_through",
        "cutoff",
        "bundle_sha256",
        "contract_digest",
        "contract_id",
        "provider",
        "source_kind",
        "license_id",
        "license_terms_sha256",
        "effective_from",
        "effective_through",
        "release_count_total",
        "releases_applied",
        "excluded_after_cutoff",
        "last_applied_release_seq",
        "last_watermark",
        "last_release_sha256",
        "errors",
        "blockers",
        "counts",
        "per_symbol",
    }
)
_ACTION_PER_SYMBOL_REPORT_KEYS = frozenset(
    {
        "symbol",
        "isin",
        "series",
        "coverage_outcome",
        "coverage_outcome_detail",
        "verified_absence",
        "active_event_ids",
        "active_events",
        "cancelled_event_ids",
        "cancelled_events",
        "revision_history",
        "prior_warnings",
        "prior_observations",
        "warnings",
        "unsupported_terms",
        "action_check",
    }
)
_ACTION_CHECK_DICT_KEYS = frozenset(
    {
        "symbol",
        "isin",
        "coverage",
        "checked_through",
        "events",
        "warnings",
        "revision",
        "cancelled_revision",
        "unsupported_terms",
    }
)
_ACTION_SECRET_MARKERS = (
    "password",
    "api_key",
    "apikey",
    "authorization:",
    "bearer ",
    "client_secret",
    "token=",
)
_AMBIGUOUS_FILL_RESOLUTION_PATHS = (
    "reconcile-external-trade (explicit external attribution with fresh trade/order snapshot and receipt)",
    "reconcile-strategy-trade (explicit strategy attribution with allocation, isin, net_cash_paise and trade/order snapshot)",
    "dated broker statement/contract confirmation reviewed by owner (never auto-assigned)",
)
FILL_EVIDENCE_FIELDS = (
    "reported_at",
    "exchange",
    "exchange_order_id",
    "order_reported_at",
    "symbol_token",
    "product_type",
    "trade_value_paise",
)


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
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True, repr=False)
class FundsSnapshot:
    provider_status: str = "OK"  # OK, CONFIRMED_EMPTY, NULL, FAILED, TRUNCATED
    available_paise: int | None = None
    net_paise: int | None = None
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
    withdrawable_paise: int | None = None
    component_inclusion: Mapping[str, str] | None = None
    component_attested_paise: Mapping[str, int] | None = None
    rms_fields: Mapping[str, tuple[str, int | None]] | None = None
    statement_date: str | None = None
    evidence_schema: str | None = None
    evidence_errors: tuple[str, ...] = ()
    owner_attestation: bool = False
    owner_attestation_reference: str | None = None
    owner_attestation_digest: str | None = None
    owner_attestation_reserve_bps: int | None = None
    owner_attestation_attested_at: str | None = None
    owner_attestation_gtt_confirmations: tuple[tuple[str, str], ...] = ()
    owner_attestation_gtt_confirmations_digest: str | None = None

    def __repr__(self) -> str:
        return "FundsSnapshot(<redacted>)"

    def state_payload(self) -> dict[str, Any]:
        """Economic and provenance state without observation timestamps."""
        payload = dict(self.__dict__)
        payload.pop("observed_at", None)
        if not _owner_attestation_provenance_active(self):
            for field in _OWNER_ATTESTATION_PROVENANCE_FIELDS:
                payload.pop(field, None)
        return payload


_OWNER_ATTESTATION_PROVENANCE_FIELDS = (
    "owner_attestation",
    "owner_attestation_reference",
    "owner_attestation_digest",
    "owner_attestation_reserve_bps",
    "owner_attestation_attested_at",
    "owner_attestation_gtt_confirmations",
    "owner_attestation_gtt_confirmations_digest",
)


def _owner_attestation_provenance_active(funds: FundsSnapshot) -> bool:
    return bool(
        funds.owner_attestation
        or funds.owner_attestation_reference is not None
        or funds.owner_attestation_digest is not None
        or funds.owner_attestation_reserve_bps is not None
        or funds.owner_attestation_attested_at is not None
        or funds.owner_attestation_gtt_confirmations
        or funds.owner_attestation_gtt_confirmations_digest is not None
    )


def _funds_digest_payload(funds: FundsSnapshot) -> dict[str, Any]:
    payload = dict(funds.__dict__)
    if not _owner_attestation_provenance_active(funds):
        for field in _OWNER_ATTESTATION_PROVENANCE_FIELDS:
            payload.pop(field, None)
    return payload


@dataclass(frozen=True, repr=False)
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

    def __repr__(self) -> str:
        return "BrokerSnapshot(<redacted>)"

    def _state_payload(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "returned_account_ids": self.returned_account_ids,
            "funds": self.funds.state_payload(),
            "sections": {
                name: {
                    "status": section.status,
                    "rows": section.rows,
                    "limitation": section.limitation,
                    "limitations": section.limitations,
                    "pagination_complete": section.pagination_complete,
                }
                for name, section in _snapshot_sections(self).items()
            },
        }

    def digest(self) -> str:
        return canonical_digest(
            {
                "account_id": self.account_id,
                "observed_at": self.observed_at.isoformat(),
                "funds": _funds_digest_payload(self.funds),
                "sections": self._state_payload()["sections"],
            }
        )

    def state_digest(self) -> str:
        """Identity, provenance, ordering and economic state, excluding fetch timestamps."""
        return canonical_digest(self._state_payload())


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
_LEGACY_COMPONENT_BY_SEMANTICS = {
    "available_includes_unsettled_credits": "unsettled_credit",
    "available_includes_blocked": "blocked",
    "available_includes_reservations": "reservation",
    "available_includes_borrowings": "borrowed",
    "available_includes_collateral": "collateral",
}
_RMS_FIELD_NAMES = (
    "net",
    "availablecash",
    "availableintradaypayin",
    "availablelimitmargin",
    "collateral",
    "m2munrealized",
    "m2mrealized",
    "utiliseddebits",
    "utilisedspan",
    "utilisedoptionpremium",
    "utilisedholdingsales",
    "utilisedexposure",
    "utilisedturnover",
    "utilisedpayout",
)
_RMS_FIELD_ATTRS = {
    "net": "net",
    "availablecash": "available",
    "availableintradaypayin": "available_intraday_payin",
    "availablelimitmargin": "available_limit_margin",
    "collateral": "collateral",
    "m2munrealized": "m2m_unrealized",
    "m2mrealized": "m2m_realized",
    "utiliseddebits": "utilised_debits",
    "utilisedspan": "utilised_span",
    "utilisedoptionpremium": "utilised_option_premium",
    "utilisedholdingsales": "utilised_holdingsales",
    "utilisedexposure": "utilised_exposure",
    "utilisedturnover": "utilised_turnover",
    "utilisedpayout": "payout",
}
_RMS_COMPONENT_BY_FIELD = {
    "availableintradaypayin": "intraday_payin",
    "availablelimitmargin": "limit_margin",
    "collateral": "collateral",
    "m2munrealized": "m2m_unrealized",
    "m2mrealized": "m2m_realized",
    "utiliseddebits": "utilised_debits",
    "utilisedspan": "utilised_span",
    "utilisedoptionpremium": "utilised_option_premium",
    "utilisedholdingsales": "utilised_holdingsales",
    "utilisedexposure": "utilised_exposure",
    "utilisedturnover": "utilised_turnover",
    "utilisedpayout": "payout",
}
_NON_RMS_COMPONENTS = (
    "unsettled_credit",
    "blocked",
    "reservation",
    "borrowed",
)
_NON_RMS_FIELD_BY_COMPONENT = {
    "unsettled_credit": "unsettled_credit_paise",
    "blocked": "blocked_paise",
    "reservation": "reservation_paise",
    "borrowed": "borrowed_paise",
}
_RMS_COMPONENTS = tuple(_RMS_COMPONENT_BY_FIELD.values())
_RMS_FIELD_BY_COMPONENT = {
    component: field for field, component in _RMS_COMPONENT_BY_FIELD.items()
}
_ALL_COMPONENTS = (*_NON_RMS_COMPONENTS, *_RMS_COMPONENTS)
_COMPONENT_INCLUSION_VALUES = frozenset({"NEITHER", "HEADLINE", "WITHDRAWABLE", "BOTH"})
_FUNDS_EVIDENCE_V1 = "rotation4-funds-evidence@v1"
_FUNDS_EVIDENCE_V2 = "rotation4-funds-evidence@v2"
_STATEMENT_EXTRACT_SCHEMA = "rotation4-funds-statement@v1"
_STATEMENT_EXTRACT_KEYS = (
    "schema",
    "account_id",
    "client_code",
    "statement_reference",
    "statement_date",
    "amount_unit",
    "withdrawable",
    "unsettled_credit",
    "blocked",
    "reservation",
    "borrowed",
    "component_inclusion",
    "payout_status",
    "payout_resolved",
    "payout_reference",
)
_RMS_CAPTURE_SCHEMA = "rotation4-rms-capture@v1"
_RMS_CAPTURE_KEYS = frozenset(
    {"schema", "account_id", "client_code", "retrieved_at", "response"}
)
_OWNER_ATTESTATION_SCHEMA = "rotation4-owner-attestation@v1"
_OWNER_ATTESTATION_REQUIRED_KEYS = frozenset(
    {
        "schema",
        "account_id",
        "confirmed_by",
        "attested_at",
        "reference",
        "cash_reserve_bps",
        "attested_utilised_payout_paise",
        "accept_null_utilised_as_zero",
        "accept_warning_only_action_coverage",
    }
)
_OWNER_ATTESTATION_KEYS = _OWNER_ATTESTATION_REQUIRED_KEYS | {
    "gtt_status_confirmations"
}
_OWNER_BASE_GUARD_FIELDS = (
    "availableintradaypayin",
    "availablelimitmargin",
    "collateral",
    "m2mrealized",
    "m2munrealized",
    "utiliseddebits",
)
_OWNER_NULLABLE_GUARD_FIELDS = (
    "utilisedspan",
    "utilisedoptionpremium",
    "utilisedholdingsales",
    "utilisedexposure",
    "utilisedturnover",
)
_OWNER_RMS_STATUSES = frozenset({"PRESENT", "MISSING", "NULL", "BLANK", "INVALID"})
_MAX_STATEMENT_AMOUNT_PAISE = 10**14
_STATEMENT_AMOUNT_FIELDS = ("withdrawable", *_NON_RMS_COMPONENTS)
_STATEMENT_PAYOUT_STATUSES = frozenset({"NONE", "PENDING", "COMPLETED", "CANCELLED"})


def _evidence_entry(
    check: str,
    status: str,
    *,
    source: str,
    observed_at: str | None,
    effect: str,
    resolution: str,
    cause: str | None = None,
    minimum_evidence: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "check": check,
        "status": status,
        "source": source,
        "observed_at": observed_at,
        "effect": effect,
        "resolution": resolution,
    }
    if cause is not None:
        entry["cause"] = cause
    if minimum_evidence is not None:
        entry["minimum_evidence"] = minimum_evidence
    entry.update(extra)
    return entry


def _field_code(prefix: str, field: str) -> str:
    return f"{prefix}_{field.upper()}"


def _statement_minimum_evidence(code: str) -> str:
    full_exact = {
        "FUNDS_COMPONENT_INCLUSION_INVALID": (
            "component_inclusion must map valid component names to "
            "NEITHER/HEADLINE/WITHDRAWABLE/BOTH values"
        ),
        "FUNDS_PAYOUT_EVIDENCE_INVALID": (
            "Payout fields must satisfy v2 rules: resolved=true with non-NONE "
            "status and reference, or NONE with resolved=false and null reference"
        ),
        "PAYOUT_EVIDENCE_CONFLICT": (
            "Payout disposition must match status: CANCELLED requires NEITHER "
            "and NONE forbids a payout inclusion entry"
        ),
    }
    if code in full_exact:
        return full_exact[code]
    prefix = "FUNDS_EVIDENCE_STATEMENT_"
    suffix = code[len(prefix) :] if code.startswith(prefix) else code
    exact = {
        "SOURCE_MISSING": "Supply owner-private 0600 rotation4-funds-statement@v1 via --funds-statement",
        "RMS_CAPTURE_MISSING": "Supply owner-private 0600 rotation4-rms-capture@v1 via --rms-capture",
        "AMOUNT_UNIT_INVALID": "Set amount_unit explicitly to INR (strings) or PAISE (integers)",
        "ACCOUNT_INVALID": "Set account_id to the registered local account alias format",
        "ACCOUNT_MISMATCH": "Use one account_id matching the statement, capture and reviewed account",
        "CLIENT_CODE_INVALID": "Supply a non-blank non-space client code ([!-~]{1,32}) or omit",
        "CLIENT_CODE_MISMATCH": "Make all stated client codes agree with the reviewed account",
        "IDENTITY_MISMATCH": "Bind client code matching the registered account HMAC identity",
        "REFERENCE_INVALID": "Supply a non-blank trimmed statement reference label (1..200 ASCII chars)",
        "DATE_INVALID": "Supply statement_date as a real calendar date in YYYY-MM-DD format",
        "FUTURE": "Use a statement_date not after the review observation IST date",
        "STALE": "Use a statement_date within 7 calendar days of observation IST date",
        "RMS_TIME_INVALID": "Supply timezone-aware ISO-8601 retrieved_at for the dated getRMS capture",
        "RMS_FUTURE": "Capture retrieved_at must not be after the snapshot observation time",
        "RMS_STALE": "Capture retrieved_at IST date must be within 7 days of observation",
        "RMS_RESPONSE_INVALID": "Capture response must be a SmartAPI getRMS body with status true and dict data",
    }
    if suffix in exact:
        return exact[suffix]
    if suffix.startswith("AMOUNT_") and suffix.endswith("_MISSING"):
        field = suffix[len("AMOUNT_") : -len("_MISSING")].lower()
        return f"Explicit dated statement value for {field} (blank/null is unknown, never zero)"
    if suffix.startswith("AMOUNT_") and suffix.endswith("_INVALID"):
        field = suffix[len("AMOUNT_") : -len("_INVALID")].lower()
        return f"Valid nonnegative {field} in declared amount_unit (no signs, commas or exponents)"
    if suffix.startswith("DISPOSITION_MISSING_"):
        comp = suffix[len("DISPOSITION_MISSING_") :].lower()
        return f"Explicit inclusion disposition for current positive component {comp}"
    if suffix.startswith("DISPOSITION_ZERO_"):
        comp = suffix[len("DISPOSITION_ZERO_") :].lower()
        return f"Remove disposition for proven-zero component {comp} (omit entry)"
    if suffix.startswith("DISPOSITION_AMOUNT_UNKNOWN_"):
        comp = suffix[len("DISPOSITION_AMOUNT_UNKNOWN_") :].lower()
        return f"Resolve dated {comp} amount before stating its disposition"
    if suffix.startswith("RMS_FIELD_"):
        return "Dated getRMS capture must have all 14 documented fields PRESENT and nonnegative"
    if "PAYOUT" in suffix:
        return "Dated Funds Withdrawn record with explicit status, resolution and reference per v2 rules"
    return "Same-account dated broker statement and getRMS evidence resolving this code"


def _legacy_inclusion(semantics: Any) -> tuple[dict[str, str], bool]:
    if (
        not isinstance(semantics, Mapping)
        or set(semantics) != set(_SEMANTICS_KEYS)
        or any(type(semantics[key]) is not bool for key in _SEMANTICS_KEYS)
    ):
        return {}, False
    return {
        component: "HEADLINE" if semantics[key] else "NEITHER"
        for key, component in _LEGACY_COMPONENT_BY_SEMANTICS.items()
    }, True


def _validated_inclusion(
    funds: FundsSnapshot,
) -> tuple[dict[str, str], list[str]]:
    blockers: list[str] = []
    raw = funds.component_inclusion
    if raw is None:
        inclusion, valid = _legacy_inclusion(funds.semantics)
        if not valid:
            blockers.append("FUNDS_SEMANTICS_UNVERIFIED")
        return inclusion, blockers
    if not isinstance(raw, Mapping):
        return {}, ["FUNDS_SEMANTICS_UNVERIFIED"]
    inclusion: dict[str, str] = {}
    invalid = False
    for key, value in raw.items():
        if (
            key not in _ALL_COMPONENTS
            or not isinstance(value, str)
            or value not in _COMPONENT_INCLUSION_VALUES
        ):
            invalid = True
            continue
        inclusion[str(key)] = value
    if invalid:
        blockers.append("FUNDS_SEMANTICS_UNVERIFIED")
    return inclusion, blockers


def _component_amounts(funds: FundsSnapshot) -> dict[str, int]:
    pairs = (
        ("unsettled_credit", funds.unsettled_credit_paise),
        ("blocked", funds.blocked_paise),
        ("reservation", funds.reservation_paise),
        ("borrowed", funds.borrowed_paise),
        ("collateral", funds.collateral_paise),
    )
    return {
        component: amount
        for component, amount in pairs
        if type(amount) is int and amount >= 0
    }


def _rms_components(  # noqa: C901
    funds: FundsSnapshot,
) -> tuple[dict[str, int], list[str]]:
    field_blockers: list[str] = []
    components: dict[str, int] = {}
    raw_fields = funds.rms_fields
    if raw_fields is None:
        return _component_amounts(funds), field_blockers
    if not isinstance(raw_fields, Mapping):
        field_blockers.append("RMS_FIELDS_INVALID")
        return components, field_blockers
    static_components = _component_amounts(funds)
    components.update(
        {
            component: static_components[component]
            for component in _NON_RMS_COMPONENTS
            if component in static_components
        }
    )
    for field in _RMS_FIELD_NAMES:
        entry = raw_fields.get(field)
        if not (isinstance(entry, tuple) and len(entry) == 2):
            field_blockers.append(_field_code("RMS_FIELD_MISSING", field))
            continue
        status, value = entry
        if status not in {"PRESENT", "MISSING", "NULL", "BLANK", "INVALID"}:
            field_blockers.append(_field_code("RMS_FIELD_INVALID_STATE", field))
            continue
        if status != "PRESENT":
            field_blockers.append(_field_code(f"RMS_FIELD_{status}", field))
            continue
        if type(value) is not int:
            field_blockers.append(_field_code("RMS_FIELD_INVALID", field))
            continue
        if value < 0:
            field_blockers.append(_field_code("RMS_FIELD_NEGATIVE", field))
            continue
        component = _RMS_COMPONENT_BY_FIELD.get(field)
        if component is not None:
            components[component] = value
    rms_payout = components.get("payout")
    headline_field = raw_fields.get("availablecash")
    net_field = raw_fields.get("net")
    if (
        isinstance(headline_field, tuple)
        and len(headline_field) == 2
        and headline_field[0] == "PRESENT"
        and type(headline_field[1]) is int
        and headline_field[1] >= 0
        and funds.available_paise != headline_field[1]
    ):
        field_blockers.append("FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE")
    if (
        isinstance(net_field, tuple)
        and len(net_field) == 2
        and net_field[0] == "PRESENT"
        and type(net_field[1]) is int
        and net_field[1] >= 0
        and funds.net_paise != net_field[1]
    ):
        field_blockers.append("FUNDS_EVIDENCE_COMPONENT_MISMATCH_NET")
    if (
        rms_payout is not None
        and funds.utilised_payout_paise is not None
        and type(funds.utilised_payout_paise) is int
        and rms_payout != funds.utilised_payout_paise
    ):
        field_blockers.append("FUNDS_EVIDENCE_PAYOUT_MISMATCH")
    if (
        funds.collateral_paise
        and "collateral" in components
        and funds.collateral_paise != components["collateral"]
    ):
        field_blockers.append("FUNDS_EVIDENCE_COMPONENT_MISMATCH_COLLATERAL")
    return components, field_blockers


def _automatic_evidence(funds: FundsSnapshot) -> bool:
    return (
        funds.evidence_schema in {_FUNDS_EVIDENCE_V1, _FUNDS_EVIDENCE_V2}
        or funds.component_inclusion is not None
        or bool(funds.evidence_errors)
    )


def _headline_buying_power(funds: FundsSnapshot) -> int | None:
    if funds.provider_status != "OK":
        return None
    raw_fields = funds.rms_fields
    if raw_fields is None:
        if _automatic_evidence(funds):
            return None
        if (
            type(funds.available_paise) is int
            and funds.available_paise >= 0
            and type(funds.net_paise) is int
            and funds.net_paise >= 0
        ):
            return max(0, min(funds.available_paise, funds.net_paise))
        return None
    if not isinstance(raw_fields, Mapping):
        return None
    available_field = raw_fields.get("availablecash")
    net_field = raw_fields.get("net")
    if not (
        isinstance(available_field, tuple)
        and len(available_field) == 2
        and available_field[0] == "PRESENT"
        and type(available_field[1]) is int
        and available_field[1] >= 0
        and isinstance(net_field, tuple)
        and len(net_field) == 2
        and net_field[0] == "PRESENT"
        and type(net_field[1]) is int
        and net_field[1] >= 0
    ):
        return None
    if funds.available_paise != available_field[1] or funds.net_paise != net_field[1]:
        return None
    return max(0, min(available_field[1], net_field[1]))


def _validated_attested(
    funds: FundsSnapshot,
) -> tuple[dict[str, int], list[str]]:
    raw = funds.component_attested_paise
    if raw is None:
        return {}, []
    if not isinstance(raw, Mapping):
        return {}, ["FUNDS_COMPONENT_AMOUNT_BINDING_INVALID"]
    parsed: dict[str, int] = {}
    blockers: list[str] = []
    for key, value in raw.items():
        if (
            not isinstance(key, str)
            or key not in _RMS_COMPONENTS
            or type(value) is not int
            or value <= 0
        ):
            blockers.append("FUNDS_COMPONENT_AMOUNT_BINDING_INVALID")
            continue
        parsed[key] = value
    return parsed, blockers


def verify_delivery_cash(funds: FundsSnapshot) -> dict[str, Any]:  # noqa: C901
    """Verify settled own cash.  Unknown fields, payout or semantics fail closed."""
    blockers: list[str] = []
    notes: list[str] = []
    checklist: list[dict[str, Any]] = []
    observed_at = funds.observed_at
    provider_codes: list[str] = []
    if funds.provider_status != "OK":
        code = f"FUNDS_PROVIDER_{funds.provider_status}"
        blockers.append(code)
        provider_codes.append(code)
    if funds.rms_fields is None and _automatic_evidence(funds):
        blockers.append("RMS_FIELDS_MISSING")
    blockers.extend(funds.evidence_errors)
    for label, value in (
        ("available", funds.available_paise),
        ("net", funds.net_paise),
        ("unsettled_credit", funds.unsettled_credit_paise),
        ("blocked", funds.blocked_paise),
        ("reservation", funds.reservation_paise),
        ("borrowed", funds.borrowed_paise),
        ("collateral", funds.collateral_paise),
    ):
        if value is None:
            if (
                label in {"available", "net"}
                and funds.rms_fields is None
                and provider_codes == []
            ):
                blockers.append(f"INVALID_FUNDS_{label.upper()}")
            continue
        if type(value) is not int or value < 0:
            blockers.append(f"INVALID_FUNDS_{label.upper()}")
    withdrawable_raw = funds.withdrawable_paise
    withdrawable = (
        withdrawable_raw
        if type(withdrawable_raw) is int and withdrawable_raw >= 0
        else None
    )
    if withdrawable_raw is None:
        blockers.append("WITHDRAWABLE_EVIDENCE_MISSING")
    elif withdrawable is None:
        blockers.append("INVALID_FUNDS_WITHDRAWABLE")

    # Payout field and resolution semantics.
    payout_amount = funds.utilised_payout_paise
    if payout_amount is None:
        blockers.append("PAYOUT_FIELD_MISSING")
    elif type(payout_amount) is not int or payout_amount < 0:
        blockers.append("INVALID_PAYOUT_FIELD")
    status = funds.payout_status
    payout_inclusion: str | None = None
    payout_resolved_note: str | None = None
    if payout_amount is not None and type(payout_amount) is int and payout_amount >= 0:
        if payout_amount == 0:
            if (
                status != "NONE"
                or funds.payout_resolved is not False
                or funds.payout_reference is not None
            ):
                blockers.append("PAYOUT_EVIDENCE_CONFLICT")
        else:
            if status == "NONE" or status not in {
                "PENDING",
                "COMPLETED",
                "CANCELLED",
            }:
                blockers.append(
                    "PAYOUT_EVIDENCE_CONFLICT"
                    if status == "NONE"
                    else "PAYOUT_AMBIGUOUS"
                )
            elif not (
                funds.payout_resolved is True
                and isinstance(funds.payout_reference, str)
                and bool(funds.payout_reference.strip())
                and isinstance(funds.statement_reference, str)
                and bool(funds.statement_reference.strip())
            ):
                blockers.append("PAYOUT_AMBIGUOUS")
            else:
                payout_resolved_note = "payout_evidence_bound_to_dated_statement"

    inclusion, semantics_blockers = _validated_inclusion(funds)
    blockers.extend(semantics_blockers)
    attested, attested_blockers = _validated_attested(funds)
    blockers.extend(attested_blockers)
    if funds.component_inclusion is not None:
        payout_inclusion = inclusion.get("payout")
        if (
            funds.owner_attestation is True
            and payout_amount is not None
            and type(payout_amount) is int
            and payout_amount > 0
            and payout_inclusion is None
        ):
            payout_inclusion = "NEITHER"
            payout_resolved_note = (
                "payout_resolved_already_reflected_in_reported_fields"
            )
    elif (
        funds.evidence_schema in {None, _FUNDS_EVIDENCE_V1}
        and funds.component_inclusion is None
        and payout_amount is not None
        and type(payout_amount) is int
        and payout_amount > 0
        and status in {"COMPLETED", "CANCELLED"}
        and funds.payout_resolved is True
        and isinstance(funds.payout_reference, str)
        and bool(funds.payout_reference.strip())
        and isinstance(funds.statement_reference, str)
        and bool(funds.statement_reference.strip())
    ):
        payout_inclusion = "NEITHER"
        payout_resolved_note = "payout_resolved_already_reflected_in_reported_fields"
    if (
        payout_amount is not None
        and type(payout_amount) is int
        and payout_amount > 0
        and status == "CANCELLED"
        and payout_inclusion not in {None, "NEITHER"}
    ):
        blockers.append("PAYOUT_EVIDENCE_CONFLICT")
        payout_inclusion = "NEITHER"
    if payout_resolved_note:
        notes.append(payout_resolved_note)
    if (
        funds.component_inclusion is not None
        and payout_amount is not None
        and type(payout_amount) is int
        and payout_amount > 0
        and payout_inclusion is None
    ):
        blockers.append("PAYOUT_AMBIGUOUS")

    components, rms_blockers = _rms_components(funds)
    blockers.extend(rms_blockers)
    if (
        payout_amount is not None
        and type(payout_amount) is int
        and payout_amount >= 0
        and "payout" not in components
        and funds.rms_fields is None
    ):
        components["payout"] = payout_amount
    if payout_inclusion is not None:
        inclusion["payout"] = payout_inclusion
    if funds.component_inclusion is not None:
        blockers.extend(
            f"FUNDS_COMPONENT_INCLUSION_UNEXPECTED_{component.upper()}"
            for component in inclusion
            if component not in components or components.get(component, 0) <= 0
        )
        blockers.extend(
            f"FUNDS_COMPONENT_AMOUNT_UNEXPECTED_{component.upper()}"
            for component in attested
            if component not in inclusion
        )

    headline_deductions: dict[str, int] = {}
    withdrawable_deductions: dict[str, int] = {}
    dispositions: dict[str, str] = {}
    for component in _ALL_COMPONENTS:
        amount = components.get(component)
        if amount is None:
            continue
        disposition = inclusion.get(component)
        if amount == 0:
            dispositions[component] = disposition or "NEITHER"
            continue
        if disposition is None:
            blockers.append(f"FUNDS_COMPONENT_INCLUSION_UNVERIFIED_{component.upper()}")
            checklist.append(
                _evidence_entry(
                    f"component_inclusion_{component}",
                    "BLOCKED",
                    source=f"dated broker statement inclusion semantics for {component}",
                    observed_at=observed_at,
                    effect="nonzero component needs a proven HEADLINE/WITHDRAWABLE/BOTH/NEITHER disposition",
                    resolution="state the component disposition in the dated rotation4-funds-evidence@v2 record",
                    cause=f"FUNDS_COMPONENT_INCLUSION_UNVERIFIED_{component.upper()}",
                    minimum_evidence=(
                        f"Same-account dated broker statement within 7 days proving whether "
                        f"{component} is included in headline buying power and/or withdrawable balance"
                    ),
                )
            )
            continue
        if funds.component_inclusion is not None and component in _RMS_COMPONENTS:
            attested_amount = attested.get(component)
            if attested_amount is None:
                code = f"FUNDS_COMPONENT_AMOUNT_UNVERIFIED_{component.upper()}"
                blockers.append(code)
                checklist.append(
                    _evidence_entry(
                        f"component_attestation_{component}",
                        "BLOCKED",
                        source=f"dated broker statement amount binding for {component}",
                        observed_at=observed_at,
                        effect="broker-sourced exclusions require the dated record to bind their exact amount",
                        resolution="add the matching nonzero amount_paise entry for this component in rotation4-funds-evidence@v2",
                        cause=code,
                        minimum_evidence=(
                            f"Same-account dated broker statement within 7 days stating the "
                            f"exact attested amount for {component} matching the current RMS field"
                        ),
                    )
                )
                continue
            if attested_amount != amount:
                code = f"FUNDS_COMPONENT_AMOUNT_MISMATCH_{component.upper()}"
                blockers.append(code)
                checklist.append(
                    _evidence_entry(
                        f"component_attestation_{component}",
                        "BLOCKED",
                        source=f"dated broker statement amount binding for {component}",
                        observed_at=observed_at,
                        effect="the dated component amount must equal the current documented RMS field",
                        resolution="refresh the dated record so its attested amount matches the current RMS field",
                        cause=code,
                        minimum_evidence=(
                            f"Fresh same-account dated broker statement binding the current "
                            f"nonzero RMS amount for {component}"
                        ),
                    )
                )
                continue
        dispositions[component] = disposition
        if disposition in {"HEADLINE", "BOTH"}:
            headline_deductions[component] = amount
        if disposition in {"WITHDRAWABLE", "BOTH"}:
            withdrawable_deductions[component] = amount

    if funds.evidence_schema == _FUNDS_EVIDENCE_V2:
        if not funds.statement_date:
            blockers.append("FUNDS_EVIDENCE_DATE_MISSING")
        if not isinstance(funds.component_attested_paise, Mapping):
            blockers.append("FUNDS_COMPONENT_AMOUNT_BINDING_INVALID")
    if (
        funds.withdrawable_paise is not None or funds.component_inclusion is not None
    ) and not (
        isinstance(funds.statement_reference, str)
        and bool(funds.statement_reference.strip())
    ):
        blockers.append("FUNDS_EVIDENCE_REFERENCE_MISSING")
    observed_dt: datetime | None = None
    if not funds.observed_at or not isinstance(funds.observed_at, str):
        blockers.append("FUNDS_OBSERVATION_TIME_MISSING")
    else:
        try:
            observed_dt = _iso_parse(funds.observed_at, "funds observed_at")
        except ReadinessError:
            blockers.append("FUNDS_OBSERVATION_TIME_INVALID")
    if funds.statement_date is not None:
        try:
            statement_day = _date_parse(funds.statement_date, "statement_date")
        except ReadinessError:
            blockers.append("FUNDS_EVIDENCE_DATE_INVALID")
        else:
            if observed_dt is not None:
                observed_day = observed_dt.astimezone(IST).date()
                if statement_day > observed_day:
                    blockers.append("FUNDS_EVIDENCE_FUTURE")
                elif (observed_day - statement_day).days > 7:
                    blockers.append("FUNDS_EVIDENCE_STALE")

    headline = _headline_buying_power(funds)
    headline_adjusted = (
        headline - sum(headline_deductions.values()) if headline is not None else None
    )
    withdrawable_adjusted = (
        withdrawable - sum(withdrawable_deductions.values())
        if withdrawable is not None
        else None
    )
    if (headline_adjusted is not None and headline_adjusted < 0) or (
        withdrawable_adjusted is not None and withdrawable_adjusted < 0
    ):
        blockers.append("NEGATIVE_USABLE_CASH")
    if headline_adjusted is not None and withdrawable_adjusted is not None:
        usable: int | None = min(headline_adjusted, withdrawable_adjusted)
    else:
        usable = None
    blockers = sorted(set(blockers))
    if blockers:
        usable = None

    provider_ok = funds.provider_status == "OK"
    withdrawable_codes = [
        code
        for code in blockers
        if code in {"WITHDRAWABLE_EVIDENCE_MISSING", "INVALID_FUNDS_WITHDRAWABLE"}
    ]
    core_codes = sorted(
        {
            *provider_codes,
            *[
                code
                for code in blockers
                if code
                in {
                    "INVALID_FUNDS_AVAILABLE",
                    "INVALID_FUNDS_NET",
                    "RMS_FIELDS_MISSING",
                    "RMS_FIELDS_INVALID",
                    "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE",
                    "FUNDS_EVIDENCE_COMPONENT_MISMATCH_NET",
                }
                or (
                    code.startswith("RMS_FIELD_")
                    and (code.endswith("_AVAILABLECASH") or code.endswith("_NET"))
                )
            ],
        }
    )
    payout_codes = sorted(
        {
            code
            for code in blockers
            if code.startswith("PAYOUT_")
            or code
            in {
                "INVALID_PAYOUT_FIELD",
                "FUNDS_EVIDENCE_PAYOUT_MISMATCH",
                "RMS_FIELDS_MISSING",
                "RMS_FIELDS_INVALID",
            }
            or (code.startswith("RMS_FIELD_") and code.endswith("_UTILISEDPAYOUT"))
            or (code.startswith("FUNDS_COMPONENT_") and code.endswith("_PAYOUT"))
        }
    )
    semantics_codes = sorted(
        {
            code
            for code in blockers
            if code == "FUNDS_SEMANTICS_UNVERIFIED"
            or code.startswith("FUNDS_COMPONENT_INCLUSION_")
            or code.startswith("FUNDS_COMPONENT_AMOUNT_")
            or code
            in {
                "INVALID_FUNDS_UNSETTLED_CREDIT",
                "INVALID_FUNDS_BLOCKED",
                "INVALID_FUNDS_RESERVATION",
                "INVALID_FUNDS_BORROWED",
                "INVALID_FUNDS_COLLATERAL",
            }
        }
    )
    binding_codes = sorted(
        {
            code
            for code in blockers
            if code.startswith("FUNDS_EVIDENCE_")
            or code.startswith("FUNDS_COMPONENT_AMOUNT_")
            or code
            in {"FUNDS_OBSERVATION_TIME_MISSING", "FUNDS_OBSERVATION_TIME_INVALID"}
        }
    )
    rms_issues = sorted(
        {
            code
            for code in blockers
            if code.startswith("RMS_FIELD_")
            or code == "RMS_FIELDS_INVALID"
            or code == "RMS_FIELDS_MISSING"
            or code
            in {
                "FUNDS_EVIDENCE_PAYOUT_MISMATCH",
                "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE",
                "FUNDS_EVIDENCE_COMPONENT_MISMATCH_NET",
                "FUNDS_EVIDENCE_COMPONENT_MISMATCH_COLLATERAL",
            }
        }
    )
    checklist.extend(
        [
            _evidence_entry(
                "provider_read",
                "PASS" if provider_ok and not provider_codes else "BLOCKED",
                source="registered read-only Angel One getRMS endpoint",
                observed_at=observed_at,
                effect="broker funds must be read successfully before cash can be verified",
                resolution="retry the same-account read-only getRMS request after provider recovery",
                cause=",".join(provider_codes) or None,
                minimum_evidence=(
                    "Successful same-account read-only getRMS response; retry only after "
                    "authentication/provider/transport recovery"
                ),
            ),
            _evidence_entry(
                "withdrawable_balance",
                "PASS"
                if withdrawable is not None and not withdrawable_codes
                else "BLOCKED",
                source="dated broker funds/ledger statement for the same account",
                observed_at=observed_at,
                effect="withdrawable balance is a required settled-own-cash ceiling",
                resolution="supply schema rotation4-funds-evidence@v2 with dated withdrawable_paise",
                cause=",".join(withdrawable_codes) or None,
                minimum_evidence=(
                    "Same-account dated broker funds statement within 7 days containing "
                    "withdrawable_paise and statement_reference (getRMS has no withdrawable field)"
                ),
            ),
            _evidence_entry(
                "funds_available_vs_net",
                "PASS"
                if provider_ok and headline is not None and not core_codes
                else "BLOCKED",
                source="registered read-only broker getRMS net and availablecash",
                observed_at=observed_at,
                effect="headline buying power is the conservative minimum of valid net and availablecash fields",
                resolution="supply a complete valid same-account RMS response",
                cause=",".join(core_codes) or None,
                minimum_evidence=(
                    "Successful same-account getRMS response with valid nonnegative "
                    "availablecash and net fields"
                ),
            ),
            _evidence_entry(
                "payout_semantics",
                "PASS" if provider_ok and not payout_codes else "BLOCKED",
                source="RMS utilisedpayout and dated broker payout confirmation",
                observed_at=observed_at,
                effect="payout inclusion is deducted exactly once only with proven disposition and bound amount",
                resolution="provide payout status/reference, attested amount and explicit component disposition",
                cause=",".join(payout_codes) or None,
                minimum_evidence=(
                    "Same-account dated broker statement/payout confirmation naming payout "
                    "status, payout_reference, attested utilisedpayout amount and inclusion disposition"
                ),
            ),
            _evidence_entry(
                "funds_semantics",
                "PASS" if provider_ok and not semantics_codes else "BLOCKED",
                source="dated broker statement component inclusion semantics",
                observed_at=observed_at,
                effect="each nonzero component is deducted at most once only from a base that includes it",
                resolution="supply rotation4-funds-evidence@v2 dispositions only for current nonzero components",
                cause=",".join(semantics_codes) or None,
                minimum_evidence=(
                    "Same-account dated broker statement within 7 days with component_inclusion "
                    "dispositions for every nonzero component"
                ),
            ),
            _evidence_entry(
                "evidence_binding",
                "PASS" if not binding_codes else "BLOCKED",
                source="dated funds evidence account/date/digest/amount binding",
                observed_at=observed_at,
                effect="dated evidence must match the account, observation freshness and attested component amounts",
                resolution="supply fresh same-account digest-bound rotation4-funds-evidence@v2 evidence",
                cause=",".join(binding_codes) or None,
                minimum_evidence=(
                    "Same-account dated broker statement within 7 days of observation, "
                    "not future-dated, with matching statement date/reference/account and attested amounts"
                ),
            ),
        ]
    )
    if funds.rms_fields is not None or any(
        code.startswith("RMS_FIELD_") or code.startswith("RMS_FIELDS_")
        for code in blockers
    ):
        affected_fields = sorted(
            field.lower()
            for field in _RMS_FIELD_NAMES
            if any(code.endswith(f"_{field.upper()}") for code in rms_issues)
        )
        minimum_rms_evidence = (
            "Successful same-account getRMS response containing all documented fields "
            "with valid nonnegative values; otherwise a dated broker confirmation naming "
            "the missing/invalid field semantics and amount"
        )
        if affected_fields:
            minimum_rms_evidence += (
                f". Fields needing evidence: {', '.join(affected_fields)}"
            )
        rms_codes = sorted({*rms_issues, *provider_codes})
        checklist.append(
            _evidence_entry(
                "rms_documented_fields",
                "PASS" if provider_ok and not rms_issues else "BLOCKED",
                source="Angel One SmartAPI MarketData getRMS documented response fields",
                observed_at=observed_at,
                effect="every documented RMS field is present and valid; missing is not zero",
                resolution="retry the read-only getRMS response with all documented fields present",
                cause=",".join(rms_codes) or None,
                minimum_evidence=minimum_rms_evidence,
            )
        )
    evidence_error_codes = set(funds.evidence_errors or ())
    canonical_binder_codes = {
        "FUNDS_COMPONENT_INCLUSION_INVALID",
        "FUNDS_PAYOUT_EVIDENCE_INVALID",
        "PAYOUT_EVIDENCE_CONFLICT",
    }
    statement_codes = sorted(
        {
            code
            for code in evidence_error_codes
            if code.startswith("FUNDS_EVIDENCE_STATEMENT_")
            or code in canonical_binder_codes
        }
        | {code for code in blockers if code.startswith("FUNDS_EVIDENCE_STATEMENT_")}
    )
    if statement_codes:
        checklist.append(
            _evidence_entry(
                "statement_binding",
                "BLOCKED",
                source="dated funds statement extract and dated getRMS capture binding",
                observed_at=observed_at,
                effect="statement-bound funds evidence is incomplete, conflicting or unverified",
                resolution="resolve every listed statement-binding code with its minimum dated source evidence and re-run",
                cause=",".join(statement_codes),
                minimum_evidence="; ".join(
                    _statement_minimum_evidence(code) for code in statement_codes
                ),
                unresolved_inputs=[
                    {
                        "code": code,
                        "minimum_evidence": _statement_minimum_evidence(code),
                    }
                    for code in statement_codes
                ],
            )
        )
        domain_checks = {
            "withdrawable_balance",
            "payout_semantics",
            "funds_semantics",
            "evidence_binding",
        }
        for item in checklist:
            if item.get("check") in domain_checks:
                item["status"] = "BLOCKED"
                prior = (
                    str(item.get("cause") or "").split(",") if item.get("cause") else []
                )
                item["cause"] = ",".join(
                    sorted((set(prior) | set(statement_codes)) - {""})
                )
    checklist.append(
        _evidence_entry(
            "usable_cash_result",
            "PASS" if not blockers else "BLOCKED",
            source="delivery cash reconciliation result",
            observed_at=observed_at,
            effect="usable own funds are verified only after every field, component and provenance check passes",
            resolution="resolve each listed blocker with its minimum dated evidence and recompute",
            cause=",".join(blockers) or None,
            minimum_evidence=(
                "Resolve the blockers with the specific minimum dated evidence listed for each; "
                "never infer available capital from a balance alone"
            ),
        )
    )
    return {
        "status": "VERIFIED" if not blockers else "BLOCKED",
        "blockers": blockers,
        "usable_paise": usable,
        "headline_buying_power_paise": headline,
        "withdrawable_paise": withdrawable,
        "ceiling_paise": headline,
        "deductions_paise": headline_deductions,
        "headline_deductions_paise": headline_deductions,
        "withdrawable_deductions_paise": withdrawable_deductions,
        "components_paise": dict(sorted(components.items())),
        "component_dispositions": dict(sorted(dispositions.items())),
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
            if section.status in {"NULL", "FAILED", "TRUNCATED"}:
                blockers.append(str(section.limitation))
            else:
                warnings.append(f"{name.upper()}:{section.limitation}")
        warnings.extend(f"{name.upper()}:{item}" for item in section.limitations)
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
        raw_symbol = str(row.get("symbol") or "").strip().upper()
        if row.get("quantity", 0):
            flags[raw_symbol.removesuffix("-EQ")].add("position")
        if row.get("exchange") not in (None, "NSE") or not raw_symbol:
            flags[raw_symbol.removesuffix("-EQ")].add("identity_unverified")
    trade_ids: set[str] = set()
    order_ids: set[str] = set()
    trade_order_ids: set[str] = set()
    for row in snapshot.orders.rows:
        raw_order_id = row.get("order_id")
        order_id = (
            raw_order_id
            if isinstance(raw_order_id, str) and raw_order_id.strip()
            else ""
        )
        if not order_id or order_id in order_ids:
            blockers.append("DUPLICATE_OR_INVALID_ORDER_ID")
        order_ids.add(order_id)
        trade_order_id = row.get("trade_order_id")
        if trade_order_id is not None:
            if (
                not isinstance(trade_order_id, str)
                or not trade_order_id.strip()
                or trade_order_id in trade_order_ids
            ):
                blockers.append("DUPLICATE_OR_INVALID_TRADE_ORDER_ID")
            else:
                trade_order_ids.add(trade_order_id)
        status = str(row.get("status") or "").upper()
        pending = row.get("pending_quantity", 0)
        pending_flag = type(pending) is int and pending > 0
        if status not in TERMINAL_ORDER_STATES or (
            status in {"COMPLETE", "FILLED"} and pending_flag
        ):
            flag = str(row.get("symbol", ""))
            flags[flag].add("open_order")
            if str(row.get("side", "")).upper() == "BUY":
                flags[flag].add("contingent_cash")
    accepted_order_ids = order_ids | trade_order_ids
    for row in snapshot.trades.rows:
        raw_trade_id = row.get("trade_id")
        trade_id = (
            raw_trade_id
            if isinstance(raw_trade_id, str) and raw_trade_id.strip()
            else ""
        )
        if not trade_id or trade_id in trade_ids:
            blockers.append("DUPLICATE_OR_INVALID_TRADE_ID")
        trade_ids.add(trade_id)
        if row.get("order_id") not in accepted_order_ids:
            blockers.append("TRADE_WITHOUT_ORDER")
        flags[str(row.get("symbol", ""))].add("recent_fill")
    active_gtts = 0
    gtt_rows: list[dict[str, Any]] = []
    gtt_rule_ids: set[str] = set()
    for row in snapshot.gtts.rows:
        rule_id = str(row.get("rule_id", ""))
        if not rule_id:
            blockers.append("INVALID_GTT_ID")
        if rule_id:
            if rule_id in gtt_rule_ids:
                blockers.append("DUPLICATE_GTT_RULE_ID")
            else:
                gtt_rule_ids.add(rule_id)
        status = str(row.get("status") or "").strip().upper()
        if not status:
            blockers.append("GTT_STATUS_UNAVAILABLE")
        active = (
            status in ACTIVE_GTT_STATUSES
            or (bool(status) and status not in TERMINAL_GTT_STATUSES)
            or row.get("active") is True
        )
        if active:
            active_gtts += 1
            if status not in ACTIVE_GTT_STATUSES:
                blockers.append("GTT_STATUS_UNKNOWN")
            symbol = str(row.get("symbol", ""))
            flags[symbol].add("standing_instruction")
            if str(row.get("side", "")).upper() != "SELL":
                flags[symbol].add("contingent_cash")
        elif status not in TERMINAL_GTT_STATUSES:
            blockers.append("GTT_STATUS_UNKNOWN")
        gtt_rows.append(
            {
                "rule_id": rule_id,
                "symbol": str(row.get("symbol") or ""),
                "side": str(row.get("side") or "").upper(),
                "status": status,
                "quantity": row.get("quantity"),
                "active": active,
            }
        )
    for labels in flags.values():
        blockers.extend(
            reason.upper()
            for reason in (
                "open_order",
                "contingent_cash",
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
            if not any("OPEN_ORDER" in b or "GTT_" in b for b in blockers)
            else "BLOCKED",
            "active_gtt_preserved_count": active_gtts,
            "source": "orders, trades, positions, GTT list and detail",
            "resolution": "reconcile active external GTT instructions against the ledger; unresolved or unknown instructions block",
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
        "gtt_rows": gtt_rows,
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
    *,
    account_mode: str = "SHARED",
    transition_from: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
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
    if account_mode != "SHARED":
        payload["account_mode"] = account_mode
    if transition_from is not None:
        payload["transition_from"] = copy.deepcopy(dict(transition_from))
    return payload


_TRANSITION_PROVENANCE_KEYS = frozenset(
    {
        "source_account_id",
        "source_opening_session",
        "source_ledger_sha256",
        "source_proposal_digest",
    }
)


def _validate_transition_provenance(account_id: str, transition_from: Any) -> None:
    if not isinstance(transition_from, Mapping) or set(transition_from) != (
        _TRANSITION_PROVENANCE_KEYS
    ):
        raise ReadinessError("TRANSITION_PROVENANCE_INVALID")
    source_account_id = transition_from.get("source_account_id")
    if (
        not isinstance(source_account_id, str)
        or not source_account_id.strip()
        or source_account_id != source_account_id.strip()
    ):
        raise ReadinessError("TRANSITION_PROVENANCE_INVALID")
    source_session = transition_from.get("source_opening_session")
    if not isinstance(source_session, str):
        raise ReadinessError("TRANSITION_PROVENANCE_INVALID")
    try:
        _date_parse(source_session, "source_opening_session")
    except ReadinessError as exc:
        raise ReadinessError("TRANSITION_PROVENANCE_INVALID") from exc
    for field in ("source_ledger_sha256", "source_proposal_digest"):
        value = transition_from.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ReadinessError("TRANSITION_PROVENANCE_INVALID")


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
    account_mode: str = "SHARED",
    transition_from: Mapping[str, Any] | None = None,
    extra_blockers: Sequence[str] = (),
) -> dict[str, Any]:
    """Propose the one-time opening inventory for owner confirmation."""
    if account_mode not in {"SHARED", "DEDICATED"}:
        raise ReadinessError("ACCOUNT_MODE_INVALID")
    if transition_from is not None:
        _validate_transition_provenance(account_id, transition_from)
        if account_mode != "DEDICATED":
            raise ReadinessError("TRANSITION_REQUIRES_DEDICATED_MODE")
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
    snapshot_gtts = {str(row.get("rule_id")): dict(row) for row in snapshot.gtts.rows}
    supplied_gtts: dict[str, dict[str, Any]] = {}
    for raw in external_gtts:
        rule_id = str(raw.get("rule_id") or "")
        if rule_id not in snapshot_gtts:
            raise ReadinessError("INVALID_EXTERNAL_GTT", rule_id)
        broker_row = snapshot_gtts[rule_id]
        for field in ("symbol", "side", "quantity", "status"):
            if field in raw and raw[field] != broker_row.get(field):
                raise ReadinessError("INVALID_EXTERNAL_GTT", rule_id)
        supplied_gtts[rule_id] = dict(raw)
    gtts = [
        {
            **broker_row,
            **supplied_gtts.get(rule_id, {}),
            "managed_by": "EXTERNAL",
        }
        for rule_id, broker_row in sorted(snapshot_gtts.items())
    ]
    active_by_symbol: dict[str, int] = Counter()
    for row in snapshot_check["gtt_rows"]:
        if not row["active"]:
            continue
        if row["side"] != "SELL":
            blockers.append("EXTERNAL_GTT_BUY_CASH_UNRESOLVED")
        symbol = row["symbol"]
        quantity = row.get("quantity")
        if type(quantity) is not int or quantity <= 0:
            blockers.append("INVALID_GTT_QUANTITY")
        else:
            active_by_symbol[symbol] += quantity
        if assigned_by_symbol.get(symbol, 0) > 0:
            blockers.append("STRATEGY_GTT_COMMITMENT_UNRESOLVED")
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
    for symbol, locked in sorted(active_by_symbol.items()):
        external_qty = sum(
            int(item["shares"]) for item in external if item["symbol"] == symbol
        )
        if external_qty <= 0:
            blockers.append("GTT_WITHOUT_EXTERNAL_HOLDING")
        elif locked > external_qty:
            blockers.append("GTT_EXCEEDS_EXTERNAL_HOLDING")
    if account_mode == "DEDICATED":
        if external:
            blockers.append("DEDICATED_EXTERNAL_HOLDINGS_PRESENT")
        if any(
            row.get("active") is True or row.get("status") not in TERMINAL_GTT_STATUSES
            for row in snapshot_check["gtt_rows"]
        ):
            blockers.append("DEDICATED_ACTIVE_GTT_PRESENT")
    if (
        transition_from is not None
        and transition_from["source_account_id"] == account_id
    ):
        blockers.append("TRANSITION_SOURCE_ACCOUNT_SAME")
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
        account_mode=account_mode,
        transition_from=transition_from,
    )
    extra = {item for item in extra_blockers if isinstance(item, str)}
    payload["blockers"] = sorted(set(blockers) | extra | set(cash["blockers"]))
    payload["snapshot_digest"] = snapshot.digest()
    payload["status"] = (
        "BLOCKED" if payload["blockers"] else "AWAITING_OWNER_CONFIRMATION"
    )
    payload["proposal_digest"] = _proposal_digest(payload)
    return payload


def _proposal_digest(proposal: Mapping[str, Any]) -> str:
    return canonical_digest(
        {key: value for key, value in proposal.items() if key != "proposal_digest"}
    )


def _validate_confirmed_proposal(proposal: Mapping[str, Any]) -> None:  # noqa: C901
    if not isinstance(proposal, Mapping):
        raise ReadinessError("PROPOSAL_INVALID")
    if proposal.get("schema") != "rotation4-opening-proposal@v1":
        raise ReadinessError("PROPOSAL_SCHEMA_INVALID")
    if proposal.get("policy_version") != POLICY_VERSION:
        raise ReadinessError("PROPOSAL_POLICY_MISMATCH")
    if proposal.get("status") != "AWAITING_OWNER_CONFIRMATION":
        raise ReadinessError("PROPOSAL_NOT_CONFIRMABLE", str(proposal.get("status")))
    if proposal.get("blockers"):
        raise ReadinessError("PROPOSAL_HAS_BLOCKERS", str(proposal.get("blockers")))
    digest = _proposal_digest(proposal)
    if proposal.get("proposal_digest") != digest:
        raise ReadinessError("PROPOSAL_DIGEST_INVALID")
    if not isinstance(proposal.get("account_id"), str) or not proposal["account_id"]:
        raise ReadinessError("PROPOSAL_ACCOUNT_INVALID")
    _date_parse(str(proposal.get("opening_session")), "opening_session")
    cash = proposal.get("opening_cash_paise")
    _int_paise(cash, "opening cash", minimum=1)
    allocations = proposal.get("allocations_paise")
    if not isinstance(allocations, Mapping) or dict(allocations) != split_opening_cash(
        int(cash)
    ):
        raise ReadinessError("OPENING_ALLOCATION_INVALID")
    receipts = proposal.get("source_receipts")
    if (
        not isinstance(receipts, list)
        or not receipts
        or any(not isinstance(item, str) or not item.strip() for item in receipts)
    ):
        raise ReadinessError("SOURCE_RECEIPTS_MISSING")
    if not isinstance(proposal.get("snapshot_digest"), str) or not re.fullmatch(
        r"[a-f0-9]{64}", str(proposal.get("snapshot_digest"))
    ):
        raise ReadinessError("PROPOSAL_SNAPSHOT_DIGEST_INVALID")
    if proposal.get("ambiguous_holdings"):
        raise ReadinessError("PROPOSAL_HAS_AMBIGUOUS_HOLDINGS")
    for field in ("strategy_assignments", "external_holdings", "external_gtts"):
        if not isinstance(proposal.get(field), list):
            raise ReadinessError("PROPOSAL_SECTION_INVALID", field)
    seen_opening_lot_ids: set[str] = set()
    for item in proposal["strategy_assignments"]:
        if (
            not isinstance(item, Mapping)
            or not isinstance(item.get("lot_id"), str)
            or not item["lot_id"]
            or not isinstance(item.get("symbol"), str)
            or not valid_isin(item.get("isin"))
            or str(item.get("allocation")) not in PHASE_KEYS
            or type(item.get("shares")) is not int
            or item["shares"] <= 0
        ):
            raise ReadinessError("INVALID_OPENING_ASSIGNMENT")
        if item["lot_id"] in seen_opening_lot_ids:
            raise ReadinessError("INVALID_OPENING_ASSIGNMENT")
        seen_opening_lot_ids.add(item["lot_id"])
    for item in proposal["external_holdings"]:
        if (
            not isinstance(item, Mapping)
            or not isinstance(item.get("lot_id"), str)
            or not item["lot_id"]
            or not isinstance(item.get("symbol"), str)
            or not valid_isin(item.get("isin"))
            or type(item.get("shares")) is not int
            or item["shares"] <= 0
        ):
            raise ReadinessError("INVALID_EXTERNAL_HOLDING")
        if item["lot_id"] in seen_opening_lot_ids:
            raise ReadinessError("INVALID_OPENING_ASSIGNMENT")
        seen_opening_lot_ids.add(item["lot_id"])
    mode = proposal.get("account_mode", "SHARED")
    if not isinstance(mode, str) or mode not in {"SHARED", "DEDICATED"}:
        raise ReadinessError("ACCOUNT_MODE_INVALID")
    transition_from = proposal.get("transition_from")
    if transition_from is not None:
        if mode != "DEDICATED":
            raise ReadinessError("TRANSITION_REQUIRES_DEDICATED_MODE")
        _validate_transition_provenance(proposal["account_id"], transition_from)
        if transition_from["source_account_id"] == proposal["account_id"]:
            raise ReadinessError("TRANSITION_PROVENANCE_INVALID")
    if mode == "DEDICATED" and proposal["external_holdings"]:
        raise ReadinessError("DEDICATED_EXTERNAL_HOLDINGS_INVALID")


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
    if "external_gtt_events" in ledger and not isinstance(
        ledger["external_gtt_events"], list
    ):
        raise ReadinessError("LEDGER_EXTERNAL_GTT_EVENTS_INVALID")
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
        "purchase_settlement_events",
        "cash_change_events",
        "external_events",
    ):
        if key in ledger and not isinstance(ledger[key], list):
            raise ReadinessError("LEDGER_EVENT_LOG_INVALID", key)
    if "processed_purchase_settlements" in ledger and not isinstance(
        ledger["processed_purchase_settlements"], dict
    ):
        raise ReadinessError("LEDGER_PURCHASE_SETTLEMENTS_INVALID")


def _validate_ledger_location(path: Path) -> Path:
    normalized = _assert_no_symlink_components(path, "UNSAFE_LEDGER_PATH")
    for ancestor in (normalized, *normalized.parents):
        if (ancestor / ".git").exists():
            raise ReadinessError("UNSAFE_LEDGER_LOCATION")
    return normalized


def _ensure_private_parent(path: Path) -> None:
    path = _validate_ledger_location(path)
    parent = path.parent
    if parent.is_symlink():
        raise ReadinessError("UNSAFE_LEDGER_PARENT")
    if not parent.exists():
        parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not parent.is_dir():
        raise ReadinessError("UNSAFE_LEDGER_PARENT")
    info = parent.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ReadinessError("UNSAFE_LEDGER_PARENT_PERMISSIONS")


def initialize_ledger(
    proposal: Mapping[str, Any],
    confirmation: Confirmation,
    *,
    path: Path,
) -> dict[str, Any]:
    """Confirm the proposed opening inventory once and atomically persist it."""
    path = Path(path)
    if not isinstance(confirmation, Confirmation):
        raise ReadinessError("OWNER_CONFIRMATION_REQUIRED")
    if not confirmation.approved:
        raise ReadinessError("OWNER_CONFIRMATION_REQUIRED")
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
    if path.exists() or path.is_symlink():
        raise ReadinessError("LEDGER_ALREADY_EXISTS")
    confirmed = _now_aware(confirmation.confirmed_at, "confirmed_at")
    _validate_confirmed_proposal(proposal)
    digest = _proposal_digest(proposal)
    if confirmation.proposal_digest != digest:
        raise ReadinessError("PROPOSAL_DIGEST_MISMATCH")
    _ensure_private_parent(path)
    with _ledger_lock(path):
        if path.exists() or path.is_symlink():
            raise ReadinessError("LEDGER_ALREADY_EXISTS")
        opening_session = str(proposal["opening_session"])
        allocations = {
            key: int(proposal["allocations_paise"][key]) for key in PHASE_KEYS
        }
        opening_lots = [
            {
                "lot_id": item["lot_id"],
                "symbol": item["symbol"],
                "isin": item["isin"],
                "allocation": str(item["allocation"]),
                "shares": int(item["shares"]),
                "origin": item.get("origin", "opening_statement"),
                "opened_session": opening_session,
                "managed_by": "STRATEGY",
                "unsettled_shares": 0,
            }
            for item in proposal["strategy_assignments"]
        ]
        opening_external = [
            dict(item, managed_by="EXTERNAL") for item in proposal["external_holdings"]
        ]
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
                "proposal_digest": digest,
                "snapshot_digest": proposal["snapshot_digest"],
            },
            "confirmed_proposal": copy.deepcopy(dict(proposal)),
            "source_receipts": list(proposal.get("source_receipts", [])),
            "allocations": {
                key: {
                    "cash_paise": allocations[key],
                    "unsettled_cash_paise": 0,
                    "reservations_paise": 0,
                    "pending_sales": [],
                }
                for key in PHASE_KEYS
            },
            "strategy_lots": copy.deepcopy(opening_lots),
            "external_holdings": copy.deepcopy(opening_external),
            "external_gtts": copy.deepcopy(list(proposal.get("external_gtts", []))),
            "external_events": [],
            "pending_external_markers": list(proposal.get("ambiguous_holdings", [])),
            "processed_sessions": [],
            "processed_cash_changes": {},
            "processed_fills": {},
            "processed_external_events": {},
            "settled_sales": {},
            "orders": [],
            "reviews": [],
            "opening_allocations_paise": copy.deepcopy(allocations),
            "opening_strategy_lots": copy.deepcopy(opening_lots),
            "opening_external_holdings": copy.deepcopy(opening_external),
            "fill_events": [],
            "settlement_events": [],
            "purchase_settlement_events": [],
            "processed_purchase_settlements": {},
            "cash_change_events": [],
            "revision": 0,
        }
        if proposal.get("account_mode", "SHARED") != "SHARED":
            ledger["account_mode"] = proposal["account_mode"]
        if proposal.get("transition_from") is not None:
            ledger["transition_from"] = copy.deepcopy(proposal["transition_from"])
        _ledger_validate(ledger)
        _write_ledger_unlocked(path, ledger)
        return ledger


@contextmanager
def _ledger_lock(path: Path):
    _ensure_private_parent(path)
    lock_path = path.with_suffix(path.suffix + ".lock")
    if lock_path.is_symlink():
        raise ReadinessError("UNSAFE_LEDGER_LOCK_PATH")
    lock_fd = os.open(
        lock_path,
        os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        info = os.fstat(lock_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ReadinessError("UNSAFE_LEDGER_LOCK_PATH")
        os.fchmod(lock_fd, 0o600)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def _write_ledger_unlocked(path: Path, ledger: Mapping[str, Any]) -> None:
    """Validate replay and atomically write a private ledger (caller holds lock)."""
    path = _validate_ledger_location(path)
    _ledger_validate(ledger)
    replay = replay_ledger(ledger)
    if replay["status"] != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH", ",".join(replay["differences"]))
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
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


def save_ledger(
    path: Path, ledger: Mapping[str, Any], *, expected_digest: str | None = None
) -> None:
    """Atomic private JSON write (0600, fsync file + directory)."""
    path = Path(path)
    if expected_digest is not None and path.is_symlink():
        raise ReadinessError("LEDGER_CONCURRENT_MODIFICATION")
    with _ledger_lock(path):
        if expected_digest is not None:
            if path.is_symlink() or not path.is_file():
                raise ReadinessError("LEDGER_CONCURRENT_MODIFICATION")
            current = load_ledger(path)
            if canonical_digest(current) != expected_digest:
                raise ReadinessError("LEDGER_CONCURRENT_MODIFICATION")
        _write_ledger_unlocked(path, ledger)


def load_ledger(path: Path) -> dict[str, Any]:
    path = _validate_ledger_location(path)
    if path.is_symlink() or not path.is_file():
        raise ReadinessError("LEDGER_UNAVAILABLE")
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir():
        raise ReadinessError("LEDGER_UNAVAILABLE")
    parent_info = parent.stat()
    if parent_info.st_uid != os.getuid() or parent_info.st_mode & 0o077:
        raise ReadinessError("LEDGER_PERMISSIONS_UNSAFE")
    info = path.stat()
    if info.st_mode & 0o777 != 0o600:
        raise ReadinessError("LEDGER_PERMISSIONS_UNSAFE")
    if info.st_uid != os.getuid():
        raise ReadinessError("LEDGER_OWNER_UNSAFE")
    try:
        ledger = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ReadinessError("LEDGER_CORRUPT") from exc
    _ledger_validate(ledger)
    replay = replay_ledger(ledger)
    if replay["status"] != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH", ",".join(replay["differences"]))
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
        "broker_total_shares_by_symbol": {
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


def _trade_reported_day(row: Mapping[str, Any]) -> date | None:
    value = row.get("reported_at")
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        kind, parsed = _parse_broker_timestamp(value, "trade reported_at")
    except ReadinessError:
        return None
    if kind == "date":
        return parsed
    if kind == "datetime":
        return parsed.astimezone(IST).date()
    return None


def _strategy_trade_ids(ledger: Mapping[str, Any] | None) -> set[str]:
    processed = (ledger or {}).get("processed_fills", {})
    if not isinstance(processed, Mapping):
        return set()
    ids = {str(key) for key in processed}
    for value in processed.values():
        if not isinstance(value, Mapping):
            continue
        fill = value.get("fill")
        if isinstance(fill, Mapping):
            fill_id = fill.get("fill_id")
            if fill_id not in (None, ""):
                ids.add(str(fill_id))
    return ids


def _external_trade_ids(ledger: Mapping[str, Any] | None) -> set[str]:
    events = (ledger or {}).get("external_events", [])
    if not isinstance(events, (list, tuple)):
        return set()
    return {
        event["trade_id"]
        for event in events
        if isinstance(event, Mapping)
        and isinstance(event.get("trade_id"), str)
        and event.get("trade_id")
    }


def _ledger_opening_day(ledger: Mapping[str, Any] | None) -> date | None:
    raw = (ledger or {}).get("opening_session")
    if not isinstance(raw, str):
        return None
    try:
        return _date_parse(raw, "opening_session")
    except ReadinessError:
        return None


def _row_classification(
    row: Mapping[str, Any],
    *,
    strategy_ids: set[str],
    external_ids: set[str],
    ownership_conflicts: set[str],
    opening_day: date | None,
) -> str:
    trade_id = str(row.get("trade_id") or "")
    if trade_id in ownership_conflicts:
        return "CONFLICT"
    if trade_id in strategy_ids:
        return "STRATEGY"
    if trade_id in external_ids:
        return "EXTERNAL"
    day = _trade_reported_day(row)
    if opening_day is not None and day is not None and day < opening_day:
        return "PRE_OPENING"
    return "UNATTRIBUTED"


def _classify_broker_trades(
    ledger: Mapping[str, Any] | None, snapshot: BrokerSnapshot
) -> dict[str, Any]:
    strategy_ids = _strategy_trade_ids(ledger)
    external_ids = _external_trade_ids(ledger)
    ownership_conflicts = sorted(strategy_ids & external_ids)
    opening_day = _ledger_opening_day(ledger)
    rows: list[dict[str, Any]] = []
    if snapshot.trades.status == "OK" and snapshot.trades.pagination_complete:
        rows = [
            {
                "trade_id": str(row.get("trade_id") or ""),
                "order_id": row.get("order_id"),
                "symbol": row.get("symbol"),
                "side": row.get("side"),
                "quantity": row.get("quantity"),
                "classification": _row_classification(
                    row,
                    strategy_ids=strategy_ids,
                    external_ids=external_ids,
                    ownership_conflicts=set(ownership_conflicts),
                    opening_day=opening_day,
                ),
            }
            for row in snapshot.trades.rows
            if isinstance(row, Mapping)
        ]
    counts = Counter(row["classification"] for row in rows)
    return {
        "trades_status": snapshot.trades.status,
        "strategy_count": counts.get("STRATEGY", 0),
        "external_count": counts.get("EXTERNAL", 0),
        "unattributed_count": counts.get("UNATTRIBUTED", 0),
        "conflict_count": counts.get("CONFLICT", 0),
        "ownership_conflict": bool(ownership_conflicts),
        "unattributed": counts.get("UNATTRIBUTED", 0) > 0,
        "trades": rows,
    }


def _safe_int(value: Any) -> int | None:
    return value if type(value) is int else None


def _map_broker_order_status(
    broker_status: str, filled_shares: int, quantity: int
) -> str | None:
    if broker_status in {"COMPLETE", "FILLED"}:
        return "FILLED" if filled_shares == quantity else None
    if broker_status in {"CANCELLED", "CANCELED"}:
        return "CANCELLED"
    if broker_status == "REJECTED":
        return "REJECTED" if filled_shares == 0 else None
    if broker_status == "EXPIRED":
        return "EXPIRED"
    if broker_status in _BROKER_OPEN_ORDER_STATUSES:
        return "PARTIALLY_FILLED" if filled_shares > 0 else "ACKNOWLEDGED"
    return None


def _valid_gtt_event_gtt(gtt: Any, rule_id: str) -> bool:
    if not isinstance(gtt, Mapping) or set(gtt) != _GTT_KEYS:
        return False
    symbol = gtt.get("symbol")
    side = gtt.get("side")
    quantity = gtt.get("quantity")
    status = gtt.get("status")
    return (
        gtt.get("rule_id") == rule_id
        and gtt.get("managed_by") == "EXTERNAL"
        and isinstance(symbol, str)
        and bool(symbol.strip())
        and isinstance(side, str)
        and side in {"BUY", "SELL"}
        and type(quantity) is int
        and quantity > 0
        and isinstance(status, str)
        and status in _SYNCABLE_GTT_STATUSES
    )


def _valid_gtt_event_identity(event: Mapping[str, Any]) -> bool:
    event_id = event.get("event_id")
    rule_id = event.get("rule_id")
    kind = event.get("kind")
    return (
        isinstance(event_id, str)
        and bool(event_id.strip())
        and event_id == event_id.strip()
        and isinstance(rule_id, str)
        and bool(rule_id.strip())
        and rule_id == rule_id.strip()
        and isinstance(kind, str)
        and kind in {"STATUS_SYNC", "REGISTER_EXTERNAL"}
    )


def _valid_gtt_event_header(event: Mapping[str, Any]) -> bool:
    observed = event.get("observed_at")
    snapshot_digest = event.get("snapshot_digest")
    source_receipt = event.get("source_receipt")
    if not isinstance(observed, str):
        return False
    try:
        _iso_parse(observed, "observed_at")
    except ReadinessError:
        return False
    return (
        isinstance(snapshot_digest, str)
        and re.fullmatch(r"[0-9a-f]{64}", snapshot_digest) is not None
        and isinstance(source_receipt, str)
        and bool(source_receipt.strip())
    )


def _validate_external_gtt_event(event: Any) -> None:
    if not isinstance(event, Mapping) or set(event) != _GTT_EVENT_KEYS:
        raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
    if not _valid_gtt_event_identity(event) or not _valid_gtt_event_header(event):
        raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
    if not _valid_gtt_event_gtt(event.get("gtt"), event["rule_id"]):
        raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
    digest = event.get("digest")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
    without_digest = {key: value for key, value in event.items() if key != "digest"}
    if digest != canonical_digest(without_digest):
        raise ReadinessError("EXTERNAL_GTT_EVENT_DIGEST_MISMATCH")


def _apply_external_gtt_event(
    gtts: Sequence[Mapping[str, Any]], event: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Pure GTT event application shared by live sync and ledger replay."""
    _validate_external_gtt_event(event)
    if isinstance(gtts, (str, bytes)) or not isinstance(gtts, Sequence):
        raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
    out: list[dict[str, Any]] = []
    for row in gtts:
        if not isinstance(row, Mapping):
            raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
        rule_id = row.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id:
            raise ReadinessError("EXTERNAL_GTT_EVENT_INVALID")
        out.append(copy.deepcopy(dict(row)))
    rule_id = str(event.get("rule_id"))
    gtt = event["gtt"]
    index = next(
        (i for i, row in enumerate(out) if row.get("rule_id") == rule_id), None
    )
    if event.get("kind") == "REGISTER_EXTERNAL":
        if index is not None:
            raise ReadinessError("EXTERNAL_GTT_ALREADY_REGISTERED")
        out.append(copy.deepcopy(dict(gtt)))
        return out
    if index is None:
        raise ReadinessError("EXTERNAL_GTT_UNKNOWN_RULE")
    prior = out[index]
    prior_status = str(prior.get("status") or "").upper()
    if (
        prior_status in TERMINAL_GTT_STATUSES
        and gtt["status"] not in TERMINAL_GTT_STATUSES
    ):
        raise ReadinessError("EXTERNAL_GTT_TERMINAL_RESURRECTION")
    if (
        prior.get("symbol") != gtt["symbol"]
        or str(prior.get("side") or "").upper() != gtt["side"]
        or prior.get("quantity") != gtt["quantity"]
    ):
        raise ReadinessError("EXTERNAL_GTT_COMMITMENT_MISMATCH")
    prior["status"] = gtt["status"]
    return out


def _reconstruct_external_gtts(
    proposal: Mapping[str, Any],
    ledger: Mapping[str, Any],
    differences: list[str],
) -> list[dict[str, Any]]:
    proposal_gtts = proposal.get("external_gtts")
    if isinstance(proposal_gtts, list):
        gtt_acc: list[dict[str, Any]] = copy.deepcopy(proposal_gtts)
    else:
        differences.append("external_gtts")
        gtt_acc = []
    raw_events = ledger.get("external_gtt_events", [])
    if not isinstance(raw_events, list):
        differences.append("external_gtt_events_invalid")
        raw_events = []
    seen_ids: set[str] = set()
    last_obs: datetime | None = None
    for ev in raw_events:
        if not isinstance(ev, Mapping):
            differences.append("external_gtt_event_invalid")
            continue
        eid = ev.get("event_id")
        if isinstance(eid, str) and eid.strip() and eid in seen_ids:
            differences.append("external_gtt_event_duplicate")
            continue
        if isinstance(eid, str):
            seen_ids.add(eid)
        try:
            stamp = _iso_parse(str(ev.get("observed_at")), "observed_at")
        except ReadinessError:
            differences.append("external_gtt_event_invalid")
            continue
        if last_obs is not None and stamp < last_obs:
            differences.append("external_gtt_event_order")
            continue
        last_obs = stamp
        try:
            gtt_acc = _apply_external_gtt_event(gtt_acc, ev)
        except ReadinessError as exc:
            differences.append(
                _GTT_EVENT_DIFF_CODES.get(exc.code, "external_gtt_event_invalid")
            )
    return gtt_acc


def _gtt_row_active(
    row: Mapping[str, Any],
    active_by_rule: Mapping[str, bool],
    rule_id: str,
) -> bool:
    if rule_id in active_by_rule:
        return active_by_rule[rule_id]
    status = str(row.get("status") or "").strip().upper()
    return (
        status in ACTIVE_GTT_STATUSES
        or (bool(status) and status not in TERMINAL_GTT_STATUSES)
        or row.get("active") is True
    )


def _gtt_commitment_differs(
    ledger_gtt: Mapping[str, Any], broker_row: Mapping[str, Any]
) -> bool:
    return (
        str(ledger_gtt.get("symbol")) != str(broker_row.get("symbol"))
        or str(ledger_gtt.get("side") or "").upper()
        != str(broker_row.get("side") or "").upper()
        or ledger_gtt.get("quantity") != broker_row.get("quantity")
    )


def _classify_gtt_transition(
    ledger_status: str | None, broker_status: str | None
) -> tuple[str, bool, str | None]:
    if ledger_status in TERMINAL_GTT_STATUSES and broker_status in ACTIVE_GTT_STATUSES:
        return "TERMINAL_RESURRECTION", False, "GTT_TERMINAL_RESURRECTION"
    if ledger_status == broker_status:
        return "MATCHED", False, None
    if ledger_status == "NEW" and broker_status in TERMINAL_GTT_STATUSES:
        return "STATUS_CHANGE", True, "GTT_SYNC_REQUIRED"
    return (
        "STATUS_TRANSITION_UNVERIFIED",
        False,
        "GTT_STATUS_TRANSITION_UNVERIFIED",
    )


def _classify_gtt_rule(
    *,
    section_readable: bool,
    ledger_gtt: Mapping[str, Any] | None,
    broker_row: Mapping[str, Any] | None,
    active: bool,
    ledger_status: str | None,
    broker_status: str | None,
    gtt_type: Any,
) -> tuple[str, bool, str | None]:
    if not section_readable:
        return "BROKER_SECTION_UNVERIFIED", False, None
    if broker_row is None:
        return "MISSING_FROM_BROKER", False, "GTT_MISSING_FROM_BROKER_LIST"
    if broker_status not in _SYNCABLE_GTT_STATUSES or (
        ledger_gtt is not None and ledger_status not in _SYNCABLE_GTT_STATUSES
    ):
        return "UNVERIFIED_STATUS", False, "GTT_STATUS_UNVERIFIED"
    if ledger_gtt is not None and _gtt_commitment_differs(ledger_gtt, broker_row):
        return "COMMITMENT_MISMATCH", False, "GTT_COMMITMENT_MISMATCH"
    if active and gtt_type is not None and str(gtt_type).upper() != "SINGLE":
        return "OCO_OR_LINKED_UNRESOLVED", False, "GTT_OCO_COMMITMENT_UNRESOLVED"
    if ledger_gtt is None:
        classification = "UNRECORDED_ACTIVE" if active else "UNRECORDED_TERMINAL"
        return classification, False, None
    return _classify_gtt_transition(ledger_status, broker_status)


def _build_gtt_rule_entry(
    rule_id: str,
    ledger_gtt: Mapping[str, Any] | None,
    broker_row: Mapping[str, Any] | None,
    active_by_rule: Mapping[str, bool],
    section_readable: bool,
) -> tuple[dict[str, Any], str | None]:
    ledger_status = (
        str(ledger_gtt.get("status") or "").strip().upper()
        if ledger_gtt is not None
        else None
    )
    broker_status = (
        str(broker_row.get("status") or "").strip().upper()
        if broker_row is not None
        else None
    )
    active = (
        _gtt_row_active(broker_row, active_by_rule, rule_id)
        if broker_row is not None
        else False
    )
    ledger_source = ledger_gtt if ledger_gtt is not None else {}
    broker_source = broker_row if broker_row is not None else {}
    symbol = str(
        broker_source.get("symbol")
        if broker_row is not None
        else ledger_source.get("symbol")
    )
    side = str(
        (broker_source if broker_row is not None else ledger_source).get("side") or ""
    ).upper()
    quantity = (
        broker_source.get("quantity")
        if broker_row is not None
        else ledger_source.get("quantity")
    )
    gtt_type = (
        broker_source.get("gtt_type")
        if broker_row is not None
        else ledger_source.get("gtt_type")
    )
    classification, sync_eligible, blocker = _classify_gtt_rule(
        section_readable=section_readable,
        ledger_gtt=ledger_gtt,
        broker_row=broker_row,
        active=active,
        ledger_status=ledger_status,
        broker_status=broker_status,
        gtt_type=gtt_type,
    )
    entry = {
        "rule_id": rule_id,
        "symbol": symbol,
        "side": side,
        "ledger_status": ledger_status,
        "broker_status": broker_status,
        "quantity": quantity,
        "gtt_type": gtt_type,
        "classification": classification,
        "child_order_id": None,
        "sync_eligible": sync_eligible,
    }
    return entry, blocker


def _gtt_section_readable(section: SectionRead) -> bool:
    return (
        isinstance(section.status, str)
        and section.status in {"OK", "CONFIRMED_EMPTY"}
        and bool(section.pagination_complete)
        and not section.limitation
        and not section.limitations
        and not (section.status == "CONFIRMED_EMPTY" and section.rows)
    )


def _broker_gtt_rows(snapshot: BrokerSnapshot) -> dict[str, Mapping[str, Any]]:
    rows: dict[str, Mapping[str, Any]] = {}
    for row in snapshot.gtts.rows:
        if not isinstance(row, Mapping):
            continue
        rule_id = str(row.get("rule_id") or "")
        if not rule_id:
            continue
        rows.setdefault(rule_id, row)
    return rows


def _ledger_gtt_rows(ledger: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    rows: dict[str, Mapping[str, Any]] = {}
    if not isinstance(ledger, Mapping):
        return rows
    raw = ledger.get("external_gtts", [])
    if not isinstance(raw, list):
        return rows
    for row in raw:
        if not isinstance(row, Mapping):
            continue
        rule_id = row.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id:
            continue
        rows.setdefault(rule_id, row)
    return rows


def _gtt_ledger_count(ledger: Mapping[str, Any] | None) -> int:
    if not isinstance(ledger, Mapping):
        return 0
    raw = ledger.get("external_gtts", [])
    return len(raw) if isinstance(raw, list) else 0


def _gtt_child_candidates(
    snapshot: BrokerSnapshot, rule_id: str, broker_row: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    symbol = str(broker_row.get("symbol") or "").upper()
    side = str(broker_row.get("side") or "").upper()
    candidates: list[Mapping[str, Any]] = []
    for order in snapshot.orders.rows:
        if not isinstance(order, Mapping):
            continue
        if str(order.get("exchange") or "NSE").upper() != "NSE":
            continue
        parent = order.get("parent_order_id")
        parent_str = "" if parent is None else str(parent)
        different_parent = bool(parent_str.strip()) and parent_str != rule_id
        parent_match = parent is not None and parent_str != "" and parent_str == rule_id
        variety_match = (
            not different_parent
            and str(order.get("variety") or "").upper() == "GTT"
            and str(order.get("symbol") or "").upper() == symbol
            and str(order.get("side") or "").upper() == side
        )
        if parent_match or variety_match:
            candidates.append(order)
    return candidates


def _match_gtt_child(
    orders_ok: bool,
    candidates: Sequence[Mapping[str, Any]],
    broker_row: Mapping[str, Any],
) -> str | None:
    if not orders_ok or len(candidates) != 1:
        return None
    candidate = candidates[0]
    child_id = candidate.get("order_id")
    candidate_quantity = candidate.get("quantity")
    broker_quantity = broker_row.get("quantity")
    disclosed_quantity = broker_row.get("disclosed_quantity")
    if not isinstance(child_id, str) or not child_id.strip():
        return None
    if type(candidate_quantity) is not int:
        return None
    if candidate_quantity == broker_quantity or (
        type(disclosed_quantity) is int
        and disclosed_quantity > 0
        and candidate_quantity == disclosed_quantity
    ):
        return child_id
    return None


def _gtt_duplicate_rule_ids(snapshot: BrokerSnapshot) -> set[str]:
    broker_counts = Counter(
        str(row.get("rule_id", ""))
        for row in snapshot.gtts.rows
        if isinstance(row, Mapping) and str(row.get("rule_id", ""))
    )
    return {rule_id for rule_id, count in broker_counts.items() if count > 1}


def _apply_gtt_duplicate_override(
    entry: dict[str, Any],
    rule_id: str,
    duplicate_ids: set[str],
    section_readable: bool,
) -> str | None:
    if not section_readable or rule_id not in duplicate_ids:
        return None
    entry["classification"] = "DUPLICATE_RULE_ID"
    entry["sync_eligible"] = False
    entry["child_order_id"] = None
    return "DUPLICATE_GTT_RULE_ID"


def _gtt_trigger_children(
    snapshot: BrokerSnapshot,
    broker_rows: Mapping[str, Mapping[str, Any]],
    entries_by_id: dict[str, dict[str, Any]],
    blockers: set[str],
    *,
    excluded_ids: set[str] | None = None,
) -> None:
    excluded = excluded_ids or set()
    orders_ok = (
        snapshot.orders.status == "OK"
        and snapshot.orders.pagination_complete
        and not snapshot.orders.limitation
        and not snapshot.orders.limitations
    )
    for rule_id, broker_row in broker_rows.items():
        if rule_id in excluded:
            continue
        status = str(broker_row.get("status") or "").strip().upper()
        if status != "TRIGGERED":
            continue
        candidates = _gtt_child_candidates(snapshot, rule_id, broker_row)
        child_id = _match_gtt_child(orders_ok, candidates, broker_row)
        if child_id is None:
            blockers.add("GTT_TRIGGER_CHILD_ORDER_UNRESOLVED")
            continue
        entry = entries_by_id.get(rule_id)
        if entry is not None:
            entry["child_order_id"] = child_id


def _gtt_external_shares(
    ledger: Mapping[str, Any] | None,
) -> dict[str, int]:
    counter: Counter[str] = Counter()
    if isinstance(ledger, Mapping):
        raw = ledger.get("external_holdings", [])
        if isinstance(raw, list):
            for lot in raw:
                if isinstance(lot, Mapping):
                    counter[str(lot.get("symbol"))] += int(lot.get("shares", 0))
    return {symbol: counter[symbol] for symbol in sorted(counter)}


def _gtt_commitments(
    snapshot: BrokerSnapshot,
    active_by_rule: Mapping[str, bool],
    ledger: Mapping[str, Any] | None,
    *,
    excluded_ids: set[str] | None = None,
) -> tuple[dict[str, int], dict[str, int], list[dict[str, Any]]]:
    excluded = excluded_ids or set()
    locked: Counter[str] = Counter()
    buy_rows: list[dict[str, Any]] = []
    for row in snapshot.gtts.rows:
        if not isinstance(row, Mapping):
            continue
        rule_id = str(row.get("rule_id") or "")
        if rule_id in excluded:
            continue
        if not _gtt_row_active(row, active_by_rule, rule_id):
            continue
        side = str(row.get("side") or "").upper()
        if side == "SELL":
            symbol = row.get("symbol")
            gtt_type = row.get("gtt_type")
            quantity = row.get("quantity")
            if (
                isinstance(symbol, str)
                and symbol.strip()
                and (gtt_type is None or str(gtt_type).upper() == "SINGLE")
                and type(quantity) is int
                and quantity > 0
            ):
                locked[symbol] += quantity
        elif side == "BUY":
            price = row.get("price_paise")
            price_value = price if type(price) is int and price > 0 else None
            quantity = row.get("quantity")
            gross = (
                price_value * quantity
                if price_value is not None and type(quantity) is int and quantity > 0
                else None
            )
            buy_rows.append(
                {
                    "rule_id": rule_id,
                    "symbol": str(row.get("symbol")),
                    "quantity": quantity,
                    "price_paise": price_value,
                    "gross_paise": gross,
                }
            )
    locked_result = {symbol: locked[symbol] for symbol in sorted(locked)}
    external_result = _gtt_external_shares(ledger)
    buy_rows.sort(key=lambda item: item["rule_id"])
    return locked_result, external_result, buy_rows


def _reconcile_gtts(
    ledger: Mapping[str, Any] | None,
    snapshot: BrokerSnapshot,
    snapshot_check: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Pure GTT reconciliation used by review and by safe sync eligibility."""
    if snapshot_check is None:
        snapshot_check = verify_snapshot(
            snapshot,
            ledger["account_id"] if isinstance(ledger, Mapping) else None,
        )
    active_by_rule = {
        str(row.get("rule_id")): bool(row.get("active"))
        for row in snapshot_check.get("gtt_rows", [])
        if isinstance(row, Mapping)
    }
    broker_rows = _broker_gtt_rows(snapshot)
    ledger_rows = _ledger_gtt_rows(ledger)
    section_readable = _gtt_section_readable(snapshot.gtts)
    dup_broker_ids = _gtt_duplicate_rule_ids(snapshot)
    rule_ids = sorted(set(broker_rows) | set(ledger_rows))
    rules: list[dict[str, Any]] = []
    entries_by_id: dict[str, dict[str, Any]] = {}
    blockers: set[str] = set()
    for rule_id in rule_ids:
        entry, blocker = _build_gtt_rule_entry(
            rule_id,
            ledger_rows.get(rule_id),
            broker_rows.get(rule_id),
            active_by_rule,
            section_readable,
        )
        duplicate_blocker = _apply_gtt_duplicate_override(
            entry, rule_id, dup_broker_ids, section_readable
        )
        if duplicate_blocker is not None:
            blocker = duplicate_blocker
        rules.append(entry)
        entries_by_id[rule_id] = entry
        if ledger is not None and blocker is not None:
            blockers.add(blocker)
    if ledger is not None:
        _gtt_trigger_children(
            snapshot,
            broker_rows,
            entries_by_id,
            blockers,
            excluded_ids=dup_broker_ids,
        )
    locked, external, buy_commitments = _gtt_commitments(
        snapshot, active_by_rule, ledger, excluded_ids=dup_broker_ids
    )
    if ledger is not None and any(
        locked[symbol] > external.get(symbol, 0) for symbol in locked
    ):
        blockers.add("GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES")
    return {
        "gtts_status": snapshot.gtts.status,
        "pagination_complete": bool(snapshot.gtts.pagination_complete),
        "section_readable": section_readable,
        "broker_active_count": snapshot_check.get("active_gtt_count"),
        "ledger_gtt_count": _gtt_ledger_count(ledger),
        "rules": rules,
        "locked_sell_shares_by_symbol": locked,
        "external_shares_by_symbol": external,
        "buy_gtt_commitments": buy_commitments,
        "blockers": sorted(blockers),
    }


def _pending_base_entry(lo: Mapping[str, Any]) -> dict[str, Any]:
    raw_order_id = lo.get("order_id")
    if isinstance(raw_order_id, str):
        order_id: Any = raw_order_id
    elif raw_order_id is None:
        order_id = ""
    else:
        order_id = str(raw_order_id)
    return {
        "order_id": order_id,
        "allocation": lo.get("allocation"),
        "symbol": lo.get("symbol"),
        "side": lo.get("side"),
        "ledger_status": lo.get("status"),
        "broker_status": None,
        "ledger_filled_shares": _safe_int(lo.get("filled_shares", 0)),
        "broker_filled_quantity": None,
        "unreconciled_fills": None,
        "classification": "IDENTITY_MISMATCH",
        "target_status": None,
        "sync_eligible": False,
        "reason_code": "PENDING_ORDER_MISMATCH",
    }


def _pending_single_match(
    entry: dict[str, Any],
    ledger_order: Mapping[str, Any],
    broker_row: Mapping[str, Any],
) -> tuple[dict[str, Any], str | None]:
    broker_status_raw = str(broker_row.get("status") or "").strip().upper()
    entry["broker_status"] = broker_status_raw or None
    filled_quantity = broker_row.get("filled_quantity")
    if type(filled_quantity) is int:
        entry["broker_filled_quantity"] = filled_quantity
    broker_quantity = broker_row.get("quantity")
    identity_bad = (
        str(broker_row.get("symbol")) != str(ledger_order.get("symbol"))
        or str(broker_row.get("side") or "").upper()
        != str(ledger_order.get("side") or "").upper()
        or type(broker_quantity) is not int
        or broker_quantity != ledger_order.get("quantity")
    )
    if identity_bad:
        return entry, "PENDING_ORDER_MISMATCH"
    if type(filled_quantity) is not int or filled_quantity < 0:
        entry["classification"] = "EVIDENCE_INVALID"
        entry["reason_code"] = "PENDING_ORDER_EVIDENCE_INVALID"
        return entry, "PENDING_ORDER_EVIDENCE_INVALID"
    ledger_filled = entry["ledger_filled_shares"]
    ledger_quantity = ledger_order.get("quantity")
    if ledger_filled is None or type(ledger_quantity) is not int:
        entry["classification"] = "EVIDENCE_INVALID"
        entry["reason_code"] = "PENDING_ORDER_EVIDENCE_INVALID"
        return entry, "PENDING_ORDER_EVIDENCE_INVALID"
    unreconciled = filled_quantity - ledger_filled
    entry["unreconciled_fills"] = unreconciled
    if unreconciled != 0:
        entry["classification"] = "UNRECONCILED_FILLS"
        entry["reason_code"] = "PENDING_ORDER_UNRECONCILED_FILLS"
        return entry, "PENDING_ORDER_UNRECONCILED_FILLS"
    target = _map_broker_order_status(broker_status_raw, ledger_filled, ledger_quantity)
    if target is None:
        entry["classification"] = "STATUS_UNVERIFIED"
        entry["reason_code"] = "PENDING_ORDER_STATUS_UNVERIFIED"
        return entry, "PENDING_ORDER_STATUS_UNVERIFIED"
    if target != ledger_order.get("status"):
        entry["classification"] = "STATUS_CHANGE"
        entry["target_status"] = target
        entry["sync_eligible"] = True
        entry["reason_code"] = "PENDING_ORDER_SYNC_REQUIRED"
        return entry, "PENDING_ORDER_SYNC_REQUIRED"
    entry["classification"] = "MATCHED_OPEN"
    entry["target_status"] = target
    entry["reason_code"] = None
    return entry, None


def _pending_order_entry(
    ledger_order: Mapping[str, Any],
    order_rows: Sequence[Any],
) -> tuple[dict[str, Any], str | None]:
    entry = _pending_base_entry(ledger_order)
    raw_order_id = ledger_order.get("order_id")
    if not isinstance(raw_order_id, str) or not raw_order_id.strip():
        return entry, "PENDING_ORDER_MISMATCH"
    matches = [
        row
        for row in order_rows
        if isinstance(row, Mapping)
        and (
            str(row.get("order_id")) == raw_order_id
            or str(row.get("trade_order_id") or "") == raw_order_id
        )
    ]
    if len(matches) == 0:
        entry["classification"] = "BROKER_ORDER_MISSING"
        entry["reason_code"] = "PENDING_ORDER_NOT_IN_BROKER_BOOK"
        return entry, "PENDING_ORDER_NOT_IN_BROKER_BOOK"
    if len(matches) > 1:
        entry["classification"] = "AMBIGUOUS_ORDER_MATCH"
        entry["reason_code"] = "AMBIGUOUS_PENDING_ORDER"
        return entry, "AMBIGUOUS_PENDING_ORDER"
    return _pending_single_match(entry, ledger_order, matches[0])


def _untracked_open_broker_orders(
    snapshot: BrokerSnapshot,
    ledger_orders: Sequence[Mapping[str, Any]],
    section_readable: bool,
) -> list[dict[str, Any]]:
    if not section_readable:
        return []
    ledger_ids = {str(row.get("order_id")) for row in ledger_orders}
    untracked: list[dict[str, Any]] = []
    for row in snapshot.orders.rows:
        if not isinstance(row, Mapping):
            continue
        status = str(row.get("status") or "").upper()
        if status in TERMINAL_ORDER_STATES:
            continue
        raw_id = str(row.get("order_id"))
        trade_order_id = row.get("trade_order_id")
        tracked = raw_id in ledger_ids or (
            trade_order_id is not None
            and str(trade_order_id) != ""
            and str(trade_order_id) in ledger_ids
        )
        if tracked:
            continue
        untracked.append(
            {
                "order_id": row.get("order_id"),
                "symbol": str(row.get("symbol") or ""),
                "side": str(row.get("side") or "").upper(),
                "status": status,
                "quantity": row.get("quantity"),
                "filled_quantity": row.get("filled_quantity"),
            }
        )
    untracked.sort(key=lambda item: str(item.get("order_id")))
    return untracked


def _is_ledger_open_status(status: Any) -> bool:
    return isinstance(status, str) and status in _LEDGER_OPEN_ORDER_STATES


def _reconcile_pending_orders(
    ledger: Mapping[str, Any] | None,
    snapshot: BrokerSnapshot,
) -> dict[str, Any]:
    ledger_orders: list[Mapping[str, Any]] = []
    if isinstance(ledger, Mapping) and isinstance(ledger.get("orders"), list):
        ledger_orders = [row for row in ledger["orders"] if isinstance(row, Mapping)]
    real_open = sorted(
        [
            row
            for row in ledger_orders
            if row.get("origin") == "manual_strategy_trade"
            and _is_ledger_open_status(row.get("status"))
        ],
        key=lambda row: str(row.get("order_id")),
    )
    sim_open = [
        row
        for row in ledger_orders
        if row.get("origin") != "manual_strategy_trade"
        and _is_ledger_open_status(row.get("status"))
    ]
    section_readable = (
        isinstance(snapshot.orders.status, str)
        and snapshot.orders.status in {"OK", "CONFIRMED_EMPTY"}
        and bool(snapshot.orders.pagination_complete)
        and not snapshot.orders.limitation
        and not snapshot.orders.limitations
        and not (snapshot.orders.status == "CONFIRMED_EMPTY" and snapshot.orders.rows)
    )
    untracked = (
        _untracked_open_broker_orders(snapshot, ledger_orders, section_readable)
        if isinstance(ledger, Mapping)
        else []
    )
    result: dict[str, Any] = {
        "orders_status": snapshot.orders.status,
        "pagination_complete": bool(snapshot.orders.pagination_complete),
        "section_readable": section_readable,
        "real_open_ledger_count": len(real_open),
        "skipped_simulated_open_count": len(sim_open),
        "pending_orders": [],
        "untracked_open_broker_orders": untracked,
        "blockers": [],
    }
    if ledger is None or not real_open:
        return result
    if not section_readable:
        pending_orders = []
        for ledger_order in real_open:
            entry = _pending_base_entry(ledger_order)
            entry["classification"] = "SNAPSHOT_UNVERIFIED"
            entry["reason_code"] = "PENDING_ORDER_SNAPSHOT_INVALID"
            pending_orders.append(entry)
        result["pending_orders"] = pending_orders
        result["blockers"] = ["PENDING_ORDER_SNAPSHOT_INVALID"]
        return result
    pending_orders = []
    blockers: set[str] = set()
    for ledger_order in real_open:
        entry, blocker = _pending_order_entry(ledger_order, snapshot.orders.rows)
        pending_orders.append(entry)
        if blocker is not None:
            blockers.add(blocker)
    result["pending_orders"] = pending_orders
    result["blockers"] = sorted(blockers)
    return result


def _pending_sale_items(ledger: Mapping[str, Any]) -> list[dict[str, Any]]:
    allocations = ledger.get("allocations", {})
    if not isinstance(allocations, Mapping):
        return []
    items: list[dict[str, Any]] = []
    for key in PHASE_KEYS:
        part = allocations.get(key, {})
        if not isinstance(part, Mapping):
            continue
        raw = part.get("pending_sales", [])
        if not isinstance(raw, list):
            continue
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            items.append(
                {
                    "fill_id": item.get("fill_id"),
                    "allocation": key,
                    "symbol": item.get("symbol"),
                    "shares": item.get("shares"),
                    "net_cash_paise": item.get("net_cash_paise"),
                    "session": item.get("session"),
                }
            )
    return items


def _reconcile_settlement_state(
    ledger: Mapping[str, Any] | None,
    snapshot: BrokerSnapshot,
    snapshot_check: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    holdings_status = snapshot.holdings.status
    if not isinstance(ledger, Mapping):
        return {
            "holdings_status": holdings_status,
            "symbols": [],
            "pending_sale_items": [],
            "pending_sale_count": 0,
            "blockers": [],
        }
    if snapshot_check is None:
        snapshot_check = verify_snapshot(snapshot, ledger.get("account_id"))
    strategy_shares: Counter[str] = Counter()
    strategy_unsettled: Counter[str] = Counter()
    external_shares: Counter[str] = Counter()
    for lot in ledger.get("strategy_lots", []) or []:
        if isinstance(lot, Mapping):
            symbol = str(lot.get("symbol"))
            strategy_shares[symbol] += int(lot.get("shares", 0))
            strategy_unsettled[symbol] += int(lot.get("unsettled_shares", 0))
    for lot in ledger.get("external_holdings", []) or []:
        if isinstance(lot, Mapping):
            external_shares[str(lot.get("symbol"))] += int(lot.get("shares", 0))
    broker_map = (
        snapshot_check.get("holdings_by_symbol", {})
        if isinstance(snapshot_check, Mapping)
        else {}
    )
    symbols = sorted(set(strategy_shares) | set(external_shares) | set(broker_map))
    entries: list[dict[str, Any]] = []
    blockers: set[str] = set()
    for symbol in symbols:
        shares = strategy_shares[symbol]
        unsettled = strategy_unsettled[symbol]
        settled = shares - unsettled
        external = external_shares[symbol]
        holding_row = broker_map.get(symbol)
        broker_present = holding_row is not None
        broker_settled = int(holding_row["settled_shares"]) if broker_present else 0
        broker_unsettled = (
            int(holding_row.get("unsettled_shares", 0)) if broker_present else 0
        )
        headroom = max(0, broker_settled - (settled + external))
        if settled + external > broker_settled:
            blockers.add("LEDGER_SETTLED_SHARES_EXCEED_BROKER")
        entries.append(
            {
                "symbol": symbol,
                "ledger_strategy_shares": shares,
                "ledger_strategy_settled_shares": settled,
                "ledger_strategy_unsettled_shares": unsettled,
                "ledger_external_shares": external,
                "broker_settled_shares": broker_settled,
                "broker_unsettled_shares": broker_unsettled,
                "settled_headroom_shares": headroom,
                "broker_present": broker_present,
            }
        )
    pending_items = _pending_sale_items(ledger)
    return {
        "holdings_status": holdings_status,
        "symbols": entries,
        "pending_sale_items": pending_items,
        "pending_sale_count": len(pending_items),
        "blockers": sorted(blockers),
    }


def _gtt_rule_unresolved(row: Mapping[str, Any], overdrawn_symbols: set[str]) -> bool:
    return (
        row.get("classification") not in {"MATCHED", "UNRECORDED_TERMINAL"}
        or (
            row.get("broker_status") == "TRIGGERED"
            and row.get("child_order_id") is None
        )
        or (row.get("side") == "SELL" and row.get("symbol") in overdrawn_symbols)
    )


def _build_unresolved_activity(
    ledger: Mapping[str, Any] | None,
    manual_activity: Mapping[str, Any],
    gtt_reconciliation: Mapping[str, Any],
    order_reconciliation: Mapping[str, Any],
    settlement_reconciliation: Mapping[str, Any],
) -> dict[str, Any]:
    trades = (
        manual_activity.get("trades", [])
        if isinstance(manual_activity, Mapping)
        else []
    )
    ambiguous = (
        [
            {
                "trade_id": row.get("trade_id"),
                "order_id": row.get("order_id"),
                "symbol": row.get("symbol"),
                "side": row.get("side"),
                "quantity": row.get("quantity"),
                "classification": row.get("classification"),
                "resolution_paths": list(_AMBIGUOUS_FILL_RESOLUTION_PATHS),
            }
            for row in trades
            if isinstance(row, Mapping)
            and row.get("classification") in {"UNATTRIBUTED", "CONFLICT"}
        ]
        if isinstance(trades, list)
        else []
    )
    pending_orders = (
        order_reconciliation.get("pending_orders", [])
        if isinstance(order_reconciliation, Mapping)
        else []
    )
    unresolved_order_count = (
        sum(
            1
            for row in pending_orders
            if isinstance(row, Mapping) and row.get("classification") != "MATCHED_OPEN"
        )
        if isinstance(pending_orders, list)
        else 0
    )
    gtt_mapping = gtt_reconciliation if isinstance(gtt_reconciliation, Mapping) else {}
    rules = gtt_mapping.get("rules", [])
    locked_shares = gtt_mapping.get("locked_sell_shares_by_symbol") or {}
    external_shares = gtt_mapping.get("external_shares_by_symbol") or {}
    overdrawn_symbols = (
        {
            symbol
            for symbol, locked in locked_shares.items()
            if type(locked) is int and locked > external_shares.get(symbol, 0)
        }
        if isinstance(locked_shares, Mapping) and isinstance(external_shares, Mapping)
        else set()
    )
    unresolved_gtt_count = (
        sum(
            1
            for row in rules
            if isinstance(row, Mapping) and _gtt_rule_unresolved(row, overdrawn_symbols)
        )
        if isinstance(rules, list)
        else 0
    )
    pending_sale_count = (
        settlement_reconciliation.get("pending_sale_count", 0)
        if isinstance(settlement_reconciliation, Mapping)
        else 0
    )
    settlement_symbols = (
        settlement_reconciliation.get("symbols", [])
        if isinstance(settlement_reconciliation, Mapping)
        else []
    )
    unsettled_total = (
        sum(
            int(row.get("ledger_strategy_unsettled_shares", 0))
            for row in settlement_symbols
            if isinstance(row, Mapping)
        )
        if isinstance(settlement_symbols, list)
        else 0
    )
    return {
        "ambiguous_fills": ambiguous,
        "unresolved_order_count": unresolved_order_count,
        "unresolved_gtt_count": unresolved_gtt_count,
        "pending_sale_count": pending_sale_count,
        "unsettled_strategy_shares_total": unsettled_total,
        "has_unresolved": bool(
            ambiguous
            or unresolved_order_count > 0
            or unresolved_gtt_count > 0
            or pending_sale_count > 0
            or unsettled_total > 0
            or bool(gtt_mapping.get("blockers"))
        ),
    }


def reconcile_ledger_to_snapshot(  # noqa: C901
    ledger: Mapping[str, Any], snapshot: BrokerSnapshot
) -> dict[str, Any]:
    snapshot_check = verify_snapshot(snapshot, ledger["account_id"])
    manual_activity = _classify_broker_trades(ledger, snapshot)
    totals = allocation_totals(ledger)
    broker_holdings = snapshot_check["holdings_by_symbol"]
    differences: list[dict[str, Any]] = []
    symbols = sorted(
        set(totals["broker_total_shares_by_symbol"]) | set(broker_holdings)
    )
    for symbol in symbols:
        ledger_qty = int(totals["broker_total_shares_by_symbol"].get(symbol, 0))
        row = broker_holdings.get(symbol, {})
        broker_settled = int(row.get("settled_shares", 0))
        broker_unsettled = int(row.get("unsettled_shares", 0))
        broker_qty = broker_settled + broker_unsettled
        if ledger_qty != broker_qty:
            differences.append(
                {
                    "symbol": symbol,
                    "ledger_shares": ledger_qty,
                    "broker_total_shares": broker_qty,
                    "broker_settled_shares": broker_settled,
                    "broker_unsettled_shares": broker_unsettled,
                    "reason": "SHARES_DIFFER",
                }
            )
        if broker_unsettled > 0:
            differences.append(
                {
                    "symbol": symbol,
                    "broker_unsettled_shares": broker_unsettled,
                    "reason": "UNSETTLED_EXPOSURE_PRESENT",
                    "warning_only": True,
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
    hard_differences = [
        row for row in differences if not row.get("warning_only", False)
    ]
    cash = snapshot_check["cash"]
    usable = cash.get("usable_paise")
    cash_difference = (
        totals["settled_cash_paise"] - int(usable) if usable is not None else None
    )
    unsettled_cash_difference = totals["unsettled_cash_paise"] - int(
        snapshot.funds.unsettled_credit_paise
    )
    if unsettled_cash_difference != 0:
        differences.append(
            {
                "reason": "UNSETTLED_CASH_DIFFER",
                "ledger_unsettled_cash_paise": totals["unsettled_cash_paise"],
                "broker_unsettled_credit_paise": int(
                    snapshot.funds.unsettled_credit_paise
                ),
            }
        )
        hard_differences.append(differences[-1])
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
            hard_differences.append(differences[-1])
    issuer_overlaps = {
        key: sorted(symbols) for key, symbols in issuers.items() if len(symbols) > 1
    }
    ledger_gtts = {
        str(row.get("rule_id")): row
        for row in ledger.get("external_gtts", [])
        if isinstance(row, Mapping)
    }
    unrecorded_gtts = []
    for row in snapshot_check.get("gtt_rows", []):
        if not row.get("active"):
            continue
        ledger_gtt = ledger_gtts.get(str(row.get("rule_id")))
        if (
            ledger_gtt is None
            or ledger_gtt.get("managed_by") != "EXTERNAL"
            or str(ledger_gtt.get("symbol", "")).upper()
            != str(row.get("symbol", "")).upper()
            or str(ledger_gtt.get("side", "")).upper()
            != str(row.get("side", "")).upper()
            or ledger_gtt.get("quantity") != row.get("quantity")
            or str(ledger_gtt.get("status", "")).upper()
            != str(row.get("status", "")).upper()
        ):
            unrecorded_gtts.append(row)
    blockers = list(snapshot_check["blockers"])
    if hard_differences:
        blockers.append("LEDGER_BROKER_MISMATCH")
    if cash_difference not in (0, None):
        blockers.append("LEDGER_CASH_MISMATCH")
    if issuer_overlaps:
        blockers.append("ISSUER_RECONCILIATION_REQUIRED")
    if unrecorded_gtts:
        blockers.append("UNRECORDED_ACTIVE_GTT")
    if manual_activity["ownership_conflict"]:
        blockers.append("TRADE_OWNERSHIP_CONFLICT")
    if manual_activity["unattributed"]:
        blockers.append("UNRECONCILED_MANUAL_TRADES_PRESENT")
    gtt_reconciliation = _reconcile_gtts(ledger, snapshot, snapshot_check)
    order_reconciliation = _reconcile_pending_orders(ledger, snapshot)
    settlement_reconciliation = _reconcile_settlement_state(
        ledger, snapshot, snapshot_check
    )
    blockers.extend(gtt_reconciliation["blockers"])
    blockers.extend(order_reconciliation["blockers"])
    blockers.extend(settlement_reconciliation["blockers"])
    return {
        "status": "VERIFIED" if not blockers else "BLOCKED",
        "blockers": sorted(set(blockers)),
        "snapshot_check": snapshot_check,
        "differences": differences,
        "cash_difference_paise": cash_difference,
        "issuer_overlaps": issuer_overlaps,
        "unrecorded_active_gtts": unrecorded_gtts,
        "manual_activity": manual_activity,
        "gtt_reconciliation": gtt_reconciliation,
        "order_reconciliation": order_reconciliation,
        "settlement_reconciliation": settlement_reconciliation,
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
    candidate = copy.deepcopy(ledger)
    confirmation_time = _iso_parse(
        str(candidate["confirmation"]["confirmed_at"]), "confirmation"
    )
    processed = candidate.setdefault("processed_cash_changes", {})
    last_time = confirmation_time
    for entry in processed.values():
        if isinstance(entry, Mapping) and isinstance(entry.get("settled_at"), str):
            last_time = max(
                last_time, _iso_parse(entry["settled_at"], "processed settled_at")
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
        if raw.get("account_id") != candidate["account_id"]:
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
        after = raw.get("balance_after_paise")
        _int_paise(after, "balance_after_paise")
        normalized = {
            "account_id": candidate["account_id"],
            "reference": reference,
            "settled_at": settled_at.isoformat(),
            "kind": raw["kind"],
            "amount_paise": amount,
            "allocations_paise": {key: int(allocations[key]) for key in PHASE_KEYS},
            "balance_after_paise": int(after),
        }
        digest = canonical_digest(normalized)
        if reference in processed:
            if processed[reference].get("digest") != digest:
                raise ReadinessError("DUPLICATE_CASH_CHANGE_CONFLICT", reference)
            skipped.append(reference)
            continue
        if settled_at <= last_time or settled_at > now:
            raise ReadinessError("CASH_CHANGE_TIME_OUT_OF_ORDER", reference)
        new_cash = {}
        for key in PHASE_KEYS:
            delta = (
                allocations[key]
                if raw["kind"] == "SETTLED_DEPOSIT"
                else -allocations[key]
            )
            updated = int(candidate["allocations"][key]["cash_paise"]) + delta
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
            candidate["allocations"][key]["cash_paise"] = new_cash[key]
        processed[reference] = {
            "digest": digest,
            "settled_at": settled_at.isoformat(),
            "amount_paise": amount,
            "kind": raw["kind"],
        }
        candidate.setdefault("cash_change_events", []).append(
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
        candidate["revision"] = int(candidate.get("revision", 0)) + 1
    ledger.clear()
    ledger.update(candidate)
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


def _lot_id_in_use(ledger: Mapping[str, Any], lot_id: str) -> bool:
    for field in ("strategy_lots", "external_holdings"):
        lots = ledger.get(field, [])
        if not isinstance(lots, (list, tuple)):
            continue
        if any(
            isinstance(lot, Mapping) and lot.get("lot_id") == lot_id for lot in lots
        ):
            return True
    return False


def reconcile_fill(  # noqa: C901
    ledger: dict[str, Any],
    fill: Mapping[str, Any],
) -> dict[str, Any]:
    """Only a reconciled broker fill changes strategy lots or allocation cash."""
    fill_id = fill.get("fill_id")
    if not isinstance(fill_id, str) or not fill_id.strip():
        raise ReadinessError("INVALID_FILL_ID")
    if "lot_id" in fill and fill["lot_id"] is not None:
        lot_id_value = fill["lot_id"]
        if (
            not isinstance(lot_id_value, str)
            or not lot_id_value.strip()
            or lot_id_value != lot_id_value.strip()
        ):
            raise ReadinessError("INVALID_FILL_LOT_ID")
    processed = ledger["processed_fills"]
    digest = canonical_digest(dict(fill))
    if fill_id in processed:
        if processed[fill_id].get("digest") != digest:
            raise ReadinessError("DUPLICATE_FILL_CONFLICT", fill_id)
        return {"status": "DUPLICATE_FILL_IGNORED", "fill_id": fill_id}
    if any(
        event.get("fill_id") == fill_id
        for event in ledger.get("fill_events", [])
        if isinstance(event, Mapping)
    ):
        raise ReadinessError("LEDGER_EVENT_STATE_MISMATCH", fill_id)
    if fill.get("reconciled") is not True:
        raise ReadinessError("UNRECONCILED_FILL_REJECTED", fill_id)
    order_id = fill.get("order_id")
    orders = {row["order_id"]: row for row in ledger["orders"]}
    if order_id not in orders:
        raise ReadinessError("FILL_ORDER_UNKNOWN", str(order_id))
    order = orders[order_id]
    if order.get("status") in {"REJECTED", "CANCELLED", "EXPIRED"}:
        raise ReadinessError("ORDER_NOT_FILLABLE", order_id)
    if fill_id in order.get("fills", []):
        raise ReadinessError("DUPLICATE_FILL_CONFLICT", fill_id)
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
    if order["side"] == "BUY" and (
        order.get("limit_price_paise") is None
        or price > int(order["limit_price_paise"])
    ):
        raise ReadinessError("FILL_ABOVE_LIMIT", fill_id)
    net_cash = _int_paise(fill.get("net_cash_paise"), "fill net cash", minimum=1)
    allocation = order["allocation"]
    book = ledger["allocations"][allocation]
    order_origin = (
        "manual_strategy_trade"
        if order.get("origin") == "manual_strategy_trade"
        else "reconciled_fill"
    )
    if order["side"] == "BUY":
        resolved_lot_id = (
            fill["lot_id"] if fill.get("lot_id") is not None else f"fill:{fill_id}"
        )
        if _lot_id_in_use(ledger, resolved_lot_id):
            raise ReadinessError("LOT_ID_CONFLICT")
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
        lot_id = fill["lot_id"] if fill.get("lot_id") is not None else f"fill:{fill_id}"
        ledger["strategy_lots"].append(
            {
                "lot_id": lot_id,
                "symbol": order["symbol"],
                "isin": order["isin"],
                "allocation": allocation,
                "shares": shares,
                "origin": order_origin,
                "opened_session": str(fill.get("session")),
                "managed_by": "STRATEGY",
                "unsettled_shares": shares,
                "fill_id": fill_id,
                "source_receipt": fill.get("source_receipt"),
            }
        )
    else:
        lots = _strategy_lots_for(ledger, allocation, order["symbol"])
        settled_available = sum(
            max(0, int(lot["shares"]) - int(lot.get("unsettled_shares", 0)))
            for lot in lots
        )
        if settled_available < shares:
            raise ReadinessError("SELL_EXCEEDS_SETTLED_SHARES", fill_id)
        remaining = shares
        for lot in sorted(
            lots,
            key=lambda row: (
                str(row.get("opened_session", "")),
                str(row.get("lot_id", "")),
            ),
        ):
            settled_qty = max(
                0, int(lot["shares"]) - int(lot.get("unsettled_shares", 0))
            )
            take = min(remaining, settled_qty)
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
            "source_receipt": fill.get("source_receipt"),
            "origin": order_origin,
            "unsettled_shares": shares if order["side"] == "BUY" else 0,
            **{field: fill.get(field) for field in FILL_EVIDENCE_FIELDS},
        }
    )
    ledger["revision"] = int(ledger.get("revision", 0)) + 1
    return {"status": "RECONCILED_FILL_APPLIED", "fill_id": fill_id}


def _parse_broker_timestamp(value: Any, label: str) -> tuple[str, Any]:  # noqa: C901
    """Parse only explicit broker timestamp shapes; reject malformed text."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return "date", date.fromisoformat(value)
        except ValueError as exc:
            raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label) from exc
    if re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})",
        value,
    ):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label) from exc
        if parsed.utcoffset() is None:
            raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label)
        return "datetime", parsed
    if re.fullmatch(r"\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}:\d{2}(?:\.\d{1,6})?", value):
        try:
            naive = datetime.strptime(value, "%d-%b-%Y %H:%M:%S")
        except ValueError:
            try:
                naive = datetime.strptime(value, "%d-%b-%Y %H:%M:%S.%f")
            except ValueError as exc:
                raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label) from exc
        return "datetime", naive.replace(tzinfo=IST)
    if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?", value):
        try:
            return "time", time.fromisoformat(value)
        except ValueError as exc:
            raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label) from exc
    raise ReadinessError("MANUAL_TRADE_TIMESTAMP_INVALID", label)


def _validate_broker_timestamp_not_future(
    parsed: tuple[str, Any],
    *,
    session_day: date,
    observed_at: datetime,
    code: str,
    label: str,
) -> None:
    kind, value = parsed
    if kind == "date":
        if value > observed_at.astimezone(IST).date():
            raise ReadinessError(code, label)
        return
    if kind == "time":
        stamp = datetime.combine(session_day, value, tzinfo=IST)
    else:
        stamp = value
    if stamp > observed_at + timedelta(seconds=1):
        raise ReadinessError(code, label)


def reconcile_manual_strategy_trade(  # noqa: C901
    ledger: dict[str, Any],
    *,
    trade: Mapping[str, Any],
    allocation: str,
    isin: str,
    net_cash_paise: int,
    source_receipt: str,
    snapshot: BrokerSnapshot,
    request_time: datetime,
    session: str | None = None,
) -> dict[str, Any]:
    """Reconcile an explicitly attributed real/manual strategy trade from read-only evidence."""
    trade_id = trade.get("trade_id")
    order_id = trade.get("order_id")
    symbol = trade.get("symbol")
    side = str(trade.get("side") or "").upper()
    shares = trade.get("quantity")
    price = trade.get("price_paise")
    exchange = str(trade.get("exchange") or "").upper()
    if (
        not isinstance(trade_id, str)
        or not trade_id.strip()
        or not isinstance(order_id, str)
        or not order_id.strip()
        or not isinstance(symbol, str)
        or not symbol
        or side not in {"BUY", "SELL"}
        or type(shares) is not int
        or shares <= 0
        or type(price) is not int
        or price <= 0
        or exchange != "NSE"
        or allocation not in PHASE_KEYS
        or not valid_isin(isin)
        or not isinstance(source_receipt, str)
        or not source_receipt.strip()
    ):
        raise ReadinessError("MANUAL_TRADE_EVIDENCE_INVALID")
    external_trade_ids = {
        event["trade_id"]
        for event in ledger.get("external_events", [])
        if isinstance(event, Mapping)
        and isinstance(event.get("trade_id"), str)
        and event.get("trade_id").strip()
    }
    if trade_id in external_trade_ids:
        raise ReadinessError("TRADE_OWNERSHIP_CONFLICT")
    reported = trade.get("reported_at")
    reported_day: date | None = None
    if reported is not None:
        reported_kind, reported_value = _parse_broker_timestamp(
            reported, "trade reported_at"
        )
        if reported_kind == "date":
            reported_day = reported_value
        elif reported_kind == "datetime":
            reported_day = reported_value.astimezone(IST).date()
    if session is None:
        if reported_day is None:
            raise ReadinessError("MANUAL_TRADE_SESSION_MISSING")
        session = reported_day.isoformat()
        session_day = reported_day
    else:
        session_day = _date_parse(session, "manual trade session")
        if reported_day is not None and reported_day != session_day:
            raise ReadinessError("MANUAL_TRADE_SESSION_MISMATCH")
    if snapshot.account_id != ledger["account_id"]:
        raise ReadinessError("MANUAL_TRADE_ACCOUNT_MISMATCH", snapshot.account_id)
    if any(
        returned != snapshot.account_id for returned in snapshot.returned_account_ids
    ):
        raise ReadinessError("MANUAL_TRADE_ACCOUNT_MISMATCH", snapshot.account_id)
    verified_snapshot = verify_snapshot(snapshot, ledger["account_id"])
    if verified_snapshot["status"] != "VERIFIED":
        raise ReadinessError(
            "MANUAL_TRADE_SNAPSHOT_INVALID",
            ",".join(verified_snapshot["blockers"][:3]),
        )
    try:
        observed_at = _now_aware(snapshot.observed_at, "snapshot observed_at")
    except ReadinessError as exc:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_INVALID", "observed_at") from exc
    if snapshot.trades.status != "OK" or not snapshot.trades.pagination_complete:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_INVALID", "trades_status")
    if snapshot.trades.limitation or snapshot.trades.limitations:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_INVALID", "trades_limitations")
    now = _now_aware(request_time, "request_time")
    if observed_at > now + timedelta(seconds=1):
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_INVALID", "observed_future")
    if observed_at.astimezone(IST).date() != now.astimezone(IST).date():
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_INVALID", "observed_stale")
    if observed_at.astimezone(IST).date() < session_day:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_INVALID", "observed_before_trade")
    matches = [
        row
        for row in snapshot.trades.rows
        if str(row.get("trade_id")) == trade_id
        and str(row.get("order_id")) == order_id
        and str(row.get("symbol")) == symbol
        and str(row.get("side") or "").upper() == side
        and row.get("quantity") == shares
        and row.get("price_paise") == price
        and str(row.get("exchange") or "").upper() == "NSE"
    ]
    if len(matches) != 1:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", trade_id)
    trade_evidence = matches[0]
    snapshot_reported = trade_evidence.get("reported_at")
    if not isinstance(snapshot_reported, str) or not snapshot_reported.strip():
        raise ReadinessError("MANUAL_TRADE_TIMESTAMP_MISSING", trade_id)
    snapshot_reported_parsed = _parse_broker_timestamp(
        snapshot_reported, "trade reported_at"
    )
    if reported is not None and reported != snapshot_reported:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", "reported_at")
    snapshot_kind, snapshot_value = snapshot_reported_parsed
    snapshot_day = (
        snapshot_value
        if snapshot_kind == "date"
        else snapshot_value.astimezone(IST).date()
        if snapshot_kind == "datetime"
        else None
    )
    if snapshot_day is not None and snapshot_day != session_day:
        raise ReadinessError("MANUAL_TRADE_SESSION_MISMATCH")
    _validate_broker_timestamp_not_future(
        snapshot_reported_parsed,
        session_day=session_day,
        observed_at=observed_at,
        code="MANUAL_TRADE_SNAPSHOT_MISMATCH",
        label="reported_at_future",
    )
    matching_orders = [
        row
        for row in snapshot.orders.rows
        if (
            str(row.get("order_id")) == order_id
            or str(row.get("trade_order_id") or "") == order_id
        )
        and str(row.get("symbol")) == symbol
        and str(row.get("side") or "").upper() == side
        and str(row.get("exchange") or "").upper() == "NSE"
    ]
    if len(matching_orders) != 1:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", order_id)
    order_evidence = matching_orders[0]
    order_reported = order_evidence.get("reported_at")
    if not isinstance(order_reported, str) or not order_reported.strip():
        raise ReadinessError("MANUAL_TRADE_ORDER_TIMESTAMP_MISSING", order_id)
    order_reported_parsed = _parse_broker_timestamp(order_reported, "order reported_at")
    _validate_broker_timestamp_not_future(
        order_reported_parsed,
        session_day=session_day,
        observed_at=observed_at,
        code="MANUAL_TRADE_SNAPSHOT_MISMATCH",
        label="order_reported_at_future",
    )
    for field in ("symbol_token", "product_type"):
        trade_value = trade_evidence.get(field)
        order_value = order_evidence.get(field)
        if (
            not isinstance(trade_value, str)
            or not trade_value.strip()
            or not isinstance(order_value, str)
            or not order_value.strip()
        ):
            raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", f"{field}_missing")
        if trade_value != order_value:
            raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", field)
        if (
            field in trade
            and trade.get(field) is not None
            and str(trade[field]) != str(trade_value)
        ):
            raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", field)
    if "isin" in trade and trade.get("isin") != isin:
        raise ReadinessError("MANUAL_TRADE_EVIDENCE_INVALID", "isin")
    holding_isins = {
        row.get("isin")
        for row in snapshot.holdings.rows
        if str(row.get("symbol")) == symbol
    }
    if holding_isins and (len(holding_isins) != 1 or isin not in holding_isins):
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", "isin")
    order_status = str(order_evidence.get("status") or "").upper()
    if order_status not in TERMINAL_ORDER_STATES:
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", "order_not_terminal")
    if (
        int(order_evidence.get("quantity", 0)) < shares
        or int(order_evidence.get("filled_quantity", 0)) < shares
    ):
        raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", "order_quantity")
    net_cash = _int_paise(net_cash_paise, "manual trade net cash", minimum=1)
    gross = price * shares
    if side == "BUY" and net_cash < gross:
        raise ReadinessError("MANUAL_TRADE_NET_CASH_INVALID")
    if side == "SELL" and net_cash > gross:
        raise ReadinessError("MANUAL_TRADE_NET_CASH_INVALID")
    fill = {
        "fill_id": trade_id,
        "order_id": order_id,
        "allocation": allocation,
        "symbol": symbol,
        "isin": isin,
        "side": side,
        "shares": shares,
        "price_paise": price,
        "net_cash_paise": net_cash,
        "session": session,
        "reconciled": True,
        "source_receipt": source_receipt,
        "exchange": "NSE",
        "reported_at": snapshot_reported,
        "order_reported_at": order_evidence.get("reported_at"),
        "exchange_order_id": order_evidence.get("exchange_order_id"),
        "symbol_token": trade_evidence.get("symbol_token")
        or order_evidence.get("symbol_token"),
        "product_type": trade_evidence.get("product_type")
        or order_evidence.get("product_type"),
        "trade_value_paise": trade_evidence.get("trade_value_paise"),
    }
    digest = canonical_digest(fill)
    existing_processed = ledger.get("processed_fills", {}).get(trade_id)
    if existing_processed is not None:
        if existing_processed.get("digest") != digest:
            raise ReadinessError("DUPLICATE_FILL_CONFLICT", trade_id)
        return {"status": "DUPLICATE_FILL_IGNORED", "fill_id": trade_id}
    candidate = copy.deepcopy(ledger)
    existing_order = next(
        (row for row in candidate.get("orders", []) if row.get("order_id") == order_id),
        None,
    )
    if existing_order is None:
        order_quantity = max(shares, int(order_evidence.get("quantity", 0)))
        if side == "BUY":
            snapshot_limit = order_evidence.get("price_paise")
            if type(snapshot_limit) is not int or snapshot_limit <= 0:
                raise ReadinessError("MANUAL_TRADE_SNAPSHOT_MISMATCH", "order_price")
            order_limit: int | None = snapshot_limit
        else:
            order_limit = None
        submit_simulated_order(
            candidate,
            order_id=order_id,
            allocation=allocation,
            symbol=symbol,
            isin=isin,
            side=side,
            quantity=order_quantity,
            limit_price_paise=order_limit,
            session=session,
            origin="manual_strategy_trade",
            source_receipt=source_receipt,
        )
    else:
        if existing_order.get("origin") != "manual_strategy_trade":
            raise ReadinessError("MANUAL_TRADE_ORDER_ORIGIN_MISMATCH", order_id)
        if (
            existing_order.get("allocation") != allocation
            or existing_order.get("symbol") != symbol
            or existing_order.get("isin") != isin
            or existing_order.get("side") != side
        ):
            raise ReadinessError("MANUAL_TRADE_ORDER_MISMATCH", order_id)
    result = reconcile_fill(candidate, fill)
    ledger.clear()
    ledger.update(candidate)
    return result


def settle_strategy_purchase(
    ledger: dict[str, Any],
    *,
    allocation: str,
    symbol: str,
    shares: int,
    settlement_reference: str,
    settled_at: datetime,
) -> dict[str, Any]:
    """Mark previously bought strategy shares settled from fresh delivery evidence."""
    if (
        allocation not in PHASE_KEYS
        or not isinstance(symbol, str)
        or not symbol
        or type(shares) is not int
        or shares <= 0
        or not isinstance(settlement_reference, str)
        or not settlement_reference.strip()
    ):
        raise ReadinessError("INVALID_PURCHASE_SETTLEMENT")
    stamp = _now_aware(settled_at, "settled_at")
    candidate = copy.deepcopy(ledger)
    processed = candidate.setdefault("processed_purchase_settlements", {})
    payload = {
        "allocation": allocation,
        "symbol": symbol,
        "shares": shares,
        "settlement_reference": settlement_reference,
        "settled_at": stamp.isoformat(),
    }
    digest = canonical_digest(payload)
    if settlement_reference in processed:
        if processed[settlement_reference].get("digest") != digest:
            raise ReadinessError("PURCHASE_SETTLEMENT_CONFLICT", settlement_reference)
        return {
            "status": "DUPLICATE_PURCHASE_SETTLEMENT_IGNORED",
            "settlement_reference": settlement_reference,
        }
    lots = [
        lot
        for lot in candidate["strategy_lots"]
        if lot.get("allocation") == allocation
        and lot.get("symbol") == symbol
        and int(lot.get("unsettled_shares", 0)) > 0
    ]
    lots.sort(
        key=lambda row: (str(row.get("opened_session", "")), str(row.get("lot_id", "")))
    )
    remaining = shares
    for lot in lots:
        opened = str(lot.get("opened_session", ""))
        if stamp.astimezone(IST).date() <= _date_parse(opened, "lot opened_session"):
            raise ReadinessError("PURCHASE_SETTLEMENT_BEFORE_T1", settlement_reference)
        take = min(remaining, int(lot.get("unsettled_shares", 0)))
        lot["unsettled_shares"] = int(lot.get("unsettled_shares", 0)) - take
        remaining -= take
        if remaining == 0:
            break
    if remaining:
        raise ReadinessError(
            "PURCHASE_SETTLEMENT_EXCEEDS_UNSETTLED", settlement_reference
        )
    processed[settlement_reference] = {
        "digest": digest,
        "shares": shares,
        "settled_at": stamp.isoformat(),
    }
    candidate.setdefault("purchase_settlement_events", []).append(payload)
    candidate["revision"] = int(candidate.get("revision", 0)) + 1
    ledger.clear()
    ledger.update(candidate)
    return {
        "status": "PURCHASE_SETTLEMENT_APPLIED",
        "settlement_reference": settlement_reference,
    }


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
            sale_day = _date_parse(str(item.get("session")), "sale session")
            if stamp.astimezone(IST).date() <= sale_day:
                raise ReadinessError("SETTLEMENT_BEFORE_T1", fill_id)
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


def _external_event_id(activity: Mapping[str, Any]) -> str:
    event_id = activity.get("event_id")
    if not isinstance(event_id, str) or not event_id.strip():
        raise ReadinessError("EXTERNAL_EVENT_ID_MISSING")
    return event_id


def _validate_external_activity_fields(
    activity: Mapping[str, Any],
) -> tuple[str, str, str, int, str]:
    if activity.get("managed_by") != "EXTERNAL":
        raise ReadinessError("EXTERNAL_ACTIVITY_REQUIRES_EXTERNAL_OWNER")
    side = str(activity.get("side", "")).upper()
    symbol = activity.get("symbol")
    isin = activity.get("isin")
    shares = activity.get("shares")
    source_receipt = activity.get("source_receipt")
    if side not in {"BUY", "SELL"} or not isinstance(symbol, str) or not symbol.strip():
        raise ReadinessError("INVALID_EXTERNAL_ACTIVITY")
    if not valid_isin(isin) or type(shares) is not int or shares <= 0:
        raise ReadinessError("INVALID_EXTERNAL_ACTIVITY")
    if not isinstance(source_receipt, str) or not source_receipt.strip():
        raise ReadinessError("INVALID_EXTERNAL_ACTIVITY")
    if "lot_id" in activity and activity["lot_id"] is not None:
        lot_id_value = activity["lot_id"]
        if not isinstance(lot_id_value, str) or not lot_id_value.strip():
            raise ReadinessError("INVALID_EXTERNAL_ACTIVITY")
    return side, symbol, str(isin), shares, source_receipt


def _apply_external_lot_delta(
    external_lots: Sequence[Mapping[str, Any]],
    activity: Mapping[str, Any],
) -> list[dict[str, Any]]:
    event_id = _external_event_id(activity)
    side, symbol, isin, shares, source_receipt = _validate_external_activity_fields(
        activity
    )
    copied = copy.deepcopy([dict(lot) for lot in external_lots])
    if side == "BUY":
        lot_id = (
            activity["lot_id"]
            if activity.get("lot_id") is not None
            else f"external:{event_id}"
        )
        if any(lot.get("lot_id") == lot_id for lot in copied):
            raise ReadinessError("EXTERNAL_LOT_ID_CONFLICT")
        copied.append(
            {
                "lot_id": lot_id,
                "symbol": symbol,
                "isin": isin,
                "shares": shares,
                "managed_by": "EXTERNAL",
                "origin": "reconciled_external_trade",
                "source_receipt": source_receipt,
            }
        )
        return copied
    matching_indices = [
        index
        for index, lot in enumerate(copied)
        if lot.get("symbol") == symbol and lot.get("isin") == isin
    ]
    held = sum(int(copied[index]["shares"]) for index in matching_indices)
    if held < shares:
        raise ReadinessError("EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS")
    remaining = shares
    for index in sorted(
        matching_indices, key=lambda idx: str(copied[idx].get("lot_id", ""))
    ):
        take = min(remaining, int(copied[index]["shares"]))
        copied[index]["shares"] = int(copied[index]["shares"]) - take
        remaining -= take
        if remaining == 0:
            break
    return [lot for lot in copied if int(lot.get("shares", 0)) > 0]


def apply_external_activity(
    ledger: dict[str, Any], activity: Mapping[str, Any]
) -> dict[str, Any]:
    """Acknowledge an externally managed manual trade without touching strategy lots."""
    event_id = _external_event_id(activity)
    candidate = copy.deepcopy(ledger)
    digest = canonical_digest(dict(activity))
    processed = candidate.setdefault("processed_external_events", {})
    if event_id in processed:
        if processed[event_id].get("digest") != digest:
            raise ReadinessError("DUPLICATE_EXTERNAL_EVENT_CONFLICT")
        return {"status": "DUPLICATE_EXTERNAL_EVENT_IGNORED", "event_id": event_id}
    side = str(activity.get("side", "")).upper()
    new_external = _apply_external_lot_delta(
        candidate.get("external_holdings", []), activity
    )
    if side == "BUY":
        lot_id = (
            activity["lot_id"]
            if activity.get("lot_id") is not None
            else f"external:{event_id}"
        )
        if any(
            isinstance(lot, Mapping) and lot.get("lot_id") == lot_id
            for lot in candidate.get("strategy_lots", [])
        ):
            raise ReadinessError("EXTERNAL_LOT_ID_CONFLICT")
    candidate["external_holdings"] = new_external
    candidate.setdefault("external_events", []).append(dict(activity))
    processed[event_id] = {
        "digest": digest,
        "side": side,
        "shares": activity.get("shares"),
    }
    candidate["revision"] = int(candidate.get("revision", 0)) + 1
    ledger.clear()
    ledger.update(candidate)
    return {"status": "EXTERNAL_ACTIVITY_APPLIED", "event_id": event_id}


def _external_trade_request(
    ledger: Mapping[str, Any],
    trade_id: Any,
    source_receipt: Any,
    request_time: datetime,
) -> datetime:
    if ledger.get("account_mode", "SHARED") == "DEDICATED":
        raise ReadinessError("EXTERNAL_TRADE_ON_DEDICATED_ACCOUNT")
    if (
        not isinstance(trade_id, str)
        or not trade_id.strip()
        or trade_id != trade_id.strip()
        or not isinstance(source_receipt, str)
        or not source_receipt.strip()
    ):
        raise ReadinessError("EXTERNAL_TRADE_EVIDENCE_INVALID")
    return _now_aware(request_time, "request_time")


def _external_trade_rows_are_mappings(section: SectionRead) -> bool:
    return all(isinstance(row, Mapping) for row in section.rows)


def _external_trade_sections_valid(snapshot: BrokerSnapshot) -> bool:
    trades = snapshot.trades
    orders = snapshot.orders
    if trades.status != "OK" or not trades.pagination_complete:
        return False
    if trades.limitation or trades.limitations:
        return False
    if orders.status != "OK" or not orders.pagination_complete:
        return False
    if orders.limitation or orders.limitations:
        return False
    return (
        _external_trade_rows_are_mappings(trades)
        and _external_trade_rows_are_mappings(orders)
        and _external_trade_rows_are_mappings(snapshot.holdings)
    )


def _external_trade_snapshot_scope(
    ledger: Mapping[str, Any],
    snapshot: BrokerSnapshot,
    now: datetime,
) -> datetime:
    if snapshot.account_id != ledger.get("account_id") or any(
        returned != snapshot.account_id for returned in snapshot.returned_account_ids
    ):
        raise ReadinessError("EXTERNAL_TRADE_ACCOUNT_MISMATCH")
    if not _external_trade_sections_valid(snapshot):
        raise ReadinessError("EXTERNAL_TRADE_SNAPSHOT_INVALID")
    try:
        observed_at = _now_aware(snapshot.observed_at, "observed_at")
    except ReadinessError as exc:
        raise ReadinessError("EXTERNAL_TRADE_SNAPSHOT_INVALID") from exc
    if (
        observed_at > now + timedelta(seconds=1)
        or observed_at.astimezone(IST).date() != now.astimezone(IST).date()
    ):
        raise ReadinessError("EXTERNAL_TRADE_SNAPSHOT_INVALID")
    return observed_at


def _external_trade_evidence(
    snapshot: BrokerSnapshot, trade_id: str
) -> tuple[Mapping[str, Any], str, str, int, int, str]:
    matches = [
        row for row in snapshot.trades.rows if str(row.get("trade_id")) == trade_id
    ]
    if len(matches) != 1:
        raise ReadinessError("EXTERNAL_TRADE_SNAPSHOT_MISMATCH")
    row = matches[0]
    symbol = row.get("symbol")
    side = str(row.get("side") or "").upper()
    shares = row.get("quantity")
    price = row.get("price_paise")
    order_id = row.get("order_id")
    if (
        not isinstance(symbol, str)
        or not symbol.strip()
        or side not in {"BUY", "SELL"}
        or type(shares) is not int
        or shares <= 0
        or type(price) is not int
        or price <= 0
        or row.get("exchange") != "NSE"
        or not isinstance(order_id, str)
        or not order_id.strip()
    ):
        raise ReadinessError("EXTERNAL_TRADE_EVIDENCE_INVALID")
    return row, symbol, side, shares, price, order_id


def _external_trade_session(
    trade_evidence: Mapping[str, Any],
    session: str | None,
    observed_at: datetime,
) -> tuple[str, date]:
    reported = trade_evidence.get("reported_at")
    if not isinstance(reported, str) or not reported.strip():
        raise ReadinessError("EXTERNAL_TRADE_TIMESTAMP_MISSING")
    kind, value = _parse_broker_timestamp(reported, "trade reported_at")
    if kind == "date":
        trade_day = value
    elif kind == "datetime":
        trade_day = value.astimezone(IST).date()
    else:
        raise ReadinessError("EXTERNAL_TRADE_TIMESTAMP_MISSING")
    if session is None:
        session_str = trade_day.isoformat()
        session_day = trade_day
    else:
        session_day = _date_parse(session, "session")
        if session_day != trade_day:
            raise ReadinessError("EXTERNAL_TRADE_SESSION_MISMATCH")
        session_str = session
    _validate_broker_timestamp_not_future(
        (kind, value),
        session_day=session_day,
        observed_at=observed_at,
        code="EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
        label="reported_at_future",
    )
    return session_str, session_day


def _external_trade_order_evidence(
    snapshot: BrokerSnapshot,
    *,
    order_id: str,
    symbol: str,
    side: str,
    observed_at: datetime,
    session_day: date,
) -> Mapping[str, Any]:
    matching_orders = [
        row
        for row in snapshot.orders.rows
        if (
            str(row.get("order_id")) == order_id
            or str(row.get("trade_order_id") or "") == order_id
        )
        and str(row.get("symbol")) == symbol
        and str(row.get("side") or "").upper() == side
        and str(row.get("exchange") or "").upper() == "NSE"
    ]
    if len(matching_orders) != 1:
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH")
    order_evidence = matching_orders[0]
    order_reported = order_evidence.get("reported_at")
    if not isinstance(order_reported, str) or not order_reported.strip():
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH")
    try:
        order_parsed = _parse_broker_timestamp(order_reported, "order reported_at")
    except ReadinessError as exc:
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH") from exc
    order_kind, order_value = order_parsed
    if order_kind not in {"datetime", "date"}:
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH")
    order_day = (
        order_value if order_kind == "date" else order_value.astimezone(IST).date()
    )
    if order_day > session_day:
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH")
    _validate_broker_timestamp_not_future(
        order_parsed,
        session_day=session_day,
        observed_at=observed_at,
        code="EXTERNAL_TRADE_ORDER_MISMATCH",
        label="order_reported_at_future",
    )
    return order_evidence


def _external_trade_identity_tokens(
    trade_evidence: Mapping[str, Any], order_evidence: Mapping[str, Any]
) -> None:
    for field in ("symbol_token", "product_type"):
        trade_value = trade_evidence.get(field)
        order_value = order_evidence.get(field)
        if (
            not isinstance(trade_value, str)
            or not trade_value.strip()
            or not isinstance(order_value, str)
            or not order_value.strip()
            or trade_value != order_value
        ):
            raise ReadinessError("EXTERNAL_TRADE_SNAPSHOT_MISMATCH")


def _external_trade_prior_shares(
    ledger: Mapping[str, Any], related_order_ids: set[str], trade_id: str
) -> int:
    prior = 0
    processed_fills = ledger.get("processed_fills", {})
    if isinstance(processed_fills, Mapping):
        for processed in processed_fills.values():
            if not isinstance(processed, Mapping):
                continue
            fill = processed.get("fill")
            if (
                isinstance(fill, Mapping)
                and str(fill.get("order_id")) in related_order_ids
            ):
                prior += int(fill.get("shares", 0))
    external_events = ledger.get("external_events", [])
    if isinstance(external_events, (list, tuple)):
        for event in external_events:
            if (
                isinstance(event, Mapping)
                and str(event.get("order_id") or "") in related_order_ids
                and event.get("trade_id") != trade_id
            ):
                prior += int(event.get("shares", 0))
    return prior


def _external_trade_order_quantity_check(
    ledger: Mapping[str, Any],
    order_evidence: Mapping[str, Any],
    *,
    order_id: str,
    trade_id: str,
    shares: int,
) -> None:
    if str(order_evidence.get("status") or "").upper() not in TERMINAL_ORDER_STATES:
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH")
    related_order_ids = {
        str(order_id),
        str(order_evidence.get("order_id") or ""),
        str(order_evidence.get("trade_order_id") or ""),
    } - {""}
    prior = _external_trade_prior_shares(ledger, related_order_ids, trade_id)
    quantity = order_evidence.get("quantity")
    filled_quantity = order_evidence.get("filled_quantity")
    if (
        type(quantity) is not int
        or type(filled_quantity) is not int
        or quantity < 0
        or filled_quantity < 0
    ):
        raise ReadinessError("EXTERNAL_TRADE_ORDER_MISMATCH")
    if prior + shares > quantity or prior + shares > filled_quantity:
        raise ReadinessError("EXTERNAL_TRADE_EXCEEDS_ORDER")


def _external_trade_isin(
    snapshot: BrokerSnapshot, symbol: str, isin: str | None
) -> str:
    holding_isins = {
        row.get("isin")
        for row in snapshot.holdings.rows
        if str(row.get("symbol")) == symbol and row.get("isin")
    }
    if isin is None:
        if len(holding_isins) != 1:
            raise ReadinessError("EXTERNAL_TRADE_ISIN_REQUIRED")
        return str(next(iter(holding_isins)))
    if not valid_isin(isin):
        raise ReadinessError("EXTERNAL_TRADE_EVIDENCE_INVALID")
    if holding_isins and (len(holding_isins) != 1 or isin not in holding_isins):
        raise ReadinessError("EXTERNAL_TRADE_SNAPSHOT_MISMATCH")
    return isin


def _external_trade_record(
    *,
    trade_id: str,
    order_id: str,
    side: str,
    symbol: str,
    isin: str,
    shares: int,
    session: str,
    price_paise: int,
    source_receipt: str,
    trade_evidence: Mapping[str, Any],
    order_evidence: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "event_id": f"external:{trade_id}",
        "lot_id": f"external:{trade_id}",
        "trade_id": trade_id,
        "order_id": order_id,
        "managed_by": "EXTERNAL",
        "side": side,
        "symbol": symbol,
        "isin": isin,
        "shares": shares,
        "session": session,
        "price_paise": price_paise,
        "source_receipt": source_receipt.strip(),
        "reported_at": trade_evidence.get("reported_at"),
        "order_reported_at": order_evidence.get("reported_at"),
        "symbol_token": trade_evidence.get("symbol_token")
        or order_evidence.get("symbol_token"),
        "product_type": trade_evidence.get("product_type")
        or order_evidence.get("product_type"),
        "origin_kind": "BROKER_TRADE_SNAPSHOT",
    }


def _existing_external_trade_result(
    ledger: Mapping[str, Any], record: Mapping[str, Any]
) -> dict[str, Any] | None:
    events = ledger.get("external_events", [])
    if not isinstance(events, (list, tuple)):
        events = []
    trade_id = record["trade_id"]
    matching_trade = [
        event
        for event in events
        if isinstance(event, Mapping) and event.get("trade_id") == trade_id
    ]
    if not matching_trade:
        return None
    processed_events = ledger.get("processed_external_events", {})
    processed = (
        processed_events.get(record["event_id"])
        if isinstance(processed_events, Mapping)
        else None
    )
    record_digest = canonical_digest(dict(record))
    event_matches = any(
        event.get("event_id") == record["event_id"]
        and canonical_digest(dict(event)) == record_digest
        for event in matching_trade
    )
    if (
        isinstance(processed, Mapping)
        and processed.get("digest") == record_digest
        and event_matches
    ):
        return {
            "status": "DUPLICATE_EXTERNAL_EVENT_IGNORED",
            "event_id": record["event_id"],
        }
    raise ReadinessError("DUPLICATE_EXTERNAL_EVENT_CONFLICT")


def _commit_external_trade_record(
    ledger: dict[str, Any], record: Mapping[str, Any]
) -> dict[str, Any]:
    candidate = copy.deepcopy(ledger)
    new_external = _apply_external_lot_delta(
        candidate.get("external_holdings", []), record
    )
    if any(
        isinstance(lot, Mapping) and lot.get("lot_id") == record["lot_id"]
        for lot in candidate.get("strategy_lots", [])
    ):
        raise ReadinessError("EXTERNAL_LOT_ID_CONFLICT")
    candidate["external_holdings"] = new_external
    candidate.setdefault("external_events", []).append(copy.deepcopy(dict(record)))
    processed = candidate.setdefault("processed_external_events", {})
    processed[record["event_id"]] = {
        "digest": canonical_digest(dict(record)),
        "side": record["side"],
        "shares": record["shares"],
    }
    candidate["revision"] = int(candidate.get("revision", 0)) + 1
    _ledger_validate(candidate)
    if replay_ledger(candidate).get("status") != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH")
    ledger.clear()
    ledger.update(candidate)
    return {
        "status": "EXTERNAL_ACTIVITY_APPLIED",
        "event_id": record["event_id"],
        "trade_id": record["trade_id"],
    }


def reconcile_external_manual_trade(
    ledger: dict[str, Any],
    *,
    trade_id: str,
    source_receipt: str,
    snapshot: BrokerSnapshot,
    request_time: datetime,
    isin: str | None = None,
    session: str | None = None,
) -> dict[str, Any]:
    """Reconcile a broker-evidenced manual trade into external lots only."""
    now = _external_trade_request(ledger, trade_id, source_receipt, request_time)
    observed_at = _external_trade_snapshot_scope(ledger, snapshot, now)
    if trade_id in _strategy_trade_ids(ledger):
        raise ReadinessError("TRADE_OWNERSHIP_CONFLICT")
    (
        trade_evidence,
        symbol,
        side,
        shares,
        price_paise,
        order_id,
    ) = _external_trade_evidence(snapshot, trade_id)
    session_str, session_day = _external_trade_session(
        trade_evidence, session, observed_at
    )
    order_evidence = _external_trade_order_evidence(
        snapshot,
        order_id=order_id,
        symbol=symbol,
        side=side,
        observed_at=observed_at,
        session_day=session_day,
    )
    _external_trade_identity_tokens(trade_evidence, order_evidence)
    _external_trade_order_quantity_check(
        ledger,
        order_evidence,
        order_id=order_id,
        trade_id=trade_id,
        shares=shares,
    )
    resolved_isin = _external_trade_isin(snapshot, symbol, isin)
    record = _external_trade_record(
        trade_id=trade_id,
        order_id=order_id,
        side=side,
        symbol=symbol,
        isin=resolved_isin,
        shares=shares,
        session=session_str,
        price_paise=price_paise,
        source_receipt=source_receipt,
        trade_evidence=trade_evidence,
        order_evidence=order_evidence,
    )
    duplicate = _existing_external_trade_result(ledger, record)
    if duplicate is not None:
        return duplicate
    return _commit_external_trade_record(ledger, record)


def _lot_ids(lots: Sequence[Any]) -> list[str]:
    result: list[str] = []
    for lot in lots:
        if not isinstance(lot, Mapping):
            continue
        lot_id = lot.get("lot_id")
        if isinstance(lot_id, str) and lot_id:
            result.append(lot_id)
    return result


def _lot_ids_conflict(
    strategy_lots: Sequence[Any], external_lots: Sequence[Any]
) -> bool:
    strategy_ids = _lot_ids(strategy_lots)
    external_ids = _lot_ids(external_lots)
    if len(strategy_ids) != len(set(strategy_ids)):
        return True
    if len(external_ids) != len(set(external_ids)):
        return True
    return bool(set(strategy_ids) & set(external_ids))


def replay_ledger(ledger: Mapping[str, Any]) -> dict[str, Any]:  # noqa: C901
    """Reconstruct opening state and all events; detect tampering/inconsistency."""
    differences: list[str] = []
    proposal = ledger.get("confirmed_proposal")
    if not isinstance(proposal, Mapping):
        return {
            "status": "REPLAY_MISMATCH",
            "differences": ["confirmed_proposal_missing"],
            "events": 0,
        }
    try:
        _validate_confirmed_proposal(proposal)
    except ReadinessError:
        differences.append("confirmed_proposal_invalid")
    if proposal.get("proposal_digest") != _proposal_digest(proposal):
        differences.append("confirmed_proposal_digest")
    proposal_mode = proposal.get("account_mode", "SHARED")
    if (
        not isinstance(proposal_mode, str)
        or proposal_mode not in {"SHARED", "DEDICATED"}
        or ledger.get("account_mode", "SHARED") != proposal_mode
    ):
        differences.append("account_mode")
    if ledger.get("transition_from") != proposal.get("transition_from"):
        differences.append("transition_from")
    if ledger.get("pending_external_markers") != proposal.get("ambiguous_holdings", []):
        differences.append("pending_external_markers")
    confirmation = ledger.get("confirmation")
    if not isinstance(confirmation, Mapping) or confirmation.get(
        "proposal_digest"
    ) != proposal.get("proposal_digest"):
        differences.append("confirmation_proposal_digest")
    if isinstance(confirmation, Mapping):
        for field, proposal_field in (("snapshot_digest", "snapshot_digest"),):
            if confirmation.get(field) != proposal.get(proposal_field):
                differences.append(f"confirmation_{field}")
    for ledger_field, proposal_field in (
        ("policy_version", "policy_version"),
        ("account_id", "account_id"),
        ("opening_session", "opening_session"),
    ):
        if ledger.get(ledger_field) != proposal.get(proposal_field):
            differences.append(ledger_field)
    if ledger.get("source_receipts") != proposal.get("source_receipts"):
        differences.append("source_receipts")
    gtt_acc = _reconstruct_external_gtts(proposal, ledger, differences)
    opening_cash = proposal.get("opening_cash_paise")
    if type(opening_cash) is not int or opening_cash <= 0:
        return {
            "status": "REPLAY_MISMATCH",
            "differences": differences + ["opening_cash"],
            "events": 0,
        }
    expected_allocations = split_opening_cash(opening_cash)
    if dict(proposal.get("allocations_paise") or {}) != expected_allocations:
        differences.append("proposal_allocations")
    allocations = {
        key: {
            "cash_paise": int(expected_allocations[key]),
            "unsettled_cash_paise": 0,
            "reservations_paise": 0,
            "pending_sales": [],
        }
        for key in PHASE_KEYS
    }
    opening_session = str(proposal.get("opening_session"))
    expected_lots = [
        {
            "lot_id": item["lot_id"],
            "symbol": item["symbol"],
            "isin": item["isin"],
            "allocation": str(item["allocation"]),
            "shares": int(item["shares"]),
            "origin": item.get("origin", "opening_statement"),
            "opened_session": opening_session,
            "managed_by": "STRATEGY",
            "unsettled_shares": 0,
        }
        for item in proposal.get("strategy_assignments", [])
    ]
    expected_external = [
        dict(item, managed_by="EXTERNAL")
        for item in proposal.get("external_holdings", [])
    ]
    if dict(ledger.get("opening_allocations_paise") or {}) != expected_allocations:
        differences.append("opening_allocations")
    if ledger.get("opening_strategy_lots") != expected_lots:
        differences.append("opening_strategy_lots")
    if ledger.get("opening_external_holdings") != expected_external:
        differences.append("opening_external_holdings")
    lots = copy.deepcopy(expected_lots)
    external = copy.deepcopy(expected_external)
    orders_list = ledger.get("orders")
    if not isinstance(orders_list, list):
        return {
            "status": "REPLAY_MISMATCH",
            "differences": differences + ["orders"],
            "events": 0,
        }
    orders: dict[str, dict[str, Any]] = {}
    for order in orders_list:
        if not isinstance(order, Mapping):
            differences.append("order_invalid")
            continue
        order_id = order.get("order_id")
        if not isinstance(order_id, str) or not order_id or order_id in orders:
            differences.append("order_id_invalid")
            continue
        if (
            order.get("allocation") not in PHASE_KEYS
            or order.get("side") not in {"BUY", "SELL"}
            or type(order.get("quantity")) is not int
            or order["quantity"] <= 0
            or order.get("status")
            not in {
                "ACKNOWLEDGED",
                "REJECTED",
                "CANCELLED",
                "EXPIRED",
                "UNKNOWN",
                "PARTIALLY_FILLED",
                "FILLED",
            }
            or not valid_isin(order.get("isin"))
            or not isinstance(order.get("symbol"), str)
        ):
            differences.append(f"order_fields:{order_id}")
            continue
        orders[order_id] = dict(order)
    # Settled cash changes.
    cash_events = ledger.get("cash_change_events")
    processed_cash = ledger.get("processed_cash_changes")
    if not isinstance(cash_events, list) or not isinstance(processed_cash, Mapping):
        differences.append("cash_change_log_invalid")
        cash_events = []
        processed_cash = {}
    cash_ids: set[str] = set()
    last_cash_time = _iso_parse(
        str((confirmation or {}).get("confirmed_at")), "confirmation"
    )
    for event in cash_events:
        if not isinstance(event, Mapping):
            differences.append("cash_change_event_invalid")
            continue
        reference = event.get("reference")
        if (
            not isinstance(reference, str)
            or reference in cash_ids
            or reference not in processed_cash
        ):
            differences.append(f"cash_change_reference:{reference}")
            continue
        cash_ids.add(reference)
        try:
            settled_at = _iso_parse(str(event.get("settled_at")), "settled_at")
        except ReadinessError:
            differences.append(f"cash_change_time:{reference}")
            continue
        if settled_at <= last_cash_time:
            differences.append(f"cash_change_order:{reference}")
        last_cash_time = max(last_cash_time, settled_at)
        event_allocations = event.get("allocations_paise")
        if (
            not isinstance(event_allocations, Mapping)
            or set(event_allocations) != set(PHASE_KEYS)
            or any(
                type(value) is not int or value < 0
                for value in event_allocations.values()
            )
        ):
            differences.append(f"cash_change_allocations:{reference}")
            continue
        amount = sum(event_allocations.values())
        kind = event.get("kind")
        if kind not in {"SETTLED_DEPOSIT", "SETTLED_WITHDRAWAL"}:
            differences.append(f"cash_change_kind:{reference}")
            continue
        payload = {
            "account_id": proposal.get("account_id"),
            "reference": reference,
            "settled_at": event.get("settled_at"),
            "kind": kind,
            "amount_paise": amount,
            "allocations_paise": dict(event_allocations),
            "balance_after_paise": event.get("balance_after_paise"),
        }
        processed = processed_cash.get(reference)
        if (
            not isinstance(processed, Mapping)
            or processed.get("digest") != canonical_digest(payload)
            or processed.get("kind") != kind
            or processed.get("amount_paise") != amount
            or processed.get("settled_at") != event.get("settled_at")
        ):
            differences.append(f"cash_change_digest:{reference}")
        sign = 1 if kind == "SETTLED_DEPOSIT" else -1
        for key in PHASE_KEYS:
            allocations[key]["cash_paise"] += sign * int(event_allocations[key])
        if sum(allocations[key]["cash_paise"] for key in PHASE_KEYS) != event.get(
            "balance_after_paise"
        ):
            differences.append(f"cash_change_balance:{reference}")
    if set(processed_cash) != cash_ids:
        differences.append("processed_cash_changes_keys")
    # External activity events.
    external_events = ledger.get("external_events")
    processed_external = ledger.get("processed_external_events")
    if not isinstance(external_events, list) or not isinstance(
        processed_external, Mapping
    ):
        differences.append("external_event_log_invalid")
        external_events = []
        processed_external = {}
    external_ids: set[str] = set()
    external_trade_ids: set[str] = set()
    for activity in external_events:
        if not isinstance(activity, Mapping):
            differences.append("external_event_invalid")
            continue
        raw_trade_id = activity.get("trade_id")
        if isinstance(raw_trade_id, str) and raw_trade_id.strip():
            if raw_trade_id in external_trade_ids:
                differences.append("external_trade_duplicate")
            external_trade_ids.add(raw_trade_id)
        event_id = activity.get("event_id")
        if (
            not isinstance(event_id, str)
            or event_id in external_ids
            or event_id not in processed_external
        ):
            differences.append(f"external_event_id:{event_id}")
            continue
        external_ids.add(event_id)
        processed = processed_external[event_id]
        if (
            not isinstance(processed, Mapping)
            or processed.get("digest") != canonical_digest(dict(activity))
            or processed.get("side") != activity.get("side")
            or processed.get("shares") != activity.get("shares")
        ):
            differences.append(f"external_event_digest:{event_id}")
        try:
            external = _apply_external_lot_delta(external, activity)
        except ReadinessError:
            differences.append(f"external_event_fields:{event_id}")
            continue
    if set(processed_external) != external_ids:
        differences.append("processed_external_events_keys")
    # Reconciled fills, purchase settlements and order state in chronological order.
    fill_events = ledger.get("fill_events")
    processed_fills = ledger.get("processed_fills")
    if not isinstance(fill_events, list) or not isinstance(processed_fills, Mapping):
        differences.append("fill_log_invalid")
        fill_events = []
        processed_fills = {}
    purchase_events = ledger.get("purchase_settlement_events", [])
    processed_purchases = ledger.get("processed_purchase_settlements", {})
    if not isinstance(purchase_events, list) or not isinstance(
        processed_purchases, Mapping
    ):
        differences.append("purchase_settlement_log_invalid")
        purchase_events = []
        processed_purchases = {}
    operations: list[tuple[date, int, int, str, Any]] = []
    fill_ids: set[str] = set()
    fill_session_by_id: dict[str, date] = {}
    fills_by_order: dict[str, list[str]] = defaultdict(list)
    order_filled: Counter[str] = Counter()
    for index, event in enumerate(fill_events):
        if not isinstance(event, Mapping):
            differences.append("fill_event_invalid")
            continue
        fill_id = event.get("fill_id")
        if not isinstance(fill_id, str) or fill_id in fill_ids:
            differences.append(f"fill_id_invalid:{fill_id}")
            continue
        fill_ids.add(fill_id)
        processed = processed_fills.get(fill_id)
        if not isinstance(processed, Mapping) or not isinstance(
            processed.get("fill"), Mapping
        ):
            differences.append(f"processed_fill_missing:{fill_id}")
            continue
        fill = processed["fill"]
        if processed.get("digest") != canonical_digest(dict(fill)):
            differences.append(f"fill_digest:{fill_id}")
        if fill.get("reconciled") is not True:
            differences.append(f"fill_not_reconciled:{fill_id}")
        resolved_lot_id = (
            fill["lot_id"] if fill.get("lot_id") is not None else f"fill:{fill_id}"
        )
        if (
            not isinstance(resolved_lot_id, str)
            or not resolved_lot_id.strip()
            or resolved_lot_id != resolved_lot_id.strip()
        ):
            differences.append(f"fill_event_field:{fill_id}:lot_id")
        differences.extend(
            f"fill_event_field:{fill_id}:{field}"
            for field in (
                "fill_id",
                "order_id",
                "allocation",
                "symbol",
                "isin",
                "side",
                "shares",
                "price_paise",
                "net_cash_paise",
            )
            if event.get(field) != fill.get(field)
        )
        if str(event.get("session")) != str(fill.get("session")):
            differences.append(f"fill_event_field:{fill_id}:session")
        if (event.get("lot_id") or f"fill:{fill_id}") != (
            fill.get("lot_id") or f"fill:{fill_id}"
        ):
            differences.append(f"fill_event_field:{fill_id}:lot_id")
        if event.get("source_receipt") != fill.get("source_receipt"):
            differences.append(f"fill_event_field:{fill_id}:source_receipt")
        differences.extend(
            f"fill_event_field:{fill_id}:{field}"
            for field in FILL_EVIDENCE_FIELDS
            if event.get(field) != fill.get(field)
        )
        expected_event_unsettled = (
            fill.get("shares") if fill.get("side") == "BUY" else 0
        )
        if (
            event.get("unsettled_shares", expected_event_unsettled)
            != expected_event_unsettled
        ):
            differences.append(f"fill_event_field:{fill_id}:unsettled_shares")
        order_id = fill.get("order_id")
        if order_id not in orders:
            differences.append(f"fill_unknown_order:{fill_id}")
            continue
        order = orders[order_id]
        event_origin = event.get("origin", "reconciled_fill")
        expected_origin = (
            "manual_strategy_trade"
            if order.get("origin") == "manual_strategy_trade"
            else "reconciled_fill"
        )
        if (
            event_origin not in {"reconciled_fill", "manual_strategy_trade"}
            or event_origin != expected_origin
        ):
            differences.append(f"fill_event_field:{fill_id}:origin")
        if (
            fill.get("allocation") != order.get("allocation")
            or fill.get("symbol") != order.get("symbol")
            or fill.get("isin") != order.get("isin")
            or fill.get("side") != order.get("side")
        ):
            differences.append(f"fill_order_mismatch:{fill_id}")
            continue
        shares = fill.get("shares")
        if type(shares) is not int or shares <= 0:
            differences.append(f"fill_shares:{fill_id}")
            continue
        try:
            fill_day = _date_parse(str(fill.get("session")), "fill session")
        except ReadinessError:
            differences.append(f"fill_session:{fill_id}")
            continue
        fill_session_by_id[fill_id] = fill_day
        order_filled[order_id] += shares
        fills_by_order[order_id].append(fill_id)
        operations.append((fill_day, 1, index, "fill", (event, fill, order, shares)))
    strategy_fill_ids = _strategy_trade_ids(ledger) | set(fill_ids)
    if external_trade_ids & strategy_fill_ids:
        differences.append("trade_ownership_conflict")
    purchase_refs: set[str] = set()
    for index, event in enumerate(purchase_events):
        if not isinstance(event, Mapping):
            differences.append("purchase_settlement_invalid")
            continue
        reference = event.get("settlement_reference")
        if (
            not isinstance(reference, str)
            or reference in purchase_refs
            or reference not in processed_purchases
        ):
            differences.append(f"purchase_settlement_ref:{reference}")
            continue
        purchase_refs.add(reference)
        payload = {
            "allocation": event.get("allocation"),
            "symbol": event.get("symbol"),
            "shares": event.get("shares"),
            "settlement_reference": reference,
            "settled_at": event.get("settled_at"),
        }
        processed = processed_purchases.get(reference)
        if (
            not isinstance(processed, Mapping)
            or processed.get("digest") != canonical_digest(payload)
            or processed.get("shares") != event.get("shares")
            or processed.get("settled_at") != event.get("settled_at")
        ):
            differences.append(f"purchase_settlement_digest:{reference}")
        allocation = event.get("allocation")
        shares = event.get("shares")
        if (
            allocation not in PHASE_KEYS
            or type(shares) is not int
            or shares <= 0
            or not isinstance(event.get("symbol"), str)
        ):
            differences.append(f"purchase_settlement_fields:{reference}")
            continue
        try:
            stamp = _iso_parse(str(event.get("settled_at")), "settled_at")
        except ReadinessError:
            differences.append(f"purchase_settlement_time:{reference}")
            continue
        operations.append(
            (
                stamp.astimezone(IST).date(),
                0,
                index,
                "purchase_settlement",
                (event, allocation, shares, reference, stamp),
            )
        )
    settlement_events = ledger.get("settlement_events")
    settled_sales = ledger.get("settled_sales")
    if not isinstance(settlement_events, list) or not isinstance(
        settled_sales, Mapping
    ):
        differences.append("settlement_log_invalid")
        settlement_events = []
        settled_sales = {}
    settlement_ids: set[str] = set()
    for index, event in enumerate(settlement_events):
        if not isinstance(event, Mapping):
            differences.append("settlement_event_invalid")
            continue
        fill_id = event.get("fill_id")
        if not isinstance(fill_id, str) or fill_id in settlement_ids:
            differences.append(f"settlement_id:{fill_id}")
            continue
        settlement_ids.add(fill_id)
        processed = settled_sales.get(fill_id)
        if (
            not isinstance(processed, Mapping)
            or processed.get("settlement_reference")
            != event.get("settlement_reference")
            or processed.get("settled_at") != event.get("settled_at")
            or processed.get("net_cash_paise") != event.get("net_cash_paise")
            or processed.get("allocation") != event.get("allocation")
        ):
            differences.append(f"settlement_digest:{fill_id}")
        allocation = event.get("allocation")
        if allocation not in PHASE_KEYS:
            differences.append(f"settlement_allocation:{fill_id}")
            continue
        try:
            settled_at = _iso_parse(str(event.get("settled_at")), "settled_at")
        except ReadinessError:
            differences.append(f"settlement_time:{fill_id}")
            continue
        sale_day = fill_session_by_id.get(fill_id)
        if sale_day is not None and settled_at.astimezone(IST).date() <= sale_day:
            differences.append(f"settlement_before_t1:{fill_id}")
        operations.append(
            (
                settled_at.astimezone(IST).date(),
                0,
                index,
                "sale_settlement",
                (event, allocation, fill_id, settled_at),
            )
        )
    if set(settled_sales) != settlement_ids:
        differences.append("settled_sales_keys")
    for _op_day, _order, _index, kind, payload in sorted(
        operations, key=lambda item: (item[0], item[1], item[2])
    ):
        if kind == "purchase_settlement":
            event, allocation, shares, reference, stamp = payload
            pending_lots = [
                lot
                for lot in lots
                if lot.get("allocation") == allocation
                and lot.get("symbol") == event.get("symbol")
                and int(lot.get("unsettled_shares", 0)) > 0
            ]
            pending_lots.sort(
                key=lambda row: (
                    str(row.get("opened_session", "")),
                    str(row.get("lot_id", "")),
                )
            )
            remaining = shares
            for lot in pending_lots:
                try:
                    opened = _date_parse(
                        str(lot.get("opened_session")), "lot opened_session"
                    )
                except ReadinessError:
                    differences.append(f"purchase_settlement_lot_date:{reference}")
                    break
                if stamp.astimezone(IST).date() <= opened:
                    differences.append(f"purchase_settlement_before_t1:{reference}")
                    break
                take = min(remaining, int(lot.get("unsettled_shares", 0)))
                lot["unsettled_shares"] = int(lot.get("unsettled_shares", 0)) - take
                remaining -= take
                if remaining == 0:
                    break
            if remaining:
                differences.append(f"purchase_settlement_exceeds:{reference}")
            continue
        if kind == "sale_settlement":
            event, allocation, fill_id, settled_at = payload
            book = allocations[allocation]
            item = next(
                (row for row in book["pending_sales"] if row.get("fill_id") == fill_id),
                None,
            )
            if item is None:
                differences.append(f"settlement_pending_missing:{fill_id}")
                continue
            try:
                sale_day = _date_parse(str(item.get("session")), "sale session")
                if settled_at.astimezone(IST).date() <= sale_day:
                    differences.append(f"settlement_before_t1:{fill_id}")
            except ReadinessError:
                differences.append(f"settlement_time:{fill_id}")
            if item.get("net_cash_paise") != event.get("net_cash_paise"):
                differences.append(f"settlement_cash:{fill_id}")
            book["pending_sales"].remove(item)
            book["unsettled_cash_paise"] -= int(item["net_cash_paise"])
            book["cash_paise"] += int(item["net_cash_paise"])
            continue
        event, fill, order, shares = payload
        fill_id = fill.get("fill_id")
        allocation = fill.get("allocation")
        book = allocations[allocation]
        net_cash = int(fill.get("net_cash_paise", -1))
        if fill.get("side") == "BUY":
            if order.get("limit_price_paise") is None or int(
                fill.get("price_paise", 0)
            ) > int(order["limit_price_paise"]):
                differences.append(f"fill_above_limit:{fill_id}")
            if book["cash_paise"] < net_cash:
                differences.append(f"fill_insufficient_cash:{fill_id}")
            book["cash_paise"] -= net_cash
            lots.append(
                {
                    "lot_id": event.get("lot_id") or f"fill:{fill_id}",
                    "symbol": fill.get("symbol"),
                    "isin": fill.get("isin"),
                    "allocation": allocation,
                    "shares": shares,
                    "origin": event.get("origin", "reconciled_fill"),
                    "opened_session": str(fill.get("session")),
                    "managed_by": "STRATEGY",
                    "unsettled_shares": shares,
                    "fill_id": fill_id,
                    "source_receipt": fill.get("source_receipt"),
                }
            )
        else:
            available_settled = sum(
                max(0, int(lot.get("shares", 0)) - int(lot.get("unsettled_shares", 0)))
                for lot in lots
                if lot.get("allocation") == allocation
                and lot.get("symbol") == fill.get("symbol")
            )
            if available_settled < shares:
                differences.append(f"fill_sell_exceeds_settled:{fill_id}")
            remaining = shares
            for lot in sorted(
                lots,
                key=lambda row: (
                    str(row.get("opened_session")),
                    str(row.get("lot_id")),
                ),
            ):
                if lot.get("allocation") != allocation or lot.get("symbol") != fill.get(
                    "symbol"
                ):
                    continue
                settled_qty = max(
                    0,
                    int(lot.get("shares", 0)) - int(lot.get("unsettled_shares", 0)),
                )
                take = min(remaining, settled_qty)
                lot["shares"] = int(lot.get("shares", 0)) - take
                remaining -= take
                if remaining == 0:
                    break
            if remaining:
                differences.append(f"fill_sell_exceeds_settled:{fill_id}")
            lots = [lot for lot in lots if int(lot.get("shares", 0)) > 0]
            book["unsettled_cash_paise"] += net_cash
            book["pending_sales"].append(
                {
                    "fill_id": fill_id,
                    "symbol": fill.get("symbol"),
                    "shares": shares,
                    "net_cash_paise": net_cash,
                    "session": str(fill.get("session")),
                    "settled": False,
                }
            )
    if set(processed_fills) != fill_ids:
        differences.append("processed_fills_keys")
    if set(processed_purchases) != purchase_refs:
        differences.append("processed_purchase_settlements_keys")
    for order_id, order in orders.items():
        filled = int(order.get("filled_shares", 0))
        quantity = int(order.get("quantity", 0))
        if filled != order_filled.get(order_id, 0):
            differences.append(f"order_filled_mismatch:{order_id}")
        if filled < 0 or filled > quantity:
            differences.append(f"order_filled_bounds:{order_id}")
        if order.get("fills", []) != fills_by_order.get(order_id, []):
            differences.append(f"order_fills_list:{order_id}")
        status = order.get("status")
        if status == "FILLED" and filled != quantity:
            differences.append(f"order_filled_status:{order_id}")
        if status == "REJECTED" and filled != 0:
            differences.append(f"order_rejected_filled:{order_id}")
        if status == "PARTIALLY_FILLED" and not (0 < filled < quantity):
            differences.append(f"order_partial_status:{order_id}")
        if order.get("side") == "BUY" and order.get("limit_price_paise") is None:
            differences.append(f"order_buy_limit_missing:{order_id}")
        if order.get("origin", "simulated") not in {
            "simulated",
            "manual_strategy_trade",
        }:
            differences.append(f"order_origin_invalid:{order_id}")
        try:
            _date_parse(str(order.get("session")), "order session")
        except ReadinessError:
            differences.append(f"order_session_invalid:{order_id}")
    # Reservations/order exposure.
    expected_reservations = dict.fromkeys(PHASE_KEYS, 0)
    for order in orders.values():
        expected_reservations[order["allocation"]] += _order_reservation_paise(order)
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
        if allocations[key]["pending_sales"] != ledger["allocations"][key].get(
            "pending_sales", []
        ):
            differences.append(f"pending_sales:{key}")
    if lots != ledger.get("strategy_lots"):
        differences.append("strategy_lots")
    if external != ledger.get("external_holdings"):
        differences.append("external_holdings")
    if gtt_acc != ledger.get("external_gtts"):
        differences.append("external_gtts")
    if _lot_ids_conflict(lots, external):
        differences.append("lot_id_conflict")
    reviews = ledger.get("reviews")
    if not isinstance(reviews, list):
        differences.append("reviews")
    else:
        seen_reviews: set[tuple[str, str]] = set()
        for row in reviews:
            if (
                not isinstance(row, Mapping)
                or not isinstance(row.get("review_id"), str)
                or not isinstance(row.get("session"), str)
                or not isinstance(row.get("report_digest"), str)
            ):
                differences.append("review_invalid")
                continue
            key = (row["session"], row["report_digest"])
            if key in seen_reviews:
                differences.append("review_duplicate")
            seen_reviews.add(key)
    return {
        "status": "REPLAY_MATCH" if not differences else "REPLAY_MISMATCH",
        "differences": sorted(set(differences)),
        "events": len(fill_events)
        + len(settlement_events)
        + len(purchase_events)
        + len(cash_events)
        + len(external_events),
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
    origin: str = "simulated",
    source_receipt: str | None = None,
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
        "origin": origin,
        "source_receipt": source_receipt,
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
        "EXPIRED",
        "UNKNOWN",
        "PARTIALLY_FILLED",
        "FILLED",
    }
    if status not in allowed:
        raise ReadinessError("INVALID_ORDER_STATUS", status)
    for order in ledger["orders"]:
        if order["order_id"] == order_id:
            if (
                order["status"] in {"FILLED", "REJECTED", "CANCELLED", "EXPIRED"}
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
        remaining = int(order["quantity"]) - int(order.get("filled_shares", 0))
        if remaining <= 0:
            raise ReadinessError("ORDER_FULLY_FILLED", order_id)
        retried = submit_simulated_order(
            ledger,
            order_id=new_order_id,
            allocation=order["allocation"],
            symbol=order["symbol"],
            isin=order["isin"],
            side=order["side"],
            quantity=remaining,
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
    last_traded_at: datetime

    def state_payload(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "isin": self.isin,
            "exchange": self.exchange,
            "series": self.series,
            "trading_status": self.trading_status,
            "bid_paise": self.bid_paise,
            "ask_paise": self.ask_paise,
            "last_paise": self.last_paise,
            "lower_circuit_paise": self.lower_circuit_paise,
            "upper_circuit_paise": self.upper_circuit_paise,
        }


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
class ReferenceHistory:
    extra_bps: int
    sessions: tuple[str, ...]
    returns: tuple[float, ...]
    account_receipt: str
    provenance: str = "LIVE"

    def digest(self) -> str:
        return canonical_digest(
            {
                "extra_bps": self.extra_bps,
                "sessions": self.sessions,
                "returns": self.returns,
                "account_receipt": self.account_receipt,
                "provenance": self.provenance,
            }
        )


def _reference_sessions(end_session: str, count: int) -> tuple[str, ...]:
    end = _date_parse(end_session, "reference end_session")
    days: list[str] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor.isoformat())
        cursor -= timedelta(days=1)
    return tuple(reversed(days))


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
    reference_history: Mapping[str, ReferenceHistory]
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
                "reference_history": {
                    str(key): {
                        "extra_bps": history.extra_bps,
                        "sessions": history.sessions,
                        "returns": history.returns,
                        "account_receipt": history.account_receipt,
                        "provenance": history.provenance,
                    }
                    for key, history in self.reference_history.items()
                },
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
    evidence_blockers: tuple[str, ...] = ()
    evidence_warnings: tuple[str, ...] = ()
    action_coverage: Mapping[str, Any] | None = None

    def _state_payload(self) -> dict[str, Any]:
        quotes = self.quotes or {}
        return {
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
            "quotes": {key: value.state_payload() for key, value in quotes.items()},
            "quote_provider_error": self.quote_provider_error,
            "stale_context": self.stale_context,
            "evidence_blockers": self.evidence_blockers,
            "evidence_warnings": self.evidence_warnings,
        }

    def digest(self) -> str:
        quotes = self.quotes or {}
        return canonical_digest(
            {
                "request_time": self.request_time.isoformat(),
                **self._state_payload(),
                "quotes": {key: value.__dict__ for key, value in quotes.items()},
            }
        )

    def state_digest(self) -> str:
        """Market/ranking/quote economics and expiry state without observation timestamps."""
        return canonical_digest(self._state_payload())


def _reference_history_state(  # noqa: C901
    scan: SessionScan,
    cost_bps: int,
    *,
    exchange_sessions: Sequence[str] | None = None,
    strict_calendar: bool = False,
    admit_recovered_reference: bool = False,
) -> tuple[str | None, ReferenceHistory]:
    key = str(cost_bps)
    history = scan.reference_history.get(key)
    if history is None:
        raise ReadinessError("REFERENCE_HISTORY_INSUFFICIENT", key)
    provenance = getattr(history, "provenance", None)
    if provenance not in {"LIVE", "RECOVERED_HISTORICAL"}:
        raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
    if provenance == "RECOVERED_HISTORICAL":
        if admit_recovered_reference is not True:
            raise ReadinessError("REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED", key)
        raw_returns = history.returns
        if isinstance(raw_returns, (str, bytes, bytearray)):
            raise ReadinessError("REFERENCE_RETURNS_INVALID", key)
        try:
            returns = tuple(raw_returns)
            sessions = tuple(history.sessions)
        except TypeError:
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key) from None
        parsed: list[date] = []
        try:
            for day in sessions:
                parsed_date = _date_parse(day, "reference session")
                if parsed_date.isoformat() != day:
                    raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
                parsed.append(parsed_date)
            scan_date = _date_parse(scan.session, "reference session")
        except ReadinessError:
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key) from None
        if (
            not sessions
            or any(
                later <= earlier
                for earlier, later in zip(parsed, parsed[1:], strict=False)
            )
            or parsed[-1] > scan_date
        ):
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
        if history.extra_bps != STRESS_BPS_BY_COST.get(cost_bps):
            raise ReadinessError("REFERENCE_PROFILE_MISMATCH", key)
        if (
            not isinstance(history.account_receipt, str)
            or len(history.account_receipt.strip()) < 16
        ):
            raise ReadinessError("REFERENCE_RECEIPT_MISSING", key)
        if len(returns) != 252 or len(sessions) != 252:
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
        validated_returns: list[float] = []
        for value in returns:
            if type(value) not in (int, float):
                raise ReadinessError("REFERENCE_RETURNS_INVALID", key)
            try:
                number = float(value)
            except (OverflowError, TypeError, ValueError):
                raise ReadinessError("REFERENCE_RETURNS_INVALID", key) from None
            if not isfinite(number) or number <= -1:
                raise ReadinessError("REFERENCE_RETURNS_INVALID", key)
            validated_returns.append(number)
        return reference_volatility_state(validated_returns), history
    if history.extra_bps != STRESS_BPS_BY_COST.get(cost_bps):
        raise ReadinessError("REFERENCE_PROFILE_MISMATCH", key)
    if (
        not isinstance(history.account_receipt, str)
        or len(history.account_receipt.strip()) < 16
    ):
        raise ReadinessError("REFERENCE_RECEIPT_MISSING", key)
    returns = tuple(history.returns)
    sessions = tuple(history.sessions)
    parsed: list[date] = []
    for day in sessions:
        parsed_date = _date_parse(day, "reference session")
        if parsed_date.isoformat() != day:
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
        parsed.append(parsed_date)
    if (
        any(
            later <= earlier for earlier, later in zip(parsed, parsed[1:], strict=False)
        )
        or not sessions
        or sessions[-1] != scan.session
    ):
        raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
    if len(returns) < 252:
        if len(returns) != len(sessions):
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
        return None, history
    if len(returns) != 252 or len(sessions) != 252:
        raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
    if strict_calendar:
        if exchange_sessions is None:
            raise ReadinessError("REFERENCE_CALENDAR_UNVERIFIED", key)
        calendar = tuple(exchange_sessions)
        prefix = tuple(day for day in calendar if day <= scan.session)
        if len(prefix) < 252 or sessions != prefix[-252:]:
            raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
    elif any(parsed_date.weekday() >= 5 for parsed_date in parsed):
        raise ReadinessError("REFERENCE_HISTORY_INVALID", key)
    return reference_volatility_state(returns), history


def reference_volatility_state(returns: Sequence[float]) -> str | None:
    """Return elevated/calm only with 252 valid returns."""
    values = list(returns)
    if len(values) < 252:
        return None
    window = values[-252:]
    if any(not isfinite(v) or v <= -1 for v in window):
        raise ReadinessError("REFERENCE_RETURNS_INVALID")
    return "elevated" if stdev(window[-20:]) > stdev(window) else "calm"


def _action_warning_basis(warnings: Sequence[Any]) -> bool:
    return any(
        isinstance(warning, str) and bool(warning.strip()) for warning in warnings
    )


def _accepted_action_status(
    check: ActionCheck, action_current: bool, known_action: bool
) -> tuple[str | None, str]:
    if known_action:
        return "KNOWN_CORPORATE_ACTION", "KNOWN_ACTION"
    if not action_current:
        return "ACTION_CHECK_STALE", "STALE"
    if check.coverage in {"WARNINGS_ONLY", "MISSING"} and _action_warning_basis(
        check.warnings
    ):
        return None, "WARNINGS_ONLY_ACCEPTED"
    if check.coverage != "VERIFIED":
        return "ACTION_COVERAGE_UNVERIFIED", "COVERAGE_UNVERIFIED"
    return None, "VERIFIED_ABSENCE"


def _action_check_status(
    check: ActionCheck,
    security: Security,
    checked_date: date,
    request_date: date,
    accept_warning_only_action_coverage: bool,
) -> tuple[str | None, str]:
    if check.isin != security.isin:
        return "ACTION_IDENTITY_UNVERIFIED", "IDENTITY_UNVERIFIED"
    action_current = checked_date >= request_date
    if action_current and checked_date > request_date:
        return "ACTION_CHECK_FUTURE_DATED", "FUTURE_DATED"
    known_action = bool(
        check.events
        or check.unsupported_terms
        or check.revision
        or check.cancelled_revision
    )
    if accept_warning_only_action_coverage:
        return _accepted_action_status(check, action_current, known_action)
    if check.coverage != "VERIFIED":
        return "ACTION_COVERAGE_UNVERIFIED", "COVERAGE_UNVERIFIED"
    if known_action:
        return "KNOWN_CORPORATE_ACTION", "KNOWN_ACTION"
    if not action_current:
        return "ACTION_CHECK_STALE", "STALE"
    return None, "VERIFIED_ABSENCE"


def _validate_action_checks(
    scan: SessionScan,
    required_symbols: set[str],
    request_date: date,
    *,
    accept_warning_only_action_coverage: bool = False,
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
        if check.symbol != symbol or security.symbol != symbol:
            blockers.append("ACTION_IDENTITY_UNVERIFIED")
            rows[symbol] = {
                "coverage": "IDENTITY_UNVERIFIED",
                "warnings": list(check.warnings),
                "events": list(check.events),
                "status": "IDENTITY_UNVERIFIED",
            }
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
            checked_date = _date_parse(check.checked_through, "action checked_through")
        except ReadinessError:
            blockers.append("ACTION_CHECK_DATE_INVALID")
            row["status"] = "INVALID_DATE"
            rows[symbol] = row
            continue
        blocker, status = _action_check_status(
            check,
            security,
            checked_date,
            request_date,
            accept_warning_only_action_coverage,
        )
        if blocker is not None:
            blockers.append(blocker)
        row["status"] = status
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
        quoted = _now_aware(getattr(quote, "quoted_at", None), "quote_time")
        retrieved = _now_aware(getattr(quote, "retrieved_at", None), "retrieved_at")
        last_traded = _now_aware(
            getattr(quote, "last_traded_at", None), "last_traded_at"
        )
        request = _now_aware(request_time, "request_time")
    except (ReadinessError, AttributeError):
        return ["QUOTE_TIMESTAMP_INVALID"], {"status": "INVALID_TIMESTAMP"}
    if (
        quote.symbol != security.symbol
        or quote.isin != security.isin
        or quote.exchange != security.exchange
        or quote.series != security.series
    ):
        issues.append("QUOTE_IDENTITY_MISMATCH")
    trading_status = getattr(quote, "trading_status", None)
    if type(trading_status) is not str or trading_status.upper() not in {
        "ACTIVE",
        "TRADING",
        "OPEN",
    }:
        issues.append("QUOTE_TRADING_STATUS_BLOCKED")
    lower = quote.lower_circuit_paise
    upper = quote.upper_circuit_paise
    bid = quote.bid_paise
    ask = quote.ask_paise
    last = quote.last_paise
    circuit_fields_valid = all(type(value) is int for value in (lower, upper, bid, ask))
    if not (circuit_fields_valid and 0 < lower < upper and lower < bid <= ask < upper):
        issues.append("QUOTE_CIRCUIT_OR_CROSSED")
    if (
        type(last) is not int
        or type(lower) is not int
        or type(upper) is not int
        or last <= 0
        or not (lower < last < upper)
    ):
        issues.append("QUOTE_LAST_OUTSIDE_CIRCUIT")
    if (
        last_traded > quoted
        or quoted > retrieved
        or retrieved > request + timedelta(seconds=1)
    ):
        issues.append("QUOTE_TIME_ROLLBACK")
    if (
        session_open is not None
        and isinstance(session_open, datetime)
        and session_open.utcoffset() is not None
        and (
            request < session_open
            or quoted < session_open
            or retrieved < session_open
            or last_traded < session_open
        )
    ):
        issues.append("QUOTE_BEFORE_OPEN")
    if request - quoted > QUOTE_MAX_AGE or request - retrieved > QUOTE_MAX_AGE:
        issues.append("QUOTE_STALE")
    if request - last_traded > QUOTE_MAX_AGE:
        issues.append("QUOTE_LAST_TRADE_STALE")
    if (
        original_limit_paise is not None
        and type(ask) is int
        and ask > original_limit_paise
    ):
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
    evidence: MarketEvidence,
    *,
    required_symbols: set[str] | None = None,
    admit_recovered_reference: bool = False,
    accept_warning_only_action_coverage: bool = False,
) -> dict[str, Any]:
    request_time = _now_aware(evidence.request_time, "request_time")
    blockers: list[str] = list(evidence.evidence_blockers)
    warnings: list[str] = list(evidence.evidence_warnings)
    checklist: list[dict[str, Any]] = []
    if not evidence.calendar_verified:
        blockers.append("CALENDAR_UNVERIFIED")
    state = evidence.market_state
    if state not in {"AFTER_CLOSE", "PREOPEN", "OPEN", "CLOSED"}:
        blockers.append("MARKET_STATE_UNVERIFIED")
    if evidence.stale_context:
        blockers.append("STALE_CONTEXT_NOT_LIVE")
    today_ist = request_time.astimezone(IST).date()
    session_dates: list[date] | None = None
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
                    and _date_parse(day, "exchange session").weekday() != 6
                    for day in sessions
                )
            )
            session_dates = (
                [date.fromisoformat(day) for day in sessions]
                if valid_sessions
                else None
            )
        except (ReadinessError, ValueError):
            valid_sessions = False
            session_dates = None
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
    for label, value in (
        ("current_session_open", evidence.current_session_open),
        ("current_session_close", evidence.current_session_close),
    ):
        if value is not None:
            try:
                _now_aware(value, label)
            except ReadinessError:
                blockers.append("SESSION_BOUNDARY_INVALID")
    if (
        state in {"OPEN", "PREOPEN"}
        and session_dates is not None
        and today_ist not in session_dates
    ):
        blockers.append("NON_EXCHANGE_SESSION_DAY")
    boundary_valid = all(
        value is None or value.utcoffset() is not None
        for value in (evidence.current_session_open, evidence.current_session_close)
    )
    if (
        state in {"OPEN", "PREOPEN", "AFTER_CLOSE", "CLOSED"}
        and session_dates
        and boundary_valid
    ):
        expected_latest: date | None = None
        if state in {"PREOPEN", "OPEN"}:
            if state == "PREOPEN":
                if evidence.current_session_open is None:
                    blockers.append("OPENING_TIME_MISSING")
                else:
                    open_ist = evidence.current_session_open.astimezone(IST)
                    if open_ist.date() != today_ist:
                        blockers.append("SESSION_BOUNDARY_CHANGED")
                    if request_time >= evidence.current_session_open:
                        blockers.append("PREOPEN_EXPIRED_AT_OPEN")
                    completed = [day for day in session_dates if day < open_ist.date()]
                    expected_latest = max(completed) if completed else None
            else:
                if (
                    evidence.current_session_open is None
                    or evidence.current_session_close is None
                ):
                    blockers.append("SESSION_BOUNDARY_MISSING")
                else:
                    open_ist = evidence.current_session_open.astimezone(IST)
                    close_ist = evidence.current_session_close.astimezone(IST)
                    if open_ist.date() != today_ist or close_ist.date() != today_ist:
                        blockers.append("SESSION_BOUNDARY_CHANGED")
                    if not (
                        evidence.current_session_open
                        <= request_time
                        < evidence.current_session_close
                    ):
                        blockers.append("SESSION_BOUNDARY_CHANGED")
                    completed = [day for day in session_dates if day < open_ist.date()]
                    expected_latest = max(completed) if completed else None
        else:
            if evidence.current_session_close is not None:
                close_ist = evidence.current_session_close.astimezone(IST)
                if close_ist.date() != today_ist:
                    blockers.append("SESSION_BOUNDARY_CHANGED")
                if request_time < evidence.current_session_close:
                    blockers.append("MARKET_STATE_CONFLICT")
                close_time = evidence.current_session_close
            else:
                close_time = datetime.combine(
                    today_ist, datetime.min.time(), tzinfo=IST
                ).replace(hour=15, minute=30)
            if today_ist in session_dates:
                if request_time < close_time:
                    blockers.append("MARKET_STATE_CONFLICT")
                expected_latest = today_ist
            else:
                completed = [day for day in session_dates if day <= today_ist]
                expected_latest = max(completed) if completed else None
        if expected_latest is None:
            blockers.append("LATEST_COMPLETED_SESSION_UNKNOWN")
        elif evidence.latest_completed_session != expected_latest.isoformat():
            blockers.append("LATEST_COMPLETED_SESSION_MISMATCH")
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
            if security.symbol != symbol:
                blockers.append("SECURITY_IDENTITY_INVALID")
                break
            try:
                _validate_security(security)
            except ReadinessError:
                blockers.append("SECURITY_IDENTITY_INVALID")
                break
        for key, security in scan.securities.items():
            if security.symbol != key:
                blockers.append("SECURITY_IDENTITY_INVALID")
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
        for reference_cost in (25, 50):
            try:
                volatility_state, _history = _reference_history_state(
                    scan,
                    reference_cost,
                    exchange_sessions=evidence.exchange_sessions,
                    strict_calendar=True,
                    admit_recovered_reference=admit_recovered_reference,
                )
            except ReadinessError as exc:
                blockers.append(exc.code)
            else:
                if volatility_state is None:
                    blockers.append("REFERENCE_HISTORY_INSUFFICIENT")
        action_blockers, action_rows = _validate_action_checks(
            scan,
            required,
            request_time.astimezone(IST).date(),
            accept_warning_only_action_coverage=accept_warning_only_action_coverage,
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
        accepted_action_rows = {
            symbol: row
            for symbol, row in action_rows.items()
            if row.get("status") == "WARNINGS_ONLY_ACCEPTED"
        }
        if accept_warning_only_action_coverage and accepted_action_rows:
            warnings.append("OWNER_ATTESTED_ACTION_COVERAGE")
            for symbol, row in sorted(accepted_action_rows.items()):
                warnings.append(f"WARNINGS_ONLY_ACCEPTED:{symbol}")
                warnings.extend(
                    f"WARNINGS_ONLY_ACCEPTED:{symbol}:{warning}"
                    for warning in row.get("warnings", [])
                    if isinstance(warning, str) and warning.strip()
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
    cost_bps: int = 25,
    exchange_sessions: Sequence[str] | None = None,
    strict_calendar: bool = False,
    admit_recovered_reference: bool = False,
) -> dict[str, Any]:
    """Reuse the exact reference rules for four-session Selective Sizing."""
    if cost_bps not in STRESS_BPS_BY_COST:
        raise ReadinessError("UNSUPPORTED_COST_SCENARIO")
    state, history = _reference_history_state(
        scan,
        cost_bps,
        exchange_sessions=exchange_sessions,
        strict_calendar=strict_calendar,
        admit_recovered_reference=admit_recovered_reference,
    )
    if state is None:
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
        "cost_bps": cost_bps,
        "reference_extra_bps": history.extra_bps,
        "reference_history_digest": history.digest(),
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


def _apply_concentration_limits(  # noqa: C901
    rows: dict[str, dict[str, Any]],
    closes_paise: Mapping[str, int],
    concentration: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if concentration is None:
        return None
    total_equity = concentration.get("total_equity_paise")
    if type(total_equity) is not int or total_equity <= 0:
        raise ReadinessError("CONCENTRATION_EQUITY_INVALID")
    issuer_map = concentration.get("issuer_by_symbol", {})
    industry_map = concentration.get("industry_by_symbol", {})
    other_issuer = {
        str(k): int(v)
        for k, v in (concentration.get("other_issuer_value_paise") or {}).items()
    }
    other_sector = {
        str(k): int(v)
        for k, v in (concentration.get("other_sector_value_paise") or {}).items()
    }
    active_issuer: Counter[str] = Counter()
    active_sector: Counter[str] = Counter()
    for symbol, row in rows.items():
        shares = max(
            0,
            int(row.get("held_shares", 0))
            + int(row.get("pending_buy_shares", 0))
            + max(0, int(row.get("planned_change", 0))),
        )
        if shares <= 0:
            continue
        close = closes_paise.get(symbol)
        if close is None or close <= 0:
            raise ReadinessError("MISSING_CLOSE_MARK", symbol)
        issuer = issuer_map.get(symbol)
        industry = industry_map.get(symbol)
        if not issuer or not industry:
            raise ReadinessError("MISSING_SECURITY_METADATA", symbol)
        active_issuer[str(issuer)] += shares * int(close)
        active_sector[str(industry)] += shares * int(close)
    issuer_cap = int(
        Decimal(total_equity) * ACCOUNT_ISSUER_CAP
        + Decimal(total_equity) * CONCENTRATION_TOLERANCE
    )
    sector_cap = int(
        Decimal(total_equity) * ACCOUNT_SECTOR_CAP
        + Decimal(total_equity) * CONCENTRATION_TOLERANCE
    )
    violating_issuers = {
        issuer
        for issuer, value in active_issuer.items()
        if value + other_issuer.get(issuer, 0) > issuer_cap
    }
    violating_sectors = {
        sector
        for sector, value in active_sector.items()
        if value + other_sector.get(sector, 0) > sector_cap
    }
    blocked: list[dict[str, Any]] = []
    for symbol, row in rows.items():
        if int(row.get("planned_change", 0)) <= 0:
            continue
        issuer = str(issuer_map[symbol])
        industry = str(industry_map[symbol])
        if issuer in violating_issuers or industry in violating_sectors:
            reason = (
                "ISSUER_CONCENTRATION_LIMIT"
                if issuer in violating_issuers
                else "SECTOR_CONCENTRATION_LIMIT"
            )
            reserved = int(row.get("reserved_cost", 0))
            row.update(
                {
                    "volume_limited_change": 0,
                    "planned_change": 0,
                    "resulting_quantity": int(row.get("projected_start_shares", 0)),
                    "estimated_cash_effect_paise": 0,
                    "estimated_fees_paise": 0,
                    "action": "BLOCKED",
                    "reason": reason,
                    "reserved_cost": 0,
                    "released_reservation_paise": reserved,
                }
            )
            blocked.append({"symbol": symbol, "reason": reason})
    return {
        "issuer_cap_paise": issuer_cap,
        "sector_cap_paise": sector_cap,
        "violating_issuers": sorted(violating_issuers),
        "violating_sectors": sorted(violating_sectors),
        "blocked": blocked,
    }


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
    pending_buys: Mapping[str, int] | None = None,
    pending_sells: Mapping[str, int] | None = None,
    settled_sellable_by_symbol: Mapping[str, int] | None = None,
    concentration: Mapping[str, Any] | None = None,
    quotes: Mapping[str, Quote] | None = None,
    market_state: str = "AFTER_CLOSE",
) -> dict[str, Any]:
    """Apply target weights, buffers, pending orders, concentration, fees and limits."""
    if market_state == "OPEN" and quotes is None:
        raise ReadinessError("QUOTE_UNAVAILABLE")
    _int_paise(cash_paise, "cash", minimum=0)
    _int_paise(reserved_cash_paise, "reserved cash", minimum=0)
    if reserved_cash_paise > cash_paise:
        raise ReadinessError("RESERVATIONS_EXCEED_CASH", allocation)
    pending_buys = {k: int(v) for k, v in (pending_buys or {}).items() if int(v) > 0}
    pending_sells = {k: int(v) for k, v in (pending_sells or {}).items() if int(v) > 0}
    all_symbols = sorted(
        set(strategy_holdings) | set(weights) | set(pending_buys) | set(pending_sells)
    )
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
                *sorted(
                    (
                        set(adjusted)
                        | set(strategy_holdings)
                        | set(pending_buys)
                        | set(pending_sells)
                    )
                    - set(weights.keys())
                ),
            ]
        )
    )
    for symbol in priority_symbols:
        close = closes_paise.get(symbol)
        if close is None:
            continue
        held = int(strategy_holdings.get(symbol, 0))
        pending_buy = int(pending_buys.get(symbol, 0))
        pending_sell = int(pending_sells.get(symbol, 0))
        projected_start = held + pending_buy - pending_sell
        target_shares = int(Decimal(str(adjusted.get(symbol, 0.0))) * equity / close)
        requested = target_shares - projected_start
        conflict = (
            (pending_buy > 0 and requested < 0)
            or (pending_sell > 0 and requested > 0)
            or (pending_buy > 0 and pending_sell > 0)
            or projected_start < 0
        )
        rows[symbol] = {
            "symbol": symbol,
            "allocation": allocation,
            "held_shares": held,
            "pending_buy_shares": pending_buy,
            "pending_sell_shares": pending_sell,
            "projected_start_shares": projected_start,
            "target_shares": target_shares,
            "requested_change": requested,
            "close_paise": close,
            "limit_price_paise": _tick_limit(close),
        }
        if conflict:
            rows[symbol].update(
                {
                    "execution_price_paise": close,
                    "volume_limited_change": 0,
                    "planned_change": 0,
                    "resulting_quantity": max(0, projected_start),
                    "estimated_cash_effect_paise": 0,
                    "estimated_fees_paise": 0,
                    "action": "BLOCKED",
                    "reason": "PENDING_ORDER_CONFLICT",
                }
            )
            continue
        if requested < 0:
            if pending_buy == 0:
                requested_sells[symbol] = min(-requested, max(0, held - pending_sell))
            if symbol not in requested_sells:
                rows[symbol].update(
                    {
                        "execution_price_paise": close,
                        "volume_limited_change": 0,
                        "planned_change": 0,
                        "resulting_quantity": max(0, projected_start),
                        "estimated_cash_effect_paise": 0,
                        "estimated_fees_paise": 0,
                        "action": "BLOCKED",
                        "reason": "PENDING_ORDER_CONFLICT",
                    }
                )
        elif requested > 0:
            if pending_sell == 0:
                requested_buys.append((symbol, requested, close))
            else:
                rows[symbol].update(
                    {
                        "execution_price_paise": close,
                        "volume_limited_change": 0,
                        "planned_change": 0,
                        "resulting_quantity": max(0, projected_start),
                        "estimated_cash_effect_paise": 0,
                        "estimated_fees_paise": 0,
                        "action": "BLOCKED",
                        "reason": "PENDING_ORDER_CONFLICT",
                    }
                )
        else:
            rows[symbol].update(
                {
                    "execution_price_paise": close,
                    "volume_limited_change": 0,
                    "planned_change": 0,
                    "resulting_quantity": projected_start,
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
        projected_start = int(rows[symbol]["projected_start_shares"])
        if liquidity_cap <= 0:
            rows[symbol].update(
                {
                    "volume_limited_change": 0,
                    "planned_change": 0,
                    "resulting_quantity": projected_start,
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
        elif (
            rows[symbol]["held_shares"] == 0 and rows[symbol]["pending_buy_shares"] == 0
        ):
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
                "resulting_quantity": projected_start + qty,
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
        sellable = max(0, int(row["held_shares"]) - int(row["pending_sell_shares"]))
        if settled_sellable_by_symbol is not None:
            broker_settled = max(0, int(settled_sellable_by_symbol.get(symbol, 0)))
            sellable = min(sellable, broker_settled)
        volume_limited = min(requested, max(0, liquidity_cap), sellable)
        fees = _sell_charges_paise(price, volume_limited, stress_bps)
        gross = price * volume_limited
        resulting = int(row["projected_start_shares"]) - volume_limited
        rows[symbol].update(
            {
                "execution_price_paise": price,
                "limit_price_paise": price,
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
                else "UNSETTLED_SHARES_LOCKED"
                if settled_sellable_by_symbol is not None
                and volume_limited
                < min(
                    requested,
                    max(0, liquidity_cap),
                    max(0, int(row["held_shares"]) - int(row["pending_sell_shares"])),
                )
                else "NO_SELLABLE_SHARES"
                if sellable <= 0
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
        held = int(strategy_holdings.get(symbol, 0))
        rows[symbol] = {
            "symbol": symbol,
            "allocation": allocation,
            "held_shares": held,
            "pending_buy_shares": 0,
            "pending_sell_shares": 0,
            "projected_start_shares": held,
            "target_shares": int(
                Decimal(str(weights.get(symbol, 0.0))) * equity / close
            )
            if close
            else 0,
            "requested_change": 0,
            "volume_limited_change": 0,
            "planned_change": 0,
            "resulting_quantity": held,
            "close_paise": close,
            "limit_price_paise": _tick_limit(close) if close else None,
            "execution_price_paise": close or None,
            "estimated_cash_effect_paise": 0,
            "estimated_fees_paise": 0,
            "action": "HOLD",
            "reason": "TARGET_OR_RETAINED_HOLD",
        }
    for row in rows.values():
        row.setdefault("pending_buy_shares", 0)
        row.setdefault("pending_sell_shares", 0)
        row.setdefault(
            "projected_start_shares",
            int(row.get("held_shares", 0))
            + int(row.get("pending_buy_shares", 0))
            - int(row.get("pending_sell_shares", 0)),
        )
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
    concentration_summary = _apply_concentration_limits(
        rows, closes_paise, concentration
    )
    if concentration_summary is not None:
        released = sum(
            int(row.get("released_reservation_paise", 0)) for row in rows.values()
        )
        available_cash += released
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
        "concentration": concentration_summary,
        "rows": rows,
    }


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


def _ledger_settled_strategy_holdings_for(
    ledger: Mapping[str, Any], allocation: str
) -> dict[str, int]:
    settled: Counter[str] = Counter()
    for lot in ledger["strategy_lots"]:
        if lot["allocation"] == allocation:
            settled_sq = max(
                0, int(lot["shares"]) - int(lot.get("unsettled_shares", 0))
            )
            settled[lot["symbol"]] += settled_sq
    return dict(settled)


def _replace_cash_check(
    snapshot_check: Mapping[str, Any], new_cash: Mapping[str, Any]
) -> dict[str, Any]:
    old_cash = snapshot_check.get("cash") or {}
    old_cash_checklist = list(old_cash.get("checklist") or [])
    old_cash_blockers = set(old_cash.get("blockers") or [])
    base_checklist = [
        item
        for item in snapshot_check.get("checklist", [])
        if not any(item == old_item for old_item in old_cash_checklist)
    ]
    base_blockers = [
        code
        for code in snapshot_check.get("blockers", [])
        if code not in old_cash_blockers
    ]
    updated = dict(snapshot_check)
    updated["cash"] = dict(new_cash)
    updated["checklist"] = [*base_checklist, *(new_cash.get("checklist") or [])]
    updated["blockers"] = sorted(
        set(base_blockers) | set(new_cash.get("blockers") or [])
    )
    updated["status"] = "VERIFIED" if not updated["blockers"] else "BLOCKED"
    return updated


def _invalidated_cash(
    cash: Mapping[str, Any],
    codes: Sequence[str],
    observed_at: str | None,
) -> dict[str, Any]:
    code_list = sorted(set(codes)) or ["CASH_REFRESH_INVALIDATED"]
    updated = dict(cash)
    updated["status"] = "BLOCKED"
    updated["usable_paise"] = None
    updated["headline_buying_power_paise"] = None
    updated["withdrawable_paise"] = None
    updated["ceiling_paise"] = None
    updated["deductions_paise"] = {}
    updated["headline_deductions_paise"] = {}
    updated["withdrawable_deductions_paise"] = {}
    updated["components_paise"] = {}
    updated["component_dispositions"] = {}
    updated["blockers"] = sorted(set(cash.get("blockers") or []) | set(code_list))
    blocked_entries = [
        item
        for item in cash.get("checklist") or []
        if item.get("status") != "PASS" and item.get("check") != "usable_cash_result"
    ]
    if not any(item.get("check") == "evidence_binding" for item in blocked_entries):
        blocked_entries.append(
            _evidence_entry(
                "evidence_binding",
                "BLOCKED",
                source="dated funds evidence account/date/digest/amount binding",
                observed_at=observed_at,
                effect="a changed or failed refresh invalidates previously displayed evidence state",
                resolution="retry with fresh same-account stable evidence",
                cause=",".join(code_list),
                minimum_evidence=(
                    "Fresh complete same-account dated broker statement and broker read "
                    "with unchanged economics/provenance; retry after the refresh stabilizes"
                ),
            )
        )
    blocked_entries.append(
        _evidence_entry(
            "usable_cash_result",
            "BLOCKED",
            source="delivery cash reconciliation result",
            observed_at=observed_at,
            effect="a failed or conflicting refresh invalidates previously displayed cash quantities",
            resolution="retry with a complete fresh read and recompute",
            cause=",".join(code_list),
            minimum_evidence=(
                "Complete fresh same-account broker and dated evidence read with unchanged "
                "economics/provenance; do not display prior cash quantities after a failed refresh"
            ),
        )
    )
    updated["checklist"] = blocked_entries
    return updated


def _with_recheck_entry(
    snapshot_check: Mapping[str, Any],
    codes: Sequence[str],
    observed_at: str | None,
) -> dict[str, Any]:
    code_list = sorted(set(codes))
    if not code_list:
        return dict(snapshot_check)
    updated = dict(snapshot_check)
    updated["checklist"] = [
        *snapshot_check.get("checklist", []),
        _evidence_entry(
            "recheck_validation",
            "BLOCKED",
            source="independent second account and evidence read",
            observed_at=observed_at,
            effect="recheck must reproduce identical economic state and provenance before release",
            resolution="retry with fresh stable broker and dated evidence reads",
            cause=",".join(code_list),
            minimum_evidence=(
                "Fresh second same-account broker and dated evidence read reproducing the "
                "same economics, identity and provenance; retry after the change stabilizes"
            ),
        ),
    ]
    updated["blockers"] = sorted(
        set(snapshot_check.get("blockers", [])) | set(code_list)
    )
    updated["status"] = "BLOCKED"
    return updated


def _refreshed_snapshot_check(
    initial_check: Mapping[str, Any],
    recheck_issues: Sequence[str],
    second_snapshot: BrokerSnapshot | None,
    first_snapshot: BrokerSnapshot,
) -> dict[str, Any]:
    if second_snapshot is None or "RECHECK_FAILED" in recheck_issues:
        observed = first_snapshot.funds.observed_at
        refreshed = _invalidated_cash(initial_check["cash"], recheck_issues, observed)
        new_check = _replace_cash_check(initial_check, refreshed)
        return _with_recheck_entry(new_check, recheck_issues, observed)
    second_cash = verify_delivery_cash(second_snapshot.funds)
    observed = second_snapshot.funds.observed_at
    if recheck_issues or second_cash["blockers"]:
        codes = sorted(set(recheck_issues) | set(second_cash["blockers"]))
        refreshed = _invalidated_cash(second_cash, codes, observed)
    else:
        refreshed = second_cash
    new_check = _replace_cash_check(initial_check, refreshed)
    if recheck_issues:
        new_check = _with_recheck_entry(new_check, recheck_issues, observed)
    return new_check


def _recheck_blockers(  # noqa: C901
    snapshot: BrokerSnapshot,
    evidence: MarketEvidence,
    second_snapshot: BrokerSnapshot,
    second_evidence: MarketEvidence,
    *,
    required_symbols: set[str],
    admit_recovered_reference: bool = False,
    accept_warning_only_action_coverage: bool = False,
) -> list[str]:
    """Separate economic/identity state equality from observation timestamps.

    A refreshed read may carry newer observation and quote timestamps while the
    identity, provenance, ordering, economics and expiry state stay equal.  Any
    economic/provenance change, stale second observation or clock rollback fails
    closed.
    """
    blockers: list[str] = []
    first_obs = _now_aware(snapshot.observed_at, "snapshot observed_at")
    first_time = _now_aware(evidence.request_time, "evidence request time")
    try:
        second_obs = _now_aware(
            second_snapshot.observed_at, "recheck snapshot observed_at"
        )
    except ReadinessError:
        blockers.append("RECHECK_OBSERVATION_INVALID")
        second_obs = None
    try:
        second_time = _now_aware(
            second_evidence.request_time, "recheck evidence request_time"
        )
    except ReadinessError:
        blockers.append("RECHECK_OBSERVATION_INVALID")
        second_time = None
    if (
        second_snapshot.state_digest() != snapshot.state_digest()
        or second_evidence.state_digest() != evidence.state_digest()
    ):
        blockers.append("EVIDENCE_CHANGED_DURING_CALCULATION")
    first_funds = None
    if snapshot.funds.observed_at:
        try:
            first_funds = _iso_parse(
                str(snapshot.funds.observed_at), "funds observed_at"
            )
        except ReadinessError:
            first_funds = None
    second_funds = None
    if second_snapshot.funds.observed_at:
        try:
            second_funds = _iso_parse(
                str(second_snapshot.funds.observed_at), "recheck funds observed_at"
            )
        except ReadinessError:
            blockers.append("FUNDS_OBSERVATION_TIME_INVALID")
    else:
        blockers.append("FUNDS_OBSERVATION_TIME_MISSING")
    if second_obs is not None and second_obs < first_obs:
        blockers.append("RECHECK_CLOCK_ROLLBACK")
    if (
        first_funds is not None
        and second_funds is not None
        and second_funds < first_funds
    ):
        blockers.append("RECHECK_CLOCK_ROLLBACK")
    if second_time is not None:
        if second_time < first_time:
            blockers.append("RECHECK_CLOCK_ROLLBACK")
        if second_time.astimezone(IST).date() != first_time.astimezone(IST).date():
            blockers.append("RECHECK_DAY_CHANGED")
    first_quotes = evidence.quotes or {}
    for symbol, second_quote in (second_evidence.quotes or {}).items():
        first_quote = first_quotes.get(symbol)
        if first_quote is None:
            continue
        try:
            first_quoted = _now_aware(
                getattr(first_quote, "quoted_at", None), "quote quoted_at"
            )
            first_retrieved = _now_aware(
                getattr(first_quote, "retrieved_at", None), "quote retrieved_at"
            )
            first_last = _now_aware(
                getattr(first_quote, "last_traded_at", None), "quote last_traded_at"
            )
            second_quoted = _now_aware(
                getattr(second_quote, "quoted_at", None), "recheck quote quoted_at"
            )
            second_retrieved = _now_aware(
                getattr(second_quote, "retrieved_at", None),
                "recheck quote retrieved_at",
            )
            second_last = _now_aware(
                getattr(second_quote, "last_traded_at", None),
                "recheck quote last_traded_at",
            )
        except ReadinessError:
            blockers.append("RECHECK_OBSERVATION_INVALID")
            continue
        if (
            second_quoted < first_quoted
            or second_retrieved < first_retrieved
            or second_last < first_last
        ):
            blockers.append("RECHECK_CLOCK_ROLLBACK")
    if second_obs is not None and second_time is not None:
        if second_obs > second_time + timedelta(seconds=1):
            blockers.append("ACCOUNT_OBSERVATION_IN_FUTURE")
        elif second_obs.astimezone(IST).date() != second_time.astimezone(
            IST
        ).date() or (
            second_evidence.market_state == "OPEN"
            and second_time - second_obs > QUOTE_MAX_AGE
        ):
            blockers.append("ACCOUNT_SNAPSHOT_STALE")
    if second_funds is not None and second_time is not None:
        if second_funds > second_time + timedelta(seconds=1):
            blockers.append("FUNDS_OBSERVATION_IN_FUTURE")
        elif second_funds.astimezone(IST).date() != second_time.astimezone(
            IST
        ).date() or (
            second_evidence.market_state == "OPEN"
            and second_time - second_funds > QUOTE_MAX_AGE
        ):
            blockers.append("ACCOUNT_FUNDS_STALE")
    if second_time is not None:
        if (
            second_evidence.market_state == "PREOPEN"
            and second_evidence.current_session_open is not None
            and second_time >= second_evidence.current_session_open
        ):
            blockers.append("PREOPEN_EXPIRED_AT_OPEN")
        if (
            second_evidence.market_state == "OPEN"
            and second_evidence.current_session_close is not None
            and second_time >= second_evidence.current_session_close
        ):
            blockers.append("SESSION_BOUNDARY_CHANGED")
    try:
        second_market = verify_market_evidence(
            second_evidence,
            required_symbols=required_symbols,
            admit_recovered_reference=admit_recovered_reference,
            accept_warning_only_action_coverage=accept_warning_only_action_coverage,
        )
    except ReadinessError:
        blockers.append("RECHECK_OBSERVATION_INVALID")
    else:
        blockers.extend(second_market["blockers"])
    blockers.extend(verify_delivery_cash(second_snapshot.funds)["blockers"])
    return sorted(set(blockers))


def run_review(  # noqa: C901
    ledger: Mapping[str, Any],
    snapshot: BrokerSnapshot,
    evidence: MarketEvidence,
    *,
    request_time: datetime,
    cost_bps: int = 25,
    recheck: Callable[[], tuple[BrokerSnapshot, MarketEvidence]] | None = None,
    action_coverage: Mapping[str, Any] | None = None,
    admit_recovered_reference: bool = False,
    accept_warning_only_action_coverage: bool = False,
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
    if snapshot.funds.observed_at:
        try:
            funds_observed = _iso_parse(
                str(snapshot.funds.observed_at), "funds observed_at"
            )
        except ReadinessError:
            request_blockers.append("FUNDS_OBSERVATION_TIME_INVALID")
        else:
            if funds_observed > now + timedelta(seconds=1):
                request_blockers.append("FUNDS_OBSERVATION_IN_FUTURE")
            elif funds_observed.astimezone(IST).date() != now.astimezone(
                IST
            ).date() or (
                evidence.market_state == "OPEN" and now - funds_observed > QUOTE_MAX_AGE
            ):
                request_blockers.append("ACCOUNT_FUNDS_STALE")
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
    base_required = frozenset(required_symbols)
    if action_coverage is not None:
        evidence = apply_action_coverage(
            evidence,
            action_coverage,
            required_symbols=required_symbols
            | _coverage_required_symbols(ledger, snapshot, reconcile),
            ledger_symbols=required_symbols,
        )
        if recheck is not None:
            original_recheck = recheck

            def wrapped_recheck() -> tuple[BrokerSnapshot, MarketEvidence]:
                snap2, ev2 = original_recheck()
                rec2 = reconcile_ledger_to_snapshot(ledger, snap2)
                return snap2, apply_action_coverage(
                    ev2,
                    action_coverage,
                    required_symbols=base_required
                    | _coverage_required_symbols(ledger, snap2, rec2),
                    ledger_symbols=base_required,
                )

            recheck = wrapped_recheck
    market = verify_market_evidence(
        evidence,
        required_symbols=required_symbols,
        admit_recovered_reference=admit_recovered_reference,
        accept_warning_only_action_coverage=accept_warning_only_action_coverage,
    )
    blockers = sorted(
        set(request_blockers) | set(reconcile["blockers"]) | set(market["blockers"])
    )
    if recheck is None:
        blockers.append("RECHECK_REQUIRED")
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
        accepted_statuses = {"VERIFIED_ABSENCE"}
        if accept_warning_only_action_coverage:
            accepted_statuses.add("WARNINGS_ONLY_ACCEPTED")
        veto = {
            symbol
            for symbol in set(holdings) | set(scan.shortlist)
            if (action_rows.get(symbol) or {}).get("status") not in accepted_statuses
        }
        pending_buys: Counter[str] = Counter()
        pending_sells: Counter[str] = Counter()
        for order in ledger.get("orders", []):
            if order.get("allocation") != active_key or order.get("status") not in {
                "ACKNOWLEDGED",
                "UNKNOWN",
                "PARTIALLY_FILLED",
            }:
                continue
            remaining = int(order.get("quantity", 0)) - int(
                order.get("filled_shares", 0)
            )
            if remaining > 0:
                target_counter = (
                    pending_buys if order.get("side") == "BUY" else pending_sells
                )
                target_counter[str(order.get("symbol"))] += remaining
        total_equity = sum(
            int(ledger["allocations"][key]["cash_paise"]) for key in PHASE_KEYS
        )
        issuer_by_symbol: dict[str, str] = {}
        industry_by_symbol: dict[str, str] = {}
        for symbol, security in scan.securities.items():
            issuer_by_symbol[symbol] = str(issuer_key(security.isin) or "")
            industry_by_symbol[symbol] = security.industry
        other_issuer_value: Counter[str] = Counter()
        other_sector_value: Counter[str] = Counter()
        for lot in ledger.get("strategy_lots", []):
            close = scan.closes_paise.get(str(lot.get("symbol")), 0)
            total_equity += int(lot.get("shares", 0)) * int(close)
            if lot.get("allocation") == active_key:
                continue
            issuer = issuer_by_symbol.get(str(lot.get("symbol")), "")
            industry = industry_by_symbol.get(str(lot.get("symbol")), "")
            if issuer:
                other_issuer_value[issuer] += int(lot.get("shares", 0)) * int(close)
            if industry:
                other_sector_value[industry] += int(lot.get("shares", 0)) * int(close)
        for lot in ledger.get("external_holdings", []):
            symbol = str(lot.get("symbol"))
            close = scan.closes_paise.get(symbol, 0)
            total_equity += int(lot.get("shares", 0)) * int(close)
            issuer = issuer_by_symbol.get(symbol) or str(
                issuer_key(lot.get("isin")) or ""
            )
            industry = industry_by_symbol.get(symbol, "")
            if issuer:
                other_issuer_value[issuer] += int(lot.get("shares", 0)) * int(close)
            if industry:
                other_sector_value[industry] += int(lot.get("shares", 0)) * int(close)
        for order in ledger.get("orders", []):
            if (
                order.get("allocation") == active_key
                or order.get("side") != "BUY"
                or order.get("status")
                not in {"ACKNOWLEDGED", "UNKNOWN", "PARTIALLY_FILLED"}
            ):
                continue
            remaining = int(order.get("quantity", 0)) - int(
                order.get("filled_shares", 0)
            )
            if remaining <= 0:
                continue
            symbol = str(order.get("symbol"))
            close = scan.closes_paise.get(symbol, 0)
            issuer = issuer_by_symbol.get(symbol, "")
            industry = industry_by_symbol.get(symbol, "")
            if issuer:
                other_issuer_value[issuer] += remaining * int(close)
            if industry:
                other_sector_value[industry] += remaining * int(close)
        concentration = {
            "total_equity_paise": total_equity,
            "issuer_by_symbol": issuer_by_symbol,
            "industry_by_symbol": industry_by_symbol,
            "other_issuer_value_paise": dict(other_issuer_value),
            "other_sector_value_paise": dict(other_sector_value),
        }
        try:
            target_info = selective_targets(
                scan=scan,
                holdings_by_symbol=holdings,
                veto=veto,
                cost_bps=cost_bps,
                exchange_sessions=evidence.exchange_sessions,
                strict_calendar=True,
                admit_recovered_reference=admit_recovered_reference,
            )
            plan = plan_active_allocation(
                allocation=active_key,
                strategy_holdings=holdings,
                cash_paise=int(active_book["cash_paise"]),
                reserved_cash_paise=int(active_book.get("reservations_paise", 0)),
                pending_buys=dict(pending_buys),
                pending_sells=dict(pending_sells),
                settled_sellable_by_symbol={
                    symbol: min(
                        int(row.get("settled_shares", 0)),
                        int(
                            _ledger_settled_strategy_holdings_for(
                                ledger, active_key
                            ).get(symbol, 0)
                        ),
                    )
                    for symbol, row in reconcile["snapshot_check"][
                        "holdings_by_symbol"
                    ].items()
                },
                concentration=concentration,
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
    initial_reconcile_blockers = set(reconcile["blockers"])
    initial_snapshot_check = reconcile["snapshot_check"]
    non_cash_reconcile_blockers = sorted(
        initial_reconcile_blockers - set(initial_snapshot_check["blockers"])
    )
    if recheck is not None:
        recheck_issues: list[str] = []
        second_snapshot: BrokerSnapshot | None = None
        try:
            second_snapshot, second_evidence = recheck()
        except ReadinessError as exc:
            recheck_issues = sorted({"RECHECK_FAILED", f"RECHECK_FAILED_{exc.code}"})
            if exc.code == "OWNER_ATTESTATION_CHANGED":
                recheck_issues = sorted({*recheck_issues, "OWNER_ATTESTATION_CHANGED"})
            blockers.extend(recheck_issues)
        except Exception:  # noqa: BLE001 - recheck boundary must fail closed
            recheck_issues = ["RECHECK_FAILED"]
            blockers.append("RECHECK_FAILED")
            second_snapshot = None
        else:
            recheck_issues = _recheck_blockers(
                snapshot,
                evidence,
                second_snapshot,
                second_evidence,
                required_symbols=required_symbols,
                admit_recovered_reference=admit_recovered_reference,
                accept_warning_only_action_coverage=(
                    accept_warning_only_action_coverage
                ),
            )
            blockers.extend(recheck_issues)
        if second_snapshot is not None:
            try:
                second_reconcile = reconcile_ledger_to_snapshot(ledger, second_snapshot)
            except Exception:  # noqa: BLE001 - malformed refresh must block, not crash
                recheck_issues = sorted(
                    set(recheck_issues) | {"RECHECK_OBSERVATION_INVALID"}
                )
                blockers.extend(recheck_issues)
                new_check = _refreshed_snapshot_check(
                    initial_snapshot_check, recheck_issues, None, snapshot
                )
                reconcile["snapshot_check"] = new_check
                blockers = [
                    code for code in blockers if code not in initial_reconcile_blockers
                ]
                blockers.extend(non_cash_reconcile_blockers)
                blockers.extend(new_check["blockers"])
                blockers.extend(recheck_issues)
            else:
                second_check = second_reconcile["snapshot_check"]
                new_check = _refreshed_snapshot_check(
                    second_check, recheck_issues, second_snapshot, snapshot
                )
                extra_ledger_blockers = set(second_reconcile["blockers"]) - set(
                    second_check["blockers"]
                )
                second_reconcile["snapshot_check"] = new_check
                reconcile_blockers = sorted(
                    extra_ledger_blockers | set(new_check["blockers"])
                )
                second_reconcile["blockers"] = reconcile_blockers
                second_reconcile["status"] = (
                    "VERIFIED" if not reconcile_blockers else "BLOCKED"
                )
                reconcile = second_reconcile
                blockers = [
                    code for code in blockers if code not in initial_reconcile_blockers
                ]
                blockers.extend(reconcile["blockers"])
                blockers.extend(recheck_issues)
        else:
            new_check = _refreshed_snapshot_check(
                initial_snapshot_check, recheck_issues, None, snapshot
            )
            reconcile["snapshot_check"] = new_check
            blockers = [
                code for code in blockers if code not in initial_reconcile_blockers
            ]
            blockers.extend(non_cash_reconcile_blockers)
            blockers.extend(new_check["blockers"])
            blockers.extend(recheck_issues)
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
    if not blockers and (
        allocation_phase is None or target_info is None or plan is None
    ):
        blockers.append("ALLOCATION_PLAN_NOT_COMPUTED")
        reconcile["blockers"] = sorted(
            set(reconcile["blockers"]) | {"ALLOCATION_PLAN_NOT_COMPUTED"}
        )
        reconcile["status"] = "BLOCKED"
        reconcile["snapshot_check"]["checklist"] = [
            *reconcile["snapshot_check"].get("checklist", []),
            _evidence_entry(
                "allocation_plan",
                "BLOCKED",
                source="Rotation-4 review calculation",
                observed_at=snapshot.funds.observed_at,
                effect="a verified review requires reconciliation and allocation planning against the final snapshot",
                resolution="retry from fresh valid account and evidence reads",
                cause="ALLOCATION_PLAN_NOT_COMPUTED",
                minimum_evidence=(
                    "Fresh complete account and evidence reads with valid observation "
                    "timestamps so reconciliation and allocation planning both run"
                ),
            ),
        ]
    blockers = sorted(set(blockers))
    blocked = bool(blockers)
    owner_attestation_active = _owner_attestation_provenance_active(snapshot.funds)
    owner_attestation_summary = _owner_attestation_report_summary(snapshot.funds)
    owner_attestation_warnings = _owner_attestation_warnings(
        snapshot.funds, action_rows
    )
    if blocked:
        assessment_status = "BLOCKED"
    elif owner_attestation_active:
        assessment_status = "OWNER_ATTESTED_REVIEW"
    else:
        assessment_status = "VERIFIED_REVIEW"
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
            active_unsettled = sum(
                int(lot.get("unsettled_shares", 0))
                for lot in ledger.get("strategy_lots", [])
                if lot.get("allocation") == allocation_key
                and lot.get("symbol") == symbol
            )
            active_settled = max(0, int(row.get("held_shares", 0)) - active_unsettled)
            broker_settled = int(
                (
                    reconcile["snapshot_check"]["holdings_by_symbol"].get(symbol) or {}
                ).get("settled_shares", 0)
            )
            row_report = {
                **row,
                "symbol": symbol,
                "settled_shares": active_settled,
                "unsettled_shares": active_unsettled,
                "sellable_shares": max(
                    0,
                    min(active_settled, broker_settled)
                    - int(row.get("pending_sell_shares", 0)),
                ),
                "exchange": security.exchange if security else "NSE",
                "isin": security.isin if security else None,
                "industry": security.industry if security else None,
                "ownership": "STRATEGY",
                "ledger_origins": origins,
                "simulated_ledger_component": "reconciled_fill" in origins,
                "status": "SIMULATED"
                if "reconciled_fill" in origins
                and "manual_strategy_trade" not in origins
                else "VERIFIED"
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
                "action": "NOT_ASSESSED",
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
        "pricing_basis": _pricing_basis(evidence, market.get("quote_rows", {})),
        "freshness": "FRESH_VERIFIED" if not blocked else "BLOCKED_STALE_OR_INCOMPLETE",
        "research_only": True,
        "live_trading_enabled": False,
        "manual_execution_only": True,
        "orders_submitted": 0,
        "account_id": ledger["account_id"],
        "account_mode": ledger.get("account_mode", "SHARED"),
        "assessment_status": assessment_status,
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
        "recheck_performed": recheck is not None,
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
        "external_gtts": [dict(row) for row in ledger.get("external_gtts", [])],
        "manual_activity": reconcile["manual_activity"],
        "gtt_reconciliation": reconcile["gtt_reconciliation"],
        "order_reconciliation": reconcile["order_reconciliation"],
        "settlement_reconciliation": reconcile["settlement_reconciliation"],
        "unresolved_activity": _build_unresolved_activity(
            ledger,
            reconcile["manual_activity"],
            reconcile["gtt_reconciliation"],
            reconcile["order_reconciliation"],
            reconcile["settlement_reconciliation"],
        ),
        "shortlist_candidates": candidate_rows,
        "off_list_strategy_actions": off_list_actions,
        "manual_entry_table": manual_rows,
        "action_checks": action_rows,
        "quotes": market.get("quote_rows", {}),
        "warnings": sorted(
            set(market.get("warnings", []))
            | set(reconcile["snapshot_check"].get("warnings", []))
            | owner_attestation_warnings
        ),
        "evidence_checklist": [
            *reconcile["snapshot_check"].get("checklist", []),
            *market.get("checklist", []),
        ],
        "simulation": {
            "mode": "SIMULATED_LEDGER_ONLY",
            "orders_submitted": 0,
            "orders_file": None,
            "status": "NOT_SUBMITTED_MANUAL_ONLY",
            "orders": [
                {
                    "row_type": "MANUAL_STRATEGY"
                    if order.get("origin") == "manual_strategy_trade"
                    else "SIMULATED",
                    "origin": order.get("origin", "simulated"),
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
    if evidence.action_coverage is not None:
        report["action_coverage"] = evidence.action_coverage
    if owner_attestation_summary is not None:
        report["owner_attestation"] = owner_attestation_summary
    report["report_digest"] = canonical_digest(report)
    report["review_id"] = report["report_digest"][:16]
    report["status"] = report["assessment_status"]
    return report


def record_review(
    ledger_path: Path,
    review: Mapping[str, Any],
) -> dict[str, Any]:
    """Append review metadata without funding, rotating or rewriting prior reviews."""
    if review.get("schema") != REPORT_SCHEMA:
        raise ReadinessError("REVIEW_SCHEMA_INVALID")
    report_digest = review.get("report_digest")
    recomputed = canonical_digest(
        {
            key: value
            for key, value in review.items()
            if key not in {"report_digest", "review_id", "status"}
        }
    )
    if (
        not isinstance(report_digest, str)
        or report_digest != recomputed
        or review.get("review_id") != report_digest[:16]
    ):
        raise ReadinessError("REVIEW_DIGEST_INVALID")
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
        _write_ledger_unlocked(ledger_path, ledger)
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


def _cell(value: Any) -> str:
    return "-" if value is None else str(value).replace("|", "\\|")


def _gtt_reconciliation_text(report: Mapping[str, Any]) -> list[str]:
    gtt = report.get("gtt_reconciliation")
    if not isinstance(gtt, Mapping):
        return []
    rules = gtt.get("rules")
    if not isinstance(rules, list) or not rules:
        return []
    rows = [
        [
            _cell(row.get("rule_id")),
            _cell(row.get("symbol")),
            _cell(row.get("side")),
            _cell(row.get("ledger_status")),
            _cell(row.get("broker_status")),
            _cell(row.get("quantity")),
            _cell(row.get("classification")),
            _cell(row.get("child_order_id")),
        ]
        for row in rules
        if isinstance(row, Mapping)
    ]
    return [
        "## GTT reconciliation",
        _table(
            [
                "Rule",
                "Symbol",
                "Side",
                "Ledger status",
                "Broker status",
                "Qty",
                "Classification",
                "Child order",
            ],
            rows,
        ),
        "",
    ]


def _pending_order_text(report: Mapping[str, Any]) -> list[str]:
    order_reconciliation = report.get("order_reconciliation")
    if not isinstance(order_reconciliation, Mapping):
        return []
    pending_orders = order_reconciliation.get("pending_orders")
    if not isinstance(pending_orders, list) or not pending_orders:
        return []
    rows = [
        [
            _cell(row.get("order_id")),
            _cell(row.get("allocation")),
            _cell(row.get("symbol")),
            _cell(row.get("side")),
            _cell(row.get("ledger_status")),
            _cell(row.get("broker_status")),
            _cell(row.get("ledger_filled_shares")),
            _cell(row.get("broker_filled_quantity")),
            _cell(row.get("classification")),
        ]
        for row in pending_orders
        if isinstance(row, Mapping)
    ]
    return [
        "## Pending real strategy order reconciliation",
        _table(
            [
                "Order ID",
                "Allocation",
                "Symbol",
                "Side",
                "Ledger status",
                "Broker status",
                "Ledger filled",
                "Broker filled",
                "Classification",
            ],
            rows,
        ),
        "",
    ]


def _resolution_paths_text(row: Mapping[str, Any]) -> str:
    paths = row.get("resolution_paths", [])
    if not isinstance(paths, list):
        return "-"
    text = "; ".join(str(path) for path in paths if isinstance(path, str))
    return _cell(text) if text else "-"


def _unresolved_activity_text(report: Mapping[str, Any]) -> list[str]:
    unresolved = report.get("unresolved_activity")
    if not isinstance(unresolved, Mapping):
        return []
    if unresolved.get("has_unresolved") is not True:
        return []
    ambiguous = unresolved.get("ambiguous_fills")
    ambiguous_list = ambiguous if isinstance(ambiguous, list) else []
    lines = ["## Unresolved activity and ambiguous fills"]
    lines.append(
        _table(
            ["Metric", "Count"],
            [
                ["ambiguous_fills", str(len(ambiguous_list))],
                [
                    "unresolved_order_count",
                    _cell(unresolved.get("unresolved_order_count")),
                ],
                ["unresolved_gtt_count", _cell(unresolved.get("unresolved_gtt_count"))],
                ["pending_sale_count", _cell(unresolved.get("pending_sale_count"))],
                [
                    "unsettled_strategy_shares_total",
                    _cell(unresolved.get("unsettled_strategy_shares_total")),
                ],
            ],
        )
    )
    if ambiguous_list:
        rows = [
            [
                _cell(row.get("trade_id")),
                _cell(row.get("order_id")),
                _cell(row.get("symbol")),
                _cell(row.get("side")),
                _cell(row.get("quantity")),
                _cell(row.get("classification")),
                _resolution_paths_text(row),
            ]
            for row in ambiguous_list
            if isinstance(row, Mapping)
        ]
        lines.append(
            _table(
                [
                    "Trade ID",
                    "Order ID",
                    "Symbol",
                    "Side",
                    "Qty",
                    "Class",
                    "Resolution",
                ],
                rows,
            )
        )
    lines.append("")
    return lines


def _phase14_text_sections(report: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    lines.extend(_gtt_reconciliation_text(report))
    lines.extend(_pending_order_text(report))
    lines.extend(_unresolved_activity_text(report))
    return lines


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
        f"Active allocation: {report.get('active_allocation')}  Cost scenario: {report.get('cost_scenario_bps')} bps  Recheck: {report.get('recheck_performed')}  "
        f"Account observed: {report.get('account_observed_at')}  Evidence cutoff: {report.get('evidence_cutoff')}"
    )
    sections.append(f"Ranking receipt: {report.get('ranking_receipt')}")
    sections.append("")
    if report.get("blockers"):
        sections.append("Blockers: " + ", ".join(report["blockers"]))
    cash = report.get("cash", {})
    verified_cash = cash.get("verified_cash") or {}
    sections.append(
        f"Verified cash: {format_inr(verified_cash.get('usable_paise'))}; "
        f"headline buying power: {format_inr(verified_cash.get('headline_buying_power_paise'))}; "
        f"withdrawable: {format_inr(verified_cash.get('withdrawable_paise'))}; "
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
                _cell(row.get("quantity")),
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
        "Unsettled",
        "Sellable",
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
                _cell(row.get("held_shares")),
                _cell(row.get("target_shares")),
                _cell(row.get("requested_change")),
                _cell(row.get("planned_change")),
                _cell(row.get("unsettled_shares")),
                _cell(row.get("sellable_shares")),
                _cell(row.get("resulting_quantity")),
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
                _cell(row.get("shares")),
                "-",
                "-",
                "-",
                "-",
                "-",
                _cell(row.get("shares")),
                "EXTERNAL_MANAGED",
            ]
        )
    sections.append(_table(headers, rows) if rows else "No holdings.")
    sections.append("")
    manual_activity = report.get("manual_activity")
    if isinstance(manual_activity, Mapping):
        trade_rows = manual_activity.get("trades") or []
        if trade_rows:
            sections.append("## Manual vs strategy trade classification")
            sections.append(
                _table(
                    [
                        "Trade ID",
                        "Order ID",
                        "Symbol",
                        "Side",
                        "Qty",
                        "Classification",
                    ],
                    [
                        [
                            _cell(row.get("trade_id")),
                            _cell(row.get("order_id")),
                            _cell(row.get("symbol")),
                            _cell(row.get("side")),
                            _cell(row.get("quantity")),
                            str(row.get("classification")),
                        ]
                        for row in trade_rows
                        if isinstance(row, Mapping)
                    ],
                )
            )
            sections.append("")
    sections.extend(_phase14_text_sections(report))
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
            _cell(row.get("planned_change")),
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
                _cell(row.get("planned_change")),
                str(row.get("reason")),
            ]
            for row in report["off_list_strategy_actions"]
        ]
        sections.append(
            _table(["Symbol", "Action", "Held", "Planned", "Reason"], off_rows)
        )
        sections.append("")
    if report.get("external_gtts"):
        sections.append(
            "## External/manual GTT instructions (preserved, never modified)"
        )
        gtt_rows = [
            [
                str(row.get("rule_id")),
                str(row.get("symbol")),
                str(row.get("side")),
                str(row.get("status")),
                _cell(row.get("quantity")),
                str(row.get("managed_by")),
            ]
            for row in report["external_gtts"]
        ]
        sections.append(
            _table(
                ["Rule", "Symbol", "Side", "Status", "Qty", "Managed"],
                gtt_rows,
            )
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
        sections.append(
            "## Simulated ledger orders / reconciled manual orders (never submitted to broker)"
        )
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
        for item in report["evidence_checklist"]:
            line = (
                f"- {item.get('check')}: {item.get('status')} ({item.get('source')}); "
                f"{item.get('resolution')}"
            )
            if item.get("cause"):
                line += f" Cause: {item['cause']}."
            if item.get("minimum_evidence"):
                line += f" Minimum dated evidence: {item['minimum_evidence']}."
            sections.append(line)
    if isinstance(report.get("action_coverage"), Mapping):
        action_coverage = report["action_coverage"]
        per_symbol = action_coverage.get("per_symbol")
        coverage_rows: list[list[str]] = []
        if isinstance(per_symbol, Mapping):
            for symbol, row in sorted(per_symbol.items()):
                if not isinstance(row, Mapping):
                    continue
                active_count = row.get("active_events")
                cancelled_count = row.get("cancelled_events")
                coverage_rows.append(
                    [
                        _cell(symbol),
                        _cell(row.get("coverage_outcome")),
                        _cell(row.get("coverage_outcome_detail")),
                        _cell(
                            len(active_count) if isinstance(active_count, list) else 0
                        ),
                        _cell(
                            len(cancelled_count)
                            if isinstance(cancelled_count, list)
                            else 0
                        ),
                        _cell(row.get("verified_absence")),
                    ]
                )
        sections.append("## Corporate action coverage")
        sections.append(
            f"Window: {action_coverage.get('window_from')}.."
            f"{action_coverage.get('window_through')}"
        )
        sections.append(f"Checked through: {action_coverage.get('checked_through')}")
        sections.append(f"Chain status: {action_coverage.get('chain_status')}")
        sections.append(
            f"All required absence: {action_coverage.get('all_required_absence')}"
        )
        sections.append(
            f"Releases applied: {action_coverage.get('releases_applied')}/"
            f"{action_coverage.get('release_count_total')} "
            f"(excluded after cutoff: {action_coverage.get('excluded_after_cutoff')})"
        )
        sections.append(f"Last watermark: {action_coverage.get('last_watermark')}")
        sections.append(f"Bundle SHA-256: {action_coverage.get('bundle_sha256')}")
        sections.append(f"Contract digest: {action_coverage.get('contract_digest')}")
        sections.append(
            "Counts: " + json.dumps(action_coverage.get("counts", {}), sort_keys=True)
        )
        sections.append(
            _table(
                [
                    "Symbol",
                    "Outcome",
                    "Detail",
                    "Active events",
                    "Cancelled events",
                    "Verified absence",
                ],
                coverage_rows,
            )
        )
        sections.append("")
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


def _decimal_paise(value: Any, label: str, *, allow_negative: bool = False) -> int:
    try:
        amount = Decimal(str(value))
    except Exception as exc:
        raise ReadinessError("INVALID_BROKER_AMOUNT", label) from exc
    if not amount.is_finite() or (amount < 0 and not allow_negative):
        raise ReadinessError("INVALID_BROKER_AMOUNT", label)
    with localcontext() as context:
        context.prec = max(60, len(amount.as_tuple().digits) + 10)
        paise = amount * 100
    if paise != paise.to_integral_value():
        raise ReadinessError("FRACTIONAL_PAISE_IN_BROKER_AMOUNT", label)
    return int(paise)


def _decimal_average_paise(value: Any, label: str) -> int | Decimal:
    """Preserve fractional paise for informational average fill prices."""
    try:
        amount = Decimal(str(value))
    except Exception as exc:
        raise ReadinessError("INVALID_BROKER_AMOUNT", label) from exc
    if not amount.is_finite() or amount < 0:
        raise ReadinessError("INVALID_BROKER_AMOUNT", label)
    with localcontext() as context:
        context.prec = max(60, len(amount.as_tuple().digits) + 10)
        paise = amount * 100
    if paise == paise.to_integral_value():
        return int(paise)
    return paise


def _adapter_rms_fields(  # noqa: C901
    funds_evidence: Any,
) -> dict[str, tuple[str, int | None]] | None:
    if not hasattr(funds_evidence, "field_states"):
        return None
    invalid_mapping = dict.fromkeys(_RMS_FIELD_NAMES, ("INVALID", None))
    raw_states = getattr(funds_evidence, "field_states", None)
    if not isinstance(raw_states, (tuple, list)) or not raw_states:
        return invalid_mapping
    states: dict[str, str] = {}
    for item in raw_states:
        if (
            not isinstance(item, (tuple, list))
            or len(item) != 2
            or not isinstance(item[0], str)
            or not isinstance(item[1], str)
        ):
            return invalid_mapping
        states[item[0]] = item[1]
    if not states:
        return invalid_mapping
    mapping: dict[str, tuple[str, int | None]] = {}
    for field in _RMS_FIELD_NAMES:
        status = states.get(field, "MISSING")
        if status not in {"PRESENT", "MISSING", "NULL", "BLANK", "INVALID"}:
            status = "INVALID"
        if status != "PRESENT":
            mapping[field] = (status, None)
            continue
        value = getattr(funds_evidence, _RMS_FIELD_ATTRS[field], None)
        if value is None:
            mapping[field] = ("INVALID", None)
            continue
        try:
            mapping[field] = (
                "PRESENT",
                _decimal_paise(value, f"RMS {field}", allow_negative=True),
            )
        except ReadinessError:
            mapping[field] = ("INVALID", None)
    return mapping


def snapshot_from_angel_one_client(  # noqa: C901
    client: Any,
    *,
    account_id: str,
    observed_at: datetime,
    expected_account_id: str | None = None,
    payout_status: str | None = None,
    payout_resolved: bool = False,
    payout_reference: str | None = None,
    statement_reference: str | None = None,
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
        rms_fields = _adapter_rms_fields(funds_evidence)

        def bridge_paise(value: Any, label: str) -> int | None:
            if value is None:
                if rms_fields is None:
                    raise PortfolioError("MALFORMED_RESPONSE", f"{label} is invalid")
                return None
            try:
                return _decimal_paise(value, label, allow_negative=True)
            except ReadinessError:
                if rms_fields is None:
                    raise PortfolioError(
                        "MALFORMED_RESPONSE", f"{label} is invalid"
                    ) from None
                return None

        available = bridge_paise(funds_evidence.available, "available")
        net = bridge_paise(funds_evidence.net, "net")
        payout_value = funds_evidence.payout
        if payout_value is None:
            utilised = None
            status = payout_status or "UNKNOWN"
        else:
            utilised = bridge_paise(payout_value, "payout")
            status = payout_status or ("NONE" if utilised in (0, None) else "UNKNOWN")
    except PortfolioError as exc:
        available = net = None
        utilised = None
        status = "UNKNOWN"
        rms_fields = None
        funds = FundsSnapshot(provider_status="FAILED", failure_code=exc.code)
    else:
        collateral = 0
        if rms_fields is not None:
            entry = rms_fields.get("collateral")
            if (
                isinstance(entry, tuple)
                and entry[0] == "PRESENT"
                and type(entry[1]) is int
                and entry[1] >= 0
            ):
                collateral = entry[1]
        funds = FundsSnapshot(
            provider_status="OK",
            available_paise=available,
            net_paise=net,
            utilised_payout_paise=utilised,
            payout_status=status,
            payout_resolved=payout_resolved,
            payout_reference=payout_reference,
            collateral_paise=collateral,
            statement_reference=statement_reference,
            semantics=funds_semantics,
            observed_at=observed.isoformat(),
            rms_fields=rms_fields,
        )

    def section(
        name: str, reader: Callable[[], Any], mapper: Callable[[Any], dict[str, Any]]
    ):
        try:
            snapshot = reader()
            rows = tuple(mapper(row) for row in snapshot.rows)
            limitations = tuple(
                str(item) for item in getattr(snapshot, "limitations", ())
            )
            truncated = any("TRUNCATED" in item for item in limitations)
            nonfatal = tuple(item for item in limitations if "TRUNCATED" not in item)
            if truncated:
                return SectionRead(
                    status="TRUNCATED",
                    rows=rows,
                    limitation=",".join(limitations),
                    limitations=nonfatal,
                )
            return SectionRead(
                status="CONFIRMED_EMPTY" if not rows else "OK",
                rows=rows,
                limitations=nonfatal,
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

    def optional_whole(value: Any, label: str, *, positive: bool = False) -> int | None:
        if value is None:
            return None
        return whole_quantity(value, label, positive=positive)

    def optional_paise(value: Any, label: str) -> int | None:
        if value is None:
            return None
        return _decimal_paise(value, label)

    def optional_average_paise(value: Any, label: str) -> int | Decimal | None:
        if value is None:
            return None
        return _decimal_average_paise(value, label)

    def optional_text(value: Any) -> str | None:
        if value is None:
            return None
        text = value if isinstance(value, str) else str(value)
        return text if text.strip() else None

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
            "symbol_token": optional_text(getattr(row, "symbol_token", None)),
            "product_type": optional_text(getattr(row, "product_type", None)),
            "instrument_type": optional_text(getattr(row, "instrument_type", None)),
            "reported_at": optional_text(getattr(row, "reported_at", None)),
        },
    )
    orders = section(
        "orders",
        client.orders,
        lambda row: {
            "order_id": row.order_id,
            "exchange_order_id": optional_text(getattr(row, "exchange_order_id", None)),
            "trade_order_id": optional_text(getattr(row, "trade_order_id", None)),
            "parent_order_id": optional_text(getattr(row, "parent_order_id", None)),
            "symbol": norm_symbol(row.symbol),
            "exchange": getattr(row, "exchange", None),
            "symbol_token": optional_text(getattr(row, "symbol_token", None)),
            "side": row.side,
            "order_type": optional_text(getattr(row, "order_type", None)),
            "product_type": optional_text(getattr(row, "product_type", None)),
            "variety": optional_text(getattr(row, "variety", None)),
            "status": row.status,
            "status_message": optional_text(getattr(row, "status_message", None)),
            "quantity": whole_quantity(row.quantity, "order quantity"),
            "filled_quantity": whole_quantity(
                row.filled_quantity, "order filled quantity"
            ),
            "pending_quantity": whole_quantity(
                row.pending_quantity, "order pending quantity"
            ),
            "price_paise": _decimal_paise(getattr(row, "price", 0), "order price"),
            "trigger_price_paise": optional_paise(
                getattr(row, "trigger_price", None), "order trigger price"
            ),
            "average_fill_price_paise": optional_average_paise(
                getattr(row, "average_fill_price", None), "order average fill price"
            ),
            "reported_at": optional_text(getattr(row, "reported_at", None)),
        },
    )
    trades = section(
        "trades",
        client.trades,
        lambda row: {
            "trade_id": row.trade_id,
            "order_id": row.order_id,
            "symbol": norm_symbol(row.symbol),
            "exchange": getattr(row, "exchange", None),
            "symbol_token": optional_text(getattr(row, "symbol_token", None)),
            "side": row.side,
            "product_type": optional_text(getattr(row, "product_type", None)),
            "quantity": whole_quantity(row.quantity, "trade quantity"),
            "price_paise": _decimal_paise(row.price, "trade price"),
            "trade_value_paise": optional_paise(
                getattr(row, "trade_value", None), "trade value"
            ),
            "reported_at": optional_text(getattr(row, "reported_at", None)),
        },
    )
    gtts = section(
        "gtts",
        getattr(client, "checked_gtt_rules", None) or client.gtt_rules,
        lambda row: {
            "rule_id": row.rule_id,
            "symbol": norm_symbol(row.symbol),
            "exchange": getattr(row, "exchange", None),
            "symbol_token": optional_text(getattr(row, "symbol_token", None)),
            "side": row.side,
            "product_type": optional_text(getattr(row, "product_type", None)),
            "gtt_type": optional_text(getattr(row, "gtt_type", None)),
            "status": row.status,
            "quantity": whole_quantity(row.quantity, "gtt quantity", positive=True),
            "disclosed_quantity": optional_whole(
                getattr(row, "disclosed_quantity", None), "gtt disclosed quantity"
            ),
            "price_paise": optional_paise(getattr(row, "price", None), "gtt price"),
            "trigger_price_paise": optional_paise(
                getattr(row, "trigger_price", None), "gtt trigger price"
            ),
            "stoploss_price_paise": optional_paise(
                getattr(row, "stoploss_price", None), "gtt stoploss price"
            ),
            "stoploss_trigger_price_paise": optional_paise(
                getattr(row, "stoploss_trigger_price", None),
                "gtt stoploss trigger price",
            ),
            "created_at": optional_text(getattr(row, "created_at", None)),
            "updated_at": optional_text(getattr(row, "updated_at", None)),
            "expires_at": optional_text(getattr(row, "expires_at", None)),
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
    statement_reference: str | None = None,
    funds_semantics: Mapping[str, bool] | None = None,
) -> BrokerSnapshot:
    """Use the existing registered read-only Angel One client; never writes orders.

    Run only with authorized private credential injection and no terminal logging.
    """
    try:
        accounts = list_accounts(root)
        if len(accounts) != 1:
            raise ReadinessError("REGISTERED_ACCOUNT_COUNT_INVALID")
        account = accounts[0]
        if (
            expected_account_id is not None
            and account.account_id != expected_account_id
        ):
            raise ReadinessError("ACCOUNT_MISMATCH")
        identity, client = open_connector(account.broker, account.credential_prefix)
        if not identity_matches(
            root, account_id=account.account_id, client_code=identity
        ):
            raise ReadinessError("ACCOUNT_IDENTITY_MISMATCH")
    except PortfolioError as exc:
        raise ReadinessError("BROKER_ACCOUNT_UNAVAILABLE", exc.code) from exc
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
        statement_reference=statement_reference,
        funds_semantics=funds_semantics,
        returned_account_ids=(),
    )


def _validate_private_data_root(root: Path) -> Path:
    root = Path(root)
    if root.is_symlink():
        raise ReadinessError("UNSAFE_DATA_ROOT")
    try:
        info = root.stat()
    except OSError as exc:
        raise ReadinessError("DATA_ROOT_MISSING") from exc
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
        or not root.is_dir()
    ):
        raise ReadinessError("UNSAFE_DATA_ROOT")
    return root


def _read_private_json_input(path: Path, label: str) -> tuple[Any, str, bytes]:
    path = Path(path)
    if path.is_symlink():
        raise ReadinessError("UNSAFE_PRIVATE_INPUT", label)
    _assert_no_symlink_components(path, "UNSAFE_PRIVATE_INPUT")
    try:
        info = path.stat()
    except OSError as exc:
        raise ReadinessError("PRIVATE_INPUT_MISSING", label) from exc
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o777 != 0o600
        or info.st_nlink != 1
        or not 0 < info.st_size <= 2_000_000
    ):
        raise ReadinessError("UNSAFE_PRIVATE_INPUT", label)
    raw = path.read_bytes()
    try:
        return json.loads(raw), hashlib.sha256(raw).hexdigest(), raw
    except (ValueError, UnicodeDecodeError) as exc:
        raise ReadinessError("PRIVATE_INPUT_INVALID", label) from exc


def _resolve_market_session(  # noqa: C901
    root: Path,
    now: datetime,
    *,
    schedules: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Resolve the date-bound market state from verified retained exchange schedules."""
    now = _now_aware(now, "request_time")
    blockers: list[str] = []
    warnings: list[str] = []
    all_schedules = (
        tuple(schedules)
        if schedules is not None
        else research.verified_paper_schedules(root)
    )
    schedules = tuple(row for row in all_schedules if row[0] <= now)
    if not schedules:
        return {
            "market_state": "UNKNOWN",
            "latest_completed_session": None,
            "calendar_verified": False,
            "current_session_open": None,
            "current_session_close": None,
            "exchange_sessions": None,
            "blockers": ["CALENDAR_UNVERIFIED"],
            "warnings": ["NO_RETAINED_EXCHANGE_SCHEDULE"],
        }
    covered_from = min(row[2] for row in schedules)
    covered_to = max(row[3] for row in schedules)
    today = now.astimezone(IST).date()
    end = min(today, covered_to)
    trading_dates: list[date] = []
    gap = False
    if end >= covered_from:
        for ordinal in range(covered_from.toordinal(), end.toordinal() + 1):
            day = date.fromordinal(ordinal)
            fact = research.paper_followup_calendar(root, schedules, day, now)
            status = fact.get("state")
            if status == "TRADING":
                trading_dates.append(day)
            elif status == "CLOSED":
                continue
            else:
                gap = True
                warnings.append(f"CALENDAR_DATE_UNKNOWN:{day.isoformat()}:{status}")
                break
    else:
        gap = True
        warnings.append("CALENDAR_COVERAGE_EMPTY")
    exchange_sessions = (
        tuple(day.isoformat() for day in trading_dates) if not gap else None
    )
    calendar_verified = bool(exchange_sessions) and not gap
    market_state = "UNKNOWN"
    latest: date | None = None
    current_open: datetime | None = None
    current_close: datetime | None = None
    if today > covered_to:
        blockers.append("CALENDAR_UNVERIFIED")
        calendar_verified = False
        warnings.append("CALENDAR_DOES_NOT_COVER_REQUEST_DATE")
    else:
        fact_today = research.paper_followup_calendar(root, schedules, today, now)
        status = fact_today.get("state")
        if status == "TRADING":
            candidate_open = fact_today.get("open")
            candidate_close = fact_today.get("close")
            if (
                not isinstance(candidate_open, datetime)
                or not isinstance(candidate_close, datetime)
                or candidate_open.utcoffset() is None
                or candidate_close.utcoffset() is None
                or candidate_open >= candidate_close
            ):
                blockers.append("CALENDAR_UNVERIFIED")
                calendar_verified = False
                warnings.append("SESSION_BOUNDARIES_INVALID")
            else:
                current_open = candidate_open
                current_close = candidate_close
                if now < current_open:
                    market_state = "PREOPEN"
                elif now < current_close:
                    market_state = "OPEN"
                else:
                    market_state = "AFTER_CLOSE"
                    latest = today
        elif status == "CLOSED":
            market_state = "CLOSED"
        else:
            blockers.append("CALENDAR_UNVERIFIED")
            calendar_verified = False
            warnings.append(f"REQUEST_DATE_CALENDAR_{status}")
    if market_state in {"OPEN", "PREOPEN", "CLOSED"}:
        for offset in range(1, 9):
            day = today - timedelta(days=offset)
            if day < covered_from:
                break
            fact = research.paper_followup_calendar(root, schedules, day, now)
            status = fact.get("state")
            if status == "TRADING":
                latest = day
                break
            if status == "CLOSED":
                continue
            blockers.append("CALENDAR_UNVERIFIED")
            calendar_verified = False
            warnings.append(f"PRIOR_DATE_CALENDAR_{day.isoformat()}:{status}")
            break
    if latest is None and market_state != "UNKNOWN":
        blockers.append("LATEST_COMPLETED_SESSION_UNKNOWN")
        calendar_verified = False
    return {
        "market_state": market_state,
        "latest_completed_session": latest.isoformat() if latest else None,
        "calendar_verified": calendar_verified,
        "current_session_open": current_open,
        "current_session_close": current_close,
        "exchange_sessions": exchange_sessions,
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
    }


def _action_feed_through(  # noqa: C901
    root: Path, first: date, last: date, cutoff: datetime
) -> date | None:
    """Validate retained bounded action receipts and return their covered date."""
    from swing_trading_ai_assistant.historical_evaluation.bounded_actions import (  # noqa: PLC0415
        request_url,
    )
    from swing_trading_ai_assistant.market_data import nse_bhavcopy  # noqa: PLC0415

    if first > last:
        return None
    covered: date | None = None
    for dirname in ("strategy-action-evidence", "strategy-action-veto-only"):
        directory = root / dirname
        if directory.is_symlink() or not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            if path.is_symlink() or path.stat().st_size > 12_000_000:
                continue
            try:
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != path.stem:
                    continue
                document = json.loads(raw)
                manifest = document["manifest"]
                start = date.fromisoformat(manifest["from"])
                end = date.fromisoformat(manifest["through"])
                stamp = datetime.fromisoformat(manifest["retrieved_at"])
                schema = manifest["schema"]
                if schema not in {
                    "nse-bounded-action-response@v1",
                    "nse-prospective-veto-only@v1",
                }:
                    continue
                if manifest["request_url"] != request_url(start, end):
                    continue
                if start > last or end < first:
                    continue
                if stamp.utcoffset() is None or stamp > cutoff:
                    continue
                if schema == "nse-prospective-veto-only@v1":
                    local_today = stamp.astimezone(IST).date()
                    if not (
                        local_today <= start <= end <= local_today + timedelta(days=4)
                    ):
                        continue
                elif stamp.date() < end:
                    continue
                body = base64.b64decode(document["response_base64"], validate=True)
                rows = json.loads(body)
                if (
                    manifest["response_sha256"] != hashlib.sha256(body).hexdigest()
                    or manifest["response_bytes"] != len(body)
                    or not isinstance(rows, list)
                    or len(rows) != manifest["row_count"]
                ):
                    continue
                for row in rows:
                    nse_bhavcopy._parse_session_date(
                        row["exDate"], ("%d-%b-%Y", "%d-%m-%Y")
                    )
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                UnicodeDecodeError,
            ):
                continue
            candidate = min(end, last)
            if covered is None or candidate > covered:
                covered = candidate
    return covered


def _build_real_action_checks(  # noqa: C901
    root: Path,
    securities: Mapping[str, Security],
    required_symbols: set[str],
    now: datetime,
    scan_day: str,
) -> dict[str, ActionCheck]:  # noqa: C901
    """Map retained positive action evidence; never promote it to full coverage."""
    target = now.astimezone(IST).date()
    first = min(_date_parse(scan_day, "scan day"), target)
    feed_through = _action_feed_through(root, first, target, now)
    try:
        notices = research.paper_followup_action_notices(root, first, target, now)
    except (OSError, ValueError, TypeError, KeyError):
        notices = ()
    notice_by_symbol: dict[str, set[str]] = defaultdict(set)
    notice_by_isin: dict[str, set[str]] = defaultdict(set)
    for _digest, terms in notices:
        for day, ticker, isin in terms:
            if not isinstance(day, date) or not first <= day <= target:
                continue
            if isinstance(ticker, str) and ticker:
                notice_by_symbol[ticker.upper()].add(f"NSE_NOTICE:{day.isoformat()}")
            if isinstance(isin, str) and isin:
                notice_by_isin[isin].add(f"NSE_NOTICE:{day.isoformat()}")
    checked_through = (
        target
        if feed_through is not None and feed_through >= target
        else (feed_through or first)
    )
    checks: dict[str, ActionCheck] = {}
    for symbol in sorted(required_symbols):
        security = securities.get(symbol)
        if security is None:
            continue
        events: set[str] = set()
        warnings: set[str] = {
            "ACTION_FEED_COVERAGE_CONTRACT_UNAVAILABLE",
            "RETAINED_ACTION_FEEDS_POSITIVE_ONLY",
        }
        if feed_through is None or feed_through < target:
            warnings.add(
                f"NSE_BOUNDED_ACTION_COVERAGE_STALE:{feed_through.isoformat() if feed_through else 'none'}"
            )
        events.update(notice_by_symbol.get(symbol, set()))
        events.update(notice_by_isin.get(security.isin, set()))
        try:
            snapshots = research.paper_action_snapshots_at(root, security.isin, now)
        except (OSError, ValueError, TypeError):
            snapshots = []
            warnings.add("UPSTOX_ACTION_SNAPSHOT_READ_FAILED")
        if snapshots:
            for _retrieved, _digest, rows in snapshots:
                for event in rows:
                    if first <= event.effective_date <= target:
                        kind = getattr(event.kind, "value", str(event.kind))
                        events.add(
                            f"UPSTOX_ACTION:{event.effective_date.isoformat()}:{kind}"
                        )
        else:
            warnings.add("UPSTOX_ACTION_SNAPSHOT_MISSING")
        has_warning = bool(
            events
            or snapshots
            or notice_by_symbol.get(symbol)
            or notice_by_isin.get(security.isin)
        )
        checks[symbol] = ActionCheck(
            symbol=symbol,
            isin=security.isin,
            coverage="WARNINGS_ONLY" if has_warning else "MISSING",
            checked_through=checked_through.isoformat(),
            events=tuple(sorted(events)),
            warnings=tuple(sorted(warnings)),
        )
    return checks


def _validate_recovered_reference_sessions(
    value: object, end_session: str
) -> tuple[str, ...]:
    if (
        isinstance(value, (str, bytes, bytearray))
        or not isinstance(value, Sequence)
        or len(value) != 252
    ):
        raise ValueError("invalid recovered sessions")
    parsed: list[str] = []
    previous: date | None = None
    for item in value:
        if type(item) is not str:
            raise ValueError("invalid recovered session")
        parsed_date = date.fromisoformat(item)
        if parsed_date.isoformat() != item:
            raise ValueError("invalid recovered session")
        if previous is not None and parsed_date <= previous:
            raise ValueError("invalid recovered session order")
        parsed.append(item)
        previous = parsed_date
    if not parsed or parsed[-1] != end_session:
        raise ValueError("invalid recovered session end")
    return tuple(parsed)


def _validate_recovered_reference_returns(value: object) -> tuple[float, ...]:
    if (
        isinstance(value, (str, bytes, bytearray))
        or not isinstance(value, Sequence)
        or len(value) != 252
    ):
        raise ValueError("invalid recovered returns")
    parsed: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("invalid recovered return")
        try:
            number = float(item)
        except (OverflowError, ValueError):
            raise ValueError("invalid recovered return") from None
        if not isfinite(number) or number <= -1:
            raise ValueError("invalid recovered return")
        parsed.append(number)
    return tuple(parsed)


def _recovered_reference_histories(  # noqa: C901
    root: Path, day: str
) -> tuple[dict[str, ReferenceHistory], list[str]]:
    try:
        day_date = _date_parse(day, "reference session")
        private_root = _validate_private_data_root(root)
        from rotation4_reference_recovery import (  # noqa: PLC0415
            recover_reference_history,
        )

        result = recover_reference_history(private_root)
        if type(result) is not dict:
            raise ValueError("invalid recovered result")
        if result.get("schema") != "rotation4-reference-recovery@v1":
            raise ValueError("invalid recovered schema")
        end_session = result.get("end_session")
        if type(end_session) is not str:
            raise ValueError("invalid recovered end")
        end_date = date.fromisoformat(end_session)
        if end_date.isoformat() != end_session or end_date > day_date:
            raise ValueError("invalid recovered end")
        profiles = result.get("profiles")
        if not isinstance(profiles, Mapping) or set(profiles) != {"0", "25"}:
            raise ValueError("invalid recovered profiles")
        histories: dict[str, ReferenceHistory] = {}
        for source_key, cost_key, extra in (
            ("0", "25", 0),
            ("25", "50", 25),
        ):
            profile = profiles[source_key]
            if not isinstance(profile, Mapping):
                raise ValueError("invalid recovered profile")
            extra_bps = profile.get("extra_bps")
            if type(extra_bps) is not int or extra_bps != extra:
                raise ValueError("invalid recovered extra")
            sessions = _validate_recovered_reference_sessions(
                profile.get("return_sessions"), end_session
            )
            returns = _validate_recovered_reference_returns(profile.get("returns"))
            digest = profile.get("recovered_digest")
            if (
                type(digest) is not str
                or len(digest) != 64
                or any(character not in "0123456789abcdef" for character in digest)
            ):
                raise ValueError("invalid recovered digest")
            histories[cost_key] = ReferenceHistory(
                extra_bps=extra,
                sessions=sessions,
                returns=returns,
                account_receipt=f"recovered:{digest}",
                provenance="RECOVERED_HISTORICAL",
            )
    except Exception:  # noqa: BLE001 - recovery admission boundary fails closed
        return {}, ["REFERENCE_HISTORY_RECOVERED_UNAVAILABLE"]
    return histories, [f"REFERENCE_HISTORY_RECOVERED_ADMITTED:{end_session}"]


def _retained_reference_histories(  # noqa: C901
    root: Path,
    day: str,
    exchange_sessions: Sequence[str] | None,
    now: datetime,
    *,
    admit_recovered_reference: bool = False,
) -> tuple[dict[str, ReferenceHistory], list[str]]:
    def admit_recovered(
        live_histories: dict[str, ReferenceHistory],
        live_warnings: list[str],
    ) -> tuple[dict[str, ReferenceHistory], list[str]]:
        try:
            recovered, recovered_warnings = _recovered_reference_histories(root, day)
            if not isinstance(recovered, dict) or set(recovered) != {"25", "50"}:
                raise ValueError("incomplete recovered histories")
            if not isinstance(recovered_warnings, Sequence) or isinstance(
                recovered_warnings, (str, bytes, bytearray)
            ):
                raise ValueError("invalid recovered warnings")
            return recovered, sorted(set(live_warnings) | set(recovered_warnings))
        except Exception:  # noqa: BLE001 - admission boundary fails closed
            return live_histories, sorted(
                set(live_warnings) | {"REFERENCE_HISTORY_RECOVERED_UNAVAILABLE"}
            )

    warnings: list[str] = []
    prefix = tuple(session for session in (exchange_sessions or ()) if session <= day)
    if len(prefix) < 253:
        warnings.append(f"REFERENCE_HISTORY_EXCHANGE_SESSIONS:{len(prefix)}:NEEDS_253")
        if admit_recovered_reference:
            return admit_recovered({}, warnings)
        return {}, warnings
    needed = prefix[-253:]
    sessions = needed[1:]
    histories: dict[str, ReferenceHistory] = {}
    try:
        import delivery_selective_reference as reference  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - optional import boundary
        warnings.append("REFERENCE_HISTORY_ADAPTER_UNAVAILABLE")
        if admit_recovered_reference:
            return admit_recovered({}, warnings)
        return {}, warnings
    provider = research.NseBhavcopyProvider(storage_root=root)
    for cost_bps, extra in ((25, 0), (50, 25)):
        try:
            verified = reference.history(
                root, _date_parse(day, "reference session"), now, extra
            )
        except (OSError, ValueError, TypeError, KeyError):
            warnings.append(f"REFERENCE_HISTORY_UNAVAILABLE:{extra}")
            continue
        if (
            verified.get("session") != day
            or verified.get("cash_profile") != extra
            or verified.get("returns") != 252
            or not isinstance(verified.get("account_receipt"), str)
            or len(verified["account_receipt"]) < 16
        ):
            warnings.append(f"REFERENCE_HISTORY_INVALID:{extra}")
            continue
        returns: list[float] = []
        previous: float | None = None
        computed = True
        for session in needed:
            path = (
                root
                / "rank-first-delivery-simulation-v1"
                / f"simulation-{session}.json"
            )
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 200_000:
                warnings.append(
                    f"REFERENCE_HISTORY_SIMULATION_MISSING:{session}:{extra}"
                )
                computed = False
                break
            try:
                envelope = json.loads(path.read_bytes())
                decision = envelope["decision"]
                if (
                    decision.get("session") != session
                    or decision.get("cash_profile") != extra
                    or decision.get("profile") != research.PAPER_DAILY_PROFILE
                ):
                    raise ValueError("reference account receipt invalid")
                archive = provider._read_cached_session(
                    _date_parse(session, "reference session")
                )
                if archive is None:
                    raise ValueError("reference archive missing")
                value = reference.value(decision, archive)
                if not isfinite(value) or value <= 0:
                    raise ValueError("reference value invalid")
            except Exception:  # noqa: BLE001 - retained evidence boundary
                warnings.append(f"REFERENCE_HISTORY_UNVERIFIED:{session}:{extra}")
                computed = False
                break
            if previous is not None:
                returns.append(value / previous - 1.0)
            previous = value
        if not computed or len(returns) != 252:
            continue
        try:
            state = reference_volatility_state(returns)
        except ReadinessError:
            state = None
        if state != verified.get("volatility"):
            warnings.append(f"REFERENCE_HISTORY_VOLATILITY_MISMATCH:{extra}")
            continue
        histories[str(cost_bps)] = ReferenceHistory(
            extra_bps=extra,
            sessions=sessions,
            returns=tuple(returns),
            account_receipt=verified["account_receipt"],
        )
    if admit_recovered_reference and set(histories) != {"25", "50"}:
        return admit_recovered(histories, warnings)
    return histories, sorted(set(warnings))


def _valid_quote_status_token(value: object) -> bool:
    return (
        type(value) is str
        and 1 <= len(value) <= 4096
        and all(0x21 <= ord(character) <= 0x7E for character in value)
    )


def _decompress_quote_status_gzip(
    compressed: bytes, *, max_decompressed_bytes: int
) -> bytes:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as archive:
            payload = archive.read(max_decompressed_bytes + 1)
    except (EOFError, gzip.BadGzipFile, zlib.error, OSError, ValueError):
        raise ValueError("invalid quote status gzip") from None
    if len(payload) > max_decompressed_bytes:
        raise ValueError("quote status gzip too large")
    return payload


def _parse_market_status_payload(raw: bytes, now: datetime) -> str:  # noqa: C901
    document = _parse_json_strict(
        raw,
        "INVALID_QUOTE_STATUS_MARKET_STATUS",
        "INVALID_QUOTE_STATUS_MARKET_STATUS",
    )
    if (
        not isinstance(document, dict)
        or set(document) != {"status", "data"}
        or document.get("status") != "success"
    ):
        raise ValueError("invalid market status envelope")
    data = document.get("data")
    if not isinstance(data, dict):
        raise ValueError("invalid market status data")
    data_keys = set(data)
    required_keys = {"exchange", "last_updated", "status"}
    if not required_keys <= data_keys or not data_keys <= required_keys | {
        "cas_eligible_status"
    }:
        raise ValueError("invalid market status data keys")
    if (
        data["exchange"] != "NSE"
        or type(data["status"]) is not str
        or not data["status"]
    ):
        raise ValueError("invalid market status fields")
    last_updated = data["last_updated"]
    if type(last_updated) is not int or last_updated < 0:
        raise ValueError("invalid market status timestamp")
    if "cas_eligible_status" in data:
        cas = data["cas_eligible_status"]
        if (
            not isinstance(cas, dict)
            or set(cas) != {"status", "last_updated"}
            or type(cas["status"]) is not str
            or type(cas["last_updated"]) is not int
        ):
            raise ValueError("invalid market cas status")
    seconds, millis = divmod(last_updated, 1000)
    stamp = datetime.fromtimestamp(seconds, UTC).replace(microsecond=millis * 1000)
    if stamp > now + timedelta(seconds=1):
        raise ValueError("future market status")
    if stamp.astimezone(IST).date() != now.astimezone(IST).date():
        raise ValueError("stale market status")
    return str(data["status"])


def _fetch_quote_status_market_status(
    transport: Any, token_value: str, now: datetime
) -> str:
    url = UPSTOX_MARKET_STATUS_URL
    response = transport.get(
        url,
        {
            "Accept": "application/json",
            "Authorization": f"Bearer {token_value}",
        },
    )
    if (
        response.status_code != 200
        or response.response_url not in {None, url}
        or type(response.body) is not bytes
        or len(response.body) > QUOTE_STATUS_MAX_COMPRESSED_BYTES
    ):
        raise ValueError("market status response invalid")
    return _parse_market_status_payload(response.body, now)


def _read_quote_status_catalog(  # noqa: C901
    transport: Any, url: str, now: datetime
) -> Any:
    from swing_trading_ai_assistant.market_data.instruments import (  # noqa: PLC0415
        InstrumentCatalog,
        InstrumentCatalogPayloadError,
    )

    response = transport.get(url, {"Accept": "application/json"})
    if response.status_code != 200 or response.response_url not in {None, url}:
        raise ValueError("quote status catalog response invalid")
    last_modified_value = response.headers.get_single("Last-Modified")
    if type(last_modified_value) is not str or not last_modified_value.strip():
        raise ValueError("quote status catalog last-modified missing")
    try:
        last_modified = parsedate_to_datetime(last_modified_value)
    except (TypeError, ValueError, IndexError, OverflowError):
        raise ValueError("quote status catalog last-modified invalid") from None
    if last_modified.tzinfo is None or last_modified.utcoffset() is None:
        raise ValueError("quote status catalog last-modified naive")
    if last_modified > now + timedelta(seconds=1):
        raise ValueError("quote status catalog last-modified future")
    if now - last_modified > QUOTE_STATUS_MAX_FILE_AGE:
        raise ValueError("quote status catalog last-modified stale")
    body = response.body
    if type(body) is not bytes or len(body) > QUOTE_STATUS_MAX_COMPRESSED_BYTES:
        raise ValueError("quote status catalog body invalid")
    payload = _decompress_quote_status_gzip(
        body, max_decompressed_bytes=QUOTE_STATUS_MAX_DECOMPRESSED_BYTES
    )
    try:
        catalog = InstrumentCatalog.from_json_bytes(payload)
    except InstrumentCatalogPayloadError:
        raise ValueError("quote status catalog payload invalid") from None
    if not getattr(catalog, "_instruments", ()):
        raise ValueError("quote status catalog empty")
    return catalog


def _classify_quote_status_symbol(  # noqa: C901
    securities: Mapping[str, Security],
    symbol: str,
    bod_catalog: Any,
    suspended_catalog: Any,
) -> str:
    from swing_trading_ai_assistant.market_data.instruments import (  # noqa: PLC0415
        AmbiguousInstrumentError,
        InstrumentNotFoundError,
    )

    try:
        security = securities.get(symbol)
        if (
            type(security) is not Security
            or security.symbol != symbol
            or security.exchange != "NSE"
            or security.series != "EQ"
            or type(security.isin) is not str
            or not valid_isin(security.isin)
        ):
            return "UNVERIFIED"
        criteria = {
            "segment": "NSE_EQ",
            "isin": security.isin,
            "instrument_key": f"NSE_EQ|{security.isin}",
            "symbol": symbol,
            "instrument_type": "EQ",
        }
        try:
            suspended_catalog.resolve(**criteria)
        except InstrumentNotFoundError:
            pass
        except AmbiguousInstrumentError:
            return "UNVERIFIED"
        except Exception:
            return "UNVERIFIED"
        else:
            return "SUSPENDED"
        try:
            bod_catalog.resolve(**criteria)
        except InstrumentNotFoundError:
            return "UNVERIFIED"
        except AmbiguousInstrumentError:
            return "UNVERIFIED"
        except Exception:
            return "UNVERIFIED"
        return "ACTIVE"
    except Exception:
        return "UNVERIFIED"


def _read_public_quote_trading_statuses(  # noqa: C901
    securities: Mapping[str, Security],
    symbols: set[str],
    token: Any,
    now: datetime,
) -> tuple[dict[str, str], set[str]]:
    try:
        requested = list(symbols)
        statuses = dict.fromkeys(requested, "UNVERIFIED")
    except Exception:
        return {}, {"QUOTE_TRADING_STATUS_PROVIDER_UNAVAILABLE"}
    provider_unavailable = "QUOTE_TRADING_STATUS_PROVIDER_UNAVAILABLE"
    try:
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("invalid status clock")
        from swing_trading_ai_assistant.market_data.credentials import (  # noqa: PLC0415
            AccessToken,
        )
        from swing_trading_ai_assistant.market_data.http import (  # noqa: PLC0415
            UrllibHttpTransport,
        )
        from swing_trading_ai_assistant.market_data.instruments import (  # noqa: PLC0415
            UPSTOX_NSE_INSTRUMENTS_URL,
        )

        if type(token) is not AccessToken:
            raise ValueError("invalid status token")
        token_value = token.reveal()
        if not _valid_quote_status_token(token_value):
            raise ValueError("invalid status token")
        transport = UrllibHttpTransport(
            max_body_bytes=QUOTE_STATUS_MAX_COMPRESSED_BYTES
        )
        market_status = _fetch_quote_status_market_status(transport, token_value, now)
        if market_status != "NORMAL_OPEN":
            return (
                dict.fromkeys(requested, "BLOCKED"),
                {"QUOTE_TRADING_STATUS_EXCHANGE_NOT_OPEN"},
            )
        bod_catalog = _read_quote_status_catalog(
            transport, UPSTOX_NSE_INSTRUMENTS_URL, now
        )
        suspended_catalog = _read_quote_status_catalog(
            transport, UPSTOX_SUSPENDED_INSTRUMENTS_URL, now
        )
    except Exception:
        return (
            dict.fromkeys(requested, "UNVERIFIED"),
            {provider_unavailable},
        )
    warnings = {"QUOTE_TRADING_STATUS_UPSTOX_AVAILABILITY_EVIDENCE"}
    for symbol in requested:
        status = _classify_quote_status_symbol(
            securities, symbol, bod_catalog, suspended_catalog
        )
        statuses[symbol] = status
        if status == "UNVERIFIED":
            warnings.add("QUOTE_TRADING_STATUS_UNVERIFIED")
        elif status == "SUSPENDED":
            warnings.add("QUOTE_TRADING_STATUS_SUSPENDED")
    return statuses, warnings


def _quote_status_value(statuses: Mapping[str, str], symbol: str) -> str:
    try:
        value = statuses.get(symbol, "UNVERIFIED")
    except Exception:
        return "UNVERIFIED"
    if type(value) is not str or value not in {
        "ACTIVE",
        "SUSPENDED",
        "BLOCKED",
        "UNVERIFIED",
    }:
        return "UNVERIFIED"
    return value


def _read_public_open_quotes(
    securities: Mapping[str, Security],
    symbols: set[str],
    *,
    now: datetime | None = None,
) -> tuple[dict[str, Quote], str | None, set[str]]:  # noqa: C901
    """Fetch public shortlist quotes only; never send private holding identities."""
    from swing_trading_ai_assistant.market_data.credentials import (  # noqa: PLC0415
        CredentialNotFoundError,
        EnvironmentAccessTokenProvider,
    )
    from swing_trading_ai_assistant.market_data.http import (  # noqa: PLC0415
        UrllibHttpTransport,
    )
    from swing_trading_ai_assistant.market_data.upstox_full_quote_v3 import (  # noqa: PLC0415
        UpstoxFullQuoteError,
        UpstoxFullQuoteV3Client,
    )

    warnings: set[str] = set()
    quotes: dict[str, Quote] = {}
    try:
        token = EnvironmentAccessTokenProvider().get_access_token()
    except (CredentialNotFoundError, ValueError):
        return {}, "QUOTE_PROVIDER_UNAVAILABLE", {"QUOTE_PROVIDER_UNAVAILABLE"}
    status_now = datetime.now(UTC) if now is None else now
    try:
        statuses, status_warnings = _read_public_quote_trading_statuses(
            securities, symbols, token, status_now
        )
        warnings.update(status_warnings)
    except Exception:
        statuses = {}
        warnings.add("QUOTE_TRADING_STATUS_PROVIDER_UNAVAILABLE")
    client = UpstoxFullQuoteV3Client(
        UrllibHttpTransport(max_body_bytes=1024 * 1024),
        clock=lambda: datetime.now(UTC),
    )
    for symbol in sorted(symbols):
        security = securities.get(symbol)
        if security is None:
            continue
        try:
            row = client.fetch(security.isin, symbol, token)
        except UpstoxFullQuoteError:
            warnings.add("QUOTE_PROVIDER_SYMBOL_UNAVAILABLE")
            continue
        try:
            last_trade_ms = row.last_trade_time_millis
            if type(last_trade_ms) is not int or last_trade_ms < 0:
                raise ValueError("invalid last trade timestamp")
            seconds, millis = divmod(last_trade_ms, 1000)
            last_traded_at = datetime.fromtimestamp(seconds, UTC).replace(
                microsecond=millis * 1000
            )
            quotes[symbol] = Quote(
                symbol=symbol,
                isin=security.isin,
                exchange=security.exchange,
                series=security.series,
                trading_status=_quote_status_value(statuses, symbol),
                bid_paise=_decimal_paise(row.best_bid, "quote bid"),
                ask_paise=_decimal_paise(row.best_ask, "quote ask"),
                last_paise=_decimal_paise(row.last_price, "quote last"),
                lower_circuit_paise=_decimal_paise(
                    row.lower_circuit_limit, "quote lower circuit"
                ),
                upper_circuit_paise=_decimal_paise(
                    row.upper_circuit_limit, "quote upper circuit"
                ),
                quoted_at=row.quote_timestamp,
                retrieved_at=row.retrieved_at,
                last_traded_at=last_traded_at,
            )
        except (OverflowError, OSError, ValueError, TypeError):
            warnings.add("QUOTE_PROVIDER_SYMBOL_INVALID")
    if quotes:
        warnings.add("QUOTE_TRADING_STATUS_NOT_PROVIDED_BY_UPSTOX_FULL_QUOTE_V3")
    return quotes, None, warnings


def build_real_market_evidence(  # noqa: C901
    root: Path,
    *,
    ledger_symbols: Sequence[str] = (),
    now: datetime | None = None,
    admit_recovered_reference: bool = False,
) -> MarketEvidence:
    """Assemble the dated ranking, closing marks, liquidity, actions and quotes."""
    root = _validate_private_data_root(root)
    requested_clock = _now_aware(now, "request_time") if now is not None else None
    read_clock = requested_clock or datetime.now(UTC)
    ledger_set = {str(symbol) for symbol in ledger_symbols}
    warnings: list[str] = []
    blockers: list[str] = []
    all_schedules = research.verified_paper_schedules(root)
    initial_info = _resolve_market_session(root, read_clock, schedules=all_schedules)
    latest_info = dict(initial_info)
    day_str = initial_info["latest_completed_session"]
    scan: SessionScan | None = None
    if day_str is not None:
        try:
            day_date = _date_parse(day_str, "latest_completed_session")
            calendar_for_source = tuple(
                row for row in all_schedules if row[0] <= read_clock
            )
            if not calendar_for_source:
                raise ValueError("no verified calendar")
            _directory, watch, header, _stamp, _closed = research.paper_daily_source(
                root,
                day_date,
                calendar_for_source,
                read_clock,
                ranked_source=True,
            )
            members, _roster_receipt, _identity = research.paper_member_evidence(
                root, day_date
            )
            roster = {
                symbol: (isin, industry) for isin, (symbol, industry) in members.items()
            }
            if len(roster) != len(members):
                raise ValueError("duplicate roster symbol")
            research.verify_paper_ranked_pool(watch, roster)
            securities: dict[str, Security] = {}
            for isin, (symbol, industry) in members.items():
                security = Security(symbol=symbol, isin=isin, industry=industry)
                _validate_security(security)
                securities[symbol] = security
            ranking = tuple(str(row["symbol"]) for row in watch["ranked_pool"])
            shortlist = tuple(str(symbol) for symbol in watch["shortlist"])
            required_for_evidence = set(shortlist) | ledger_set
            with research.replay_closing_inputs(root, day_date) as inputs:
                diagnostic, rebuilt_members, _raw = shadow._rebuild(
                    root, day_date, watch
                )
                if rebuilt_members != members:
                    raise ValueError("roster changed during rebuild")
                archive = inputs[4]
                if (
                    archive is None
                    or archive.sha256 != watch["sources"]["bhavcopy_sha256"]
                ):
                    raise ValueError("archive digest mismatch")
                archive_proof = {"state": "PRICE_VERIFIED", "archive": archive}
                closes: dict[str, int] = {}
                for symbol in sorted(set(ranking) | required_for_evidence):
                    security = securities.get(symbol)
                    if security is None:
                        continue
                    state, quote = research.paper_followup_quote(
                        archive_proof, symbol, security.isin
                    )
                    if state != "PRICE_VERIFIED" or quote is None:
                        continue
                    if not isfinite(float(quote.close)) or quote.close <= 0:
                        continue
                    closes[symbol] = _decimal_paise(quote.close, f"close {symbol}")
                regime = diagnostic.get("regime")
                median_pct = 0.0
                if (
                    isinstance(regime, (list, tuple))
                    and len(regime) >= 4
                    and isinstance(regime[-1], (int, float))
                    and isfinite(float(regime[-1]))
                ):
                    median_pct = float(regime[-1])
                else:
                    warnings.append("REGIME_MEDIAN_UNAVAILABLE")
                ids = {
                    symbol: securities[symbol].isin
                    for symbol in sorted(required_for_evidence)
                    if symbol in securities
                }
                liquidity: dict[str, int] = {}
                if ids:
                    values = session_plan.closing_values(inputs, day_date, ids)
                    for symbol, value in values.items():
                        if (
                            isinstance(value, (int, float))
                            and isfinite(float(value))
                            and value >= 0
                        ):
                            liquidity[symbol] = int(
                                (Decimal(str(value)) * Decimal(100)).to_integral_value(
                                    rounding=ROUND_CEILING
                                )
                            )
                        else:
                            liquidity[symbol] = 0
                action_checks = _build_real_action_checks(
                    root, securities, required_for_evidence, read_clock, day_str
                )
                reference_history, reference_warnings = _retained_reference_histories(
                    root,
                    day_str,
                    initial_info["exchange_sessions"],
                    read_clock,
                    admit_recovered_reference=admit_recovered_reference,
                )
                warnings.extend(reference_warnings)
                breadth = watch["sources"].get("breadth_pct")
                if not isinstance(breadth, (int, float)) or not isfinite(
                    float(breadth)
                ):
                    raise ValueError("breadth invalid")
                scan = SessionScan(
                    session=day_str,
                    receipt=str(header["receipt_digest"]),
                    ranking=ranking,
                    shortlist=shortlist,
                    securities=securities,
                    closes_paise=closes,
                    breadth_pct=float(breadth),
                    median_pct=median_pct,
                    reference_history=reference_history,
                    liquidity_reference_paise=liquidity,
                    action_checks=action_checks,
                    calendar_verified=bool(initial_info["calendar_verified"]),
                )
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            ReadinessError,
        ) as exc:
            warnings.append(f"RANKING_SOURCE_INVALID:{type(exc).__name__}")
            blockers.append("RANKING_SOURCE_INVALID")
            scan = None
    quote_error: str | None = None
    quotes: dict[str, Quote] = {}
    initial_state = initial_info["market_state"]
    if (
        initial_state == "OPEN"
        and initial_info["calendar_verified"]
        and scan is not None
        and scan.calendar_verified
    ):
        public_symbols = set(scan.shortlist)
        quotes, quote_error, quote_warnings = _read_public_open_quotes(
            scan.securities, public_symbols, now=read_clock
        )
        warnings.extend(quote_warnings)
        if ledger_set - public_symbols:
            warnings.append("OFF_SHORTLIST_HOLDING_QUOTES_WITHHELD")
    elif initial_state == "OPEN" and not initial_info["calendar_verified"]:
        warnings.append("OPEN_QUOTES_WITHHELD_CALENDAR_UNVERIFIED")
    if requested_clock is None:
        clock_candidates = [read_clock, datetime.now(UTC)]
        for quote in quotes.values():
            clock_candidates.extend((quote.retrieved_at, quote.quoted_at))
        decision_time = max(clock_candidates)
        latest_info = _resolve_market_session(
            root, decision_time, schedules=all_schedules
        )
    else:
        decision_time = requested_clock
    blockers.extend(latest_info["blockers"])
    warnings.extend(latest_info["warnings"])
    if latest_info["market_state"] == "PREOPEN" and quotes:
        warnings.append("PREOPEN_QUOTES_OBSERVED_NOT_USED_FOR_QUANTITIES")
    if (
        initial_state != latest_info["market_state"]
        and latest_info["market_state"] == "OPEN"
        and not quotes
    ):
        quote_error = quote_error or "QUOTE_PROVIDER_UNAVAILABLE"
    return MarketEvidence(
        request_time=decision_time,
        market_state=latest_info["market_state"],
        calendar_verified=bool(latest_info["calendar_verified"]),
        latest_completed_session=latest_info["latest_completed_session"],
        current_session_open=latest_info["current_session_open"],
        current_session_close=latest_info["current_session_close"],
        scans={day_str: scan} if scan is not None and day_str is not None else {},
        quotes=quotes,
        quote_provider_error=quote_error,
        stale_context=False,
        exchange_sessions=latest_info["exchange_sessions"],
        evidence_blockers=tuple(sorted(set(blockers))),
        evidence_warnings=tuple(sorted(set(warnings))),
    )


def _default_private_snapshot_reader(
    root: Path, observed_at: datetime, expected_account_id: str | None
) -> BrokerSnapshot:
    return read_registered_broker_snapshot(
        root,
        observed_at=observed_at,
        expected_account_id=expected_account_id,
    )


def _account_observation_blockers(
    snapshot: BrokerSnapshot, evidence: MarketEvidence, now: datetime
) -> list[str]:
    blockers: list[str] = []
    try:
        observed = _now_aware(snapshot.observed_at, "snapshot observed_at")
    except ReadinessError:
        return ["ACCOUNT_OBSERVATION_INVALID"]
    if observed > now + timedelta(seconds=1):
        blockers.append("ACCOUNT_OBSERVATION_IN_FUTURE")
    elif observed.astimezone(IST).date() != now.astimezone(IST).date() or (
        evidence.market_state == "OPEN" and now - observed > QUOTE_MAX_AGE
    ):
        blockers.append("ACCOUNT_SNAPSHOT_STALE")
    if snapshot.funds.observed_at:
        try:
            funds_observed = _iso_parse(
                str(snapshot.funds.observed_at), "funds observed_at"
            )
        except ReadinessError:
            blockers.append("FUNDS_OBSERVATION_TIME_INVALID")
        else:
            if funds_observed > now + timedelta(seconds=1):
                blockers.append("FUNDS_OBSERVATION_IN_FUTURE")
            elif funds_observed.astimezone(IST).date() != now.astimezone(
                IST
            ).date() or (
                evidence.market_state == "OPEN" and now - funds_observed > QUOTE_MAX_AGE
            ):
                blockers.append("ACCOUNT_FUNDS_STALE")
    else:
        blockers.append("FUNDS_OBSERVATION_TIME_MISSING")
    return blockers


def _pricing_basis(evidence: MarketEvidence, quote_rows: Mapping[str, Any]) -> str:
    if evidence.market_state != "OPEN":
        return "COMPLETED_CLOSE_REFERENCE"
    if quote_rows and all(
        isinstance(row, Mapping) and row.get("status") == "VERIFIED"
        for row in quote_rows.values()
    ):
        return "VERIFIED_OPEN_QUOTES"
    return "UNVERIFIED_OPEN_QUOTES"


def _report_expiry(evidence: MarketEvidence) -> str:
    if evidence.current_session_open is not None and evidence.market_state == "PREOPEN":
        return evidence.current_session_open.isoformat()
    if evidence.current_session_close is not None and evidence.market_state == "OPEN":
        return evidence.current_session_close.isoformat()
    return "NEW_EVIDENCE_OR_NEXT_SESSION_CHANGE"


def _blocked_private_report(  # noqa: C901
    *,
    snapshot: BrokerSnapshot,
    evidence: MarketEvidence,
    snapshot_check: Mapping[str, Any],
    market: Mapping[str, Any],
    blockers: Sequence[str],
    cost_bps: int,
) -> dict[str, Any]:
    """Produce the same private report envelope when no confirmed ledger exists."""
    now = evidence.request_time
    scan = market.get("scan")
    candidate_rows: list[dict[str, Any]] = []
    if scan is not None:
        action_rows = market.get("action_rows", {})
        for rank, symbol in enumerate(scan.shortlist, start=1):
            security = scan.securities.get(symbol)
            candidate_rows.append(
                {
                    "rank": rank,
                    "symbol": symbol,
                    "isin": security.isin if security else None,
                    "industry": security.industry if security else None,
                    "close_paise": scan.closes_paise.get(symbol),
                    "in_active_strategy_allocation": False,
                    "action": "NOT_ASSESSED",
                    "requested_change": None,
                    "planned_change": None,
                    "status": "BLOCKED",
                    "per_stock_warnings": action_rows.get(symbol, {}),
                }
            )
    cash = snapshot_check["cash"]
    manual_activity = _classify_broker_trades(None, snapshot)
    gtt_reconciliation = _reconcile_gtts(None, snapshot)
    order_reconciliation = _reconcile_pending_orders(None, snapshot)
    settlement_reconciliation = _reconcile_settlement_state(None, snapshot)
    unresolved_activity = _build_unresolved_activity(
        None,
        manual_activity,
        gtt_reconciliation,
        order_reconciliation,
        settlement_reconciliation,
    )
    owner_attestation_summary = _owner_attestation_report_summary(snapshot.funds)
    owner_attestation_warnings = _owner_attestation_warnings(
        snapshot.funds, market.get("action_rows", {})
    )
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "policy_version": POLICY_VERSION,
        "profile": "Nifty 500 Selective Sizing - 4 rotating allocations (original rules)",
        "tariff_version": TARIFF_VERSION,
        "requested_at_ist": now.astimezone(IST).isoformat(),
        "generated_at_ist": now.astimezone(IST).isoformat(),
        "account_observed_at": snapshot.observed_at.isoformat(),
        "evidence_cutoff": now.isoformat(),
        "pricing_basis": _pricing_basis(evidence, market.get("quote_rows", {})),
        "freshness": "BLOCKED_STALE_OR_INCOMPLETE",
        "research_only": True,
        "live_trading_enabled": False,
        "manual_execution_only": True,
        "orders_submitted": 0,
        "account_id": snapshot.account_id,
        "account_mode": "UNKNOWN",
        "assessment_status": "BLOCKED",
        "blockers": sorted(set(blockers)),
        "ranking_session": scan.session
        if scan is not None
        else evidence.latest_completed_session,
        "ranking_receipt": scan.receipt if scan is not None else None,
        "market_state": evidence.market_state,
        "expiry": _report_expiry(evidence),
        "cost_scenario_bps": cost_bps,
        "stress_extra_bps": STRESS_BPS_BY_COST[cost_bps],
        "recheck_performed": True,
        "opening_inventory_status": "UNCONFIRMED",
        "active_allocation": None,
        "cash": {
            "verified_cash": cash,
            "settled_cash_paise": None,
            "unsettled_cash_paise": None,
            "allocations": {},
            "broker_ceiling_paise": cash.get("ceiling_paise"),
        },
        "account_reconciliation": {
            "checklist": snapshot_check.get("checklist", []),
            "differences": None,
            "issuer_overlaps": None,
            "flags": snapshot_check.get("flags", {}),
            "snapshot_digest": snapshot.digest(),
        },
        "strategies": {
            "name": "Nifty 500 Selective Sizing",
            "allocations": 4,
            "rotation_phases": list(PHASES),
        },
        "selective_sizing": None,
        "allocation_plan": None,
        "holdings": [],
        "external_holdings": [],
        "external_gtts": [],
        "manual_activity": manual_activity,
        "gtt_reconciliation": gtt_reconciliation,
        "order_reconciliation": order_reconciliation,
        "settlement_reconciliation": settlement_reconciliation,
        "unresolved_activity": unresolved_activity,
        "shortlist_candidates": candidate_rows,
        "off_list_strategy_actions": [],
        "manual_entry_table": [],
        "action_checks": market.get("action_rows", {}),
        "quotes": market.get("quote_rows", {}),
        "warnings": sorted(
            set(market.get("warnings", []))
            | set(evidence.evidence_warnings)
            | set(snapshot_check.get("warnings", []))
            | owner_attestation_warnings
        ),
        "evidence_checklist": [
            *snapshot_check.get("checklist", []),
            *market.get("checklist", []),
        ],
        "simulation": {
            "mode": "SIMULATED_LEDGER_ONLY",
            "orders_submitted": 0,
            "orders_file": None,
            "status": "NOT_SUBMITTED_MANUAL_ONLY",
            "orders": [],
            "strategy_lots": [],
        },
    }
    if evidence.action_coverage is not None:
        report["action_coverage"] = evidence.action_coverage
    if owner_attestation_summary is not None:
        report["owner_attestation"] = owner_attestation_summary
    report["report_digest"] = canonical_digest(report)
    report["review_id"] = report["report_digest"][:16]
    report["status"] = "BLOCKED"
    return report


_FUNDS_COMPONENT_KEYS = (
    "unsettled_credit_paise",
    "blocked_paise",
    "reservation_paise",
    "borrowed_paise",
    "collateral_paise",
)
_V2_COMPONENT_KEYS = (
    "unsettled_credit_paise",
    "blocked_paise",
    "reservation_paise",
    "borrowed_paise",
)
_V1_EVIDENCE_KEYS = {
    "schema",
    "account_id",
    "statement_reference",
    "statement_date",
    "funds_semantics",
    "payout_status",
    "payout_resolved",
    "payout_reference",
    "components_paise",
}
_V2_EVIDENCE_KEYS = {
    "schema",
    "account_id",
    "statement_reference",
    "statement_date",
    "withdrawable_paise",
    "components_paise",
    "component_inclusion",
    "rms_component_amounts_paise",
    "payout_status",
    "payout_resolved",
    "payout_reference",
}


def _evidence_header(document: Mapping[str, Any]) -> tuple[str, str, date]:
    account_id = document.get("account_id")
    statement_reference = document.get("statement_reference")
    if (
        not isinstance(account_id, str)
        or not account_id.strip()
        or not isinstance(statement_reference, str)
        or not statement_reference.strip()
        or statement_reference != statement_reference.strip()
        or len(statement_reference) > 500
    ):
        raise ReadinessError("FUNDS_EVIDENCE_INVALID")
    statement_date = _date_parse(str(document.get("statement_date")), "statement_date")
    return account_id, statement_reference, statement_date


def _evidence_payout(
    document: Mapping[str, Any], *, allow_pending: bool
) -> tuple[str, bool, str | None]:
    payout_status = document.get("payout_status")
    allowed = (
        {"NONE", "PENDING", "COMPLETED", "CANCELLED"}
        if allow_pending
        else {
            "NONE",
            "COMPLETED",
            "CANCELLED",
        }
    )
    if payout_status not in allowed:
        raise ReadinessError("FUNDS_PAYOUT_EVIDENCE_INVALID")
    payout_resolved = document.get("payout_resolved")
    payout_reference = document.get("payout_reference")
    if type(payout_resolved) is not bool:
        raise ReadinessError("FUNDS_PAYOUT_EVIDENCE_INVALID")
    if payout_reference is not None and (
        not isinstance(payout_reference, str)
        or not payout_reference.strip()
        or payout_reference != payout_reference.strip()
        or len(payout_reference) > 200
    ):
        raise ReadinessError("FUNDS_PAYOUT_EVIDENCE_INVALID")
    if payout_resolved:
        if not payout_reference or payout_status == "NONE":
            raise ReadinessError("FUNDS_PAYOUT_EVIDENCE_INVALID")
    elif payout_status != "NONE" or payout_reference is not None:
        raise ReadinessError("FUNDS_PAYOUT_EVIDENCE_INVALID")
    return str(payout_status), payout_resolved, payout_reference


def _evidence_components(components: Any, keys: Sequence[str]) -> dict[str, int]:
    if not isinstance(components, Mapping) or set(components) != set(keys):
        raise ReadinessError("FUNDS_COMPONENTS_INVALID")
    parsed: dict[str, int] = {}
    for key in keys:
        value = components[key]
        if type(value) is not int or value < 0:
            raise ReadinessError("FUNDS_COMPONENTS_INVALID")
        parsed[key] = value
    return parsed


def _evidence_inclusion(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise ReadinessError("FUNDS_COMPONENT_INCLUSION_INVALID")
    parsed: dict[str, str] = {}
    for key, value in raw.items():
        if (
            not isinstance(key, str)
            or key not in _ALL_COMPONENTS
            or not isinstance(value, str)
            or value not in _COMPONENT_INCLUSION_VALUES
        ):
            raise ReadinessError("FUNDS_COMPONENT_INCLUSION_INVALID")
        parsed[key] = value
    return parsed


def _evidence_rms_amounts(raw: Any) -> dict[str, int]:
    if not isinstance(raw, Mapping):
        raise ReadinessError("FUNDS_COMPONENT_AMOUNT_BINDING_INVALID")
    parsed: dict[str, int] = {}
    for key, value in raw.items():
        if (
            not isinstance(key, str)
            or key not in _RMS_COMPONENTS
            or type(value) is not int
            or value <= 0
        ):
            raise ReadinessError("FUNDS_COMPONENT_AMOUNT_BINDING_INVALID")
        parsed[key] = value
    return parsed


def _validate_evidence_inclusion(
    inclusion: Mapping[str, str],
    components: Mapping[str, int],
    payout_status: str,
    rms_amounts: Mapping[str, int],
) -> None:
    rms_inclusion_keys = {key for key in inclusion if key in _RMS_COMPONENTS}
    if "payout" in inclusion:
        if payout_status == "NONE":
            raise ReadinessError("PAYOUT_EVIDENCE_CONFLICT")
        if payout_status == "CANCELLED" and inclusion["payout"] != "NEITHER":
            raise ReadinessError("PAYOUT_EVIDENCE_CONFLICT")
    if set(rms_amounts) != rms_inclusion_keys:
        raise ReadinessError("FUNDS_COMPONENT_AMOUNT_BINDING_INVALID")
    for component in inclusion:
        if (
            component in _NON_RMS_FIELD_BY_COMPONENT
            and components[_NON_RMS_FIELD_BY_COMPONENT[component]] == 0
        ):
            raise ReadinessError("FUNDS_COMPONENT_INCLUSION_INVALID")


def _load_funds_evidence(path: Path) -> dict[str, Any]:
    """Load owner-documented dated cash/payout semantics bound to one account."""
    document, digest, _raw = _read_private_json_input(path, "funds evidence")
    return _parse_funds_evidence_document(document, digest)


def _parse_funds_evidence_document(document: Any, digest: str) -> dict[str, Any]:  # noqa: C901
    """Validate one funds-evidence v1/v2 mapping with the unchanged loader rules."""
    if not isinstance(document, dict):
        raise ReadinessError("FUNDS_EVIDENCE_INVALID")
    schema = document.get("schema")
    if schema == _FUNDS_EVIDENCE_V1:
        if set(document) != _V1_EVIDENCE_KEYS:
            raise ReadinessError("FUNDS_EVIDENCE_INVALID")
        account_id, statement_reference, statement_date = _evidence_header(document)
        semantics = document.get("funds_semantics")
        if (
            not isinstance(semantics, Mapping)
            or set(semantics) != set(_SEMANTICS_KEYS)
            or any(type(semantics[key]) is not bool for key in _SEMANTICS_KEYS)
        ):
            raise ReadinessError("FUNDS_SEMANTICS_INVALID")
        payout_status, payout_resolved, payout_reference = _evidence_payout(
            document, allow_pending=False
        )
        components = _evidence_components(
            document.get("components_paise"), _FUNDS_COMPONENT_KEYS
        )
        return {
            "schema": _FUNDS_EVIDENCE_V1,
            "account_id": account_id,
            "statement_reference": statement_reference,
            "statement_date": statement_date,
            "funds_semantics": {key: bool(semantics[key]) for key in _SEMANTICS_KEYS},
            "payout_status": payout_status,
            "payout_resolved": payout_resolved,
            "payout_reference": payout_reference,
            "components_paise": components,
            "component_inclusion": None,
            "withdrawable_paise": None,
            "digest": digest,
        }
    if schema == _FUNDS_EVIDENCE_V2:
        if set(document) != _V2_EVIDENCE_KEYS:
            raise ReadinessError("FUNDS_EVIDENCE_INVALID")
        account_id, statement_reference, statement_date = _evidence_header(document)
        withdrawable = document.get("withdrawable_paise")
        if type(withdrawable) is not int or withdrawable < 0:
            raise ReadinessError("FUNDS_WITHDRAWABLE_EVIDENCE_INVALID")
        components = _evidence_components(
            document.get("components_paise"), _V2_COMPONENT_KEYS
        )
        inclusion = _evidence_inclusion(document.get("component_inclusion"))
        rms_amounts = _evidence_rms_amounts(document.get("rms_component_amounts_paise"))
        payout_status, payout_resolved, payout_reference = _evidence_payout(
            document, allow_pending=True
        )
        _validate_evidence_inclusion(inclusion, components, payout_status, rms_amounts)
        return {
            "schema": _FUNDS_EVIDENCE_V2,
            "account_id": account_id,
            "statement_reference": statement_reference,
            "statement_date": statement_date,
            "funds_semantics": None,
            "payout_status": payout_status,
            "payout_resolved": payout_resolved,
            "payout_reference": payout_reference,
            "components_paise": components,
            "component_inclusion": inclusion,
            "rms_component_amounts_paise": rms_amounts,
            "withdrawable_paise": withdrawable,
            "digest": digest,
        }
    raise ReadinessError("FUNDS_EVIDENCE_INVALID")


def _apply_failed_funds_binding(
    snapshot: BrokerSnapshot, resolution: Mapping[str, Any]
) -> BrokerSnapshot:
    """Attach pre-binding evidence errors without copying partial cash inputs."""
    errors = {str(code) for code in resolution.get("evidence_errors") or ()}
    resolution_account = resolution.get("account_id")
    if (
        isinstance(resolution_account, str)
        and bool(resolution_account)
        and snapshot.account_id != resolution_account
    ):
        errors.add("FUNDS_EVIDENCE_ACCOUNT_MISMATCH")
    statement_day = resolution.get("statement_date")
    ref_label = resolution.get("statement_reference")
    clean_label = (
        ref_label
        if isinstance(ref_label, str) and ref_label.strip()
        else "funds-statement-unverified"
    )
    digest = str(resolution.get("digest") or "")
    funds = replace(
        snapshot.funds,
        statement_reference=f"{clean_label}#sha256:{digest}",
        statement_date=(
            statement_day.isoformat() if isinstance(statement_day, date) else None
        ),
        evidence_schema=_FUNDS_EVIDENCE_V2,
        payout_status="UNKNOWN",
        payout_resolved=False,
        payout_reference=None,
        withdrawable_paise=None,
        component_inclusion=None,
        component_attested_paise=None,
        semantics=None,
        evidence_errors=tuple(sorted(errors)),
    )
    return replace(snapshot, funds=funds)


def _apply_funds_evidence(  # noqa: C901
    snapshot: BrokerSnapshot, resolution: Mapping[str, Any] | None
) -> BrokerSnapshot:
    if resolution is None:
        return snapshot
    if resolution.get("evidence_errors"):
        return _apply_failed_funds_binding(snapshot, resolution)
    errors: list[str] = []
    if snapshot.account_id != resolution["account_id"]:
        errors.append("FUNDS_EVIDENCE_ACCOUNT_MISMATCH")
    else:
        observed_day = snapshot.observed_at.astimezone(IST).date()
        statement_day = resolution["statement_date"]
        if statement_day > observed_day:
            errors.append("FUNDS_EVIDENCE_FUTURE")
        elif (observed_day - statement_day).days > 7:
            errors.append("FUNDS_EVIDENCE_STALE")
    updated: dict[str, Any] = {
        "statement_reference": (
            f"{resolution['statement_reference']}#sha256:{resolution['digest']}"
        ),
        "statement_date": resolution["statement_date"].isoformat(),
        "evidence_schema": resolution["schema"],
        "payout_status": resolution["payout_status"],
        "payout_resolved": resolution["payout_resolved"],
        "payout_reference": resolution["payout_reference"],
    }
    components = resolution["components_paise"]
    if resolution["schema"] == _FUNDS_EVIDENCE_V1:
        updated.update(
            {
                "unsettled_credit_paise": components["unsettled_credit_paise"],
                "blocked_paise": components["blocked_paise"],
                "reservation_paise": components["reservation_paise"],
                "borrowed_paise": components["borrowed_paise"],
                "collateral_paise": components["collateral_paise"],
                "semantics": dict(resolution["funds_semantics"]),
                "component_inclusion": None,
                "component_attested_paise": None,
                "withdrawable_paise": None,
            }
        )
        doc_collateral: int | None = components["collateral_paise"]
    else:
        updated.update(
            {
                "unsettled_credit_paise": components["unsettled_credit_paise"],
                "blocked_paise": components["blocked_paise"],
                "reservation_paise": components["reservation_paise"],
                "borrowed_paise": components["borrowed_paise"],
                "semantics": None,
                "component_inclusion": dict(resolution["component_inclusion"]),
                "component_attested_paise": dict(
                    resolution["rms_component_amounts_paise"]
                ),
                "withdrawable_paise": resolution["withdrawable_paise"],
            }
        )
        doc_collateral = None
    rms_fields = snapshot.funds.rms_fields
    if isinstance(rms_fields, Mapping):
        entry = rms_fields.get("collateral")
        if (
            isinstance(entry, tuple)
            and len(entry) == 2
            and entry[0] == "PRESENT"
            and type(entry[1]) is int
        ):
            if doc_collateral is not None and doc_collateral != entry[1]:
                errors.append("FUNDS_EVIDENCE_COMPONENT_MISMATCH")
            if resolution["schema"] == _FUNDS_EVIDENCE_V2 and entry[1] >= 0:
                updated["collateral_paise"] = entry[1]
        elif doc_collateral is not None:
            updated["collateral_paise"] = doc_collateral
    if errors:
        error_update = {
            "statement_reference": updated["statement_reference"],
            "statement_date": updated["statement_date"],
            "evidence_schema": updated["evidence_schema"],
            "payout_status": updated["payout_status"],
            "payout_resolved": updated["payout_resolved"],
            "payout_reference": updated["payout_reference"],
            "evidence_errors": tuple(sorted(set(errors))),
        }
        funds = replace(snapshot.funds, **error_update)
        return replace(snapshot, funds=funds)
    funds = replace(snapshot.funds, **updated)
    return replace(snapshot, funds=funds)


class _DuplicateJsonKey(Exception):
    """Internal signal for duplicate JSON keys in private inputs."""


class _NonFiniteJson(Exception):
    """Internal signal for non-finite JSON constants in private inputs."""


def _json_object_no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJsonKey
        result[key] = value
    return result


def _reject_json_constant(_value: str) -> Any:
    raise _NonFiniteJson


def _json_finite_float(value: str) -> float:
    result = float(value)
    if not isfinite(result):
        raise _NonFiniteJson
    return result


def _parse_json_strict(raw: bytes, duplicate_code: str, invalid_code: str) -> Any:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ReadinessError(invalid_code) from None
    if "\x00" in text:
        raise ReadinessError(invalid_code)
    try:
        return json.loads(
            text,
            object_pairs_hook=_json_object_no_duplicates,
            parse_constant=_reject_json_constant,
            parse_float=_json_finite_float,
        )
    except _DuplicateJsonKey:
        raise ReadinessError(duplicate_code) from None
    except (_NonFiniteJson, ValueError, RecursionError):
        raise ReadinessError(invalid_code) from None


def _same_private_stat(first: os.stat_result, second: os.stat_result) -> bool:
    left = (
        first.st_dev,
        first.st_ino,
        first.st_size,
        first.st_mode,
        first.st_uid,
        first.st_nlink,
        first.st_mtime_ns,
        first.st_ctime_ns,
    )
    right = (
        second.st_dev,
        second.st_ino,
        second.st_size,
        second.st_mode,
        second.st_uid,
        second.st_nlink,
        second.st_mtime_ns,
        second.st_ctime_ns,
    )
    return left == right


def _private_input_stat_ok(info: os.stat_result) -> bool:
    return (
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and stat.S_IMODE(info.st_mode) == 0o600
        and info.st_nlink == 1
        and 0 < info.st_size <= 2_000_000
    )


def _read_private_bytes_input(path: Path, label: str) -> tuple[bytes, str]:
    """Read one owner-private 0600 regular file through an O_NOFOLLOW fd."""
    raw_path = Path(path)
    if ".." in raw_path.parts:
        raise ReadinessError("UNSAFE_PRIVATE_INPUT", label)
    path = _assert_no_symlink_components(raw_path, "UNSAFE_PRIVATE_INPUT")
    try:
        named_before = path.lstat()
    except OSError:
        raise ReadinessError("PRIVATE_INPUT_MISSING", label) from None
    fd: int | None = None
    try:
        fd = os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
        opened_before = os.fstat(fd)
        if not _private_input_stat_ok(opened_before) or not _same_private_stat(
            named_before, opened_before
        ):
            raise ReadinessError("UNSAFE_PRIVATE_INPUT", label)
        chunks: list[bytes] = []
        remaining = opened_before.st_size
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 65_536))
            if not chunk:
                raise ReadinessError("UNSAFE_PRIVATE_INPUT", label)
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        opened_after = os.fstat(fd)
        named_after = path.lstat()
        if not _same_private_stat(
            opened_before, opened_after
        ) or not _same_private_stat(opened_after, named_after):
            raise ReadinessError("UNSAFE_PRIVATE_INPUT", label)
        return raw, hashlib.sha256(raw).hexdigest()
    except ReadinessError:
        raise
    except OSError:
        raise ReadinessError("UNSAFE_PRIVATE_INPUT", label) from None
    finally:
        if fd is not None:
            with suppress(OSError):
                os.close(fd)


def _parse_csv_inclusion(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in text.split(";"):
        if not part or part != part.strip() or part.count("=") != 1:
            raise ReadinessError("FUNDS_COMPONENT_INCLUSION_INVALID")
        name, value = part.split("=", 1)
        if (
            not name
            or not value
            or name != name.strip()
            or value != value.strip()
            or name in result
        ):
            raise ReadinessError("FUNDS_COMPONENT_INCLUSION_INVALID")
        result[name] = value
    return _evidence_inclusion(result)


def _csv_statement_values(text: str) -> dict[str, Any]:
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        raise ReadinessError("FUNDS_STATEMENT_CSV_INVALID") from None
    nonempty = [row for row in rows if row]
    if (
        len(nonempty) != 2
        or tuple(nonempty[0]) != _STATEMENT_EXTRACT_KEYS
        or len(nonempty[1]) != len(_STATEMENT_EXTRACT_KEYS)
    ):
        raise ReadinessError("FUNDS_STATEMENT_CSV_INVALID")
    values: dict[str, Any] = dict(
        zip(_STATEMENT_EXTRACT_KEYS, nonempty[1], strict=True)
    )
    raw_inc = values["component_inclusion"]
    if raw_inc == "":
        values["component_inclusion"] = {}
    else:
        try:
            values["component_inclusion"] = _parse_csv_inclusion(str(raw_inc))
        except ReadinessError:
            # Value-grammar failures become binder evidence_errors like JSON.
            values["component_inclusion"] = raw_inc
    raw_resolved = values["payout_resolved"]
    if raw_resolved == "true":
        values["payout_resolved"] = True
    elif raw_resolved == "false":
        values["payout_resolved"] = False
    return values


def _load_funds_statement_extract(path: Path) -> dict[str, Any]:
    """Load a strict rotation4-funds-statement@v1 JSON or single-row CSV file."""
    raw, digest = _read_private_bytes_input(Path(path), "funds statement")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ReadinessError("FUNDS_STATEMENT_JSON_INVALID") from None
    if "\x00" in text:
        raise ReadinessError("FUNDS_STATEMENT_JSON_INVALID")
    if text.lstrip().startswith(("{", "[")):
        document = _parse_json_strict(
            raw, "FUNDS_STATEMENT_DUPLICATE_KEY", "FUNDS_STATEMENT_JSON_INVALID"
        )
        if not isinstance(document, dict):
            raise ReadinessError("FUNDS_STATEMENT_JSON_INVALID")
        if set(document) != set(_STATEMENT_EXTRACT_KEYS):
            raise ReadinessError("FUNDS_STATEMENT_KEYS_INVALID")
        values: dict[str, Any] = {key: document[key] for key in _STATEMENT_EXTRACT_KEYS}
    else:
        values = _csv_statement_values(text)
    if values.get("schema") != _STATEMENT_EXTRACT_SCHEMA:
        raise ReadinessError("FUNDS_STATEMENT_KEYS_INVALID")
    return {**values, "digest": digest}


def _load_rms_capture(path: Path) -> dict[str, Any]:
    """Load a strict rotation4-rms-capture@v1 dated getRMS capture envelope."""
    raw, digest = _read_private_bytes_input(Path(path), "rms capture")
    document = _parse_json_strict(
        raw, "FUNDS_RMS_CAPTURE_DUPLICATE_KEY", "FUNDS_RMS_CAPTURE_JSON_INVALID"
    )
    if not isinstance(document, dict):
        raise ReadinessError("FUNDS_RMS_CAPTURE_JSON_INVALID")
    if (
        document.get("schema") != _RMS_CAPTURE_SCHEMA
        or set(document) != _RMS_CAPTURE_KEYS
    ):
        raise ReadinessError("FUNDS_RMS_CAPTURE_KEYS_INVALID")
    return {**document, "digest": digest}


def _valid_local_account_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", value) is not None
    )


def _valid_ref_text(value: Any, max_len: int) -> bool:
    return (
        isinstance(value, str)
        and value == value.strip()
        and 1 <= len(value) <= max_len
        and all(32 <= ord(char) < 127 for char in value)
    )


def _normalized_client_code(value: Any) -> tuple[str | None, bool]:
    if value is None or (isinstance(value, str) and value == ""):
        return None, True
    if isinstance(value, str) and re.fullmatch(r"[!-~]{1,32}", value) is not None:
        return value.upper(), True
    return None, False


def _owner_attestation_reference_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    try:
        return _now_aware(now, "owner attestation now")
    except ReadinessError:
        raise ReadinessError("OWNER_ATTESTATION_INVALID") from None


def _owner_attestation_attested_at(value: Any, now: datetime) -> str:
    if not isinstance(value, str):
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ReadinessError("OWNER_ATTESTATION_INVALID") from None
    if parsed.utcoffset() is None or parsed > now + timedelta(seconds=1):
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    return value


def _owner_attestation_gtt_confirmation(item: Any) -> tuple[str, str]:
    if not isinstance(item, dict) or set(item) != {"rule_id", "status"}:
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    rule_id = item["rule_id"]
    status = item["status"]
    if not _valid_ref_text(rule_id, 200):
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    if not isinstance(status, str) or status not in TERMINAL_GTT_STATUSES:
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    return rule_id, status


def _owner_attestation_gtt_confirmations(
    document: Mapping[str, Any],
) -> dict[str, str]:
    if "gtt_status_confirmations" not in document:
        return {}
    raw = document["gtt_status_confirmations"]
    if type(raw) is not list or len(raw) > 100:
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    normalized: dict[str, str] = {}
    for item in raw:
        rule_id, status = _owner_attestation_gtt_confirmation(item)
        if rule_id in normalized:
            raise ReadinessError("OWNER_ATTESTATION_INVALID")
        normalized[rule_id] = status
    return dict(sorted(normalized.items()))


def _owner_attestation_validated(document: Any, now: datetime) -> dict[str, Any]:
    if not isinstance(document, dict) or not (
        _OWNER_ATTESTATION_REQUIRED_KEYS <= set(document) <= _OWNER_ATTESTATION_KEYS
    ):
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    if document.get("schema") != _OWNER_ATTESTATION_SCHEMA:
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    account_id = document["account_id"]
    if not _valid_local_account_id(account_id):
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    for field in ("confirmed_by", "reference"):
        if not _valid_ref_text(document[field], 200):
            raise ReadinessError("OWNER_ATTESTATION_INVALID")
    attested_at = _owner_attestation_attested_at(document["attested_at"], now)
    reserve_bps = document["cash_reserve_bps"]
    if type(reserve_bps) is not int or not 0 <= reserve_bps <= 9999:
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    payout = document["attested_utilised_payout_paise"]
    if type(payout) is not int or not 0 <= payout <= 10**14:
        raise ReadinessError("OWNER_ATTESTATION_INVALID")
    for flag in (
        "accept_null_utilised_as_zero",
        "accept_warning_only_action_coverage",
    ):
        if document[flag] is not True:
            raise ReadinessError("OWNER_ATTESTATION_INVALID")
    confirmations = _owner_attestation_gtt_confirmations(document)
    return {
        "schema": _OWNER_ATTESTATION_SCHEMA,
        "account_id": account_id,
        "confirmed_by": document["confirmed_by"],
        "attested_at": attested_at,
        "reference": document["reference"],
        "cash_reserve_bps": reserve_bps,
        "attested_utilised_payout_paise": payout,
        "accept_null_utilised_as_zero": True,
        "accept_warning_only_action_coverage": True,
        "gtt_status_confirmations": confirmations,
        "gtt_status_confirmations_digest": canonical_digest(
            sorted(confirmations.items())
        ),
    }


def _owner_attestation_reload(
    path: Path, now: datetime, prior_reads: int
) -> dict[str, Any]:
    try:
        return _load_owner_attestation(path, now=now)
    except ReadinessError:
        if prior_reads > 0:
            raise ReadinessError("OWNER_ATTESTATION_CHANGED") from None
        raise


def _load_owner_attestation(
    path: Path, *, now: datetime | None = None
) -> dict[str, Any]:
    """Load one strict owner-private rotation4-owner-attestation@v1 file."""
    reference_now = _owner_attestation_reference_now(now)
    try:
        raw, digest = _read_private_bytes_input(Path(path), "owner attestation")
    except (ReadinessError, OSError, ValueError, TypeError):
        raise ReadinessError("OWNER_ATTESTATION_UNSAFE") from None
    try:
        document = _parse_json_strict(
            raw, "OWNER_ATTESTATION_INVALID", "OWNER_ATTESTATION_INVALID"
        )
        validated = _owner_attestation_validated(document, reference_now)
    except ReadinessError:
        raise ReadinessError("OWNER_ATTESTATION_INVALID") from None
    return {**validated, "digest": digest}


def _owner_rms_entries_well_formed(rms: Any) -> bool:
    if not isinstance(rms, Mapping) or set(rms) != set(_RMS_FIELD_NAMES):
        return False
    for entry in rms.values():
        if not (
            isinstance(entry, tuple)
            and len(entry) == 2
            and entry[0] in _OWNER_RMS_STATUSES
        ):
            return False
        if entry[1] is not None and type(entry[1]) is not int:
            return False
    return True


def _owner_base_guard_ok(rms: Mapping[str, Any]) -> bool:
    return all(
        rms[field][0] == "PRESENT" and type(rms[field][1]) is int and rms[field][1] == 0
        for field in _OWNER_BASE_GUARD_FIELDS
    )


def _owner_nullable_guard_ok(rms: Mapping[str, Any]) -> bool:
    for field in _OWNER_NULLABLE_GUARD_FIELDS:
        status, value = rms[field]
        if status == "PRESENT":
            if type(value) is not int or value != 0:
                return False
        elif status not in {"NULL", "MISSING", "BLANK"}:
            return False
    return True


def _owner_positions_clear(snapshot: BrokerSnapshot) -> bool:
    """Require no open positions before owner-attested cash mode can apply.

    Open F&O and intraday positions intentionally fail ``owner_attested`` mode
    with ``OWNER_ATTESTATION_GUARD_FAILED``. Their derivative/margin exposure is
    not bounded by the cash-equity RMS fields, so there is no silent margin
    bypass; a separate verified funds statement or position clearance is
    required first.
    """
    for row in snapshot.positions.rows:
        if not isinstance(row, Mapping):
            return False
        quantity = row.get("quantity", 0)
        if type(quantity) is not int or quantity != 0:
            return False
    return True


def _owner_cash_guard_ok(funds: FundsSnapshot, rms_well_formed: bool, rms: Any) -> bool:
    if funds.provider_status != "OK":
        return False
    available = funds.available_paise
    net = funds.net_paise
    if type(available) is not int or available < 0 or type(net) is not int or net < 0:
        return False
    if not rms_well_formed:
        return True
    available_entry = rms["availablecash"]
    net_entry = rms["net"]
    return (
        available_entry[0] == "PRESENT"
        and available_entry[1] == available
        and net_entry[0] == "PRESENT"
        and net_entry[1] == net
    )


def _owner_payout_guard_ok(
    funds: FundsSnapshot,
    rms_well_formed: bool,
    rms: Any,
    attested_payout: int,
) -> bool:
    payout = funds.utilised_payout_paise
    if type(payout) is not int or payout < 0 or payout != attested_payout:
        return False
    if not rms_well_formed:
        return True
    status, value = rms["utilisedpayout"]
    return status == "PRESENT" and type(value) is int and value == attested_payout


def _owner_gtt_confirmation_pairs(
    attestation: Mapping[str, Any],
) -> tuple[tuple[str, str], ...] | None:
    if "gtt_status_confirmations" not in attestation:
        return ()
    raw = attestation["gtt_status_confirmations"]
    if not isinstance(raw, Mapping):
        return None
    pairs: list[tuple[str, str]] = []
    for rule_id, status in raw.items():
        if not _valid_ref_text(rule_id, 200):
            return None
        if not isinstance(status, str) or status not in TERMINAL_GTT_STATUSES:
            return None
        pairs.append((rule_id, status))
    return tuple(sorted(pairs))


def _owner_blank_gtt_status(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _owner_gtt_confirmation_snapshot(
    snapshot: BrokerSnapshot, attestation: Mapping[str, Any]
) -> tuple[BrokerSnapshot, bool]:
    pairs = _owner_gtt_confirmation_pairs(attestation)
    if pairs is None:
        return snapshot, True
    if not pairs:
        return snapshot, False
    rows = list(snapshot.gtts.rows)
    wanted = {rule_id for rule_id, _status in pairs}
    matches: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            continue
        rule_id = row.get("rule_id")
        if isinstance(rule_id, str) and rule_id in wanted:
            matches[rule_id].append(index)
    for rule_id, status in pairs:
        indices = matches.get(rule_id, [])
        if len(indices) != 1:
            return snapshot, True
        index = indices[0]
        row = rows[index]
        if not _owner_blank_gtt_status(row.get("status")):
            return snapshot, True
        updated_row = dict(row)
        updated_row["status"] = status
        rows[index] = updated_row
    new_section = replace(snapshot.gtts, rows=tuple(rows))
    return replace(snapshot, gtts=new_section), False


def _owner_attestation_provenance(
    attestation: Mapping[str, Any], *, applied: bool
) -> dict[str, Any]:
    pairs = _owner_gtt_confirmation_pairs(attestation) or ()
    return {
        "owner_attestation": applied,
        "owner_attestation_reference": attestation["reference"],
        "owner_attestation_digest": attestation["digest"],
        "owner_attestation_reserve_bps": attestation["cash_reserve_bps"],
        "owner_attestation_attested_at": attestation["attested_at"],
        "owner_attestation_gtt_confirmations": pairs,
        "owner_attestation_gtt_confirmations_digest": canonical_digest(pairs),
    }


def _owner_attestation_failure_snapshot(
    snapshot: BrokerSnapshot,
    attestation: Mapping[str, Any],
    blockers: Iterable[str],
) -> BrokerSnapshot:
    raw = snapshot.funds
    errors = tuple(sorted(set(raw.evidence_errors or ()) | set(blockers)))
    updated = _owner_attestation_provenance(attestation, applied=False)
    updated["evidence_errors"] = errors
    return replace(snapshot, funds=replace(raw, **updated))


def _owner_attestation_guard_blockers(
    snapshot: BrokerSnapshot,
    attestation: Mapping[str, Any],
) -> set[str]:
    raw = snapshot.funds
    rms = raw.rms_fields
    rms_well_formed = _owner_rms_entries_well_formed(rms)
    blockers: set[str] = set()
    if snapshot.account_id != attestation["account_id"]:
        blockers.add("OWNER_ATTESTATION_ACCOUNT_MISMATCH")
    if not _owner_cash_guard_ok(raw, rms_well_formed, rms):
        blockers.add("OWNER_ATTESTATION_CASH_INVALID")
    if not rms_well_formed or not (
        _owner_base_guard_ok(rms) and _owner_nullable_guard_ok(rms)
    ):
        blockers.add("OWNER_ATTESTATION_GUARD_FAILED")
    if not _owner_positions_clear(snapshot):
        blockers.add("OWNER_ATTESTATION_GUARD_FAILED")
    if not _owner_payout_guard_ok(
        raw,
        rms_well_formed,
        rms,
        attestation["attested_utilised_payout_paise"],
    ):
        blockers.add("OWNER_ATTESTATION_PAYOUT_CHANGED")
    return blockers


def _apply_owner_attestation(
    snapshot: BrokerSnapshot, attestation: Mapping[str, Any]
) -> BrokerSnapshot:
    """Apply the owner-attested usable-cash policy to one fresh raw read."""
    raw = snapshot.funds
    blockers = _owner_attestation_guard_blockers(snapshot, attestation)
    confirmed_snapshot, gtt_confirmation_invalid = _owner_gtt_confirmation_snapshot(
        snapshot, attestation
    )
    if gtt_confirmation_invalid:
        blockers.add("OWNER_ATTESTATION_GTT_CONFIRMATION_INVALID")
    if blockers:
        return _owner_attestation_failure_snapshot(snapshot, attestation, blockers)
    ceiling = min(raw.available_paise, raw.net_paise)
    reserve = (ceiling * attestation["cash_reserve_bps"] + 9999) // 10000
    usable = ceiling - reserve
    if usable <= 0:
        return _owner_attestation_failure_snapshot(
            snapshot,
            attestation,
            {"OWNER_ATTESTATION_RESERVE_EXHAUSTS_CASH"},
        )
    payout = attestation["attested_utilised_payout_paise"]
    reference = attestation["reference"]
    normalized_rms = {
        **raw.rms_fields,
        **dict.fromkeys(_OWNER_NULLABLE_GUARD_FIELDS, ("PRESENT", 0)),
    }
    updated = {
        "rms_fields": normalized_rms,
        "withdrawable_paise": usable,
        "component_inclusion": {},
        "component_attested_paise": {"payout": payout} if payout > 0 else None,
        "payout_status": "COMPLETED" if payout > 0 else "NONE",
        "payout_resolved": payout > 0,
        "payout_reference": reference if payout > 0 else None,
        "statement_reference": reference,
        "statement_date": None,
        "semantics": None,
        "evidence_schema": None,
        "evidence_errors": (),
        **_owner_attestation_provenance(attestation, applied=True),
    }
    return replace(confirmed_snapshot, funds=replace(raw, **updated))


def _owner_attestation_report_summary(
    funds: FundsSnapshot,
) -> dict[str, Any] | None:
    if not _owner_attestation_provenance_active(funds):
        return None
    return {
        "applied": bool(funds.owner_attestation),
        "cash_reserve_bps": funds.owner_attestation_reserve_bps,
        "reference": funds.owner_attestation_reference,
        "attested_at": funds.owner_attestation_attested_at,
        "digest": funds.owner_attestation_digest,
    }


def _owner_attestation_warnings(
    funds: FundsSnapshot, action_rows: Mapping[str, Any]
) -> set[str]:
    if not _owner_attestation_provenance_active(funds):
        return set()
    warnings = {"OWNER_ATTESTED_FUNDS_MODE"}
    if funds.owner_attestation_reserve_bps is not None:
        warnings.add(
            f"OWNER_ATTESTED_CASH_RESERVE_BPS:{funds.owner_attestation_reserve_bps}"
        )
    if any(
        isinstance(row, Mapping) and row.get("status") == "WARNINGS_ONLY_ACCEPTED"
        for row in action_rows.values()
    ):
        warnings.add("OWNER_ATTESTED_ACTION_COVERAGE")
    if funds.owner_attestation is True and funds.owner_attestation_gtt_confirmations:
        warnings.add(
            "OWNER_ATTESTED_GTT_CONFIRMATIONS:"
            f"{len(funds.owner_attestation_gtt_confirmations)}"
        )
    return warnings


def build_rms_capture_document(
    raw_response: Any,
    *,
    account_id: str,
    retrieved_at: str,
    client_code: str | None = None,
) -> dict[str, Any]:
    """Build a dated getRMS capture envelope from a saved raw response offline."""
    if (
        not isinstance(raw_response, dict)
        or raw_response.get("status") is not True
        or not isinstance(raw_response.get("data"), dict)
    ):
        raise ReadinessError("FUNDS_RMS_CAPTURE_RESPONSE_INVALID")
    if not _valid_local_account_id(account_id):
        raise ReadinessError("FUNDS_RMS_CAPTURE_ACCOUNT_INVALID")
    try:
        _iso_parse(retrieved_at, "retrieved_at")
    except ReadinessError:
        raise ReadinessError("FUNDS_RMS_CAPTURE_TIME_INVALID") from None
    _normalized_cc, cc_ok = _normalized_client_code(client_code)
    if not cc_ok:
        raise ReadinessError("FUNDS_RMS_CAPTURE_CLIENT_INVALID")
    normalized_value = (
        client_code if isinstance(client_code, str) and client_code != "" else None
    )
    return {
        "schema": _RMS_CAPTURE_SCHEMA,
        "account_id": account_id,
        "client_code": normalized_value,
        "retrieved_at": retrieved_at,
        "response": copy.deepcopy(raw_response),
    }


def pack_rms_capture(
    raw_path: Path,
    *,
    account_id: str,
    retrieved_at: str,
    client_code: str | None = None,
    output_path: Path,
) -> Path:
    """Wrap a saved raw getRMS JSON file into a private cache capture file."""
    raw, _digest = _read_private_bytes_input(Path(raw_path), "raw rms response")
    response = _parse_json_strict(
        raw, "FUNDS_RMS_CAPTURE_DUPLICATE_KEY", "FUNDS_RMS_CAPTURE_JSON_INVALID"
    )
    document = build_rms_capture_document(
        response,
        account_id=account_id,
        retrieved_at=retrieved_at,
        client_code=client_code,
    )
    target = Path(output_path)
    _write_private_file(
        target, json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    return _validate_private_output_path(target)


def _statement_amount_paise(value: Any, unit: str) -> tuple[int | None, str]:
    if value is None or (isinstance(value, str) and value == ""):
        return None, "MISSING"
    if unit == "INR":
        if (
            not isinstance(value, str)
            or re.fullmatch(r"(0|[1-9][0-9]{0,12})(\.[0-9]{1,2})?", value) is None
        ):
            return None, "INVALID"
        whole, _sep, frac = value.partition(".")
        paise = int(whole) * 100 + int(frac.ljust(2, "0"))
        return (
            (paise, "OK") if paise <= _MAX_STATEMENT_AMOUNT_PAISE else (None, "INVALID")
        )
    if type(value) is int:
        paise = value
    elif isinstance(value, str) and re.fullmatch(r"(0|[1-9][0-9]{0,17})", value):
        paise = int(value)
    else:
        return None, "INVALID"
    if paise < 0 or paise > _MAX_STATEMENT_AMOUNT_PAISE:
        return None, "INVALID"
    return paise, "OK"


def _statement_amount_values(
    stmt: Mapping[str, Any] | None, fail: Callable[[str], None]
) -> dict[str, int | None]:
    if stmt is None:
        return dict.fromkeys(_STATEMENT_AMOUNT_FIELDS, None)
    unit = stmt.get("amount_unit")
    if not isinstance(unit, str) or unit not in {"INR", "PAISE"}:
        fail("FUNDS_EVIDENCE_STATEMENT_AMOUNT_UNIT_INVALID")
        return dict.fromkeys(_STATEMENT_AMOUNT_FIELDS, None)
    values: dict[str, int | None] = {}
    for field in _STATEMENT_AMOUNT_FIELDS:
        amount, state = _statement_amount_paise(stmt.get(field), unit)
        if state == "MISSING":
            fail(f"FUNDS_EVIDENCE_STATEMENT_AMOUNT_{field.upper()}_MISSING")
        elif state == "INVALID":
            fail(f"FUNDS_EVIDENCE_STATEMENT_AMOUNT_{field.upper()}_INVALID")
        values[field] = amount
    return values


def _statement_payout_values(
    stmt: Mapping[str, Any] | None, fail: Callable[[str], None]
) -> tuple[str, bool, str | None]:
    if stmt is None:
        return "UNKNOWN", False, None
    raw_status = stmt.get("payout_status")
    status_valid = True
    if raw_status is None or (isinstance(raw_status, str) and raw_status == ""):
        fail("FUNDS_EVIDENCE_STATEMENT_PAYOUT_STATUS_MISSING")
        status_valid = False
        status = "UNKNOWN"
    elif (
        not isinstance(raw_status, str) or raw_status not in _STATEMENT_PAYOUT_STATUSES
    ):
        fail("FUNDS_EVIDENCE_STATEMENT_PAYOUT_STATUS_INVALID")
        status_valid = False
        status = "UNKNOWN"
    else:
        status = raw_status
    raw_resolved = stmt.get("payout_resolved")
    resolved_valid = True
    if raw_resolved is None or (isinstance(raw_resolved, str) and raw_resolved == ""):
        fail("FUNDS_EVIDENCE_STATEMENT_PAYOUT_RESOLVED_MISSING")
        resolved_valid = False
    elif type(raw_resolved) is not bool:
        fail("FUNDS_EVIDENCE_STATEMENT_PAYOUT_RESOLVED_INVALID")
        resolved_valid = False
    resolved = raw_resolved if type(raw_resolved) is bool else False
    raw_ref = stmt.get("payout_reference")
    if raw_ref is None or (isinstance(raw_ref, str) and raw_ref == ""):
        reference = None
        ref_valid = True
    elif _valid_ref_text(raw_ref, 200):
        reference = str(raw_ref)
        ref_valid = True
    else:
        fail("FUNDS_EVIDENCE_STATEMENT_PAYOUT_REFERENCE_INVALID")
        reference = None
        ref_valid = False
    if status_valid and resolved_valid and ref_valid:
        try:
            _evidence_payout(
                {
                    "payout_status": status,
                    "payout_resolved": resolved,
                    "payout_reference": reference,
                },
                allow_pending=True,
            )
        except ReadinessError as exc:
            fail(exc.code)
    return status, resolved, reference


def _statement_client_candidates(
    stmt: Mapping[str, Any] | None,
    cap: Mapping[str, Any] | None,
    expected_client_code: str | None,
) -> list[Any]:
    candidates: list[Any] = [stmt.get("client_code")] if stmt is not None else []
    if cap is not None:
        candidates.append(cap.get("client_code"))
        response = cap.get("response")
        data = response.get("data") if isinstance(response, Mapping) else None
        if isinstance(data, Mapping):
            candidates.extend(
                [data[key] for key in ("clientcode", "clientid") if key in data]
            )
    if expected_client_code is not None:
        candidates.append(expected_client_code)
    return candidates


def _statement_declared_codes(
    stmt: Mapping[str, Any] | None,
    cap: Mapping[str, Any] | None,
    expected_client_code: str | None,
    fail: Callable[[str], None],
) -> str | None:
    parsed = [
        _normalized_client_code(value)
        for value in _statement_client_candidates(stmt, cap, expected_client_code)
    ]
    codes = {code for code, ok in parsed if ok and code is not None}
    if any(not ok for _code, ok in parsed):
        fail("FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_INVALID")
    if len(codes) > 1:
        fail("FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_MISMATCH")
        return None
    return next(iter(codes), None)


def _verify_statement_identity(
    single_code: str | None,
    account_id: str | None,
    verifier: Callable[[str, str], bool] | None,
    fail: Callable[[str], None],
) -> None:
    if verifier is None or single_code is None or not account_id:
        return
    try:
        matched = bool(verifier(account_id, single_code))
    except Exception:  # noqa: BLE001 - identity verifier failures fail closed
        matched = False
    if not matched:
        fail("FUNDS_EVIDENCE_STATEMENT_IDENTITY_MISMATCH")


def _capture_rms_component_values(
    cap: Mapping[str, Any] | None, fail: Callable[[str], None]
) -> dict[str, int | None]:
    values: dict[str, int | None] = {}
    if cap is None:
        return values
    response = cap.get("response")
    data = response.get("data") if isinstance(response, Mapping) else None
    if (
        not isinstance(response, Mapping)
        or response.get("status") is not True
        or not isinstance(data, dict)
    ):
        fail("FUNDS_EVIDENCE_STATEMENT_RMS_RESPONSE_INVALID")
        return values
    mapped = _adapter_rms_fields(parse_rms_funds_evidence(data)) or {}
    for field in _RMS_FIELD_NAMES:
        entry = mapped.get(field)
        state = entry[0] if isinstance(entry, tuple) and len(entry) == 2 else "INVALID"
        val = entry[1] if isinstance(entry, tuple) and len(entry) == 2 else None
        component = _RMS_COMPONENT_BY_FIELD.get(field)
        if state != "PRESENT":
            fail(f"FUNDS_EVIDENCE_STATEMENT_RMS_FIELD_{state}_{field.upper()}")
        elif type(val) is not int:
            fail(f"FUNDS_EVIDENCE_STATEMENT_RMS_FIELD_INVALID_{field.upper()}")
        elif val < 0:
            fail(f"FUNDS_EVIDENCE_STATEMENT_RMS_FIELD_NEGATIVE_{field.upper()}")
        if component is not None:
            values[component] = val if type(val) is int and val >= 0 else None
    return values


def _check_statement_dispositions(
    inclusion: Mapping[str, str],
    dated_amounts: Mapping[str, int | None],
    fail: Callable[[str], None],
) -> None:
    for component in inclusion:
        amount = dated_amounts.get(component)
        if type(amount) is int and amount == 0:
            fail(f"FUNDS_EVIDENCE_STATEMENT_DISPOSITION_ZERO_{component.upper()}")
        elif not (type(amount) is int and amount > 0):
            fail(
                f"FUNDS_EVIDENCE_STATEMENT_DISPOSITION_AMOUNT_UNKNOWN_{component.upper()}"
            )
    for component in _ALL_COMPONENTS:
        amount = dated_amounts.get(component)
        if type(amount) is int and amount > 0 and component not in inclusion:
            fail(f"FUNDS_EVIDENCE_STATEMENT_DISPOSITION_MISSING_{component.upper()}")


def _statement_date_value(
    stmt: Mapping[str, Any] | None, observation: datetime, fail: Callable[[str], None]
) -> date | None:
    if stmt is None:
        return None
    raw = stmt.get("statement_date")
    if not isinstance(raw, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw) is None:
        fail("FUNDS_EVIDENCE_STATEMENT_DATE_INVALID")
        return None
    try:
        day = _date_parse(raw, "statement_date")
    except ReadinessError:
        fail("FUNDS_EVIDENCE_STATEMENT_DATE_INVALID")
        return None
    observed_day = observation.astimezone(IST).date()
    if day > observed_day:
        fail("FUNDS_EVIDENCE_STATEMENT_FUTURE")
    elif (observed_day - day).days > 7:
        fail("FUNDS_EVIDENCE_STATEMENT_STALE")
    return day


def _capture_time_check(
    cap: Mapping[str, Any] | None, observation: datetime, fail: Callable[[str], None]
) -> None:
    if cap is None:
        return
    raw = cap.get("retrieved_at")
    if not isinstance(raw, str):
        fail("FUNDS_EVIDENCE_STATEMENT_RMS_TIME_INVALID")
        return
    try:
        retrieved = _iso_parse(raw, "retrieved_at")
    except ReadinessError:
        fail("FUNDS_EVIDENCE_STATEMENT_RMS_TIME_INVALID")
        return
    if retrieved > observation:
        fail("FUNDS_EVIDENCE_STATEMENT_RMS_FUTURE")
    retrieved_day = retrieved.astimezone(IST).date()
    observed_day = observation.astimezone(IST).date()
    if (observed_day - retrieved_day).days > 7:
        fail("FUNDS_EVIDENCE_STATEMENT_RMS_STALE")


def _binder_account_ids(
    stmt: Mapping[str, Any] | None,
    cap: Mapping[str, Any] | None,
    expected_account_id: str | None,
    fail: Callable[[str], None],
) -> tuple[str | None, str | None]:
    stmt_aid: str | None = None
    cap_aid: str | None = None
    if stmt is not None:
        if _valid_local_account_id(stmt.get("account_id")):
            stmt_aid = str(stmt["account_id"])
        else:
            fail("FUNDS_EVIDENCE_STATEMENT_ACCOUNT_INVALID")
    if cap is not None:
        if _valid_local_account_id(cap.get("account_id")):
            cap_aid = str(cap["account_id"])
        else:
            fail("FUNDS_EVIDENCE_STATEMENT_ACCOUNT_INVALID")
    if stmt_aid is not None and cap_aid is not None and stmt_aid != cap_aid:
        fail("FUNDS_EVIDENCE_STATEMENT_ACCOUNT_MISMATCH")
    for aid in (stmt_aid, cap_aid):
        if (
            aid is not None
            and expected_account_id is not None
            and aid != expected_account_id
        ):
            fail("FUNDS_EVIDENCE_STATEMENT_ACCOUNT_MISMATCH")
    return stmt_aid, cap_aid


def _try_complete_funds_binding(
    *,
    stmt_aid: str | None,
    clean_ref: str,
    statement_day: date | None,
    amounts: Mapping[str, int | None],
    inclusion: Mapping[str, str],
    rms_amounts: Mapping[str, int],
    payout_status: str,
    payout_resolved: bool,
    payout_reference: str | None,
    stmt_sha: str | None,
    cap_sha: str | None,
    fail: Callable[[str], None],
) -> dict[str, Any] | None:
    if stmt_aid is None or statement_day is None:
        return None
    v2_doc = {
        "schema": _FUNDS_EVIDENCE_V2,
        "account_id": stmt_aid,
        "statement_reference": clean_ref,
        "statement_date": statement_day.isoformat(),
        "withdrawable_paise": amounts["withdrawable"],
        "components_paise": {
            f"{field}_paise": amounts[field] for field in _NON_RMS_COMPONENTS
        },
        "component_inclusion": dict(inclusion),
        "rms_component_amounts_paise": dict(rms_amounts),
        "payout_status": payout_status,
        "payout_resolved": payout_resolved,
        "payout_reference": payout_reference,
    }
    binding_digest = canonical_digest(
        {"statement_sha256": stmt_sha, "rms_capture_sha256": cap_sha, "v2": v2_doc}
    )
    try:
        return _parse_funds_evidence_document(v2_doc, binding_digest)
    except ReadinessError as exc:
        fail(exc.code)
        return None


def bind_funds_statement_sources(
    statement_path: Path | None,
    rms_capture_path: Path | None,
    *,
    observation_time: datetime,
    expected_account_id: str | None = None,
    expected_client_code: str | None = None,
    client_code_verifier: Callable[[str, str], bool] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Bind dated statement and getRMS capture inputs into unchanged v2 rules."""
    observation = _now_aware(observation_time, "observation_time")
    stmt = _load_funds_statement_extract(statement_path) if statement_path else None
    cap = _load_rms_capture(rms_capture_path) if rms_capture_path else None
    errors: list[str] = []

    def fail(code: str) -> None:
        errors.append(code)

    if stmt is None:
        fail("FUNDS_EVIDENCE_STATEMENT_SOURCE_MISSING")
    if cap is None:
        fail("FUNDS_EVIDENCE_STATEMENT_RMS_CAPTURE_MISSING")

    stmt_aid, cap_aid = _binder_account_ids(stmt, cap, expected_account_id, fail)
    raw_ref = stmt.get("statement_reference") if stmt is not None else None
    ref_label = raw_ref if _valid_ref_text(raw_ref, 200) else None
    if ref_label is None and stmt is not None:
        fail("FUNDS_EVIDENCE_STATEMENT_REFERENCE_INVALID")
    clean_ref = ref_label if ref_label is not None else "funds-statement-unverified"
    statement_day = _statement_date_value(stmt, observation, fail)
    _capture_time_check(cap, observation, fail)

    single_code = _statement_declared_codes(stmt, cap, expected_client_code, fail)
    check_aid = expected_account_id or stmt_aid or cap_aid
    _verify_statement_identity(single_code, check_aid, client_code_verifier, fail)

    amounts = _statement_amount_values(stmt, fail)
    payout_status, payout_resolved, payout_reference = _statement_payout_values(
        stmt, fail
    )
    rms_values = _capture_rms_component_values(cap, fail)
    dated_amounts: dict[str, int | None] = {
        field: amounts[field] for field in _NON_RMS_COMPONENTS
    }
    dated_amounts.update(rms_values)

    inclusion: dict[str, str] = {}
    raw_inclusion = stmt.get("component_inclusion") if stmt is not None else {}
    try:
        inclusion = _evidence_inclusion(raw_inclusion)
    except ReadinessError as exc:
        fail(exc.code)
    _check_statement_dispositions(inclusion, dated_amounts, fail)
    rms_amounts = {
        component: int(dated_amounts[component])
        for component in inclusion
        if component in _RMS_COMPONENTS
        and type(dated_amounts.get(component)) is int
        and int(dated_amounts[component]) > 0
    }
    non_rms_paise = {
        f"{field}_paise": int(amounts[field])
        for field in _NON_RMS_COMPONENTS
        if type(amounts.get(field)) is int
    }
    if not errors:
        try:
            _validate_evidence_inclusion(
                inclusion, non_rms_paise, payout_status, rms_amounts
            )
        except ReadinessError as exc:
            fail(exc.code)

    stmt_sha = stmt["digest"] if stmt is not None else None
    cap_sha = cap["digest"] if cap is not None else None
    resolution = None
    if not errors:
        resolution = _try_complete_funds_binding(
            stmt_aid=stmt_aid,
            clean_ref=clean_ref,
            statement_day=statement_day,
            amounts=amounts,
            inclusion=inclusion,
            rms_amounts=rms_amounts,
            payout_status=payout_status,
            payout_resolved=payout_resolved,
            payout_reference=payout_reference,
            stmt_sha=stmt_sha,
            cap_sha=cap_sha,
            fail=fail,
        )

    if resolution is None:
        binding_digest = canonical_digest(
            {"statement_sha256": stmt_sha, "rms_capture_sha256": cap_sha}
        )
        resolution = {
            "schema": _FUNDS_EVIDENCE_V2,
            "account_id": stmt_aid or cap_aid or expected_account_id,
            "statement_reference": clean_ref,
            "statement_date": statement_day,
            "payout_status": payout_status,
            "payout_resolved": False,
            "payout_reference": None,
            "digest": binding_digest,
            "evidence_errors": tuple(sorted(set(errors))),
        }
    code_list = sorted(set(resolution.get("evidence_errors") or ()))
    info = {
        "status": "BOUND" if not code_list else "BLOCKED",
        "evidence_errors": code_list,
        "unresolved_inputs": [
            {"code": code, "minimum_evidence": _statement_minimum_evidence(code)}
            for code in code_list
        ],
    }
    return resolution, info


def run_private_review(  # noqa: C901
    root: Path,
    *,
    ledger_path: Path | None = None,
    expected_account_id: str | None = None,
    cost_bps: int = 25,
    now: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
    market_builder: Callable[..., MarketEvidence] | None = None,
    funds_evidence_path: Path | None = None,
    record: bool = False,
    funds_statement_path: Path | None = None,
    rms_capture_path: Path | None = None,
    client_code_verifier: Callable[[str, str], bool] | None = None,
    expected_client_code: str | None = None,
    action_coverage_path: Path | None = None,
    admit_recovered_reference: bool = False,
    owner_attestation_path: Path | None = None,
) -> dict[str, Any]:
    """Run the real on-demand private review against registered read-only evidence."""
    stmt_path = Path(funds_statement_path) if funds_statement_path is not None else None
    cap_path = Path(rms_capture_path) if rms_capture_path is not None else None
    owner_path = (
        Path(owner_attestation_path) if owner_attestation_path is not None else None
    )
    if owner_path is not None and (
        funds_evidence_path is not None
        or stmt_path is not None
        or cap_path is not None
        or action_coverage_path is not None
    ):
        raise ReadinessError("OWNER_ATTESTATION_SOURCE_CONFLICT")
    if funds_evidence_path is not None and (
        stmt_path is not None or cap_path is not None
    ):
        raise ReadinessError("FUNDS_EVIDENCE_SOURCE_CONFLICT")
    statement_mode = stmt_path is not None or cap_path is not None
    if cost_bps not in STRESS_BPS_BY_COST:
        raise ReadinessError("UNSUPPORTED_COST_SCENARIO")
    root = _validate_private_data_root(root)
    if now is not None:
        _now_aware(now, "request_time")
    owner_attestation = (
        _load_owner_attestation(
            owner_path, now=now if now is not None else datetime.now(UTC)
        )
        if owner_path is not None
        else None
    )
    owner_accept_warnings = bool(
        owner_attestation is not None
        and owner_attestation["accept_warning_only_action_coverage"]
    )
    funds_path = Path(funds_evidence_path) if funds_evidence_path is not None else None
    if funds_path is not None:
        _load_funds_evidence(funds_path)
    if stmt_path is not None:
        _load_funds_statement_extract(stmt_path)
    if cap_path is not None:
        _load_rms_capture(cap_path)
    if action_coverage_path is not None:
        load_action_coverage_evidence(Path(action_coverage_path))
    using_default_io = snapshot_reader is None and market_builder is None
    account_id: str | None = None
    if using_default_io:
        try:
            accounts = list_accounts(root)
        except PortfolioError as exc:
            raise ReadinessError("BROKER_ACCOUNT_UNAVAILABLE", exc.code) from exc
        if len(accounts) != 1:
            raise ReadinessError("REGISTERED_ACCOUNT_COUNT_INVALID")
        account = accounts[0]
        if account.broker != "ANGEL_ONE":
            raise ReadinessError("BROKER_UNSUPPORTED", account.broker)
        if (
            expected_account_id is not None
            and account.account_id != expected_account_id
        ):
            raise ReadinessError("ACCOUNT_MISMATCH")
        account_id = account.account_id
    ledger_file = (
        Path(ledger_path)
        if ledger_path is not None
        else root / "rotation4-readiness" / "ledger.json"
    )
    ledger: dict[str, Any] | None = None
    if ledger_file.is_symlink():
        raise ReadinessError("UNSAFE_LEDGER_PATH")
    if ledger_file.exists():
        ledger = load_ledger(ledger_file)
        if account_id is not None and ledger["account_id"] != account_id:
            raise ReadinessError("LEDGER_ACCOUNT_MISMATCH")
        if (
            expected_account_id is not None
            and ledger["account_id"] != expected_account_id
        ):
            raise ReadinessError("LEDGER_ACCOUNT_MISMATCH")
        if account_id is None:
            account_id = ledger["account_id"]
    if expected_account_id is not None and account_id is None:
        account_id = expected_account_id
    ledger_symbols = (
        set()
        if ledger is None
        else {
            str(lot["symbol"])
            for lot in [
                *ledger.get("strategy_lots", []),
                *ledger.get("external_holdings", []),
            ]
        }
    )
    reader = snapshot_reader or _default_private_snapshot_reader
    builder = market_builder or build_real_market_evidence
    owner_reads = 0
    owner_seen_digest: str | None = None
    latest_completed_session: str | None = None

    def read_pair() -> tuple[BrokerSnapshot, MarketEvidence]:
        nonlocal owner_reads, owner_seen_digest, latest_completed_session
        observed_at = now if now is not None else datetime.now(UTC)
        if owner_path is not None:
            owner_before = _owner_attestation_reload(
                owner_path, observed_at, owner_reads
            )
            raw_snapshot = reader(root, observed_at, account_id)
            owner_after = _owner_attestation_reload(
                owner_path, observed_at, owner_reads
            )
            if owner_before["digest"] != owner_after["digest"] or (
                owner_seen_digest is not None
                and owner_after["digest"] != owner_seen_digest
            ):
                raise ReadinessError("OWNER_ATTESTATION_CHANGED")
            owner_seen_digest = owner_after["digest"]
            owner_reads += 1
            snapshot = _apply_owner_attestation(raw_snapshot, owner_after)
            evidence = builder(
                root=root,
                ledger_symbols=ledger_symbols,
                now=now,
                admit_recovered_reference=admit_recovered_reference,
            )
            owner_final = _owner_attestation_reload(
                owner_path, observed_at, owner_reads
            )
            if owner_final["digest"] != owner_after["digest"]:
                raise ReadinessError("OWNER_ATTESTATION_CHANGED")
        elif not statement_mode:
            resolution = (
                _load_funds_evidence(funds_path) if funds_path is not None else None
            )
            snapshot = _apply_funds_evidence(
                reader(root, observed_at, account_id), resolution
            )
            evidence = builder(
                root=root,
                ledger_symbols=ledger_symbols,
                now=now,
                admit_recovered_reference=admit_recovered_reference,
            )
        else:
            raw_snapshot = reader(root, observed_at, account_id)
            verifier = client_code_verifier
            if verifier is None and using_default_io:

                def _registry_verifier(aid: str, cc: str) -> bool:
                    return identity_matches(root, account_id=aid, client_code=cc)

                verifier = _registry_verifier
            resolution, _binding = bind_funds_statement_sources(
                stmt_path,
                cap_path,
                observation_time=raw_snapshot.observed_at,
                expected_account_id=account_id
                or expected_account_id
                or raw_snapshot.account_id,
                expected_client_code=expected_client_code,
                client_code_verifier=verifier,
            )
            snapshot = _apply_funds_evidence(raw_snapshot, resolution)
            evidence = builder(
                root=root,
                ledger_symbols=ledger_symbols,
                now=now,
                admit_recovered_reference=admit_recovered_reference,
            )
        if action_coverage_path is not None:
            bundle_doc, bundle_sha = _load_action_coverage_file(
                Path(action_coverage_path)
            )
            reconcile_for_coverage: Mapping[str, Any] | None = None
            if ledger is not None:
                try:
                    reconcile_for_coverage = reconcile_ledger_to_snapshot(
                        ledger, snapshot
                    )
                except Exception:  # noqa: BLE001 - best-effort coverage symbol set
                    reconcile_for_coverage = None
            evidence = apply_action_coverage(
                evidence,
                bundle_doc,
                required_symbols=_coverage_required_symbols(
                    ledger, snapshot, reconcile_for_coverage
                ),
                ledger_symbols=ledger_symbols,
                source_bundle_sha256=bundle_sha,
            )
        latest_completed_session = evidence.latest_completed_session
        return snapshot, evidence

    snapshot, evidence = read_pair()
    if ledger is None:
        snapshot_check = verify_snapshot(snapshot, account_id or snapshot.account_id)
        scan = (
            evidence.scans.get(evidence.latest_completed_session)
            if evidence.latest_completed_session
            else None
        )
        required = set(scan.shortlist) if scan is not None else set()
        market = verify_market_evidence(
            evidence,
            required_symbols=required,
            admit_recovered_reference=admit_recovered_reference,
            accept_warning_only_action_coverage=owner_accept_warnings,
        )
        blockers: set[str] = {
            "OPENING_LEDGER_MISSING",
            *snapshot_check["blockers"],
            *market["blockers"],
            *_account_observation_blockers(snapshot, evidence, evidence.request_time),
        }
        initial_check = snapshot_check
        recheck_issues: list[str] = []
        second_snapshot: BrokerSnapshot | None = None
        try:
            second_snapshot, second_evidence = read_pair()
        except ReadinessError as exc:
            recheck_issues = sorted({"RECHECK_FAILED", f"RECHECK_FAILED_{exc.code}"})
            if exc.code == "OWNER_ATTESTATION_CHANGED":
                recheck_issues = sorted({*recheck_issues, "OWNER_ATTESTATION_CHANGED"})
            blockers.update(recheck_issues)
        except Exception:  # noqa: BLE001 - recheck boundary must fail closed
            recheck_issues = ["RECHECK_FAILED"]
            blockers.add("RECHECK_FAILED")
            second_snapshot = None
        else:
            recheck_issues = _recheck_blockers(
                snapshot,
                evidence,
                second_snapshot,
                second_evidence,
                required_symbols=required,
                admit_recovered_reference=admit_recovered_reference,
                accept_warning_only_action_coverage=owner_accept_warnings,
            )
            blockers.update(recheck_issues)
        new_check = _refreshed_snapshot_check(
            initial_check, recheck_issues, second_snapshot, snapshot
        )
        blockers.difference_update(initial_check["blockers"])
        blockers.update(new_check["blockers"])
        blockers.update(recheck_issues)
        snapshot_check = new_check
        report = _blocked_private_report(
            snapshot=snapshot,
            evidence=evidence,
            snapshot_check=snapshot_check,
            market=market,
            blockers=sorted(blockers),
            cost_bps=cost_bps,
        )
        return {
            "report": report,
            "ledger_loaded": False,
            "record_status": "NO_LEDGER" if record else None,
            "latest_completed_session": latest_completed_session,
            "warnings": sorted(
                set(evidence.evidence_warnings) | set(snapshot_check["warnings"])
            ),
        }

    def recheck() -> tuple[BrokerSnapshot, MarketEvidence]:
        return read_pair()

    report = run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        cost_bps=cost_bps,
        recheck=recheck,
        admit_recovered_reference=admit_recovered_reference,
        accept_warning_only_action_coverage=owner_accept_warnings,
    )
    record_status = None
    if record:
        recorded = record_review(ledger_file, report)
        record_status = recorded["status"]
    return {
        "report": report,
        "ledger_loaded": True,
        "record_status": record_status,
        "latest_completed_session": latest_completed_session,
        "warnings": sorted(
            set(report.get("warnings", [])) | set(evidence.evidence_warnings)
        ),
    }


_SOURCE_TRANSITION_TERMINAL_ORDER_STATES = frozenset(
    {"REJECTED", "CANCELLED", "EXPIRED", "FILLED"}
)


def _validate_transition_source_ledger(source_ledger: Mapping[str, Any]) -> None:
    try:
        _ledger_validate(source_ledger)
        replay = replay_ledger(source_ledger)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ReadinessError("TRANSITION_SOURCE_LEDGER_INVALID") from exc
    if replay.get("status") != "REPLAY_MATCH":
        raise ReadinessError("TRANSITION_SOURCE_LEDGER_INVALID")


def _source_transition_allocation_blockers(
    allocations: Mapping[str, Any],
) -> set[str]:
    codes: set[str] = set()
    for key in PHASE_KEYS:
        part = allocations.get(key, {})
        if not isinstance(part, Mapping):
            continue
        if part.get("reservations_paise", 0) != 0:
            codes.add("TRANSITION_SOURCE_RESERVATIONS_OPEN")
        if part.get("pending_sales") or part.get("unsettled_cash_paise", 0) != 0:
            codes.add("TRANSITION_SOURCE_UNSETTLED_STATE")
    return codes


def _source_transition_state_blockers(source_ledger: Mapping[str, Any]) -> set[str]:
    codes: set[str] = set()
    orders = source_ledger.get("orders", [])
    if isinstance(orders, (list, tuple)) and any(
        not isinstance(order, Mapping)
        or order.get("status") not in _SOURCE_TRANSITION_TERMINAL_ORDER_STATES
        for order in orders
    ):
        codes.add("TRANSITION_SOURCE_OPEN_ORDERS")
    allocations = source_ledger.get("allocations", {})
    if isinstance(allocations, Mapping):
        codes |= _source_transition_allocation_blockers(allocations)
    strategy_lots = source_ledger.get("strategy_lots", [])
    if isinstance(strategy_lots, (list, tuple)) and any(
        isinstance(lot, Mapping) and int(lot.get("unsettled_shares", 0)) > 0
        for lot in strategy_lots
    ):
        codes.add("TRANSITION_SOURCE_UNSETTLED_STATE")
    if source_ledger.get("pending_external_markers"):
        codes.add("TRANSITION_SOURCE_UNRESOLVED_MARKERS")
    return codes


def source_transition_blockers(
    source_ledger: Mapping[str, Any], *, target_account_id: str | None = None
) -> list[str]:
    """Return clean-source gates for transitioning away from a settled ledger."""
    if not isinstance(source_ledger, Mapping):
        raise ReadinessError("TRANSITION_SOURCE_LEDGER_INVALID")
    _validate_transition_source_ledger(source_ledger)
    codes = _source_transition_state_blockers(source_ledger)
    if (
        target_account_id is not None
        and source_ledger.get("account_id") == target_account_id
    ):
        codes.add("TRANSITION_SOURCE_ACCOUNT_SAME")
    return sorted(codes)


def reconcile_and_save_external_trade(
    root: Path,
    *,
    ledger_path: Path,
    trade_id: str,
    source_receipt: str,
    isin: str | None = None,
    session: str | None = None,
    request_time: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
) -> dict[str, Any]:
    """Reconcile one broker-evidenced external trade and save only on apply."""
    ledger_file = Path(ledger_path)
    ledger = load_ledger(ledger_file)
    expected_digest = canonical_digest(ledger)
    obs = _now_aware(
        request_time if request_time is not None else datetime.now(UTC),
        "request_time",
    )
    private_root = _validate_private_data_root(Path(root))
    reader = snapshot_reader or _default_private_snapshot_reader
    snapshot = reader(private_root, obs, ledger["account_id"])
    result = reconcile_external_manual_trade(
        ledger,
        trade_id=trade_id,
        source_receipt=source_receipt,
        snapshot=snapshot,
        request_time=obs,
        isin=isin,
        session=session,
    )
    if result["status"] == "EXTERNAL_ACTIVITY_APPLIED":
        save_ledger(ledger_file, ledger, expected_digest=expected_digest)
    return result


def _verify_sync_snapshot_scope(
    ledger: Mapping[str, Any],
    snapshot: BrokerSnapshot,
    request_time: datetime,
    section: str,
    code_account: str,
    code_invalid: str,
    allowed_statuses: set[str],
) -> tuple[datetime, datetime]:
    if snapshot.account_id != ledger.get("account_id") or any(
        returned != snapshot.account_id for returned in snapshot.returned_account_ids
    ):
        raise ReadinessError(code_account)
    try:
        observed_at = _now_aware(snapshot.observed_at, "observed_at")
    except ReadinessError as exc:
        raise ReadinessError(code_invalid) from exc
    now = _now_aware(request_time, "request_time")
    if (
        observed_at > now + timedelta(seconds=1)
        or observed_at.astimezone(IST).date() != now.astimezone(IST).date()
    ):
        raise ReadinessError(code_invalid)
    section_read: Any = getattr(snapshot, section)
    if (
        not isinstance(section_read.status, str)
        or section_read.status not in allowed_statuses
        or not section_read.pagination_complete
        or section_read.limitation
        or section_read.limitations
        or (section_read.status == "CONFIRMED_EMPTY" and section_read.rows)
        or not all(isinstance(row, Mapping) for row in section_read.rows)
    ):
        raise ReadinessError(code_invalid)
    return observed_at, now


def _validate_sync_rule_ids(
    rule_ids: Sequence[str] | None,
    ledger_ids: set[str],
    broker_ids: set[str],
) -> set[str] | None:
    if rule_ids is None:
        return None
    if isinstance(rule_ids, (str, bytes)) or not isinstance(rule_ids, Sequence):
        raise ReadinessError("GTT_SYNC_RULE_INVALID")
    requested: set[str] = set()
    for raw in rule_ids:
        if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
            raise ReadinessError("GTT_SYNC_RULE_INVALID")
        if raw not in ledger_ids and raw not in broker_ids:
            raise ReadinessError("GTT_RULE_NOT_FOUND")
        requested.add(raw)
    return requested


def _validate_sync_order_ids(
    order_ids: Sequence[str] | None,
    ledger_order_ids: set[str],
) -> set[str] | None:
    if order_ids is None:
        return None
    if isinstance(order_ids, (str, bytes)) or not isinstance(order_ids, Sequence):
        raise ReadinessError("ORDER_SYNC_ORDER_INVALID")
    requested: set[str] = set()
    for raw in order_ids:
        if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
            raise ReadinessError("ORDER_SYNC_ORDER_INVALID")
        if raw not in ledger_order_ids:
            raise ReadinessError("ORDER_NOT_FOUND")
        requested.add(raw)
    return requested


def _ledger_order_ids(ledger: Mapping[str, Any]) -> set[str]:
    orders = ledger.get("orders", [])
    if not isinstance(orders, list):
        return set()
    return {str(row.get("order_id")) for row in orders if isinstance(row, Mapping)}


def _gtt_broker_ids(snapshot: BrokerSnapshot) -> set[str]:
    return {
        str(row.get("rule_id"))
        for row in snapshot.gtts.rows
        if isinstance(row, Mapping) and str(row.get("rule_id") or "")
    }


def _parse_last_gtt_event_observed(event: Any) -> datetime:
    if not isinstance(event, Mapping):
        raise ReadinessError("GTT_SYNC_TIME_REGRESSION")
    try:
        return _iso_parse(str(event.get("observed_at")), "observed_at")
    except ReadinessError as exc:
        raise ReadinessError("GTT_SYNC_TIME_REGRESSION") from exc


def _gtt_6key_from_broker(
    rule_id: str,
    broker_row: Mapping[str, Any],
    *,
    force_status: str | None = None,
) -> dict[str, Any]:
    status = (
        force_status
        if force_status is not None
        else str(broker_row.get("status") or "").strip().upper()
    )
    return {
        "rule_id": rule_id,
        "symbol": str(broker_row.get("symbol")),
        "side": str(broker_row.get("side") or "").upper(),
        "quantity": broker_row.get("quantity"),
        "status": status,
        "managed_by": "EXTERNAL",
    }


def _gtt_status_sync_ops(
    rules: Sequence[Mapping[str, Any]],
    snapshot: BrokerSnapshot,
    requested: set[str] | None,
) -> list[tuple[str, str, dict[str, Any]]]:
    broker_rows = _broker_gtt_rows(snapshot)
    ops: list[tuple[str, str, dict[str, Any]]] = []
    for rule in sorted(rules, key=lambda item: str(item.get("rule_id"))):
        rule_id = str(rule.get("rule_id"))
        if requested is not None and rule_id not in requested:
            continue
        if rule.get("classification") != "STATUS_CHANGE" or (
            rule.get("sync_eligible") is not True
        ):
            continue
        broker_row = broker_rows.get(rule_id)
        if broker_row is None:
            continue
        ops.append(
            (
                "STATUS_SYNC",
                rule_id,
                _gtt_6key_from_broker(rule_id, broker_row),
            )
        )
    return ops


def _gtt_register_ops(
    ledger: Mapping[str, Any],
    snapshot: BrokerSnapshot,
    requested: set[str] | None,
) -> list[tuple[str, str, dict[str, Any]]]:
    account_mode = ledger.get("account_mode", "SHARED")
    ledger_ids = set(_ledger_gtt_rows(ledger))
    ops: list[tuple[str, str, dict[str, Any]]] = []
    for row in snapshot.gtts.rows:
        if not isinstance(row, Mapping):
            continue
        rule_id = row.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            continue
        if rule_id in ledger_ids:
            continue
        status = str(row.get("status") or "").strip().upper()
        quantity = row.get("quantity")
        symbol = row.get("symbol")
        side = str(row.get("side") or "").upper()
        gtt_type = row.get("gtt_type")
        eligible = (
            status == "NEW"
            and type(quantity) is int
            and quantity > 0
            and isinstance(symbol, str)
            and bool(symbol.strip())
            and side in {"BUY", "SELL"}
            and (gtt_type is None or str(gtt_type).upper() == "SINGLE")
        )
        if not eligible:
            continue
        if requested is not None and rule_id not in requested:
            continue
        if account_mode == "DEDICATED":
            if requested is not None:
                raise ReadinessError("EXTERNAL_GTT_ON_DEDICATED_ACCOUNT")
            continue
        ops.append(
            (
                "REGISTER_EXTERNAL",
                rule_id,
                _gtt_6key_from_broker(rule_id, row, force_status="NEW"),
            )
        )
    ops.sort(key=lambda item: item[1])
    return ops


def sync_external_gtts(
    ledger: dict[str, Any],
    snapshot: BrokerSnapshot,
    *,
    source_receipt: str,
    request_time: datetime,
    rule_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Apply verified GTT status changes or external registrations to the ledger."""
    if not isinstance(source_receipt, str) or not source_receipt.strip():
        raise ReadinessError("GTT_SYNC_EVIDENCE_INVALID")
    observed_at, _now = _verify_sync_snapshot_scope(
        ledger,
        snapshot,
        request_time,
        "gtts",
        "GTT_SYNC_ACCOUNT_MISMATCH",
        "GTT_SYNC_SNAPSHOT_INVALID",
        {"OK"},
    )
    if _gtt_duplicate_rule_ids(snapshot):
        raise ReadinessError("DUPLICATE_GTT_RULE_ID")
    prior_events = ledger.get("external_gtt_events", [])
    if isinstance(prior_events, list) and prior_events:
        last_observed = _parse_last_gtt_event_observed(prior_events[-1])
        if observed_at < last_observed:
            raise ReadinessError("GTT_SYNC_TIME_REGRESSION")
    ledger_ids = set(_ledger_gtt_rows(ledger))
    broker_ids = _gtt_broker_ids(snapshot)
    requested = _validate_sync_rule_ids(rule_ids, ledger_ids, broker_ids)
    reconciliation = _reconcile_gtts(ledger, snapshot)
    operations = _gtt_status_sync_ops(reconciliation["rules"], snapshot, requested)
    operations.extend(_gtt_register_ops(ledger, snapshot, requested))
    candidate = copy.deepcopy(ledger)
    existing_raw = candidate.get("external_gtt_events", [])
    if not isinstance(existing_raw, list):
        raise ReadinessError("LEDGER_EXTERNAL_GTT_EVENTS_INVALID")
    existing_ids = {
        event["event_id"]
        for event in existing_raw
        if isinstance(event, Mapping) and isinstance(event.get("event_id"), str)
    }
    gtt_acc = copy.deepcopy(candidate.get("external_gtts", []))
    snapshot_digest = snapshot.digest()
    new_events: list[dict[str, Any]] = []
    for kind, rule_id, gtt in operations:
        core = {
            "rule_id": rule_id,
            "kind": kind,
            "observed_at": observed_at.isoformat(),
            "snapshot_digest": snapshot_digest,
            "source_receipt": source_receipt.strip(),
            "gtt": gtt,
        }
        core_digest = canonical_digest(core)
        event_id = f"gtt-evt:{core_digest}"
        without_digest = {**core, "event_id": event_id}
        event = {
            **without_digest,
            "digest": canonical_digest(without_digest),
        }
        if event["event_id"] in existing_ids:
            continue
        gtt_acc = _apply_external_gtt_event(gtt_acc, event)
        new_events.append(event)
        existing_ids.add(event["event_id"])
    if not new_events:
        return {
            "status": "GTT_SYNC_NO_CHANGES",
            "applied_count": 0,
        }
    candidate["external_gtts"] = gtt_acc
    candidate["external_gtt_events"] = [*existing_raw, *new_events]
    candidate["revision"] = int(candidate.get("revision", 0)) + 1
    _ledger_validate(candidate)
    if replay_ledger(candidate).get("status") != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH")
    ledger.clear()
    ledger.update(candidate)
    return {
        "status": "EXTERNAL_GTT_SYNC_APPLIED",
        "applied_count": len(new_events),
    }


def reconcile_and_save_gtt_sync(
    root: Path,
    *,
    ledger_path: Path,
    source_receipt: str,
    rule_ids: Sequence[str] | None = None,
    request_time: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
) -> dict[str, Any]:
    ledger_file = Path(ledger_path)
    ledger = load_ledger(ledger_file)
    expected_digest = canonical_digest(ledger)
    obs = _now_aware(
        request_time if request_time is not None else datetime.now(UTC),
        "request_time",
    )
    private_root = _validate_private_data_root(Path(root))
    reader = snapshot_reader or _default_private_snapshot_reader
    snapshot = reader(private_root, obs, ledger["account_id"])
    result = sync_external_gtts(
        ledger,
        snapshot,
        source_receipt=source_receipt,
        request_time=obs,
        rule_ids=rule_ids,
    )
    if result["applied_count"] > 0:
        save_ledger(ledger_file, ledger, expected_digest=expected_digest)
    return result


def reconcile_order_statuses(
    ledger: dict[str, Any],
    snapshot: BrokerSnapshot,
    *,
    source_receipt: str,
    request_time: datetime,
    order_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Apply verified status-only transitions for real manual strategy orders."""
    if not isinstance(source_receipt, str) or not source_receipt.strip():
        raise ReadinessError("ORDER_SYNC_EVIDENCE_INVALID")
    _verify_sync_snapshot_scope(
        ledger,
        snapshot,
        request_time,
        "orders",
        "ORDER_SYNC_ACCOUNT_MISMATCH",
        "ORDER_SYNC_SNAPSHOT_INVALID",
        {"OK", "CONFIRMED_EMPTY"},
    )
    requested = _validate_sync_order_ids(order_ids, _ledger_order_ids(ledger))
    pending_orders = _reconcile_pending_orders(ledger, snapshot)["pending_orders"]
    considered = [
        entry
        for entry in pending_orders
        if requested is None or entry.get("order_id") in requested
    ]
    candidate = copy.deepcopy(ledger)
    applied_count = 0
    applied_ids: set[str] = set()
    for entry in considered:
        if entry.get("sync_eligible") is not True:
            continue
        target_status = entry.get("target_status")
        order_id = entry.get("order_id")
        if target_status is None:
            continue
        for order in candidate["orders"]:
            if isinstance(order, dict) and order.get("order_id") == order_id:
                order["status"] = target_status
                order["broker_status_updated"] = True
                order["broker_status_reference"] = source_receipt.strip()
                applied_count += 1
                applied_ids.add(str(order_id))
                break
    skipped = [
        {
            "order_id": entry.get("order_id"),
            "reason_code": entry.get("reason_code") or "NOT_ELIGIBLE",
        }
        for entry in considered
        if str(entry.get("order_id")) not in applied_ids
    ]
    if applied_count == 0:
        return {
            "status": "ORDER_SYNC_NO_CHANGES",
            "applied_count": 0,
            "skipped": skipped,
        }
    _recompute_reservations(candidate)
    candidate["revision"] = int(candidate.get("revision", 0)) + 1
    _ledger_validate(candidate)
    if replay_ledger(candidate).get("status") != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH")
    ledger.clear()
    ledger.update(candidate)
    return {
        "status": "ORDER_SYNC_APPLIED",
        "applied_count": applied_count,
        "skipped": skipped,
    }


def reconcile_and_save_order_statuses(
    root: Path,
    *,
    ledger_path: Path,
    source_receipt: str,
    order_ids: Sequence[str] | None = None,
    request_time: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
) -> dict[str, Any]:
    ledger_file = Path(ledger_path)
    ledger = load_ledger(ledger_file)
    expected_digest = canonical_digest(ledger)
    obs = _now_aware(
        request_time if request_time is not None else datetime.now(UTC),
        "request_time",
    )
    private_root = _validate_private_data_root(Path(root))
    reader = snapshot_reader or _default_private_snapshot_reader
    snapshot = reader(private_root, obs, ledger["account_id"])
    result = reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt=source_receipt,
        request_time=obs,
        order_ids=order_ids,
    )
    if result["applied_count"] > 0:
        save_ledger(ledger_file, ledger, expected_digest=expected_digest)
    return result


def _strategy_session_from_snapshot(
    trade: Mapping[str, Any], snapshot: BrokerSnapshot
) -> str | None:
    trade_id = trade.get("trade_id")
    if not isinstance(trade_id, str) or not trade_id.strip():
        return None
    matches = [
        row
        for row in snapshot.trades.rows
        if isinstance(row, Mapping) and str(row.get("trade_id")) == trade_id
    ]
    if len(matches) != 1:
        return None
    reported = matches[0].get("reported_at")
    if not isinstance(reported, str) or not reported.strip():
        return None
    try:
        kind, value = _parse_broker_timestamp(reported, "trade reported_at")
    except ReadinessError:
        return None
    if kind == "date":
        return value.isoformat()
    if kind == "datetime":
        return value.astimezone(IST).date().isoformat()
    return None


def reconcile_strategy_trade_checked(
    ledger: dict[str, Any],
    *,
    trade: Mapping[str, Any],
    allocation: str,
    isin: str,
    net_cash_paise: int,
    source_receipt: str,
    snapshot: BrokerSnapshot,
    request_time: datetime,
    session: str | None = None,
) -> dict[str, Any]:
    candidate = copy.deepcopy(ledger)
    effective_session = session
    if (
        effective_session is None
        and isinstance(trade, Mapping)
        and trade.get("reported_at") is None
    ):
        effective_session = _strategy_session_from_snapshot(trade, snapshot)
    result = reconcile_manual_strategy_trade(
        candidate,
        trade=trade,
        allocation=allocation,
        isin=isin,
        net_cash_paise=net_cash_paise,
        source_receipt=source_receipt,
        snapshot=snapshot,
        request_time=request_time,
        session=effective_session,
    )
    if result["status"] == "DUPLICATE_FILL_IGNORED":
        return result
    _ledger_validate(candidate)
    if replay_ledger(candidate).get("status") != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH")
    ledger.clear()
    ledger.update(candidate)
    return result


def reconcile_and_save_strategy_trade(
    root: Path,
    *,
    ledger_path: Path,
    trade: Mapping[str, Any],
    allocation: str,
    isin: str,
    net_cash_paise: int,
    source_receipt: str,
    session: str | None = None,
    request_time: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
) -> dict[str, Any]:
    ledger_file = Path(ledger_path)
    ledger = load_ledger(ledger_file)
    expected_digest = canonical_digest(ledger)
    obs = _now_aware(
        request_time if request_time is not None else datetime.now(UTC),
        "request_time",
    )
    private_root = _validate_private_data_root(Path(root))
    reader = snapshot_reader or _default_private_snapshot_reader
    snapshot = reader(private_root, obs, ledger["account_id"])
    result = reconcile_strategy_trade_checked(
        ledger,
        trade=trade,
        allocation=allocation,
        isin=isin,
        net_cash_paise=net_cash_paise,
        source_receipt=source_receipt,
        snapshot=snapshot,
        request_time=obs,
        session=session,
    )
    if result["status"] == "RECONCILED_FILL_APPLIED":
        save_ledger(ledger_file, ledger, expected_digest=expected_digest)
    return result


def _validate_settlement_purchase_items(items: Sequence[Any]) -> None:
    seen: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, Mapping) or set(item) != {
            "allocation",
            "symbol",
            "shares",
        }:
            raise ReadinessError("SETTLEMENT_EVIDENCE_ITEM_INVALID")
        allocation = item.get("allocation")
        symbol = item.get("symbol")
        shares = item.get("shares")
        if (
            allocation not in PHASE_KEYS
            or not isinstance(symbol, str)
            or not symbol.strip()
            or type(shares) is not int
            or shares <= 0
        ):
            raise ReadinessError("SETTLEMENT_EVIDENCE_ITEM_INVALID")
        key = (str(allocation), symbol)
        if key in seen:
            raise ReadinessError("SETTLEMENT_EVIDENCE_ITEM_INVALID")
        seen.add(key)


def _validate_settlement_sale_items(items: Sequence[Any]) -> None:
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping) or set(item) != {"fill_id"}:
            raise ReadinessError("SETTLEMENT_EVIDENCE_ITEM_INVALID")
        fill_id = item.get("fill_id")
        if not isinstance(fill_id, str) or not fill_id.strip():
            raise ReadinessError("SETTLEMENT_EVIDENCE_ITEM_INVALID")
        if fill_id in seen:
            raise ReadinessError("SETTLEMENT_EVIDENCE_ITEM_INVALID")
        seen.add(fill_id)


def _validate_settlement_evidence(
    ledger: Mapping[str, Any],
    evidence: Mapping[str, Any],
    request_time: datetime,
) -> tuple[datetime, str]:
    request_time = _now_aware(request_time, "request_time")
    if (
        not isinstance(evidence, Mapping)
        or set(evidence) != _SETTLEMENT_EVIDENCE_KEYS
        or evidence.get("schema") != _SETTLEMENT_EVIDENCE_SCHEMA
    ):
        raise ReadinessError("SETTLEMENT_EVIDENCE_SCHEMA_INVALID")
    account_id = evidence.get("account_id")
    if (
        not isinstance(account_id, str)
        or not account_id.strip()
        or account_id != ledger.get("account_id")
    ):
        raise ReadinessError("SETTLEMENT_EVIDENCE_ACCOUNT_MISMATCH")
    statement_reference = evidence.get("statement_reference")
    if not isinstance(statement_reference, str) or not statement_reference.strip():
        raise ReadinessError("SETTLEMENT_EVIDENCE_INVALID")
    try:
        statement_date = _date_parse(evidence.get("statement_date"), "statement_date")
    except ReadinessError as exc:
        raise ReadinessError("SETTLEMENT_EVIDENCE_INVALID") from exc
    try:
        settled_at = _iso_parse(evidence.get("settled_at"), "settled_at")
    except ReadinessError as exc:
        raise ReadinessError("SETTLEMENT_EVIDENCE_INVALID") from exc
    settled_day = settled_at.astimezone(IST).date()
    request_day = request_time.astimezone(IST).date()
    if (
        settled_at > request_time + timedelta(seconds=1)
        or settled_day > request_day
        or statement_date > request_day
        or statement_date < settled_day
        or (request_day - statement_date).days > 7
    ):
        raise ReadinessError("SETTLEMENT_EVIDENCE_DATE_INVALID")
    purchases = evidence.get("purchase_settlements")
    sales = evidence.get("sale_settlements")
    if not isinstance(purchases, list) or not isinstance(sales, list):
        raise ReadinessError("SETTLEMENT_EVIDENCE_SCHEMA_INVALID")
    if len(purchases) + len(sales) == 0:
        raise ReadinessError("SETTLEMENT_EVIDENCE_EMPTY")
    _validate_settlement_purchase_items(purchases)
    _validate_settlement_sale_items(sales)
    return settled_at, canonical_digest(dict(evidence))


def reconcile_settlement_evidence(
    ledger: dict[str, Any],
    *,
    evidence: Mapping[str, Any],
    request_time: datetime,
) -> dict[str, Any]:
    request_time = _now_aware(request_time, "request_time")
    _ledger_validate(ledger)
    settled_at, document_digest = _validate_settlement_evidence(
        ledger, evidence, request_time
    )
    candidate = copy.deepcopy(ledger)
    applied = 0
    skipped_duplicate = 0
    for index, item in enumerate(evidence["purchase_settlements"]):
        result = settle_strategy_purchase(
            candidate,
            allocation=item["allocation"],
            symbol=item["symbol"],
            shares=item["shares"],
            settlement_reference=f"docset:{document_digest}:p:{index}",
            settled_at=settled_at,
        )
        if result["status"] == "PURCHASE_SETTLEMENT_APPLIED":
            applied += 1
        else:
            skipped_duplicate += 1
    for index, item in enumerate(evidence["sale_settlements"]):
        result = settle_pending_sale(
            candidate,
            fill_id=item["fill_id"],
            settlement_reference=f"docset:{document_digest}:s:{index}",
            settled_at=settled_at,
        )
        if result["status"] == "SETTLEMENT_APPLIED":
            applied += 1
        else:
            skipped_duplicate += 1
    if applied == 0:
        return {
            "status": "DUPLICATE_SETTLEMENT_IGNORED",
            "applied_count": 0,
            "skipped_duplicate_count": skipped_duplicate,
        }
    _ledger_validate(candidate)
    if replay_ledger(candidate).get("status") != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH")
    ledger.clear()
    ledger.update(candidate)
    return {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": applied,
        "skipped_duplicate_count": skipped_duplicate,
    }


def apply_and_save_settlement_evidence(
    ledger_path: Path,
    *,
    evidence_path: Path,
    request_time: datetime | None = None,
) -> dict[str, Any]:
    evidence, _file_sha, _raw = _read_private_json_input(
        Path(evidence_path), "settlement evidence"
    )
    if not isinstance(evidence, Mapping):
        raise ReadinessError("SETTLEMENT_EVIDENCE_SCHEMA_INVALID")
    ledger_file = Path(ledger_path)
    ledger = load_ledger(ledger_file)
    expected_digest = canonical_digest(ledger)
    obs = _now_aware(
        request_time if request_time is not None else datetime.now(UTC),
        "request_time",
    )
    result = reconcile_settlement_evidence(ledger, evidence=evidence, request_time=obs)
    if result["applied_count"] > 0:
        save_ledger(ledger_file, ledger, expected_digest=expected_digest)
    return result


def _settlement_snapshot_targets(
    state: Mapping[str, Any], symbol: str | None
) -> list[dict[str, Any]]:
    entries = state.get("symbols", [])
    if not isinstance(entries, list):
        return []
    return [
        entry
        for entry in entries
        if isinstance(entry, Mapping)
        and int(entry.get("ledger_strategy_unsettled_shares", 0)) > 0
        and (symbol is None or entry.get("symbol") == symbol)
    ]


def _settlement_symbol_skip_reason(
    symbol: str,
    ledger: Mapping[str, Any],
    snapshot: BrokerSnapshot,
) -> tuple[str | None, Mapping[str, Any] | None]:
    rows = [
        row
        for row in snapshot.holdings.rows
        if isinstance(row, Mapping) and row.get("symbol") == symbol
    ]
    if len(rows) == 0:
        return "SETTLEMENT_HOLDING_MISSING", None
    if len(rows) > 1:
        return "SETTLEMENT_HOLDING_AMBIGUOUS", None
    holding_row = rows[0]
    lots = ledger.get("strategy_lots", [])
    isins = {
        lot.get("isin")
        for lot in lots
        if isinstance(lot, Mapping) and lot.get("symbol") == symbol
    }
    if len(isins) != 1:
        return "SETTLEMENT_ISIN_MISMATCH", holding_row
    isin = next(iter(isins))
    if not valid_isin(isin) or holding_row.get("isin") != isin:
        return "SETTLEMENT_ISIN_MISMATCH", holding_row
    return None, holding_row


def _settlement_group_lots(
    candidate: Mapping[str, Any], symbol: str, allocation: str
) -> list[Mapping[str, Any]]:
    lots = candidate.get("strategy_lots", [])
    if not isinstance(lots, list):
        return []
    return [
        lot
        for lot in lots
        if isinstance(lot, Mapping)
        and lot.get("allocation") == allocation
        and lot.get("symbol") == symbol
        and (_safe_int(lot.get("unsettled_shares", 0)) or 0) > 0
    ]


def _settlement_group_eligible(
    group_lots: Sequence[Mapping[str, Any]], observed_day: date
) -> tuple[int | None, str | None]:
    eligible = 0
    for lot in group_lots:
        try:
            opened = _date_parse(str(lot.get("opened_session")), "opened_session")
        except ReadinessError:
            return None, "SETTLEMENT_LOT_DATE_INVALID"
        if opened < observed_day:
            eligible += int(lot.get("unsettled_shares", 0))
    return eligible, None


def _skip_settlement_symbol(
    candidate: Mapping[str, Any],
    symbol: str,
    skipped_items: list[dict[str, Any]],
    reason_code: str,
) -> None:
    skipped_items.extend(
        {
            "symbol": symbol,
            "allocation": allocation,
            "reason_code": reason_code,
        }
        for allocation in PHASE_KEYS
        if _settlement_group_lots(candidate, symbol, allocation)
    )


def _settlement_release_symbol(
    candidate: dict[str, Any],
    snapshot_digest: str,
    observed_at: datetime,
    observed_day: date,
    symbol: str,
    row_entry: Mapping[str, Any],
    skipped_items: list[dict[str, Any]],
) -> tuple[int, int]:
    headroom = int(row_entry.get("settled_headroom_shares", 0))
    applied = 0
    skipped_duplicate = 0
    for allocation in PHASE_KEYS:
        group_lots = _settlement_group_lots(candidate, symbol, allocation)
        if not group_lots:
            continue
        eligible, error = _settlement_group_eligible(group_lots, observed_day)
        if error is not None:
            skipped_items.append(
                {
                    "symbol": symbol,
                    "allocation": allocation,
                    "reason_code": error,
                }
            )
            continue
        eligible_count = eligible or 0
        shares_to_release = min(eligible_count, headroom)
        if shares_to_release <= 0:
            reason = (
                "PURCHASE_SETTLEMENT_BEFORE_T1"
                if eligible_count == 0
                else "PURCHASE_SETTLEMENT_NOT_IN_BROKER_SETTLED"
            )
            skipped_items.append(
                {
                    "symbol": symbol,
                    "allocation": allocation,
                    "reason_code": reason,
                }
            )
            continue
        reference = (
            f"snapset:{snapshot_digest}:{allocation}:{symbol}:{shares_to_release}"
        )
        result = settle_strategy_purchase(
            candidate,
            allocation=allocation,
            symbol=symbol,
            shares=shares_to_release,
            settlement_reference=reference,
            settled_at=observed_at,
        )
        if result["status"] == "PURCHASE_SETTLEMENT_APPLIED":
            applied += 1
            headroom -= shares_to_release
        elif result["status"] == "DUPLICATE_PURCHASE_SETTLEMENT_IGNORED":
            skipped_duplicate += 1
    return applied, skipped_duplicate


def reconcile_settlement_from_snapshot(
    ledger: dict[str, Any],
    snapshot: BrokerSnapshot,
    *,
    request_time: datetime,
    symbol: str | None = None,
) -> dict[str, Any]:
    """Release only evidenced settled buy shares from fresh holdings; never sale cash."""
    if symbol is not None and (
        not isinstance(symbol, str) or not symbol.strip() or symbol != symbol.strip()
    ):
        raise ReadinessError("SETTLEMENT_SYMBOL_INVALID")
    observed_at, _now = _verify_sync_snapshot_scope(
        ledger,
        snapshot,
        request_time,
        "holdings",
        "SETTLEMENT_ACCOUNT_MISMATCH",
        "SETTLEMENT_SNAPSHOT_INVALID",
        {"OK"},
    )
    for row in snapshot.holdings.rows:
        if not isinstance(row, Mapping):
            raise ReadinessError("SETTLEMENT_SNAPSHOT_INVALID")
        settled = row.get("settled_shares")
        unsettled = row.get("unsettled_shares", 0)
        if (
            type(settled) is not int
            or settled < 0
            or type(unsettled) is not int
            or unsettled < 0
        ):
            raise ReadinessError("SETTLEMENT_SNAPSHOT_INVALID")
    observed_day = observed_at.astimezone(IST).date()
    snapshot_check = verify_snapshot(snapshot, ledger["account_id"])
    state = _reconcile_settlement_state(ledger, snapshot, snapshot_check)
    targets = _settlement_snapshot_targets(state, symbol)
    candidate = copy.deepcopy(ledger)
    applied = 0
    skipped_duplicate = 0
    skipped_items: list[dict[str, Any]] = []
    snapshot_digest = snapshot.digest()
    for row_entry in targets:
        symbol_name = str(row_entry.get("symbol"))
        reason, _holding_row = _settlement_symbol_skip_reason(
            symbol_name, ledger, snapshot
        )
        if reason is not None:
            _skip_settlement_symbol(candidate, symbol_name, skipped_items, reason)
            continue
        symbol_applied, symbol_duplicate = _settlement_release_symbol(
            candidate,
            snapshot_digest,
            observed_at,
            observed_day,
            symbol_name,
            row_entry,
            skipped_items,
        )
        applied += symbol_applied
        skipped_duplicate += symbol_duplicate
    if applied == 0:
        status = (
            "DUPLICATE_SETTLEMENT_IGNORED"
            if skipped_duplicate > 0
            else "SETTLEMENT_NO_CHANGES"
        )
        return {
            "status": status,
            "applied_count": 0,
            "skipped_duplicate_count": skipped_duplicate,
            "skipped": skipped_items,
        }
    _ledger_validate(candidate)
    if replay_ledger(candidate).get("status") != "REPLAY_MATCH":
        raise ReadinessError("LEDGER_REPLAY_MISMATCH")
    ledger.clear()
    ledger.update(candidate)
    return {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": applied,
        "skipped_duplicate_count": skipped_duplicate,
        "skipped": skipped_items,
    }


def reconcile_and_save_snapshot_settlement(
    root: Path,
    *,
    ledger_path: Path,
    symbol: str | None = None,
    request_time: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
) -> dict[str, Any]:
    ledger_file = Path(ledger_path)
    ledger = load_ledger(ledger_file)
    expected_digest = canonical_digest(ledger)
    obs = _now_aware(
        request_time if request_time is not None else datetime.now(UTC),
        "request_time",
    )
    private_root = _validate_private_data_root(Path(root))
    reader = snapshot_reader or _default_private_snapshot_reader
    snapshot = reader(private_root, obs, ledger["account_id"])
    result = reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=obs, symbol=symbol
    )
    if result["applied_count"] > 0:
        save_ledger(ledger_file, ledger, expected_digest=expected_digest)
    return result


def run_opening_proposal(  # noqa: C901
    root: Path,
    *,
    opening_session: str | None = None,
    assignments_path: Path | None = None,
    all_holdings_external: bool = False,
    output_path: Path | None = None,
    now: datetime | None = None,
    snapshot_reader: Callable[[Path, datetime, str | None], BrokerSnapshot]
    | None = None,
    funds_evidence_path: Path | None = None,
    funds_statement_path: Path | None = None,
    rms_capture_path: Path | None = None,
    client_code_verifier: Callable[[str, str], bool] | None = None,
    expected_client_code: str | None = None,
    account_mode: str = "SHARED",
    transition_from_ledger_path: Path | None = None,
    owner_attestation_path: Path | None = None,
) -> dict[str, Any]:
    """Read the registered account once and show a proposed opening inventory."""
    if account_mode not in {"SHARED", "DEDICATED"}:
        raise ReadinessError("ACCOUNT_MODE_INVALID")
    if transition_from_ledger_path is not None and account_mode != "DEDICATED":
        raise ReadinessError("TRANSITION_REQUIRES_DEDICATED_MODE")
    if account_mode == "DEDICATED" and all_holdings_external:
        raise ReadinessError("DEDICATED_ALL_HOLDINGS_EXTERNAL_FORBIDDEN")
    source_ledger: dict[str, Any] | None = None
    transition_from: dict[str, Any] | None = None
    if transition_from_ledger_path is not None:
        source_path = Path(transition_from_ledger_path)
        source_ledger = load_ledger(source_path)
        raw_source = source_path.read_bytes()
        source_sha = hashlib.sha256(raw_source).hexdigest()
        try:
            parsed_source = json.loads(raw_source.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ReadinessError("TRANSITION_SOURCE_LEDGER_INVALID") from exc
        if parsed_source != source_ledger:
            raise ReadinessError("LEDGER_CONCURRENT_MODIFICATION")
        transition_from = {
            "source_account_id": str(source_ledger["account_id"]),
            "source_opening_session": str(source_ledger["opening_session"]),
            "source_ledger_sha256": source_sha,
            "source_proposal_digest": str(
                source_ledger["confirmation"]["proposal_digest"]
            ),
        }
    stmt_path = Path(funds_statement_path) if funds_statement_path is not None else None
    cap_path = Path(rms_capture_path) if rms_capture_path is not None else None
    owner_path = (
        Path(owner_attestation_path) if owner_attestation_path is not None else None
    )
    if owner_path is not None and (
        funds_evidence_path is not None or stmt_path is not None or cap_path is not None
    ):
        raise ReadinessError("OWNER_ATTESTATION_SOURCE_CONFLICT")
    if funds_evidence_path is not None and (
        stmt_path is not None or cap_path is not None
    ):
        raise ReadinessError("FUNDS_EVIDENCE_SOURCE_CONFLICT")
    statement_mode = stmt_path is not None or cap_path is not None
    root = _validate_private_data_root(root)
    clock = now if now is not None else datetime.now(UTC)
    _now_aware(clock, "request_time")
    owner_initial = (
        _load_owner_attestation(owner_path, now=clock)
        if owner_path is not None
        else None
    )
    funds_evidence = (
        _load_funds_evidence(Path(funds_evidence_path))
        if funds_evidence_path is not None and not statement_mode
        else None
    )
    if stmt_path is not None:
        _load_funds_statement_extract(stmt_path)
    if cap_path is not None:
        _load_rms_capture(cap_path)
    reader = snapshot_reader or _default_private_snapshot_reader
    expected: str | None = None
    if snapshot_reader is None:
        try:
            accounts = list_accounts(root)
        except PortfolioError as exc:
            raise ReadinessError("BROKER_ACCOUNT_UNAVAILABLE", exc.code) from exc
        if len(accounts) != 1:
            raise ReadinessError("REGISTERED_ACCOUNT_COUNT_INVALID")
        account = accounts[0]
        if account.broker != "ANGEL_ONE":
            raise ReadinessError("BROKER_UNSUPPORTED", account.broker)
        expected = account.account_id
    if opening_session is None:
        info = _resolve_market_session(root, clock)
        opening_session = info["latest_completed_session"]
        if opening_session is None:
            raise ReadinessError("OPENING_SESSION_UNVERIFIED")
    _date_parse(opening_session, "opening_session")
    snapshot = reader(root, clock, expected)
    if owner_path is not None:
        try:
            owner_current = _load_owner_attestation(owner_path, now=clock)
        except ReadinessError:
            raise ReadinessError("OWNER_ATTESTATION_CHANGED") from None
        if owner_initial is None or owner_current["digest"] != owner_initial["digest"]:
            raise ReadinessError("OWNER_ATTESTATION_CHANGED")
        snapshot = _apply_owner_attestation(snapshot, owner_current)
    if statement_mode:
        verifier = client_code_verifier
        if verifier is None and snapshot_reader is None:

            def _proposal_registry_verifier(aid: str, cc: str) -> bool:
                return identity_matches(root, account_id=aid, client_code=cc)

            verifier = _proposal_registry_verifier
        funds_evidence, _binding = bind_funds_statement_sources(
            stmt_path,
            cap_path,
            observation_time=snapshot.observed_at,
            expected_account_id=expected or snapshot.account_id,
            expected_client_code=expected_client_code,
            client_code_verifier=verifier,
        )
    snapshot = _apply_funds_evidence(snapshot, funds_evidence)
    if expected is not None and snapshot.account_id != expected:
        raise ReadinessError("ACCOUNT_MISMATCH")
    transition_blockers = (
        source_transition_blockers(source_ledger, target_account_id=snapshot.account_id)
        if source_ledger is not None
        else []
    )
    assignments: dict[str, Any] = {}
    input_digest: str | None = None
    if assignments_path is not None:
        loaded, input_digest, _raw = _read_private_json_input(
            Path(assignments_path), "opening assignments"
        )
        if not isinstance(loaded, dict):
            raise ReadinessError("PRIVATE_INPUT_INVALID", "opening assignments")
        allowed = {
            "strategy_assignments",
            "external_holdings",
            "external_gtts",
            "ambiguous_fills",
            "source_receipts",
        }
        unknown = set(loaded) - allowed
        if unknown:
            raise ReadinessError("PRIVATE_INPUT_INVALID", "unknown assignment field")
        for key in allowed - {"source_receipts"}:
            if key in loaded and not isinstance(loaded[key], list):
                raise ReadinessError("PRIVATE_INPUT_INVALID", key)
        assignments = loaded
    external_holdings = list(assignments.get("external_holdings", []))
    if all_holdings_external:
        if assignments.get("strategy_assignments"):
            raise ReadinessError(
                "PRIVATE_INPUT_CONFLICT", "strategy assignments present"
            )
        existing_symbols = {str(item.get("symbol")) for item in external_holdings}
        for row in snapshot.holdings.rows:
            symbol = str(row.get("symbol"))
            isin = row.get("isin")
            settled = int(row.get("settled_shares", 0))
            if settled <= 0 or symbol in existing_symbols:
                continue
            external_holdings.append(
                {
                    "lot_id": f"external:{symbol}:{isin}",
                    "symbol": symbol,
                    "isin": isin,
                    "shares": settled,
                    "source_receipt": "registered-read-only-broker-snapshot",
                }
            )
    receipts = [
        f"registered-broker-snapshot:{snapshot.digest()}",
        *[str(item) for item in assignments.get("source_receipts", [])],
    ]
    if input_digest is not None:
        receipts.append(f"opening-assignments:{input_digest}")
    extra_blockers = list(transition_blockers)
    if account_mode == "DEDICATED" and assignments.get("external_gtts"):
        extra_blockers.append("DEDICATED_EXTERNAL_GTT_PRESENT")
    proposal = propose_opening_inventory(
        account_id=snapshot.account_id,
        opening_session=opening_session,
        snapshot=snapshot,
        expected_account_id=snapshot.account_id,
        strategy_assignments=assignments.get("strategy_assignments", []),
        external_holdings=external_holdings,
        external_gtts=assignments.get("external_gtts", []),
        ambiguous_fills=assignments.get("ambiguous_fills", []),
        source_receipts=receipts,
        account_mode=account_mode,
        transition_from=transition_from,
        extra_blockers=extra_blockers,
    )
    if output_path is not None:
        _write_private_file(
            Path(output_path),
            json.dumps(proposal, indent=2, sort_keys=True, allow_nan=False) + "\n",
        )
    return proposal


def initialize_private_ledger(
    *,
    proposal_path: Path,
    proposal_digest: str,
    confirmed_by: str,
    reference: str,
    ledger_path: Path,
    confirmed_at: datetime | None = None,
) -> dict[str, Any]:
    """Confirm one proposed opening inventory and persist the private ledger."""
    proposal, _digest, _raw = _read_private_json_input(
        Path(proposal_path), "opening proposal"
    )
    if not isinstance(proposal, dict):
        raise ReadinessError("PROPOSAL_INVALID")
    if proposal_digest != proposal.get("proposal_digest"):
        raise ReadinessError("PROPOSAL_DIGEST_MISMATCH")
    stamp = confirmed_at if confirmed_at is not None else datetime.now(UTC)
    _now_aware(stamp, "confirmed_at")
    ledger = initialize_ledger(
        proposal,
        Confirmation(
            approved=True,
            proposal_digest=proposal_digest,
            confirmed_by=confirmed_by,
            confirmed_at=stamp,
            reference=reference,
        ),
        path=Path(ledger_path),
    )
    return {
        "status": "LEDGER_INITIALIZED",
        "account_id": ledger["account_id"],
        "opening_session": ledger["opening_session"],
        "proposal_digest": proposal_digest,
        "ledger_revision": ledger["revision"],
    }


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
        reference_history={
            "25": ReferenceHistory(
                extra_bps=0,
                sessions=_reference_sessions("2026-12-18", len(returns)),
                returns=tuple(returns),
                account_receipt="synthetic-reference-history-receipt-25",
            ),
            "50": ReferenceHistory(
                extra_bps=25,
                sessions=_reference_sessions("2026-12-18", len(returns)),
                returns=tuple(returns),
                account_receipt="synthetic-reference-history-receipt-50",
            ),
        },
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
            withdrawable_paise=DEFAULT_OPENING_CASH_PAISE,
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
        exchange_sessions=_reference_sessions("2026-12-18", 252),
    )
    return ledger, snapshot, evidence


def _ensure_private_cache_component(path: Path, *, require_owner_only: bool) -> None:
    if path.is_symlink():
        raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT")
    try:
        info = path.lstat()
    except FileNotFoundError:
        try:
            os.mkdir(path, 0o700)
        except OSError as exc:
            raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT") from exc
        info = path.lstat()
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
    ):
        raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT")
    forbidden = 0o077 if require_owner_only else 0o022
    if info.st_mode & forbidden:
        if not require_owner_only:
            raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT")
        try:
            descriptor = os.open(
                path,
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_DIRECTORY", 0),
            )
        except OSError as exc:
            raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT") from exc
        try:
            opened = os.fstat(descriptor)
            if (
                not stat.S_ISDIR(opened.st_mode)
                or opened.st_uid != os.getuid()
                or opened.st_dev != info.st_dev
                or opened.st_ino != info.st_ino
            ):
                raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT")
            os.fchmod(descriptor, 0o700)
        finally:
            os.close(descriptor)
        info = path.lstat()
        if info.st_mode & forbidden:
            raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT")


def _assert_no_symlink_components(
    path: Path, code: str, *, require_dirs_through_end: bool = False
) -> Path:
    normalized = Path(os.path.abspath(str(path)))
    current = Path(normalized.anchor)
    for part in normalized.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode):
            raise ReadinessError(code)
        if (current != normalized or require_dirs_through_end) and not stat.S_ISDIR(
            info.st_mode
        ):
            raise ReadinessError(code)
    return normalized


def _private_output_root_path() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    if not base.is_absolute():
        raise ReadinessError("UNSAFE_PRIVATE_OUTPUT_ROOT")
    base = Path(os.path.abspath(str(base)))
    root = base / "swing-trading-ai-assistant" / "tmp"
    _assert_no_symlink_components(
        root, "UNSAFE_PRIVATE_OUTPUT_ROOT", require_dirs_through_end=True
    )
    return root


def _private_output_root() -> Path:
    root = _private_output_root_path()
    base = root.parent.parent
    app = root.parent
    _ensure_private_cache_component(base, require_owner_only=False)
    _ensure_private_cache_component(app, require_owner_only=True)
    _ensure_private_cache_component(root, require_owner_only=True)
    return root


def _validate_private_output_path(path: Path) -> Path:
    root = _private_output_root_path()
    normalized = Path(os.path.abspath(str(path)))
    if normalized.parts[: len(root.parts)] != root.parts:
        raise ReadinessError("OUTPUT_NOT_IN_PRIVATE_CACHE")
    _assert_no_symlink_components(
        normalized, "UNSAFE_OUTPUT_PATH", require_dirs_through_end=False
    )
    for parent in (normalized, *normalized.parents):
        if (parent / ".git").exists():
            raise ReadinessError("OUTPUT_IN_REPOSITORY")
    return normalized


def _ensure_private_output_directory(directory: Path) -> Path:
    normalized = _validate_private_output_path(directory)
    root = _private_output_root()
    relative = normalized.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ReadinessError("UNSAFE_OUTPUT_PATH")
        try:
            info = current.lstat()
        except FileNotFoundError:
            try:
                os.mkdir(current, 0o700)
            except OSError as exc:
                raise ReadinessError("UNSAFE_OUTPUT_PATH") from exc
            info = current.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise ReadinessError("UNSAFE_OUTPUT_PATH")
    return normalized


def _write_private_file(path: Path, text: str) -> None:
    normalized = _validate_private_output_path(path)
    parent = _ensure_private_output_directory(normalized.parent)
    if normalized.exists() and normalized.is_symlink():
        raise ReadinessError("UNSAFE_OUTPUT_PATH")
    if normalized.exists():
        info = normalized.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_nlink != 1
        ):
            raise ReadinessError("UNSAFE_OUTPUT_PATH")
    payload = text.encode()
    fd, temp_name = tempfile.mkstemp(
        prefix=".rotation4-report-", suffix=".tmp", dir=parent
    )
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, normalized)
        os.chmod(normalized, 0o600)
        dir_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        with suppress(OSError):
            os.unlink(temp_name)
        raise


# ---------------------------------------------------------------------------
# Phase 1.5 corporate-action coverage (source contract, revisions, cancellations)
# ---------------------------------------------------------------------------


def _action_iso(value: Any, code: str) -> datetime:
    if type(value) is not str or not value or "T" not in value:
        raise ReadinessError(code)
    try:
        parsed = _iso_parse(value, "action timestamp")
    except ReadinessError:
        raise ReadinessError(code) from None
    if parsed.utcoffset() is None:
        raise ReadinessError(code)
    return parsed


def _action_date(value: Any, code: str) -> date:
    if type(value) is not str:
        raise ReadinessError(code)
    try:
        return _date_parse(value, "action date")
    except ReadinessError:
        raise ReadinessError(code) from None


def _is_hex64(value: Any) -> bool:
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _strict_int(value: Any) -> bool:
    return type(value) is int


def _canon(value: Any) -> str:
    try:
        return canonical_digest(value)
    except (TypeError, ValueError, RecursionError):
        raise ReadinessError("ACTION_RELEASE_HASH_INVALID") from None


def _action_token(value: Any, max_len: int) -> bool:
    return type(value) is str and 1 <= len(value) <= max_len and value == value.strip()


def _assert_no_secret(value: Any) -> None:
    if type(value) is not str:
        return
    lowered = value.lower()
    for marker in _ACTION_SECRET_MARKERS:
        if marker in lowered:
            raise ReadinessError("ACTION_SECRET_MATERIAL_REJECTED")


def _validate_action_source_contract(contract: Any) -> str:  # noqa: C901
    if not isinstance(contract, Mapping):
        raise ReadinessError("ACTION_CONTRACT_SCHEMA_INVALID")
    document = dict(contract)
    if set(document) != _ACTION_CONTRACT_KEYS:
        raise ReadinessError("ACTION_CONTRACT_KEYS_INVALID")
    if document["schema"] != _ACTION_CONTRACT_SCHEMA:
        raise ReadinessError("ACTION_CONTRACT_SCHEMA_INVALID")
    source_kind = document["source_kind"]
    if type(source_kind) is not str or source_kind not in _ACTION_COVERAGE_SOURCE_KINDS:
        raise ReadinessError("ACTION_CONTRACT_SOURCE_KIND_INVALID")
    auth_method = document["authentication_method"]
    if (
        type(auth_method) is not str
        or auth_method
        not in {
            "EXCHANGE_SIGNED_MANIFEST",
            "EXCHANGE_SIGNED_FILE",
            "EXCHANGE_TLS_PINNED_MANIFEST",
        }
        or document["exchange"] != "NSE"
        or document["segment"] != "EQUITIES"
        or document["covered_instruments"] != "ALL_LISTED_NSE_ISINS_IN_COVERED_SERIES"
        or type(document["member_exposure_limited"]) is not bool
        or document["member_exposure_limited"] is not False
        or document["release_chain_model"] != "GENESIS_SNAPSHOT_THEN_HASH_LINKED_DELTAS"
        or document["record_model"] != "EVENT_SOURCED_NEW_AMENDMENT_CANCELLATION"
        or document["effective_date_basis"] != "EX_DATE_INCLUSIVE"
        or document["identity_binding"] != "ISIN_AND_SYMBOL_AND_SERIES"
        or document["pagination_model"] != "CONTIGUOUS_1_BASED_PAGES_AND_CONTROL_TOTAL"
        or document["cancellation_policy"] != "EXPLICIT_CANCELLATION_OF_ACTIVE_EVENT"
        or type(document["ambiguous_cancellation_fails_closed"]) is not bool
        or document["ambiguous_cancellation_fails_closed"] is not True
        or document["watermark_semantics"]
        != "ALL_PUBLICATIONS_THROUGH_WATERMARK_INCLUDED"
        or document["terms_support_policy"]
        != "PER_EVENT_UNSUPPORTED_TERMS_LIST_COMPLETE"
    ):
        raise ReadinessError("ACTION_CONTRACT_SCOPE_INVALID")
    if (
        document["zero_event_semantics"] != "AUTHORITATIVE_COMPLETE_EMPTY_INTERVAL"
        or type(document["empty_release_certifies_absence"]) is not bool
        or document["empty_release_certifies_absence"] is not True
    ):
        raise ReadinessError("ACTION_ZERO_EVENT_SEMANTICS_UNVERIFIED")
    if (
        type(document["amendments_covered"]) is not bool
        or document["amendments_covered"] is not True
        or type(document["cancellations_covered"]) is not bool
        or document["cancellations_covered"] is not True
    ):
        raise ReadinessError("ACTION_CORRECTIONS_COVERAGE_UNVERIFIED")
    event_types = document["event_types_covered"]
    if (
        type(event_types) is not list
        or len(event_types) != 9
        or any(type(item) is not str for item in event_types)
        or len(set(event_types)) != 9
        or set(event_types) != set(_ACTION_COVERAGE_EVENT_TYPES)
    ):
        raise ReadinessError("ACTION_CONTRACT_EVENT_TYPES_INCOMPLETE")

    for field_name, max_len in (
        ("contract_id", 128),
        ("provider", 128),
        ("product_code", 128),
        ("contract_version", 128),
        ("publisher", 128),
        ("provenance_note", 512),
    ):
        if not _action_token(document[field_name], max_len):
            raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")
    _action_iso(document["issued_at"], "ACTION_RELEASE_TIME_INVALID")
    valid_from = _action_date(document["valid_from"], "ACTION_CONTRACT_FIELD_INVALID")
    valid_through = _action_date(
        document["valid_through"], "ACTION_CONTRACT_FIELD_INVALID"
    )
    if valid_from > valid_through:
        raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")
    covered_series = document["covered_series"]
    if type(covered_series) is not list or not (1 <= len(covered_series) <= 20):
        raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")
    for series in covered_series:
        if (
            type(series) is not str
            or not (1 <= len(series) <= 10)
            or series != series.strip().upper()
        ):
            raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")
    if len(set(covered_series)) != len(covered_series):
        raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")
    max_age = document["watermark_max_age_seconds"]
    if not _strict_int(max_age) or not (1 <= max_age <= 86_400):
        raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")
    max_lag = document["max_publication_lag_seconds"]
    if not _strict_int(max_lag) or not (0 <= max_lag <= 86_400):
        raise ReadinessError("ACTION_CONTRACT_FIELD_INVALID")

    license_document = document["license"]
    if (
        type(license_document) is not dict
        or set(license_document) != _ACTION_LICENSE_KEYS
    ):
        raise ReadinessError("ACTION_CONTRACT_KEYS_INVALID")
    if not _action_token(license_document["license_id"], 128) or not _action_token(
        license_document["license_ref"], 128
    ):
        raise ReadinessError("ACTION_LICENSE_INVALID")
    if not _is_hex64(license_document["terms_sha256"]):
        raise ReadinessError("ACTION_LICENSE_INVALID")
    license_from = _action_date(
        license_document["valid_from"], "ACTION_LICENSE_INVALID"
    )
    license_through = _action_date(
        license_document["valid_through"], "ACTION_LICENSE_INVALID"
    )
    if license_from > license_through:
        raise ReadinessError("ACTION_LICENSE_INVALID")
    if (
        type(license_document["local_personal_use_permitted"]) is not bool
        or license_document["local_personal_use_permitted"] is not True
    ):
        raise ReadinessError("ACTION_LICENSE_INVALID")

    for field_name in (
        "contract_id",
        "provider",
        "product_code",
        "publisher",
        "provenance_note",
    ):
        _assert_no_secret(document[field_name])
    _assert_no_secret(license_document["license_id"])
    _assert_no_secret(license_document["license_ref"])
    return canonical_digest(document)


def _action_release_prefix(releases: Sequence[Any], cutoff: datetime | None) -> int:
    if cutoff is None:
        return len(releases)
    count = 0
    for release in releases:
        if type(release) is not dict:
            break
        parsed: list[datetime] = []
        observable = True
        for key in ("watermark", "issued_at", "published_at", "retrieved_at"):
            try:
                parsed.append(
                    _action_iso(release.get(key), "ACTION_RELEASE_TIME_INVALID")
                )
            except ReadinessError:
                observable = False
                break
        if not observable or any(value > cutoff for value in parsed):
            break
        count += 1
    return count


def _validate_and_fold_chain(  # noqa: C901
    contract: Mapping[str, Any],
    releases: Any,
    *,
    cutoff: datetime | None,
) -> dict[str, Any]:
    if type(releases) is not list or not (1 <= len(releases) <= 64):
        raise ReadinessError("ACTION_RELEASE_SEQUENCE_INVALID")
    contract_digest = canonical_digest(contract)
    release_count = len(releases)
    applied_count = (
        release_count if cutoff is None else _action_release_prefix(releases, cutoff)
    )
    if applied_count == 0:
        raise ReadinessError("ACTION_COVERAGE_RELEASE_MISSING")
    previous_watermark: datetime | None = None
    previous_published: datetime | None = None
    previous_retrieved: datetime | None = None
    previous_effective_from: date | None = None
    previous_effective_through: date | None = None
    release_meta: list[dict[str, Any]] = []
    for index in range(applied_count):
        seq = index + 1
        release = releases[index]
        if type(release) is not dict or set(release) != _ACTION_RELEASE_KEYS:
            raise ReadinessError("ACTION_RELEASE_KEYS_INVALID")
        if not _strict_int(release["release_seq"]) or release["release_seq"] != seq:
            raise ReadinessError("ACTION_RELEASE_SEQUENCE_INVALID")
        expected_kind = "SNAPSHOT" if seq == 1 else "DELTA"
        if (
            type(release["release_kind"]) is not str
            or release["release_kind"] != expected_kind
        ):
            raise ReadinessError("ACTION_RELEASE_KIND_INVALID")
        if seq == 1:
            if (
                release["previous_release_sha256"] is not None
                or release["since_watermark"] is not None
            ):
                raise ReadinessError("ACTION_RELEASE_CHAIN_MISMATCH")
        else:
            try:
                expected_previous = _canon(releases[index - 1])
            except ReadinessError:
                raise ReadinessError("ACTION_RELEASE_HASH_INVALID") from None
            previous_hash = release["previous_release_sha256"]
            if not _is_hex64(previous_hash) or previous_hash != expected_previous:
                raise ReadinessError("ACTION_RELEASE_CHAIN_MISMATCH")
            since_watermark = _action_iso(
                release["since_watermark"], "ACTION_RELEASE_TIME_INVALID"
            )
            if since_watermark != previous_watermark:
                raise ReadinessError("ACTION_WATERMARK_GAP")
        watermark_dt = _action_iso(release["watermark"], "ACTION_RELEASE_TIME_INVALID")
        issued_dt = _action_iso(release["issued_at"], "ACTION_RELEASE_TIME_INVALID")
        published_dt = _action_iso(
            release["published_at"], "ACTION_RELEASE_TIME_INVALID"
        )
        retrieved_dt = _action_iso(
            release["retrieved_at"], "ACTION_RELEASE_TIME_INVALID"
        )
        if not (watermark_dt <= issued_dt <= published_dt <= retrieved_dt):
            raise ReadinessError("ACTION_RELEASE_TIME_ORDER_INVALID")
        if seq > 1:
            if not (watermark_dt > previous_watermark):
                raise ReadinessError("ACTION_WATERMARK_REGRESSION")
            if published_dt < previous_published or retrieved_dt < previous_retrieved:
                raise ReadinessError("ACTION_RELEASE_ORDER_INVALID")
        if (published_dt - watermark_dt).total_seconds() > contract[
            "max_publication_lag_seconds"
        ]:
            raise ReadinessError("ACTION_RELEASE_DELAYED")
        effective_from = _action_date(
            release["effective_from"], "ACTION_RELEASE_DATE_INVALID"
        )
        effective_through = _action_date(
            release["effective_through"], "ACTION_RELEASE_DATE_INVALID"
        )
        if effective_from > effective_through:
            raise ReadinessError("ACTION_EFFECTIVE_INTERVAL_INVALID")
        if seq > 1 and (
            effective_from != previous_effective_from
            or effective_through != previous_effective_through
        ):
            raise ReadinessError("ACTION_EFFECTIVE_INTERVAL_CHANGED")
        contract_hash = release["contract_sha256"]
        if not _is_hex64(contract_hash) or contract_hash != contract_digest:
            raise ReadinessError("ACTION_RELEASE_CONTRACT_MISMATCH")
        pages = release["pages"]
        page_count = release["page_count"]
        if (
            not _strict_int(page_count)
            or not (1 <= page_count <= 1000)
            or type(pages) is not list
            or len(pages) != page_count
        ):
            raise ReadinessError("ACTION_PAGE_COUNT_INVALID")
        declared_rows = 0
        for pidx in range(page_count):
            page = pages[pidx]
            if type(page) is not dict or set(page) != _ACTION_PAGE_KEYS:
                raise ReadinessError("ACTION_PAGE_KEYS_INVALID")
            page_index = page["page_index"]
            row_count = page["row_count"]
            events = page["events"]
            if not _strict_int(page_index) or page_index != pidx + 1:
                raise ReadinessError("ACTION_PAGE_ORDER_INVALID")
            if (
                not _strict_int(row_count)
                or row_count < 0
                or type(events) is not list
                or len(events) != row_count
            ):
                raise ReadinessError("ACTION_PAGE_ROW_COUNT_INVALID")
            try:
                page_digest = canonical_digest(
                    {
                        "page_index": page_index,
                        "row_count": row_count,
                        "events": events,
                    }
                )
            except (TypeError, ValueError, RecursionError):
                raise ReadinessError("ACTION_PAGE_DIGEST_INVALID") from None
            page_hash = page["page_sha256"]
            if not _is_hex64(page_hash) or page_hash != page_digest:
                raise ReadinessError("ACTION_PAGE_DIGEST_INVALID")
            declared_rows += row_count
        declared_row_count = release["declared_row_count"]
        if (
            not _strict_int(declared_row_count)
            or declared_row_count < 0
            or declared_row_count != declared_rows
        ):
            raise ReadinessError("ACTION_DECLARED_ROW_COUNT_INVALID")
        control_total = release["control_total"]
        if (
            not _strict_int(control_total)
            or control_total < 0
            or control_total != declared_row_count
        ):
            raise ReadinessError("ACTION_CONTROL_TOTAL_MISMATCH")
        try:
            payload_digest = canonical_digest(pages)
        except (TypeError, ValueError, RecursionError):
            raise ReadinessError("ACTION_PAYLOAD_DIGEST_INVALID") from None
        payload_hash = release["payload_sha256"]
        if not _is_hex64(payload_hash) or payload_hash != payload_digest:
            raise ReadinessError("ACTION_PAYLOAD_DIGEST_INVALID")
        if not _is_hex64(release["source_artifact_sha256"]):
            raise ReadinessError("ACTION_SOURCE_HASH_INVALID")
        provenance_receipt = release["provenance_receipt"]
        if not _action_token(provenance_receipt, 512):
            raise ReadinessError("ACTION_PROVENANCE_INVALID")
        _assert_no_secret(provenance_receipt)
        release_meta.append(
            {
                "release": release,
                "watermark_str": release["watermark"],
                "watermark_dt": watermark_dt,
                "retrieved_dt": retrieved_dt,
                "effective_from_str": release["effective_from"],
                "effective_through_str": release["effective_through"],
                "effective_from": effective_from,
                "effective_through": effective_through,
            }
        )
        previous_watermark = watermark_dt
        previous_published = published_dt
        previous_retrieved = retrieved_dt
        previous_effective_from = effective_from
        previous_effective_through = effective_through

    active: dict[str, dict[str, Any]] = {}
    cancelled: dict[str, dict[str, Any]] = {}
    history: dict[str, list[dict[str, Any]]] = {}
    all_history_ex_dates_by_isin: dict[str, set[date]] = {}
    seen_event_ids: set[str] = set()
    seen_record_ids: set[str] = set()
    folded_rows = 0
    covered_series = contract["covered_series"]
    for meta in release_meta:
        release = meta["release"]
        effective_from = meta["effective_from"]
        effective_through = meta["effective_through"]
        watermark_dt = meta["watermark_dt"]
        for page in release["pages"]:
            for row in page["events"]:
                folded_rows += 1
                if folded_rows > 50_000:
                    raise ReadinessError("ACTION_RELEASE_SIZE_LIMIT")
                if type(row) is not dict or set(row) != _ACTION_EVENT_KEYS:
                    raise ReadinessError("ACTION_EVENT_KEYS_INVALID")
                record_kind = row["record_kind"]
                if type(record_kind) is not str or record_kind not in {
                    "NEW",
                    "AMENDMENT",
                    "CANCELLATION",
                }:
                    raise ReadinessError("ACTION_RECORD_KIND_INVALID")
                record_id = row["record_id"]
                event_id = row["event_id"]
                if not _action_token(record_id, 128) or not _action_token(
                    event_id, 128
                ):
                    raise ReadinessError("ACTION_EVENT_FIELD_INVALID")
                isin = row["isin"]
                if type(isin) is not str or not valid_isin(isin):
                    raise ReadinessError("ACTION_INVALID_ISIN")
                symbol = row["symbol"]
                if (
                    type(symbol) is not str
                    or not (1 <= len(symbol) <= 32)
                    or symbol != symbol.strip().upper()
                ):
                    raise ReadinessError("ACTION_SYMBOL_INVALID")
                series = row["series"]
                if type(series) is not str:
                    raise ReadinessError("ACTION_EVENT_FIELD_INVALID")
                if series not in covered_series:
                    raise ReadinessError("ACTION_UNKNOWN_SERIES")
                ex_date_value = row["ex_date"]
                ex_date_obj = _action_date(ex_date_value, "ACTION_RELEASE_DATE_INVALID")
                if not (effective_from <= ex_date_obj <= effective_through):
                    raise ReadinessError("ACTION_EVENT_OUTSIDE_INTERVAL")
                announced_dt = _action_iso(
                    row["announced_at"], "ACTION_RELEASE_TIME_INVALID"
                )
                if announced_dt > watermark_dt:
                    raise ReadinessError("ACTION_ANNOUNCEMENT_AFTER_WATERMARK")
                terms = row["terms"]
                if type(terms) is not dict or not (1 <= len(terms) <= 64):
                    raise ReadinessError("ACTION_TERMS_INVALID")
                for key, value in terms.items():
                    if type(key) is not str or not (1 <= len(key) <= 64):
                        raise ReadinessError("ACTION_TERMS_INVALID")
                    if type(value) is str:
                        if len(value) > 512:
                            raise ReadinessError("ACTION_TERMS_INVALID")
                    elif value is None or type(value) is bool or type(value) is int:
                        pass
                    elif type(value) is float:
                        if not isfinite(value):
                            raise ReadinessError("ACTION_TERMS_INVALID")
                    else:
                        raise ReadinessError("ACTION_TERMS_INVALID")
                try:
                    encoded_terms = json.dumps(
                        terms,
                        sort_keys=True,
                        separators=(",", ":"),
                        allow_nan=False,
                    ).encode()
                except (TypeError, ValueError, RecursionError):
                    raise ReadinessError("ACTION_TERMS_INVALID") from None
                if len(encoded_terms) > 8192:
                    raise ReadinessError("ACTION_TERMS_INVALID")
                try:
                    terms_digest = canonical_digest(terms)
                except (TypeError, ValueError, RecursionError):
                    raise ReadinessError("ACTION_TERMS_DIGEST_MISMATCH") from None
                if (
                    not _is_hex64(row["terms_sha256"])
                    or row["terms_sha256"] != terms_digest
                ):
                    raise ReadinessError("ACTION_TERMS_DIGEST_MISMATCH")
                unsupported_terms = row["unsupported_terms"]
                if type(unsupported_terms) is not list or len(unsupported_terms) > 32:
                    raise ReadinessError("ACTION_EVENT_FIELD_INVALID")
                for term in unsupported_terms:
                    if not _action_token(term, 128):
                        raise ReadinessError("ACTION_EVENT_FIELD_INVALID")
                if len(set(unsupported_terms)) != len(unsupported_terms):
                    raise ReadinessError("ACTION_EVENT_FIELD_INVALID")
                if type(row["terms_complete"]) is not bool:
                    raise ReadinessError("ACTION_EVENT_FIELD_INVALID")
                action_type = row["action_type"]
                if type(action_type) is not str or not (1 <= len(action_type) <= 64):
                    raise ReadinessError("ACTION_EVENT_FIELD_INVALID")

                if record_id in seen_record_ids:
                    raise ReadinessError("ACTION_DUPLICATE_RECORD_ID")
                seen_record_ids.add(record_id)
                if record_kind == "NEW":
                    if event_id in seen_event_ids:
                        raise ReadinessError("ACTION_DUPLICATE_EVENT")
                    entry = dict(row)
                    entry["version"] = 1
                    entry["last_announced_dt"] = announced_dt
                    active[event_id] = entry
                    seen_event_ids.add(event_id)
                    history.setdefault(event_id, []).append(dict(row))
                    all_history_ex_dates_by_isin.setdefault(isin, set()).add(
                        ex_date_obj
                    )
                elif record_kind == "AMENDMENT":
                    if event_id not in active:
                        raise ReadinessError("ACTION_AMBIGUOUS_AMENDMENT")
                    current = active[event_id]
                    if row["action_type"] != current["action_type"]:
                        raise ReadinessError("ACTION_AMENDMENT_TYPE_CHANGE")
                    if (
                        row["isin"] != current["isin"]
                        or row["series"] != current["series"]
                    ):
                        raise ReadinessError("ACTION_IDENTITY_CHANGE_IN_AMENDMENT")
                    if (
                        row["symbol"] != current["symbol"]
                        and row["action_type"] != "SYMBOL_CHANGE"
                    ):
                        raise ReadinessError("ACTION_IDENTITY_CHANGE_IN_AMENDMENT")
                    if announced_dt < current["last_announced_dt"]:
                        raise ReadinessError("ACTION_BACKDATED_AMENDMENT")
                    prior_ex_date = _action_date(
                        current["ex_date"], "ACTION_RELEASE_DATE_INVALID"
                    )
                    history_dates = all_history_ex_dates_by_isin.setdefault(
                        row["isin"], set()
                    )
                    history_dates.add(prior_ex_date)
                    history_dates.add(ex_date_obj)
                    updated = dict(row)
                    updated["version"] = current["version"] + 1
                    updated["last_announced_dt"] = announced_dt
                    active[event_id] = updated
                    history.setdefault(event_id, []).append(dict(row))
                    cancelled.pop(event_id, None)
                else:
                    if event_id not in active:
                        raise ReadinessError("ACTION_AMBIGUOUS_CANCELLATION")
                    current = active[event_id]
                    if (
                        row["action_type"] != current["action_type"]
                        or row["isin"] != current["isin"]
                        or row["series"] != current["series"]
                        or row["symbol"] != current["symbol"]
                    ):
                        raise ReadinessError("ACTION_AMBIGUOUS_CANCELLATION")
                    if announced_dt < current["last_announced_dt"]:
                        raise ReadinessError("ACTION_BACKDATED_AMENDMENT")
                    cancelled[event_id] = {
                        "isin": current["isin"],
                        "ex_date": current["ex_date"],
                        "cancellation_record_id": row["record_id"],
                        "cancelled_watermark": meta["watermark_str"],
                        "final_version": current["version"],
                        "history_len": len(history[event_id]) + 1,
                    }
                    del active[event_id]
                    history.setdefault(event_id, []).append(dict(row))

    last_meta = release_meta[-1]
    last_release = last_meta["release"]
    last_release_sha256 = canonical_digest(last_release)
    return {
        "active": active,
        "cancelled": cancelled,
        "history": history,
        "all_history_ex_dates_by_isin": all_history_ex_dates_by_isin,
        "releases_applied": applied_count,
        "release_count_total": release_count,
        "excluded_after_cutoff": release_count - applied_count,
        "last_applied_release_seq": applied_count,
        "last_watermark": last_meta["watermark_str"],
        "last_release_sha256": last_release_sha256,
        "effective_from": last_meta["effective_from_str"],
        "effective_through": last_meta["effective_through_str"],
        "effective_from_date": last_meta["effective_from"],
        "effective_through_date": last_meta["effective_through"],
        "last_watermark_dt": last_meta["watermark_dt"],
        "retrieved_dates": [
            meta["retrieved_dt"].astimezone(IST).date() for meta in release_meta
        ],
    }


def _action_bundle_total(bundle: Any) -> int:
    if isinstance(bundle, Mapping):
        releases = bundle.get("releases")
        if isinstance(releases, list):
            return len(releases)
    return 0


def _action_bundle_sha256(bundle: Any, source_bundle_sha256: Any) -> str | None:
    if source_bundle_sha256 is not None:
        return source_bundle_sha256 if type(source_bundle_sha256) is str else None
    if bundle is None:
        return None
    try:
        return canonical_digest(bundle)
    except (TypeError, ValueError, RecursionError, OverflowError):
        return None


def _action_sorted_prior_terms(prior: ActionCheck | None) -> list[str]:
    if prior is None:
        return []
    result: set[str] = set()
    try:
        values = list(prior.unsupported_terms)
    except TypeError:
        return []
    for value in values:
        if isinstance(value, str):
            result.add(value)
    return sorted(result)


def _action_report_row(
    *,
    symbol: str,
    isin: str | None,
    series: str | None,
    outcome: str,
    detail: str | None,
    verified_absence: bool,
    active_event_ids: Sequence[str] = (),
    active_events: Sequence[str] = (),
    cancelled_event_ids: Sequence[str] = (),
    cancelled_events: Sequence[Mapping[str, Any]] = (),
    revision_history: Sequence[Mapping[str, Any]] = (),
    prior_warnings: Sequence[Any] = (),
    prior_observations: Sequence[Any] = (),
    warnings: Sequence[Any] | None = None,
    unsupported_terms: Sequence[Any] = (),
    action_check: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    warnings_list = list(prior_warnings if warnings is None else warnings)
    return {
        "symbol": symbol,
        "isin": isin,
        "series": series,
        "coverage_outcome": outcome,
        "coverage_outcome_detail": detail,
        "verified_absence": verified_absence,
        "active_event_ids": list(active_event_ids),
        "active_events": list(active_events),
        "cancelled_event_ids": list(cancelled_event_ids),
        "cancelled_events": [dict(entry) for entry in cancelled_events],
        "revision_history": [dict(entry) for entry in revision_history],
        "prior_warnings": list(prior_warnings),
        "prior_observations": list(prior_observations),
        "warnings": warnings_list,
        "unsupported_terms": list(unsupported_terms),
        "action_check": dict(action_check) if action_check is not None else None,
    }


def _action_check_dict(
    *,
    symbol: str,
    isin: str,
    checked_through: str,
    events: Sequence[str],
    warnings: Sequence[str],
    revision: str | None,
    cancelled_revision: str | None,
    unsupported_terms: Sequence[str],
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "isin": isin,
        "coverage": "VERIFIED",
        "checked_through": checked_through,
        "events": list(events),
        "warnings": list(warnings),
        "revision": revision,
        "cancelled_revision": cancelled_revision,
        "unsupported_terms": list(unsupported_terms),
    }


def _action_counts(per_symbol: Mapping[str, Mapping[str, Any]]) -> dict[str, int]:
    counts = dict.fromkeys(_ACTION_COVERAGE_OUTCOMES, 0)
    for row in per_symbol.values():
        outcome = row.get("coverage_outcome")
        if outcome in counts:
            counts[outcome] += 1
    return counts


def _action_summary(
    *,
    chain_status: str,
    all_required_absence: bool,
    window_from: str | None,
    window_through: str | None,
    checked_through: str | None,
    cutoff: str | None,
    bundle_sha256: str | None,
    contract_digest: str | None,
    contract_id: str | None,
    provider: str | None,
    source_kind: str | None,
    license_id: str | None,
    license_terms_sha256: str | None,
    effective_from: str | None,
    effective_through: str | None,
    release_count_total: int,
    releases_applied: int,
    excluded_after_cutoff: int,
    last_applied_release_seq: int | None,
    last_watermark: str | None,
    last_release_sha256: str | None,
    errors: Sequence[str],
    blockers: Sequence[str],
    per_symbol: Mapping[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema": _ACTION_COVERAGE_REPORT_SCHEMA,
        "chain_status": chain_status,
        "all_required_absence": all_required_absence,
        "window_from": window_from,
        "window_through": window_through,
        "checked_through": checked_through,
        "cutoff": cutoff,
        "bundle_sha256": bundle_sha256,
        "contract_digest": contract_digest,
        "contract_id": contract_id,
        "provider": provider,
        "source_kind": source_kind,
        "license_id": license_id,
        "license_terms_sha256": license_terms_sha256,
        "effective_from": effective_from,
        "effective_through": effective_through,
        "release_count_total": release_count_total,
        "releases_applied": releases_applied,
        "excluded_after_cutoff": excluded_after_cutoff,
        "last_applied_release_seq": last_applied_release_seq,
        "last_watermark": last_watermark,
        "last_release_sha256": last_release_sha256,
        "errors": list(errors),
        "blockers": list(blockers),
        "counts": _action_counts(per_symbol),
        "per_symbol": per_symbol,
    }


def _action_prior_for_symbol(
    prior_checks: Mapping[str, Any] | None, sym: str
) -> ActionCheck | None:
    if not isinstance(prior_checks, Mapping):
        return None
    value = prior_checks.get(sym)
    return value if isinstance(value, ActionCheck) else None


def _action_prior_explained(
    observation: Any,
    *,
    active_desc_set: set[str],
    hist_dates: set[date],
    win_from: date,
    target: date,
) -> bool:
    if not isinstance(observation, str):
        return False
    if observation in active_desc_set:
        return True
    match = re.fullmatch(r"NSE_NOTICE:(\d{4}-\d{2}-\d{2})", observation)
    if match is None:
        match = re.fullmatch(r"UPSTOX_ACTION:(\d{4}-\d{2}-\d{2}):.+", observation)
    if match is None:
        return False
    try:
        parsed = date.fromisoformat(match.group(1))
    except ValueError:
        return False
    if parsed.isoformat() != match.group(1):
        return False
    return win_from <= parsed <= target and parsed in hist_dates


def _action_fallback_summary(
    bundle: Any,
    required_symbols: Any,
    source_bundle_sha256: Any,
) -> dict[str, Any]:
    try:
        raw_symbols = list(required_symbols)
    except Exception:  # noqa: BLE001 - fallback must never raise
        raw_symbols = []
    keys = sorted({s for s in raw_symbols if type(s) is str and s})
    try:
        total = _action_bundle_total(bundle)
    except Exception:  # noqa: BLE001 - fallback must never raise
        total = 0
    try:
        bundle_sha = _action_bundle_sha256(bundle, source_bundle_sha256)
    except Exception:  # noqa: BLE001 - fallback must never raise
        bundle_sha = None
    errors = ["ACTION_COVERAGE_INVALID", "ACTION_COVERAGE_UNVERIFIED"]
    per_symbol = {
        sym: _action_report_row(
            symbol=sym,
            isin=None,
            series=None,
            outcome="FAILED_LOOKUP",
            detail="ACTION_COVERAGE_INVALID",
            verified_absence=False,
            action_check=None,
        )
        for sym in keys
    }
    return _action_summary(
        chain_status="BLOCKED",
        all_required_absence=False,
        window_from=None,
        window_through=None,
        checked_through=None,
        cutoff=None,
        bundle_sha256=bundle_sha,
        contract_digest=None,
        contract_id=None,
        provider=None,
        source_kind=None,
        license_id=None,
        license_terms_sha256=None,
        effective_from=None,
        effective_through=None,
        release_count_total=total,
        releases_applied=0,
        excluded_after_cutoff=total,
        last_applied_release_seq=None,
        last_watermark=None,
        last_release_sha256=None,
        errors=errors,
        blockers=errors,
        per_symbol=per_symbol,
    )


def verify_action_coverage(  # noqa: C901
    bundle: Mapping[str, Any] | None,
    *,
    securities: Mapping[str, Security],
    required_symbols: Iterable[str],
    request_time: datetime,
    coverage_from: str | None = None,
    prior_checks: Mapping[str, ActionCheck] | None = None,
    source_bundle_sha256: str | None = None,
) -> dict[str, Any]:
    try:
        return _verify_action_coverage_impl(
            bundle,
            securities=securities,
            required_symbols=required_symbols,
            request_time=request_time,
            coverage_from=coverage_from,
            prior_checks=prior_checks,
            source_bundle_sha256=source_bundle_sha256,
        )
    except Exception:  # noqa: BLE001 - public verifier must never raise
        return _action_fallback_summary(bundle, required_symbols, source_bundle_sha256)


def _verify_action_coverage_impl(  # noqa: C901
    bundle: Mapping[str, Any] | None,
    *,
    securities: Mapping[str, Security],
    required_symbols: Iterable[str],
    request_time: datetime,
    coverage_from: str | None,
    prior_checks: Mapping[str, ActionCheck] | None,
    source_bundle_sha256: str | None,
) -> dict[str, Any]:
    input_valid = True
    try:
        raw_symbols = list(required_symbols)
    except Exception:  # noqa: BLE001 - non-iterable input is invalid
        raw_symbols = []
        input_valid = False
    for symbol in raw_symbols:
        if type(symbol) is not str or not symbol or symbol != symbol.strip():
            input_valid = False
    per_symbols_keys = sorted({s for s in raw_symbols if type(s) is str and s})
    securities_is_mapping = isinstance(securities, Mapping)
    if not securities_is_mapping:
        input_valid = False
    prior_is_mapping = isinstance(prior_checks, Mapping)
    if prior_checks is not None and not prior_is_mapping:
        input_valid = False
    if prior_is_mapping:
        try:
            prior_values = list(prior_checks.values())
        except Exception:  # noqa: BLE001 - malformed mapping
            prior_values = []
            input_valid = False
        for value in prior_values:
            if value is not None and not isinstance(value, ActionCheck):
                input_valid = False
                break

    bundle_sha = _action_bundle_sha256(bundle, source_bundle_sha256)
    try:
        cutoff = _now_aware(request_time, "request_time")
    except ReadinessError:
        cutoff = None
    if cutoff is None:
        total = _action_bundle_total(bundle)
        per_symbol: dict[str, dict[str, Any]] = {}
        for sym in per_symbols_keys:
            sec = securities.get(sym) if securities_is_mapping else None
            row_isin = (
                sec.isin
                if isinstance(sec, Security) and type(sec.isin) is str
                else None
            )
            row_series = (
                sec.series
                if isinstance(sec, Security) and type(sec.series) is str
                else None
            )
            prior = _action_prior_for_symbol(prior_checks, sym)
            prior_warnings = list(prior.warnings) if prior is not None else []
            prior_observations = list(prior.events) if prior is not None else []
            unsupported = _action_sorted_prior_terms(prior)
            per_symbol[sym] = _action_report_row(
                symbol=sym,
                isin=row_isin,
                series=row_series,
                outcome="FAILED_LOOKUP",
                detail="ACTION_REQUIRED_INPUT_INVALID",
                verified_absence=False,
                prior_warnings=prior_warnings,
                prior_observations=prior_observations,
                warnings=prior_warnings,
                unsupported_terms=unsupported,
                action_check=None,
            )
        errors = ["ACTION_COVERAGE_UNVERIFIED", "ACTION_REQUIRED_INPUT_INVALID"]
        return _action_summary(
            chain_status="BLOCKED",
            all_required_absence=False,
            window_from=None,
            window_through=None,
            checked_through=None,
            cutoff=None,
            bundle_sha256=bundle_sha,
            contract_digest=None,
            contract_id=None,
            provider=None,
            source_kind=None,
            license_id=None,
            license_terms_sha256=None,
            effective_from=None,
            effective_through=None,
            release_count_total=total,
            releases_applied=0,
            excluded_after_cutoff=total,
            last_applied_release_seq=None,
            last_watermark=None,
            last_release_sha256=None,
            errors=errors,
            blockers=errors,
            per_symbol=per_symbol,
        )

    target = cutoff.astimezone(IST).date()
    window_through = target.isoformat()
    checked_through = target.isoformat()
    cutoff_str = cutoff.isoformat()
    input_errors: set[str] = set()
    if not input_valid:
        input_errors.add("ACTION_REQUIRED_INPUT_INVALID")
    win_from: date | None = None
    window_from: str | None = None
    if coverage_from is None:
        win_from = target
        window_from = target.isoformat()
    else:
        parsed_coverage_from: date | None = None
        if type(coverage_from) is str:
            try:
                parsed_coverage_from = _date_parse(coverage_from, "coverage_from")
            except ReadinessError:
                parsed_coverage_from = None
        if parsed_coverage_from is not None and parsed_coverage_from <= target:
            win_from = parsed_coverage_from
            window_from = parsed_coverage_from.isoformat()
        else:
            input_errors.add("ACTION_REQUIRED_INPUT_INVALID")

    release_count_total = _action_bundle_total(bundle)
    contract_meta: dict[str, str] | None = None
    contract_clean: dict[str, Any] | None = None
    chain_result: dict[str, Any] | None = None
    structural_error: str | None = None
    prefix_k = 0
    if bundle is None:
        structural_error = "ACTION_COVERAGE_BUNDLE_MISSING"
    elif not isinstance(bundle, Mapping):
        structural_error = "ACTION_COVERAGE_SCHEMA_INVALID"
    else:
        try:
            bundle_doc = dict(bundle)
            if (
                set(bundle_doc) != {"schema", "contract", "releases"}
                or bundle_doc.get("schema") != _ACTION_COVERAGE_SCHEMA
            ):
                raise ReadinessError("ACTION_COVERAGE_SCHEMA_INVALID")
            contract_document = bundle_doc["contract"]
            if isinstance(contract_document, Mapping):
                contract_clean = dict(contract_document)
            else:
                contract_clean = contract_document
            contract_digest = _validate_action_source_contract(contract_clean)
            contract_meta = {
                "contract_digest": contract_digest,
                "contract_id": contract_clean["contract_id"],
                "provider": contract_clean["provider"],
                "source_kind": contract_clean["source_kind"],
                "license_id": contract_clean["license"]["license_id"],
                "license_terms_sha256": contract_clean["license"]["terms_sha256"],
            }
            releases_document = bundle_doc["releases"]
            if (
                isinstance(releases_document, list)
                and 1 <= len(releases_document) <= 64
            ):
                prefix_k = _action_release_prefix(releases_document, cutoff)
            chain_result = _validate_and_fold_chain(
                contract_clean, releases_document, cutoff=cutoff
            )
        except ReadinessError as exc:
            structural_error = exc.code

    chain_errors = set(input_errors)
    releases_applied = 0
    excluded_after_cutoff = release_count_total - prefix_k
    last_applied_release_seq: int | None = None
    last_watermark: str | None = None
    last_release_sha256: str | None = None
    effective_from: str | None = None
    effective_through: str | None = None
    if structural_error is not None:
        chain_errors.add(structural_error)
        if contract_meta is None:
            excluded_after_cutoff = release_count_total
        else:
            excluded_after_cutoff = release_count_total - prefix_k
    elif chain_result is not None:
        if contract_clean is None or contract_meta is None:
            raise ReadinessError("ACTION_COVERAGE_INVALID")
        releases_applied = chain_result["releases_applied"]
        excluded_after_cutoff = chain_result["excluded_after_cutoff"]
        last_applied_release_seq = chain_result["last_applied_release_seq"]
        last_watermark = chain_result["last_watermark"]
        last_release_sha256 = chain_result["last_release_sha256"]
        effective_from = chain_result["effective_from"]
        effective_through = chain_result["effective_through"]
        license_document = contract_clean["license"]
        license_from = _action_date(
            license_document["valid_from"], "ACTION_LICENSE_INVALID"
        )
        license_through = _action_date(
            license_document["valid_through"], "ACTION_LICENSE_INVALID"
        )
        if target < license_from:
            chain_errors.add("ACTION_LICENSE_NOT_YET_VALID")
        if target > license_through:
            chain_errors.add("ACTION_LICENSE_EXPIRED")
        for retrieved_date in chain_result["retrieved_dates"]:
            if not (license_from <= retrieved_date <= license_through):
                chain_errors.add("ACTION_LICENSE_INVALID_AT_RETRIEVAL")
                break
        contract_from = _action_date(
            contract_clean["valid_from"], "ACTION_CONTRACT_FIELD_INVALID"
        )
        contract_through = _action_date(
            contract_clean["valid_through"], "ACTION_CONTRACT_FIELD_INVALID"
        )
        if target < contract_from:
            chain_errors.add("ACTION_CONTRACT_NOT_YET_VALID")
        if target > contract_through:
            chain_errors.add("ACTION_CONTRACT_EXPIRED")
        contract_issued_dt = _action_iso(
            contract_clean["issued_at"], "ACTION_RELEASE_TIME_INVALID"
        )
        if contract_issued_dt > cutoff:
            chain_errors.add("ACTION_CONTRACT_ISSUED_AFTER_CUTOFF")
        if win_from is not None and not (
            chain_result["effective_from_date"] <= win_from
            and chain_result["effective_through_date"] >= target
        ):
            chain_errors.add("ACTION_COVERAGE_INTERVAL_INCOMPLETE")
        watermark_dt = chain_result["last_watermark_dt"]
        watermark_age = cutoff - watermark_dt
        max_age = timedelta(seconds=contract_clean["watermark_max_age_seconds"])
        if watermark_dt.astimezone(IST).date() != target or not (
            timedelta(0) <= watermark_age <= max_age
        ):
            chain_errors.add("ACTION_COVERAGE_STALE")

    if chain_errors:
        chain_errors.add("ACTION_COVERAGE_UNVERIFIED")
    errors = sorted(chain_errors)
    chain_status = "VERIFIED" if not errors else "BLOCKED"

    per_symbol: dict[str, dict[str, Any]] = {}
    symbol_blockers_list: list[set[str]] = []
    for sym in per_symbols_keys:
        sec = securities.get(sym) if securities_is_mapping else None
        prior = _action_prior_for_symbol(prior_checks, sym)
        prior_warnings = list(prior.warnings) if prior is not None else []
        prior_observations = list(prior.events) if prior is not None else []
        prior_unsupported = _action_sorted_prior_terms(prior)
        row_isin = (
            sec.isin if isinstance(sec, Security) and type(sec.isin) is str else None
        )
        row_series = (
            sec.series
            if isinstance(sec, Security) and type(sec.series) is str
            else None
        )
        identity_valid = (
            isinstance(sec, Security)
            and sec.symbol == sym
            and sec.exchange == "NSE"
            and type(sec.isin) is str
            and valid_isin(sec.isin)
        )
        if not identity_valid:
            per_symbol[sym] = _action_report_row(
                symbol=sym,
                isin=row_isin,
                series=row_series,
                outcome="UNSUPPORTED_IDENTITY",
                detail="IDENTITY_UNVERIFIED",
                verified_absence=False,
                prior_warnings=prior_warnings,
                prior_observations=prior_observations,
                warnings=prior_warnings,
                unsupported_terms=prior_unsupported,
                action_check=None,
            )
            symbol_blockers_list.append(
                {"ACTION_IDENTITY_UNVERIFIED", "ACTION_COVERAGE_UNVERIFIED"}
            )
            continue
        if chain_status != "VERIFIED":
            if bundle is None and prior is not None and not prior_observations:
                outcome = "NO_MATCHING_EVENT"
                detail: str | None = "POSITIVE_ONLY_LOOKUP_NO_MATCH"
            else:
                outcome = "FAILED_LOOKUP"
                detail = next(
                    (code for code in errors if code != "ACTION_COVERAGE_UNVERIFIED"),
                    None,
                )
            per_symbol[sym] = _action_report_row(
                symbol=sym,
                isin=row_isin,
                series=row_series,
                outcome=outcome,
                detail=detail,
                verified_absence=False,
                prior_warnings=prior_warnings,
                prior_observations=prior_observations,
                warnings=prior_warnings,
                unsupported_terms=prior_unsupported,
                action_check=None,
            )
            symbol_blockers_list.append({"ACTION_COVERAGE_UNVERIFIED"})
            continue
        if (
            contract_clean is None
            or contract_meta is None
            or chain_result is None
            or win_from is None
        ):
            raise ReadinessError("ACTION_COVERAGE_INVALID")
        if sec.series not in contract_clean["covered_series"]:
            per_symbol[sym] = _action_report_row(
                symbol=sym,
                isin=row_isin,
                series=row_series,
                outcome="UNSUPPORTED_IDENTITY",
                detail="SERIES_UNCOVERED",
                verified_absence=False,
                prior_warnings=prior_warnings,
                prior_observations=prior_observations,
                warnings=prior_warnings,
                unsupported_terms=prior_unsupported,
                action_check=None,
            )
            symbol_blockers_list.append(
                {"ACTION_SERIES_UNCOVERED", "ACTION_COVERAGE_UNVERIFIED"}
            )
            continue

        active: dict[str, dict[str, Any]] = chain_result["active"]
        cancelled: dict[str, dict[str, Any]] = chain_result["cancelled"]
        history: dict[str, list[dict[str, Any]]] = chain_result["history"]
        hist_dates_map: dict[str, set[date]] = chain_result[
            "all_history_ex_dates_by_isin"
        ]
        act_in_win: list[dict[str, Any]] = []
        for entry in active.values():
            if entry["isin"] != sec.isin:
                continue
            try:
                entry_ex_date = _action_date(
                    entry["ex_date"], "ACTION_RELEASE_DATE_INVALID"
                )
            except ReadinessError:
                continue
            if win_from <= entry_ex_date <= target:
                act_in_win.append(entry)
        act_in_win.sort(key=lambda entry: (entry["ex_date"], entry["event_id"]))
        unsupported_set: set[str] = set()
        for entry in act_in_win:
            unsupported_set.update(entry["unsupported_terms"])
            if entry["action_type"] not in _ACTION_COVERAGE_EVENT_TYPES:
                unsupported_set.add(f"UNSUPPORTED_ACTION_TYPE:{entry['action_type']}")
            if not entry["terms_complete"]:
                unsupported_set.add("TERMS_INCOMPLETE")
        all_unsupported = sorted(unsupported_set)
        act_descs = sorted(
            {
                f"{entry['event_id']}:{entry['action_type']}:"
                f"{entry['ex_date']}:{entry['terms_sha256'][:16]}"
                for entry in act_in_win
            }
        )
        active_event_ids = sorted({entry["event_id"] for entry in act_in_win})
        hist_dates = hist_dates_map.get(sec.isin, set())
        active_desc_set = set(act_descs)
        unexplained_list = [
            observation
            for observation in prior_observations
            if not _action_prior_explained(
                observation,
                active_desc_set=active_desc_set,
                hist_dates=hist_dates,
                win_from=win_from,
                target=target,
            )
        ]
        try:
            unexplained = sorted(set(unexplained_list))
        except TypeError:
            unexplained = sorted({str(item) for item in unexplained_list})

        cancelled_event_ids: list[str] = []
        cancelled_events: list[dict[str, Any]] = []
        for cid in sorted(cancelled):
            entry = cancelled[cid]
            if entry.get("isin") != sec.isin:
                continue
            try:
                cancelled_ex_date = _action_date(
                    entry["ex_date"], "ACTION_RELEASE_DATE_INVALID"
                )
            except ReadinessError:
                continue
            if win_from <= cancelled_ex_date <= target:
                cancelled_event_ids.append(cid)
                cancelled_events.append(
                    {
                        "event_id": cid,
                        "ex_date": entry["ex_date"],
                        "cancellation_record_id": entry["cancellation_record_id"],
                        "cancelled_watermark": entry["cancelled_watermark"],
                    }
                )
        revision_history: list[dict[str, Any]] = []
        for event_id in sorted(history):
            records = history[event_id]
            if not records or records[0].get("isin") != sec.isin or len(records) <= 1:
                continue
            touches_window = False
            for record in records:
                try:
                    record_ex_date = _action_date(
                        record["ex_date"], "ACTION_RELEASE_DATE_INVALID"
                    )
                except ReadinessError:
                    continue
                if win_from <= record_ex_date <= target:
                    touches_window = True
                    break
            if not touches_window:
                continue
            if event_id in active:
                final_version = active[event_id]["version"]
            elif event_id in cancelled:
                final_version = cancelled[event_id]["final_version"]
            else:
                final_version = 1
            revision_history.append(
                {
                    "event_id": event_id,
                    "record_count": len(records),
                    "final_version": final_version,
                }
            )
        provenance_tag = (
            f"ACTION_SOURCE_VERIFIED:"
            f"{contract_meta['contract_digest'][:16]}:{chain_result['releases_applied']}"
        )
        prior_flags_unresolved = bool(
            prior is not None
            and (
                prior.revision is not None
                or prior.cancelled_revision is not None
                or bool(prior.unsupported_terms)
            )
        )
        if unexplained or prior_flags_unresolved:
            if unexplained:
                outcome = "CONFLICT"
                detail = "PRIOR_OBSERVATION_UNEXPLAINED"
                blockers = {
                    "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
                    "ACTION_COVERAGE_UNVERIFIED",
                }
            else:
                outcome = "CONFLICT"
                detail = "PRIOR_FLAGS_UNRESOLVED"
                blockers = {
                    "ACTION_PRIOR_FLAGS_UNRESOLVED",
                    "ACTION_COVERAGE_UNVERIFIED",
                }
            per_symbol[sym] = _action_report_row(
                symbol=sym,
                isin=row_isin,
                series=row_series,
                outcome=outcome,
                detail=detail,
                verified_absence=False,
                active_event_ids=active_event_ids,
                active_events=act_descs,
                cancelled_event_ids=cancelled_event_ids,
                cancelled_events=cancelled_events,
                revision_history=revision_history,
                prior_warnings=prior_warnings,
                prior_observations=prior_observations,
                warnings=prior_warnings,
                unsupported_terms=prior_unsupported,
                action_check=None,
            )
            symbol_blockers_list.append(blockers)
            continue
        if act_in_win:
            conflict_map: dict[tuple[str, str], set[str]] = {}
            for entry in act_in_win:
                key = (entry["ex_date"], entry["action_type"])
                conflict_map.setdefault(key, set()).add(entry["event_id"])
            has_conflict = any(len(ids) > 1 for ids in conflict_map.values())
            amended_first = next(
                (entry for entry in act_in_win if entry.get("version", 1) > 1), None
            )
            if prior is not None and prior.revision is not None:
                revision_value = prior.revision
            elif amended_first is not None:
                revision_value = (
                    f"{amended_first['event_id']}:v{amended_first['version']}"
                )
            else:
                revision_value = None
            check = _action_check_dict(
                symbol=sym,
                isin=sec.isin,
                checked_through=checked_through,
                events=sorted(
                    set(act_descs)
                    | {
                        observation
                        for observation in prior_observations
                        if isinstance(observation, str)
                    }
                ),
                warnings=sorted(
                    set(prior_warnings)
                    | {
                        f"PRIOR_OBSERVATION:{observation}"
                        for observation in prior_observations
                        if isinstance(observation, str)
                    }
                    | {provenance_tag}
                ),
                revision=revision_value,
                cancelled_revision=(
                    prior.cancelled_revision if prior is not None else None
                ),
                unsupported_terms=all_unsupported,
            )
            blockers = {"KNOWN_CORPORATE_ACTION"}
            if all_unsupported:
                blockers.add("ACTION_UNSUPPORTED_TERMS")
            if has_conflict:
                blockers.add("ACTION_CONFLICTING_EVENTS")
            detail = (
                "UNSUPPORTED_TERMS"
                if all_unsupported
                else ("CONFLICTING_EVENTS" if has_conflict else "ACTIVE_EVENTS")
            )
            per_symbol[sym] = _action_report_row(
                symbol=sym,
                isin=row_isin,
                series=row_series,
                outcome="KNOWN_ACTION",
                detail=detail,
                verified_absence=False,
                active_event_ids=active_event_ids,
                active_events=act_descs,
                cancelled_event_ids=cancelled_event_ids,
                cancelled_events=cancelled_events,
                revision_history=revision_history,
                prior_warnings=prior_warnings,
                prior_observations=prior_observations,
                warnings=check["warnings"],
                unsupported_terms=all_unsupported,
                action_check=check,
            )
            symbol_blockers_list.append(blockers)
            continue

        cancel_in_win_ids: list[str] = []
        for cid in sorted(cancelled):
            entry = cancelled[cid]
            if entry.get("isin") != sec.isin:
                continue
            try:
                cancelled_ex_date = _action_date(
                    entry["ex_date"], "ACTION_RELEASE_DATE_INVALID"
                )
            except ReadinessError:
                continue
            if win_from <= cancelled_ex_date <= target:
                cancel_in_win_ids.append(cid)
        has_reconciled = bool(cancel_in_win_ids) or bool(prior_observations)
        outcome = "RECONCILED_EVENT" if has_reconciled else "VERIFIED_ABSENCE"
        detail = "RESOLVED_CANCELLATION" if has_reconciled else None
        warnings_list = sorted(
            set(prior_warnings)
            | {
                f"PRIOR_OBSERVATION:{observation}"
                for observation in prior_observations
                if isinstance(observation, str)
            }
            | {
                f"ACTION_CANCELLED_RESOLVED:{cid}:"
                f"{cancelled[cid]['ex_date']}:"
                f"{cancelled[cid]['cancellation_record_id']}"
                for cid in cancel_in_win_ids
            }
            | {provenance_tag}
        )
        check = _action_check_dict(
            symbol=sym,
            isin=sec.isin,
            checked_through=checked_through,
            events=[],
            warnings=warnings_list,
            revision=None,
            cancelled_revision=None,
            unsupported_terms=[],
        )
        per_symbol[sym] = _action_report_row(
            symbol=sym,
            isin=row_isin,
            series=row_series,
            outcome=outcome,
            detail=detail,
            verified_absence=True,
            active_event_ids=active_event_ids,
            active_events=act_descs,
            cancelled_event_ids=cancelled_event_ids,
            cancelled_events=cancelled_events,
            revision_history=revision_history,
            prior_warnings=prior_warnings,
            prior_observations=prior_observations,
            warnings=warnings_list,
            unsupported_terms=[],
            action_check=check,
        )
        symbol_blockers_list.append(set())

    blockers_set = set(errors)
    for item in symbol_blockers_list:
        blockers_set |= item
    blockers = sorted(blockers_set)
    all_required_absence = chain_status == "VERIFIED" and all(
        row["verified_absence"] for row in per_symbol.values()
    )
    return _action_summary(
        chain_status=chain_status,
        all_required_absence=all_required_absence,
        window_from=window_from,
        window_through=window_through,
        checked_through=checked_through,
        cutoff=cutoff_str,
        bundle_sha256=bundle_sha,
        contract_digest=contract_meta["contract_digest"] if contract_meta else None,
        contract_id=contract_meta["contract_id"] if contract_meta else None,
        provider=contract_meta["provider"] if contract_meta else None,
        source_kind=contract_meta["source_kind"] if contract_meta else None,
        license_id=contract_meta["license_id"] if contract_meta else None,
        license_terms_sha256=(
            contract_meta["license_terms_sha256"] if contract_meta else None
        ),
        effective_from=effective_from,
        effective_through=effective_through,
        release_count_total=release_count_total,
        releases_applied=releases_applied,
        excluded_after_cutoff=excluded_after_cutoff,
        last_applied_release_seq=last_applied_release_seq,
        last_watermark=last_watermark,
        last_release_sha256=last_release_sha256,
        errors=errors,
        blockers=blockers,
        per_symbol=per_symbol,
    )


def _coverage_required_symbols(  # noqa: C901
    ledger: Any,
    snapshot: Any,
    reconcile: Any,
) -> set[str]:
    symbols: set[str] = set()

    def add_symbol(row: Any) -> None:
        if isinstance(row, Mapping):
            symbol = row.get("symbol")
            if type(symbol) is str and symbol:
                symbols.add(symbol)

    def rows_from(container: Any, key: str) -> list[Any]:
        if not isinstance(container, Mapping):
            return []
        rows = container.get(key)
        if isinstance(rows, (list, tuple)):
            return list(rows)
        return []

    if isinstance(ledger, Mapping):
        for row in rows_from(ledger, "strategy_lots"):
            add_symbol(row)
        for row in rows_from(ledger, "external_holdings"):
            add_symbol(row)
        for row in rows_from(ledger, "orders"):
            if not isinstance(row, Mapping):
                continue
            status = row.get("status")
            if type(status) is str and status in {
                "ACKNOWLEDGED",
                "UNKNOWN",
                "PARTIALLY_FILLED",
            }:
                add_symbol(row)
    if snapshot is not None:
        try:
            holdings = snapshot.holdings
            rows = holdings.rows
        except AttributeError:
            rows = None
        if isinstance(rows, (tuple, list)):
            for row in rows:
                add_symbol(row)
    if isinstance(reconcile, Mapping):
        manual = reconcile.get("manual_activity")
        if isinstance(manual, Mapping):
            for row in rows_from(manual, "trades"):
                if not isinstance(row, Mapping):
                    continue
                classification = row.get("classification")
                if type(classification) is str and classification in {
                    "UNATTRIBUTED",
                    "CONFLICT",
                }:
                    add_symbol(row)
        orders = reconcile.get("order_reconciliation")
        if isinstance(orders, Mapping):
            for row in rows_from(orders, "pending_orders"):
                if not isinstance(row, Mapping):
                    continue
                classification = row.get("classification")
                if classification != "MATCHED_OPEN":
                    add_symbol(row)
    return symbols


def apply_action_coverage(  # noqa: C901
    evidence: MarketEvidence,
    bundle: Mapping[str, Any] | None,
    *,
    required_symbols: Iterable[str] = (),
    ledger_symbols: Iterable[str] = (),
    source_bundle_sha256: str | None = None,
) -> MarketEvidence:
    try:
        extra_req = {s for s in required_symbols if type(s) is str and s}
    except Exception:  # noqa: BLE001 - defensive input collection
        extra_req = set()
    try:
        ledger_set = {s for s in ledger_symbols if type(s) is str and s}
    except Exception:  # noqa: BLE001 - defensive input collection
        ledger_set = set()
    scan = None
    if isinstance(evidence.scans, Mapping) and evidence.latest_completed_session:
        scan = evidence.scans.get(evidence.latest_completed_session)
    coverage_symbols = extra_req | ledger_set
    if scan is not None:
        with suppress(TypeError):
            coverage_symbols |= set(scan.shortlist)
    securities = (
        scan.securities
        if scan is not None and isinstance(scan.securities, Mapping)
        else {}
    )
    prior_checks = (
        scan.action_checks
        if scan is not None and isinstance(scan.action_checks, Mapping)
        else {}
    )
    coverage_from: str | None = None
    if scan is not None:
        try:
            request_date = (
                _now_aware(evidence.request_time, "request_time").astimezone(IST).date()
            )
            scan_day = _date_parse(scan.session, "scan day")
            coverage_from = min(scan_day, request_date).isoformat()
        except ReadinessError:
            coverage_from = None
    summary = verify_action_coverage(
        bundle,
        securities=securities,
        required_symbols=set(coverage_symbols),
        request_time=evidence.request_time,
        coverage_from=coverage_from,
        prior_checks=prior_checks,
        source_bundle_sha256=source_bundle_sha256,
    )
    new_checks: dict[str, ActionCheck] = (
        dict(scan.action_checks) if scan is not None else {}
    )
    per_symbol = summary.get("per_symbol", {})
    if isinstance(per_symbol, Mapping):
        for sym in sorted(coverage_symbols):
            row = per_symbol.get(sym)
            action_check = row.get("action_check") if isinstance(row, Mapping) else None
            if action_check is None:
                continue
            new_checks[sym] = ActionCheck(
                symbol=action_check["symbol"],
                isin=action_check["isin"],
                coverage=action_check["coverage"],
                checked_through=action_check["checked_through"],
                events=tuple(action_check["events"]),
                warnings=tuple(action_check["warnings"]),
                revision=action_check["revision"],
                cancelled_revision=action_check["cancelled_revision"],
                unsupported_terms=tuple(action_check["unsupported_terms"]),
            )
    merged_blockers = set(evidence.evidence_blockers) | set(summary["blockers"])
    request_time_valid = False
    request_date_ist: date | None = None
    try:
        aware_request_time = _now_aware(evidence.request_time, "request_time")
        request_date_ist = aware_request_time.astimezone(IST).date()
        request_time_valid = True
    except ReadinessError:
        request_time_valid = False
    if (
        scan is not None
        and request_time_valid
        and request_date_ist is not None
        and coverage_symbols
    ):
        try:
            tmp_scan = replace(scan, action_checks=new_checks)
            validator_blockers, _ = _validate_action_checks(
                tmp_scan, set(coverage_symbols), request_date_ist
            )
            merged_blockers |= set(validator_blockers)
        except ReadinessError:
            merged_blockers.add("ACTION_COVERAGE_UNVERIFIED")
    merged_warnings = set(evidence.evidence_warnings)
    merged_warnings.add(f"ACTION_COVERAGE_BUNDLE:{summary['bundle_sha256']}")
    merged_warnings.add(
        f"ACTION_COVERAGE_CHAIN:{summary['chain_status']}:"
        f"{summary['releases_applied']}:{summary['last_watermark']}"
    )
    if isinstance(per_symbol, Mapping):
        for sym, row in per_symbol.items():
            if not isinstance(row, Mapping):
                continue
            action_check = row.get("action_check")
            if not isinstance(action_check, Mapping) or action_check.get("events"):
                continue
            prior = prior_checks.get(sym) if isinstance(prior_checks, Mapping) else None
            if isinstance(prior, ActionCheck):
                for warning in prior.warnings:
                    if isinstance(warning, str):
                        merged_warnings.add(f"{sym}:{warning}")
            for warning in action_check.get("warnings", []):
                if isinstance(warning, str) and (
                    warning.startswith("PRIOR_OBSERVATION:")
                    or warning.startswith("ACTION_CANCELLED_RESOLVED:")
                ):
                    merged_warnings.add(f"{sym}:{warning}")
    if scan is not None:
        new_scans = dict(evidence.scans)
        new_scans[evidence.latest_completed_session] = replace(
            scan, action_checks=new_checks
        )
    else:
        new_scans = evidence.scans
    return replace(
        evidence,
        scans=new_scans,
        evidence_blockers=tuple(sorted(merged_blockers)),
        evidence_warnings=tuple(sorted(merged_warnings)),
        action_coverage=summary,
    )


def _load_action_coverage_file(path: Path) -> tuple[dict[str, Any], str]:
    raw, file_sha256 = _read_private_bytes_input(Path(path), "action_coverage")
    document = _parse_json_strict(
        raw, "ACTION_COVERAGE_DUPLICATE_KEY", "ACTION_COVERAGE_JSON_INVALID"
    )
    if (
        not isinstance(document, dict)
        or set(document) != {"schema", "contract", "releases"}
        or document.get("schema") != _ACTION_COVERAGE_SCHEMA
    ):
        raise ReadinessError("ACTION_COVERAGE_SCHEMA_INVALID")
    return document, file_sha256


def load_action_coverage_evidence(path: Path) -> dict[str, Any]:
    document, _ = _load_action_coverage_file(Path(path))
    return document


def build_action_coverage_bundle(  # noqa: C901
    draft: Mapping[str, Any],
) -> dict[str, Any]:
    try:
        normalized = json.loads(json.dumps(draft, allow_nan=False))
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ReadinessError("ACTION_COVERAGE_JSON_INVALID") from None
    if (
        type(normalized) is not dict
        or set(normalized) != {"schema", "contract", "releases"}
        or normalized.get("schema") != _ACTION_COVERAGE_DRAFT_SCHEMA
    ):
        raise ReadinessError("ACTION_COVERAGE_SCHEMA_INVALID")
    try:
        contract = normalized["contract"]
        contract_digest = _validate_action_source_contract(contract)
        releases = normalized["releases"]
        if type(releases) is not list or not (1 <= len(releases) <= 64):
            raise ReadinessError("ACTION_RELEASE_SEQUENCE_INVALID")
        built_releases: list[dict[str, Any]] = []
        for index, draft_release in enumerate(releases):
            if (
                type(draft_release) is not dict
                or set(draft_release) != _ACTION_DRAFT_RELEASE_KEYS
            ):
                raise ReadinessError("ACTION_RELEASE_KEYS_INVALID")
            pages_in = draft_release["pages"]
            page_count = draft_release["page_count"]
            if (
                not _strict_int(page_count)
                or not (1 <= page_count <= 1000)
                or type(pages_in) is not list
                or len(pages_in) != page_count
            ):
                raise ReadinessError("ACTION_PAGE_COUNT_INVALID")
            pages_out: list[dict[str, Any]] = []
            for pidx, page in enumerate(pages_in):
                if type(page) is not dict or set(page) != _ACTION_DRAFT_PAGE_KEYS:
                    raise ReadinessError("ACTION_PAGE_KEYS_INVALID")
                page_index = page["page_index"]
                row_count = page["row_count"]
                events = page["events"]
                if not _strict_int(page_index) or page_index != pidx + 1:
                    raise ReadinessError("ACTION_PAGE_ORDER_INVALID")
                if (
                    not _strict_int(row_count)
                    or row_count < 0
                    or type(events) is not list
                    or len(events) != row_count
                ):
                    raise ReadinessError("ACTION_PAGE_ROW_COUNT_INVALID")
                try:
                    page_digest = canonical_digest(
                        {
                            "page_index": page_index,
                            "row_count": row_count,
                            "events": events,
                        }
                    )
                except (TypeError, ValueError, RecursionError):
                    raise ReadinessError("ACTION_PAGE_DIGEST_INVALID") from None
                pages_out.append(
                    {
                        "page_index": page_index,
                        "row_count": row_count,
                        "events": events,
                        "page_sha256": page_digest,
                    }
                )
            release_out = dict(draft_release)
            release_out["pages"] = pages_out
            try:
                release_out["payload_sha256"] = canonical_digest(pages_out)
            except (TypeError, ValueError, RecursionError):
                raise ReadinessError("ACTION_PAYLOAD_DIGEST_INVALID") from None
            release_out["contract_sha256"] = contract_digest
            release_out["previous_release_sha256"] = (
                None if index == 0 else canonical_digest(built_releases[index - 1])
            )
            built_releases.append(release_out)
        bundle = {
            "schema": _ACTION_COVERAGE_SCHEMA,
            "contract": contract,
            "releases": built_releases,
        }
        _validate_and_fold_chain(contract, built_releases, cutoff=None)
        return bundle
    except ReadinessError:
        raise
    except Exception:  # noqa: BLE001 - packer raises only ReadinessError
        raise ReadinessError("ACTION_COVERAGE_INVALID") from None


def pack_action_coverage(input_path: Path, output_path: Path) -> dict[str, Any]:
    raw, _ = _read_private_bytes_input(Path(input_path), "action_coverage_draft")
    draft = _parse_json_strict(
        raw, "ACTION_COVERAGE_DUPLICATE_KEY", "ACTION_COVERAGE_JSON_INVALID"
    )
    bundle = build_action_coverage_bundle(draft)
    text = json.dumps(bundle, indent=2, sort_keys=True, allow_nan=False) + "\n"
    _write_private_file(Path(output_path), text)
    return {
        "status": "PACKED",
        "output": str(_validate_private_output_path(Path(output_path))),
        "bundle_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "release_count": len(bundle["releases"]),
    }


def _private_review_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "status": report.get("assessment_status"),
        "review_id": report.get("review_id"),
        "blockers": report.get("blockers", []),
        "recheck_performed": report.get("recheck_performed"),
        "ranking_session": report.get("ranking_session"),
        "market_state": report.get("market_state"),
    }


_HEALTH_ALERT_SESSION = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEALTH_KNOWN_STATUSES = frozenset(
    {
        "BLOCKED",
        "VERIFIED_REVIEW",
        "OWNER_ATTESTED_REVIEW",
        "DATED_STATEMENT_ONLY_STALE",
    }
)
_HEALTH_SECTION_NAMES = ("HOLDINGS", "POSITIONS", "ORDERS", "TRADES", "GTTS")
_HEALTH_STATIC_BLOCKERS = frozenset(
    {
        # Snapshot structure, sections, holdings/orders/trades/GTT integrity.
        "ACCOUNT_ID_MISSING",
        "ACCOUNT_MISMATCH",
        "RETURNED_ACCOUNT_MISMATCH",
        "INVALID_HOLDING_ROW",
        "HOLDING_IDENTITY_CONFLICT",
        "DUPLICATE_OR_INVALID_ORDER_ID",
        "DUPLICATE_OR_INVALID_TRADE_ORDER_ID",
        "DUPLICATE_OR_INVALID_TRADE_ID",
        "TRADE_WITHOUT_ORDER",
        "INVALID_GTT_ID",
        "DUPLICATE_GTT_RULE_ID",
        "GTT_STATUS_UNAVAILABLE",
        "GTT_STATUS_UNKNOWN",
        "OPEN_ORDER",
        "CONTINGENT_CASH",
        "IDENTITY_UNVERIFIED",
        "MALFORMED_RESPONSE",
        "PROVIDER_UNAVAILABLE",
        "AUTH_FAILED",
        "IP_NOT_WHITELISTED",
        "IDENTITY_MISMATCH",
        "RECONCILIATION_MISMATCH",
        "SECTION_UNSUPPORTED",
        "GTT_RESULTS_TRUNCATED",
        # Delivery cash and owner-attested funds evidence.
        "FUNDS_SEMANTICS_UNVERIFIED",
        "RMS_FIELDS_INVALID",
        "RMS_FIELDS_MISSING",
        "WITHDRAWABLE_EVIDENCE_MISSING",
        "INVALID_FUNDS_WITHDRAWABLE",
        "INVALID_FUNDS_AVAILABLE",
        "INVALID_FUNDS_NET",
        "PAYOUT_FIELD_MISSING",
        "INVALID_PAYOUT_FIELD",
        "PAYOUT_EVIDENCE_CONFLICT",
        "PAYOUT_AMBIGUOUS",
        "FUNDS_COMPONENT_AMOUNT_BINDING_INVALID",
        "FUNDS_COMPONENT_INCLUSION_INVALID",
        "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE",
        "FUNDS_EVIDENCE_COMPONENT_MISMATCH_NET",
        "FUNDS_EVIDENCE_COMPONENT_MISMATCH_COLLATERAL",
        "FUNDS_EVIDENCE_PAYOUT_MISMATCH",
        "FUNDS_EVIDENCE_COMPONENT_MISMATCH",
        "FUNDS_EVIDENCE_DATE_MISSING",
        "FUNDS_EVIDENCE_DATE_INVALID",
        "FUNDS_EVIDENCE_REFERENCE_MISSING",
        "FUNDS_EVIDENCE_FUTURE",
        "FUNDS_EVIDENCE_STALE",
        "FUNDS_EVIDENCE_ACCOUNT_MISMATCH",
        "FUNDS_EVIDENCE_INVALID",
        "FUNDS_EVIDENCE_SOURCE_CONFLICT",
        "FUNDS_EVIDENCE_REQUIRED",
        "FUNDS_EVIDENCE_CHANGED",
        "FUNDS_SEMANTICS_INVALID",
        "FUNDS_COMPONENTS_INVALID",
        "FUNDS_PAYOUT_EVIDENCE_INVALID",
        "FUNDS_WITHDRAWABLE_EVIDENCE_INVALID",
        "FUNDS_CONTRACT_INVALID",
        "ACCOUNT_NOT_FOUND",
        "DUPLICATE_ACCOUNT_ID",
        "INVALID_ARGUMENT",
        "IO_ERROR",
        "MALFORMED_CREDENTIAL",
        "REGISTRY_CORRUPT",
        "REGISTRY_PERMISSIONS",
        "REGISTRY_TOO_LARGE",
        "UNSUPPORTED_SCHEMA",
        "CREDENTIALS_MISSING",
        "BROKER_UNSUPPORTED",
        "CREDENTIAL_PREFIX_INVALID",
        "FUNDS_OBSERVATION_TIME_MISSING",
        "FUNDS_OBSERVATION_TIME_INVALID",
        "FUNDS_OBSERVATION_IN_FUTURE",
        "ACCOUNT_FUNDS_STALE",
        "ACCOUNT_OBSERVATION_IN_FUTURE",
        "ACCOUNT_OBSERVATION_INVALID",
        "ACCOUNT_SNAPSHOT_STALE",
        "NEGATIVE_USABLE_CASH",
        "FUNDS_STATEMENT_CSV_INVALID",
        "FUNDS_STATEMENT_JSON_INVALID",
        "FUNDS_STATEMENT_KEYS_INVALID",
        "FUNDS_STATEMENT_DUPLICATE_KEY",
        "FUNDS_RMS_CAPTURE_DUPLICATE_KEY",
        "FUNDS_RMS_CAPTURE_JSON_INVALID",
        "FUNDS_RMS_CAPTURE_KEYS_INVALID",
        "FUNDS_RMS_CAPTURE_RESPONSE_INVALID",
        "FUNDS_RMS_CAPTURE_ACCOUNT_INVALID",
        "FUNDS_RMS_CAPTURE_CLIENT_INVALID",
        "FUNDS_RMS_CAPTURE_TIME_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_AMOUNT_UNIT_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_PAYOUT_STATUS_MISSING",
        "FUNDS_EVIDENCE_STATEMENT_PAYOUT_STATUS_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_PAYOUT_RESOLVED_MISSING",
        "FUNDS_EVIDENCE_STATEMENT_PAYOUT_RESOLVED_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_PAYOUT_REFERENCE_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_CLIENT_CODE_MISMATCH",
        "FUNDS_EVIDENCE_STATEMENT_IDENTITY_MISMATCH",
        "FUNDS_EVIDENCE_STATEMENT_RMS_RESPONSE_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_DATE_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_FUTURE",
        "FUNDS_EVIDENCE_STATEMENT_STALE",
        "FUNDS_EVIDENCE_STATEMENT_RMS_TIME_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_RMS_FUTURE",
        "FUNDS_EVIDENCE_STATEMENT_RMS_STALE",
        "FUNDS_EVIDENCE_STATEMENT_ACCOUNT_INVALID",
        "FUNDS_EVIDENCE_STATEMENT_ACCOUNT_MISMATCH",
        "FUNDS_EVIDENCE_STATEMENT_SOURCE_MISSING",
        "FUNDS_EVIDENCE_STATEMENT_RMS_CAPTURE_MISSING",
        "FUNDS_EVIDENCE_STATEMENT_REFERENCE_INVALID",
        "OWNER_ATTESTATION_ACCOUNT_MISMATCH",
        "OWNER_ATTESTATION_CASH_INVALID",
        "OWNER_ATTESTATION_GUARD_FAILED",
        "OWNER_ATTESTATION_PAYOUT_CHANGED",
        "OWNER_ATTESTATION_GTT_CONFIRMATION_INVALID",
        "OWNER_ATTESTATION_RESERVE_EXHAUSTS_CASH",
        "OWNER_ATTESTATION_CHANGED",
        "OWNER_ATTESTATION_INVALID",
        "OWNER_ATTESTATION_SOURCE_CONFLICT",
        "OWNER_ATTESTATION_UNSAFE",
        # Ledger reconciliation, pending orders, GTT and settlement.
        "LEDGER_BROKER_MISMATCH",
        "LEDGER_CASH_MISMATCH",
        "ISSUER_RECONCILIATION_REQUIRED",
        "UNRECORDED_ACTIVE_GTT",
        "TRADE_OWNERSHIP_CONFLICT",
        "UNRECONCILED_MANUAL_TRADES_PRESENT",
        "ORDER_REVISION_UNVERIFIED",
        "LEDGER_SETTLED_SHARES_EXCEED_BROKER",
        "GTT_MISSING_FROM_BROKER_LIST",
        "GTT_STATUS_UNVERIFIED",
        "GTT_COMMITMENT_MISMATCH",
        "GTT_OCO_COMMITMENT_UNRESOLVED",
        "GTT_TERMINAL_RESURRECTION",
        "GTT_SYNC_REQUIRED",
        "GTT_STATUS_TRANSITION_UNVERIFIED",
        "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED",
        "GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES",
        "PENDING_ORDER_SNAPSHOT_INVALID",
        "PENDING_ORDER_NOT_IN_BROKER_BOOK",
        "PENDING_ORDER_MISMATCH",
        "PENDING_ORDER_EVIDENCE_INVALID",
        "PENDING_ORDER_UNRECONCILED_FILLS",
        "PENDING_ORDER_STATUS_UNVERIFIED",
        "PENDING_ORDER_SYNC_REQUIRED",
        "AMBIGUOUS_PENDING_ORDER",
        "OPENING_LEDGER_MISSING",
        "ALLOCATION_PLAN_NOT_COMPUTED",
        "AMBIGUOUS_OPENING_HOLDINGS",
        "DEDICATED_ACTIVE_GTT_PRESENT",
        "DEDICATED_EXTERNAL_GTT_PRESENT",
        "DEDICATED_EXTERNAL_HOLDINGS_PRESENT",
        "EXTERNAL_GTT_BUY_CASH_UNRESOLVED",
        "GTT_EXCEEDS_EXTERNAL_HOLDING",
        "GTT_WITHOUT_EXTERNAL_HOLDING",
        "INVALID_GTT_QUANTITY",
        "SOURCE_RECEIPTS_MISSING",
        "STRATEGY_GTT_COMMITMENT_UNRESOLVED",
        "TRANSITION_SOURCE_ACCOUNT_SAME",
        "UNSETTLED_ONLY_POSITION",
        "UNSETTLED_OPENING_HOLDING",
        "SESSION_BEFORE_OPENING",
        # Market, calendar, reference history and action coverage.
        "CALENDAR_UNVERIFIED",
        "CALENDAR_SESSIONS_INVALID",
        "CALENDAR_SESSIONS_UNVERIFIED",
        "MARKET_STATE_UNVERIFIED",
        "MARKET_STATE_CONFLICT",
        "STALE_CONTEXT_NOT_LIVE",
        "LATEST_SCAN_MISSING",
        "LATEST_SCAN_INVALID",
        "SESSION_BOUNDARY_INVALID",
        "SESSION_BOUNDARY_CHANGED",
        "SESSION_BOUNDARY_MISSING",
        "NON_EXCHANGE_SESSION_DAY",
        "OPENING_TIME_MISSING",
        "PREOPEN_EXPIRED_AT_OPEN",
        "LATEST_COMPLETED_SESSION_UNKNOWN",
        "LATEST_COMPLETED_SESSION_MISMATCH",
        "QUOTE_PROVIDER_UNAVAILABLE",
        "RANKING_SOURCE_INVALID",
        "SCAN_RECEIPT_INVALID",
        "SHORTLIST_INVALID",
        "SECURITY_UNIVERSE_INCOMPLETE",
        "SECURITY_IDENTITY_INVALID",
        "SHORTLIST_OR_CAP_MISMATCH",
        "MISSING_CLOSE_MARK",
        "MISSING_SECURITY_METADATA",
        "INVALID_CLOSE_MARK",
        "REFERENCE_HISTORY_INSUFFICIENT",
        "REFERENCE_HISTORY_INVALID",
        "REFERENCE_HISTORY_RECOVERED_NOT_ADMITTED",
        "REFERENCE_HISTORY_RECOVERED_UNAVAILABLE",
        "REFERENCE_HISTORY_ADAPTER_UNAVAILABLE",
        "REFERENCE_PROFILE_MISMATCH",
        "REFERENCE_RECEIPT_MISSING",
        "REFERENCE_RETURNS_INVALID",
        "REFERENCE_CALENDAR_UNVERIFIED",
        "REGIME_METRICS_INVALID",
        "CONCENTRATION_EQUITY_INVALID",
        "RESERVATIONS_EXCEED_CASH",
        "INSUFFICIENT_CASH",
        "INSUFFICIENT_SETTLED_CASH",
        "INSUFFICIENT_UNRESERVED_CASH",
        "ISSUER_CONCENTRATION_LIMIT",
        "SECTOR_CONCENTRATION_LIMIT",
        "SELL_EXCEEDS_SETTLED_SHARES",
        "UNSUPPORTED_COST_SCENARIO",
        "ACTION_COVERAGE_MISSING",
        "ACTION_IDENTITY_UNVERIFIED",
        "ACTION_CHECK_DATE_INVALID",
        "ACTION_CHECK_FUTURE_DATED",
        "ACTION_CHECK_STALE",
        "ACTION_COVERAGE_UNVERIFIED",
        "KNOWN_CORPORATE_ACTION",
        "ACTION_UNSUPPORTED_TERMS",
        "ACTION_CONFLICTING_EVENTS",
        "ACTION_AMBIGUOUS_AMENDMENT",
        "ACTION_AMBIGUOUS_CANCELLATION",
        "ACTION_AMENDMENT_TYPE_CHANGE",
        "ACTION_ANNOUNCEMENT_AFTER_WATERMARK",
        "ACTION_BACKDATED_AMENDMENT",
        "ACTION_CONTRACT_EVENT_TYPES_INCOMPLETE",
        "ACTION_CONTRACT_FIELD_INVALID",
        "ACTION_CONTRACT_ISSUED_AFTER_CUTOFF",
        "ACTION_CONTRACT_KEYS_INVALID",
        "ACTION_CONTRACT_NOT_YET_VALID",
        "ACTION_CONTRACT_EXPIRED",
        "ACTION_CONTRACT_SCHEMA_INVALID",
        "ACTION_CONTRACT_SCOPE_INVALID",
        "ACTION_CONTRACT_SOURCE_KIND_INVALID",
        "ACTION_CONTROL_TOTAL_MISMATCH",
        "ACTION_CORRECTIONS_COVERAGE_UNVERIFIED",
        "ACTION_COVERAGE_BUNDLE_MISSING",
        "ACTION_COVERAGE_DUPLICATE_KEY",
        "ACTION_COVERAGE_INTERVAL_INCOMPLETE",
        "ACTION_COVERAGE_INVALID",
        "ACTION_COVERAGE_JSON_INVALID",
        "ACTION_COVERAGE_RELEASE_MISSING",
        "ACTION_COVERAGE_SCHEMA_INVALID",
        "ACTION_COVERAGE_STALE",
        "ACTION_DECLARED_ROW_COUNT_INVALID",
        "ACTION_DUPLICATE_EVENT",
        "ACTION_DUPLICATE_RECORD_ID",
        "ACTION_EFFECTIVE_INTERVAL_CHANGED",
        "ACTION_EFFECTIVE_INTERVAL_INVALID",
        "ACTION_EVENT_FIELD_INVALID",
        "ACTION_EVENT_KEYS_INVALID",
        "ACTION_EVENT_OUTSIDE_INTERVAL",
        "ACTION_FEED_COVERAGE_CONTRACT_UNAVAILABLE",
        "ACTION_IDENTITY_CHANGE_IN_AMENDMENT",
        "ACTION_INVALID_ISIN",
        "ACTION_LICENSE_EXPIRED",
        "ACTION_LICENSE_INVALID",
        "ACTION_LICENSE_INVALID_AT_RETRIEVAL",
        "ACTION_LICENSE_NOT_YET_VALID",
        "ACTION_PAGE_COUNT_INVALID",
        "ACTION_PAGE_DIGEST_INVALID",
        "ACTION_PAGE_KEYS_INVALID",
        "ACTION_PAGE_ORDER_INVALID",
        "ACTION_PAGE_ROW_COUNT_INVALID",
        "ACTION_PAYLOAD_DIGEST_INVALID",
        "ACTION_PRIOR_FLAGS_UNRESOLVED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
        "ACTION_PROVENANCE_INVALID",
        "ACTION_RECORD_KIND_INVALID",
        "ACTION_RELEASE_CHAIN_MISMATCH",
        "ACTION_RELEASE_CONTRACT_MISMATCH",
        "ACTION_RELEASE_DATE_INVALID",
        "ACTION_RELEASE_DELAYED",
        "ACTION_RELEASE_HASH_INVALID",
        "ACTION_RELEASE_KEYS_INVALID",
        "ACTION_RELEASE_KIND_INVALID",
        "ACTION_RELEASE_ORDER_INVALID",
        "ACTION_RELEASE_SEQUENCE_INVALID",
        "ACTION_RELEASE_SIZE_LIMIT",
        "ACTION_RELEASE_TIME_INVALID",
        "ACTION_RELEASE_TIME_ORDER_INVALID",
        "ACTION_REQUIRED_INPUT_INVALID",
        "ACTION_SECRET_MATERIAL_REJECTED",
        "ACTION_SECURITY_ARG_INVALID",
        "ACTION_SERIES_UNCOVERED",
        "ACTION_SOURCE_HASH_INVALID",
        "ACTION_SYMBOL_INVALID",
        "ACTION_TERMS_DIGEST_MISMATCH",
        "ACTION_TERMS_INVALID",
        "ACTION_UNKNOWN_SERIES",
        "ACTION_WATERMARK_GAP",
        "ACTION_WATERMARK_REGRESSION",
        "ACTION_ZERO_EVENT_SEMANTICS_UNVERIFIED",
        "ACTION_COVERAGE_VERIFIED",
        # Quote verification.
        "QUOTE_UNAVAILABLE",
        "QUOTE_TIMESTAMP_INVALID",
        "QUOTE_IDENTITY_MISMATCH",
        "QUOTE_TRADING_STATUS_BLOCKED",
        "QUOTE_CIRCUIT_OR_CROSSED",
        "QUOTE_LAST_OUTSIDE_CIRCUIT",
        "QUOTE_TIME_ROLLBACK",
        "QUOTE_BEFORE_OPEN",
        "QUOTE_STALE",
        "QUOTE_LAST_TRADE_STALE",
        "QUOTE_ABOVE_ORIGINAL_LIMIT",
        "QUOTE_PROVIDER_SYMBOL_INVALID",
        "QUOTE_PROVIDER_SYMBOL_UNAVAILABLE",
        "QUOTE_TRADING_STATUS_EXCHANGE_NOT_OPEN",
        "QUOTE_TRADING_STATUS_PROVIDER_UNAVAILABLE",
        "QUOTE_TRADING_STATUS_SUSPENDED",
        "QUOTE_TRADING_STATUS_UNVERIFIED",
        "QUOTE_TRADING_STATUS_UPSTOX_AVAILABILITY_EVIDENCE",
        # Review recheck and deterministic timing.
        "EVIDENCE_TIME_MISMATCH",
        "EVIDENCE_CHANGED_DURING_CALCULATION",
        "RECHECK_REQUIRED",
        "RECHECK_FAILED",
        "RECHECK_FAILED_OWNER_ATTESTATION_CHANGED",
        "RECHECK_OBSERVATION_INVALID",
        "RECHECK_CLOCK_ROLLBACK",
        "RECHECK_DAY_CHANGED",
    }
)
_HEALTH_COMPONENT_CODES = frozenset(
    {
        f"FUNDS_COMPONENT_INCLUSION_UNVERIFIED_{component.upper()}"
        for component in _ALL_COMPONENTS
    }
    | {
        f"FUNDS_COMPONENT_INCLUSION_UNEXPECTED_{component.upper()}"
        for component in _ALL_COMPONENTS
    }
    | {
        f"FUNDS_COMPONENT_AMOUNT_UNEXPECTED_{component.upper()}"
        for component in _ALL_COMPONENTS
    }
    | {
        f"FUNDS_COMPONENT_AMOUNT_UNVERIFIED_{component.upper()}"
        for component in _ALL_COMPONENTS
    }
    | {
        f"FUNDS_COMPONENT_AMOUNT_MISMATCH_{component.upper()}"
        for component in _ALL_COMPONENTS
    }
)
_HEALTH_RMS_FIELD_CODES = frozenset(
    {
        f"RMS_FIELD_{status}_{field.upper()}"
        for field in _RMS_FIELD_NAMES
        for status in ("MISSING", "NULL", "BLANK", "INVALID", "INVALID_STATE")
    }
    | {
        f"RMS_FIELD_{status}_{field.upper()}"
        for field in _RMS_FIELD_NAMES
        for status in ("NEGATIVE",)
    }
    | {
        f"FUNDS_EVIDENCE_STATEMENT_RMS_FIELD_{state}_{field.upper()}"
        for field in _RMS_FIELD_NAMES
        for state in ("MISSING", "NULL", "BLANK", "INVALID", "NEGATIVE")
    }
    | {
        f"FUNDS_EVIDENCE_STATEMENT_AMOUNT_{field.upper()}_{suffix}"
        for field in ("withdrawable", *_NON_RMS_COMPONENTS)
        for suffix in ("MISSING", "INVALID")
    }
    | {
        f"FUNDS_EVIDENCE_STATEMENT_DISPOSITION_{kind}_{component.upper()}"
        for component in _ALL_COMPONENTS
        for kind in ("MISSING", "ZERO", "AMOUNT_UNKNOWN")
    }
)
_HEALTH_SECTION_BLOCKERS = frozenset(
    f"{prefix}{name}"
    for name in _HEALTH_SECTION_NAMES
    for prefix in (
        "SECTION_STATUS_INVALID_",
        "PAGINATION_INCOMPLETE_",
        "EMPTY_SECTION_HAS_ROWS_",
    )
) | frozenset(
    f"SECTION_{status}_{name}"
    for name in _HEALTH_SECTION_NAMES
    for status in ("NULL", "FAILED", "TRUNCATED")
)
_HEALTH_PROVIDER_CODES = frozenset(
    f"FUNDS_PROVIDER_{status}"
    for status in (
        "CONFIRMED_EMPTY",
        "NULL",
        "FAILED",
        "TRUNCATED",
        "UNAVAILABLE",
        "ERROR",
        "TIMEOUT",
    )
)
_HEALTH_INVALID_FUNDS_CODES = frozenset(
    f"INVALID_FUNDS_{key.removesuffix('_paise').upper()}"
    for key in _FUNDS_COMPONENT_KEYS
)
_HEALTH_KNOWN_BLOCKER_VALUES = (
    _HEALTH_STATIC_BLOCKERS
    | _HEALTH_COMPONENT_CODES
    | _HEALTH_RMS_FIELD_CODES
    | _HEALTH_SECTION_BLOCKERS
    | _HEALTH_PROVIDER_CODES
    | _HEALTH_INVALID_FUNDS_CODES
)
_HEALTH_RECHECK_ERROR_CODES = frozenset(
    {
        "ACCOUNT_IDENTITY_MISMATCH",
        "BROKER_ACCOUNT_UNAVAILABLE",
        "BROKER_AUTH_FAILED",
        "DATA_ROOT_MISSING",
        "FRACTIONAL_PAISE_IN_BROKER_AMOUNT",
        "INVALID_BROKER_AMOUNT",
        "INVALID_BROKER_QUANTITY",
        "INVALID_DATE",
        "INVALID_SECURITY",
        "INVALID_TIMESTAMP",
        "PRIVATE_INPUT_INVALID",
        "PRIVATE_INPUT_MISSING",
        "REGISTERED_ACCOUNT_COUNT_INVALID",
        "UNSAFE_DATA_ROOT",
        "UNSAFE_PRIVATE_INPUT",
    }
)
_HEALTH_RECHECK_BLOCKERS = frozenset(
    f"RECHECK_FAILED_{code}"
    for code in (_HEALTH_KNOWN_BLOCKER_VALUES | _HEALTH_RECHECK_ERROR_CODES)
)
_HEALTH_KNOWN_BLOCKERS = _HEALTH_KNOWN_BLOCKER_VALUES | _HEALTH_RECHECK_BLOCKERS


def _health_alert_session(value: Any) -> str | None:
    if not isinstance(value, str) or not _HEALTH_ALERT_SESSION.fullmatch(value):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed.isoformat()


def review_health_alert(
    report: Mapping[str, Any], *, latest_completed_session: str | None = None
) -> str | None:
    """Return a privacy-safe alert line for BLOCKED or stale reviews.

    Only status codes, ISO session dates, blocker codes and counts are emitted;
    no cash, holdings, order IDs, symbols or private paths are ever included.
    """
    raw_status = report.get("assessment_status") or report.get("status")
    status = (
        raw_status
        if isinstance(raw_status, str) and raw_status in _HEALTH_KNOWN_STATUSES
        else "UNKNOWN"
    )
    ranking = _health_alert_session(report.get("ranking_session"))
    latest = _health_alert_session(latest_completed_session)
    stale = bool(ranking is not None and latest is not None and ranking < latest)
    if status != "BLOCKED" and not stale:
        return None
    raw_blockers = report.get("blockers")
    blocker_codes: list[str] = []
    if isinstance(raw_blockers, (list, tuple)):
        for item in raw_blockers:
            if isinstance(item, str) and item in _HEALTH_KNOWN_BLOCKERS:
                blocker_codes.append(item)
            else:
                blocker_codes.append("UNCLASSIFIED")
    counts = Counter(blocker_codes)
    top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:3]
    top_text = ",".join(f"{code}:{count}" for code, count in top) or "NONE"
    return (
        "ROTATION4_REVIEW_ALERT"
        f" status={status}"
        f" ranking_session={ranking or 'NONE'}"
        f" latest_completed_session={latest or 'NONE'}"
        f" stale_vs_completed={'true' if stale else 'false'}"
        f" top_blockers={top_text}"
        f" total_blockers={len(blocker_codes)}"
    )


def main(argv: Sequence[str] | None = None) -> int:  # noqa: C901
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
    pack = commands.add_parser("pack-rms-capture")
    pack.add_argument("--input", type=Path, required=True)
    pack.add_argument("--account-id", required=True)
    pack.add_argument("--retrieved-at", required=True)
    pack.add_argument("--client-code")
    pack.add_argument("--output", type=Path, required=True)
    opening = commands.add_parser("opening-proposal")
    opening.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    opening.add_argument("--opening-session")
    opening.add_argument("--assignments", type=Path)
    opening.add_argument("--all-holdings-external", action="store_true")
    opening.add_argument("--funds-evidence", type=Path)
    opening.add_argument("--funds-statement", type=Path)
    opening.add_argument("--rms-capture", type=Path)
    opening.add_argument("--owner-attestation", type=Path)
    opening.add_argument("--requested-at")
    opening.add_argument("--output", type=Path)
    opening.add_argument("--account-mode", default="SHARED")
    opening.add_argument("--transition-from-ledger", type=Path)
    external = commands.add_parser("reconcile-external-trade")
    external.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    external.add_argument("--ledger", type=Path)
    external.add_argument("--trade-id", required=True)
    external.add_argument("--source-receipt", required=True)
    external.add_argument("--isin")
    external.add_argument("--session")
    external.add_argument("--requested-at")
    initialize = commands.add_parser("initialize-ledger")
    initialize.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    initialize.add_argument("--ledger", type=Path)
    initialize.add_argument("--proposal", type=Path, required=True)
    initialize.add_argument("--proposal-digest", required=True)
    initialize.add_argument("--confirmed-by", required=True)
    initialize.add_argument("--reference", required=True)
    initialize.add_argument("--confirmed-at")
    initialize.add_argument("--confirm", action="store_true")
    review_command = commands.add_parser("review")
    review_command.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    review_command.add_argument("--ledger", type=Path)
    review_command.add_argument("--account-id")
    review_command.add_argument("--requested-at")
    review_command.add_argument("--cost-bps", type=int, default=25)
    review_command.add_argument("--funds-evidence", type=Path)
    review_command.add_argument("--funds-statement", type=Path)
    review_command.add_argument("--rms-capture", type=Path)
    review_command.add_argument("--owner-attestation", type=Path)
    review_command.add_argument("--output", type=Path)
    review_command.add_argument("--record", action="store_true")
    review_command.add_argument("--action-coverage", type=Path, default=None)
    review_command.add_argument("--admit-recovered-reference", action="store_true")
    pack_ca = commands.add_parser("pack-action-coverage")
    pack_ca.add_argument("--input", type=Path, required=True)
    pack_ca.add_argument("--output", type=Path, required=True)
    verify_ca = commands.add_parser("verify-action-coverage")
    verify_ca.add_argument("--input", type=Path, required=True)
    verify_ca.add_argument("--requested-at", default=None)
    verify_ca.add_argument("--security", action="append", default=[])
    verify_ca.add_argument("--window-from", default=None)
    sync_gtts = commands.add_parser("sync-external-gtts")
    sync_gtts.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    sync_gtts.add_argument("--ledger", type=Path)
    sync_gtts.add_argument("--source-receipt", required=True)
    sync_gtts.add_argument("--rule-id", action="append", dest="rule_ids", default=None)
    sync_gtts.add_argument("--requested-at")
    sync_orders = commands.add_parser("reconcile-order-status")
    sync_orders.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    sync_orders.add_argument("--ledger", type=Path)
    sync_orders.add_argument("--source-receipt", required=True)
    sync_orders.add_argument(
        "--order-id", action="append", dest="order_ids", default=None
    )
    sync_orders.add_argument("--requested-at")
    strategy_trade = commands.add_parser("reconcile-strategy-trade")
    strategy_trade.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    strategy_trade.add_argument("--ledger", type=Path)
    strategy_trade.add_argument("--trade-id", required=True)
    strategy_trade.add_argument("--order-id", required=True)
    strategy_trade.add_argument("--symbol", required=True)
    strategy_trade.add_argument("--side", required=True)
    strategy_trade.add_argument("--quantity", type=int, required=True)
    strategy_trade.add_argument("--price-paise", type=int, required=True)
    strategy_trade.add_argument("--exchange", default="NSE")
    strategy_trade.add_argument("--allocation", required=True)
    strategy_trade.add_argument("--isin", required=True)
    strategy_trade.add_argument("--net-cash-paise", type=int, required=True)
    strategy_trade.add_argument("--source-receipt", required=True)
    strategy_trade.add_argument("--session", default=None)
    strategy_trade.add_argument("--requested-at")
    settlement_command = commands.add_parser("reconcile-settlement")
    settlement_command.add_argument(
        "--data-root", type=Path, default=Path.home() / "SwingTradingAIAssistantData"
    )
    settlement_command.add_argument("--ledger", type=Path)
    settlement_modes = settlement_command.add_mutually_exclusive_group(required=True)
    settlement_modes.add_argument("--settlement-evidence", type=Path)
    settlement_modes.add_argument("--from-snapshot", action="store_true")
    settlement_command.add_argument("--symbol", default=None)
    settlement_command.add_argument("--requested-at")
    args = parser.parse_args(argv)
    try:
        if args.command == "pack-rms-capture":
            target = pack_rms_capture(
                args.input,
                account_id=args.account_id,
                retrieved_at=args.retrieved_at,
                client_code=args.client_code,
                output_path=args.output,
            )
            print(json.dumps({"status": "PACKED", "output": str(target)}))
            return 0
        if args.command == "pack-action-coverage":
            result = pack_action_coverage(args.input, args.output)
            print(
                json.dumps(
                    {
                        "status": result["status"],
                        "output": result["output"],
                        "bundle_sha256": result["bundle_sha256"],
                    },
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "verify-action-coverage":
            doc, file_sha = _load_action_coverage_file(args.input)
            cutoff = (
                _iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else datetime.now(UTC)
            )
            security_list: list[Security] = []
            seen_symbols: set[str] = set()
            for raw_security in args.security:
                if type(raw_security) is not str:
                    raise ReadinessError("ACTION_SECURITY_ARG_INVALID")
                parts = raw_security.split(":")
                if len(parts) != 3 or any(
                    not part or part != part.strip() for part in parts
                ):
                    raise ReadinessError("ACTION_SECURITY_ARG_INVALID")
                symbol, isin, series = parts
                if symbol in seen_symbols:
                    raise ReadinessError("ACTION_SECURITY_ARG_INVALID")
                seen_symbols.add(symbol)
                security_list.append(
                    Security(
                        symbol=symbol,
                        isin=isin,
                        industry="SYNTHETIC",
                        series=series,
                    )
                )
            security_map = {sec.symbol: sec for sec in security_list}
            summary = verify_action_coverage(
                doc,
                securities=security_map,
                required_symbols=sorted(security_map),
                request_time=cutoff,
                coverage_from=args.window_from,
                source_bundle_sha256=file_sha,
            )
            if summary["chain_status"] == "VERIFIED" and not summary["blockers"]:
                print(
                    json.dumps(
                        {
                            "status": "VERIFIED",
                            "chain_status": summary["chain_status"],
                            "all_required_absence": summary["all_required_absence"],
                            "releases_applied": summary["releases_applied"],
                            "release_count_total": summary["release_count_total"],
                            "excluded_after_cutoff": summary["excluded_after_cutoff"],
                            "bundle_sha256": summary["bundle_sha256"],
                            "contract_digest": summary["contract_digest"],
                            "counts": summary["counts"],
                        },
                        sort_keys=True,
                    )
                )
                return 0
            print(
                json.dumps(
                    {
                        "status": "BLOCKED",
                        "error": summary["blockers"][0]
                        if summary["blockers"]
                        else "ACTION_COVERAGE_UNVERIFIED",
                        "blockers": summary["blockers"],
                        "chain_status": summary["chain_status"],
                        "all_required_absence": summary["all_required_absence"],
                        "counts": summary["counts"],
                    },
                    sort_keys=True,
                )
            )
            return 2
        if args.command == "reconcile-external-trade":
            ledger_path = (
                args.ledger
                if args.ledger is not None
                else Path(args.data_root) / "rotation4-readiness" / "ledger.json"
            )
            result = reconcile_and_save_external_trade(
                args.data_root,
                ledger_path=ledger_path,
                trade_id=args.trade_id,
                source_receipt=args.source_receipt,
                isin=args.isin,
                session=args.session,
                request_time=_iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None,
            )
            print(json.dumps({"status": result["status"]}))
            return 0
        if args.command == "sync-external-gtts":
            ledger_path = (
                args.ledger
                if args.ledger is not None
                else Path(args.data_root) / "rotation4-readiness" / "ledger.json"
            )
            result = reconcile_and_save_gtt_sync(
                args.data_root,
                ledger_path=ledger_path,
                source_receipt=args.source_receipt,
                rule_ids=args.rule_ids,
                request_time=_iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None,
            )
            print(json.dumps({"status": result["status"]}))
            return 0
        if args.command == "reconcile-order-status":
            ledger_path = (
                args.ledger
                if args.ledger is not None
                else Path(args.data_root) / "rotation4-readiness" / "ledger.json"
            )
            result = reconcile_and_save_order_statuses(
                args.data_root,
                ledger_path=ledger_path,
                source_receipt=args.source_receipt,
                order_ids=args.order_ids,
                request_time=_iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None,
            )
            print(json.dumps({"status": result["status"]}))
            return 0
        if args.command == "reconcile-strategy-trade":
            ledger_path = (
                args.ledger
                if args.ledger is not None
                else Path(args.data_root) / "rotation4-readiness" / "ledger.json"
            )
            trade = {
                "trade_id": args.trade_id,
                "order_id": args.order_id,
                "symbol": args.symbol,
                "side": args.side,
                "quantity": args.quantity,
                "price_paise": args.price_paise,
                "exchange": args.exchange,
            }
            result = reconcile_and_save_strategy_trade(
                args.data_root,
                ledger_path=ledger_path,
                trade=trade,
                allocation=args.allocation,
                isin=args.isin,
                net_cash_paise=args.net_cash_paise,
                source_receipt=args.source_receipt,
                session=args.session,
                request_time=_iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None,
            )
            print(json.dumps({"status": result["status"]}))
            return 0
        if args.command == "reconcile-settlement":
            if args.symbol is not None and not args.from_snapshot:
                raise ReadinessError("SETTLEMENT_OPTIONS_CONFLICT")
            ledger_path = (
                args.ledger
                if args.ledger is not None
                else Path(args.data_root) / "rotation4-readiness" / "ledger.json"
            )
            requested = (
                _iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None
            )
            if args.settlement_evidence is not None:
                result = apply_and_save_settlement_evidence(
                    ledger_path,
                    evidence_path=args.settlement_evidence,
                    request_time=requested,
                )
            else:
                result = reconcile_and_save_snapshot_settlement(
                    args.data_root,
                    ledger_path=ledger_path,
                    symbol=args.symbol,
                    request_time=requested,
                )
            print(json.dumps({"status": result["status"]}))
            return 0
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
            output_dir = _ensure_private_output_directory(args.output)
            json_path = output_dir / "rotation4_synthetic_review.json"
            text_path = output_dir / "rotation4_synthetic_review.txt"
            _write_private_file(
                json_path,
                json.dumps(review, indent=2, sort_keys=True, allow_nan=False) + "\n",
            )
            _write_private_file(text_path, render_report_text(review))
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
        if args.command == "opening-proposal":
            if args.owner_attestation is not None and (
                args.funds_evidence is not None
                or args.funds_statement is not None
                or args.rms_capture is not None
            ):
                raise ReadinessError("OWNER_ATTESTATION_SOURCE_CONFLICT")
            proposal = run_opening_proposal(
                args.data_root,
                opening_session=args.opening_session,
                assignments_path=args.assignments,
                all_holdings_external=args.all_holdings_external,
                funds_evidence_path=args.funds_evidence,
                funds_statement_path=args.funds_statement,
                rms_capture_path=args.rms_capture,
                output_path=args.output,
                now=_iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None,
                account_mode=args.account_mode,
                transition_from_ledger_path=args.transition_from_ledger,
                owner_attestation_path=args.owner_attestation,
            )
            print(
                json.dumps(
                    {
                        "status": proposal["status"],
                        "proposal_digest": proposal["proposal_digest"],
                        "opening_session": proposal["opening_session"],
                        "blockers": proposal["blockers"],
                        "output": str(args.output) if args.output else None,
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "initialize-ledger":
            if not args.confirm:
                raise ReadinessError("OWNER_CONFIRMATION_REQUIRED")
            ledger_path = (
                args.ledger
                if args.ledger is not None
                else Path(args.data_root) / "rotation4-readiness" / "ledger.json"
            )
            result = initialize_private_ledger(
                proposal_path=args.proposal,
                proposal_digest=args.proposal_digest,
                confirmed_by=args.confirmed_by,
                reference=args.reference,
                ledger_path=ledger_path,
                confirmed_at=_iso_parse(args.confirmed_at, "confirmed_at")
                if args.confirmed_at
                else None,
            )
            print(
                json.dumps(
                    {
                        key: value
                        for key, value in result.items()
                        if key != "account_id"
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "review":
            if args.owner_attestation is not None and (
                args.funds_evidence is not None
                or args.funds_statement is not None
                or args.rms_capture is not None
                or args.action_coverage is not None
            ):
                raise ReadinessError("OWNER_ATTESTATION_SOURCE_CONFLICT")
            requested = (
                _iso_parse(args.requested_at, "requested_at")
                if args.requested_at
                else None
            )
            result = run_private_review(
                args.data_root,
                ledger_path=args.ledger,
                expected_account_id=args.account_id,
                cost_bps=args.cost_bps,
                now=requested if args.requested_at else None,
                funds_evidence_path=args.funds_evidence,
                funds_statement_path=args.funds_statement,
                rms_capture_path=args.rms_capture,
                record=args.record,
                action_coverage_path=args.action_coverage,
                admit_recovered_reference=args.admit_recovered_reference,
                owner_attestation_path=args.owner_attestation,
            )
            report = result["report"]
            if args.output is not None:
                output_dir = _ensure_private_output_directory(args.output)
            else:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                output_dir = _ensure_private_output_directory(
                    _private_output_root() / "rotation4-readiness" / f"review-{stamp}"
                )
            json_path = output_dir / "rotation4_review.json"
            text_path = output_dir / "rotation4_review.txt"
            json_text = (
                json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
            )
            text_text = render_report_text(report)
            _write_private_file(json_path, json_text)
            _write_private_file(text_path, text_text)
            summary = {
                **_private_review_summary(report),
                "ledger_loaded": result["ledger_loaded"],
                "record_status": result.get("record_status"),
                "json": str(json_path),
                "text": str(text_path),
                "json_sha256": hashlib.sha256(json_text.encode("utf-8")).hexdigest(),
                "text_sha256": hashlib.sha256(text_text.encode("utf-8")).hexdigest(),
            }
            latest_raw = result.get("latest_completed_session")
            alert = review_health_alert(
                report,
                latest_completed_session=(
                    latest_raw if isinstance(latest_raw, str) else None
                ),
            )
            if alert is not None:
                print(alert, file=sys.stderr)
            print(json.dumps(summary, indent=2, sort_keys=True))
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
            _write_private_file(args.output, encoded)
        else:
            print(encoded, end="")
        return 0
    except ReadinessError as exc:
        print(json.dumps({"status": "BLOCKED", "error": exc.code}))
        return 2
    except PortfolioError as exc:
        print(json.dumps({"status": "BLOCKED", "error": exc.code}))
        return 2
    except Exception:  # noqa: BLE001 - CLI boundary must not print private details
        print(json.dumps({"status": "BLOCKED", "error": "INTERNAL_ERROR"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
