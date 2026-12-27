"""Immutable, source-bound scanner decision evidence for later G09 qualification."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from typing import Final, cast

from . import capture_forward_adjusted_ohlcv as private_store
from . import current_stock_research as legacy
from . import current_stock_research_v2 as producer
from . import stock_observations as observations
from .signal_decisions_scan_v3 import (
    _runtime_identity as _scanner_runtime_identity,  # pyright: ignore[reportPrivateUsage]
)
from .stock_observations import (
    StockObservationUnavailableV1,
    read_stock_observation_v1,
)
from .storage_root_lease import LeaseOutcome, StorageRootLease

CONTRACT_VERSION: Final = "scan-decision-evidence@v1"
ENVELOPE_SCHEMA: Final = "scan-decision-evidence-envelope@v1"
_NAMESPACE: Final = "scan-decision-evidence-v1"
_DIGEST: Final = re.compile(r"[0-9a-f]{64}\Z")
_INSTANT: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z\Z")
_MAX_BYTES: Final = 4 * 1024 * 1024
_MAX_LISTED_RECORDS: Final = 4096
_MAX_DEPTH: Final = 64
_SCAN_SCHEMA_V1: Final = "swing-trade-scan@v1"
_SCAN_SCHEMA_V2: Final = "swing-trade-scan@v2"
_SCAN_SCHEMA_V3: Final = "swing-trade-scan@v3"
_SCAN_KEYS_V1: Final = frozenset(
    {
        "schema",
        "scan_timestamp",
        "storage_root_sha256",
        "universe_type",
        "universe_evidence",
        "nifty100_validated_candidate_count",
        "nifty500_fallback_triggered",
        "market_regime",
        "benchmark_median_return_20d",
        "total_stocks_scanned",
        "evaluated_symbols",
        "candidate_count",
        "eligible_count",
        "ineligible_count",
        "unknown_count",
        "candidates",
        "other_stocks",
        "runtime_code_identity_sha256",
        "result_identity_sha256",
    }
)
_SCAN_KEYS_V2: Final = frozenset(
    {
        "schema",
        "scan_timestamp",
        "storage_root_sha256",
        "universe_type",
        "universe_evidence",
        "priority_validated_candidate_count",
        "tier2_fallback_triggered",
        "market_regime",
        "benchmark_median_return_20d",
        "total_stocks_scanned",
        "evaluated_symbols",
        "candidate_count",
        "eligible_count",
        "ineligible_count",
        "unknown_count",
        "candidates",
        "other_stocks",
        "runtime_code_identity_sha256",
        "result_identity_sha256",
    }
)
_SCAN_KEYS: Final = {
    _SCAN_SCHEMA_V1: _SCAN_KEYS_V1,
    _SCAN_SCHEMA_V2: _SCAN_KEYS_V2,
    _SCAN_SCHEMA_V3: _SCAN_KEYS_V2,
}
_UNIVERSE_TYPES: Final = {
    _SCAN_SCHEMA_V1: frozenset({"EXPLICIT", "NIFTY_100_PRIORITY_NIFTY_500"}),
    _SCAN_SCHEMA_V2: frozenset(
        {"EXPLICIT", "NIFTY_50", "NIFTY_NEXT_50", "NIFTY_100", "NIFTY_200"}
    ),
    _SCAN_SCHEMA_V3: frozenset(
        {"EXPLICIT", "NIFTY_50", "NIFTY_NEXT_50", "NIFTY_100", "NIFTY_200", "NIFTY_500"}
    ),
}
_UNIVERSE_TOTALS: Final = {
    "NIFTY_100_PRIORITY_NIFTY_500": frozenset({500, 501}),
    "NIFTY_50": frozenset({50}),
    "NIFTY_NEXT_50": frozenset({50}),
    "NIFTY_100": frozenset({100}),
    "NIFTY_200": frozenset({200}),
    "NIFTY_500": frozenset({500, 501}),
}


class ScanDecisionEvidenceUnavailable(ValueError):
    """A retained scanner decision cannot be safely admitted."""


def _canonical(value: object) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _closed(raw: bytes) -> dict[str, object]:
    if len(raw) > _MAX_BYTES:
        raise ValueError("record too large")
    parsed: object = json.loads(raw)
    if type(parsed) is not dict:
        raise ValueError("noncanonical record")
    value = cast(dict[str, object], parsed)
    if _canonical(value) != raw:
        raise ValueError("noncanonical record")
    _depth(value)
    return value


def _depth(value: object, level: int = 0) -> None:
    if level > _MAX_DEPTH:
        raise ValueError("record too deep")
    if type(value) is dict:
        for child in cast(dict[str, object], value).values():
            _depth(child, level + 1)
    elif type(value) is list:
        for child in cast(list[object], value):
            _depth(child, level + 1)


def _acquire_existing_root(root: Path) -> StorageRootLease | None:
    """Borrow an existing lease without creating a lock or other store state."""
    identity = StorageRootLease.admit_existing_private_identity(root)
    if identity is None:
        return None
    result = StorageRootLease.try_acquire_existing_identity(root, identity)
    return result.lease if result.outcome is LeaseOutcome.ACQUIRED else None


def _uninitialized_evidence_root(root: object) -> bool:
    """True only when an admitted private root has neither a lock nor a namespace."""
    if not isinstance(root, Path) or not root.is_absolute():
        return False
    try:
        if StorageRootLease.admit_existing_private_identity(root) is None:
            return False
        os.stat(root / _NAMESPACE, follow_symlinks=False)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return False
    else:
        return False
    try:
        os.stat(root / ".ingestion.lock", follow_symlinks=False)
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return False


def _lease(root: object, *, create: bool = False) -> StorageRootLease:
    if not isinstance(root, Path) or not root.is_absolute():
        raise ValueError("invalid evidence root")
    lease = (
        legacy._acquire_root(root)  # pyright: ignore[reportPrivateUsage]
        if create
        else _acquire_existing_root(root)
    )
    if lease is None:
        raise ValueError("evidence root unavailable")
    return lease


def _validate_scan(
    scan: object, *, require_current_runtime: bool = True
) -> dict[str, object]:
    if type(scan) is not dict:
        raise ValueError("invalid scan")
    value = cast(dict[str, object], scan)
    schema = value.get("schema")
    if type(schema) is not str or schema not in _SCAN_KEYS:
        raise ValueError("invalid scan schema")
    if set(value) != set(_SCAN_KEYS[schema]):
        raise ValueError("invalid scan schema")
    runtime_identity = value.get("runtime_code_identity_sha256")
    if type(runtime_identity) is not str or _DIGEST.fullmatch(runtime_identity) is None:
        raise ValueError("invalid scanner runtime identity")
    if require_current_runtime and runtime_identity != _scanner_runtime_identity():
        raise ValueError("scanner runtime mismatch")
    identity = value.get("result_identity_sha256")
    if type(identity) is not str or _DIGEST.fullmatch(identity) is None:
        raise ValueError("invalid scan identity")
    unsigned = dict(value)
    unsigned.pop("result_identity_sha256")
    if _digest(unsigned) != identity:
        raise ValueError("unadmitted scan")
    _validate_scan_shape(value)
    return value


def admit_retained_scan_document_v1(raw: bytes) -> dict[str, object]:
    """Admit a canonical retained scan document for historical analysis.

    Identity, schema, shape and canonical bytes are verified. The scanner
    runtime identity is recorded but not required to match the current code,
    so older retained pages remain analyzable.
    """
    document = _closed(raw)
    if set(document) == {"schema", "decision_evidence_handle", "scan"}:
        if document.get("schema") != ENVELOPE_SCHEMA:
            raise ValueError("invalid envelope schema")
        handle = document.get("decision_evidence_handle")
        if type(handle) is not str or _DIGEST.fullmatch(handle) is None:
            raise ValueError("invalid decision evidence handle")
        scan = document.get("scan")
    else:
        scan = document
    return _validate_scan(scan, require_current_runtime=False)


def _validate_scan_shape(scan: dict[str, object]) -> None:
    raw_symbols = scan["evaluated_symbols"]
    raw_candidates = scan["candidates"]
    raw_other = scan["other_stocks"]
    total = scan["total_stocks_scanned"]
    if (
        type(total) is not int
        or type(raw_symbols) is not list
        or type(raw_candidates) is not list
        or type(raw_other) is not list
    ):
        raise ValueError("invalid scan shape")
    symbols = cast(list[object], raw_symbols)
    candidates = cast(list[object], raw_candidates)
    other = cast(list[object], raw_other)
    if (
        any(type(symbol) is not str for symbol in symbols)
        or len(symbols) != total
        or len(set(cast(list[str], symbols))) != total
        or scan["candidate_count"] != len(candidates)
        or any(type(item) is not dict for item in candidates + other)
    ):
        raise ValueError("invalid scan shape")
    schema = scan["schema"]
    universe_type = scan["universe_type"]
    if universe_type not in _UNIVERSE_TYPES[cast(str, schema)]:
        raise ValueError("invalid universe type")
    if universe_type == "EXPLICIT":
        if not 1 <= total <= 100 or scan["universe_evidence"] is not None:
            raise ValueError("invalid explicit selection")
        return
    if (
        total not in _UNIVERSE_TOTALS[cast(str, universe_type)]
        or type(scan["universe_evidence"]) is not dict
    ):
        raise ValueError("invalid universe selection")


def _completed_session(observation: object) -> str | None:
    """Project the admitted observation's latest requested source session."""
    packet = getattr(observation, "packet", None)
    feature_slots: object = getattr(packet, "feature_slots", ())
    sessions: list[date] = []
    if not isinstance(feature_slots, tuple):
        return None
    for slot in cast(tuple[object, ...], feature_slots):
        source: object | None = getattr(slot, "source", None)
        requested: object = getattr(source, "requested_sessions", ())
        if (
            isinstance(requested, tuple)
            and requested
            and isinstance(requested[-1], date)
        ):
            sessions.append(requested[-1])
    return max(sessions).isoformat() if sessions else None


def _rows(  # noqa: C901 - complete fail-closed evidence binding
    root: Path,
    scan: dict[str, object],
    rows: object,
    *,
    re_admit_observations: bool = True,
    observation_bindings: list[tuple[str, str]] | None = None,
) -> list[dict[str, object]]:
    raw_symbols = scan.get("evaluated_symbols")
    raw_candidates = scan.get("candidates")
    raw_other = scan.get("other_stocks")
    if (
        type(rows) is not list
        or type(raw_symbols) is not list
        or type(raw_candidates) is not list
        or type(raw_other) is not list
    ):
        raise ValueError("invalid evidence rows")
    symbols = cast(list[object], raw_symbols)
    candidates = cast(list[object], raw_candidates)
    other = cast(list[object], raw_other)
    evidence_rows = cast(list[object], rows)
    if len(symbols) != scan.get("total_stocks_scanned"):
        raise ValueError("invalid evidence rows")
    outcomes: dict[str, tuple[str, str]] = {}
    for item in candidates:
        if type(item) is not dict:
            raise ValueError("invalid candidate")
        candidate = cast(dict[str, object], item)
        symbol = candidate.get("symbol")
        decision = candidate.get("decision")
        safety = candidate.get("safety_eligibility")
        if (
            type(symbol) is not str
            or type(decision) is not str
            or type(safety) is not dict
        ):
            raise ValueError("invalid candidate")
        safety_value = cast(dict[str, object], safety)
        status = safety_value.get("status")
        if type(status) is not str:
            raise ValueError("invalid candidate")
        outcomes[symbol] = (decision, status)
    for item in other:
        if type(item) is not dict:
            raise ValueError("invalid stock")
        stock = cast(dict[str, object], item)
        symbol = stock.get("symbol")
        decision = stock.get("decision")
        safety = stock.get("safety_status")
        if (
            type(symbol) is not str
            or type(decision) is not str
            or type(safety) is not str
        ):
            raise ValueError("invalid stock")
        outcomes[symbol] = (decision, safety)
    if (
        any(type(symbol) is not str for symbol in symbols)
        or len(set(cast(list[str], symbols))) != len(symbols)
        or set(cast(list[str], symbols)) != set(outcomes)
    ):
        raise ValueError("selection binding mismatch")
    admitted: list[dict[str, object]] = []
    for position, item in enumerate(evidence_rows):
        if type(item) is not dict:
            raise ValueError("invalid evidence row")
        row = cast(dict[str, object], item)
        if set(row) != {"symbol", "decision", "safety_status", "observation_handle"}:
            raise ValueError("invalid evidence row")
        symbol, decision, safety, handle = (
            row.get("symbol"),
            row.get("decision"),
            row.get("safety_status"),
            row.get("observation_handle"),
        )
        if (
            type(symbol) is not str
            or type(decision) is not str
            or type(safety) is not str
            or position >= len(symbols)
            or symbol != symbols[position]
            or outcomes.get(symbol) != (decision, safety)
        ):
            raise ValueError("evidence binding mismatch")
        if handle is None:
            if decision != "UNKNOWN" or safety != "UNKNOWN":
                raise ValueError("terminal state mismatch")
        else:
            if type(handle) is not str or _DIGEST.fullmatch(handle) is None:
                raise ValueError("invalid evidence handle")
            if not re_admit_observations:
                if observation_bindings is not None:
                    observation_bindings.append((symbol, handle))
            else:
                observation = read_stock_observation_v1(root, handle)
                if (
                    observation.question != "CURRENT_STRUCTURE"
                    or observation.status != "READY"
                    or observation.symbol != symbol
                ):
                    raise ValueError("observation binding mismatch")
        admitted.append(row)
    if len(admitted) != len(symbols):
        raise ValueError("evidence count mismatch")
    return admitted


def _record_scan_decision_evidence_v1(  # pyright: ignore[reportUnusedFunction]
    root: Path, scan: dict[str, object], rows: list[dict[str, object]]
) -> str:
    """Persist scanner-owned state only after every admitted observation revalidates."""
    try:
        admitted_scan = _validate_scan(scan)
        admitted_rows = _rows(root, admitted_scan, rows)
        raw = _canonical(
            {
                "contract_version": CONTRACT_VERSION,
                "scan": admitted_scan,
                "scan_result_identity_sha256": admitted_scan["result_identity_sha256"],
                "symbol_evidence": admitted_rows,
            }
        )
        _closed(raw)
        handle = hashlib.sha256(raw).hexdigest()
        with (
            _lease(root, create=True) as lease,
            lease.root_operation(root) as operation,
            private_store._open_private_directory(  # pyright: ignore[reportPrivateUsage]
                operation, operation.descriptor, _NAMESPACE, create=True
            ) as directory,
        ):
            private_store.publish_capture_bytes(
                operation, directory, f"{handle}.json", raw
            )
        return handle
    except Exception as error:  # noqa: BLE001 - closed persistence boundary
        raise ScanDecisionEvidenceUnavailable(
            "DECISION_EVIDENCE_UNAVAILABLE"
        ) from error


def _admitted_handle(
    directory: private_store._PrivateDirectory,  # pyright: ignore[reportPrivateUsage]
    name: str,
) -> str:
    handle = name.removesuffix(".json")
    if not name.endswith(".json") or _DIGEST.fullmatch(handle) is None:
        raise ValueError("unexpected decision evidence entry")
    try:
        info = os.stat(name, dir_fd=directory.descriptor, follow_symlinks=False)
    except OSError as error:
        raise ValueError("decision evidence entry unreadable") from error
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_nlink != 1
        or stat.S_IMODE(info.st_mode) != 0o400
        or not 1 <= info.st_size <= _MAX_BYTES
    ):
        raise ValueError("unsafe decision evidence entry")
    return handle


def list_scan_decision_evidence_handles_v1(root: Path) -> tuple[str, ...]:
    """List retained immutable decision-evidence handles in deterministic order.

    An admitted private root with neither a lock nor a namespace means no
    retained evidence and is read without creating anything. Any lock or
    namespace present is leased read-only; unsafe, busy, or oversized stores
    fail closed instead of being silently reported empty.
    """
    try:
        lease = _lease(root)
    except ValueError:
        if _uninitialized_evidence_root(root):
            return ()
        raise ScanDecisionEvidenceUnavailable("DECISION_EVIDENCE_UNAVAILABLE") from None
    except Exception:  # noqa: BLE001 - redacted public read boundary
        raise ScanDecisionEvidenceUnavailable("DECISION_EVIDENCE_UNAVAILABLE") from None
    try:
        with lease, ExitStack() as stack:
            operation = stack.enter_context(lease.read_operation(root))
            try:
                directory = stack.enter_context(
                    private_store._open_private_directory(  # pyright: ignore[reportPrivateUsage]
                        operation, operation.descriptor, _NAMESPACE, create=False
                    )
                )
            except FileNotFoundError as error:
                raise ValueError("decision evidence namespace unavailable") from error
            names = os.listdir(directory.descriptor)
            if len(names) > _MAX_LISTED_RECORDS:
                raise ValueError("decision evidence store exceeded")
            handles = sorted(_admitted_handle(directory, name) for name in names)
            directory.ensure_live()
        return tuple(handles)
    except ScanDecisionEvidenceUnavailable:
        raise
    except Exception:  # noqa: BLE001 - redacted public read boundary
        raise ScanDecisionEvidenceUnavailable("DECISION_EVIDENCE_UNAVAILABLE") from None


def _read_historical_observation_projection(
    root: Path, handle: str
) -> producer.CurrentStockResearchResultV2:
    """Admit a retained observation whose inner producer identity is historical.

    Used only by the completed-session scan projection after the strict current
    producer read rejects the record. The outer observation-store record and
    runtime must still match current code, and the full current-code rebuild
    must reproduce every other retained field exactly.
    """
    if type(handle) is not str or _DIGEST.fullmatch(handle) is None:
        raise ValueError("invalid observation handle")
    runtime = observations._runtime_identity()  # pyright: ignore[reportPrivateUsage]
    with (
        observations._lease(root) as lease,  # pyright: ignore[reportPrivateUsage]
        ExitStack() as stack,
    ):
        operation = stack.enter_context(lease.read_operation(root))
        directory = stack.enter_context(
            private_store._open_private_directory(  # pyright: ignore[reportPrivateUsage]
                operation,
                operation.descriptor,
                observations._NAMESPACE,  # pyright: ignore[reportPrivateUsage]
                create=False,
            )
        )
        raw = private_store.read_exact_capture_file(
            operation, directory, f"{handle}.json", observations.MAX_RECORD_BYTES_V1
        )
        saved = observations._closed_json(raw)  # pyright: ignore[reportPrivateUsage]
        if (
            hashlib.sha256(raw).hexdigest() != handle
            or set(saved)
            != {"contract_version", "runtime_code_identity_sha256", "result"}
            or saved["contract_version"] != observations.CONTRACT_VERSION_V1
        ):
            raise ValueError("unsupported observation record")
        outer_runtime = saved["runtime_code_identity_sha256"]
        if (
            type(outer_runtime) is not str
            or _DIGEST.fullmatch(outer_runtime) is None
            or outer_runtime != runtime
        ):
            raise ValueError("unsupported observation record")
        result = observations._object(  # pyright: ignore[reportPrivateUsage]
            saved["result"]
        )
        inner_runtime = result.get("runtime_code_identity_sha256")
        if type(inner_runtime) is not str or _DIGEST.fullmatch(inner_runtime) is None:
            raise ValueError("unsupported observation record")
        patched = {
            **result,
            "runtime_code_identity_sha256": producer._runtime_identity(),  # pyright: ignore[reportPrivateUsage]
        }
        rebuilt = observations._rebuild(  # pyright: ignore[reportPrivateUsage]
            root, lease, patched
        )
        directory.ensure_live()
        return rebuilt


def _read_scan_decision_evidence(  # noqa: C901 - closed read boundary
    root: Path,
    handle: str,
    *,
    include_completed_session: bool,
    read_completed_session_observation: bool = True,
    include_rows: bool = False,
) -> dict[str, object]:
    try:
        if type(handle) is not str or _DIGEST.fullmatch(handle) is None:
            raise ValueError("invalid evidence handle")
        with _lease(root) as lease, ExitStack() as stack:
            operation = stack.enter_context(lease.read_operation(root))
            directory = stack.enter_context(
                private_store._open_private_directory(  # pyright: ignore[reportPrivateUsage]
                    operation, operation.descriptor, _NAMESPACE, create=False
                )
            )
            raw = private_store.read_exact_capture_file(
                operation, directory, f"{handle}.json", _MAX_BYTES
            )
            directory.ensure_live()
        saved = _closed(raw)
        if (
            hashlib.sha256(raw).hexdigest() != handle
            or set(saved)
            != {
                "contract_version",
                "scan",
                "scan_result_identity_sha256",
                "symbol_evidence",
            }
            or saved["contract_version"] != CONTRACT_VERSION
        ):
            raise ValueError("unsupported evidence record")
        scan = _validate_scan(
            saved["scan"], require_current_runtime=not include_completed_session
        )
        if saved["scan_result_identity_sha256"] != scan["result_identity_sha256"]:
            raise ValueError("scan binding mismatch")
        bindings: list[tuple[str, str]] | None = (
            [] if include_completed_session else None
        )
        admitted_rows = _rows(
            root,
            scan,
            saved["symbol_evidence"],
            re_admit_observations=not include_completed_session,
            observation_bindings=bindings,
        )
        result: dict[str, object] = {
            "schema": ENVELOPE_SCHEMA,
            "decision_evidence_handle": handle,
            "scan": scan,
        }
        if include_rows:
            result["symbol_evidence"] = admitted_rows
        if bindings is not None and read_completed_session_observation:
            if not bindings:
                result["completed_session"] = None
            else:
                symbol, observation_handle = bindings[0]
                try:
                    observation = read_stock_observation_v1(root, observation_handle)
                except StockObservationUnavailableV1:
                    observation = _read_historical_observation_projection(
                        root, observation_handle
                    )
                if (
                    observation.question != "CURRENT_STRUCTURE"
                    or observation.status != "READY"
                    or observation.symbol != symbol
                ):
                    raise ValueError("observation binding mismatch")
                completed_session = _completed_session(observation)
                if completed_session is None:
                    raise ValueError("completed session is unavailable")
                result["completed_session"] = completed_session
        return result
    except Exception:  # noqa: BLE001 - redacted public read boundary
        raise ScanDecisionEvidenceUnavailable("DECISION_EVIDENCE_UNAVAILABLE") from None


def read_scan_decision_evidence_v1(root: Path, handle: str) -> dict[str, object]:
    """Re-admit one exact immutable record without provider access."""
    return _read_scan_decision_evidence(root, handle, include_completed_session=False)


def read_scan_decision_evidence_completed_session_v1(
    root: Path, handle: str
) -> dict[str, object]:
    """Read one immutable scan and project its admitted completed session."""
    return _read_scan_decision_evidence(root, handle, include_completed_session=True)


def read_scan_decision_evidence_for_grading_v1(
    root: Path, handle: str
) -> dict[str, object]:
    """Read one immutable page with closed rows but no current observation re-admission."""
    return _read_scan_decision_evidence(
        root,
        handle,
        include_completed_session=True,
        read_completed_session_observation=False,
        include_rows=True,
    )


def read_scan_decision_evidence_metadata_v1(
    root: Path, handle: str
) -> dict[str, object]:
    """Read only the timestamp/schema of one immutable evidence record.

    Used for explicit segment selection before current-runtime admission.
    """
    try:
        if type(handle) is not str or _DIGEST.fullmatch(handle) is None:
            raise ValueError("invalid evidence handle")
        with _lease(root) as lease, ExitStack() as stack:
            operation = stack.enter_context(lease.read_operation(root))
            directory = stack.enter_context(
                private_store._open_private_directory(  # pyright: ignore[reportPrivateUsage]
                    operation, operation.descriptor, _NAMESPACE, create=False
                )
            )
            raw = private_store.read_exact_capture_file(
                operation, directory, f"{handle}.json", _MAX_BYTES
            )
            directory.ensure_live()
        saved = _closed(raw)
        if (
            hashlib.sha256(raw).hexdigest() != handle
            or set(saved)
            != {
                "contract_version",
                "scan",
                "scan_result_identity_sha256",
                "symbol_evidence",
            }
            or saved["contract_version"] != CONTRACT_VERSION
            or type(saved["scan"]) is not dict
        ):
            raise ValueError("unsupported evidence record")
        scan = cast(dict[str, object], saved["scan"])
        schema = scan.get("schema")
        timestamp = scan.get("scan_timestamp")
        if type(schema) is not str or schema not in _SCAN_KEYS:
            raise ValueError("invalid scan schema")
        if type(timestamp) is not str or _INSTANT.fullmatch(timestamp) is None:
            raise ValueError("invalid scan timestamp")
        result: dict[str, object] = {
            "decision_evidence_handle": handle,
            "scan_schema": schema,
            "scan_timestamp": timestamp,
        }
        runtime_identity = scan.get("runtime_code_identity_sha256")
        if (
            type(runtime_identity) is str
            and _DIGEST.fullmatch(runtime_identity) is not None
        ):
            result["scanner_runtime_code_identity_sha256"] = runtime_identity
        return result
    except Exception:  # noqa: BLE001 - redacted public read boundary
        raise ScanDecisionEvidenceUnavailable("DECISION_EVIDENCE_UNAVAILABLE") from None
