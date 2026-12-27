#!/usr/bin/env python3
"""Validate the scheduled owner-attested Rotation-4 review before publication.

The scheduled after-close job may only point at a review that used the verified
private ledger under the owner-attested funds policy, reconciled every cash
allocation and custody row, and proposed no order. This check reads the
sanitized summary and the private report only; it makes no network call and
prints only sanitized status/error codes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPORT_SCHEMA = "rotation4-readiness-report@v1"
PHASES = ("0", "5", "10", "15")
MAX_JSON_BYTES = 8_000_000
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
MANUAL_ACTIONS = {"BUY": "BUY", "ADD": "BUY", "TRIM": "SELL", "EXIT": "SELL"}
GTT_CONFIRMATION_WARNING = re.compile(
    r"OWNER_ATTESTED_GTT_CONFIRMATIONS:[1-9][0-9]{0,2}\Z"
)


class Rejected(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _fail(code: str) -> None:
    raise Rejected(code)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _private_cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    if not root.is_absolute():
        _fail("SUMMARY_UNSAFE")
    return Path(os.path.abspath(str(root))) / "swing-trading-ai-assistant" / "tmp"


def _require_cache_path(
    path_value: Any, outside_code: str, unsafe_code: str | None = None
) -> Path:
    if (
        not isinstance(path_value, str)
        or not path_value.startswith("/")
        or path_value.endswith("/")
        or "//" in path_value
    ):
        _fail(outside_code)
    raw_parts = path_value.split("/")[1:]
    if any(part in {"", ".", ".."} for part in raw_parts):
        _fail(outside_code)
    candidate = Path(path_value)
    root = _private_cache_root()
    normalized = Path(os.path.abspath(str(candidate)))
    if normalized.parts[: len(root.parts)] != root.parts or normalized == root:
        _fail(outside_code)
    current = Path(normalized.anchor)
    for part in normalized.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except OSError:
            _fail(unsafe_code or outside_code)
        if stat.S_ISLNK(info.st_mode) or (
            current != normalized and not stat.S_ISDIR(info.st_mode)
        ):
            _fail(unsafe_code or outside_code)
    return normalized


def _read_private_regular(path_value: Any, unsafe_code: str) -> bytes:
    if not isinstance(path_value, str) or not path_value:
        _fail(unsafe_code)
    path = Path(path_value)
    try:
        lstat = path.lstat()
    except OSError:
        _fail(unsafe_code)
    if (
        stat.S_ISLNK(lstat.st_mode)
        or not stat.S_ISREG(lstat.st_mode)
        or lstat.st_uid != os.getuid()
        or lstat.st_nlink != 1
        or lstat.st_mode & 0o077
        or lstat.st_size > MAX_JSON_BYTES
    ):
        _fail(unsafe_code)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        _fail(unsafe_code)
    try:
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_uid != os.getuid()
            or opened.st_nlink != 1
            or opened.st_mode & 0o077
            or opened.st_size > MAX_JSON_BYTES
            or (opened.st_dev, opened.st_ino) != (lstat.st_dev, lstat.st_ino)
        ):
            _fail(unsafe_code)
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = -1
            raw = handle.read(MAX_JSON_BYTES + 1)
    except Rejected:
        raise
    except OSError:
        _fail(unsafe_code)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if len(raw) > MAX_JSON_BYTES:
        _fail(unsafe_code)
    return raw


def _reject_json_constant(_value: str) -> Any:
    raise ValueError("non-finite JSON constant")


def _strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    document: dict[str, Any] = {}
    for key, value in pairs:
        if key in document:
            raise ValueError("duplicate JSON key")
        document[key] = value
    return document


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite JSON float")
    return number


def _parse_private_json(raw: bytes, invalid_code: str) -> dict[str, Any]:
    try:
        document = json.loads(
            raw.decode("utf-8"),
            parse_constant=_reject_json_constant,
            parse_float=_finite_float,
            object_pairs_hook=_strict_json_object,
        )
    except (UnicodeDecodeError, ValueError):
        _fail(invalid_code)
    if not isinstance(document, dict):
        _fail(invalid_code)
    return document


def _load_private_json(
    path_value: Any, unsafe_code: str, invalid_code: str
) -> dict[str, Any]:
    return _parse_private_json(
        _read_private_regular(path_value, unsafe_code), invalid_code
    )


def _validate_summary(  # noqa: C901 - explicit summary schema checks
    summary: dict[str, Any], expected: str
) -> dict[str, Any]:
    if not _text(summary.get("review_id")):
        _fail("SUMMARY_INVALID")
    if summary.get("status") != "OWNER_ATTESTED_REVIEW":
        _fail("SUMMARY_STATUS_INVALID")
    if summary.get("ledger_loaded") is not True:
        _fail("SUMMARY_LEDGER_NOT_LOADED")
    if summary.get("recheck_performed") is not True:
        _fail("SUMMARY_RECHECK_MISSING")
    if summary.get("record_status") is not None:
        _fail("SUMMARY_RECORD_MUTATED")
    if summary.get("blockers") != []:
        _fail("SUMMARY_BLOCKERS_PRESENT")
    if summary.get("ranking_session") != expected:
        _fail("SESSION_MISMATCH")
    if summary.get("market_state") != "AFTER_CLOSE":
        _fail("MARKET_STATE_INVALID")
    report_path = summary.get("json")
    if not _text(report_path) or not _text(summary.get("text")):
        _fail("SUMMARY_INVALID")
    for key in ("json_sha256", "text_sha256"):
        value = summary.get(key)
        if not isinstance(value, str) or not HEX64.fullmatch(value):
            _fail("SUMMARY_INVALID")
    return summary


def _validate_safety(  # noqa: C901 - explicit report schema checks
    report: dict[str, Any], expected: str
) -> None:
    if report.get("schema") != REPORT_SCHEMA:
        _fail("REPORT_SCHEMA_INVALID")
    digest = report.get("report_digest")
    if not isinstance(digest, str) or not HEX64.fullmatch(digest):
        _fail("REPORT_DIGEST_INVALID")
    body = {
        key: value
        for key, value in report.items()
        if key not in {"report_digest", "review_id", "status"}
    }
    try:
        computed = hashlib.sha256(
            json.dumps(
                body,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        ).hexdigest()
    except (TypeError, ValueError):
        _fail("REPORT_DIGEST_INVALID")
    if computed != digest:
        _fail("REPORT_DIGEST_MISMATCH")
    if report.get("review_id") != digest[:16]:
        _fail("REPORT_REVIEW_ID_MISMATCH")
    if (
        report.get("status") != "OWNER_ATTESTED_REVIEW"
        or report.get("assessment_status") != "OWNER_ATTESTED_REVIEW"
    ):
        _fail("REPORT_STATUS_INVALID")
    if report.get("blockers") != []:
        _fail("REPORT_BLOCKERS_PRESENT")
    if (
        report.get("research_only") is not True
        or report.get("live_trading_enabled") is not False
        or report.get("manual_execution_only") is not True
        or not _is_int(report.get("orders_submitted"))
        or report.get("orders_submitted") != 0
    ):
        _fail("REPORT_SAFETY_FLAG_INVALID")
    if report.get("recheck_performed") is not True:
        _fail("REPORT_RECHECK_MISSING")
    if report.get("ranking_session") != expected:
        _fail("SESSION_MISMATCH")
    if report.get("market_state") != "AFTER_CLOSE":
        _fail("MARKET_STATE_INVALID")
    if (
        not isinstance(report.get("allocation_plan"), dict)
        or not report.get("allocation_plan")
        or not isinstance(report.get("allocation_plan", {}).get("rows"), dict)
        or not isinstance(report.get("selective_sizing"), dict)
        or not report.get("selective_sizing")
    ):
        _fail("REPORT_PLAN_MISSING")
    simulation = report.get("simulation")
    if (
        not isinstance(simulation, dict)
        or simulation.get("mode") != "SIMULATED_LEDGER_ONLY"
        or simulation.get("status") != "NOT_SUBMITTED_MANUAL_ONLY"
        or not _is_int(simulation.get("orders_submitted"))
        or simulation.get("orders_submitted") != 0
        or simulation.get("orders_file") is not None
        or not isinstance(simulation.get("orders"), list)
    ):
        _fail("REPORT_SIMULATION_INVALID")
    receipt = report.get("ranking_receipt")
    if not isinstance(receipt, str) or not HEX64.fullmatch(receipt):
        _fail("RANKING_RECEIPT_INVALID")


def _validate_owner_attestation(
    report: dict[str, Any],
) -> tuple[int, list[str]]:
    attestation = report.get("owner_attestation")
    if not isinstance(attestation, dict) or attestation.get("applied") is not True:
        _fail("OWNER_ATTESTATION_INVALID")
    bps = attestation.get("cash_reserve_bps")
    if not _is_int(bps) or not 0 <= bps <= 9999:
        _fail("OWNER_ATTESTATION_INVALID")
    warnings = report.get("warnings")
    if (
        not isinstance(warnings, list)
        or not all(isinstance(item, str) for item in warnings)
        or "OWNER_ATTESTED_FUNDS_MODE" not in warnings
        or f"OWNER_ATTESTED_CASH_RESERVE_BPS:{bps}" not in warnings
    ):
        _fail("OWNER_ATTESTATION_WARNING_MISSING")
    return bps, warnings


def _validate_cash(report: dict[str, Any], bps: int) -> tuple[int, dict[str, Any]]:
    cash = report.get("cash")
    if not isinstance(cash, dict):
        _fail("CASH_INVALID")
    verified = cash.get("verified_cash")
    if not isinstance(verified, dict):
        _fail("CASH_INVALID")
    usable = verified.get("usable_paise")
    ceiling = verified.get("ceiling_paise")
    withdrawable = verified.get("withdrawable_paise")
    if (
        not _is_int(usable)
        or usable <= 0
        or not _is_int(ceiling)
        or ceiling <= 0
        or not _is_int(withdrawable)
        or not _is_int(verified.get("headline_buying_power_paise"))
        or verified.get("headline_buying_power_paise") != ceiling
        or not _is_int(cash.get("broker_ceiling_paise"))
        or cash.get("broker_ceiling_paise") != ceiling
    ):
        _fail("CASH_INVALID")
    reserve = (ceiling * bps + 9999) // 10000
    if usable != ceiling - reserve:
        _fail("RESERVE_ARITHMETIC_MISMATCH")
    if withdrawable != usable:
        _fail("CASH_INVALID")
    settled = cash.get("settled_cash_paise")
    if not _is_int(settled) or settled != usable:
        _fail("SETTLED_CASH_MISMATCH")
    unsettled = cash.get("unsettled_cash_paise")
    if not _is_int(unsettled) or unsettled < 0:
        _fail("CASH_INVALID")
    return usable, cash


def _validate_allocations(  # noqa: C901 - explicit allocation schema checks
    report: dict[str, Any], cash: dict[str, Any]
) -> str:
    allocations = cash.get("allocations")
    if not isinstance(allocations, dict) or set(allocations) != set(PHASES):
        _fail("ALLOCATION_INVALID")
    active_key = report.get("active_allocation")
    if active_key not in PHASES:
        _fail("ALLOCATION_INVALID")
    plan = report.get("allocation_plan")
    if not isinstance(plan, dict) or plan.get("allocation") != active_key:
        _fail("ALLOCATION_INVALID")
    plan_rows = plan.get("rows")
    if not isinstance(plan_rows, dict) or any(
        not isinstance(row, dict) or row.get("allocation") != active_key
        for row in plan_rows.values()
    ):
        _fail("ALLOCATION_INVALID")
    active_keys: list[str] = []
    cash_total = 0
    unsettled_total = 0
    for key in PHASES:
        part = allocations.get(key)
        if not isinstance(part, dict) or not isinstance(
            part.get("pending_sales"), list
        ):
            _fail("ALLOCATION_INVALID")
        cash_paise = part.get("cash_paise")
        unsettled = part.get("unsettled_cash_paise")
        reservations = part.get("reservations_paise")
        eligible = part.get("eligible_cash_paise")
        if not all(
            _is_int(value) and value >= 0
            for value in (cash_paise, unsettled, reservations, eligible)
        ):
            _fail("ALLOCATION_INVALID")
        if cash_paise < reservations or eligible != cash_paise - reservations:
            _fail("ALLOCATION_INVALID")
        if type(part.get("active")) is not bool:
            _fail("ALLOCATION_INVALID")
        if part["active"]:
            active_keys.append(key)
        cash_total += cash_paise
        unsettled_total += unsettled
    if active_keys != [active_key]:
        _fail("ALLOCATION_INVALID")
    if cash_total != cash.get("settled_cash_paise"):
        _fail("ALLOCATION_INVALID")
    if unsettled_total != cash.get("unsettled_cash_paise"):
        _fail("ALLOCATION_INVALID")
    return active_key


def _validate_custody(  # noqa: C901 - explicit custody schema checks
    report: dict[str, Any], active_key: str, warnings: list[str]
) -> None:
    holdings = report.get("holdings")
    if not isinstance(holdings, list):
        _fail("CUSTODY_INVALID")
    for row in holdings:
        if (
            not isinstance(row, dict)
            or row.get("ownership") != "STRATEGY"
            or not _text(row.get("symbol"))
            or not _is_int(row.get("held_shares"))
            or row["held_shares"] < 0
        ):
            _fail("CUSTODY_INVALID")
    external = report.get("external_holdings")
    if not isinstance(external, list):
        _fail("CUSTODY_INVALID")
    for row in external:
        if (
            not isinstance(row, dict)
            or row.get("ownership") != "EXTERNAL"
            or row.get("managed_by") != "EXTERNAL"
            or row.get("action") != "HOLD_EXTERNAL"
            or row.get("status") != "EXTERNAL_MANAGED"
            or not _text(row.get("lot_id"))
            or not _text(row.get("symbol"))
            or not _is_int(row.get("shares"))
            or row["shares"] <= 0
        ):
            _fail("CUSTODY_INVALID")
    gtts = report.get("external_gtts")
    if not isinstance(gtts, list):
        _fail("CUSTODY_INVALID")
    for row in gtts:
        if (
            not isinstance(row, dict)
            or row.get("managed_by") != "EXTERNAL"
            or not _text(row.get("rule_id"))
            or not _text(row.get("symbol"))
            or not _text(row.get("side"))
            or not _text(row.get("status"))
            or not _is_int(row.get("quantity"))
            or row["quantity"] <= 0
        ):
            _fail("CUSTODY_INVALID")
    gtt = report.get("gtt_reconciliation")
    if (
        not isinstance(gtt, dict)
        or gtt.get("blockers") != []
        or not isinstance(gtt.get("rules"), list)
    ):
        _fail("CUSTODY_INVALID")
    locked_sell = gtt.get("locked_sell_shares_by_symbol", {})
    external_shares = gtt.get("external_shares_by_symbol", {})
    if not isinstance(locked_sell, dict) or not isinstance(external_shares, dict):
        _fail("CUSTODY_INVALID")
    overdrawn = {
        symbol
        for symbol, locked_shares in locked_sell.items()
        if _is_int(locked_shares)
        and locked_shares
        > (
            external_shares.get(symbol, 0)
            if _is_int(external_shares.get(symbol, 0))
            else 0
        )
    }
    unresolved_rules: list[dict[str, Any]] = []
    for row in gtt["rules"]:
        if not isinstance(row, dict):
            _fail("CUSTODY_INVALID")
        if (
            row.get("classification")
            not in {
                "MATCHED",
                "UNRECORDED_TERMINAL",
            }
            or (
                row.get("broker_status") == "TRIGGERED"
                and row.get("child_order_id") is None
            )
            or (row.get("side") == "SELL" and row.get("symbol") in overdrawn)
        ):
            unresolved_rules.append(row)
    unresolved = report.get("unresolved_activity")
    if (
        not isinstance(unresolved, dict)
        or unresolved.get("ambiguous_fills") != []
        or not _is_int(unresolved.get("unresolved_order_count"))
        or unresolved["unresolved_order_count"] != 0
        or not _is_int(unresolved.get("pending_sale_count"))
        or unresolved["pending_sale_count"] != 0
        or not _is_int(unresolved.get("unsettled_strategy_shares_total"))
        or unresolved["unsettled_strategy_shares_total"] != 0
        or not _is_int(unresolved.get("unresolved_gtt_count"))
        or unresolved["unresolved_gtt_count"] < 0
        or unresolved["unresolved_gtt_count"] != len(unresolved_rules)
    ):
        _fail("UNRESOLVED_ACTIVITY")
    gtt_count = unresolved["unresolved_gtt_count"]
    if gtt_count:
        if (
            gtt.get("section_readable") is not False
            or len(gtt["rules"]) != gtt_count
            or any(
                row.get("classification") != "BROKER_SECTION_UNVERIFIED"
                for row in gtt["rules"]
            )
        ):
            _fail("UNRESOLVED_ACTIVITY")
        if not any(GTT_CONFIRMATION_WARNING.fullmatch(warning) for warning in warnings):
            _fail("UNRESOLVED_ACTIVITY")
    if type(unresolved.get("has_unresolved")) is not bool or unresolved[
        "has_unresolved"
    ] is not (gtt_count > 0):
        _fail("UNRESOLVED_ACTIVITY")
    active_holdings: dict[str, dict[str, Any]] = {}
    for row in holdings:
        if row.get("allocation") != active_key:
            continue
        symbol = row["symbol"]
        if symbol in active_holdings:
            _fail("CUSTODY_INVALID")
        active_holdings[symbol] = row
    plan_rows = report["allocation_plan"]["rows"]
    manual = report.get("manual_entry_table")
    if not isinstance(manual, list):
        _fail("MANUAL_ROW_INVALID")
    for row in manual:
        if not isinstance(row, dict):
            _fail("MANUAL_ROW_INVALID")
        action = row.get("action")
        side = MANUAL_ACTIONS.get(action) if isinstance(action, str) else None
        symbol = row.get("symbol")
        plan_row = plan_rows.get(symbol) if isinstance(symbol, str) else None
        holding = active_holdings.get(symbol) if isinstance(symbol, str) else None
        if (
            row.get("allocation") != active_key
            or not _text(symbol)
            or side is None
            or row.get("side") != side
            or not _is_int(row.get("quantity"))
            or row["quantity"] <= 0
            or not isinstance(plan_row, dict)
            or not isinstance(holding, dict)
        ):
            _fail("MANUAL_ROW_INVALID")
        expected_change = row["quantity"] if side == "BUY" else -row["quantity"]
        if (
            plan_row.get("action") != action
            or plan_row.get("allocation") != active_key
            or not _is_int(plan_row.get("planned_change"))
            or plan_row.get("planned_change") != expected_change
            or holding.get("action") != action
            or not _is_int(holding.get("planned_change"))
            or holding.get("planned_change") != expected_change
        ):
            _fail("MANUAL_ROW_INVALID")
    manual_symbols = [row["symbol"] for row in manual]
    if len(set(manual_symbols)) != len(manual_symbols):
        _fail("MANUAL_ROW_INVALID")
    action_symbols = {
        symbol
        for symbol, row in plan_rows.items()
        if row.get("action") in MANUAL_ACTIONS
    }
    if set(manual_symbols) != action_symbols:
        _fail("MANUAL_ROW_INVALID")


def _validate_text_manual_rows(text: str, manual: list[dict[str, Any]]) -> None:
    heading = "## Manual Angel One entry table (active allocation)"
    lines = text.splitlines()
    try:
        start = lines.index(heading)
    except ValueError:
        _fail("REPORT_TEXT_MISMATCH")
    parsed: list[tuple[str, str, str]] = []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if " | " not in line:
            continue
        parts = [part.strip() for part in line.split(" | ")]
        if len(parts) < 5 or parts[0] == "Action":
            continue
        parsed.append((parts[0], parts[1], parts[4]))
    expected = [(row["action"], row["symbol"], str(row["quantity"])) for row in manual]
    if sorted(parsed) != sorted(expected):
        _fail("REPORT_TEXT_MISMATCH")


def _validate_seal(seal_path: str, report: dict[str, Any], expected: str) -> None:
    seal = _load_private_json(seal_path, "SEAL_SUMMARY_UNSAFE", "SEAL_SUMMARY_INVALID")
    if seal.get("status") != "RANKING_SEALED":
        _fail("SEAL_STATUS_INVALID")
    if seal.get("session") != expected:
        _fail("SESSION_MISMATCH")
    for key in ("watchlist_digest", "watchlist_receipt_digest"):
        value = seal.get(key)
        if not isinstance(value, str) or not HEX64.fullmatch(value):
            _fail("SEAL_DIGEST_INVALID")
    if seal["watchlist_receipt_digest"] != report.get("ranking_receipt"):
        _fail("REPORT_RECEIPT_MISMATCH")


def check_review(
    summary_path: str,
    expected_session: str,
    seal_summary_path: str | None = None,
) -> dict[str, Any]:
    summary = _validate_summary(
        _load_private_json(summary_path, "SUMMARY_UNSAFE", "SUMMARY_INVALID"),
        expected_session,
    )
    report_path = _require_cache_path(
        summary["json"], "REPORT_OUTSIDE_CACHE", "REPORT_UNSAFE"
    )
    text_path = _require_cache_path(
        summary["text"], "SUMMARY_TEXT_UNSAFE", "SUMMARY_TEXT_UNSAFE"
    )
    if (
        report_path.name != "rotation4_review.json"
        or text_path != report_path.with_suffix(".txt")
    ):
        _fail("REPORT_TEXT_MISMATCH")
    json_raw = _read_private_regular(str(report_path), "REPORT_UNSAFE")
    text_raw = _read_private_regular(str(text_path), "SUMMARY_TEXT_UNSAFE")
    if hashlib.sha256(json_raw).hexdigest() != summary["json_sha256"]:
        _fail("REPORT_FILE_DIGEST_MISMATCH")
    if hashlib.sha256(text_raw).hexdigest() != summary["text_sha256"]:
        _fail("REPORT_TEXT_MISMATCH")
    try:
        text = text_raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("SUMMARY_TEXT_UNSAFE")
    report = _parse_private_json(json_raw, "REPORT_INVALID")
    if report.get("review_id") != summary["review_id"]:
        _fail("REPORT_REVIEW_ID_MISMATCH")
    _validate_safety(report, expected_session)
    if (
        f"Status: OWNER_ATTESTED_REVIEW  Review: {report.get('review_id')}" not in text
        or f"Ranking session: {expected_session}" not in text
        or f"Ranking receipt: {report.get('ranking_receipt')}" not in text
    ):
        _fail("REPORT_TEXT_MISMATCH")
    bps, warnings = _validate_owner_attestation(report)
    _, cash = _validate_cash(report, bps)
    active_key = _validate_allocations(report, cash)
    _validate_custody(report, active_key, warnings)
    _validate_text_manual_rows(text, report["manual_entry_table"])
    if seal_summary_path is not None:
        _validate_seal(seal_summary_path, report, expected_session)
    return {
        "status": "VERIFIED",
        "review_id": summary["review_id"],
        "assessment_status": "OWNER_ATTESTED_REVIEW",
        "ranking_session": expected_session,
        "market_state": "AFTER_CLOSE",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate the scheduled owner-attested Rotation-4 review."
    )
    parser.add_argument("--summary", required=True)
    parser.add_argument("--expected-session", required=True)
    parser.add_argument("--seal-summary")
    args = parser.parse_args(argv)
    try:
        result = check_review(args.summary, args.expected_session, args.seal_summary)
    except Rejected as exc:
        print(json.dumps({"status": "REJECTED", "error": exc.code}, sort_keys=True))
        return 3
    except Exception:  # noqa: BLE001 - sanitized boundary
        print(
            json.dumps(
                {"status": "REJECTED", "error": "INTERNAL_ERROR"}, sort_keys=True
            )
        )
        return 3
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
