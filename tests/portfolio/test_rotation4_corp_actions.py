from __future__ import annotations

import contextlib
import copy
import hashlib
import inspect
import json
import math
import os
import subprocess
import sys
import types
from dataclasses import fields as dataclass_fields
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OPENING_DAY = date(2026, 12, 18)
OPENING = OPENING_DAY.isoformat()
TOTAL_CASH = 100_000_000  # ₹10,00,000 in paise
ALLOCATION_CASH = 25_000_000
OBSERVED_AT = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
REQUEST_TIME = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
REQUEST_DATE = "2026-12-18"
SUNDAY_REQUEST_TIME = datetime(2026, 12, 20, 11, 0, tzinfo=IST)
SUNDAY_DATE = "2026-12-20"

COVERAGE_SCHEMA = "rotation4-action-coverage@v1"
DRAFT_SCHEMA = "rotation4-action-coverage-draft@v1"
CONTRACT_SCHEMA = "rotation4-action-source-contract@v1"
REPORT_SCHEMA = "rotation4-action-coverage-report@v1"

EVENT_TYPES = (
    "BONUS",
    "DELISTING",
    "DEMERGER",
    "DIVIDEND",
    "MERGER",
    "RIGHTS",
    "SPLIT",
    "SUSPENSION",
    "SYMBOL_CHANGE",
)
SOURCE_KINDS = ("NSE_CLEARING_COMPLETE_REPORT", "NSE_CM_ORDERED_ACTION_FEED")
OUTCOMES = (
    "CONFLICT",
    "FAILED_LOOKUP",
    "KNOWN_ACTION",
    "NO_MATCHING_EVENT",
    "RECONCILED_EVENT",
    "UNSUPPORTED_IDENTITY",
    "VERIFIED_ABSENCE",
)
SECRET_MARKERS = (
    "password",
    "api_key",
    "apikey",
    "authorization:",
    "bearer ",
    "client_secret",
    "token=",
)

EXPECTED_CONTRACT_KEYS = frozenset(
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
EXPECTED_LICENSE_KEYS = frozenset(
    {
        "license_id",
        "license_ref",
        "terms_sha256",
        "valid_from",
        "valid_through",
        "local_personal_use_permitted",
    }
)
EXPECTED_RELEASE_KEYS = frozenset(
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
EXPECTED_DRAFT_RELEASE_KEYS = EXPECTED_RELEASE_KEYS - {
    "previous_release_sha256",
    "contract_sha256",
    "payload_sha256",
}
EXPECTED_PAGE_KEYS = frozenset({"page_index", "row_count", "events", "page_sha256"})
EXPECTED_DRAFT_PAGE_KEYS = frozenset({"page_index", "row_count", "events"})
EXPECTED_EVENT_KEYS = frozenset(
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
EXPECTED_SUMMARY_KEYS = frozenset(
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
EXPECTED_PER_SYMBOL_REPORT_KEYS = frozenset(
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
EXPECTED_CHECK_DICT_KEYS = frozenset(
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

UNSET = object()
DELETE = object()

FULL_MATRIX = [
    None,
    True,
    False,
    0,
    -1,
    1.5,
    float("nan"),
    float("inf"),
    "",
    " ",
    "x",
    [],
    ["x"],
    {},
    {"a": 1},
]


# ---------------------------------------------------------------------------
# Synthetic securities and ledger/review fixture helpers
# ---------------------------------------------------------------------------


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid test ISIN")


SYMBOLS = [
    "RELIANCE",
    "TCS",
    "INFY",
    "HDFCBANK",
    "ICICIBANK",
    "SBIN",
    "ITC",
    "LT",
    "BHARTIARTL",
    "AXISBANK",
    "HINDUNILVR",
    "KOTAKBANK",
]
INDUSTRIES = [
    "Energy",
    "IT",
    "IT",
    "Bank",
    "Bank",
    "Financial",
    "FMCG",
    "Infra",
    "Telecom",
    "Auto",
    "FMCG",
    "Power",
]
SECURITIES = {
    symbol: readiness.Security(
        symbol=symbol,
        isin=_valid_isin(index + 1),
        industry=INDUSTRIES[index],
    )
    for index, symbol in enumerate(SYMBOLS)
}
RANKING = tuple(SYMBOLS)
SHORTLIST = tuple(
    readiness.rotation.choose(
        list(RANKING), {s: v.industry for s, v in SECURITIES.items()}
    )
)
HOLDING = SYMBOLS[0]
SHORT2 = SYMBOLS[1]
OFF_LIST = SYMBOLS[10]
EXTERNAL = SYMBOLS[11]
UNRELATED_SYMBOL = "UNRELATED"
UNRELATED_SECURITY = readiness.Security(
    symbol=UNRELATED_SYMBOL,
    isin=_valid_isin(99),
    industry="Synthetic",
)
ALL_SECURITIES = {**SECURITIES, UNRELATED_SYMBOL: UNRELATED_SECURITY}


def _funds(**overrides):
    base = {
        "provider_status": "OK",
        "available_paise": TOTAL_CASH,
        "net_paise": TOTAL_CASH,
        "utilised_payout_paise": 0,
        "payout_status": "NONE",
        "semantics": {
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
        "withdrawable_paise": TOTAL_CASH,
        "observed_at": "2026-12-18T15:45:00+05:30",
        "statement_reference": "statement-1",
    }
    base.update(overrides)
    return readiness.FundsSnapshot(**base)


def _empty(status="CONFIRMED_EMPTY"):
    return readiness.SectionRead(status=status)


def _holdings_rows(extra_rows=()):
    rows = [
        {
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "settled_shares": 20,
            "unsettled_shares": 0,
        },
        {
            "symbol": OFF_LIST,
            "isin": SECURITIES[OFF_LIST].isin,
            "settled_shares": 5,
            "unsettled_shares": 0,
        },
        {
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "settled_shares": 7,
            "unsettled_shares": 0,
        },
        *extra_rows,
    ]
    return rows


def _snapshot(**overrides):
    observed = OBSERVED_AT
    kwargs = {
        "account_id": "synthetic-account",
        "observed_at": observed,
        "funds": _funds(observed_at=observed.isoformat()),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(_holdings_rows())),
        "positions": _empty(),
        "orders": _empty(),
        "trades": _empty(),
        "gtts": _empty(),
    }
    kwargs.update(overrides)
    if "funds" not in overrides and "observed_at" in overrides:
        kwargs["funds"] = _funds(observed_at=kwargs["observed_at"].isoformat())
    return readiness.BrokerSnapshot(**kwargs)


def _default_assignments():
    return [
        {
            "lot_id": "open-1",
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "allocation": "0",
            "shares": 20,
        },
        {
            "lot_id": "open-2",
            "symbol": OFF_LIST,
            "isin": SECURITIES[OFF_LIST].isin,
            "allocation": "0",
            "shares": 5,
        },
    ]


def _default_external():
    return [
        {
            "lot_id": "ext-1",
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "shares": 7,
            "source_receipt": "manual-statement-1",
        }
    ]


def _proposal():
    return readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=_snapshot(),
        strategy_assignments=_default_assignments(),
        external_holdings=_default_external(),
        source_receipts=["statement-receipt-1"],
    )


def _secure_tmp(tmp_path):
    os.chmod(tmp_path, 0o700)
    return tmp_path


def _ledger(tmp_path):
    os.chmod(tmp_path, 0o700)
    proposal = _proposal()
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    path = tmp_path / "ledger.json"
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            reference="confirmation-1",
        ),
        path=path,
    )
    return ledger, path


def _action_checks(symbols=None, **overrides):
    return {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage=overrides.get("coverage", "VERIFIED"),
            checked_through=overrides.get("checked_through", OPENING),
            events=tuple(overrides.get("events", ())),
            warnings=tuple(overrides.get("warnings", ())),
            revision=overrides.get("revision"),
            cancelled_revision=overrides.get("cancelled_revision"),
            unsupported_terms=tuple(overrides.get("unsupported_terms", ())),
        )
        for symbol in (symbols or SYMBOLS)
    }


def _warning_action_checks(symbols=None):
    return _action_checks(
        symbols,
        coverage="WARNINGS_ONLY",
        warnings=("POSITIVE_ONLY",),
    )


def _returns(elevated=True):
    values = [0.01 if i % 2 else -0.009 for i in range(232)]
    values.extend((0.06 if i % 2 else -0.06) for i in range(20))
    if not elevated:
        values = [0.01] * 252
    return tuple(values)


def _scan(
    *,
    session=OPENING,
    breadth=60.0,
    median=0.0,
    returns=None,
    returns_stress=None,
    action_checks=None,
    shortlist=None,
    liquidity=10_000_000_000,
    closes=None,
):
    chosen = tuple(shortlist or SHORTLIST)
    close_map = closes or {
        symbol: (index + 1) * 10_000 for index, symbol in enumerate(SYMBOLS)
    }
    standard_returns = tuple(returns if returns is not None else _returns())
    stress_returns = (
        tuple(returns_stress) if returns_stress is not None else standard_returns
    )
    sessions_standard = readiness._reference_sessions(session, len(standard_returns))
    sessions_stress = readiness._reference_sessions(session, len(stress_returns))
    return readiness.SessionScan(
        session=session,
        receipt="receipt-" + session,
        ranking=RANKING,
        shortlist=chosen,
        securities=SECURITIES,
        closes_paise=close_map,
        breadth_pct=breadth,
        median_pct=median,
        reference_history={
            "25": readiness.ReferenceHistory(
                extra_bps=0,
                sessions=sessions_standard,
                returns=standard_returns,
                account_receipt="synthetic-reference-receipt-25",
            ),
            "50": readiness.ReferenceHistory(
                extra_bps=25,
                sessions=sessions_stress,
                returns=stress_returns,
                account_receipt="synthetic-reference-receipt-50",
            ),
        },
        liquidity_reference_paise=dict.fromkeys(SYMBOLS, liquidity),
        action_checks=action_checks if action_checks is not None else _action_checks(),
        calendar_verified=True,
    )


def _evidence(
    *,
    request_time=REQUEST_TIME,
    state="AFTER_CLOSE",
    scan=None,
    scans=None,
    quotes=None,
    calendar_verified=True,
    current_open=None,
    current_close=None,
    quote_error=None,
    exchange_sessions=None,
    latest_completed_session=OPENING,
    evidence_blockers=(),
    evidence_warnings=(),
):
    scan = scan or _scan()
    chosen_scans = scans if scans is not None else {OPENING: scan}
    if exchange_sessions is None:
        sessions = set(chosen_scans)
        for scan_obj in chosen_scans.values():
            for history in scan_obj.reference_history.values():
                sessions.update(history.sessions)
        if (
            state in {"OPEN", "PREOPEN"}
            and current_open is not None
            and current_open.utcoffset() is not None
        ):
            sessions.add(current_open.astimezone(IST).date().isoformat())
        exchange_sessions = tuple(sorted(sessions)) or (OPENING,)
    return readiness.MarketEvidence(
        request_time=request_time,
        market_state=state,
        calendar_verified=calendar_verified,
        latest_completed_session=latest_completed_session,
        current_session_open=current_open,
        current_session_close=current_close,
        scans=chosen_scans,
        quotes=quotes if quotes is not None else {},
        quote_provider_error=quote_error,
        exchange_sessions=exchange_sessions,
        evidence_blockers=tuple(evidence_blockers),
        evidence_warnings=tuple(evidence_warnings),
    )


def _run_review(ledger, snapshot, evidence, **kwargs):
    kwargs.setdefault("recheck", lambda: (snapshot, evidence))
    return readiness.run_review(ledger, snapshot, evidence, **kwargs)


def _holdings_rows_for_ledger(ledger):
    by_symbol = {}
    for lot in ledger["strategy_lots"]:
        entry = by_symbol.setdefault(
            lot["symbol"],
            {
                "symbol": lot["symbol"],
                "isin": lot["isin"],
                "settled_shares": 0,
                "unsettled_shares": 0,
            },
        )
        unsettled = int(lot.get("unsettled_shares", 0))
        entry["settled_shares"] += int(lot["shares"]) - unsettled
        entry["unsettled_shares"] += unsettled
    for lot in ledger["external_holdings"]:
        entry = by_symbol.setdefault(
            lot["symbol"],
            {
                "symbol": lot["symbol"],
                "isin": lot["isin"],
                "settled_shares": 0,
                "unsettled_shares": 0,
            },
        )
        entry["settled_shares"] += int(lot["shares"])
    return [by_symbol[symbol] for symbol in sorted(by_symbol)]


def _funds_for_ledger(ledger, observed_at):
    totals = readiness.allocation_totals(ledger)
    settled = totals["settled_cash_paise"]
    return _funds(
        available_paise=settled,
        net_paise=settled,
        withdrawable_paise=settled,
        unsettled_credit_paise=totals["unsettled_cash_paise"],
        observed_at=observed_at,
    )


def _snapshot_for_ledger(
    ledger,
    *,
    observed_at=OBSERVED_AT,
    holdings_rows=None,
    funds=None,
    orders=None,
    trades=None,
    gtts=None,
    **overrides,
):
    rows = (
        _holdings_rows_for_ledger(ledger)
        if holdings_rows is None
        else list(holdings_rows)
    )
    kwargs = {
        "account_id": ledger["account_id"],
        "observed_at": observed_at,
        "funds": funds
        if funds is not None
        else _funds_for_ledger(ledger, observed_at.isoformat()),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(rows)),
        "positions": _empty(),
        "orders": orders if orders is not None else _empty(),
        "trades": trades if trades is not None else _empty(),
        "gtts": gtts if gtts is not None else _empty(),
    }
    kwargs.update(overrides)
    return readiness.BrokerSnapshot(**kwargs)


def _review_for(ledger, snapshot, **kwargs):
    kwargs.setdefault("request_time", REQUEST_TIME)
    return _run_review(ledger, snapshot, _evidence(), **kwargs)


# ---------------------------------------------------------------------------
# Independent corporate-action oracle and builders
# ---------------------------------------------------------------------------


def _sha(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def _mutate(obj, path, value):
    target = copy.deepcopy(obj)
    cursor = target
    for part in path[:-1]:
        cursor = cursor[part]
    if value is DELETE:
        del cursor[path[-1]]
    else:
        cursor[path[-1]] = copy.deepcopy(value)
    return target


def _contract(**overrides):
    license_doc = {
        "license_id": "synthetic-license-1",
        "license_ref": "synthetic-license-ref-1",
        "terms_sha256": _sha({"license": "synthetic-terms"}),
        "valid_from": "2026-01-01",
        "valid_through": "2027-01-01",
        "local_personal_use_permitted": True,
    }
    if "license" in overrides:
        license_doc = overrides.pop("license")
    doc = {
        "schema": CONTRACT_SCHEMA,
        "contract_id": "synthetic-contract-1",
        "provider": "SYNTHETIC_EXCHANGE",
        "source_kind": "NSE_CLEARING_COMPLETE_REPORT",
        "product_code": "SYNTH_CLEARING_ALL_ACTIONS",
        "contract_version": "v1",
        "publisher": "SYNTHETIC_PUBLISHER",
        "authentication_method": "EXCHANGE_SIGNED_MANIFEST",
        "provenance_note": "synthetic provenance declaration",
        "issued_at": "2026-12-18T09:00:00+05:30",
        "valid_from": "2026-12-01",
        "valid_through": "2026-12-31",
        "exchange": "NSE",
        "segment": "EQUITIES",
        "covered_series": ["EQ"],
        "covered_instruments": "ALL_LISTED_NSE_ISINS_IN_COVERED_SERIES",
        "member_exposure_limited": False,
        "event_types_covered": list(EVENT_TYPES),
        "release_chain_model": "GENESIS_SNAPSHOT_THEN_HASH_LINKED_DELTAS",
        "record_model": "EVENT_SOURCED_NEW_AMENDMENT_CANCELLATION",
        "effective_date_basis": "EX_DATE_INCLUSIVE",
        "identity_binding": "ISIN_AND_SYMBOL_AND_SERIES",
        "pagination_model": "CONTIGUOUS_1_BASED_PAGES_AND_CONTROL_TOTAL",
        "zero_event_semantics": "AUTHORITATIVE_COMPLETE_EMPTY_INTERVAL",
        "empty_release_certifies_absence": True,
        "amendments_covered": True,
        "cancellations_covered": True,
        "cancellation_policy": "EXPLICIT_CANCELLATION_OF_ACTIVE_EVENT",
        "ambiguous_cancellation_fails_closed": True,
        "watermark_semantics": "ALL_PUBLICATIONS_THROUGH_WATERMARK_INCLUDED",
        "watermark_max_age_seconds": 3600,
        "max_publication_lag_seconds": 3600,
        "terms_support_policy": "PER_EVENT_UNSUPPORTED_TERMS_LIST_COMPLETE",
        "license": license_doc,
    }
    doc.update(overrides)
    return doc


def _event(
    *,
    record_id="rec-1",
    record_kind="NEW",
    event_id="evt-1",
    symbol=HOLDING,
    isin=UNSET,
    series="EQ",
    action_type="DIVIDEND",
    ex_date="2026-12-18",
    announced_at="2026-12-18T08:00:00+05:30",
    terms=UNSET,
    terms_sha256=UNSET,
    unsupported_terms=UNSET,
    terms_complete=True,
):
    if terms is UNSET:
        terms = {"dividend_per_share": "5.00"}
    if isin is UNSET:
        isin = SECURITIES[symbol].isin
    if terms_sha256 is UNSET:
        terms_sha256 = _sha(terms)
    if unsupported_terms is UNSET:
        unsupported_terms = []
    return {
        "record_id": record_id,
        "record_kind": record_kind,
        "event_id": event_id,
        "isin": isin,
        "symbol": symbol,
        "series": series,
        "action_type": action_type,
        "ex_date": ex_date,
        "announced_at": announced_at,
        "terms": terms,
        "terms_sha256": terms_sha256,
        "unsupported_terms": unsupported_terms,
        "terms_complete": terms_complete,
    }


def _page(events, *, page_index=1, row_count=UNSET):
    return {
        "page_index": page_index,
        "row_count": len(events) if row_count is UNSET else row_count,
        "events": list(events),
    }


def _draft_release(
    *,
    release_seq=1,
    release_kind=UNSET,
    since_watermark=UNSET,
    watermark=UNSET,
    issued_at=UNSET,
    published_at=UNSET,
    retrieved_at=UNSET,
    effective_from="2026-12-01",
    effective_through="2026-12-31",
    pages=None,
    page_count=UNSET,
    declared_row_count=UNSET,
    control_total=UNSET,
    source_artifact_sha256="b" * 64,
    provenance_receipt="synthetic-provenance-receipt-1",
):
    if release_seq == 1:
        default_times = {
            "watermark": "2026-12-18T15:30:00+05:30",
            "issued_at": "2026-12-18T15:31:00+05:30",
            "published_at": "2026-12-18T15:32:00+05:30",
            "retrieved_at": "2026-12-18T15:33:00+05:30",
        }
    else:
        default_times = {
            "watermark": "2026-12-18T15:45:00+05:30",
            "issued_at": "2026-12-18T15:46:00+05:30",
            "published_at": "2026-12-18T15:47:00+05:30",
            "retrieved_at": "2026-12-18T15:48:00+05:30",
        }
    page_list = [_page([])] if pages is None else pages
    total = 0
    if isinstance(page_list, list):
        total = sum(
            page.get("row_count", 0)
            for page in page_list
            if isinstance(page, dict) and type(page.get("row_count")) is int
        )
    return {
        "release_seq": release_seq,
        "release_kind": ("SNAPSHOT" if release_seq == 1 else "DELTA")
        if release_kind is UNSET
        else release_kind,
        "since_watermark": (
            (None if release_seq == 1 else "2026-12-18T15:30:00+05:30")
            if since_watermark is UNSET
            else since_watermark
        ),
        "watermark": default_times["watermark"] if watermark is UNSET else watermark,
        "issued_at": default_times["issued_at"] if issued_at is UNSET else issued_at,
        "published_at": (
            default_times["published_at"] if published_at is UNSET else published_at
        ),
        "retrieved_at": (
            default_times["retrieved_at"] if retrieved_at is UNSET else retrieved_at
        ),
        "effective_from": effective_from,
        "effective_through": effective_through,
        "page_count": len(page_list)
        if page_count is UNSET and isinstance(page_list, list)
        else (0 if page_count is UNSET else page_count),
        "pages": page_list,
        "declared_row_count": total
        if declared_row_count is UNSET
        else declared_row_count,
        "control_total": total if control_total is UNSET else control_total,
        "source_artifact_sha256": source_artifact_sha256,
        "provenance_receipt": provenance_receipt,
    }


def _draft(*, contract=None, releases=None):
    return {
        "schema": DRAFT_SCHEMA,
        "contract": _contract() if contract is None else contract,
        "releases": [_draft_release(release_seq=1)] if releases is None else releases,
    }


def _zero_event_draft():
    return _draft()


def _draft_with_event(event=None, *, contract=None, **release_kwargs):
    ev = _event() if event is None else event
    return _draft(
        contract=contract,
        releases=[
            _draft_release(
                release_seq=1,
                pages=[_page([ev])],
                **release_kwargs,
            )
        ],
    )


def _pack_for_verifier(draft):  # noqa: C901
    contract = draft["contract"]
    try:
        contract_digest = _sha(contract)
    except (TypeError, ValueError):
        contract_digest = "0" * 64
    releases = draft.get("releases")
    if not isinstance(releases, list):
        return {
            "schema": COVERAGE_SCHEMA,
            "contract": contract,
            "releases": releases,
        }
    built = []
    for index, draft_release in enumerate(releases):
        if not isinstance(draft_release, dict):
            built.append(draft_release)
            continue
        rel = dict(draft_release)
        pages_in = rel.get("pages")
        pages_out = []
        if isinstance(pages_in, list):
            for page in pages_in:
                if not isinstance(page, dict):
                    pages_out.append(page)
                    continue
                page_out = dict(page)
                if (
                    "page_index" in page_out
                    and "row_count" in page_out
                    and "events" in page_out
                ):
                    with contextlib.suppress(TypeError, ValueError):
                        page_out["page_sha256"] = _sha(
                            {
                                "page_index": page_out["page_index"],
                                "row_count": page_out["row_count"],
                                "events": page_out["events"],
                            }
                        )
                pages_out.append(page_out)
        rel["pages"] = pages_out
        try:
            rel["payload_sha256"] = _sha(pages_out)
        except (TypeError, ValueError):
            rel["payload_sha256"] = "e" * 64
        rel["contract_sha256"] = contract_digest
        if "previous_release_sha256" not in rel:
            if index == 0:
                rel["previous_release_sha256"] = None
            else:
                try:
                    rel["previous_release_sha256"] = _sha(built[index - 1])
                except (TypeError, ValueError):
                    rel["previous_release_sha256"] = "d" * 64
        built.append(rel)
    return {"schema": COVERAGE_SCHEMA, "contract": contract, "releases": built}


def _verify(
    bundle,
    *,
    securities=UNSET,
    required_symbols=(HOLDING, SHORT2),
    request_time=REQUEST_TIME,
    coverage_from=None,
    prior_checks=None,
    source_bundle_sha256=None,
):
    return readiness.verify_action_coverage(
        bundle,
        securities=SECURITIES if securities is UNSET else securities,
        required_symbols=required_symbols,
        request_time=request_time,
        coverage_from=coverage_from,
        prior_checks=prior_checks,
        source_bundle_sha256=source_bundle_sha256,
    )


def _assert_summary_invariants(summary):
    assert isinstance(summary, dict)
    assert set(summary) == set(readiness._ACTION_SUMMARY_KEYS)
    assert len(readiness._ACTION_SUMMARY_KEYS) == 26
    assert len(readiness._ACTION_PER_SYMBOL_REPORT_KEYS) == 16
    assert len(readiness._ACTION_CHECK_DICT_KEYS) == 9
    assert set(summary["counts"]) == set(readiness._ACTION_COVERAGE_OUTCOMES)
    assert sum(summary["counts"].values()) == len(summary["per_symbol"])
    assert summary["chain_status"] in {"VERIFIED", "BLOCKED"}
    assert len(summary["errors"]) == len(set(summary["errors"]))
    assert summary["blockers"] == sorted(set(summary["blockers"]))
    assert (summary["chain_status"] == "BLOCKED") == bool(summary["errors"])
    if summary["errors"]:
        assert "ACTION_COVERAGE_UNVERIFIED" in summary["errors"]
    assert (summary["blockers"] == []) == (
        summary["chain_status"] == "VERIFIED" and summary["all_required_absence"]
    )
    assert set(summary["errors"]) <= set(summary["blockers"])
    assert isinstance(summary["all_required_absence"], bool)
    assert list(summary["per_symbol"]) == sorted(summary["per_symbol"])
    outcomes = set(readiness._ACTION_COVERAGE_OUTCOMES)
    for sym, row in summary["per_symbol"].items():
        assert set(row) == set(readiness._ACTION_PER_SYMBOL_REPORT_KEYS)
        assert row["symbol"] == sym
        assert row["coverage_outcome"] in outcomes
        assert isinstance(row["verified_absence"], bool)
        for key in (
            "active_event_ids",
            "cancelled_event_ids",
            "prior_warnings",
            "prior_observations",
            "warnings",
            "unsupported_terms",
        ):
            assert isinstance(row[key], list)
        assert row["active_event_ids"] == sorted(row["active_event_ids"])
        assert row["cancelled_event_ids"] == sorted(row["cancelled_event_ids"])
        assert isinstance(row["active_events"], list)
        assert isinstance(row["cancelled_events"], list)
        assert isinstance(row["revision_history"], list)
        assert row["verified_absence"] == (
            row["coverage_outcome"] in {"VERIFIED_ABSENCE", "RECONCILED_EVENT"}
        )
        if row["action_check"] is None:
            assert row["verified_absence"] is False
            assert row["coverage_outcome"] in {
                "CONFLICT",
                "FAILED_LOOKUP",
                "NO_MATCHING_EVENT",
                "UNSUPPORTED_IDENTITY",
            }
        else:
            assert set(row["action_check"]) == set(readiness._ACTION_CHECK_DICT_KEYS)
            check = row["action_check"]
            assert check["symbol"] == sym
            assert check["coverage"] == "VERIFIED"
            assert isinstance(check["events"], list)
            assert isinstance(check["warnings"], list)
            assert isinstance(check["unsupported_terms"], list)
            assert row["verified_absence"] == (check["events"] == [])
    for outcome in outcomes:
        expected = sum(
            1
            for row in summary["per_symbol"].values()
            if row["coverage_outcome"] == outcome
        )
        assert summary["counts"][outcome] == expected
    json.dumps(summary, allow_nan=False)


def _assert_structural_error(summary, code):
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == sorted({code, "ACTION_COVERAGE_UNVERIFIED"})
    assert code in summary["blockers"]
    assert summary["releases_applied"] == 0
    assert summary["last_applied_release_seq"] is None
    assert summary["last_watermark"] is None
    assert summary["last_release_sha256"] is None
    assert summary["effective_from"] is None
    assert summary["effective_through"] is None
    assert summary["all_required_absence"] is False


def _assert_chain_error(summary, codes, *, applied, bundle):
    expected = sorted(set(codes) | {"ACTION_COVERAGE_UNVERIFIED"})
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == expected
    assert summary["blockers"] == expected
    assert summary["releases_applied"] == applied
    assert summary["last_applied_release_seq"] == applied
    last = bundle["releases"][applied - 1]
    assert summary["last_watermark"] == last["watermark"]
    assert summary["last_release_sha256"] == _sha(last)
    assert summary["effective_from"] == last["effective_from"]
    assert summary["effective_through"] == last["effective_through"]
    assert summary["all_required_absence"] is False


def _assert_verified_absence(summary, symbols, *, checked_through=REQUEST_DATE):
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    for sym in symbols:
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "VERIFIED_ABSENCE"
        assert row["coverage_outcome_detail"] is None
        assert row["verified_absence"] is True
        assert row["action_check"] is not None
        assert row["action_check"]["coverage"] == "VERIFIED"
        assert row["action_check"]["checked_through"] == checked_through
        assert row["action_check"]["events"] == []
        assert row["action_check"]["revision"] is None
        assert row["action_check"]["cancelled_revision"] is None
        assert row["action_check"]["unsupported_terms"] == []


def _write_private(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = data.encode("utf-8") if isinstance(data, str) else data
    path.write_bytes(raw)
    os.chmod(path, mode)
    return path


def _bundle_bytes(bundle):
    return (
        json.dumps(bundle, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    ).encode("utf-8")


def _write_bundle(path, bundle, mode=0o600):
    return _write_private(path, _bundle_bytes(bundle), mode=mode)


def _assert_readiness_error(code):
    return pytest.raises(readiness.ReadinessError, match=f"^{code}(?::|$)")


def _expect_error_code(callable_obj, *args, **kwargs):
    with pytest.raises(readiness.ReadinessError) as excinfo:
        callable_obj(*args, **kwargs)
    return excinfo.value.code


# ---------------------------------------------------------------------------
# 1. Constants, key sets, signatures and primitives (acceptance 1)
# ---------------------------------------------------------------------------


def test_action_coverage_schema_and_enum_constants_exact():
    assert readiness._ACTION_COVERAGE_SCHEMA == COVERAGE_SCHEMA
    assert readiness._ACTION_COVERAGE_DRAFT_SCHEMA == DRAFT_SCHEMA
    assert readiness._ACTION_CONTRACT_SCHEMA == CONTRACT_SCHEMA
    assert readiness._ACTION_COVERAGE_REPORT_SCHEMA == REPORT_SCHEMA
    event_types = readiness._ACTION_COVERAGE_EVENT_TYPES
    source_kinds = readiness._ACTION_COVERAGE_SOURCE_KINDS
    outcomes = readiness._ACTION_COVERAGE_OUTCOMES
    markers = readiness._ACTION_SECRET_MARKERS
    assert event_types == frozenset(EVENT_TYPES)
    assert len(event_types) == 9
    assert source_kinds == frozenset(SOURCE_KINDS)
    assert len(source_kinds) == 2
    assert outcomes == OUTCOMES
    assert len(outcomes) == 7
    assert markers == SECRET_MARKERS


@pytest.mark.parametrize(
    ("attr", "expected", "cardinality"),
    [
        ("_ACTION_CONTRACT_KEYS", EXPECTED_CONTRACT_KEYS, 34),
        ("_ACTION_LICENSE_KEYS", EXPECTED_LICENSE_KEYS, 6),
        ("_ACTION_RELEASE_KEYS", EXPECTED_RELEASE_KEYS, 18),
        ("_ACTION_DRAFT_RELEASE_KEYS", EXPECTED_DRAFT_RELEASE_KEYS, 15),
        ("_ACTION_PAGE_KEYS", EXPECTED_PAGE_KEYS, 4),
        ("_ACTION_DRAFT_PAGE_KEYS", EXPECTED_DRAFT_PAGE_KEYS, 3),
        ("_ACTION_EVENT_KEYS", EXPECTED_EVENT_KEYS, 13),
        ("_ACTION_SUMMARY_KEYS", EXPECTED_SUMMARY_KEYS, 26),
        ("_ACTION_PER_SYMBOL_REPORT_KEYS", EXPECTED_PER_SYMBOL_REPORT_KEYS, 16),
        ("_ACTION_CHECK_DICT_KEYS", EXPECTED_CHECK_DICT_KEYS, 9),
    ],
)
def test_action_key_sets_exact(attr, expected, cardinality):
    actual = getattr(readiness, attr)
    assert isinstance(actual, (set, frozenset))
    assert actual == expected
    assert len(actual) == cardinality


def test_action_draft_key_set_relations():
    release_keys = readiness._ACTION_RELEASE_KEYS
    page_keys = readiness._ACTION_PAGE_KEYS
    draft_release_keys = readiness._ACTION_DRAFT_RELEASE_KEYS
    draft_page_keys = readiness._ACTION_DRAFT_PAGE_KEYS
    assert draft_release_keys == release_keys - {
        "previous_release_sha256",
        "contract_sha256",
        "payload_sha256",
    }
    assert draft_page_keys == page_keys - {"page_sha256"}
    assert len(readiness._ACTION_SUMMARY_KEYS) == 26
    assert len(readiness._ACTION_PER_SYMBOL_REPORT_KEYS) == 16
    assert len(readiness._ACTION_CHECK_DICT_KEYS) == 9


def test_public_function_signatures_and_market_evidence_field():
    sig = inspect.signature(readiness.verify_action_coverage)
    params = list(sig.parameters.values())
    assert [p.name for p in params] == [
        "bundle",
        "securities",
        "required_symbols",
        "request_time",
        "coverage_from",
        "prior_checks",
        "source_bundle_sha256",
    ]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in params[1:])
    assert params[1].default is inspect.Parameter.empty
    assert params[2].default is inspect.Parameter.empty
    assert params[3].default is inspect.Parameter.empty
    assert params[4].default is None
    assert params[5].default is None
    assert params[6].default is None

    apply_sig = inspect.signature(readiness.apply_action_coverage)
    apply_params = list(apply_sig.parameters.values())
    assert [p.name for p in apply_params] == [
        "evidence",
        "bundle",
        "required_symbols",
        "ledger_symbols",
        "source_bundle_sha256",
    ]
    assert apply_params[2].kind is inspect.Parameter.KEYWORD_ONLY
    assert apply_params[2].default == ()
    assert apply_params[3].default == ()
    assert apply_params[4].default is None

    run_sig = inspect.signature(readiness.run_review)
    assert run_sig.parameters["action_coverage"].default is None
    assert run_sig.parameters["action_coverage"].kind is inspect.Parameter.KEYWORD_ONLY
    private_sig = inspect.signature(readiness.run_private_review)
    assert private_sig.parameters["action_coverage_path"].default is None
    assert (
        private_sig.parameters["action_coverage_path"].kind
        is inspect.Parameter.KEYWORD_ONLY
    )
    assert [
        p.name
        for p in inspect.signature(
            readiness.build_action_coverage_bundle
        ).parameters.values()
    ] == ["draft"]
    assert [
        p.name
        for p in inspect.signature(readiness.pack_action_coverage).parameters.values()
    ] == [
        "input_path",
        "output_path",
    ]
    assert [
        p.name
        for p in inspect.signature(
            readiness.load_action_coverage_evidence
        ).parameters.values()
    ] == ["path"]
    assert [
        p.name
        for p in inspect.signature(
            readiness._load_action_coverage_file
        ).parameters.values()
    ] == ["path"]
    assert [
        p.name
        for p in inspect.signature(
            readiness._validate_action_source_contract
        ).parameters.values()
    ] == ["contract"]
    assert [
        p.name
        for p in inspect.signature(
            readiness._coverage_required_symbols
        ).parameters.values()
    ] == [
        "ledger",
        "snapshot",
        "reconcile",
    ]

    field_list = dataclass_fields(readiness.MarketEvidence)
    assert field_list[-1].name == "action_coverage"
    assert field_list[-1].default is None
    assert [f.name for f in dataclass_fields(readiness.ActionCheck)] == [
        "symbol",
        "isin",
        "coverage",
        "checked_through",
        "events",
        "warnings",
        "revision",
        "cancelled_revision",
        "unsupported_terms",
    ]
    evidence = _evidence()
    assert "action_coverage" not in evidence._state_payload()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0" * 64, True),
        ("abcdef0123456789" * 4, True),
        ("A" * 64, False),
        ("a" * 63, False),
        ("a" * 65, False),
        ("g" * 64, False),
        (" " + "a" * 63, False),
        ("", False),
        (None, False),
        (1, False),
        (["a" * 64], False),
    ],
)
def test_is_hex64(value, expected):
    assert readiness._is_hex64(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, True),
        (1, True),
        (-1, True),
        (True, False),
        (False, False),
        (1.0, False),
        ("1", False),
        (None, False),
        ([], False),
    ],
)
def test_strict_int(value, expected):
    assert readiness._strict_int(value) is expected


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-18T15:30:00+05:30",
        "2026-12-18T10:00:00+00:00",
        "2026-12-18T15:30:00.123456+05:30",
    ],
)
def test_action_iso_accepts_aware_strings(value):
    parsed = readiness._action_iso(value, "ACTION_X")
    assert isinstance(parsed, datetime)
    assert parsed.utcoffset() is not None
    assert parsed == datetime.fromisoformat(value)


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-18 15:30:00+05:30",
        "2026-12-18T15:30:00",
        "2026-12-18",
        "",
        "x",
        None,
        1,
        datetime(2026, 12, 18, 15, 30, tzinfo=IST),
    ],
)
def test_action_iso_rejects_non_aware_or_non_string(value):
    assert _expect_error_code(readiness._action_iso, value, "ACTION_X") == "ACTION_X"


@pytest.mark.parametrize(
    "value",
    ["2026-12-18", "2026-01-01", "2026-12-31"],
)
def test_action_date_accepts_exact_iso_date(value):
    assert readiness._action_date(value, "ACTION_X") == date.fromisoformat(value)


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-18T00:00:00",
        "2026-1-1",
        "2026-13-01",
        " 2026-12-18",
        "x",
        "",
        None,
        20261218,
        date(2026, 12, 18),
    ],
)
def test_action_date_rejects_invalid(value):
    assert _expect_error_code(readiness._action_date, value, "ACTION_X") == "ACTION_X"


def test_canon_wraps_digest_and_converts_non_json_failures():
    payload = {"b": [1, 2], "a": "x"}
    assert readiness._canon(payload) == _sha(payload)
    circular = []
    circular.append(circular)
    for bad in (float("nan"), float("inf"), -float("inf"), circular):
        assert (
            _expect_error_code(readiness._canon, bad) == "ACTION_RELEASE_HASH_INVALID"
        )


def test_market_evidence_action_coverage_is_excluded_from_digests():
    base = _evidence()
    assert base.action_coverage is None
    with_summary = replace(base, action_coverage={"chain_status": "VERIFIED"})
    assert with_summary.digest() == base.digest()
    assert with_summary.state_digest() == base.state_digest()
    assert "action_coverage" not in with_summary._state_payload()


# ---------------------------------------------------------------------------
# 2. Contract validation (exact codes across validator, packer and verifier)
# ---------------------------------------------------------------------------


def _assert_contract_error_everywhere(contract, code):
    before = copy.deepcopy(contract) if isinstance(contract, dict) else contract
    assert (
        _expect_error_code(readiness._validate_action_source_contract, contract) == code
    )
    if isinstance(contract, dict):
        assert contract == before
    draft = {
        "schema": DRAFT_SCHEMA,
        "contract": contract,
        "releases": [_draft_release(release_seq=1)],
    }
    draft_before = copy.deepcopy(draft)
    assert _expect_error_code(readiness.build_action_coverage_bundle, draft) == code
    assert draft == draft_before
    summary = _verify(_pack_for_verifier(draft), required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, code)
    return summary


def test_valid_contract_returns_canonical_digest_without_mutation():
    contract = _contract()
    before = copy.deepcopy(contract)
    digest = readiness._validate_action_source_contract(contract)
    assert digest == _sha(contract)
    assert digest == readiness.canonical_digest(contract)
    assert contract == before
    other_kind = _contract(source_kind="NSE_CM_ORDERED_ACTION_FEED")
    assert readiness._validate_action_source_contract(other_kind) == _sha(other_kind)


@pytest.mark.parametrize("contract", [None, [], ["x"], "x", 1, 1.5, True, False])
def test_non_mapping_contract_is_schema_invalid(contract):
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_SCHEMA_INVALID")


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("contract_id",), DELETE),
        (("schema",), DELETE),
        (("unknown_key",), "x"),
        (("license",), []),
        (("license",), None),
        (("license",), "x"),
        (("license", "license_id"), DELETE),
        (("license", "extra"), "x"),
    ],
)
def test_contract_key_set_errors(path, value):
    contract = _mutate(_contract(), path, value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_KEYS_INVALID")


@pytest.mark.parametrize("value", [None, "rotation4-action-source-contract@v2", "", 1])
def test_contract_schema_errors(value):
    contract = _mutate(_contract(), ("schema",), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_SCHEMA_INVALID")


@pytest.mark.parametrize(
    "value",
    [
        None,
        "PUBLIC_PRESS_CSV",
        "NSE_BOUNDED_ACTION_RESPONSE",
        "nse-prospective-veto-only@v1",
        "NSE_CLEARING_COMPLETE_REPORT ",
        "",
        1,
    ],
)
def test_contract_source_kind_errors(value):
    contract = _mutate(_contract(), ("source_kind",), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_SOURCE_KIND_INVALID")


SCOPE_ERRORS = [
    ("authentication_method", "NONE"),
    ("authentication_method", ""),
    ("authentication_method", None),
    ("exchange", "BSE"),
    ("exchange", None),
    ("segment", "CASH"),
    ("segment", None),
    ("covered_instruments", "SOME_LISTED"),
    ("member_exposure_limited", True),
    ("member_exposure_limited", 0),
    ("member_exposure_limited", "False"),
    ("release_chain_model", "GENESIS_ONLY"),
    ("record_model", "REPLACE_STATE"),
    ("effective_date_basis", "EX_DATE"),
    ("identity_binding", "ISIN_ONLY"),
    ("pagination_model", "OFFSET_PAGINATION"),
    ("cancellation_policy", "DELETE_RECORD"),
    ("ambiguous_cancellation_fails_closed", False),
    ("ambiguous_cancellation_fails_closed", 1),
    ("ambiguous_cancellation_fails_closed", None),
    ("watermark_semantics", "LATEST_ONLY"),
    ("terms_support_policy", "IGNORE_UNSUPPORTED"),
]


@pytest.mark.parametrize(("field", "value"), SCOPE_ERRORS)
def test_contract_scope_guarantee_errors(field, value):
    contract = _mutate(_contract(), (field,), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_SCOPE_INVALID")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("zero_event_semantics", "NO_EVENTS_SEEN"),
        ("zero_event_semantics", None),
        ("empty_release_certifies_absence", False),
        ("empty_release_certifies_absence", 1),
        ("empty_release_certifies_absence", "true"),
    ],
)
def test_contract_zero_event_semantics_errors(field, value):
    contract = _mutate(_contract(), (field,), value)
    _assert_contract_error_everywhere(
        contract, "ACTION_ZERO_EVENT_SEMANTICS_UNVERIFIED"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("amendments_covered", False),
        ("amendments_covered", 1),
        ("amendments_covered", None),
        ("cancellations_covered", False),
        ("cancellations_covered", 0),
        ("cancellations_covered", "yes"),
    ],
)
def test_contract_corrections_coverage_errors(field, value):
    contract = _mutate(_contract(), (field,), value)
    _assert_contract_error_everywhere(
        contract, "ACTION_CORRECTIONS_COVERAGE_UNVERIFIED"
    )


@pytest.mark.parametrize(
    "value",
    [
        list(EVENT_TYPES[:-1]),
        list(EVENT_TYPES) + ["ODD_LOT"],
        list(EVENT_TYPES[:-1]) + [EVENT_TYPES[0]],
        "DIVIDEND",
        None,
        list(EVENT_TYPES) + [123],
        [*EVENT_TYPES[:-1], 1],
    ],
)
def test_contract_event_types_errors(value):
    contract = _mutate(_contract(), ("event_types_covered",), value)
    _assert_contract_error_everywhere(
        contract, "ACTION_CONTRACT_EVENT_TYPES_INCOMPLETE"
    )


def test_contract_event_types_order_independent():
    contract = _contract(event_types_covered=list(reversed(EVENT_TYPES)))
    assert readiness._validate_action_source_contract(contract) == _sha(contract)


CONTRACT_TOKEN_BOUNDS = {
    "contract_id": 128,
    "provider": 128,
    "product_code": 128,
    "contract_version": 128,
    "publisher": 128,
    "provenance_note": 512,
}
CONTRACT_TOKEN_ERRORS = [
    (field, value)
    for field in CONTRACT_TOKEN_BOUNDS
    for value in ("", " ", "\t", " x", "x ", None, 1, 1.5, [], {})
]


@pytest.mark.parametrize(("field", "value"), CONTRACT_TOKEN_ERRORS)
def test_contract_token_field_errors(field, value):
    contract = _mutate(_contract(), (field,), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_FIELD_INVALID")


@pytest.mark.parametrize(("field", "max_len"), sorted(CONTRACT_TOKEN_BOUNDS.items()))
def test_contract_token_length_boundaries(field, max_len):
    ok = _mutate(_contract(), (field,), "x" * max_len)
    assert readiness._validate_action_source_contract(ok) == _sha(ok)
    bad = _mutate(_contract(), (field,), "x" * (max_len + 1))
    _assert_contract_error_everywhere(bad, "ACTION_CONTRACT_FIELD_INVALID")


@pytest.mark.parametrize(
    "value",
    [
        "not-a-time",
        "2026-12-18T09:00:00",
        "2026-12-18 09:00:00+05:30",
        None,
        1,
        "",
    ],
)
def test_contract_issued_at_errors(value):
    contract = _mutate(_contract(), ("issued_at",), value)
    _assert_contract_error_everywhere(contract, "ACTION_RELEASE_TIME_INVALID")


@pytest.mark.parametrize(
    "value",
    [
        "2026-13-01",
        "2026-1-1",
        "2026-12-18T00:00:00+05:30",
        None,
        1,
        "",
    ],
)
@pytest.mark.parametrize("field", ["valid_from", "valid_through"])
def test_contract_validity_date_errors(field, value):
    contract = _mutate(_contract(), (field,), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_FIELD_INVALID")


def test_contract_validity_order_errors():
    not_after = _contract(valid_from="2026-12-31", valid_through="2026-12-01")
    _assert_contract_error_everywhere(not_after, "ACTION_CONTRACT_FIELD_INVALID")
    equal_dates = _contract(valid_from="2026-12-18", valid_through="2026-12-18")
    assert readiness._validate_action_source_contract(equal_dates) == _sha(equal_dates)
    reversed_dates = _contract(valid_from="2026-12-19", valid_through="2026-12-18")
    _assert_contract_error_everywhere(reversed_dates, "ACTION_CONTRACT_FIELD_INVALID")


@pytest.mark.parametrize(
    "value",
    [
        "EQ",
        [],
        ["eq"],
        [" EQ"],
        ["EQ "],
        ["ABCDEFGHIJK"],
        [1],
        ["EQ", "EQ"],
        ["SERIES" + str(index) for index in range(21)],
        {"EQ": True},
        None,
    ],
)
def test_contract_covered_series_errors(value):
    contract = _mutate(_contract(), ("covered_series",), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_FIELD_INVALID")


def test_contract_covered_series_boundaries():
    contract = _contract(covered_series=["EQ", "BE"])
    assert readiness._validate_action_source_contract(contract) == _sha(contract)
    max_series = [f"S{index:02d}" for index in range(20)]
    contract = _contract(covered_series=max_series)
    assert readiness._validate_action_source_contract(contract) == _sha(contract)


@pytest.mark.parametrize("value", [0, 86_401, -1, True, False, 1.0, "60", None, [], {}])
def test_contract_watermark_max_age_errors(value):
    contract = _mutate(_contract(), ("watermark_max_age_seconds",), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_FIELD_INVALID")


@pytest.mark.parametrize("value", [1, 86_400])
def test_contract_watermark_max_age_boundaries(value):
    contract = _mutate(_contract(), ("watermark_max_age_seconds",), value)
    assert readiness._validate_action_source_contract(contract) == _sha(contract)


@pytest.mark.parametrize("value", [-1, 86_401, True, False, 1.0, "0", None, [], {}])
def test_contract_max_publication_lag_errors(value):
    contract = _mutate(_contract(), ("max_publication_lag_seconds",), value)
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_FIELD_INVALID")


@pytest.mark.parametrize("value", [0, 86_400])
def test_contract_max_publication_lag_boundaries(value):
    contract = _mutate(_contract(), ("max_publication_lag_seconds",), value)
    assert readiness._validate_action_source_contract(contract) == _sha(contract)


LICENSE_ERRORS = [
    ("license_id", ""),
    ("license_id", " "),
    ("license_id", " x"),
    ("license_id", None),
    ("license_id", "x" * 129),
    ("license_ref", ""),
    ("license_ref", "x "),
    ("license_ref", 1),
    ("license_ref", "x" * 129),
    ("terms_sha256", "A" * 64),
    ("terms_sha256", "a" * 63),
    ("terms_sha256", "z" * 64),
    ("terms_sha256", None),
    ("terms_sha256", 1),
    ("valid_from", "2026-13-01"),
    ("valid_from", "2026-1-1"),
    ("valid_from", None),
    ("valid_through", "2026-12-18T00:00:00+05:30"),
    ("valid_through", "x"),
    ("local_personal_use_permitted", False),
    ("local_personal_use_permitted", 0),
    ("local_personal_use_permitted", 1),
    ("local_personal_use_permitted", "true"),
    ("local_personal_use_permitted", None),
]


@pytest.mark.parametrize(("field", "value"), LICENSE_ERRORS)
def test_contract_license_field_errors(field, value):
    license_doc = _mutate(_contract()["license"], (field,), value)
    contract = _contract(license=license_doc)
    _assert_contract_error_everywhere(contract, "ACTION_LICENSE_INVALID")


def test_contract_license_validity_order_error():
    license_doc = _contract()["license"]
    license_doc["valid_from"] = "2026-12-31"
    license_doc["valid_through"] = "2026-12-01"
    contract = _contract(license=license_doc)
    _assert_contract_error_everywhere(contract, "ACTION_LICENSE_INVALID")


def test_contract_license_validity_boundaries_accepted():
    license_doc = _contract()["license"]
    license_doc["valid_from"] = "2026-12-18"
    license_doc["valid_through"] = "2026-12-18"
    contract = _contract(license=license_doc)
    assert readiness._validate_action_source_contract(contract) == _sha(contract)


def test_contract_error_precedence_is_deterministic():
    contract = _mutate(
        _mutate(_contract(), ("contract_id",), DELETE), ("source_kind",), "bad"
    )
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_KEYS_INVALID")
    contract = _mutate(
        _mutate(_contract(), ("source_kind",), "bad"), ("exchange",), "BSE"
    )
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_SOURCE_KIND_INVALID")
    contract = _mutate(
        _mutate(_contract(), ("exchange",), "BSE"), ("member_exposure_limited",), True
    )
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_SCOPE_INVALID")
    contract = _mutate(
        _mutate(_contract(), ("zero_event_semantics",), "bad"),
        ("amendments_covered",),
        False,
    )
    _assert_contract_error_everywhere(
        contract, "ACTION_ZERO_EVENT_SEMANTICS_UNVERIFIED"
    )
    contract = _mutate(
        _mutate(_contract(), ("amendments_covered",), False),
        ("event_types_covered",),
        [],
    )
    _assert_contract_error_everywhere(
        contract, "ACTION_CORRECTIONS_COVERAGE_UNVERIFIED"
    )
    contract = _mutate(
        _mutate(_contract(), ("event_types_covered",), []), ("provider",), ""
    )
    _assert_contract_error_everywhere(
        contract, "ACTION_CONTRACT_EVENT_TYPES_INCOMPLETE"
    )
    contract = _mutate(
        _mutate(_contract(), ("provider",), ""),
        ("license",),
        {"bad": 1},
    )
    _assert_contract_error_everywhere(contract, "ACTION_CONTRACT_FIELD_INVALID")


# ---------------------------------------------------------------------------
# 3. Independent zero-event and revised-event verification (acceptance 2)
# ---------------------------------------------------------------------------


def test_zero_event_single_page_bundle_matches_oracle_and_verifies_absence():
    draft = _zero_event_draft()
    draft_before = copy.deepcopy(draft)
    bundle = readiness.build_action_coverage_bundle(draft)
    assert draft == draft_before
    assert bundle == _pack_for_verifier(draft)
    assert set(bundle) == {"schema", "contract", "releases"}
    assert bundle["schema"] == COVERAGE_SCHEMA
    contract_digest = _sha(draft["contract"])
    assert bundle["contract"] == draft["contract"]
    release = bundle["releases"][0]
    assert set(release) == set(EXPECTED_RELEASE_KEYS)
    page = release["pages"][0]
    assert page["page_sha256"] == _sha(
        {
            "page_index": page["page_index"],
            "row_count": page["row_count"],
            "events": page["events"],
        }
    )
    assert page["page_sha256"] == _sha({"page_index": 1, "row_count": 0, "events": []})
    assert release["payload_sha256"] == _sha(release["pages"])
    assert release["contract_sha256"] == contract_digest
    assert release["previous_release_sha256"] is None
    assert release["source_artifact_sha256"] == "b" * 64
    assert release["declared_row_count"] == 0
    assert release["control_total"] == 0
    json.dumps(bundle, allow_nan=False)

    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING, SHORT2])
    assert summary["contract_digest"] == contract_digest
    assert summary["bundle_sha256"] == _sha(bundle)
    assert summary["window_from"] == REQUEST_DATE
    assert summary["window_through"] == REQUEST_DATE
    assert summary["checked_through"] == REQUEST_DATE
    assert summary["release_count_total"] == 1
    assert summary["releases_applied"] == 1
    assert summary["excluded_after_cutoff"] == 0
    assert summary["last_applied_release_seq"] == 1
    assert summary["last_watermark"] == release["watermark"]
    assert summary["last_release_sha256"] == _sha(release)
    assert summary["effective_from"] == "2026-12-01"
    assert summary["effective_through"] == "2026-12-31"
    assert summary["contract_id"] == draft["contract"]["contract_id"]
    assert summary["provider"] == draft["contract"]["provider"]
    assert summary["source_kind"] == draft["contract"]["source_kind"]
    assert summary["license_id"] == draft["contract"]["license"]["license_id"]
    assert (
        summary["license_terms_sha256"] == draft["contract"]["license"]["terms_sha256"]
    )
    assert summary["counts"]["VERIFIED_ABSENCE"] == 2
    assert sum(summary["counts"].values()) == 2
    tag = f"ACTION_SOURCE_VERIFIED:{contract_digest[:16]}:1"
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["action_check"] == {
            "symbol": sym,
            "isin": SECURITIES[sym].isin,
            "coverage": "VERIFIED",
            "checked_through": REQUEST_DATE,
            "events": [],
            "warnings": [tag],
            "revision": None,
            "cancelled_revision": None,
            "unsupported_terms": [],
        }
        assert row["warnings"] == [tag]
        assert row["isin"] == SECURITIES[sym].isin
        assert row["series"] == "EQ"
        assert row["active_event_ids"] == []
        assert row["cancelled_event_ids"] == []
        assert row["revision_history"] == []
        assert row["prior_warnings"] == []
        assert row["prior_observations"] == []
        assert row["unsupported_terms"] == []


def test_zero_event_multi_page_bundle_matches_oracle_and_verifies():
    pages = [_page([]), _page([], page_index=2)]
    draft = _draft(releases=[_draft_release(release_seq=1, pages=pages)])
    bundle = readiness.build_action_coverage_bundle(draft)
    assert bundle == _pack_for_verifier(draft)
    release = bundle["releases"][0]
    assert release["page_count"] == 2
    assert release["declared_row_count"] == 0
    assert release["control_total"] == 0
    assert len(release["pages"]) == 2
    assert [p["page_index"] for p in release["pages"]] == [1, 2]
    assert release["pages"][0]["page_sha256"] == _sha(
        {"page_index": 1, "row_count": 0, "events": []}
    )
    assert release["pages"][1]["page_sha256"] == _sha(
        {"page_index": 2, "row_count": 0, "events": []}
    )
    assert release["pages"][0]["page_sha256"] != release["pages"][1]["page_sha256"]
    assert release["payload_sha256"] == _sha(release["pages"])
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2, OFF_LIST))
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING, SHORT2, OFF_LIST])
    assert summary["releases_applied"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == 3


def test_zero_event_multi_release_chain_matches_oracle_and_verifies():
    draft = _draft(
        releases=[
            _draft_release(release_seq=1),
            _draft_release(
                release_seq=2,
                since_watermark="2026-12-18T15:30:00+05:30",
            ),
        ]
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    assert bundle == _pack_for_verifier(draft)
    first, second = bundle["releases"]
    assert first["previous_release_sha256"] is None
    assert second["previous_release_sha256"] == _sha(first)
    assert second["contract_sha256"] == _sha(bundle["contract"])
    assert second["release_kind"] == "DELTA"
    assert second["since_watermark"] == first["watermark"]
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING, SHORT2])
    assert summary["release_count_total"] == 2
    assert summary["releases_applied"] == 2
    assert summary["excluded_after_cutoff"] == 0
    assert summary["last_applied_release_seq"] == 2
    assert summary["last_watermark"] == second["watermark"]
    assert summary["last_release_sha256"] == _sha(second)
    assert summary["effective_from"] == "2026-12-01"
    assert summary["effective_through"] == "2026-12-31"
    assert summary["counts"]["VERIFIED_ABSENCE"] == 2
    assert summary["per_symbol"][HOLDING]["action_check"]["warnings"] == [
        f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:2"
    ]


def test_revised_event_amendment_chain_matches_oracle_and_vetoes():
    draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-1",
                                event_id="evt-1",
                                terms={"amount": "5"},
                            )
                        ]
                    )
                ],
            ),
            _draft_release(
                release_seq=2,
                since_watermark="2026-12-18T15:30:00+05:30",
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-2",
                                record_kind="AMENDMENT",
                                event_id="evt-1",
                                terms={"amount": "6"},
                                announced_at="2026-12-18T09:00:00+05:30",
                            )
                        ]
                    )
                ],
            ),
        ]
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    assert bundle == _pack_for_verifier(draft)
    first, second = bundle["releases"]
    assert second["previous_release_sha256"] == _sha(first)
    original_terms_hash = _sha({"amount": "5"})
    revised_terms_hash = _sha({"amount": "6"})
    assert original_terms_hash != revised_terms_hash
    new_event = second["pages"][0]["events"][0]
    assert new_event["terms_sha256"] == revised_terms_hash
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert summary["releases_applied"] == 2
    assert summary["counts"]["KNOWN_ACTION"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == 1
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
    assert row["verified_absence"] is False
    assert row["active_event_ids"] == ["evt-1"]
    assert len(row["active_events"]) == 1
    assert row["cancelled_event_ids"] == []
    assert row["cancelled_events"] == []
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 2}
    ]
    descriptor = f"evt-1:DIVIDEND:2026-12-18:{revised_terms_hash[:16]}"
    assert original_terms_hash[:16] not in descriptor
    tag = f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:2"
    assert row["action_check"] == {
        "symbol": HOLDING,
        "isin": SECURITIES[HOLDING].isin,
        "coverage": "VERIFIED",
        "checked_through": REQUEST_DATE,
        "events": [descriptor],
        "warnings": [tag],
        "revision": "evt-1:v2",
        "cancelled_revision": None,
        "unsupported_terms": [],
    }
    assert row["warnings"] == [tag]
    assert row["unsupported_terms"] == []
    sibling = summary["per_symbol"][SHORT2]
    assert sibling["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert sibling["verified_absence"] is True
    assert sibling["action_check"]["events"] == []


def test_revised_terms_change_alters_applied_state_digest():
    original_bundle = readiness.build_action_coverage_bundle(
        _draft_with_event(_event(terms={"amount": "5"}))
    )
    amended_bundle = readiness.build_action_coverage_bundle(
        _two_release_draft(
            first_events=[
                _event(
                    record_id="rec-1",
                    event_id="evt-1",
                    terms={"amount": "5"},
                )
            ],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    terms={"amount": "6"},
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        )
    )
    evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    applied_original = readiness.apply_action_coverage(evidence, original_bundle)
    applied_amended = readiness.apply_action_coverage(evidence, amended_bundle)
    original_row = applied_original.action_coverage["per_symbol"][HOLDING]
    amended_row = applied_amended.action_coverage["per_symbol"][HOLDING]
    assert original_row["action_check"]["revision"] is None
    assert amended_row["action_check"]["revision"] == "evt-1:v2"
    assert (
        original_row["action_check"]["events"] != amended_row["action_check"]["events"]
    )
    assert original_row["action_check"]["events"] == [
        f"evt-1:DIVIDEND:2026-12-18:{_sha({'amount': '5'})[:16]}"
    ]
    assert amended_row["action_check"]["events"] == [
        f"evt-1:DIVIDEND:2026-12-18:{_sha({'amount': '6'})[:16]}"
    ]
    assert applied_original.state_digest() != applied_amended.state_digest()
    assert applied_original.digest() != applied_amended.digest()


def test_revised_event_cancellation_chain_matches_oracle_and_reconciles():
    draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[_page([_event(record_id="rec-1", event_id="evt-1")])],
            ),
            _draft_release(
                release_seq=2,
                since_watermark="2026-12-18T15:30:00+05:30",
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-2",
                                record_kind="CANCELLATION",
                                event_id="evt-1",
                                announced_at="2026-12-18T09:00:00+05:30",
                            )
                        ]
                    )
                ],
            ),
        ]
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    assert bundle == _pack_for_verifier(draft)
    second = bundle["releases"][1]
    assert bundle["releases"][1]["previous_release_sha256"] == _sha(
        bundle["releases"][0]
    )
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["blockers"] == []
    assert summary["all_required_absence"] is True
    assert summary["counts"]["RECONCILED_EVENT"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == 1
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "RECONCILED_EVENT"
    assert row["coverage_outcome_detail"] == "RESOLVED_CANCELLATION"
    assert row["verified_absence"] is True
    assert row["active_event_ids"] == []
    assert row["active_events"] == []
    assert row["cancelled_event_ids"] == ["evt-1"]
    assert row["cancelled_events"] == [
        {
            "event_id": "evt-1",
            "ex_date": "2026-12-18",
            "cancellation_record_id": "rec-2",
            "cancelled_watermark": second["watermark"],
        }
    ]
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 1}
    ]
    tag = f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:2"
    cancelled_tag = "ACTION_CANCELLED_RESOLVED:evt-1:2026-12-18:rec-2"
    assert row["action_check"] == {
        "symbol": HOLDING,
        "isin": SECURITIES[HOLDING].isin,
        "coverage": "VERIFIED",
        "checked_through": REQUEST_DATE,
        "events": [],
        "warnings": sorted([tag, cancelled_tag]),
        "revision": None,
        "cancelled_revision": None,
        "unsupported_terms": [],
    }
    assert row["warnings"] == sorted([tag, cancelled_tag])
    assert row["unsupported_terms"] == []
    sibling = summary["per_symbol"][SHORT2]
    assert sibling["coverage_outcome"] == "VERIFIED_ABSENCE"


def test_zero_event_bundle_maps_to_verified_absence_through_untouched_validator():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    checks = {
        sym: readiness.ActionCheck(
            symbol=row["action_check"]["symbol"],
            isin=row["action_check"]["isin"],
            coverage=row["action_check"]["coverage"],
            checked_through=row["action_check"]["checked_through"],
            events=tuple(row["action_check"]["events"]),
            warnings=tuple(row["action_check"]["warnings"]),
            revision=row["action_check"]["revision"],
            cancelled_revision=row["action_check"]["cancelled_revision"],
            unsupported_terms=tuple(row["action_check"]["unsupported_terms"]),
        )
        for sym, row in summary["per_symbol"].items()
    }
    scan = _scan(action_checks=checks)
    blockers, rows = readiness._validate_action_checks(
        scan, {HOLDING, SHORT2}, OPENING_DAY
    )
    assert blockers == []
    assert rows[HOLDING]["status"] == "VERIFIED_ABSENCE"
    assert rows[SHORT2]["status"] == "VERIFIED_ABSENCE"


def test_active_event_on_symbol_a_leaves_event_free_symbol_b_verified_absence():
    draft = _active_event_draft_dict()
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    a = summary["per_symbol"][HOLDING]
    assert a["coverage_outcome"] == "KNOWN_ACTION"
    assert a["verified_absence"] is False
    assert a["action_check"]["events"]
    b = summary["per_symbol"][SHORT2]
    assert b["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert b["verified_absence"] is True
    assert b["action_check"]["events"] == []
    assert summary["counts"] == {
        "CONFLICT": 0,
        "FAILED_LOOKUP": 0,
        "KNOWN_ACTION": 1,
        "NO_MATCHING_EVENT": 0,
        "RECONCILED_EVENT": 0,
        "UNSUPPORTED_IDENTITY": 0,
        "VERIFIED_ABSENCE": 1,
    }
    only_b = _verify(bundle, required_symbols=(SHORT2,))
    _assert_summary_invariants(only_b)
    _assert_verified_absence(only_b, [SHORT2])
    assert only_b["blockers"] == []
    assert only_b["counts"]["VERIFIED_ABSENCE"] == 1


def _active_event_draft_dict(event=None, **release_kwargs):
    return _draft_with_event(event=event, **release_kwargs)


@pytest.mark.parametrize("action_type", EVENT_TYPES)
def test_supported_event_types_veto_without_unsupported_terms(action_type):
    draft = _draft_with_event(_event(action_type=action_type))
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
    assert row["unsupported_terms"] == []
    assert row["action_check"]["unsupported_terms"] == []
    assert row["action_check"]["events"] == [
        f"evt-1:{action_type}:2026-12-18:{_sha({'dividend_per_share': '5.00'})[:16]}"
    ]


# ---------------------------------------------------------------------------
# 4. Same event cannot be erased and prior observations (acceptance 3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("extra_empty_deltas", [1, 2])
def test_empty_delta_releases_cannot_erase_active_event(extra_empty_deltas):
    releases = [
        _draft_release(
            release_seq=1,
            pages=[_page([_event(record_id="rec-1", event_id="evt-1")])],
        )
    ]
    cursor = datetime(2026, 12, 18, 15, 30, tzinfo=IST)
    for index in range(extra_empty_deltas):
        start = cursor + timedelta(minutes=5)
        releases.append(
            _draft_release(
                release_seq=index + 2,
                since_watermark=cursor.isoformat(),
                watermark=start.isoformat(),
                issued_at=(start + timedelta(minutes=1)).isoformat(),
                published_at=(start + timedelta(minutes=2)).isoformat(),
                retrieved_at=(start + timedelta(minutes=3)).isoformat(),
                pages=[_page([])],
            )
        )
        cursor = start
    draft = _draft(releases=releases)
    bundle = readiness.build_action_coverage_bundle(draft)
    assert bundle == _pack_for_verifier(draft)
    for release in bundle["releases"][1:]:
        assert release["release_kind"] == "DELTA"
        assert release["declared_row_count"] == 0
        assert release["control_total"] == 0
        assert release["pages"] == [
            {
                "page_index": 1,
                "row_count": 0,
                "events": [],
                "page_sha256": _sha({"page_index": 1, "row_count": 0, "events": []}),
            }
        ]
    summary = _verify(bundle, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["releases_applied"] == 1 + extra_empty_deltas
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
    assert row["verified_absence"] is False
    assert row["active_event_ids"] == ["evt-1"]
    assert len(row["active_events"]) == 1
    assert row["action_check"]["events"] == [
        f"evt-1:DIVIDEND:2026-12-18:{_sha({'dividend_per_share': '5.00'})[:16]}"
    ]
    assert row["action_check"]["revision"] is None
    assert row["revision_history"] == []
    assert summary["per_symbol"][SHORT2]["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert summary["counts"]["KNOWN_ACTION"] == 1


RAW_POSITIVE_ONLY_PAYLOADS = [
    [],
    {},
    {
        "schema": "nse-bounded-action-response@v1",
        "from": REQUEST_DATE,
        "through": REQUEST_DATE,
        "rows": [],
    },
    {
        "schema": "nse-prospective-veto-only@v1",
        "from": REQUEST_DATE,
        "through": REQUEST_DATE,
        "manifest": {},
    },
    {"schema": "nse-press-csv@v1", "csv": "symbol,exDate\n"},
    {"schema": "broker-action-snapshot@v1", "actions": []},
]


@pytest.mark.parametrize("payload", RAW_POSITIVE_ONLY_PAYLOADS)
def test_positive_only_payloads_never_verify_absence_and_never_clear_prior(payload):
    prior_check = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        warnings=("POSITIVE_ONLY",),
    )
    prior = {HOLDING: prior_check}
    prior_before = copy.deepcopy(prior)
    summary = _verify(payload, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_SCHEMA_INVALID",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["all_required_absence"] is False
    assert summary["counts"]["VERIFIED_ABSENCE"] == 0
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_SCHEMA_INVALID"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    assert row["prior_warnings"] == ["POSITIVE_ONLY"]
    assert row["warnings"] == ["POSITIVE_ONLY"]
    assert prior == prior_before
    repeated = _verify(payload, required_symbols=(HOLDING,), prior_checks=prior)
    assert repeated["blockers"] == summary["blockers"]
    assert repeated["per_symbol"][HOLDING]["coverage_outcome"] == "FAILED_LOOKUP"
    assert prior == prior_before

    scan_with_checks = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(scan=scan_with_checks)
    original_checks = dict(scan_with_checks.action_checks)
    evidence_before = copy.deepcopy(evidence)
    applied_once = readiness.apply_action_coverage(
        evidence, payload, required_symbols=(HOLDING,)
    )
    assert evidence == evidence_before
    assert applied_once.action_coverage["chain_status"] == "BLOCKED"
    assert "ACTION_COVERAGE_UNVERIFIED" in applied_once.evidence_blockers
    assert not any(
        row["coverage_outcome"] == "VERIFIED_ABSENCE"
        for row in applied_once.action_coverage["per_symbol"].values()
    )
    new_scan = applied_once.scans[OPENING]
    for sym, old_check in original_checks.items():
        assert new_scan.action_checks[sym] == old_check
    applied_twice = readiness.apply_action_coverage(
        applied_once, payload, required_symbols=(HOLDING,)
    )
    assert applied_twice.action_coverage["chain_status"] == "BLOCKED"
    assert "ACTION_COVERAGE_UNVERIFIED" in applied_twice.evidence_blockers
    assert applied_twice.scans[OPENING].action_checks == new_scan.action_checks
    assert not any(
        row["coverage_outcome"] == "VERIFIED_ABSENCE"
        for row in applied_twice.action_coverage["per_symbol"].values()
    )


@pytest.mark.parametrize("payload", RAW_POSITIVE_ONLY_PAYLOADS)
def test_loader_and_review_cli_reject_positive_only_payloads_before_broker(
    tmp_path, monkeypatch, capsys, payload
):
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    _secure_tmp(root)
    path = _write_private(tmp_path / "payload.json", json.dumps(payload))
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, path)
        == "ACTION_COVERAGE_SCHEMA_INVALID"
    )
    assert (
        _expect_error_code(readiness._load_action_coverage_file, path)
        == "ACTION_COVERAGE_SCHEMA_INVALID"
    )
    calls = []

    def boom(*_args, **_kwargs):
        calls.append(1)
        raise AssertionError("broker registry must not be called")

    monkeypatch.setattr(readiness, "list_accounts", boom)
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(root),
            "--action-coverage",
            str(path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "status": "BLOCKED",
        "error": "ACTION_COVERAGE_SCHEMA_INVALID",
    }
    assert calls == []


@pytest.mark.parametrize(
    "prior_events",
    [
        ("NSE_NOTICE:2026-12-18",),
        ("UPSTOX_ACTION:2026-12-18:SPLIT",),
        ("BROKER_WARNING_XYZ",),
        ("NSE_NOTICE:not-a-date",),
        ("NSE_NOTICE:2026-12-17",),
        (123,),
    ],
)
def test_prior_observations_without_chain_history_are_unexplained_conflicts(
    prior_events,
):
    zero_bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=prior_events,
            warnings=("PRIOR_W",),
        )
    }
    prior_before = copy.deepcopy(prior)
    summary = _verify(zero_bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_OBSERVATION_UNEXPLAINED"
    assert row["verified_absence"] is False
    assert row["action_check"] is None
    assert row["prior_warnings"] == ["PRIOR_W"]
    assert row["prior_observations"] == list(prior_events)
    assert row["warnings"] == ["PRIOR_W"]
    assert row["unsupported_terms"] == []
    assert row["active_event_ids"] == []
    assert row["cancelled_event_ids"] == []
    assert row["revision_history"] == []
    assert summary["counts"]["CONFLICT"] == 1
    assert prior == prior_before


def test_prior_observation_on_ex_date_outside_history_window_is_unexplained():
    draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-1",
                                event_id="evt-1",
                                ex_date="2026-12-17",
                            )
                        ]
                    )
                ],
            )
        ]
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=("NSE_NOTICE:2026-12-17",),
            warnings=("PRIOR_W",),
        )
    }
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-18",
        prior_checks=prior,
    )
    _assert_summary_invariants(summary)
    assert summary["window_from"] == "2026-12-18"
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_OBSERVATION_UNEXPLAINED"
    assert row["action_check"] is None
    assert row["verified_absence"] is False


def test_unexplained_prior_observation_precedes_known_active_event():
    bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=("NSE_NOTICE:2026-12-17",),
            warnings=("PRIOR_W",),
        )
    }
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_OBSERVATION_UNEXPLAINED"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    assert "KNOWN_CORPORATE_ACTION" not in summary["blockers"]


def test_prior_observation_explained_by_active_chain_history():
    bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    descriptor = (
        f"evt-1:DIVIDEND:2026-12-18:{_sha({'dividend_per_share': '5.00'})[:16]}"
    )
    prior_events = (
        descriptor,
        "NSE_NOTICE:2026-12-18",
        "UPSTOX_ACTION:2026-12-18:DIVIDEND",
    )
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=prior_events,
            warnings=("PRIOR_W",),
        )
    }
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
    assert row["verified_absence"] is False
    tag = f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:1"
    expected_events = sorted(
        {descriptor, "NSE_NOTICE:2026-12-18", "UPSTOX_ACTION:2026-12-18:DIVIDEND"}
    )
    expected_warnings = sorted(
        {
            "PRIOR_W",
            *(f"PRIOR_OBSERVATION:{event}" for event in prior_events),
            tag,
        }
    )
    assert row["action_check"]["events"] == expected_events
    assert row["action_check"]["warnings"] == expected_warnings
    assert row["action_check"]["revision"] is None
    assert row["warnings"] == expected_warnings
    assert row["prior_warnings"] == ["PRIOR_W"]
    assert row["prior_observations"] == list(prior_events)
    assert row["unsupported_terms"] == []


@pytest.mark.parametrize(
    "prior_events",
    [
        ("NSE_NOTICE:2026-12-18",),
        ("UPSTOX_ACTION:2026-12-18:SPLIT",),
    ],
)
def test_explicit_verified_cancellation_reconciles_prior_observation_preserving_warnings(
    prior_events,
):
    draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[_page([_event(record_id="rec-1", event_id="evt-1")])],
            ),
            _draft_release(
                release_seq=2,
                since_watermark="2026-12-18T15:30:00+05:30",
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-2",
                                record_kind="CANCELLATION",
                                event_id="evt-1",
                                announced_at="2026-12-18T09:00:00+05:30",
                            )
                        ]
                    )
                ],
            ),
        ]
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=prior_events,
            warnings=("DATED_WARNING",),
        )
    }
    prior_before = copy.deepcopy(prior)
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "RECONCILED_EVENT"
    assert row["coverage_outcome_detail"] == "RESOLVED_CANCELLATION"
    assert row["verified_absence"] is True
    assert row["cancelled_event_ids"] == ["evt-1"]
    assert row["active_event_ids"] == []
    tag = f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:2"
    cancel_tag = "ACTION_CANCELLED_RESOLVED:evt-1:2026-12-18:rec-2"
    expected_warnings = sorted(
        {
            "DATED_WARNING",
            *(f"PRIOR_OBSERVATION:{event}" for event in prior_events),
            cancel_tag,
            tag,
        }
    )
    assert row["action_check"]["events"] == []
    assert row["action_check"]["warnings"] == expected_warnings
    assert row["action_check"]["revision"] is None
    assert row["action_check"]["cancelled_revision"] is None
    assert row["action_check"]["unsupported_terms"] == []
    assert row["warnings"] == expected_warnings
    assert row["prior_warnings"] == ["DATED_WARNING"]
    assert row["prior_observations"] == list(prior_events)
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 1}
    ]
    assert prior == prior_before


@pytest.mark.parametrize("variant", ["zero_snapshot", "empty_delta_chain"])
def test_empty_lookup_cannot_resolve_prior_observation(variant):
    if variant == "zero_snapshot":
        draft = _zero_event_draft()
    else:
        draft = _draft(
            releases=[
                _draft_release(release_seq=1),
                _draft_release(
                    release_seq=2,
                    since_watermark="2026-12-18T15:30:00+05:30",
                ),
            ]
        )
    bundle = readiness.build_action_coverage_bundle(draft)
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=("NSE_NOTICE:2026-12-18",),
            warnings=("DATED_WARNING",),
        )
    }
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_OBSERVATION_UNEXPLAINED"
    assert row["verified_absence"] is False
    assert row["action_check"] is None
    assert row["cancelled_event_ids"] == []
    assert summary["counts"]["RECONCILED_EVENT"] == 0


PRIOR_FLAG_CASES = [
    {"revision": "rev-2"},
    {"cancelled_revision": "rev-1"},
    {"unsupported_terms": ("TERM_A",)},
    {
        "revision": "rev-2",
        "cancelled_revision": "rev-1",
        "unsupported_terms": ("TERM_A", "TERM_B"),
    },
]


@pytest.mark.parametrize("flags", PRIOR_FLAG_CASES)
def test_prior_legacy_flags_are_never_cleared(flags):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="VERIFIED",
            checked_through=OPENING,
            warnings=("PRIOR_W",),
            **flags,
        )
    }
    prior_before = copy.deepcopy(prior)
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_FLAGS_UNRESOLVED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_FLAGS_UNRESOLVED"
    assert row["verified_absence"] is False
    assert row["action_check"] is None
    assert row["prior_warnings"] == ["PRIOR_W"]
    assert row["warnings"] == ["PRIOR_W"]
    assert row["unsupported_terms"] == sorted(set(flags.get("unsupported_terms", ())))
    assert prior == prior_before


def test_prior_flags_unresolved_precedes_known_active_event():
    bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="VERIFIED",
            checked_through=OPENING,
            revision="rev-2",
        )
    }
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_FLAGS_UNRESOLVED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_FLAGS_UNRESOLVED"
    assert row["action_check"] is None
    assert row["verified_absence"] is False


def test_unexplained_prior_observation_precedes_prior_flags():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="VERIFIED",
            checked_through=OPENING,
            events=("NSE_NOTICE:2026-12-18",),
            revision="rev-2",
            warnings=("PRIOR_W",),
        )
    }
    summary = _verify(bundle, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_OBSERVATION_UNEXPLAINED"


def test_bundle_missing_with_no_prior_is_failed_lookup():
    summary = _verify(None, required_symbols=(HOLDING, SHORT2))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_BUNDLE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["release_count_total"] == 0
    assert summary["releases_applied"] == 0
    assert summary["excluded_after_cutoff"] == 0
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_BUNDLE_MISSING"
        assert row["action_check"] is None
        assert row["verified_absence"] is False
        assert row["active_event_ids"] == []
        assert row["active_events"] == []
        assert row["cancelled_event_ids"] == []
        assert row["cancelled_events"] == []
        assert row["revision_history"] == []
    assert summary["counts"]["FAILED_LOOKUP"] == 2


def test_bundle_missing_with_prior_no_events_is_positive_only_no_match():
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            warnings=("POSITIVE_ONLY",),
        )
    }
    summary = _verify(None, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["blockers"] == [
        "ACTION_COVERAGE_BUNDLE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "NO_MATCHING_EVENT"
    assert row["coverage_outcome_detail"] == "POSITIVE_ONLY_LOOKUP_NO_MATCH"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    assert row["warnings"] == ["POSITIVE_ONLY"]
    assert row["prior_warnings"] == ["POSITIVE_ONLY"]
    assert summary["counts"]["NO_MATCHING_EVENT"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == 0


def test_bundle_missing_with_prior_events_is_failed_lookup():
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            events=("NSE_NOTICE:2026-12-18",),
            warnings=("POSITIVE_ONLY",),
            unsupported_terms=("TERM_Z", "TERM_A"),
        )
    }
    summary = _verify(None, required_symbols=(HOLDING,), prior_checks=prior)
    _assert_summary_invariants(summary)
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_BUNDLE_MISSING"
    assert row["action_check"] is None
    assert row["warnings"] == ["POSITIVE_ONLY"]
    assert row["prior_observations"] == ["NSE_NOTICE:2026-12-18"]
    assert row["unsupported_terms"] == ["TERM_A", "TERM_Z"]


def test_invalid_bundle_with_prior_no_events_is_failed_lookup_not_no_match():
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            warnings=("POSITIVE_ONLY",),
        )
    }
    summary = _verify(
        {"schema": "wrong"}, required_symbols=(HOLDING,), prior_checks=prior
    )
    _assert_summary_invariants(summary)
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_SCHEMA_INVALID"
    assert row["action_check"] is None
    assert "ACTION_COVERAGE_SCHEMA_INVALID" in summary["errors"]


def test_verify_does_not_mutate_bundle_securities_or_prior():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    bundle_before = copy.deepcopy(bundle)
    securities = dict(SECURITIES)
    securities_before = copy.deepcopy(securities)
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="WARNINGS_ONLY",
            checked_through=OPENING,
            warnings=("PRIOR_W",),
        )
    }
    prior_before = copy.deepcopy(prior)
    summary = _verify(
        bundle,
        securities=securities,
        required_symbols=(HOLDING, SHORT2),
        prior_checks=prior,
    )
    _assert_summary_invariants(summary)
    assert bundle == bundle_before
    assert securities == securities_before
    assert prior == prior_before
    assert summary["per_symbol"][HOLDING]["action_check"]["warnings"] == sorted(
        [
            "PRIOR_W",
            f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:1",
        ]
    )


# ---------------------------------------------------------------------------
# 5. Partial provider response, pagination and integrity (acceptance 4)
# ---------------------------------------------------------------------------


def _assert_rejected_both_layers(
    draft, code, *, required_symbols=(HOLDING,), verifier_code=None
):
    draft_before = copy.deepcopy(draft)
    assert _expect_error_code(readiness.build_action_coverage_bundle, draft) == code
    assert draft == draft_before
    packed = _pack_for_verifier(draft)
    summary = _verify(packed, required_symbols=required_symbols)
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, verifier_code or code)
    for sym in required_symbols:
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["coverage_outcome_detail"] == (verifier_code or code)
        assert row["action_check"] is None
        assert row["verified_absence"] is False
    return summary


PAGINATION_ERRORS = [
    (("releases", 0, "page_count"), 0, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), 1001, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), True, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), 1.0, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), "1", "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), 2, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), None, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "page_count"), [], "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "pages"), "x", "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "pages"), None, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "pages"), {"a": 1}, "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "pages"), [], "ACTION_PAGE_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "extra"), "x", "ACTION_PAGE_KEYS_INVALID"),
    (("releases", 0, "pages", 0, "events"), DELETE, "ACTION_PAGE_KEYS_INVALID"),
    (("releases", 0, "pages"), [None], "ACTION_PAGE_KEYS_INVALID"),
    (("releases", 0, "pages"), ["x"], "ACTION_PAGE_KEYS_INVALID"),
    (("releases", 0, "pages", 0, "page_index"), 0, "ACTION_PAGE_ORDER_INVALID"),
    (("releases", 0, "pages", 0, "page_index"), 2, "ACTION_PAGE_ORDER_INVALID"),
    (("releases", 0, "pages", 0, "page_index"), False, "ACTION_PAGE_ORDER_INVALID"),
    (("releases", 0, "pages", 0, "page_index"), 1.0, "ACTION_PAGE_ORDER_INVALID"),
    (("releases", 0, "pages", 0, "page_index"), "1", "ACTION_PAGE_ORDER_INVALID"),
    (("releases", 0, "pages", 0, "page_index"), None, "ACTION_PAGE_ORDER_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), -1, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), True, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), 1.0, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), 2, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), 0, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), "1", "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "row_count"), None, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "events"), "x", "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "events"), None, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "events"), {}, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (("releases", 0, "pages", 0, "events"), 1, "ACTION_PAGE_ROW_COUNT_INVALID"),
    (
        ("releases", 0, "declared_row_count"),
        2,
        "ACTION_DECLARED_ROW_COUNT_INVALID",
    ),
    (
        ("releases", 0, "declared_row_count"),
        -1,
        "ACTION_DECLARED_ROW_COUNT_INVALID",
    ),
    (
        ("releases", 0, "declared_row_count"),
        True,
        "ACTION_DECLARED_ROW_COUNT_INVALID",
    ),
    (
        ("releases", 0, "declared_row_count"),
        1.0,
        "ACTION_DECLARED_ROW_COUNT_INVALID",
    ),
    (
        ("releases", 0, "declared_row_count"),
        "1",
        "ACTION_DECLARED_ROW_COUNT_INVALID",
    ),
    (
        ("releases", 0, "declared_row_count"),
        None,
        "ACTION_DECLARED_ROW_COUNT_INVALID",
    ),
    (("releases", 0, "control_total"), 2, "ACTION_CONTROL_TOTAL_MISMATCH"),
    (("releases", 0, "control_total"), 0, "ACTION_CONTROL_TOTAL_MISMATCH"),
    (("releases", 0, "control_total"), -1, "ACTION_CONTROL_TOTAL_MISMATCH"),
    (("releases", 0, "control_total"), True, "ACTION_CONTROL_TOTAL_MISMATCH"),
    (("releases", 0, "control_total"), 1.0, "ACTION_CONTROL_TOTAL_MISMATCH"),
    (("releases", 0, "control_total"), "1", "ACTION_CONTROL_TOTAL_MISMATCH"),
    (("releases", 0, "control_total"), None, "ACTION_CONTROL_TOTAL_MISMATCH"),
]


@pytest.mark.parametrize(("path", "value", "code"), PAGINATION_ERRORS)
def test_pagination_and_total_errors_rejected_by_packer_and_verifier(path, value, code):
    draft = _mutate(_draft_with_event(), path, value)
    _assert_rejected_both_layers(draft, code)


def test_control_total_mismatch_with_recomputed_digests_still_blocks():
    draft = _mutate(_draft_with_event(), ("releases", 0, "control_total"), 2)
    with _assert_readiness_error("ACTION_CONTROL_TOTAL_MISMATCH"):
        readiness.build_action_coverage_bundle(draft)
    packed = _pack_for_verifier(draft)
    release = packed["releases"][0]
    assert release["contract_sha256"] == _sha(draft["contract"])
    assert release["payload_sha256"] == _sha(release["pages"])
    assert release["pages"][0]["page_sha256"] == _sha(
        {
            "page_index": 1,
            "row_count": 1,
            "events": release["pages"][0]["events"],
        }
    )
    assert release["control_total"] == 2
    assert release["declared_row_count"] == 1
    summary = _verify(packed, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_CONTROL_TOTAL_MISMATCH")


def test_duplicate_and_reordered_pages_rejected_by_packer_and_verifier():
    event = _event()
    duplicate_draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[_page([event]), _page([], page_index=1)],
            )
        ]
    )
    _assert_rejected_both_layers(duplicate_draft, "ACTION_PAGE_ORDER_INVALID")
    reordered_draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[
                    _page([], page_index=2),
                    _page([_event()], page_index=1),
                ],
            )
        ]
    )
    _assert_rejected_both_layers(reordered_draft, "ACTION_PAGE_ORDER_INVALID")
    missing_page_draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[_page([event]), _page([], page_index=2)],
                page_count=3,
            )
        ]
    )
    _assert_rejected_both_layers(missing_page_draft, "ACTION_PAGE_COUNT_INVALID")


@pytest.mark.parametrize("value", ["0" * 64, "A" * 64, "a" * 63, "g" * 64, None, 1, ""])
def test_page_digest_mismatch_is_rejected(value):
    bundle = _mutate(
        readiness.build_action_coverage_bundle(_draft_with_event()),
        ("releases", 0, "pages", 0, "page_sha256"),
        value,
    )
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_PAGE_DIGEST_INVALID")


@pytest.mark.parametrize("value", ["0" * 64, "A" * 64, "a" * 63, "g" * 64, None, 1, ""])
def test_payload_digest_mismatch_is_rejected(value):
    bundle = _mutate(
        readiness.build_action_coverage_bundle(_draft_with_event()),
        ("releases", 0, "payload_sha256"),
        value,
    )
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_PAYLOAD_DIGEST_INVALID")


@pytest.mark.parametrize("value", ["0" * 64, "A" * 64, "a" * 63, "g" * 64, None, 1, ""])
def test_contract_sha_mismatch_is_rejected(value):
    bundle = _mutate(
        readiness.build_action_coverage_bundle(_draft_with_event()),
        ("releases", 0, "contract_sha256"),
        value,
    )
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_RELEASE_CONTRACT_MISMATCH")


def test_valid_contract_change_without_release_binding_is_rejected():
    bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    bundle = _mutate(bundle, ("contract", "provider"), "DIFFERENT_PROVIDER")
    assert readiness._validate_action_source_contract(bundle["contract"]) == _sha(
        bundle["contract"]
    )
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_RELEASE_CONTRACT_MISMATCH")


def test_terms_sha_mutation_without_page_recompute_reports_page_digest():
    bundle = _mutate(
        readiness.build_action_coverage_bundle(_draft_with_event()),
        ("releases", 0, "pages", 0, "events", 0, "terms_sha256"),
        "0" * 64,
    )
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_PAGE_DIGEST_INVALID")


@pytest.mark.parametrize("value", ["0" * 64, "A" * 64, "z" * 64, "a" * 63, None, 1, ""])
def test_terms_digest_mismatch_with_recomputed_digests_is_rejected(value):
    draft = _draft_with_event(_event(terms_sha256=value))
    _assert_rejected_both_layers(draft, "ACTION_TERMS_DIGEST_MISMATCH")


@pytest.mark.parametrize("value", ["A" * 64, "a" * 63, "g" * 64, "", None, 1, [], {}])
def test_source_artifact_hash_invalid_is_rejected(value):
    draft = _draft_with_event(source_artifact_sha256=value)
    _assert_rejected_both_layers(draft, "ACTION_SOURCE_HASH_INVALID")


@pytest.mark.parametrize("value", ["", " ", " x", "x ", "x" * 513, None, 1, [], {}])
def test_provenance_receipt_invalid_is_rejected(value):
    draft = _draft_with_event(provenance_receipt=value)
    _assert_rejected_both_layers(draft, "ACTION_PROVENANCE_INVALID")


def _two_event_pages_draft(pages):
    return _draft(releases=[_draft_release(release_seq=1, pages=pages)])


def test_duplicate_record_id_is_rejected_across_rows_pages_and_releases():
    same_page_draft = _two_event_pages_draft(
        [
            _page(
                [
                    _event(record_id="rec-dup", event_id="evt-1"),
                    _event(record_id="rec-dup", event_id="evt-2"),
                ]
            )
        ]
    )
    _assert_rejected_both_layers(same_page_draft, "ACTION_DUPLICATE_RECORD_ID")
    cross_page_draft = _two_event_pages_draft(
        [
            _page([_event(record_id="rec-dup", event_id="evt-1")], page_index=1),
            _page([_event(record_id="rec-dup", event_id="evt-2")], page_index=2),
        ]
    )
    _assert_rejected_both_layers(cross_page_draft, "ACTION_DUPLICATE_RECORD_ID")
    cross_release_draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[_page([_event(record_id="rec-dup", event_id="evt-1")])],
            ),
            _draft_release(
                release_seq=2,
                since_watermark="2026-12-18T15:30:00+05:30",
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-dup",
                                event_id="evt-2",
                                announced_at="2026-12-18T09:00:00+05:30",
                            )
                        ]
                    )
                ],
            ),
        ]
    )
    _assert_rejected_both_layers(cross_release_draft, "ACTION_DUPLICATE_RECORD_ID")


@pytest.mark.parametrize(
    ("mutate_terms", "packer_code"),
    [
        ({"a": float("nan")}, "ACTION_COVERAGE_JSON_INVALID"),
        ({"a": float("inf")}, "ACTION_COVERAGE_JSON_INVALID"),
        ({"a": -float("inf")}, "ACTION_COVERAGE_JSON_INVALID"),
    ],
)
def test_non_json_terms_rejected_by_packer_and_page_digest_blocks_verifier(
    mutate_terms, packer_code
):
    draft = _draft_with_event(_event(terms=mutate_terms, terms_sha256="a" * 64))
    assert (
        _expect_error_code(readiness.build_action_coverage_bundle, draft) == packer_code
    )
    bundle = _mutate(
        readiness.build_action_coverage_bundle(_draft_with_event()),
        ("releases", 0, "pages", 0, "events", 0, "terms"),
        mutate_terms,
    )
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_PAGE_DIGEST_INVALID")
    assert summary["bundle_sha256"] is None
    json.dumps(summary, allow_nan=False)


# ---------------------------------------------------------------------------
# 6. Unknown series and identity checks (acceptance 5)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("series", ["GS", "XX"])
@pytest.mark.parametrize("symbol", [HOLDING, UNRELATED_SYMBOL])
def test_unknown_series_fails_whole_chain_never_silently_filtered(symbol, series):
    isin = SECURITIES[symbol].isin if symbol in SECURITIES else UNRELATED_SECURITY.isin
    draft = _draft_with_event(_event(symbol=symbol, isin=isin, series=series))
    summary = _assert_rejected_both_layers(
        draft,
        "ACTION_UNKNOWN_SERIES",
        required_symbols=(HOLDING, SHORT2),
    )
    assert summary["errors"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_UNKNOWN_SERIES",
    ]
    assert summary["blockers"] == summary["errors"]
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["coverage_outcome_detail"] == "ACTION_UNKNOWN_SERIES"
        assert row["action_check"] is None
        assert row["verified_absence"] is False


@pytest.mark.parametrize("series", [None, 1, True, [], {}])
def test_non_string_series_is_event_field_invalid(series):
    _assert_rejected_both_layers(
        _draft_with_event(_event(series=series)), "ACTION_EVENT_FIELD_INVALID"
    )


def test_series_uncovered_identity_result_for_other_series_symbol():
    be_short2 = replace(SECURITIES[SHORT2], series="BE")
    securities = {**SECURITIES, SHORT2: be_short2}
    bundle_eq = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle_eq,
        securities=securities,
        required_symbols=(HOLDING, SHORT2),
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_SERIES_UNCOVERED",
    ]
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert summary["per_symbol"][HOLDING]["verified_absence"] is True
    row = summary["per_symbol"][SHORT2]
    assert row["coverage_outcome"] == "UNSUPPORTED_IDENTITY"
    assert row["coverage_outcome_detail"] == "SERIES_UNCOVERED"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    assert summary["counts"]["UNSUPPORTED_IDENTITY"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == 1

    bundle_both = readiness.build_action_coverage_bundle(
        _draft(contract=_contract(covered_series=["EQ", "BE"]))
    )
    covered = _verify(
        bundle_both,
        securities=securities,
        required_symbols=(HOLDING, SHORT2),
    )
    _assert_summary_invariants(covered)
    _assert_verified_absence(covered, [HOLDING, SHORT2])

    blocked = _verify(None, securities=securities, required_symbols=(SHORT2,))
    _assert_summary_invariants(blocked)
    blocked_row = blocked["per_symbol"][SHORT2]
    assert blocked_row["coverage_outcome"] == "FAILED_LOOKUP"
    assert blocked_row["coverage_outcome_detail"] == "ACTION_COVERAGE_BUNDLE_MISSING"
    assert blocked_row["action_check"] is None


IDENTITY_INVALID_CASES = [
    pytest.param(
        {sym: sec for sym, sec in SECURITIES.items() if sym != HOLDING},
        id="missing_security",
    ),
    pytest.param(
        {
            **SECURITIES,
            HOLDING: readiness.Security(
                symbol=SHORT2,
                isin=SECURITIES[HOLDING].isin,
                industry="Energy",
            ),
        },
        id="symbol_mismatch",
    ),
    pytest.param(
        {
            **SECURITIES,
            HOLDING: readiness.Security(
                symbol=HOLDING,
                isin=SECURITIES[HOLDING].isin,
                industry="Energy",
                exchange="BSE",
            ),
        },
        id="exchange_not_nse",
    ),
    pytest.param(
        {
            **SECURITIES,
            HOLDING: readiness.Security(
                symbol=HOLDING,
                isin="INE0001A0104",
                industry="Energy",
            ),
        },
        id="invalid_isin_checksum",
    ),
    pytest.param(
        {
            **SECURITIES,
            HOLDING: readiness.Security(
                symbol=HOLDING,
                isin="BAD",
                industry="Energy",
            ),
        },
        id="invalid_isin_format",
    ),
    pytest.param(
        {
            **SECURITIES,
            HOLDING: {
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "industry": "Energy",
            },
        },
        id="mapping_not_security",
    ),
    pytest.param({**SECURITIES, HOLDING: None}, id="none_security"),
]


@pytest.mark.parametrize("securities", IDENTITY_INVALID_CASES)
def test_identity_unverified_marks_symbol_unsupported_while_sibling_absent(securities):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle,
        securities=securities,
        required_symbols=(HOLDING, SHORT2),
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_IDENTITY_UNVERIFIED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "UNSUPPORTED_IDENTITY"
    assert row["coverage_outcome_detail"] == "IDENTITY_UNVERIFIED"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    assert summary["per_symbol"][SHORT2]["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert summary["per_symbol"][SHORT2]["verified_absence"] is True
    assert summary["counts"]["UNSUPPORTED_IDENTITY"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == 1


@pytest.mark.parametrize("securities", IDENTITY_INVALID_CASES)
def test_identity_unverified_takes_precedence_over_chain_failure(securities):
    summary = _verify(
        None,
        securities=securities,
        required_symbols=(HOLDING,),
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_BUNDLE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == [
        "ACTION_COVERAGE_BUNDLE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_IDENTITY_UNVERIFIED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "UNSUPPORTED_IDENTITY"
    assert row["coverage_outcome_detail"] == "IDENTITY_UNVERIFIED"
    assert row["action_check"] is None
    assert row["verified_absence"] is False


@pytest.mark.parametrize(
    "value",
    [
        "INE0001A0104",
        "ine0001a0103",
        "INE0001A010",
        "US0378331005",
        "",
        "INE0001A0103 ",
        None,
        1,
        [],
    ],
)
def test_invalid_event_isin_is_rejected(value):
    _assert_rejected_both_layers(
        _draft_with_event(_event(isin=value)), "ACTION_INVALID_ISIN"
    )


@pytest.mark.parametrize(
    "value",
    [
        "reliance",
        " RELIANCE",
        "RELIANCE ",
        "",
        "X" * 33,
        None,
        1,
        ["RELIANCE"],
    ],
)
def test_invalid_event_symbol_is_rejected(value):
    _assert_rejected_both_layers(
        _draft_with_event(_event(symbol=value, isin=SECURITIES[HOLDING].isin)),
        "ACTION_SYMBOL_INVALID",
    )


# ---------------------------------------------------------------------------
# 7. Revisions, cancellations, conflicts, backdating and unsupported terms
# ---------------------------------------------------------------------------


def _two_release_draft(
    *,
    first_events=(),
    second_events=(),
    contract=None,
    first_kwargs=None,
    second_kwargs=None,
):
    first_opts = {
        "release_seq": 1,
        "pages": [_page(list(first_events))],
    }
    first_opts.update(first_kwargs or {})
    second_opts = {
        "release_seq": 2,
        "since_watermark": "2026-12-18T15:30:00+05:30",
        "pages": [_page(list(second_events))],
    }
    second_opts.update(second_kwargs or {})
    first = _draft_release(**first_opts)
    second = _draft_release(**second_opts)
    return _draft(contract=contract, releases=[first, second])


def _three_release_draft(*, first=(None,), second=(None,), third=(None,)):
    def events(items):
        return list(items)

    first_events = [ev for ev in events(first) if ev is not None]
    second_events = [ev for ev in events(second) if ev is not None]
    third_events = [ev for ev in events(third) if ev is not None]
    return _draft(
        releases=[
            _draft_release(release_seq=1, pages=[_page(first_events)]),
            _draft_release(
                release_seq=2,
                since_watermark="2026-12-18T15:30:00+05:30",
                pages=[_page(second_events)],
            ),
            _draft_release(
                release_seq=3,
                since_watermark="2026-12-18T15:45:00+05:30",
                watermark="2026-12-18T15:50:00+05:30",
                issued_at="2026-12-18T15:51:00+05:30",
                published_at="2026-12-18T15:52:00+05:30",
                retrieved_at="2026-12-18T15:53:00+05:30",
                pages=[_page(third_events)],
            ),
        ]
    )


def test_symbol_change_amendment_may_change_symbol_and_still_vetoes():
    draft = _two_release_draft(
        first_events=[
            _event(
                record_id="rec-1",
                event_id="evt-1",
                action_type="SYMBOL_CHANGE",
            )
        ],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="AMENDMENT",
                event_id="evt-1",
                action_type="SYMBOL_CHANGE",
                symbol=SHORT2,
                isin=SECURITIES[HOLDING].isin,
                announced_at="2026-12-18T09:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
    assert row["action_check"]["revision"] == "evt-1:v2"
    assert row["action_check"]["cancelled_revision"] is None
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 2}
    ]
    assert row["verified_absence"] is False


def test_amendment_moving_ex_date_from_outside_to_inside_window_vetoes():
    draft = _two_release_draft(
        first_events=[
            _event(
                record_id="rec-1",
                event_id="evt-1",
                ex_date="2026-12-20",
            )
        ],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="AMENDMENT",
                event_id="evt-1",
                ex_date="2026-12-17",
                announced_at="2026-12-18T09:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-15",
    )
    _assert_summary_invariants(summary)
    assert summary["window_from"] == "2026-12-15"
    assert summary["window_through"] == REQUEST_DATE
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
    assert row["active_event_ids"] == ["evt-1"]
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 2}
    ]
    assert row["action_check"]["revision"] == "evt-1:v2"
    assert row["action_check"]["events"] == [
        f"evt-1:DIVIDEND:2026-12-17:{_sha({'dividend_per_share': '5.00'})[:16]}"
    ]
    assert row["verified_absence"] is False


def test_amendment_moving_ex_date_from_inside_to_outside_window_clears_veto():
    draft = _two_release_draft(
        first_events=[
            _event(
                record_id="rec-1",
                event_id="evt-1",
                ex_date="2026-12-17",
            )
        ],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="AMENDMENT",
                event_id="evt-1",
                ex_date="2026-12-20",
                announced_at="2026-12-18T09:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    prior = {
        HOLDING: readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="VERIFIED",
            checked_through=OPENING,
            warnings=("PRIOR_W",),
        )
    }
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-15",
        prior_checks=prior,
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert row["coverage_outcome_detail"] is None
    assert row["verified_absence"] is True
    assert row["active_event_ids"] == []
    assert row["active_events"] == []
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 2}
    ]
    tag = f"ACTION_SOURCE_VERIFIED:{summary['contract_digest'][:16]}:2"
    assert row["action_check"]["events"] == []
    assert row["action_check"]["revision"] is None
    assert row["action_check"]["cancelled_revision"] is None
    assert row["action_check"]["unsupported_terms"] == []
    assert row["action_check"]["warnings"] == sorted(["PRIOR_W", tag])
    assert row["warnings"] == sorted(["PRIOR_W", tag])


def test_amendment_moving_ex_date_outside_chain_interval_is_rejected():
    draft = _two_release_draft(
        first_events=[_event(record_id="rec-1", event_id="evt-1")],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="AMENDMENT",
                event_id="evt-1",
                ex_date="2027-01-01",
                announced_at="2026-12-18T09:00:00+05:30",
            )
        ],
    )
    _assert_rejected_both_layers(draft, "ACTION_EVENT_OUTSIDE_INTERVAL")


AMENDMENT_ERROR_CASES = [
    pytest.param(
        _two_release_draft(
            first_events=[],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-missing",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_AMENDMENT",
        id="unknown_event_id",
    ),
    pytest.param(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    pages=[
                        _page(
                            [
                                _event(
                                    record_id="rec-1",
                                    record_kind="AMENDMENT",
                                    event_id="evt-1",
                                )
                            ]
                        )
                    ],
                )
            ]
        ),
        "ACTION_AMBIGUOUS_AMENDMENT",
        id="genesis_snapshot_amendment",
    ),
    pytest.param(
        _three_release_draft(
            first=[_event(record_id="rec-1", event_id="evt-1")],
            second=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
            third=[
                _event(
                    record_id="rec-3",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    announced_at="2026-12-18T10:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_AMENDMENT",
        id="amendment_after_cancellation",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    action_type="SPLIT",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMENDMENT_TYPE_CHANGE",
        id="action_type_change",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    isin=SECURITIES[SHORT2].isin,
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_IDENTITY_CHANGE_IN_AMENDMENT",
        id="isin_change",
    ),
    pytest.param(
        _two_release_draft(
            contract=_contract(covered_series=["EQ", "BE"]),
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    series="BE",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_IDENTITY_CHANGE_IN_AMENDMENT",
        id="series_change",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    symbol=SHORT2,
                    isin=SECURITIES[HOLDING].isin,
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_IDENTITY_CHANGE_IN_AMENDMENT",
        id="symbol_change_non_symbol_change_type",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[
                _event(
                    record_id="rec-1",
                    event_id="evt-1",
                    announced_at="2026-12-18T10:00:00+05:30",
                )
            ],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="AMENDMENT",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:59:59+05:30",
                )
            ],
        ),
        "ACTION_BACKDATED_AMENDMENT",
        id="backdated_amendment",
    ),
]


@pytest.mark.parametrize(("draft", "code"), AMENDMENT_ERROR_CASES)
def test_amendment_error_cases_rejected_by_packer_and_verifier(draft, code):
    _assert_rejected_both_layers(draft, code)


def test_amendment_with_equal_announced_at_is_allowed():
    draft = _two_release_draft(
        first_events=[
            _event(
                record_id="rec-1",
                event_id="evt-1",
                announced_at="2026-12-18T10:00:00+05:30",
            )
        ],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="AMENDMENT",
                event_id="evt-1",
                announced_at="2026-12-18T10:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["action_check"]["revision"] == "evt-1:v2"


CANCELLATION_ERROR_CASES = [
    pytest.param(
        _two_release_draft(
            first_events=[],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-missing",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="unknown_event_id",
    ),
    pytest.param(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    pages=[
                        _page(
                            [
                                _event(
                                    record_id="rec-1",
                                    record_kind="CANCELLATION",
                                    event_id="evt-1",
                                )
                            ]
                        )
                    ],
                )
            ]
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="genesis_snapshot_cancellation",
    ),
    pytest.param(
        _three_release_draft(
            first=[_event(record_id="rec-1", event_id="evt-1")],
            second=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
            third=[
                _event(
                    record_id="rec-3",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T10:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="twice_cancelled",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    action_type="SPLIT",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="mismatched_action_type",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    isin=SECURITIES[SHORT2].isin,
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="mismatched_isin",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    symbol=SHORT2,
                    isin=SECURITIES[HOLDING].isin,
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="mismatched_symbol",
    ),
    pytest.param(
        _two_release_draft(
            contract=_contract(covered_series=["EQ", "BE"]),
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    series="BE",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_AMBIGUOUS_CANCELLATION",
        id="mismatched_series",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[
                _event(
                    record_id="rec-1",
                    event_id="evt-1",
                    announced_at="2026-12-18T10:00:00+05:30",
                )
            ],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:59:59+05:30",
                )
            ],
        ),
        "ACTION_BACKDATED_AMENDMENT",
        id="backdated_cancellation",
    ),
]


@pytest.mark.parametrize(("draft", "code"), CANCELLATION_ERROR_CASES)
def test_cancellation_error_cases_rejected_by_packer_and_verifier(draft, code):
    _assert_rejected_both_layers(draft, code)


def test_cancellation_with_equal_announced_at_is_allowed():
    draft = _two_release_draft(
        first_events=[
            _event(
                record_id="rec-1",
                event_id="evt-1",
                announced_at="2026-12-18T10:00:00+05:30",
            )
        ],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="CANCELLATION",
                event_id="evt-1",
                announced_at="2026-12-18T10:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "RECONCILED_EVENT"
    assert row["verified_absence"] is True
    assert row["cancelled_event_ids"] == ["evt-1"]
    assert row["revision_history"] == [
        {"event_id": "evt-1", "record_count": 2, "final_version": 1}
    ]


DUP_EVENT_CASES = [
    pytest.param(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    pages=[
                        _page(
                            [
                                _event(record_id="rec-1", event_id="evt-1"),
                                _event(
                                    record_id="rec-2",
                                    event_id="evt-1",
                                    announced_at="2026-12-18T09:00:00+05:30",
                                ),
                            ]
                        )
                    ],
                )
            ]
        ),
        "ACTION_DUPLICATE_EVENT",
        id="two_new_same_event_same_release",
    ),
    pytest.param(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        ),
        "ACTION_DUPLICATE_EVENT",
        id="new_reuses_active_event_id",
    ),
    pytest.param(
        _three_release_draft(
            first=[_event(record_id="rec-1", event_id="evt-1")],
            second=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
            third=[
                _event(
                    record_id="rec-3",
                    event_id="evt-1",
                    announced_at="2026-12-18T10:00:00+05:30",
                )
            ],
        ),
        "ACTION_DUPLICATE_EVENT",
        id="new_reuses_cancelled_event_id",
    ),
]


@pytest.mark.parametrize(("draft", "code"), DUP_EVENT_CASES)
def test_duplicate_event_id_cases_rejected_by_packer_and_verifier(draft, code):
    _assert_rejected_both_layers(draft, code)


def test_two_new_events_same_key_conflict_vetoes_with_both_descriptors():
    draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[
                    _page(
                        [
                            _event(record_id="rec-1", event_id="evt-1"),
                            _event(
                                record_id="rec-2",
                                event_id="evt-2",
                                announced_at="2026-12-18T09:00:00+05:30",
                            ),
                        ]
                    )
                ],
            )
        ]
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_CONFLICTING_EVENTS",
        "KNOWN_CORPORATE_ACTION",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "CONFLICTING_EVENTS"
    assert row["verified_absence"] is False
    assert row["active_event_ids"] == ["evt-1", "evt-2"]
    assert len(row["active_events"]) == 2
    terms_hash = _sha({"dividend_per_share": "5.00"})[:16]
    assert row["action_check"]["events"] == sorted(
        [
            f"evt-1:DIVIDEND:2026-12-18:{terms_hash}",
            f"evt-2:DIVIDEND:2026-12-18:{terms_hash}",
        ]
    )
    assert row["action_check"]["revision"] is None
    assert row["action_check"]["unsupported_terms"] == []


def test_conflict_across_releases_is_detected():
    draft = _two_release_draft(
        first_events=[_event(record_id="rec-1", event_id="evt-1")],
        second_events=[
            _event(
                record_id="rec-2",
                event_id="evt-2",
                announced_at="2026-12-18T09:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["blockers"] == [
        "ACTION_CONFLICTING_EVENTS",
        "KNOWN_CORPORATE_ACTION",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "CONFLICTING_EVENTS"
    assert row["active_event_ids"] == ["evt-1", "evt-2"]


NON_CONFLICT_EVENT_CASES = [
    pytest.param(
        [
            _event(record_id="rec-1", event_id="evt-1", action_type="DIVIDEND"),
            _event(
                record_id="rec-2",
                event_id="evt-2",
                action_type="SPLIT",
                announced_at="2026-12-18T09:00:00+05:30",
            ),
        ],
        (HOLDING,),
        None,
        ["KNOWN_CORPORATE_ACTION"],
        id="different_action_type_same_date",
    ),
    pytest.param(
        [
            _event(
                record_id="rec-1",
                event_id="evt-1",
                action_type="DIVIDEND",
                ex_date="2026-12-17",
            ),
            _event(
                record_id="rec-2",
                event_id="evt-2",
                action_type="DIVIDEND",
                ex_date="2026-12-18",
                announced_at="2026-12-18T09:00:00+05:30",
            ),
        ],
        (HOLDING,),
        "2026-12-17",
        ["KNOWN_CORPORATE_ACTION"],
        id="different_ex_date_same_type",
    ),
    pytest.param(
        [
            _event(record_id="rec-1", event_id="evt-1"),
            _event(
                record_id="rec-2",
                event_id="evt-2",
                symbol=SHORT2,
                isin=SECURITIES[SHORT2].isin,
                announced_at="2026-12-18T09:00:00+05:30",
            ),
        ],
        (HOLDING, SHORT2),
        None,
        ["KNOWN_CORPORATE_ACTION"],
        id="different_isin_same_date_type",
    ),
]


@pytest.mark.parametrize(
    ("events", "required_symbols", "coverage_from", "expected_blockers"),
    NON_CONFLICT_EVENT_CASES,
)
def test_non_conflicting_active_events_do_not_set_conflict_blocker(
    events, required_symbols, coverage_from, expected_blockers
):
    draft = _draft(releases=[_draft_release(release_seq=1, pages=[_page(events)])])
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(
        bundle,
        required_symbols=required_symbols,
        coverage_from=coverage_from,
    )
    _assert_summary_invariants(summary)
    assert summary["blockers"] == expected_blockers
    for sym in required_symbols:
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "KNOWN_ACTION"
        assert row["coverage_outcome_detail"] == "ACTIVE_EVENTS"
        assert row["verified_absence"] is False
    assert summary["counts"]["KNOWN_ACTION"] == len(required_symbols)


@pytest.mark.parametrize(
    ("event_kwargs", "expected_unsupported"),
    [
        (
            {"action_type": "ODD_LOT_SCHEME"},
            ["UNSUPPORTED_ACTION_TYPE:ODD_LOT_SCHEME"],
        ),
        (
            {"unsupported_terms": ["MANUAL_APPROVAL", "FRACTIONAL_ENTITLEMENT"]},
            ["FRACTIONAL_ENTITLEMENT", "MANUAL_APPROVAL"],
        ),
        ({"terms_complete": False}, ["TERMS_INCOMPLETE"]),
        (
            {
                "action_type": "ODD_LOT_SCHEME",
                "unsupported_terms": ["FRACTIONAL_ENTITLEMENT"],
                "terms_complete": False,
            },
            [
                "FRACTIONAL_ENTITLEMENT",
                "TERMS_INCOMPLETE",
                "UNSUPPORTED_ACTION_TYPE:ODD_LOT_SCHEME",
            ],
        ),
    ],
)
def test_unsupported_active_terms_or_unknown_action_type_veto(
    event_kwargs, expected_unsupported
):
    draft = _draft_with_event(_event(**event_kwargs))
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == [
        "ACTION_UNSUPPORTED_TERMS",
        "KNOWN_CORPORATE_ACTION",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["coverage_outcome_detail"] == "UNSUPPORTED_TERMS"
    assert row["verified_absence"] is False
    assert row["unsupported_terms"] == expected_unsupported
    assert row["action_check"]["unsupported_terms"] == expected_unsupported
    assert row["action_check"]["events"]


def test_unsupported_terms_on_cancelled_event_reconciles_without_unsupported_blocker():
    draft = _two_release_draft(
        first_events=[
            _event(
                record_id="rec-1",
                event_id="evt-1",
                action_type="ODD_LOT_SCHEME",
                unsupported_terms=["FRACTIONAL_ENTITLEMENT"],
                terms_complete=False,
            )
        ],
        second_events=[
            _event(
                record_id="rec-2",
                record_kind="CANCELLATION",
                event_id="evt-1",
                action_type="ODD_LOT_SCHEME",
                announced_at="2026-12-18T09:00:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "RECONCILED_EVENT"
    assert row["coverage_outcome_detail"] == "RESOLVED_CANCELLATION"
    assert row["verified_absence"] is True
    assert row["unsupported_terms"] == []
    assert row["action_check"]["unsupported_terms"] == []
    assert row["cancelled_event_ids"] == ["evt-1"]


def test_unsupported_event_outside_window_does_not_veto():
    draft = _draft_with_event(
        _event(
            action_type="ODD_LOT_SCHEME",
            ex_date="2026-12-20",
            unsupported_terms=["FRACTIONAL_ENTITLEMENT"],
            terms_complete=False,
        )
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert row["verified_absence"] is True
    assert row["unsupported_terms"] == []
    assert row["action_check"]["unsupported_terms"] == []


def _terms_at_serialized_size(target_bytes):
    terms = {f"k{index:02d}": "" for index in range(16)}
    base_size = len(
        json.dumps(
            terms,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )
    remaining = target_bytes - base_size
    for index in range(16):
        if remaining <= 0:
            break
        take = min(512, remaining)
        terms[f"k{index:02d}"] = "a" * take
        remaining -= take
    assert remaining == 0
    assert (
        len(
            json.dumps(
                terms,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        == target_bytes
    )
    return terms


TERMS_INVALID_CASES = [
    ({}, "ACTION_TERMS_INVALID"),
    ([], "ACTION_TERMS_INVALID"),
    ("x", "ACTION_TERMS_INVALID"),
    (None, "ACTION_TERMS_INVALID"),
    (1, "ACTION_TERMS_INVALID"),
    ({"a": [1]}, "ACTION_TERMS_INVALID"),
    ({"a": {"nested": 1}}, "ACTION_TERMS_INVALID"),
    ({"a": "x" * 513}, "ACTION_TERMS_INVALID"),
    ({"k" * 65: "v"}, "ACTION_TERMS_INVALID"),
    ({"": "v"}, "ACTION_TERMS_INVALID"),
    ({f"k{index:02d}": "v" for index in range(65)}, "ACTION_TERMS_INVALID"),
]


@pytest.mark.parametrize(("terms", "code"), TERMS_INVALID_CASES)
def test_invalid_terms_shapes_rejected_by_packer_and_verifier(terms, code):
    draft = _draft_with_event(_event(terms=terms))
    _assert_rejected_both_layers(draft, code)


def test_terms_size_boundary_8192_accepted_and_8193_rejected():
    ok_terms = _terms_at_serialized_size(8192)
    ok_draft = _draft_with_event(_event(terms=ok_terms))
    bundle = readiness.build_action_coverage_bundle(ok_draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    over_terms = _terms_at_serialized_size(8193)
    over_draft = _draft_with_event(_event(terms=over_terms))
    _assert_rejected_both_layers(over_draft, "ACTION_TERMS_INVALID")


def test_terms_valid_scalar_values_are_accepted():
    terms = {"flag": True, "count": 1, "ratio": 1.5, "nothing": None, "text": "ok"}
    draft = _draft_with_event(_event(terms=terms))
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "KNOWN_ACTION"
    assert summary["per_symbol"][HOLDING]["unsupported_terms"] == []


def test_non_string_terms_key_is_rejected_by_verifier():
    draft = _draft_with_event(_event(terms={1: "x"}))
    packed = _pack_for_verifier(draft)
    summary = _verify(packed, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_TERMS_INVALID")


@pytest.mark.parametrize(
    "value",
    [
        ["a", "a"],
        [1],
        "x",
        [""],
        [" "],
        [" a"],
        ["a "],
        ["x" * 129],
        ["x"] * 33,
        None,
        {"a": 1},
    ],
)
def test_unsupported_terms_invalid_shapes(value):
    _assert_rejected_both_layers(
        _draft_with_event(_event(unsupported_terms=value)),
        "ACTION_EVENT_FIELD_INVALID",
    )


@pytest.mark.parametrize("value", [1, "true", None, 0, "false"])
def test_terms_complete_non_bool_is_invalid(value):
    _assert_rejected_both_layers(
        _draft_with_event(_event(terms_complete=value)),
        "ACTION_EVENT_FIELD_INVALID",
    )


@pytest.mark.parametrize("field", ["record_id", "event_id"])
@pytest.mark.parametrize("value", ["", " ", " x", "x ", "x" * 129, None, 1, [], {}])
def test_record_and_event_id_token_errors(field, value):
    event = _event()
    event[field] = value
    _assert_rejected_both_layers(_draft_with_event(event), "ACTION_EVENT_FIELD_INVALID")


@pytest.mark.parametrize("value", ["", "x" * 65, None, 1, [], {}])
def test_action_type_invalid_values(value):
    _assert_rejected_both_layers(
        _draft_with_event(_event(action_type=value)),
        "ACTION_EVENT_FIELD_INVALID",
    )


@pytest.mark.parametrize("value", [None, "new", "DELETE", "", 1, [], {}, "NEW "])
def test_record_kind_invalid_values(value):
    _assert_rejected_both_layers(
        _draft_with_event(_event(record_kind=value)),
        "ACTION_RECORD_KIND_INVALID",
    )


@pytest.mark.parametrize(
    "path",
    [
        ("releases", 0, "pages", 0, "events", 0, "extra"),
        ("releases", 0, "pages", 0, "events", 0, "record_id"),
    ],
)
def test_event_key_set_errors(path):
    value = "x" if path[-1] == "extra" else DELETE
    draft = _mutate(_draft_with_event(), path, value)
    _assert_rejected_both_layers(draft, "ACTION_EVENT_KEYS_INVALID")


@pytest.mark.parametrize("row", [None, "row", 1, []])
def test_non_dict_event_row_is_event_keys_invalid(row):
    draft = _mutate(_draft_with_event(), ("releases", 0, "pages", 0, "events"), [row])
    _assert_rejected_both_layers(draft, "ACTION_EVENT_KEYS_INVALID")


# ---------------------------------------------------------------------------
# 8. Watermarks, delays, stale data, license, contract validity, point-in-time
# ---------------------------------------------------------------------------


RELEASE_ENVELOPE_ERRORS = [
    (("releases", 0, "release_seq"), 0, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_seq"), 2, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_seq"), -1, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_seq"), True, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_seq"), 1.0, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_seq"), "1", "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_seq"), None, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 0, "release_kind"), "DELTA", "ACTION_RELEASE_KIND_INVALID"),
    (("releases", 0, "release_kind"), "SNAPSHOT ", "ACTION_RELEASE_KIND_INVALID"),
    (("releases", 0, "release_kind"), "snapshot", "ACTION_RELEASE_KIND_INVALID"),
    (("releases", 0, "release_kind"), None, "ACTION_RELEASE_KIND_INVALID"),
    (("releases", 0, "release_kind"), 1, "ACTION_RELEASE_KIND_INVALID"),
    (
        ("releases", 0, "since_watermark"),
        "2026-12-18T15:30:00+05:30",
        "ACTION_RELEASE_CHAIN_MISMATCH",
    ),
    (
        ("releases", 0, "since_watermark"),
        "x",
        "ACTION_RELEASE_CHAIN_MISMATCH",
    ),
    (
        ("releases", 0, "effective_from"),
        "2026-13-01",
        "ACTION_RELEASE_DATE_INVALID",
    ),
    (("releases", 0, "effective_from"), "2026-1-1", "ACTION_RELEASE_DATE_INVALID"),
    (
        ("releases", 0, "effective_from"),
        "2026-12-18T00:00:00+05:30",
        "ACTION_RELEASE_DATE_INVALID",
    ),
    (("releases", 0, "effective_from"), "", "ACTION_RELEASE_DATE_INVALID"),
    (("releases", 0, "effective_from"), None, "ACTION_RELEASE_DATE_INVALID"),
    (("releases", 0, "effective_from"), 1, "ACTION_RELEASE_DATE_INVALID"),
    (
        ("releases", 0, "effective_through"),
        "2026-13-01",
        "ACTION_RELEASE_DATE_INVALID",
    ),
    (("releases", 0, "effective_through"), "2026-1-1", "ACTION_RELEASE_DATE_INVALID"),
    (("releases", 0, "effective_through"), None, "ACTION_RELEASE_DATE_INVALID"),
    (
        ("releases", 0, "effective_through"),
        1,
        "ACTION_RELEASE_DATE_INVALID",
    ),
]


@pytest.mark.parametrize(("path", "value", "code"), RELEASE_ENVELOPE_ERRORS)
def test_release_envelope_errors_rejected_by_packer_and_verifier(path, value, code):
    draft = _mutate(_draft_with_event(), path, value)
    _assert_rejected_both_layers(draft, code)


def test_effective_interval_invalid_order_rejected_by_packer_and_verifier():
    draft = _draft_with_event(
        effective_from="2026-12-31", effective_through="2026-12-01"
    )
    _assert_rejected_both_layers(draft, "ACTION_EFFECTIVE_INTERVAL_INVALID")


@pytest.mark.parametrize(
    "second_kwargs",
    [
        {"effective_from": "2026-12-02"},
        {"effective_through": "2027-01-01"},
        {"effective_from": "2026-12-02", "effective_through": "2026-12-30"},
    ],
)
def test_effective_interval_changed_across_releases_rejected(second_kwargs):
    draft = _two_release_draft(second_kwargs=second_kwargs)
    _assert_rejected_both_layers(draft, "ACTION_EFFECTIVE_INTERVAL_CHANGED")


RELEASE_TIME_ORDER_CASES = [
    pytest.param(
        {
            "watermark": "2026-12-18T15:32:00+05:30",
            "issued_at": "2026-12-18T15:31:00+05:30",
            "published_at": "2026-12-18T15:33:00+05:30",
            "retrieved_at": "2026-12-18T15:34:00+05:30",
        },
        id="watermark_after_issued",
    ),
    pytest.param(
        {
            "watermark": "2026-12-18T15:30:00+05:30",
            "issued_at": "2026-12-18T15:33:00+05:30",
            "published_at": "2026-12-18T15:32:00+05:30",
            "retrieved_at": "2026-12-18T15:34:00+05:30",
        },
        id="issued_after_published",
    ),
    pytest.param(
        {
            "watermark": "2026-12-18T15:30:00+05:30",
            "issued_at": "2026-12-18T15:31:00+05:30",
            "published_at": "2026-12-18T15:34:00+05:30",
            "retrieved_at": "2026-12-18T15:33:00+05:30",
        },
        id="published_after_retrieved",
    ),
]


@pytest.mark.parametrize("release_kwargs", RELEASE_TIME_ORDER_CASES)
def test_release_timestamp_order_errors_rejected_by_packer_and_verifier(
    release_kwargs,
):
    draft = _draft_with_event(**release_kwargs)
    _assert_rejected_both_layers(draft, "ACTION_RELEASE_TIME_ORDER_INVALID")


@pytest.mark.parametrize(
    "field", ["watermark", "issued_at", "published_at", "retrieved_at"]
)
@pytest.mark.parametrize("value", ["not-a-time", "2026-12-18T15:30:00", "", None, 1])
def test_release_timestamp_parse_errors_packer_and_verifier_prefix(field, value):
    draft = _mutate(_draft_with_event(), ("releases", 0, field), value)
    assert (
        _expect_error_code(readiness.build_action_coverage_bundle, draft)
        == "ACTION_RELEASE_TIME_INVALID"
    )
    summary = _verify(_pack_for_verifier(draft), required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_RELEASE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["release_count_total"] == 1
    assert summary["releases_applied"] == 0
    assert summary["excluded_after_cutoff"] == 1
    assert summary["last_applied_release_seq"] is None
    assert summary["last_watermark"] is None
    assert summary["last_release_sha256"] is None
    assert summary["effective_from"] is None
    assert summary["effective_through"] is None
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_RELEASE_MISSING"
    assert row["action_check"] is None
    assert summary["counts"]["FAILED_LOOKUP"] == 1


RELEASE_SEQ2_ERRORS = [
    (("releases", 1, "release_seq"), 1, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 1, "release_seq"), 3, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 1, "release_seq"), True, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 1, "release_seq"), 2.0, "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 1, "release_seq"), "2", "ACTION_RELEASE_SEQUENCE_INVALID"),
    (("releases", 1, "release_kind"), "SNAPSHOT", "ACTION_RELEASE_KIND_INVALID"),
    (("releases", 1, "release_kind"), None, "ACTION_RELEASE_KIND_INVALID"),
    (("releases", 1, "release_kind"), "DELTA ", "ACTION_RELEASE_KIND_INVALID"),
    (
        ("releases", 1, "since_watermark"),
        "2026-12-18T15:00:00+05:30",
        "ACTION_WATERMARK_GAP",
    ),
    (
        ("releases", 1, "since_watermark"),
        None,
        "ACTION_RELEASE_TIME_INVALID",
    ),
    (
        ("releases", 1, "since_watermark"),
        "not-a-time",
        "ACTION_RELEASE_TIME_INVALID",
    ),
    (
        ("releases", 1, "since_watermark"),
        "2026-12-18T15:30:00",
        "ACTION_RELEASE_TIME_INVALID",
    ),
    (
        ("releases", 1, "watermark"),
        "2026-12-18T15:30:00+05:30",
        "ACTION_WATERMARK_REGRESSION",
    ),
    (
        ("releases", 1, "watermark"),
        "2026-12-18T15:29:00+05:30",
        "ACTION_WATERMARK_REGRESSION",
    ),
]


@pytest.mark.parametrize(("path", "value", "code"), RELEASE_SEQ2_ERRORS)
def test_seq2_envelope_errors_rejected_by_packer_and_verifier(path, value, code):
    draft = _mutate(_two_release_draft(), path, value)
    if path[-1] != "watermark":
        _assert_rejected_both_layers(draft, code)
        return
    if value.endswith("15:30:00+05:30"):
        _assert_rejected_both_layers(draft, code)
        return
    draft = _mutate(
        draft,
        ("releases", 1, "issued_at"),
        "2026-12-18T15:32:00+05:30",
    )
    draft = _mutate(
        draft,
        ("releases", 1, "published_at"),
        "2026-12-18T15:33:00+05:30",
    )
    draft = _mutate(
        draft,
        ("releases", 1, "retrieved_at"),
        "2026-12-18T15:34:00+05:30",
    )
    _assert_rejected_both_layers(draft, code)


def test_seq2_watermark_regression_with_later_publication_order():
    draft = _two_release_draft(
        first_kwargs={
            "watermark": "2026-12-18T15:20:00+05:30",
            "issued_at": "2026-12-18T15:21:00+05:30",
            "published_at": "2026-12-18T15:22:00+05:30",
            "retrieved_at": "2026-12-18T15:23:00+05:30",
        },
        second_kwargs={
            "since_watermark": "2026-12-18T15:20:00+05:30",
            "watermark": "2026-12-18T15:20:00+05:30",
            "issued_at": "2026-12-18T15:24:00+05:30",
            "published_at": "2026-12-18T15:25:00+05:30",
            "retrieved_at": "2026-12-18T15:26:00+05:30",
        },
    )
    _assert_rejected_both_layers(draft, "ACTION_WATERMARK_REGRESSION")


def test_seq2_since_watermark_same_instant_different_offset_is_accepted():
    draft = _two_release_draft(
        first_kwargs={
            "watermark": "2026-12-18T15:30:00+05:30",
            "issued_at": "2026-12-18T15:31:00+05:30",
            "published_at": "2026-12-18T15:32:00+05:30",
            "retrieved_at": "2026-12-18T15:33:00+05:30",
        },
        second_kwargs={
            "since_watermark": "2026-12-18T10:00:00+00:00",
            "watermark": "2026-12-18T15:45:00+05:30",
            "issued_at": "2026-12-18T15:46:00+05:30",
            "published_at": "2026-12-18T15:47:00+05:30",
            "retrieved_at": "2026-12-18T15:48:00+05:30",
        },
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING])
    assert summary["releases_applied"] == 2


def test_seq2_published_time_regression_is_release_order_invalid():
    draft = _two_release_draft(
        first_kwargs={
            "watermark": "2026-12-18T09:00:00+05:30",
            "issued_at": "2026-12-18T09:01:00+05:30",
            "published_at": "2026-12-18T09:50:00+05:30",
            "retrieved_at": "2026-12-18T09:55:00+05:30",
        },
        second_kwargs={
            "since_watermark": "2026-12-18T09:00:00+05:30",
            "watermark": "2026-12-18T09:30:00+05:30",
            "issued_at": "2026-12-18T09:31:00+05:30",
            "published_at": "2026-12-18T09:40:00+05:30",
            "retrieved_at": "2026-12-18T09:50:00+05:30",
        },
    )
    _assert_rejected_both_layers(draft, "ACTION_RELEASE_ORDER_INVALID")


def test_seq2_retrieved_time_regression_is_release_order_invalid():
    draft = _two_release_draft(
        first_kwargs={
            "watermark": "2026-12-18T09:00:00+05:30",
            "issued_at": "2026-12-18T09:01:00+05:30",
            "published_at": "2026-12-18T09:05:00+05:30",
            "retrieved_at": "2026-12-18T09:55:00+05:30",
        },
        second_kwargs={
            "since_watermark": "2026-12-18T09:00:00+05:30",
            "watermark": "2026-12-18T09:30:00+05:30",
            "issued_at": "2026-12-18T09:31:00+05:30",
            "published_at": "2026-12-18T09:40:00+05:30",
            "retrieved_at": "2026-12-18T09:50:00+05:30",
        },
    )
    _assert_rejected_both_layers(draft, "ACTION_RELEASE_ORDER_INVALID")


def test_publication_lag_boundary_and_exceeded():
    zero_lag_ok = _draft_with_event(
        contract=_contract(max_publication_lag_seconds=0),
        watermark="2026-12-18T15:30:00+05:30",
        issued_at="2026-12-18T15:30:00+05:30",
        published_at="2026-12-18T15:30:00+05:30",
        retrieved_at="2026-12-18T15:30:00+05:30",
    )
    summary = _verify(
        readiness.build_action_coverage_bundle(zero_lag_ok),
        required_symbols=(HOLDING,),
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]

    zero_lag_bad = _mutate(
        zero_lag_ok,
        ("releases", 0, "issued_at"),
        "2026-12-18T15:30:00+05:30",
    )
    zero_lag_bad = _mutate(
        zero_lag_bad,
        ("releases", 0, "published_at"),
        "2026-12-18T15:30:01+05:30",
    )
    zero_lag_bad = _mutate(
        zero_lag_bad,
        ("releases", 0, "retrieved_at"),
        "2026-12-18T15:30:02+05:30",
    )
    _assert_rejected_both_layers(zero_lag_bad, "ACTION_RELEASE_DELAYED")

    boundary_ok = _draft_with_event(
        watermark="2026-12-18T15:00:00+05:30",
        issued_at="2026-12-18T15:00:00+05:30",
        published_at="2026-12-18T16:00:00+05:30",
        retrieved_at="2026-12-18T16:00:00+05:30",
    )
    bundle = readiness.build_action_coverage_bundle(boundary_ok)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]

    boundary_bad = _draft_with_event(
        watermark="2026-12-18T14:59:59+05:30",
        issued_at="2026-12-18T14:59:59+05:30",
        published_at="2026-12-18T16:00:00+05:30",
        retrieved_at="2026-12-18T16:00:00+05:30",
    )
    _assert_rejected_both_layers(boundary_bad, "ACTION_RELEASE_DELAYED")


def test_chain_linkage_mutations_in_packed_bundle():
    single = readiness.build_action_coverage_bundle(_zero_event_draft())
    for value in ["a" * 64, "A" * 64, "0" * 64, 1, ""]:
        mutated = _mutate(single, ("releases", 0, "previous_release_sha256"), value)
        summary = _verify(mutated, required_symbols=(HOLDING,))
        _assert_summary_invariants(summary)
        _assert_structural_error(summary, "ACTION_RELEASE_CHAIN_MISMATCH")
    two = readiness.build_action_coverage_bundle(_two_release_draft())
    for value in ["0" * 64, "A" * 64, "a" * 63, None, 1, ""]:
        mutated = _mutate(two, ("releases", 1, "previous_release_sha256"), value)
        summary = _verify(mutated, required_symbols=(HOLDING,))
        _assert_summary_invariants(summary)
        _assert_structural_error(summary, "ACTION_RELEASE_CHAIN_MISMATCH")


def test_release_digest_change_breaks_next_release_chain_linkage():
    bundle = readiness.build_action_coverage_bundle(_two_release_draft())
    mutated = _mutate(
        bundle,
        ("releases", 0, "provenance_receipt"),
        "synthetic-provenance-receipt-changed",
    )
    assert _sha(mutated["releases"][0]) != _sha(bundle["releases"][0])
    assert mutated["releases"][1]["previous_release_sha256"] == _sha(
        bundle["releases"][0]
    )
    assert mutated["releases"][1]["previous_release_sha256"] != _sha(
        mutated["releases"][0]
    )
    summary = _verify(mutated, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_RELEASE_CHAIN_MISMATCH")


def test_new_event_ex_date_outside_release_interval_is_rejected():
    draft = _draft_with_event(_event(ex_date="2027-01-02"))
    _assert_rejected_both_layers(draft, "ACTION_EVENT_OUTSIDE_INTERVAL")


def test_injected_previous_release_hash_in_draft_is_keys_invalid():
    draft = _mutate(
        _mutate(
            _draft_with_event(),
            ("releases", 0, "previous_release_sha256"),
            "a" * 64,
        ),
        ("releases", 0, "unexpected_extra_key"),
        "x",
    )
    _assert_rejected_both_layers(draft, "ACTION_RELEASE_KEYS_INVALID")


@pytest.mark.parametrize(
    "draft_factory",
    [
        lambda: _draft(releases=[]),
        lambda: _draft(releases="x"),
        lambda: {**_draft(), "releases": None},
        lambda: _draft(releases=[_draft_release(release_seq=1)] * 65),
    ],
)
def test_release_list_sequence_errors_for_packer_and_verifier(draft_factory):
    draft = draft_factory()
    assert (
        _expect_error_code(readiness.build_action_coverage_bundle, draft)
        == "ACTION_RELEASE_SEQUENCE_INVALID"
    )
    packed = _pack_for_verifier(draft)
    summary = _verify(packed, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_RELEASE_SEQUENCE_INVALID")


def test_too_many_releases_in_packed_bundle_is_sequence_invalid():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    mutated = _mutate(bundle, ("releases",), bundle["releases"] * 65)
    summary = _verify(mutated, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_RELEASE_SEQUENCE_INVALID")


@pytest.mark.parametrize("value", [[], "x", 1, 1.5, True, False, 0, -1])
def test_non_mapping_bundle_is_schema_invalid(value):
    summary = _verify(value, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_SCHEMA_INVALID",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_SCHEMA_INVALID"
    assert row["action_check"] is None
    assert summary["all_required_absence"] is False


@pytest.mark.parametrize(
    "bundle",
    [
        {"schema": COVERAGE_SCHEMA, "contract": _contract()},
        {
            "schema": COVERAGE_SCHEMA,
            "contract": _contract(),
            "releases": [],
            "extra": True,
        },
        {
            "schema": "rotation4-action-coverage@v2",
            "contract": _contract(),
            "releases": [],
        },
    ],
)
def test_bundle_schema_keys_or_schema_value_invalid(bundle):
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_SCHEMA_INVALID",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "FAILED_LOOKUP"
    assert summary["per_symbol"][HOLDING]["action_check"] is None


@pytest.mark.parametrize(
    ("request_time", "release_kwargs", "contract_overrides"),
    [
        pytest.param(
            REQUEST_TIME,
            {},
            {},
            id="fresh_default",
        ),
        pytest.param(
            datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            {
                "watermark": "2026-12-18T15:00:00+05:30",
                "issued_at": "2026-12-18T15:00:00+05:30",
                "published_at": "2026-12-18T16:00:00+05:30",
                "retrieved_at": "2026-12-18T16:00:00+05:30",
            },
            {},
            id="age_equal_max",
        ),
        pytest.param(
            datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            {
                "watermark": "2026-12-18T14:59:59+05:30",
                "issued_at": "2026-12-18T14:59:59+05:30",
                "published_at": "2026-12-18T15:00:00+05:30",
                "retrieved_at": "2026-12-18T15:00:00+05:30",
            },
            {},
            id="age_one_over_max",
        ),
        pytest.param(
            datetime(2026, 12, 18, 0, 30, tzinfo=IST),
            {
                "watermark": "2026-12-17T23:45:00+05:30",
                "issued_at": "2026-12-17T23:45:00+05:30",
                "published_at": "2026-12-17T23:46:00+05:30",
                "retrieved_at": "2026-12-17T23:47:00+05:30",
            },
            {"issued_at": "2026-12-17T09:00:00+05:30"},
            id="yesterday_ist_date_within_age",
        ),
        pytest.param(
            datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            {
                "watermark": "2026-12-18T09:30:00+00:00",
                "issued_at": "2026-12-18T15:01:00+05:30",
                "published_at": "2026-12-18T15:02:00+05:30",
                "retrieved_at": "2026-12-18T15:03:00+05:30",
            },
            {},
            id="different_offset_same_ist_date_fresh",
        ),
    ],
)
def test_watermark_freshness_same_ist_date_and_age_boundaries(
    request_time, release_kwargs, contract_overrides
):
    draft = _draft(
        contract=_contract(**contract_overrides),
        releases=[_draft_release(release_seq=1, **release_kwargs)],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,), request_time=request_time)
    _assert_summary_invariants(summary)
    if release_kwargs.get("watermark", "").startswith("2026-12-17") or (
        release_kwargs.get("watermark") == "2026-12-18T14:59:59+05:30"
    ):
        _assert_chain_error(
            summary,
            ["ACTION_COVERAGE_STALE"],
            applied=1,
            bundle=bundle,
        )
        assert (
            summary["per_symbol"][HOLDING]["coverage_outcome_detail"]
            == "ACTION_COVERAGE_STALE"
        )
    else:
        _assert_verified_absence(summary, [HOLDING])


def test_custom_watermark_max_age_boundaries():
    contract = _contract(watermark_max_age_seconds=60)
    ok_draft = _draft(
        contract=contract,
        releases=[
            _draft_release(
                release_seq=1,
                watermark="2026-12-18T15:30:00+05:30",
                issued_at="2026-12-18T15:30:00+05:30",
                published_at="2026-12-18T15:30:00+05:30",
                retrieved_at="2026-12-18T15:31:00+05:30",
            )
        ],
    )
    ok_bundle = readiness.build_action_coverage_bundle(ok_draft)
    ok_summary = _verify(
        ok_bundle,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 15, 31, 0, tzinfo=IST),
    )
    _assert_summary_invariants(ok_summary)
    _assert_verified_absence(ok_summary, [HOLDING])

    stale_draft = _draft(
        contract=contract,
        releases=[
            _draft_release(
                release_seq=1,
                watermark="2026-12-18T15:30:00+05:30",
                issued_at="2026-12-18T15:30:00+05:30",
                published_at="2026-12-18T15:30:00+05:30",
                retrieved_at="2026-12-18T15:31:01+05:30",
            )
        ],
    )
    stale_bundle = readiness.build_action_coverage_bundle(stale_draft)
    stale_summary = _verify(
        stale_bundle,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 15, 31, 1, tzinfo=IST),
    )
    _assert_summary_invariants(stale_summary)
    _assert_chain_error(
        stale_summary,
        ["ACTION_COVERAGE_STALE"],
        applied=1,
        bundle=stale_bundle,
    )


def test_chain_level_failures_are_collected_together():
    contract = _contract(
        valid_through="2026-12-17",
        issued_at="2026-12-18T16:01:00+05:30",
    )
    license_doc = contract["license"]
    license_doc["valid_through"] = "2026-12-17"
    draft = _draft(
        contract=contract,
        releases=[
            _draft_release(
                release_seq=1,
                effective_from="2026-12-17",
                effective_through="2026-12-17",
                watermark="2026-12-18T11:00:00+05:30",
                issued_at="2026-12-18T11:01:00+05:30",
                published_at="2026-12-18T11:02:00+05:30",
                retrieved_at="2026-12-18T11:03:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    expected_codes = [
        "ACTION_CONTRACT_EXPIRED",
        "ACTION_CONTRACT_ISSUED_AFTER_CUTOFF",
        "ACTION_COVERAGE_INTERVAL_INCOMPLETE",
        "ACTION_COVERAGE_STALE",
        "ACTION_LICENSE_EXPIRED",
        "ACTION_LICENSE_INVALID_AT_RETRIEVAL",
    ]
    _assert_chain_error(summary, expected_codes, applied=1, bundle=bundle)
    detail = summary["per_symbol"][HOLDING]["coverage_outcome_detail"]
    assert detail == "ACTION_CONTRACT_EXPIRED"


def test_contract_and_license_not_yet_valid_collected_together():
    license_doc = _contract()["license"]
    license_doc["valid_from"] = "2026-12-19"
    contract = _contract(valid_from="2026-12-19", license=license_doc)
    draft = _draft(contract=contract, releases=[_draft_release(release_seq=1)])
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        [
            "ACTION_CONTRACT_NOT_YET_VALID",
            "ACTION_LICENSE_INVALID_AT_RETRIEVAL",
            "ACTION_LICENSE_NOT_YET_VALID",
        ],
        applied=1,
        bundle=bundle,
    )


def test_license_retrieval_date_invalidity_collected_with_stale():
    contract = _contract()
    contract["license"]["valid_from"] = "2026-12-18"
    draft = _draft(
        contract=contract,
        releases=[
            _draft_release(
                release_seq=1,
                watermark="2026-12-17T15:00:00+05:30",
                issued_at="2026-12-17T15:00:00+05:30",
                published_at="2026-12-17T15:01:00+05:30",
                retrieved_at="2026-12-17T15:02:00+05:30",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        [
            "ACTION_COVERAGE_STALE",
            "ACTION_LICENSE_INVALID_AT_RETRIEVAL",
        ],
        applied=1,
        bundle=bundle,
    )


def test_contract_and_license_date_boundaries_are_inclusive():
    contract = _contract(
        valid_from="2026-12-18",
        valid_through="2026-12-18",
        issued_at="2026-12-18T16:00:00+05:30",
    )
    contract["license"]["valid_from"] = "2026-12-18"
    contract["license"]["valid_through"] = "2026-12-18"
    draft = _draft(contract=contract, releases=[_draft_release(release_seq=1)])
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING])


def test_contract_and_license_expired_boundaries():
    contract_expired = _contract(valid_through="2026-12-17")
    bundle_expired = readiness.build_action_coverage_bundle(
        _draft(contract=contract_expired)
    )
    summary = _verify(bundle_expired, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        ["ACTION_CONTRACT_EXPIRED"],
        applied=1,
        bundle=bundle_expired,
    )

    license_expired = _contract()
    license_expired["license"]["valid_through"] = "2026-12-17"
    bundle_license = readiness.build_action_coverage_bundle(
        _draft(contract=license_expired)
    )
    summary = _verify(bundle_license, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        [
            "ACTION_LICENSE_EXPIRED",
            "ACTION_LICENSE_INVALID_AT_RETRIEVAL",
        ],
        applied=1,
        bundle=bundle_license,
    )

    issued_after = _contract(issued_at="2026-12-18T16:00:01+05:30")
    bundle_issued = readiness.build_action_coverage_bundle(
        _draft(contract=issued_after)
    )
    summary = _verify(bundle_issued, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        ["ACTION_CONTRACT_ISSUED_AFTER_CUTOFF"],
        applied=1,
        bundle=bundle_issued,
    )


def test_window_interval_and_coverage_from_behaviour():
    default_bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    exact = _verify(
        default_bundle,
        required_symbols=(HOLDING,),
        coverage_from=None,
    )
    _assert_summary_invariants(exact)
    _assert_verified_absence(exact, [HOLDING])
    assert exact["window_from"] == REQUEST_DATE
    assert exact["window_through"] == REQUEST_DATE
    assert exact["checked_through"] == REQUEST_DATE

    older = _verify(
        default_bundle,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-14",
    )
    _assert_summary_invariants(older)
    _assert_verified_absence(older, [HOLDING])
    assert older["window_from"] == "2026-12-14"

    start_too_late = readiness.build_action_coverage_bundle(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    effective_from="2026-12-18",
                    effective_through="2026-12-18",
                )
            ]
        )
    )
    summary = _verify(
        start_too_late,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-17",
    )
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        ["ACTION_COVERAGE_INTERVAL_INCOMPLETE"],
        applied=1,
        bundle=start_too_late,
    )
    assert (
        summary["per_symbol"][HOLDING]["coverage_outcome_detail"]
        == "ACTION_COVERAGE_INTERVAL_INCOMPLETE"
    )

    end_too_early = readiness.build_action_coverage_bundle(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    effective_from="2026-12-17",
                    effective_through="2026-12-17",
                )
            ]
        )
    )
    summary = _verify(end_too_early, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        ["ACTION_COVERAGE_INTERVAL_INCOMPLETE"],
        applied=1,
        bundle=end_too_early,
    )

    both_incomplete = readiness.build_action_coverage_bundle(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    effective_from="2026-12-16",
                    effective_through="2026-12-17",
                )
            ]
        )
    )
    summary = _verify(
        both_incomplete,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-15",
    )
    _assert_summary_invariants(summary)
    _assert_chain_error(
        summary,
        ["ACTION_COVERAGE_INTERVAL_INCOMPLETE"],
        applied=1,
        bundle=both_incomplete,
    )

    equal_boundary = readiness.build_action_coverage_bundle(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    effective_from="2026-12-18",
                    effective_through="2026-12-18",
                )
            ]
        )
    )
    summary = _verify(
        equal_boundary,
        required_symbols=(HOLDING,),
        coverage_from="2026-12-18",
    )
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING])


@pytest.mark.parametrize(
    "coverage_from",
    [
        "",
        " ",
        "x",
        "2026-13-01",
        "2026-1-1",
        "2026-12-19",
        "2026-12-18T00:00:00+05:30",
        1,
        [],
        {},
    ],
)
def test_invalid_coverage_from_blocks_with_required_input_error(coverage_from):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(bundle, required_symbols=(HOLDING,), coverage_from=coverage_from)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["window_from"] is None
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["all_required_absence"] is False
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["action_check"] is None


def test_two_release_point_in_time_prefix_excludes_later_publication():
    draft = _two_release_draft(
        first_kwargs={
            "watermark": "2026-12-18T09:00:00+05:30",
            "issued_at": "2026-12-18T09:01:00+05:30",
            "published_at": "2026-12-18T09:02:00+05:30",
            "retrieved_at": "2026-12-18T09:03:00+05:30",
        },
        second_events=[
            _event(
                record_id="rec-2",
                event_id="evt-2",
                announced_at="2026-12-18T08:00:00+05:30",
            )
        ],
        second_kwargs={
            "since_watermark": "2026-12-18T09:00:00+05:30",
            "watermark": "2026-12-18T15:00:00+05:30",
            "issued_at": "2026-12-18T15:01:00+05:30",
            "published_at": "2026-12-18T15:02:00+05:30",
            "retrieved_at": "2026-12-18T15:03:00+05:30",
        },
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    early = _verify(
        bundle,
        required_symbols=(HOLDING, SHORT2),
        request_time=datetime(2026, 12, 18, 10, 0, tzinfo=IST),
    )
    _assert_summary_invariants(early)
    _assert_verified_absence(early, [HOLDING, SHORT2])
    assert early["release_count_total"] == 2
    assert early["releases_applied"] == 1
    assert early["excluded_after_cutoff"] == 1
    assert early["last_applied_release_seq"] == 1
    assert early["last_watermark"] == "2026-12-18T09:00:00+05:30"
    assert early["last_release_sha256"] == _sha(bundle["releases"][0])
    assert early["blockers"] == []

    late = _verify(
        bundle,
        required_symbols=(HOLDING, SHORT2),
        request_time=REQUEST_TIME,
    )
    _assert_summary_invariants(late)
    assert late["chain_status"] == "VERIFIED"
    assert late["release_count_total"] == 2
    assert late["releases_applied"] == 2
    assert late["excluded_after_cutoff"] == 0
    assert late["last_applied_release_seq"] == 2
    assert late["last_watermark"] == "2026-12-18T15:00:00+05:30"
    assert late["last_release_sha256"] == _sha(bundle["releases"][1])
    assert late["all_required_absence"] is False
    assert late["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert late["per_symbol"][HOLDING]["coverage_outcome"] == "KNOWN_ACTION"
    assert late["per_symbol"][HOLDING]["active_event_ids"] == ["evt-2"]
    assert late["per_symbol"][SHORT2]["coverage_outcome"] == "VERIFIED_ABSENCE"

    just_stale = _verify(
        bundle,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 10, 0, 1, tzinfo=IST),
    )
    _assert_summary_invariants(just_stale)
    _assert_chain_error(
        just_stale,
        ["ACTION_COVERAGE_STALE"],
        applied=1,
        bundle=bundle,
    )


@pytest.mark.parametrize(
    "garbage",
    [
        None,
        "garbage",
        [],
        1,
        {"watermark": "bad"},
        {"watermark": "2026-12-18T09:00:00"},
    ],
)
def test_garbage_post_cutoff_release_is_never_inspected(garbage):
    first = _draft_release(
        release_seq=1,
        watermark="2026-12-18T09:00:00+05:30",
        issued_at="2026-12-18T09:01:00+05:30",
        published_at="2026-12-18T09:02:00+05:30",
        retrieved_at="2026-12-18T09:03:00+05:30",
    )
    first_packed = _pack_for_verifier(_draft(releases=[first]))["releases"][0]
    bundle = {
        "schema": COVERAGE_SCHEMA,
        "contract": _contract(),
        "releases": [first_packed, garbage],
    }
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 10, 0, tzinfo=IST),
    )
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING])
    assert summary["release_count_total"] == 2
    assert summary["releases_applied"] == 1
    assert summary["excluded_after_cutoff"] == 1
    assert summary["last_release_sha256"] == _sha(first_packed)


def test_later_invalid_release_after_cutoff_is_never_inspected():
    first = _draft_release(
        release_seq=1,
        watermark="2026-12-18T09:00:00+05:30",
        issued_at="2026-12-18T09:01:00+05:30",
        published_at="2026-12-18T09:02:00+05:30",
        retrieved_at="2026-12-18T09:03:00+05:30",
    )
    later = _draft_release(
        release_seq=2,
        since_watermark="2026-12-18T09:00:00+05:30",
        watermark="2026-12-18T15:00:00+05:30",
        issued_at="2026-12-18T15:01:00+05:30",
        published_at="2026-12-18T15:02:00+05:30",
        retrieved_at="2026-12-18T15:03:00+05:30",
        pages=[_page([_event(series="GS")])],
    )
    packed = _pack_for_verifier(_draft(releases=[first, later]))
    early = _verify(
        packed,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 10, 0, tzinfo=IST),
    )
    _assert_summary_invariants(early)
    _assert_verified_absence(early, [HOLDING])
    assert early["releases_applied"] == 1
    assert early["excluded_after_cutoff"] == 1
    late = _verify(packed, required_symbols=(HOLDING,), request_time=REQUEST_TIME)
    _assert_summary_invariants(late)
    _assert_structural_error(late, "ACTION_UNKNOWN_SERIES")


@pytest.mark.parametrize(
    "release_kwargs",
    [
        pytest.param(
            {
                "watermark": "2026-12-18T10:00:01+05:30",
                "issued_at": "2026-12-18T10:00:02+05:30",
                "published_at": "2026-12-18T10:00:03+05:30",
                "retrieved_at": "2026-12-18T10:00:04+05:30",
            },
            id="watermark_after_cutoff",
        ),
        pytest.param(
            {
                "watermark": "2026-12-18T09:00:00+05:30",
                "issued_at": "2026-12-18T10:00:01+05:30",
                "published_at": "2026-12-18T10:00:02+05:30",
                "retrieved_at": "2026-12-18T10:00:03+05:30",
            },
            id="issued_after_cutoff",
        ),
        pytest.param(
            {
                "watermark": "2026-12-18T09:00:00+05:30",
                "issued_at": "2026-12-18T09:01:00+05:30",
                "published_at": "2026-12-18T10:00:01+05:30",
                "retrieved_at": "2026-12-18T10:00:02+05:30",
            },
            id="published_after_cutoff",
        ),
        pytest.param(
            {
                "watermark": "2026-12-18T09:00:00+05:30",
                "issued_at": "2026-12-18T09:01:00+05:30",
                "published_at": "2026-12-18T09:02:00+05:30",
                "retrieved_at": "2026-12-18T10:00:01+05:30",
            },
            id="retrieved_after_cutoff",
        ),
    ],
)
def test_delayed_or_unretrieved_first_release_is_release_missing(release_kwargs):
    draft = _draft(releases=[_draft_release(release_seq=1, **release_kwargs)])
    packed = _pack_for_verifier(draft)
    cutoff = datetime(2026, 12, 18, 10, 0, 0, tzinfo=IST)
    summary = _verify(packed, required_symbols=(HOLDING,), request_time=cutoff)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_RELEASE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["release_count_total"] == 1
    assert summary["releases_applied"] == 0
    assert summary["excluded_after_cutoff"] == 1
    assert summary["last_applied_release_seq"] is None
    assert summary["last_watermark"] is None
    assert summary["last_release_sha256"] is None
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_RELEASE_MISSING"
    assert row["action_check"] is None
    assert row["verified_absence"] is False


@pytest.mark.parametrize(
    "request_time",
    [
        datetime(2026, 12, 18, 16, 0),
        None,
        "2026-12-18T16:00:00+05:30",
        date(2026, 12, 18),
        1766053800,
    ],
)
def test_invalid_request_time_returns_safe_blocked_summary(request_time):
    bundle = readiness.build_action_coverage_bundle(_two_release_draft())
    summary = _verify(
        bundle,
        required_symbols=(HOLDING, "", 3, SHORT2),
        request_time=request_time,
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["cutoff"] is None
    assert summary["window_from"] is None
    assert summary["window_through"] is None
    assert summary["checked_through"] is None
    assert summary["all_required_absence"] is False
    assert summary["release_count_total"] == 2
    assert summary["releases_applied"] == 0
    assert summary["excluded_after_cutoff"] == 2
    assert summary["last_applied_release_seq"] is None
    assert summary["last_watermark"] is None
    assert summary["last_release_sha256"] is None
    assert summary["effective_from"] is None
    assert summary["effective_through"] is None
    assert list(summary["per_symbol"]) == sorted([HOLDING, SHORT2])
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["action_check"] is None
        assert row["verified_absence"] is False
    assert summary["counts"]["FAILED_LOOKUP"] == 2
    assert sum(summary["counts"].values()) == 2


@pytest.mark.parametrize(
    "request_time",
    [
        pytest.param(datetime(2026, 12, 18, 16, 0), id="naive"),
        pytest.param(None, id="none"),
        pytest.param("2026-12-18T16:00:00+05:30", id="string"),
    ],
)
def test_invalid_request_time_preserves_supplied_security_identity(request_time):
    bundle = readiness.build_action_coverage_bundle(_two_release_draft())
    be_holding = replace(SECURITIES[HOLDING], series="BE")
    securities = {**SECURITIES, HOLDING: be_holding}
    summary = _verify(
        bundle,
        securities=securities,
        required_symbols=(HOLDING, SHORT2),
        request_time=request_time,
    )
    _assert_summary_invariants(summary)
    assert json.dumps(summary, allow_nan=False)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["isin"] == securities[sym].isin
        assert row["series"] == securities[sym].series
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["coverage_outcome_detail"] == "ACTION_REQUIRED_INPUT_INVALID"
        assert row["verified_absence"] is False
        assert row["action_check"] is None


@pytest.mark.parametrize(
    "securities",
    [
        pytest.param({}, id="missing_symbol"),
        pytest.param([], id="non_mapping_securities"),
        pytest.param(
            {
                HOLDING: {
                    "symbol": HOLDING,
                    "isin": SECURITIES[HOLDING].isin,
                    "industry": "Energy",
                    "exchange": "NSE",
                    "series": "EQ",
                }
            },
            id="mapping_not_security",
        ),
        pytest.param(
            {HOLDING: replace(SECURITIES[HOLDING], isin=123, series=["EQ"])},
            id="non_string_isin_and_series",
        ),
        pytest.param(
            {HOLDING: replace(SECURITIES[HOLDING], isin=None, series=123)},
            id="none_isin_int_series",
        ),
    ],
)
def test_invalid_request_time_invalid_security_identity_is_none(securities):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle,
        securities=securities,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 16, 0),
    )
    _assert_summary_invariants(summary)
    assert json.dumps(summary, allow_nan=False)
    assert summary["chain_status"] == "BLOCKED"
    row = summary["per_symbol"][HOLDING]
    assert row["isin"] is None
    assert row["series"] is None
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_REQUIRED_INPUT_INVALID"
    assert row["verified_absence"] is False
    assert row["action_check"] is None


@pytest.mark.parametrize(
    ("bundle_arg", "expected_total"),
    [
        (None, 0),
        ([], 0),
        ({}, 0),
        ({"releases": None}, 0),
        ({"releases": "x"}, 0),
        ({"releases": [1, 2]}, 2),
        ({"releases": []}, 0),
    ],
)
def test_invalid_request_time_release_count_total_is_bounded(
    bundle_arg, expected_total
):
    summary = _verify(
        bundle_arg,
        required_symbols=(HOLDING,),
        request_time=datetime(2026, 12, 18, 16, 0),
    )
    _assert_summary_invariants(summary)
    assert summary["release_count_total"] == expected_total
    assert summary["excluded_after_cutoff"] == expected_total
    assert summary["releases_applied"] == 0
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]


@pytest.mark.parametrize(
    "required_symbols",
    [
        [HOLDING, "", SHORT2],
        [HOLDING, None, SHORT2],
        [HOLDING, 3, SHORT2],
        [HOLDING, ["x"], SHORT2],
    ],
)
def test_invalid_required_symbol_elements_mark_input_invalid(required_symbols):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle, required_symbols=required_symbols, request_time=REQUEST_TIME
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert list(summary["per_symbol"]) == sorted([HOLDING, SHORT2])
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["coverage_outcome_detail"] == "ACTION_REQUIRED_INPUT_INVALID"
        assert row["action_check"] is None
        assert row["verified_absence"] is False
    assert summary["all_required_absence"] is False


@pytest.mark.parametrize("required_symbols", [None, 123, object()])
def test_non_iterable_required_symbols_mark_input_invalid(required_symbols):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle, required_symbols=required_symbols, request_time=REQUEST_TIME
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["per_symbol"] == {}
    assert summary["counts"] == dict.fromkeys(OUTCOMES, 0)
    assert sum(summary["counts"].values()) == 0
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]


def test_empty_required_symbols_with_valid_chain_is_vacuously_absent():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(bundle, required_symbols=(), request_time=REQUEST_TIME)
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["per_symbol"] == {}
    assert summary["counts"] == dict.fromkeys(OUTCOMES, 0)
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []


@pytest.mark.parametrize("securities", [[], None, "x", 1])
def test_non_mapping_securities_marks_input_invalid(securities):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle,
        securities=securities,
        required_symbols=(HOLDING,),
        request_time=REQUEST_TIME,
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_IDENTITY_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "UNSUPPORTED_IDENTITY"
    assert row["coverage_outcome_detail"] == "IDENTITY_UNVERIFIED"
    assert row["action_check"] is None


@pytest.mark.parametrize("prior_checks", [[], "x", 1, True])
def test_non_mapping_prior_checks_marks_input_invalid(prior_checks):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        prior_checks=prior_checks,
        request_time=REQUEST_TIME,
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["action_check"] is None
    assert row["verified_absence"] is False


def test_non_action_check_prior_value_marks_input_invalid_and_untouched():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    bad = {"symbol": HOLDING}
    prior = {HOLDING: bad}
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        prior_checks=prior,
        request_time=REQUEST_TIME,
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["per_symbol"][HOLDING]["action_check"] is None
    assert prior == {HOLDING: bad}


def test_none_prior_value_is_treated_as_no_prior():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    prior = {HOLDING: None}
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        prior_checks=prior,
        request_time=REQUEST_TIME,
    )
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING])
    assert prior == {HOLDING: None}


# ---------------------------------------------------------------------------
# 9. Known Friday event on Sunday (acceptance 8 / Q06)
# ---------------------------------------------------------------------------


def _sunday_release(**overrides):
    base = {
        "release_seq": 1,
        "watermark": "2026-12-20T10:30:00+05:30",
        "issued_at": "2026-12-20T10:31:00+05:30",
        "published_at": "2026-12-20T10:32:00+05:30",
        "retrieved_at": "2026-12-20T10:33:00+05:30",
        "effective_from": "2026-12-18",
        "effective_through": "2026-12-20",
    }
    base.update(overrides)
    return _draft_release(**base)


def test_friday_event_remains_known_action_on_sunday_with_friday_scan_window():
    draft = _draft(
        contract=_contract(valid_from="2026-12-18", valid_through="2026-12-20"),
        releases=[
            _sunday_release(
                pages=[
                    _page(
                        [
                            _event(
                                record_id="rec-1",
                                event_id="evt-fri",
                                ex_date="2026-12-18",
                                announced_at="2026-12-18T08:00:00+05:30",
                            )
                        ]
                    )
                ]
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        request_time=SUNDAY_REQUEST_TIME,
        coverage_from="2026-12-18",
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["window_from"] == "2026-12-18"
    assert summary["window_through"] == "2026-12-20"
    assert summary["checked_through"] == "2026-12-20"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert summary["all_required_absence"] is False
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "KNOWN_ACTION"
    assert row["verified_absence"] is False
    assert row["active_event_ids"] == ["evt-fri"]
    assert row["action_check"]["checked_through"] == "2026-12-20"
    assert row["action_check"]["events"]


def test_sunday_only_release_does_not_cover_friday_scan_window():
    draft = _draft(
        contract=_contract(valid_from="2026-12-18", valid_through="2026-12-20"),
        releases=[
            _sunday_release(
                effective_from="2026-12-20",
                effective_through="2026-12-20",
            )
        ],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        request_time=SUNDAY_REQUEST_TIME,
        coverage_from="2026-12-18",
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_INTERVAL_INCOMPLETE",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["releases_applied"] == 1
    assert summary["all_required_absence"] is False
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["coverage_outcome_detail"] == "ACTION_COVERAGE_INTERVAL_INCOMPLETE"
    assert row["action_check"] is None
    assert row["verified_absence"] is False


def test_sunday_zero_event_release_with_friday_window_verifies_absence():
    draft = _draft(
        contract=_contract(valid_from="2026-12-18", valid_through="2026-12-20"),
        releases=[_sunday_release()],
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    summary = _verify(
        bundle,
        required_symbols=(HOLDING,),
        request_time=SUNDAY_REQUEST_TIME,
        coverage_from="2026-12-18",
    )
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING], checked_through="2026-12-20")
    assert summary["window_from"] == "2026-12-18"
    assert summary["window_through"] == "2026-12-20"
    assert summary["checked_through"] == "2026-12-20"
    assert summary["releases_applied"] == 1


def test_friday_checked_through_is_stale_on_sunday_through_untouched_validator():
    scan = _scan(action_checks=_action_checks())
    blockers, rows = readiness._validate_action_checks(
        scan, {HOLDING, SHORT2}, date(2026, 12, 20)
    )
    assert blockers == ["ACTION_CHECK_STALE"]
    assert rows[HOLDING]["status"] == "STALE"
    assert rows[SHORT2]["status"] == "STALE"


def test_missing_bundle_on_sunday_never_clears_friday_event_or_check():
    verified_scan = _scan(action_checks=_action_checks())
    evidence = _evidence(
        request_time=SUNDAY_REQUEST_TIME,
        scan=verified_scan,
        latest_completed_session=OPENING,
    )
    applied = readiness.apply_action_coverage(
        evidence, None, required_symbols=(HOLDING,)
    )
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_BUNDLE_MISSING",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["all_required_absence"] is False
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "NO_MATCHING_EVENT"
    assert row["coverage_outcome_detail"] == "POSITIVE_ONLY_LOOKUP_NO_MATCH"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    assert "ACTION_COVERAGE_BUNDLE_MISSING" in applied.evidence_blockers
    assert "ACTION_COVERAGE_UNVERIFIED" in applied.evidence_blockers
    assert "ACTION_CHECK_STALE" in applied.evidence_blockers
    new_scan = applied.scans[OPENING]
    assert new_scan.action_checks[HOLDING] == verified_scan.action_checks[HOLDING]
    assert new_scan.action_checks[HOLDING] is verified_scan.action_checks[HOLDING]


# ---------------------------------------------------------------------------
# 10. JSON-type fuzz matrix (acceptance 9)
# ---------------------------------------------------------------------------

FUZZ_LOCATIONS = [
    ("bundle.schema", ("schema",)),
    ("bundle.contract", ("contract",)),
    ("bundle.releases", ("releases",)),
    ("contract.contract_id", ("contract", "contract_id")),
    ("contract.provider", ("contract", "provider")),
    ("contract.source_kind", ("contract", "source_kind")),
    (
        "contract.authentication_method",
        ("contract", "authentication_method"),
    ),
    ("contract.issued_at", ("contract", "issued_at")),
    ("contract.valid_from", ("contract", "valid_from")),
    ("contract.covered_series", ("contract", "covered_series")),
    (
        "contract.member_exposure_limited",
        ("contract", "member_exposure_limited"),
    ),
    (
        "contract.event_types_covered",
        ("contract", "event_types_covered"),
    ),
    (
        "contract.zero_event_semantics",
        ("contract", "zero_event_semantics"),
    ),
    (
        "contract.watermark_max_age_seconds",
        ("contract", "watermark_max_age_seconds"),
    ),
    (
        "contract.max_publication_lag_seconds",
        ("contract", "max_publication_lag_seconds"),
    ),
    ("contract.license", ("contract", "license")),
    (
        "contract.license.local_personal_use_permitted",
        ("contract", "license", "local_personal_use_permitted"),
    ),
    (
        "contract.license.terms_sha256",
        ("contract", "license", "terms_sha256"),
    ),
    ("release.release_seq", ("releases", 0, "release_seq")),
    ("release.release_kind", ("releases", 0, "release_kind")),
    (
        "release.previous_release_sha256",
        ("releases", 0, "previous_release_sha256"),
    ),
    ("release.since_watermark", ("releases", 0, "since_watermark")),
    ("release.watermark", ("releases", 0, "watermark")),
    ("release.issued_at", ("releases", 0, "issued_at")),
    ("release.published_at", ("releases", 0, "published_at")),
    ("release.retrieved_at", ("releases", 0, "retrieved_at")),
    ("release.effective_from", ("releases", 0, "effective_from")),
    ("release.effective_through", ("releases", 0, "effective_through")),
    ("release.contract_sha256", ("releases", 0, "contract_sha256")),
    ("release.page_count", ("releases", 0, "page_count")),
    ("release.pages", ("releases", 0, "pages")),
    (
        "release.declared_row_count",
        ("releases", 0, "declared_row_count"),
    ),
    ("release.control_total", ("releases", 0, "control_total")),
    ("release.payload_sha256", ("releases", 0, "payload_sha256")),
    (
        "release.source_artifact_sha256",
        ("releases", 0, "source_artifact_sha256"),
    ),
    ("release.provenance_receipt", ("releases", 0, "provenance_receipt")),
    ("page.page_index", ("releases", 0, "pages", 0, "page_index")),
    ("page.row_count", ("releases", 0, "pages", 0, "row_count")),
    ("page.events", ("releases", 0, "pages", 0, "events")),
    ("page.page_sha256", ("releases", 0, "pages", 0, "page_sha256")),
    ("event.record_id", ("releases", 0, "pages", 0, "events", 0, "record_id")),
    (
        "event.record_kind",
        ("releases", 0, "pages", 0, "events", 0, "record_kind"),
    ),
    ("event.event_id", ("releases", 0, "pages", 0, "events", 0, "event_id")),
    ("event.isin", ("releases", 0, "pages", 0, "events", 0, "isin")),
    ("event.symbol", ("releases", 0, "pages", 0, "events", 0, "symbol")),
    ("event.series", ("releases", 0, "pages", 0, "events", 0, "series")),
    (
        "event.action_type",
        ("releases", 0, "pages", 0, "events", 0, "action_type"),
    ),
    ("event.ex_date", ("releases", 0, "pages", 0, "events", 0, "ex_date")),
    (
        "event.announced_at",
        ("releases", 0, "pages", 0, "events", 0, "announced_at"),
    ),
    ("event.terms", ("releases", 0, "pages", 0, "events", 0, "terms")),
    (
        "event.terms_sha256",
        ("releases", 0, "pages", 0, "events", 0, "terms_sha256"),
    ),
    (
        "event.unsupported_terms",
        ("releases", 0, "pages", 0, "events", 0, "unsupported_terms"),
    ),
    (
        "event.terms_complete",
        ("releases", 0, "pages", 0, "events", 0, "terms_complete"),
    ),
]


def _fuzz_active_bundle():
    return readiness.build_action_coverage_bundle(_draft_with_event())


@pytest.mark.parametrize(
    ("loc_id", "path"),
    FUZZ_LOCATIONS,
    ids=[loc_id for loc_id, _ in FUZZ_LOCATIONS],
)
@pytest.mark.parametrize("value", FULL_MATRIX, ids=[repr(v) for v in FULL_MATRIX])
def test_verify_action_coverage_json_type_fuzz_matrix(loc_id, path, value):
    bundle = _fuzz_active_bundle()
    mutated = _mutate(bundle, path, value)
    summary = _verify(
        mutated,
        required_symbols=(HOLDING, SHORT2),
        source_bundle_sha256=None,
    )
    _assert_summary_invariants(summary)
    assert summary["all_required_absence"] is False
    assert summary["chain_status"] in {"VERIFIED", "BLOCKED"}
    json.dumps(summary, allow_nan=False)
    if isinstance(value, float) and not math.isfinite(value):
        assert summary["bundle_sha256"] is None


BUILD_FUZZ_LOCATIONS = [
    ("bundle.schema", ("schema",)),
    ("bundle.contract", ("contract",)),
    ("bundle.releases", ("releases",)),
    ("contract.contract_id", ("contract", "contract_id")),
    ("contract.provider", ("contract", "provider")),
    ("contract.source_kind", ("contract", "source_kind")),
    (
        "contract.authentication_method",
        ("contract", "authentication_method"),
    ),
    ("contract.issued_at", ("contract", "issued_at")),
    ("contract.valid_from", ("contract", "valid_from")),
    ("contract.covered_series", ("contract", "covered_series")),
    (
        "contract.member_exposure_limited",
        ("contract", "member_exposure_limited"),
    ),
    (
        "contract.event_types_covered",
        ("contract", "event_types_covered"),
    ),
    (
        "contract.zero_event_semantics",
        ("contract", "zero_event_semantics"),
    ),
    (
        "contract.watermark_max_age_seconds",
        ("contract", "watermark_max_age_seconds"),
    ),
    (
        "contract.max_publication_lag_seconds",
        ("contract", "max_publication_lag_seconds"),
    ),
    ("contract.license", ("contract", "license")),
    (
        "contract.license.local_personal_use_permitted",
        ("contract", "license", "local_personal_use_permitted"),
    ),
    (
        "contract.license.terms_sha256",
        ("contract", "license", "terms_sha256"),
    ),
    ("draft_release.release_seq", ("releases", 0, "release_seq")),
    ("draft_release.release_kind", ("releases", 0, "release_kind")),
    ("draft_release.since_watermark", ("releases", 0, "since_watermark")),
    ("draft_release.watermark", ("releases", 0, "watermark")),
    ("draft_release.issued_at", ("releases", 0, "issued_at")),
    ("draft_release.published_at", ("releases", 0, "published_at")),
    ("draft_release.retrieved_at", ("releases", 0, "retrieved_at")),
    (
        "draft_release.effective_from",
        ("releases", 0, "effective_from"),
    ),
    (
        "draft_release.effective_through",
        ("releases", 0, "effective_through"),
    ),
    ("draft_release.page_count", ("releases", 0, "page_count")),
    ("draft_release.pages", ("releases", 0, "pages")),
    (
        "draft_release.declared_row_count",
        ("releases", 0, "declared_row_count"),
    ),
    ("draft_release.control_total", ("releases", 0, "control_total")),
    (
        "draft_release.source_artifact_sha256",
        ("releases", 0, "source_artifact_sha256"),
    ),
    (
        "draft_release.provenance_receipt",
        ("releases", 0, "provenance_receipt"),
    ),
    ("draft_page.page_index", ("releases", 0, "pages", 0, "page_index")),
    ("draft_page.row_count", ("releases", 0, "pages", 0, "row_count")),
    ("draft_page.events", ("releases", 0, "pages", 0, "events")),
    ("event.record_id", ("releases", 0, "pages", 0, "events", 0, "record_id")),
    (
        "event.record_kind",
        ("releases", 0, "pages", 0, "events", 0, "record_kind"),
    ),
    ("event.event_id", ("releases", 0, "pages", 0, "events", 0, "event_id")),
    ("event.isin", ("releases", 0, "pages", 0, "events", 0, "isin")),
    ("event.symbol", ("releases", 0, "pages", 0, "events", 0, "symbol")),
    ("event.series", ("releases", 0, "pages", 0, "events", 0, "series")),
    (
        "event.action_type",
        ("releases", 0, "pages", 0, "events", 0, "action_type"),
    ),
    ("event.ex_date", ("releases", 0, "pages", 0, "events", 0, "ex_date")),
    (
        "event.announced_at",
        ("releases", 0, "pages", 0, "events", 0, "announced_at"),
    ),
    ("event.terms", ("releases", 0, "pages", 0, "events", 0, "terms")),
    (
        "event.terms_sha256",
        ("releases", 0, "pages", 0, "events", 0, "terms_sha256"),
    ),
    (
        "event.unsupported_terms",
        ("releases", 0, "pages", 0, "events", 0, "unsupported_terms"),
    ),
    (
        "event.terms_complete",
        ("releases", 0, "pages", 0, "events", 0, "terms_complete"),
    ),
]


@pytest.mark.parametrize(
    ("loc_id", "path"),
    BUILD_FUZZ_LOCATIONS,
    ids=[loc_id for loc_id, _ in BUILD_FUZZ_LOCATIONS],
)
def test_build_action_coverage_bundle_json_type_fuzz_matrix(loc_id, path):
    base_draft = _draft_with_event()
    original = copy.deepcopy(base_draft)
    for value in FULL_MATRIX:
        mutated = _mutate(base_draft, path, value)
        assert base_draft == original
        nonfinite = isinstance(value, float) and not math.isfinite(value)
        before = copy.deepcopy(mutated)
        try:
            bundle = readiness.build_action_coverage_bundle(mutated)
        except readiness.ReadinessError as exc:
            assert isinstance(exc.code, str) and exc.code
            if not nonfinite:
                assert mutated == before
            continue
        except Exception as exc:  # noqa: BLE001 - fuzz must never escape
            pytest.fail(f"{loc_id} value {value!r} raised {type(exc).__name__}: {exc}")
        assert isinstance(bundle, dict)
        assert set(bundle) == {"schema", "contract", "releases"}
        assert bundle == _pack_for_verifier(mutated)
        if not nonfinite:
            assert mutated == before
        json.dumps(bundle, allow_nan=False)


@pytest.mark.parametrize("draft_value", FULL_MATRIX, ids=[repr(v) for v in FULL_MATRIX])
def test_build_action_coverage_bundle_non_mapping_drafts(draft_value):
    expected = (
        "ACTION_COVERAGE_JSON_INVALID"
        if isinstance(draft_value, float) and not math.isfinite(draft_value)
        else "ACTION_COVERAGE_SCHEMA_INVALID"
    )
    assert (
        _expect_error_code(readiness.build_action_coverage_bundle, draft_value)
        == expected
    )


@pytest.mark.parametrize(
    "draft_value",
    [set(), {1, 2}, object(), b"bytes", lambda: None],
)
def test_build_action_coverage_bundle_non_json_drafts_raise_readiness_error(
    draft_value,
):
    assert (
        _expect_error_code(readiness.build_action_coverage_bundle, draft_value)
        == "ACTION_COVERAGE_JSON_INVALID"
    )


@pytest.mark.parametrize(
    "bundle_value", FULL_MATRIX, ids=[repr(v) for v in FULL_MATRIX]
)
def test_verify_action_coverage_non_mapping_bundle_matrix(bundle_value):
    summary = _verify(
        bundle_value,
        required_symbols=(HOLDING,),
        source_bundle_sha256=None,
    )
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["all_required_absence"] is False
    expected_code = (
        "ACTION_COVERAGE_BUNDLE_MISSING"
        if bundle_value is None
        else "ACTION_COVERAGE_SCHEMA_INVALID"
    )
    assert sorted(summary["errors"]) == sorted(
        [expected_code, "ACTION_COVERAGE_UNVERIFIED"]
    )
    assert sorted(summary["blockers"]) == sorted(
        [expected_code, "ACTION_COVERAGE_UNVERIFIED"]
    )
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "FAILED_LOOKUP"
    assert row["action_check"] is None
    assert row["verified_absence"] is False
    json.dumps(summary, allow_nan=False)


def test_verify_accepts_mapping_contract_and_bundle_boundaries():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    proxied_contract = types.MappingProxyType(bundle["contract"])
    proxied_bundle = types.MappingProxyType(
        {
            "schema": bundle["schema"],
            "contract": proxied_contract,
            "releases": bundle["releases"],
        }
    )
    summary = _verify(proxied_bundle, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, [HOLDING])


# ---------------------------------------------------------------------------
# 11. apply_action_coverage adapter, coverage symbols and digest binding
# ---------------------------------------------------------------------------


def test_coverage_required_symbols_collects_all_sources():
    ledger = {
        "strategy_lots": [
            {"symbol": HOLDING},
            {"symbol": HOLDING},
            {"symbol": ""},
            {"symbol": 3},
            {"symbol": SHORT2},
        ],
        "external_holdings": [{"symbol": OFF_LIST}, {"symbol": None}],
        "orders": [
            {"symbol": "ORDACK", "status": "ACKNOWLEDGED"},
            {"symbol": "ORDUNK", "status": "UNKNOWN"},
            {"symbol": "ORDPART", "status": "PARTIALLY_FILLED"},
            {"symbol": "ORDFILL", "status": "FILLED"},
            {"symbol": "ORDCANCEL", "status": "CANCELLED"},
            {"symbol": "ORDREJECT", "status": "REJECTED"},
            {"symbol": "ORDNONE", "status": None},
            {"symbol": "", "status": "ACKNOWLEDGED"},
        ],
    }
    snapshot = _snapshot(
        holdings=readiness.SectionRead(
            status="OK",
            rows=(
                {"symbol": EXTERNAL, "isin": SECURITIES[EXTERNAL].isin},
                {"symbol": "", "isin": "x"},
                {"symbol": 4, "isin": "x"},
            ),
        )
    )
    reconcile = {
        "manual_activity": {
            "trades": [
                {"symbol": "UNATTR", "classification": "UNATTRIBUTED"},
                {"symbol": "CONFL", "classification": "CONFLICT"},
                {"symbol": "MATCHED_TRADE", "classification": "MATCHED"},
                {"symbol": "", "classification": "CONFLICT"},
            ]
        },
        "order_reconciliation": {
            "pending_orders": [
                {"symbol": "PEND_UNATTR", "classification": "UNATTRIBUTED"},
                {"symbol": "PEND_CONFL", "classification": "CONFLICT"},
                {"symbol": "PEND_OPEN", "classification": "MATCHED_OPEN"},
                {"symbol": "PEND_OTHER", "classification": "PENDING_ORDER"},
                {"symbol": "", "classification": "CONFLICT"},
            ]
        },
    }
    result = readiness._coverage_required_symbols(ledger, snapshot, reconcile)
    assert isinstance(result, set)
    assert result == {
        HOLDING,
        SHORT2,
        OFF_LIST,
        EXTERNAL,
        "ORDACK",
        "ORDUNK",
        "ORDPART",
        "UNATTR",
        "CONFL",
        "PEND_UNATTR",
        "PEND_CONFL",
        "PEND_OTHER",
    }
    assert "ORDNONE" not in result
    assert "MATCHED_TRADE" not in result
    assert "PEND_OPEN" not in result


def test_coverage_required_symbols_handles_none_and_malformed_shapes():
    assert readiness._coverage_required_symbols(None, None, None) == set()
    assert readiness._coverage_required_symbols({}, None, {}) == set()
    malformed_ledger = {
        "strategy_lots": "bad",
        "external_holdings": [None, 1, {"symbol": 3}, {"symbol": ""}],
        "orders": [None, 1, "x", {"symbol": 3, "status": "ACKNOWLEDGED"}],
    }
    malformed_snapshot = _snapshot(
        holdings=readiness.SectionRead(status="OK", rows="bad")
    )
    malformed_reconcile = {
        "manual_activity": {"trades": "bad"},
        "order_reconciliation": None,
    }
    assert (
        readiness._coverage_required_symbols(
            malformed_ledger, malformed_snapshot, malformed_reconcile
        )
        == set()
    )
    list_snapshot = _snapshot(
        holdings=readiness.SectionRead(status="OK", rows=[{"symbol": EXTERNAL}])
    )
    assert readiness._coverage_required_symbols(None, list_snapshot, None) == {EXTERNAL}
    assert (
        readiness._coverage_required_symbols(
            None,
            _snapshot(
                holdings=readiness.SectionRead(status="OK", rows=[{"symbol": ""}])
            ),
            {"manual_activity": None, "order_reconciliation": {"pending_orders": None}},
        )
        == set()
    )


def test_apply_action_coverage_upgrades_absence_monotonically():
    scan = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(
        scan=scan,
        evidence_blockers=("PREEXISTING_BLOCK",),
        evidence_warnings=("PREEXISTING_WARN",),
    )
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    evidence_before = copy.deepcopy(evidence)
    bundle_before = copy.deepcopy(bundle)
    source_sha = "f" * 64
    applied = readiness.apply_action_coverage(
        evidence,
        bundle,
        required_symbols=(HOLDING,),
        ledger_symbols=(OFF_LIST,),
        source_bundle_sha256=source_sha,
    )
    assert evidence == evidence_before
    assert bundle == bundle_before
    assert applied is not evidence
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, sorted(set(SHORTLIST) | {OFF_LIST}))
    assert summary["bundle_sha256"] == source_sha
    expected_symbols = set(SHORTLIST) | {OFF_LIST}
    assert set(summary["per_symbol"]) == expected_symbols
    new_scan = applied.scans[OPENING]
    assert new_scan is not scan
    assert set(applied.scans) == set(evidence.scans)
    contract_digest = summary["contract_digest"]
    provenance_tag = f"ACTION_SOURCE_VERIFIED:{contract_digest[:16]}:1"
    for sym in expected_symbols:
        expected_check = readiness.ActionCheck(
            symbol=sym,
            isin=SECURITIES[sym].isin,
            coverage="VERIFIED",
            checked_through=REQUEST_DATE,
            events=(),
            warnings=tuple(sorted({"POSITIVE_ONLY", provenance_tag})),
            revision=None,
            cancelled_revision=None,
            unsupported_terms=(),
        )
        assert new_scan.action_checks[sym] == expected_check
    assert new_scan.action_checks[EXTERNAL] == scan.action_checks[EXTERNAL]
    assert new_scan.action_checks[EXTERNAL] is scan.action_checks[EXTERNAL]
    assert applied.evidence_blockers == ("PREEXISTING_BLOCK",)
    expected_warnings = {
        "PREEXISTING_WARN",
        f"ACTION_COVERAGE_BUNDLE:{source_sha}",
        "ACTION_COVERAGE_CHAIN:VERIFIED:1:2026-12-18T15:30:00+05:30",
        *(f"{sym}:POSITIVE_ONLY" for sym in expected_symbols),
    }
    assert applied.evidence_warnings == tuple(sorted(expected_warnings))
    assert applied.state_digest() != evidence.state_digest()


def test_apply_action_coverage_blocked_leaves_checks_untouched_and_unions():
    scan = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(
        scan=scan,
        evidence_blockers=("PRE_BLOCK",),
        evidence_warnings=("PRE_WARN",),
    )
    stale_bundle = readiness.build_action_coverage_bundle(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    watermark="2026-12-18T11:00:00+05:30",
                    issued_at="2026-12-18T11:01:00+05:30",
                    published_at="2026-12-18T11:02:00+05:30",
                    retrieved_at="2026-12-18T11:03:00+05:30",
                )
            ]
        )
    )
    evidence_before = copy.deepcopy(evidence)
    source_sha = "e" * 64
    applied = readiness.apply_action_coverage(
        evidence,
        stale_bundle,
        source_bundle_sha256=source_sha,
    )
    assert evidence == evidence_before
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert summary["errors"] == [
        "ACTION_COVERAGE_STALE",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert summary["blockers"] == summary["errors"]
    assert summary["all_required_absence"] is False
    assert summary["bundle_sha256"] == source_sha
    new_scan = applied.scans[OPENING]
    for sym, check in scan.action_checks.items():
        assert new_scan.action_checks[sym] == check
        assert new_scan.action_checks[sym] is check
    for row in summary["per_symbol"].values():
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["action_check"] is None
        assert row["verified_absence"] is False
    assert applied.evidence_blockers == tuple(
        sorted({"PRE_BLOCK", "ACTION_COVERAGE_STALE", "ACTION_COVERAGE_UNVERIFIED"})
    )
    assert set(applied.evidence_warnings) == {
        "PRE_WARN",
        f"ACTION_COVERAGE_BUNDLE:{source_sha}",
        "ACTION_COVERAGE_CHAIN:BLOCKED:1:2026-12-18T11:00:00+05:30",
    }
    assert f"{HOLDING}:POSITIVE_ONLY" not in applied.evidence_warnings
    second = readiness.apply_action_coverage(
        applied, stale_bundle, source_bundle_sha256=source_sha
    )
    assert second.evidence_blockers == applied.evidence_blockers
    assert second.evidence_warnings == applied.evidence_warnings


def test_apply_action_coverage_known_event_vetoes_and_preserves_warnings():
    scan = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(scan=scan)
    bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    applied = readiness.apply_action_coverage(evidence, bundle)
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert applied.evidence_blockers == ("KNOWN_CORPORATE_ACTION",)
    new_scan = applied.scans[OPENING]
    holding = new_scan.action_checks[HOLDING]
    assert holding.coverage == "VERIFIED"
    assert holding.events
    assert "POSITIVE_ONLY" in holding.warnings
    assert holding.revision is None
    assert holding.cancelled_revision is None
    assert holding.unsupported_terms == ()
    assert isinstance(holding.events, tuple)
    assert isinstance(holding.warnings, tuple)
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "KNOWN_ACTION"
    assert summary["per_symbol"][HOLDING]["verified_absence"] is False
    assert summary["per_symbol"][SHORT2]["coverage_outcome"] == "VERIFIED_ABSENCE"
    assert f"{HOLDING}:POSITIVE_ONLY" not in applied.evidence_warnings
    assert "TCS:POSITIVE_ONLY" in applied.evidence_warnings
    assert (
        "ACTION_COVERAGE_CHAIN:VERIFIED:1:2026-12-18T15:30:00+05:30"
        in applied.evidence_warnings
    )


def test_apply_action_coverage_conflict_keeps_prior_check_object_untouched():
    checks = _warning_action_checks()
    prior_holding = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="VERIFIED",
        checked_through=OPENING,
        events=("NSE_NOTICE:2026-12-18",),
        warnings=("PRIOR_W",),
    )
    checks[HOLDING] = prior_holding
    scan = _scan(action_checks=checks)
    evidence = _evidence(scan=scan)
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    source_sha = "d" * 64
    applied = readiness.apply_action_coverage(
        evidence, bundle, source_bundle_sha256=source_sha
    )
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
    ]
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "CONFLICT"
    assert row["coverage_outcome_detail"] == "PRIOR_OBSERVATION_UNEXPLAINED"
    assert row["action_check"] is None
    new_scan = applied.scans[OPENING]
    assert new_scan.action_checks[HOLDING] is prior_holding
    assert new_scan.action_checks[HOLDING] == prior_holding
    assert set(applied.evidence_blockers) == {
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_PRIOR_OBSERVATION_UNEXPLAINED",
        "KNOWN_CORPORATE_ACTION",
    }
    assert f"{HOLDING}:PRIOR_W" not in applied.evidence_warnings
    assert "TCS:POSITIVE_ONLY" in applied.evidence_warnings
    assert f"ACTION_COVERAGE_BUNDLE:{source_sha}" in applied.evidence_warnings


def test_apply_action_coverage_cancelled_event_clears_blockers_and_keeps_warnings():
    checks = _warning_action_checks()
    checks[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        events=("NSE_NOTICE:2026-12-18",),
        warnings=("DATED_WARNING",),
    )
    scan = _scan(action_checks=checks)
    evidence = _evidence(scan=scan)
    bundle = readiness.build_action_coverage_bundle(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        )
    )
    applied = readiness.apply_action_coverage(evidence, bundle)
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    assert applied.evidence_blockers == ()
    row = summary["per_symbol"][HOLDING]
    assert row["coverage_outcome"] == "RECONCILED_EVENT"
    assert row["verified_absence"] is True
    new_scan = applied.scans[OPENING]
    holding = new_scan.action_checks[HOLDING]
    assert holding.coverage == "VERIFIED"
    assert holding.events == ()
    assert "DATED_WARNING" in holding.warnings
    assert "PRIOR_OBSERVATION:NSE_NOTICE:2026-12-18" in holding.warnings
    assert "ACTION_CANCELLED_RESOLVED:evt-1:2026-12-18:rec-2" in holding.warnings
    assert f"{HOLDING}:DATED_WARNING" in applied.evidence_warnings
    assert (
        f"{HOLDING}:PRIOR_OBSERVATION:NSE_NOTICE:2026-12-18"
        in applied.evidence_warnings
    )
    assert (
        f"{HOLDING}:ACTION_CANCELLED_RESOLVED:evt-1:2026-12-18:rec-2"
        in applied.evidence_warnings
    )
    assert applied.state_digest() != evidence.state_digest()


def test_apply_action_coverage_unresolved_symbol_gets_unsupported_identity_missing():
    scan = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(scan=scan)
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    applied = readiness.apply_action_coverage(
        evidence, bundle, required_symbols=("UNRESOLVED_XYZ",)
    )
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_IDENTITY_UNVERIFIED",
    ]
    row = summary["per_symbol"]["UNRESOLVED_XYZ"]
    assert row["coverage_outcome"] == "UNSUPPORTED_IDENTITY"
    assert row["coverage_outcome_detail"] == "IDENTITY_UNVERIFIED"
    assert row["action_check"] is None
    new_scan = applied.scans[OPENING]
    assert "UNRESOLVED_XYZ" not in new_scan.action_checks
    assert "ACTION_IDENTITY_UNVERIFIED" in applied.evidence_blockers
    assert "ACTION_COVERAGE_UNVERIFIED" in applied.evidence_blockers
    assert "ACTION_COVERAGE_MISSING" in applied.evidence_blockers
    assert summary["counts"]["UNSUPPORTED_IDENTITY"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == len(SHORTLIST)


def test_apply_action_coverage_without_scan_keeps_scans_object_and_merges():
    base = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    evidence = replace(
        base,
        latest_completed_session=None,
        evidence_blockers=("PRE_BLOCK",),
        evidence_warnings=("PRE_WARN",),
    )
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    source_sha = "a" * 64
    applied = readiness.apply_action_coverage(
        evidence,
        bundle,
        required_symbols=(HOLDING,),
        ledger_symbols=(SHORT2,),
        source_bundle_sha256=source_sha,
    )
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert applied.scans is evidence.scans
    assert summary["chain_status"] == "VERIFIED"
    assert summary["errors"] == []
    assert list(summary["per_symbol"]) == sorted([HOLDING, SHORT2])
    assert summary["blockers"] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_IDENTITY_UNVERIFIED",
    ]
    for sym in (HOLDING, SHORT2):
        row = summary["per_symbol"][sym]
        assert row["coverage_outcome"] == "UNSUPPORTED_IDENTITY"
        assert row["coverage_outcome_detail"] == "IDENTITY_UNVERIFIED"
        assert row["action_check"] is None
    assert applied.evidence_blockers == (
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_IDENTITY_UNVERIFIED",
        "PRE_BLOCK",
    )
    assert set(applied.evidence_warnings) == {
        "PRE_WARN",
        f"ACTION_COVERAGE_BUNDLE:{source_sha}",
        "ACTION_COVERAGE_CHAIN:VERIFIED:1:2026-12-18T15:30:00+05:30",
    }


def test_apply_action_coverage_with_invalid_request_time_is_safe_and_keeps_checks():
    scan = _scan(action_checks=_warning_action_checks())
    naive = datetime(2026, 12, 18, 16, 0)
    evidence = _evidence(
        request_time=naive,
        scan=scan,
        evidence_blockers=("PRE_BLOCK",),
        evidence_warnings=("PRE_WARN",),
    )
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    evidence_before = copy.deepcopy(evidence)
    applied = readiness.apply_action_coverage(
        evidence, bundle, required_symbols=(HOLDING,)
    )
    assert evidence == evidence_before
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_REQUIRED_INPUT_INVALID",
    ]
    assert summary["all_required_absence"] is False
    assert set(summary["per_symbol"]) == set(SHORTLIST)
    for row in summary["per_symbol"].values():
        assert row["coverage_outcome"] == "FAILED_LOOKUP"
        assert row["action_check"] is None
    new_scan = applied.scans[OPENING]
    assert new_scan is not scan
    for sym, check in scan.action_checks.items():
        assert new_scan.action_checks[sym] == check
        assert new_scan.action_checks[sym] is check
    assert "PRE_BLOCK" in applied.evidence_blockers
    assert "ACTION_REQUIRED_INPUT_INVALID" in applied.evidence_blockers
    assert "ACTION_COVERAGE_UNVERIFIED" in applied.evidence_blockers
    assert "PRE_WARN" in applied.evidence_warnings
    assert "ACTION_COVERAGE_CHAIN:BLOCKED:0:None" in applied.evidence_warnings
    assert f"ACTION_COVERAGE_BUNDLE:{summary['bundle_sha256']}" in (
        applied.evidence_warnings
    )


def test_apply_action_coverage_coverage_from_uses_min_scan_and_request_date():
    scan_older = _scan(
        session="2026-12-17",
        action_checks=_warning_action_checks(),
    )
    evidence_older = readiness.MarketEvidence(
        request_time=REQUEST_TIME,
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session="2026-12-17",
        current_session_open=None,
        current_session_close=None,
        scans={"2026-12-17": scan_older},
        quotes={},
        exchange_sessions=scan_older.reference_history["25"].sessions,
    )
    draft = _draft_with_event(
        _event(
            record_id="rec-1",
            event_id="evt-17",
            ex_date="2026-12-17",
        )
    )
    bundle = readiness.build_action_coverage_bundle(draft)
    applied = readiness.apply_action_coverage(evidence_older, bundle)
    summary = applied.action_coverage
    _assert_summary_invariants(summary)
    assert summary["window_from"] == "2026-12-17"
    assert summary["window_through"] == REQUEST_DATE
    assert summary["checked_through"] == REQUEST_DATE
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "KNOWN_ACTION"
    assert summary["per_symbol"][HOLDING]["active_event_ids"] == ["evt-17"]
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]

    scan_future = _scan(
        session="2026-12-19",
        action_checks=_warning_action_checks(),
    )
    evidence_future = readiness.MarketEvidence(
        request_time=REQUEST_TIME,
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session="2026-12-19",
        current_session_open=None,
        current_session_close=None,
        scans={"2026-12-19": scan_future},
        quotes={},
        exchange_sessions=scan_future.reference_history["25"].sessions,
    )
    zero_bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    applied_future = readiness.apply_action_coverage(evidence_future, zero_bundle)
    assert applied_future.action_coverage["window_from"] == REQUEST_DATE
    _assert_verified_absence(applied_future.action_coverage, SHORTLIST)

    invalid_scan = replace(_scan(), session="not-a-date")
    evidence_invalid = readiness.MarketEvidence(
        request_time=REQUEST_TIME,
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session=OPENING,
        current_session_open=None,
        current_session_close=None,
        scans={OPENING: invalid_scan},
        quotes={},
        exchange_sessions=invalid_scan.reference_history["25"].sessions,
    )
    applied_invalid = readiness.apply_action_coverage(evidence_invalid, zero_bundle)
    summary_invalid = applied_invalid.action_coverage
    _assert_summary_invariants(summary_invalid)
    assert summary_invalid["window_from"] == REQUEST_DATE
    _assert_verified_absence(summary_invalid, SHORTLIST)


def test_apply_action_coverage_state_digest_binds_bundle_bytes():
    scan = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(scan=scan)
    draft_a = _draft_with_event(source_artifact_sha256="b" * 64)
    draft_b = _draft_with_event(source_artifact_sha256="c" * 64)
    bundle_a = readiness.build_action_coverage_bundle(draft_a)
    bundle_b = readiness.build_action_coverage_bundle(draft_b)
    assert _sha(bundle_a) != _sha(bundle_b)
    applied_a = readiness.apply_action_coverage(
        evidence, bundle_a, source_bundle_sha256="1" * 64
    )
    applied_b = readiness.apply_action_coverage(
        evidence, bundle_b, source_bundle_sha256="2" * 64
    )
    assert applied_a.action_coverage["all_required_absence"] is False
    assert applied_b.action_coverage["all_required_absence"] is False
    assert (
        applied_a.action_coverage["per_symbol"][HOLDING]["coverage_outcome"]
        == "KNOWN_ACTION"
    )
    assert (
        applied_b.action_coverage["per_symbol"][HOLDING]["coverage_outcome"]
        == "KNOWN_ACTION"
    )
    assert applied_a.evidence_warnings != applied_b.evidence_warnings
    assert applied_a.state_digest() != applied_b.state_digest()
    assert applied_a.digest() != applied_b.digest()

    zero_a = readiness.build_action_coverage_bundle(
        _draft(
            releases=[_draft_release(release_seq=1, source_artifact_sha256="b" * 64)]
        )
    )
    zero_b = readiness.build_action_coverage_bundle(
        _draft(
            releases=[_draft_release(release_seq=1, source_artifact_sha256="c" * 64)]
        )
    )
    plain_a = readiness.apply_action_coverage(evidence, zero_a)
    plain_b = readiness.apply_action_coverage(evidence, zero_b)
    assert plain_a.action_coverage["bundle_sha256"] == _sha(zero_a)
    assert plain_b.action_coverage["bundle_sha256"] == _sha(zero_b)
    assert plain_a.action_coverage["all_required_absence"] is True
    assert plain_b.action_coverage["all_required_absence"] is True
    assert plain_a.evidence_warnings != plain_b.evidence_warnings
    assert plain_a.state_digest() != plain_b.state_digest()


def test_verify_source_bundle_sha256_is_reported_and_changes_summary():
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    summary_plain = _verify(bundle, required_symbols=(HOLDING,))
    summary_sha = _verify(
        bundle,
        required_symbols=(HOLDING,),
        source_bundle_sha256="9" * 64,
    )
    _assert_summary_invariants(summary_plain)
    _assert_summary_invariants(summary_sha)
    assert summary_plain["bundle_sha256"] == _sha(bundle)
    assert summary_sha["bundle_sha256"] == "9" * 64
    assert summary_sha != summary_plain


# ---------------------------------------------------------------------------
# 12. Secret markers and privacy (acceptance 11)
# ---------------------------------------------------------------------------


CONTRACT_SECRET_FIELDS = [
    ("contract_id", ("contract_id",)),
    ("provider", ("provider",)),
    ("product_code", ("product_code",)),
    ("publisher", ("publisher",)),
    ("provenance_note", ("provenance_note",)),
    ("license.license_id", ("license", "license_id")),
    ("license.license_ref", ("license", "license_ref")),
]


def _secret_token(marker):
    return f"SYNTH-{marker.upper()}-END"


@pytest.mark.parametrize(("field_name", "path"), CONTRACT_SECRET_FIELDS)
@pytest.mark.parametrize("marker", SECRET_MARKERS)
def test_secret_markers_rejected_in_contract_fields(field_name, path, marker):
    value = _secret_token(marker)
    contract = _mutate(_contract(), path, value)
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness._validate_action_source_contract(contract)
    assert excinfo.value.code == "ACTION_SECRET_MATERIAL_REJECTED"
    rendered = str(excinfo.value).lower()
    assert marker.lower() not in rendered
    assert value.lower() not in rendered

    draft = _draft(contract=contract)
    draft_before = copy.deepcopy(draft)
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness.build_action_coverage_bundle(draft)
    assert excinfo.value.code == "ACTION_SECRET_MATERIAL_REJECTED"
    assert marker.lower() not in str(excinfo.value).lower()
    assert value.lower() not in str(excinfo.value).lower()
    assert draft == draft_before

    summary = _verify(_pack_for_verifier(draft), required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_SECRET_MATERIAL_REJECTED")
    serialized = json.dumps(summary, allow_nan=False).lower()
    assert marker.lower() not in serialized
    assert value.lower() not in serialized


@pytest.mark.parametrize("marker", SECRET_MARKERS)
def test_secret_markers_rejected_in_provenance_receipt(marker):
    value = _secret_token(marker)
    draft = _mutate(
        _draft_with_event(),
        ("releases", 0, "provenance_receipt"),
        value,
    )
    draft_before = copy.deepcopy(draft)
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness.build_action_coverage_bundle(draft)
    assert excinfo.value.code == "ACTION_SECRET_MATERIAL_REJECTED"
    assert value.lower() not in str(excinfo.value).lower()
    assert marker.lower() not in str(excinfo.value).lower()
    assert draft == draft_before
    summary = _verify(_pack_for_verifier(draft), required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_SECRET_MATERIAL_REJECTED")
    serialized = json.dumps(summary, allow_nan=False).lower()
    assert value.lower() not in serialized
    assert marker.lower() not in serialized


SECRET_CASE_VARIANTS = [
    "API_KEY=abc",
    "Authorization: Bearer xyz",
    "TOKEN=abc",
    "Client_Secret=abc",
    "MyPassword123",
    "ApiKey",
    "Bearer abc",
    "password-hunter2",
]


@pytest.mark.parametrize(
    "field", ["contract_id", "provenance_note", "license_ref", "provenance_receipt"]
)
@pytest.mark.parametrize("value", SECRET_CASE_VARIANTS)
def test_secret_marker_case_variants_rejected(field, value):
    if field == "provenance_receipt":
        draft = _mutate(
            _draft_with_event(),
            ("releases", 0, "provenance_receipt"),
            value,
        )
    elif field == "license_ref":
        contract = _mutate(_contract(), ("license", "license_ref"), value)
        draft = _draft(contract=contract)
    else:
        contract = _mutate(_contract(), (field,), value)
        draft = _draft(contract=contract)
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness.build_action_coverage_bundle(draft)
    assert excinfo.value.code == "ACTION_SECRET_MATERIAL_REJECTED"
    message = str(excinfo.value).lower()
    assert value.lower() not in message
    for marker in SECRET_MARKERS:
        assert marker not in message
    summary = _verify(_pack_for_verifier(draft), required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_SECRET_MATERIAL_REJECTED")
    serialized = json.dumps(summary, allow_nan=False).lower()
    assert value.lower() not in serialized
    for marker in SECRET_MARKERS:
        assert marker not in serialized


def _run_cli_subprocess(args, *, env_extra=None):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    python_path = os.pathsep.join(
        [
            str(_ROOT / "research" / "rotation_challenger"),
            str(_ROOT / "src"),
            str(_ROOT),
        ]
    )
    if env.get("PYTHONPATH"):
        python_path = python_path + os.pathsep + env["PYTHONPATH"]
    env["PYTHONPATH"] = python_path
    if env_extra:
        env.update(env_extra)
    return subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-B",
            str(_ROOT / "research" / "rotation_challenger" / "rotation4_readiness.py"),
            *args,
        ],
        cwd=_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_cli_secret_material_never_echoed_in_stdout_or_stderr(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    embedded_text = "API_KEY=SYNTH-SECRET-VALUE-123"
    marked_contract = _mutate(_contract(), ("contract_id",), embedded_text)
    draft_path = _write_private(
        tmp_path / "secret-draft.json",
        json.dumps(_draft(contract=marked_contract)),
    )
    output_path = cache / "swing-trading-ai-assistant" / "tmp" / "should-not-exist.json"
    env = {"XDG_CACHE_HOME": str(cache)}
    packed = _run_cli_subprocess(
        [
            "pack-action-coverage",
            "--input",
            str(draft_path),
            "--output",
            str(output_path),
        ],
        env_extra=env,
    )
    assert packed.returncode == 2
    assert packed.stderr == ""
    assert json.loads(packed.stdout) == {
        "status": "BLOCKED",
        "error": "ACTION_SECRET_MATERIAL_REJECTED",
    }
    assert embedded_text.lower() not in (packed.stdout + packed.stderr).lower()
    for marker in SECRET_MARKERS:
        assert marker not in (packed.stdout + packed.stderr).lower()
    assert not output_path.exists()

    bundle_path = _write_private(
        tmp_path / "secret-bundle.json",
        _bundle_bytes(_pack_for_verifier(_draft(contract=marked_contract))),
    )
    verified = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(bundle_path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--security",
            f"{HOLDING}:{SECURITIES[HOLDING].isin}:EQ",
        ]
    )
    assert verified.returncode == 2
    assert verified.stderr == ""
    payload = json.loads(verified.stdout)
    assert payload["status"] == "BLOCKED"
    assert "ACTION_SECRET_MATERIAL_REJECTED" in payload["blockers"]
    assert payload["error"] == payload["blockers"][0]
    combined = (verified.stdout + verified.stderr).lower()
    assert embedded_text.lower() not in combined
    for marker in SECRET_MARKERS:
        assert marker not in combined


def test_clean_report_summary_and_text_contain_no_secrets_or_paths(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    scan = _scan(action_checks=_warning_action_checks())
    evidence = _evidence(scan=scan)
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    review = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert review["orders_submitted"] == 0
    assert review["live_trading_enabled"] is False
    assert review["manual_execution_only"] is True
    serialized_report = json.dumps(review, allow_nan=False)
    lowered_report = serialized_report.lower()
    for marker in SECRET_MARKERS:
        assert marker not in lowered_report
    assert str(tmp_path) not in serialized_report
    assert "/home/" not in serialized_report
    assert "## Corporate action coverage" in readiness.render_report_text(review)
    summary = review["action_coverage"]
    _assert_summary_invariants(summary)
    serialized_summary = json.dumps(summary, allow_nan=False).lower()
    for marker in SECRET_MARKERS:
        assert marker not in serialized_summary
    assert str(tmp_path) not in serialized_summary
    text = readiness.render_report_text(review)
    assert str(tmp_path) not in text
    lowered_text = text.lower()
    for marker in SECRET_MARKERS:
        assert marker not in lowered_text


# ---------------------------------------------------------------------------
# 13. Private file security, loaders, packer and pack/verify CLI (10, 13)
# ---------------------------------------------------------------------------


def _setup_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    app_dir = cache / "swing-trading-ai-assistant"
    app_dir.mkdir(mode=0o700)
    private_root = app_dir / "tmp"
    private_root.mkdir(mode=0o700)
    return cache, private_root


def test_load_action_coverage_file_valid_returns_document_and_sha(tmp_path):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    path = _write_bundle(tmp_path / "bundle.json", bundle)
    doc, sha = readiness._load_action_coverage_file(path)
    assert doc == bundle
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert readiness.load_action_coverage_evidence(path) == bundle
    spaced = tmp_path / "spaced.json"
    _write_private(
        spaced,
        json.dumps(bundle, indent=2, sort_keys=True) + "\n",
    )
    spaced_doc, spaced_sha = readiness._load_action_coverage_file(spaced)
    assert spaced_doc == bundle
    assert spaced_sha == hashlib.sha256(spaced.read_bytes()).hexdigest()


LOADER_SCHEMA_INVALID_DOCS = [
    None,
    1,
    "x",
    [],
    {},
]


@pytest.mark.parametrize("doc", LOADER_SCHEMA_INVALID_DOCS)
def test_loader_rejects_non_dict_or_bad_schema_documents(tmp_path, doc):
    path = _write_private(tmp_path / "bad-schema.json", json.dumps(doc))
    assert (
        _expect_error_code(readiness._load_action_coverage_file, path)
        == "ACTION_COVERAGE_SCHEMA_INVALID"
    )
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, path)
        == "ACTION_COVERAGE_SCHEMA_INVALID"
    )


@pytest.mark.parametrize(
    "doc",
    [
        {"schema": COVERAGE_SCHEMA, "contract": {}, "releases": []},
    ],
)
def test_loader_only_validates_schema_not_chain_semantics(tmp_path, doc):
    path = _write_private(tmp_path / "schema-only.json", json.dumps(doc))
    loaded, sha = readiness._load_action_coverage_file(path)
    assert loaded == doc
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert readiness.load_action_coverage_evidence(path) == doc


def test_loader_accepts_schema_valid_semantically_invalid_bundle(tmp_path):
    contract = _mutate(_contract(), ("source_kind",), "PUBLIC_PRESS_CSV")
    doc = _pack_for_verifier(_draft(contract=contract))
    path = _write_bundle(tmp_path / "semantic-bad.json", doc)
    loaded = readiness.load_action_coverage_evidence(path)
    assert loaded == doc
    summary = _verify(loaded, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    _assert_structural_error(summary, "ACTION_CONTRACT_SOURCE_KIND_INVALID")


@pytest.mark.parametrize("mode", [0o644, 0o660, 0o640, 0o400, 0o700, 0o666])
def test_loader_rejects_non_0600_file_modes(tmp_path, mode):
    path = _write_bundle(
        tmp_path / "bundle.json",
        readiness.build_action_coverage_bundle(_zero_event_draft()),
        mode=mode,
    )
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, path)
        == "UNSAFE_PRIVATE_INPUT"
    )
    assert (
        _expect_error_code(readiness._load_action_coverage_file, path)
        == "UNSAFE_PRIVATE_INPUT"
    )


def test_loader_rejects_symlink_hardlink_directory_and_dotdot(tmp_path):
    _secure_tmp(tmp_path)
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    real = _write_bundle(tmp_path / "real.json", bundle)
    symlink = tmp_path / "link.json"
    symlink.symlink_to(real)
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, symlink)
        == "UNSAFE_PRIVATE_INPUT"
    )

    real_dir = tmp_path / "real-dir"
    real_dir.mkdir(mode=0o700)
    nested = _write_bundle(real_dir / "bundle.json", bundle)
    link_dir = tmp_path / "link-dir"
    link_dir.symlink_to(real_dir, target_is_directory=True)
    assert (
        _expect_error_code(
            readiness.load_action_coverage_evidence, link_dir / "bundle.json"
        )
        == "UNSAFE_PRIVATE_INPUT"
    )

    hardlink = tmp_path / "hard.json"
    os.link(nested, hardlink)
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, hardlink)
        == "UNSAFE_PRIVATE_INPUT"
    )
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, nested)
        == "UNSAFE_PRIVATE_INPUT"
    )

    directory = tmp_path / "dir-path"
    directory.mkdir(mode=0o700)
    directory_code = _expect_error_code(
        readiness.load_action_coverage_evidence, directory
    )
    assert directory_code in {"UNSAFE_PRIVATE_INPUT", "PRIVATE_INPUT_MISSING"}

    sub = tmp_path / "sub"
    sub.mkdir(mode=0o700)
    dotted = tmp_path / "sub" / ".." / "real.json"
    assert ".." in dotted.parts
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, dotted)
        == "UNSAFE_PRIVATE_INPUT"
    )


def test_loader_missing_empty_and_oversized_files(tmp_path):
    missing = tmp_path / "missing.json"
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, missing)
        == "PRIVATE_INPUT_MISSING"
    )
    empty = _write_private(tmp_path / "empty.json", b"")
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, empty)
        == "UNSAFE_PRIVATE_INPUT"
    )
    oversized = _write_private(tmp_path / "oversized.json", b" " * 2_000_001)
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, oversized)
        == "UNSAFE_PRIVATE_INPUT"
    )


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff\xfe",
        b'{"schema":"rotation4-action-coverage@v1"}\x00',
        b"{not json",
        b'{"schema":"rotation4-action-coverage@v1"} trailing',
        b'{"schema":"rotation4-action-coverage@v1","contract":{"x":NaN},"releases":[]}',
        b'{"schema":"rotation4-action-coverage@v1","contract":{"x":Infinity},"releases":[]}',
        b'{"schema":"rotation4-action-coverage@v1","contract":{"x":-Infinity},"releases":[]}',
        b'{"schema":"rotation4-action-coverage@v1","contract":{"x":1e999},"releases":[]}',
    ],
)
def test_loader_rejects_invalid_utf8_nul_nan_and_bad_json(tmp_path, raw):
    path = _write_private(tmp_path / "invalid.json", raw)
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, path)
        == "ACTION_COVERAGE_JSON_INVALID"
    )


@pytest.mark.parametrize(
    "raw",
    [
        '{"schema": "rotation4-action-coverage@v1", "schema": "rotation4-action-coverage@v1", "contract": {}, "releases": []}',
        '{"schema": "rotation4-action-coverage@v1", "contract": {"contract_id": "a", "contract_id": "b"}, "releases": []}',
        '{"schema": "rotation4-action-coverage@v1", "contract": {}, "releases": [{"release_seq": 1, "release_seq": 1}]}',
        '{"schema": "rotation4-action-coverage@v1", "contract": {}, "releases": [{"pages": [{"page_index": 1, "page_index": 2}]}]}',
    ],
)
def test_loader_rejects_duplicate_json_keys(tmp_path, raw):
    path = _write_private(tmp_path / "duplicate.json", raw)
    assert (
        _expect_error_code(readiness.load_action_coverage_evidence, path)
        == "ACTION_COVERAGE_DUPLICATE_KEY"
    )
    assert (
        _expect_error_code(readiness._load_action_coverage_file, path)
        == "ACTION_COVERAGE_DUPLICATE_KEY"
    )


def test_build_action_coverage_bundle_deterministic_and_pure():
    draft = _draft(
        releases=[
            _draft_release(
                release_seq=1,
                pages=[
                    _page(
                        [_event(record_id="rec-1", event_id="evt-1")],
                        page_index=1,
                    ),
                    _page([], page_index=2),
                ],
            )
        ]
    )
    before = copy.deepcopy(draft)
    first = readiness.build_action_coverage_bundle(draft)
    second = readiness.build_action_coverage_bundle(draft)
    assert first == second
    assert first == _pack_for_verifier(draft)
    assert draft == before
    for source_kind in SOURCE_KINDS:
        contract = _contract(source_kind=source_kind)
        by_kind = readiness.build_action_coverage_bundle(_draft(contract=contract))
        assert by_kind["contract"]["source_kind"] == source_kind
        assert by_kind == _pack_for_verifier(_draft(contract=contract))
    summary = _verify(first, required_symbols=(HOLDING,))
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "KNOWN_ACTION"


def test_pack_action_coverage_valid_writes_0600_private_file(tmp_path, monkeypatch):
    _cache_base, private_root = _setup_cache(tmp_path, monkeypatch)
    draft = _draft_with_event()
    draft_before = copy.deepcopy(draft)
    input_path = _write_private(
        tmp_path / "draft.json",
        json.dumps(draft),
    )
    input_bytes = input_path.read_bytes()
    output_path = private_root / "nested" / "bundle.json"
    result = readiness.pack_action_coverage(input_path, output_path)
    assert set(result) == {"status", "output", "bundle_sha256", "release_count"}
    assert result["status"] == "PACKED"
    assert result["release_count"] == 1
    assert Path(result["output"]) == output_path
    assert output_path.is_file()
    assert output_path.stat().st_mode & 0o777 == 0o600
    assert output_path.parent.stat().st_mode & 0o077 == 0
    raw = output_path.read_bytes()
    assert result["bundle_sha256"] == hashlib.sha256(raw).hexdigest()
    assert raw.endswith(b"\n")
    expected = readiness.build_action_coverage_bundle(draft)
    assert json.loads(raw.decode("utf-8")) == expected
    assert input_path.read_bytes() == input_bytes
    assert draft == draft_before


@pytest.mark.parametrize(
    ("draft", "code"),
    [
        (
            _mutate(_draft_with_event(), ("releases", 0, "control_total"), 2),
            "ACTION_CONTROL_TOTAL_MISMATCH",
        ),
        (
            _draft(contract=_contract(source_kind="PUBLIC_PRESS_CSV")),
            "ACTION_CONTRACT_SOURCE_KIND_INVALID",
        ),
        (_draft(releases=[]), "ACTION_RELEASE_SEQUENCE_INVALID"),
        (
            _draft_with_event(_event(isin="BAD")),
            "ACTION_INVALID_ISIN",
        ),
    ],
)
def test_pack_action_coverage_invalid_draft_does_not_create_or_overwrite_output(
    tmp_path, monkeypatch, draft, code
):
    _cache_base, private_root = _setup_cache(tmp_path, monkeypatch)
    input_path = _write_private(tmp_path / "draft.json", json.dumps(draft))
    input_bytes = input_path.read_bytes()
    output_path = private_root / "out.json"
    assert (
        _expect_error_code(readiness.pack_action_coverage, input_path, output_path)
        == code
    )
    assert not output_path.exists()
    _write_private(output_path, "KEEP")
    assert (
        _expect_error_code(readiness.pack_action_coverage, input_path, output_path)
        == code
    )
    assert output_path.read_text() == "KEEP"
    assert input_path.read_bytes() == input_bytes


def test_pack_action_coverage_invalid_input_files_and_output_path(
    tmp_path, monkeypatch
):
    _cache_base, private_root = _setup_cache(tmp_path, monkeypatch)
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    output_path = private_root / "out.json"
    path_0644 = _write_bundle(tmp_path / "wide.json", bundle, mode=0o644)
    assert (
        _expect_error_code(readiness.pack_action_coverage, path_0644, output_path)
        == "UNSAFE_PRIVATE_INPUT"
    )
    assert not output_path.exists()
    missing = tmp_path / "missing.json"
    assert (
        _expect_error_code(readiness.pack_action_coverage, missing, output_path)
        == "PRIVATE_INPUT_MISSING"
    )
    duplicate = _write_private(
        tmp_path / "duplicate.json",
        '{"schema":"rotation4-action-coverage-draft@v1","schema":"x"}',
    )
    assert (
        _expect_error_code(readiness.pack_action_coverage, duplicate, output_path)
        == "ACTION_COVERAGE_DUPLICATE_KEY"
    )
    nan_draft = _write_private(
        tmp_path / "nan-draft.json",
        '{"schema":"rotation4-action-coverage-draft@v1","contract":{},"releases":[NaN]}',
    )
    assert (
        _expect_error_code(readiness.pack_action_coverage, nan_draft, output_path)
        == "ACTION_COVERAGE_JSON_INVALID"
    )
    valid_input = _write_private(
        tmp_path / "draft.json", json.dumps(_zero_event_draft())
    )
    outside = tmp_path / "outside.json"
    assert (
        _expect_error_code(readiness.pack_action_coverage, valid_input, outside)
        == "OUTPUT_NOT_IN_PRIVATE_CACHE"
    )
    assert not outside.exists()
    outside_file = _write_private(tmp_path / "keep.txt", "ORIGINAL")
    symlink_output = private_root / "symlink-out.json"
    symlink_output.symlink_to(outside_file)
    assert (
        _expect_error_code(readiness.pack_action_coverage, valid_input, symlink_output)
        == "UNSAFE_OUTPUT_PATH"
    )
    assert outside_file.read_text() == "ORIGINAL"


@pytest.mark.parametrize(
    "command",
    ["pack-action-coverage", "verify-action-coverage", "review", "opening-proposal"],
)
def test_cli_subprocess_new_and_existing_commands_help(command):
    result = _run_cli_subprocess([command, "--help"])
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "usage" in result.stdout.lower()


def test_cli_subprocess_review_help_mentions_action_coverage():
    result = _run_cli_subprocess(["review", "--help"])
    assert result.returncode == 0
    assert "--action-coverage" in result.stdout


def test_cli_subprocess_pack_action_coverage_valid(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    draft = _draft_with_event()
    input_path = _write_private(tmp_path / "draft.json", json.dumps(draft))
    output_path = cache / "swing-trading-ai-assistant" / "tmp" / "cli" / "bundle.json"
    result = _run_cli_subprocess(
        [
            "pack-action-coverage",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
        ],
        env_extra={"XDG_CACHE_HOME": str(cache)},
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {"status", "output", "bundle_sha256"}
    assert payload["status"] == "PACKED"
    assert Path(payload["output"]) == output_path
    assert output_path.stat().st_mode & 0o777 == 0o600
    raw = output_path.read_bytes()
    assert payload["bundle_sha256"] == hashlib.sha256(raw).hexdigest()
    assert json.loads(raw.decode("utf-8")) == readiness.build_action_coverage_bundle(
        draft
    )


@pytest.mark.parametrize(
    ("draft", "code"),
    [
        (
            _mutate(_draft_with_event(), ("releases", 0, "control_total"), 2),
            "ACTION_CONTROL_TOTAL_MISMATCH",
        ),
        (
            _draft(contract=_contract(source_kind="PUBLIC_PRESS_CSV")),
            "ACTION_CONTRACT_SOURCE_KIND_INVALID",
        ),
        (
            _mutate(
                _draft_with_event(),
                ("releases", 0, "provenance_receipt"),
                "x" * 513,
            ),
            "ACTION_PROVENANCE_INVALID",
        ),
    ],
)
def test_cli_subprocess_pack_action_coverage_invalid(tmp_path, draft, code):
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    input_path = _write_private(tmp_path / "draft.json", json.dumps(draft))
    output_path = cache / "swing-trading-ai-assistant" / "tmp" / "bundle.json"
    result = _run_cli_subprocess(
        [
            "pack-action-coverage",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
        ],
        env_extra={"XDG_CACHE_HOME": str(cache)},
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {"status": "BLOCKED", "error": code}
    assert not output_path.exists()


def test_cli_subprocess_verify_action_coverage_zero_event_and_counts(tmp_path):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    path = _write_bundle(tmp_path / "zero.json", bundle)
    file_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    args = [
        "verify-action-coverage",
        "--input",
        str(path),
        "--requested-at",
        REQUEST_TIME.isoformat(),
        "--security",
        f"{HOLDING}:{SECURITIES[HOLDING].isin}:EQ",
    ]
    result = _run_cli_subprocess(args)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {
        "status",
        "chain_status",
        "all_required_absence",
        "releases_applied",
        "release_count_total",
        "excluded_after_cutoff",
        "bundle_sha256",
        "contract_digest",
        "counts",
    }
    assert payload["status"] == "VERIFIED"
    assert payload["chain_status"] == "VERIFIED"
    assert payload["all_required_absence"] is True
    assert payload["releases_applied"] == 1
    assert payload["release_count_total"] == 1
    assert payload["excluded_after_cutoff"] == 0
    assert payload["bundle_sha256"] == file_sha
    assert payload["contract_digest"] == _sha(bundle["contract"])
    assert payload["counts"] == {**dict.fromkeys(OUTCOMES, 0), "VERIFIED_ABSENCE": 1}

    two = _run_cli_subprocess(
        [
            *args,
            "--security",
            f"{SHORT2}:{SECURITIES[SHORT2].isin}:EQ",
        ]
    )
    assert two.returncode == 0
    assert two.stderr == ""
    two_payload = json.loads(two.stdout)
    assert two_payload["counts"] == {
        **dict.fromkeys(OUTCOMES, 0),
        "VERIFIED_ABSENCE": 2,
    }
    assert sum(two_payload["counts"].values()) == 2
    assert two_payload["all_required_absence"] is True

    no_security = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
        ]
    )
    assert no_security.returncode == 0
    assert no_security.stderr == ""
    no_sec_payload = json.loads(no_security.stdout)
    assert no_sec_payload["status"] == "VERIFIED"
    assert no_sec_payload["all_required_absence"] is True
    assert no_sec_payload["counts"] == dict.fromkeys(OUTCOMES, 0)

    window = _run_cli_subprocess(
        [
            *args,
            "--window-from",
            "2026-12-17",
        ]
    )
    assert window.returncode == 0
    assert window.stderr == ""
    assert json.loads(window.stdout)["status"] == "VERIFIED"


def test_cli_subprocess_verify_action_coverage_blocked_results(tmp_path):
    active = readiness.build_action_coverage_bundle(_draft_with_event())
    active_path = _write_bundle(tmp_path / "active.json", active)
    result = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(active_path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--security",
            f"{HOLDING}:{SECURITIES[HOLDING].isin}:EQ",
        ]
    )
    assert result.returncode == 2
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {
        "status",
        "error",
        "blockers",
        "chain_status",
        "all_required_absence",
        "counts",
    }
    assert payload["status"] == "BLOCKED"
    assert payload["chain_status"] == "VERIFIED"
    assert payload["all_required_absence"] is False
    assert payload["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert payload["error"] == "KNOWN_CORPORATE_ACTION"
    assert payload["counts"] == {**dict.fromkeys(OUTCOMES, 0), "KNOWN_ACTION": 1}

    sibling = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(active_path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--security",
            f"{SHORT2}:{SECURITIES[SHORT2].isin}:EQ",
        ]
    )
    assert sibling.returncode == 0
    assert sibling.stderr == ""
    sibling_payload = json.loads(sibling.stdout)
    assert sibling_payload["status"] == "VERIFIED"
    assert sibling_payload["all_required_absence"] is True
    assert sibling_payload["counts"] == {
        **dict.fromkeys(OUTCOMES, 0),
        "VERIFIED_ABSENCE": 1,
    }

    zero = readiness.build_action_coverage_bundle(_zero_event_draft())
    zero_path = _write_bundle(tmp_path / "zero.json", zero)
    series_uncovered = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(zero_path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--security",
            f"{SHORT2}:{SECURITIES[SHORT2].isin}:BE",
        ]
    )
    assert series_uncovered.returncode == 2
    assert series_uncovered.stderr == ""
    uncovered_payload = json.loads(series_uncovered.stdout)
    assert uncovered_payload["status"] == "BLOCKED"
    assert uncovered_payload["chain_status"] == "VERIFIED"
    assert uncovered_payload["all_required_absence"] is False
    assert uncovered_payload["blockers"] == sorted(
        ["ACTION_COVERAGE_UNVERIFIED", "ACTION_SERIES_UNCOVERED"]
    )
    assert uncovered_payload["error"] == uncovered_payload["blockers"][0]
    assert uncovered_payload["counts"] == {
        **dict.fromkeys(OUTCOMES, 0),
        "UNSUPPORTED_IDENTITY": 1,
    }

    bad_isin = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(zero_path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--security",
            f"{HOLDING}:INE0001A0104:EQ",
        ]
    )
    assert bad_isin.returncode == 2
    assert bad_isin.stderr == ""
    bad_payload = json.loads(bad_isin.stdout)
    assert bad_payload["blockers"] == sorted(
        ["ACTION_COVERAGE_UNVERIFIED", "ACTION_IDENTITY_UNVERIFIED"]
    )
    assert bad_payload["error"] == bad_payload["blockers"][0]
    assert bad_payload["counts"] == {
        **dict.fromkeys(OUTCOMES, 0),
        "UNSUPPORTED_IDENTITY": 1,
    }


@pytest.mark.parametrize(
    "security_args",
    [
        ["--security", "RELIANCE"],
        ["--security", "RELIANCE:INE0001A0103"],
        ["--security", "RELIANCE:INE0001A0103:EQ:EXTRA"],
        ["--security", ":INE0001A0103:EQ"],
        ["--security", "RELIANCE::EQ"],
        ["--security", "RELIANCE:INE0001A0103:"],
        ["--security", " RELIANCE:INE0001A0103:EQ"],
        ["--security", "RELIANCE:INE0001A0103: EQ"],
        ["--security", "RELIANCE:INE0001A0103:EQ "],
        [
            "--security",
            "RELIANCE:INE0001A0103:EQ",
            "--security",
            "RELIANCE:INE0001A0103:EQ",
        ],
    ],
)
def test_cli_subprocess_verify_action_coverage_security_arg_errors(
    tmp_path, security_args
):
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    path = _write_bundle(tmp_path / "zero.json", bundle)
    result = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            *security_args,
        ]
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "ACTION_SECURITY_ARG_INVALID",
    }


@pytest.mark.parametrize(
    ("raw", "mode", "code"),
    [
        ("valid", 0o644, "UNSAFE_PRIVATE_INPUT"),
        ("duplicate", 0o600, "ACTION_COVERAGE_DUPLICATE_KEY"),
        ("wrong_schema", 0o600, "ACTION_COVERAGE_SCHEMA_INVALID"),
        ("nan", 0o600, "ACTION_COVERAGE_JSON_INVALID"),
    ],
)
def test_cli_subprocess_verify_action_coverage_file_errors(tmp_path, raw, mode, code):
    if raw == "valid":
        path = _write_bundle(
            tmp_path / "bundle.json",
            readiness.build_action_coverage_bundle(_zero_event_draft()),
            mode=mode,
        )
    elif raw == "duplicate":
        path = _write_private(
            tmp_path / "bundle.json",
            '{"schema":"rotation4-action-coverage@v1","schema":"rotation4-action-coverage@v1","contract":{},"releases":[]}',
            mode=mode,
        )
    elif raw == "wrong_schema":
        path = _write_private(
            tmp_path / "bundle.json",
            '{"schema":"bad","contract":{},"releases":[]}',
            mode=mode,
        )
    else:
        path = _write_private(
            tmp_path / "bundle.json",
            '{"schema":"rotation4-action-coverage@v1","contract":{"x":NaN},"releases":[]}',
            mode=mode,
        )
    result = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
        ]
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {"status": "BLOCKED", "error": code}


def test_cli_subprocess_verify_action_coverage_missing_file(tmp_path):
    result = _run_cli_subprocess(
        [
            "verify-action-coverage",
            "--input",
            str(tmp_path / "missing.json"),
            "--requested-at",
            REQUEST_TIME.isoformat(),
        ]
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "PRIVATE_INPUT_MISSING",
    }


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("bad_schema", "ACTION_COVERAGE_SCHEMA_INVALID"),
        ("wide", "UNSAFE_PRIVATE_INPUT"),
        ("missing", "PRIVATE_INPUT_MISSING"),
    ],
)
def test_cli_subprocess_review_action_coverage_prevalidation(tmp_path, case, code):
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    if case == "bad_schema":
        path = _write_private(
            tmp_path / "bundle.json",
            '{"schema":"bad","contract":{},"releases":[]}',
        )
    elif case == "wide":
        path = _write_bundle(
            tmp_path / "bundle.json",
            readiness.build_action_coverage_bundle(_zero_event_draft()),
            mode=0o644,
        )
    else:
        path = tmp_path / "missing.json"
    result = _run_cli_subprocess(
        [
            "review",
            "--data-root",
            str(root),
            "--action-coverage",
            str(path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
        ],
        env_extra={"XDG_CACHE_HOME": str(cache)},
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {"status": "BLOCKED", "error": code}


# ---------------------------------------------------------------------------
# 14. run_review integration, render and digest binding (2, 12, 13)
# ---------------------------------------------------------------------------


def _recomputed_report_digest(report):
    return readiness.canonical_digest(
        {
            key: value
            for key, value in report.items()
            if key not in {"report_digest", "review_id", "status"}
        }
    )


def test_run_review_warning_baseline_blocks_and_zero_bundle_upgrades(tmp_path):
    ledger, ledger_path = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    baseline_evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    ledger_before = copy.deepcopy(ledger)
    snapshot_before = copy.deepcopy(snapshot)
    baseline = _run_review(
        ledger,
        snapshot,
        baseline_evidence,
        request_time=REQUEST_TIME,
    )
    assert ledger == ledger_before
    assert snapshot == snapshot_before
    assert baseline["assessment_status"] == "BLOCKED"
    assert baseline["blockers"] == ["ACTION_COVERAGE_UNVERIFIED"]
    assert baseline["allocation_plan"] is None
    assert baseline["manual_entry_table"] == []
    assert "action_coverage" not in baseline
    assert baseline["report_digest"] == _recomputed_report_digest(baseline)
    baseline_check = next(
        item
        for item in baseline["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert baseline_check["status"] == "BLOCKED"
    assert "## Corporate action coverage" not in readiness.render_report_text(baseline)

    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    upgraded = _run_review(
        ledger,
        snapshot,
        baseline_evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert upgraded["assessment_status"] == "VERIFIED_REVIEW", upgraded["blockers"]
    assert upgraded["blockers"] == []
    assert upgraded["allocation_plan"] is not None
    assert upgraded["manual_entry_table"]
    assert "action_coverage" in upgraded
    summary = upgraded["action_coverage"]
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, sorted(SYMBOLS))
    assert summary["bundle_sha256"] == _sha(bundle)
    assert set(summary["per_symbol"]) == set(SYMBOLS)
    assert summary["counts"]["VERIFIED_ABSENCE"] == len(SYMBOLS)
    assert upgraded["report_digest"] == _recomputed_report_digest(upgraded)
    assert upgraded["review_id"] == upgraded["report_digest"][:16]
    assert upgraded["status"] == "VERIFIED_REVIEW"
    rows = upgraded["action_checks"]
    assert set(rows) == set(SYMBOLS)
    assert all(row["status"] == "VERIFIED_ABSENCE" for row in rows.values())
    upgraded_check = next(
        item
        for item in upgraded["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert upgraded_check["status"] == "PASS"
    for sym in SYMBOLS:
        assert f"{sym}:POSITIVE_ONLY" in upgraded["warnings"]
    assert f"ACTION_COVERAGE_BUNDLE:{_sha(bundle)}" in upgraded["warnings"]
    assert (
        "ACTION_COVERAGE_CHAIN:VERIFIED:1:2026-12-18T15:30:00+05:30"
        in upgraded["warnings"]
    )
    assert upgraded["orders_submitted"] == 0
    assert upgraded["live_trading_enabled"] is False
    assert upgraded["manual_execution_only"] is True
    recorded = readiness.record_review(ledger_path, upgraded)
    assert recorded["status"] == "REVIEW_RECORDED"
    assert len(readiness.load_ledger(ledger_path)["reviews"]) == 1
    assert (
        readiness.replay_ledger(readiness.load_ledger(ledger_path))["status"]
        == "REPLAY_MATCH"
    )


def test_run_review_active_event_bundle_blocks_verified_baseline(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    evidence = _evidence()
    baseline = _run_review(ledger, snapshot, evidence, request_time=REQUEST_TIME)
    assert baseline["assessment_status"] == "VERIFIED_REVIEW"
    assert baseline["blockers"] == []
    assert "action_coverage" not in baseline
    assert "## Corporate action coverage" not in readiness.render_report_text(baseline)
    bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    blocked = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert blocked["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert blocked["allocation_plan"] is None
    assert blocked["manual_entry_table"] == []
    assert blocked["report_digest"] == _recomputed_report_digest(blocked)
    summary = blocked["action_coverage"]
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is False
    assert summary["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert summary["counts"]["KNOWN_ACTION"] == 1
    assert blocked["action_checks"][HOLDING]["status"] == "KNOWN_ACTION"
    assert blocked["action_checks"][HOLDING]["events"]
    checklist = next(
        item
        for item in blocked["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert checklist["status"] == "BLOCKED"


def test_run_review_cancellation_reconciles_prior_event_preserving_warnings(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    checks = _action_checks()
    checks[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="VERIFIED",
        checked_through=OPENING,
        events=("NSE_NOTICE:2026-12-18",),
        warnings=("DATED_WARN",),
    )
    evidence = _evidence(scan=_scan(action_checks=checks))
    baseline = _run_review(ledger, snapshot, evidence, request_time=REQUEST_TIME)
    assert baseline["assessment_status"] == "BLOCKED"
    assert "KNOWN_CORPORATE_ACTION" in baseline["blockers"]
    assert baseline["action_checks"][HOLDING]["status"] == "KNOWN_ACTION"
    assert baseline["allocation_plan"] is None

    bundle = readiness.build_action_coverage_bundle(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        )
    )
    reconciled = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert reconciled["assessment_status"] == "VERIFIED_REVIEW", reconciled["blockers"]
    assert reconciled["blockers"] == []
    assert reconciled["allocation_plan"] is not None
    assert reconciled["report_digest"] == _recomputed_report_digest(reconciled)
    summary = reconciled["action_coverage"]
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert summary["blockers"] == []
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "RECONCILED_EVENT"
    assert summary["counts"]["RECONCILED_EVENT"] == 1
    assert reconciled["action_checks"][HOLDING]["status"] == "VERIFIED_ABSENCE"
    assert reconciled["action_checks"][HOLDING]["events"] == []
    assert f"{HOLDING}:DATED_WARN" in reconciled["warnings"]
    assert (
        f"{HOLDING}:PRIOR_OBSERVATION:NSE_NOTICE:2026-12-18" in reconciled["warnings"]
    )
    assert (
        f"{HOLDING}:ACTION_CANCELLED_RESOLVED:evt-1:2026-12-18:rec-2"
        in reconciled["warnings"]
    )
    checklist = next(
        item
        for item in reconciled["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert checklist["status"] == "PASS"


def _invalid_action_bundle_case(variant):
    if variant == "stale":
        draft = _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    watermark="2026-12-18T11:00:00+05:30",
                    issued_at="2026-12-18T11:01:00+05:30",
                    published_at="2026-12-18T11:02:00+05:30",
                    retrieved_at="2026-12-18T11:03:00+05:30",
                )
            ]
        )
        return (
            readiness.build_action_coverage_bundle(draft),
            "ACTION_COVERAGE_STALE",
        )
    if variant == "schema":
        return {"schema": "not-a-coverage-bundle"}, "ACTION_COVERAGE_SCHEMA_INVALID"
    if variant == "contract_expired":
        draft = _draft(contract=_contract(valid_through="2026-12-17"))
        return (
            readiness.build_action_coverage_bundle(draft),
            "ACTION_CONTRACT_EXPIRED",
        )
    if variant == "unknown_series":
        draft = _draft_with_event(_event(series="GS"))
        return (
            _pack_for_verifier(draft),
            "ACTION_UNKNOWN_SERIES",
        )
    raise AssertionError(variant)


@pytest.mark.parametrize(
    "variant", ["stale", "schema", "contract_expired", "unknown_series"]
)
def test_run_review_invalid_or_stale_bundle_keeps_specific_blocker(tmp_path, variant):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    bundle, expected_code = _invalid_action_bundle_case(variant)
    review = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert review["assessment_status"] == "BLOCKED"
    assert review["allocation_plan"] is None
    assert review["report_digest"] == _recomputed_report_digest(review)
    assert expected_code in review["blockers"]
    assert "ACTION_COVERAGE_UNVERIFIED" in review["blockers"]
    summary = review["action_coverage"]
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "BLOCKED"
    assert sorted(summary["errors"]) == sorted(
        [expected_code, "ACTION_COVERAGE_UNVERIFIED"]
    )
    assert all(
        row["coverage_outcome"] == "FAILED_LOOKUP"
        and row["action_check"] is None
        and row["verified_absence"] is False
        for row in summary["per_symbol"].values()
    )
    assert all(
        row["status"] == "COVERAGE_UNVERIFIED"
        for row in review["action_checks"].values()
    )


def test_run_review_recheck_wrapper_reapplies_action_coverage(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    first_evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    calls = {"count": 0}

    def recheck():
        calls["count"] += 1
        fresh = _evidence(scan=_scan(action_checks=_warning_action_checks()))
        return snapshot, fresh

    review = _run_review(
        ledger,
        snapshot,
        first_evidence,
        request_time=REQUEST_TIME,
        recheck=recheck,
        action_coverage=bundle,
    )
    assert calls["count"] == 1
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert review["blockers"] == []
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in review["blockers"]
    assert review["allocation_plan"] is not None

    def changed_recheck():
        changed = _evidence(
            scan=_scan(action_checks=_warning_action_checks()),
            evidence_warnings=("CHANGED",),
        )
        return snapshot, changed

    changed = _run_review(
        ledger,
        snapshot,
        first_evidence,
        request_time=REQUEST_TIME,
        recheck=changed_recheck,
        action_coverage=bundle,
    )
    assert changed["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in changed["blockers"]
    assert changed["allocation_plan"] is None

    def failing_recheck():
        raise readiness.ReadinessError("PRIVATE_INPUT_MISSING")

    failed = _run_review(
        ledger,
        snapshot,
        first_evidence,
        request_time=REQUEST_TIME,
        recheck=failing_recheck,
        action_coverage=bundle,
    )
    assert failed["assessment_status"] == "BLOCKED"
    assert "RECHECK_FAILED" in failed["blockers"]
    assert "RECHECK_FAILED_PRIVATE_INPUT_MISSING" in failed["blockers"]
    assert failed["allocation_plan"] is None


def test_render_report_text_action_coverage_section_deterministic(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    review = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    before = copy.deepcopy(review)
    text = readiness.render_report_text(review)
    second = readiness.render_report_text(review)
    assert text == second
    assert review == before
    assert review["report_digest"] == _recomputed_report_digest(review)
    assert text.count("## Corporate action coverage") == 1
    summary = review["action_coverage"]
    expected_lines = [
        "Window: 2026-12-18..2026-12-18",
        "Checked through: 2026-12-18",
        "Chain status: VERIFIED",
        "All required absence: True",
        "Releases applied: 1/1 (excluded after cutoff: 0)",
        "Last watermark: 2026-12-18T15:30:00+05:30",
        f"Bundle SHA-256: {summary['bundle_sha256']}",
        f"Contract digest: {summary['contract_digest']}",
        f"Counts: {json.dumps(summary['counts'], sort_keys=True)}",
    ]
    for line in expected_lines:
        assert line in text
    header_line = next(
        line for line in text.splitlines() if "Symbol" in line and "Outcome" in line
    )
    for column in (
        "Symbol",
        "Outcome",
        "Detail",
        "Active events",
        "Cancelled events",
        "Verified absence",
    ):
        assert column in header_line
    holding_line = next(
        line
        for line in text.splitlines()
        if HOLDING in line and "VERIFIED_ABSENCE" in line
    )
    assert "VERIFIED_ABSENCE" in holding_line
    assert text.index("## Corporate action coverage") < text.index(
        "Research only. No order was placed"
    )
    assert str(tmp_path) not in text
    assert text.endswith("Never use stale evidence as a live assessment.\n")


def test_render_report_text_omits_section_without_mapping(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    review = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert "## Corporate action coverage" in readiness.render_report_text(review)
    for value in (None, [], "x", 1):
        modified = dict(review)
        modified["action_coverage"] = value
        text = readiness.render_report_text(modified)
        assert "## Corporate action coverage" not in text
        assert text == readiness.render_report_text(modified)


def test_render_report_text_action_coverage_active_and_cancelled_rows(tmp_path):
    active_dir = tmp_path / "active"
    active_dir.mkdir(mode=0o700)
    ledger, _ = _ledger(active_dir)
    snapshot = _snapshot_for_ledger(ledger)
    evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    active_bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    active_review = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=active_bundle,
    )
    active_text = readiness.render_report_text(active_review)
    assert "KNOWN_ACTION" in active_text
    assert "ACTIVE_EVENTS" in active_text
    assert any(
        HOLDING in line and "KNOWN_ACTION" in line for line in active_text.splitlines()
    )

    cancelled_dir = tmp_path / "cancelled"
    cancelled_dir.mkdir(mode=0o700)
    checks = _action_checks()
    checks[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="VERIFIED",
        checked_through=OPENING,
        events=("NSE_NOTICE:2026-12-18",),
        warnings=("DATED_WARN",),
    )
    cancelled_evidence = _evidence(scan=_scan(action_checks=checks))
    cancelled_bundle = readiness.build_action_coverage_bundle(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        )
    )
    cancelled_review = _run_review(
        ledger,
        snapshot,
        cancelled_evidence,
        request_time=REQUEST_TIME,
        action_coverage=cancelled_bundle,
    )
    assert cancelled_review["assessment_status"] == "VERIFIED_REVIEW"
    cancelled_text = readiness.render_report_text(cancelled_review)
    assert "RECONCILED_EVENT" in cancelled_text
    assert "RESOLVED_CANCELLATION" in cancelled_text
    assert any(
        HOLDING in line and "RECONCILED_EVENT" in line
        for line in cancelled_text.splitlines()
    )


def test_record_review_rejects_tampered_action_coverage_digest(tmp_path):
    ledger, ledger_path = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    evidence = _evidence(scan=_scan(action_checks=_warning_action_checks()))
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    review = _run_review(
        ledger,
        snapshot,
        evidence,
        request_time=REQUEST_TIME,
        action_coverage=bundle,
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["report_digest"] == _recomputed_report_digest(review)
    snapshot_review = copy.deepcopy(review)
    tampered_absence = copy.deepcopy(review)
    tampered_absence["action_coverage"]["all_required_absence"] = False
    assert tampered_absence["report_digest"] == review["report_digest"]
    with _assert_readiness_error("REVIEW_DIGEST_INVALID"):
        readiness.record_review(ledger_path, tampered_absence)
    tampered_row = copy.deepcopy(review)
    tampered_row["action_coverage"]["per_symbol"][HOLDING]["coverage_outcome"] = (
        "KNOWN_ACTION"
    )
    with _assert_readiness_error("REVIEW_DIGEST_INVALID"):
        readiness.record_review(ledger_path, tampered_row)
    assert readiness.load_ledger(ledger_path)["reviews"] == []
    assert review == snapshot_review
    recorded = readiness.record_review(ledger_path, review)
    assert recorded["status"] == "REVIEW_RECORDED"
    loaded = readiness.load_ledger(ledger_path)
    assert len(loaded["reviews"]) == 1
    assert loaded["reviews"][0]["report_digest"] == review["report_digest"]
    duplicate = readiness.record_review(ledger_path, review)
    assert duplicate["status"] == "DUPLICATE_REVIEW_REFRESH"


# ---------------------------------------------------------------------------
# 15. run_private_review end-to-end and review CLI (12, 13)
# ---------------------------------------------------------------------------


def _private_review_setup(tmp_path, checks=None):
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    ledger, ledger_path = _ledger(root)
    snapshot = _snapshot_for_ledger(ledger)
    scan_checks = _warning_action_checks() if checks is None else checks

    def reader(_root, _obs, _expected):
        return snapshot

    def builder(**_kwargs):
        return _evidence(
            request_time=REQUEST_TIME,
            scan=_scan(action_checks=scan_checks),
        )

    return root, ledger, ledger_path, snapshot, reader, builder


def test_run_private_review_feature_off_verified_review_unchanged(tmp_path):
    root, _ledger_obj, ledger_path, snapshot, reader, _ = _private_review_setup(
        tmp_path
    )

    def builder(**_kwargs):
        return _evidence(request_time=REQUEST_TIME)

    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
    )
    report = result["report"]
    assert result["ledger_loaded"] is True
    assert report["assessment_status"] == "VERIFIED_REVIEW", report["blockers"]
    assert report["blockers"] == []
    assert report["allocation_plan"] is not None
    assert "action_coverage" not in report
    assert report["report_digest"] == _recomputed_report_digest(report)
    assert "## Corporate action coverage" not in readiness.render_report_text(report)
    assert readiness.load_ledger(ledger_path)["reviews"] == []


def test_run_private_review_warning_baseline_and_zero_bundle_upgrade(tmp_path):
    root, _ledger_obj, ledger_path, _snapshot_obj, reader, builder = (
        _private_review_setup(tmp_path)
    )
    baseline = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
    )
    baseline_report = baseline["report"]
    assert baseline["ledger_loaded"] is True
    assert baseline["record_status"] is None
    assert baseline_report["assessment_status"] == "BLOCKED"
    assert baseline_report["blockers"] == ["ACTION_COVERAGE_UNVERIFIED"]
    assert baseline_report["allocation_plan"] is None
    assert "action_coverage" not in baseline_report
    assert baseline_report["report_digest"] == _recomputed_report_digest(
        baseline_report
    )
    assert readiness.load_ledger(ledger_path)["reviews"] == []

    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    bundle_path = _write_bundle(tmp_path / "zero-bundle.json", bundle)
    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        record=True,
        action_coverage_path=bundle_path,
    )
    report = result["report"]
    assert result["ledger_loaded"] is True
    assert result["record_status"] == "REVIEW_RECORDED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in report["blockers"]
    assert report["assessment_status"] == "VERIFIED_REVIEW", report["blockers"]
    assert report["blockers"] == []
    assert report["allocation_plan"] is not None
    assert report["report_digest"] == _recomputed_report_digest(report)
    summary = report["action_coverage"]
    _assert_summary_invariants(summary)
    _assert_verified_absence(summary, sorted(SYMBOLS))
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert set(summary["per_symbol"]) == set(SYMBOLS)
    assert summary["counts"]["VERIFIED_ABSENCE"] == len(SYMBOLS)
    assert (
        summary["bundle_sha256"] == hashlib.sha256(bundle_path.read_bytes()).hexdigest()
    )
    rows = report["action_checks"]
    assert set(rows) == set(SYMBOLS)
    assert all(row["status"] == "VERIFIED_ABSENCE" for row in rows.values())
    checklist = next(
        item
        for item in report["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert checklist["status"] == "PASS"
    for sym in SYMBOLS:
        assert f"{sym}:POSITIVE_ONLY" in report["warnings"]
    assert f"ACTION_COVERAGE_BUNDLE:{summary['bundle_sha256']}" in report["warnings"]
    assert (
        "ACTION_COVERAGE_CHAIN:VERIFIED:1:2026-12-18T15:30:00+05:30"
        in report["warnings"]
    )
    recorded_ledger = readiness.load_ledger(ledger_path)
    assert len(recorded_ledger["reviews"]) == 1
    assert recorded_ledger["reviews"][0]["report_digest"] == report["report_digest"]
    assert report["orders_submitted"] == 0
    assert report["live_trading_enabled"] is False
    assert report["manual_execution_only"] is True

    active_bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    active_path = _write_bundle(tmp_path / "active-bundle.json", active_bundle)
    active_result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=active_path,
    )
    active_report = active_result["report"]
    assert active_report["assessment_status"] == "BLOCKED"
    assert active_report["blockers"] == ["KNOWN_CORPORATE_ACTION"]
    assert active_report["allocation_plan"] is None
    assert active_report["report_digest"] == _recomputed_report_digest(active_report)
    active_summary = active_report["action_coverage"]
    _assert_summary_invariants(active_summary)
    assert active_summary["chain_status"] == "VERIFIED"
    assert active_summary["all_required_absence"] is False
    assert active_summary["counts"]["KNOWN_ACTION"] == 1
    assert active_report["action_checks"][HOLDING]["status"] == "KNOWN_ACTION"
    assert active_report["action_checks"][HOLDING]["events"]


def test_run_private_review_invalid_or_stale_bundle_stays_blocked(tmp_path):
    root, _ledger_obj, ledger_path, _snapshot_obj, reader, builder = (
        _private_review_setup(tmp_path)
    )
    stale_bundle = readiness.build_action_coverage_bundle(
        _draft(
            releases=[
                _draft_release(
                    release_seq=1,
                    watermark="2026-12-18T11:00:00+05:30",
                    issued_at="2026-12-18T11:01:00+05:30",
                    published_at="2026-12-18T11:02:00+05:30",
                    retrieved_at="2026-12-18T11:03:00+05:30",
                )
            ]
        )
    )
    stale_path = _write_bundle(tmp_path / "stale.json", stale_bundle)
    stale_result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=stale_path,
    )
    stale_report = stale_result["report"]
    assert stale_report["assessment_status"] == "BLOCKED"
    assert "ACTION_COVERAGE_STALE" in stale_report["blockers"]
    assert stale_report["allocation_plan"] is None
    assert stale_report["action_coverage"]["chain_status"] == "BLOCKED"
    assert stale_report["report_digest"] == _recomputed_report_digest(stale_report)
    bad_schema_path = _write_private(
        tmp_path / "bad-schema.json",
        '{"schema":"bad","contract":{},"releases":[]}',
    )
    with _assert_readiness_error("ACTION_COVERAGE_SCHEMA_INVALID"):
        readiness.run_private_review(
            root,
            ledger_path=ledger_path,
            now=REQUEST_TIME,
            snapshot_reader=reader,
            market_builder=builder,
            action_coverage_path=bad_schema_path,
        )


def test_run_private_review_missing_ledger_branch_with_action_coverage(tmp_path):
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    snapshot = _snapshot(observed_at=OBSERVED_AT)

    def reader(_root, _obs, _expected):
        return snapshot

    def builder(**_kwargs):
        return _evidence(
            request_time=REQUEST_TIME,
            scan=_scan(action_checks=_warning_action_checks()),
        )

    missing_ledger_path = root / "missing-ledger.json"
    baseline = readiness.run_private_review(
        root,
        ledger_path=missing_ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
    )
    baseline_report = baseline["report"]
    assert baseline["ledger_loaded"] is False
    assert baseline_report["assessment_status"] == "BLOCKED"
    assert "OPENING_LEDGER_MISSING" in baseline_report["blockers"]
    assert "ACTION_COVERAGE_UNVERIFIED" in baseline_report["blockers"]
    assert "action_coverage" not in baseline_report
    assert baseline_report["allocation_plan"] is None
    assert baseline_report["report_digest"] == _recomputed_report_digest(
        baseline_report
    )

    zero_bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    zero_path = _write_bundle(tmp_path / "zero-bundle.json", zero_bundle)
    result = readiness.run_private_review(
        root,
        ledger_path=missing_ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=zero_path,
    )
    report = result["report"]
    assert result["ledger_loaded"] is False
    assert report["assessment_status"] == "BLOCKED"
    assert report["blockers"] == ["OPENING_LEDGER_MISSING"]
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in report["blockers"]
    assert report["allocation_plan"] is None
    assert report["report_digest"] == _recomputed_report_digest(report)
    summary = report["action_coverage"]
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert summary["counts"]["VERIFIED_ABSENCE"] == len(SYMBOLS)
    assert all(
        row["status"] == "VERIFIED_ABSENCE" for row in report["action_checks"].values()
    )
    checklist = next(
        item
        for item in report["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert checklist["status"] == "PASS"
    assert "## Corporate action coverage" in readiness.render_report_text(report)
    assert not missing_ledger_path.exists()

    active_bundle = readiness.build_action_coverage_bundle(_draft_with_event())
    active_path = _write_bundle(tmp_path / "active-bundle.json", active_bundle)
    active_result = readiness.run_private_review(
        root,
        ledger_path=missing_ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=active_path,
    )
    active_report = active_result["report"]
    assert active_report["assessment_status"] == "BLOCKED"
    assert "OPENING_LEDGER_MISSING" in active_report["blockers"]
    assert "KNOWN_CORPORATE_ACTION" in active_report["blockers"]
    assert active_report["allocation_plan"] is None
    active_summary = active_report["action_coverage"]
    _assert_summary_invariants(active_summary)
    assert active_summary["chain_status"] == "VERIFIED"
    assert active_summary["all_required_absence"] is False
    assert active_summary["per_symbol"][HOLDING]["coverage_outcome"] == "KNOWN_ACTION"
    assert active_report["action_checks"][HOLDING]["status"] == "KNOWN_ACTION"
    assert active_report["report_digest"] == _recomputed_report_digest(active_report)


def test_run_private_review_cancellation_reconciles_prior_event(tmp_path):
    checks = _warning_action_checks()
    checks[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
        events=("NSE_NOTICE:2026-12-18",),
        warnings=("DATED_WARN",),
    )
    root, _ledger_obj, ledger_path, _snapshot_obj, reader, builder = (
        _private_review_setup(tmp_path, checks=checks)
    )
    baseline = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
    )
    assert baseline["report"]["assessment_status"] == "BLOCKED"
    assert baseline["report"]["blockers"] == ["ACTION_COVERAGE_UNVERIFIED"]
    assert baseline["report"]["allocation_plan"] is None

    bundle = readiness.build_action_coverage_bundle(
        _two_release_draft(
            first_events=[_event(record_id="rec-1", event_id="evt-1")],
            second_events=[
                _event(
                    record_id="rec-2",
                    record_kind="CANCELLATION",
                    event_id="evt-1",
                    announced_at="2026-12-18T09:00:00+05:30",
                )
            ],
        )
    )
    bundle_path = _write_bundle(tmp_path / "cancel-bundle.json", bundle)
    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=bundle_path,
    )
    report = result["report"]
    assert report["assessment_status"] == "VERIFIED_REVIEW", report["blockers"]
    assert report["blockers"] == []
    assert report["allocation_plan"] is not None
    assert report["report_digest"] == _recomputed_report_digest(report)
    summary = report["action_coverage"]
    _assert_summary_invariants(summary)
    assert summary["chain_status"] == "VERIFIED"
    assert summary["all_required_absence"] is True
    assert summary["counts"]["RECONCILED_EVENT"] == 1
    assert summary["counts"]["VERIFIED_ABSENCE"] == len(SYMBOLS) - 1
    assert summary["per_symbol"][HOLDING]["coverage_outcome"] == "RECONCILED_EVENT"
    assert summary["per_symbol"][HOLDING]["coverage_outcome_detail"] == (
        "RESOLVED_CANCELLATION"
    )
    assert report["action_checks"][HOLDING]["status"] == "VERIFIED_ABSENCE"
    assert report["action_checks"][HOLDING]["events"] == []
    assert "DATED_WARN" in report["action_checks"][HOLDING]["warnings"]
    assert (
        "PRIOR_OBSERVATION:NSE_NOTICE:2026-12-18"
        in report["action_checks"][HOLDING]["warnings"]
    )
    assert f"{HOLDING}:DATED_WARN" in report["warnings"]
    assert f"{HOLDING}:PRIOR_OBSERVATION:NSE_NOTICE:2026-12-18" in report["warnings"]
    assert (
        f"{HOLDING}:ACTION_CANCELLED_RESOLVED:evt-1:2026-12-18:rec-2"
        in report["warnings"]
    )
    checklist = next(
        item
        for item in report["evidence_checklist"]
        if item["check"] == "corporate_action_coverage"
    )
    assert checklist["status"] == "PASS"


def _private_branch_setup(tmp_path, branch, checks=None):
    if branch == "ledger":
        root, _ledger_obj, ledger_path, _snapshot_obj, reader, _builder = (
            _private_review_setup(tmp_path, checks=checks)
        )
        return root, ledger_path, reader
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    snapshot = _snapshot(observed_at=OBSERVED_AT)

    def reader(_root, _obs, _expected):
        return snapshot

    return root, root / "missing-ledger.json", reader


@pytest.mark.parametrize("branch", ["ledger", "missing_ledger"])
@pytest.mark.parametrize("variant", ["active_event", "different_source_artifact"])
def test_run_private_review_detects_bundle_swap_during_calculation(
    tmp_path, branch, variant
):
    root, ledger_path, reader = _private_branch_setup(tmp_path, branch)
    bundle_v1 = readiness.build_action_coverage_bundle(_zero_event_draft())
    if variant == "active_event":
        bundle_v2 = readiness.build_action_coverage_bundle(_draft_with_event())
    else:
        bundle_v2 = readiness.build_action_coverage_bundle(
            _draft(
                releases=[
                    _draft_release(release_seq=1, source_artifact_sha256="c" * 64)
                ]
            )
        )
    bundle_path = _write_bundle(tmp_path / "bundle.json", bundle_v1)
    calls = {"count": 0}

    def builder(**_kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            temp = bundle_path.with_name(bundle_path.name + ".tmp")
            _write_private(temp, _bundle_bytes(bundle_v2))
            os.replace(temp, bundle_path)
        return _evidence(
            request_time=REQUEST_TIME,
            scan=_scan(action_checks=_warning_action_checks()),
        )

    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=bundle_path,
    )
    report = result["report"]
    assert calls["count"] == 2
    assert report["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
    assert report["allocation_plan"] is None
    assert report["report_digest"] == _recomputed_report_digest(report)
    assert "action_coverage" in report
    _assert_summary_invariants(report["action_coverage"])
    assert bundle_path.read_bytes() == _bundle_bytes(bundle_v2)
    if branch == "missing_ledger":
        assert "OPENING_LEDGER_MISSING" in report["blockers"]


@pytest.mark.parametrize("branch", ["ledger", "missing_ledger"])
def test_run_private_review_detects_bundle_deleted_during_recheck(tmp_path, branch):
    root, ledger_path, reader = _private_branch_setup(tmp_path, branch)
    bundle = readiness.build_action_coverage_bundle(_zero_event_draft())
    bundle_path = _write_bundle(tmp_path / "bundle.json", bundle)
    calls = {"count": 0}

    def builder(**_kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            bundle_path.unlink()
        return _evidence(
            request_time=REQUEST_TIME,
            scan=_scan(action_checks=_warning_action_checks()),
        )

    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=REQUEST_TIME,
        snapshot_reader=reader,
        market_builder=builder,
        action_coverage_path=bundle_path,
    )
    report = result["report"]
    assert calls["count"] == 2
    assert not bundle_path.exists()
    assert report["assessment_status"] == "BLOCKED"
    assert "RECHECK_FAILED" in report["blockers"]
    assert "RECHECK_FAILED_PRIVATE_INPUT_MISSING" in report["blockers"]
    assert report["allocation_plan"] is None
    assert report["report_digest"] == _recomputed_report_digest(report)


def test_run_private_review_action_coverage_prevalidated_before_broker(
    tmp_path, monkeypatch
):
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    bad_schema = _write_private(
        tmp_path / "bad-schema.json",
        '{"schema":"bad","contract":{},"releases":[]}',
    )
    wide = _write_bundle(
        tmp_path / "wide.json",
        readiness.build_action_coverage_bundle(_zero_event_draft()),
        mode=0o644,
    )
    missing = tmp_path / "missing.json"
    calls = []

    def boom(*_args, **_kwargs):
        calls.append(1)
        raise AssertionError("broker registry accessed before action prevalidation")

    monkeypatch.setattr(readiness, "list_accounts", boom)
    for path, code in [
        (bad_schema, "ACTION_COVERAGE_SCHEMA_INVALID"),
        (wide, "UNSAFE_PRIVATE_INPUT"),
        (missing, "PRIVATE_INPUT_MISSING"),
    ]:
        with _assert_readiness_error(code):
            readiness.run_private_review(
                root, action_coverage_path=path, now=REQUEST_TIME
            )
        assert calls == []
    assert not (root / "ledger.json").exists()

    valid = _write_bundle(
        tmp_path / "valid.json",
        readiness.build_action_coverage_bundle(_zero_event_draft()),
    )

    def reach_broker(*_args, **_kwargs):
        calls.append(1)
        raise RuntimeError("BROKER_REACHED")

    monkeypatch.setattr(readiness, "list_accounts", reach_broker)
    with pytest.raises(RuntimeError, match="BROKER_REACHED"):
        readiness.run_private_review(root, action_coverage_path=valid, now=REQUEST_TIME)
    assert len(calls) == 1


def test_main_review_forwards_action_coverage_path(tmp_path, monkeypatch, capsys):
    _cache_base, private_root = _setup_cache(tmp_path, monkeypatch)
    root = tmp_path / "data-root"
    root.mkdir(mode=0o700)
    os.chmod(root, 0o700)
    bundle_path = _write_bundle(
        tmp_path / "bundle.json",
        readiness.build_action_coverage_bundle(_zero_event_draft()),
    )
    ledger, snapshot, evidence = readiness.synthetic_demo_fixture()
    report = readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
    )
    captured = {}

    def fake_run_private_review(root_arg, **kwargs):
        captured.clear()
        captured["root"] = root_arg
        captured.update(kwargs)
        return {
            "report": report,
            "ledger_loaded": True,
            "record_status": None,
            "warnings": [],
        }

    monkeypatch.setattr(readiness, "run_private_review", fake_run_private_review)
    output_with = private_root / "review-with"
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(root),
            "--action-coverage",
            str(bundle_path),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--output",
            str(output_with),
        ]
    )
    stdout = capsys.readouterr()
    assert code == 0, stdout.out
    assert stdout.err == ""
    assert captured["root"] == root
    assert captured["action_coverage_path"] == bundle_path
    assert captured["now"] == REQUEST_TIME
    assert captured["record"] is False
    summary = json.loads(stdout.out)
    assert summary["status"] == report["assessment_status"]
    assert summary["review_id"] == report["review_id"]
    assert summary["ledger_loaded"] is True
    assert json.loads(Path(summary["json"]).read_text()) == report
    assert Path(summary["text"]).read_text() == readiness.render_report_text(report)
    assert Path(summary["json"]).stat().st_mode & 0o777 == 0o600
    assert Path(summary["text"]).stat().st_mode & 0o777 == 0o600

    output_without = private_root / "review-without"
    code_without = readiness.main(
        [
            "review",
            "--data-root",
            str(root),
            "--requested-at",
            REQUEST_TIME.isoformat(),
            "--output",
            str(output_without),
        ]
    )
    stdout_without = capsys.readouterr()
    assert code_without == 0, stdout_without.out
    assert captured["action_coverage_path"] is None
    assert captured["now"] == REQUEST_TIME


# === PART 1 END ===
