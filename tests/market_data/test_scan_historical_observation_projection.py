"""Regression checks for historical completed-session observation projection."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import stat
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest

import swing_trading_ai_assistant.market_data.scan_decision_evidence as evidence_module
from swing_trading_ai_assistant.market_data import (
    current_stock_research_v2 as producer,
)
from swing_trading_ai_assistant.market_data import stock_observations
from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    ScanDecisionEvidenceUnavailable,
    read_scan_decision_evidence_completed_session_v1,
    read_scan_decision_evidence_for_grading_v1,
    read_scan_decision_evidence_v1,
)
from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
    SCAN_SCHEMA,
)
from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
    _runtime_identity as _scanner_runtime_identity,
)
from swing_trading_ai_assistant.market_data.stock_observations import (
    StockObservationUnavailableV1,
    read_stock_observation_v1,
)

_HELPER = Path(__file__).with_name("test_current_stock_observation_comparison.py")
_SPEC = importlib.util.spec_from_file_location(
    "scan_historical_observation_projection_sources", _HELPER
)
assert _SPEC is not None and _SPEC.loader is not None
sources = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = sources
_SPEC.loader.exec_module(sources)

_OBSERVATION_INSTANT = datetime(2026, 8, 26, 4, 15, tzinfo=UTC)
_SCAN_TIMESTAMP = "2026-08-27T00:00:00.000000Z"
_SYMBOL = "PNB"
_PRIOR_PRODUCER_RUNTIME = "7" * 64
_ENVELOPE_KEYS = {
    "schema",
    "decision_evidence_handle",
    "scan",
    "completed_session",
}
_TAMPER_CASES = (
    "outer_runtime",
    "inner_runtime_text",
    "inner_runtime_short",
    "mapping",
    "capture_revision",
    "known_time",
    "limitations",
    "extra_member_fact",
    "noncanonical_json",
    "handle_mismatch",
)
_REBUILD_TAMPER_CASES = (
    "mapping",
    "capture_revision",
    "known_time",
    "limitations",
    "extra_member_fact",
)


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


def _publish_raw(root: Path, raw: bytes) -> str:
    handle = hashlib.sha256(raw).hexdigest()
    target = root / "stock-observations-v1" / f"{handle}.json"
    target.write_bytes(raw)
    target.chmod(0o400)
    return handle


def _publish_observation(root: Path, saved: dict[str, Any]) -> str:
    return _publish_raw(root, stock_observations._canonical(saved))


def _expected_completed_session(
    observation: producer.CurrentStockResearchResultV2,
) -> str:
    packet = observation.packet
    assert packet is not None
    sessions = [
        slot.source.requested_sessions[-1]
        for slot in packet.feature_slots
        if slot.source is not None and slot.source.requested_sessions
    ]
    assert sessions
    return max(sessions).isoformat()


def _snapshot(root: Path) -> dict[str, tuple[object, ...]]:
    entries: dict[str, tuple[object, ...]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries[relative] = ("symlink",)
        elif path.is_dir():
            entries[relative] = ("dir", stat.S_IMODE(path.stat().st_mode))
        else:
            entries[relative] = (
                hashlib.sha256(path.read_bytes()).hexdigest(),
                stat.S_IMODE(path.stat().st_mode),
            )
    return entries


def _scan(symbol: str = _SYMBOL) -> dict[str, object]:
    return _reseal(
        {
            "schema": SCAN_SCHEMA,
            "scan_timestamp": _SCAN_TIMESTAMP,
            "storage_root_sha256": "a" * 64,
            "universe_type": "EXPLICIT",
            "universe_evidence": None,
            "priority_validated_candidate_count": None,
            "tier2_fallback_triggered": False,
            "market_regime": {},
            "benchmark_median_return_20d": "+0.00%",
            "total_stocks_scanned": 1,
            "evaluated_symbols": [symbol],
            "candidate_count": 0,
            "eligible_count": 0,
            "ineligible_count": 0,
            "unknown_count": 1,
            "candidates": [],
            "other_stocks": [
                {
                    "symbol": symbol,
                    "decision": "UNKNOWN",
                    "safety_status": "UNKNOWN",
                }
            ],
            "runtime_code_identity_sha256": _scanner_runtime_identity(),
        }
    )


def _reseal(scan: dict[str, object]) -> dict[str, object]:
    scan.pop("result_identity_sha256", None)
    scan["result_identity_sha256"] = hashlib.sha256(_canonical(scan)).hexdigest()
    return scan


def _rows(handle: str) -> list[dict[str, object]]:
    return [
        {
            "symbol": _SYMBOL,
            "decision": "UNKNOWN",
            "safety_status": "UNKNOWN",
            "observation_handle": handle,
        }
    ]


def _record_page(
    root: Path,
    scan: dict[str, object],
    rows: list[dict[str, object]],
    observation: producer.CurrentStockResearchResultV2 | None = None,
) -> str:
    if observation is None:
        return evidence_module._record_scan_decision_evidence_v1(root, scan, rows)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            evidence_module,
            "read_stock_observation_v1",
            lambda *_args, **_kwargs: observation,
        )
        return evidence_module._record_scan_decision_evidence_v1(root, scan, rows)


def _mutate_observation(saved: dict[str, Any], kind: str) -> None:
    result = cast(dict[str, Any], saved["result"])
    if kind == "outer_runtime":
        assert saved["runtime_code_identity_sha256"] != "0" * 64
        saved["runtime_code_identity_sha256"] = "0" * 64
        return
    if kind == "inner_runtime_text":
        result["runtime_code_identity_sha256"] = "not-a-digest"
        return
    if kind == "inner_runtime_short":
        result["runtime_code_identity_sha256"] = "7" * 63
        return
    packet = cast(dict[str, Any], result["packet"])
    if kind == "mapping":
        projection = cast(dict[str, Any], packet["mapping_projection"])
        members = cast(list[dict[str, Any]], projection["members"])
        assert members[0]["isin"] != "INE062A01020"
        members[0]["isin"] = "INE062A01020"
    elif kind == "capture_revision":
        slots = cast(list[dict[str, Any]], packet["feature_slots"])
        source = next(
            cast(dict[str, Any], slot["source"])
            for slot in slots
            if slot["source"] is not None
        )
        assert source["capture_revision_identity_sha256"] != "a" * 64
        source["capture_revision_identity_sha256"] = "a" * 64
    elif kind == "known_time":
        assert result["evidence_known_at"] != "2026-08-25T04:15:00.000000Z"
        result["evidence_known_at"] = "2026-08-25T04:15:00.000000Z"
    elif kind == "limitations":
        assert result["limitations"] != ["eligible_to_trade"]
        result["limitations"] = ["eligible_to_trade"]
    elif kind == "extra_member_fact":
        members = cast(list[dict[str, Any]], packet["members"])
        assert "extra_fact" not in members[0]
        members[0]["extra_fact"] = "BUY"
    else:
        raise AssertionError(f"unknown tamper {kind}")


def _publish_tampered_observation(root: Path, historical_handle: str, kind: str) -> str:
    raw = (root / "stock-observations-v1" / f"{historical_handle}.json").read_bytes()
    saved = stock_observations._closed_json(raw)
    if kind == "noncanonical_json":
        return _publish_raw(
            root,
            json.dumps(saved, indent=2, sort_keys=True).encode("utf-8") + b"\n",
        )
    if kind == "handle_mismatch":
        wrong_handle = hashlib.sha256(raw + b"handle-mismatch").hexdigest()
        target = root / "stock-observations-v1" / f"{wrong_handle}.json"
        target.write_bytes(raw)
        target.chmod(0o400)
        return wrong_handle
    _mutate_observation(saved, kind)
    return _publish_observation(root, saved)


@pytest.fixture
def retained(
    tmp_path: Path,
) -> tuple[Path, producer.CurrentStockResearchResultV2, str, str, str]:
    root = tmp_path / "evidence"
    original = sources._observation(
        root, _OBSERVATION_INSTANT, question="CURRENT_STRUCTURE"
    )
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    current_handle = stock_observations.record_stock_observation_v1(root, original)
    record_path = root / "stock-observations-v1" / f"{current_handle}.json"
    current_raw = record_path.read_bytes()
    assert stat.S_IMODE(record_path.stat().st_mode) == 0o400
    saved = stock_observations._closed_json(current_raw)
    assert (
        saved["runtime_code_identity_sha256"] == stock_observations._runtime_identity()
    )
    result = cast(dict[str, Any], saved["result"])
    assert result["runtime_code_identity_sha256"] == producer._runtime_identity()
    assert producer._runtime_identity() != _PRIOR_PRODUCER_RUNTIME
    expected_session = _expected_completed_session(original)
    stored_sessions = [
        slot["source"]["requested_sessions"][-1]
        for slot in result["packet"]["feature_slots"]
        if slot["source"] is not None and slot["source"]["requested_sessions"]
    ]
    assert expected_session == max(stored_sessions)
    assert date.fromisoformat(_SCAN_TIMESTAMP[:10]) > date.fromisoformat(
        expected_session
    )
    result["runtime_code_identity_sha256"] = _PRIOR_PRODUCER_RUNTIME
    historical_handle = _publish_observation(root, saved)
    assert historical_handle != current_handle
    historical_path = root / "stock-observations-v1" / f"{historical_handle}.json"
    assert stat.S_IMODE(historical_path.stat().st_mode) == 0o400
    return root, original, current_handle, historical_handle, expected_session


def test_historical_producer_observation_projects_completed_session(
    retained: tuple[Path, producer.CurrentStockResearchResultV2, str, str, str],
) -> None:
    root, original, current_handle, historical_handle, expected_session = retained
    assert historical_handle != current_handle
    scan = _scan()
    page_handle = _record_page(root, scan, _rows(historical_handle), original)
    before = _snapshot(root)

    record = read_scan_decision_evidence_completed_session_v1(root, page_handle)

    assert _snapshot(root) == before
    assert set(record) == _ENVELOPE_KEYS
    assert record == {
        "schema": evidence_module.ENVELOPE_SCHEMA,
        "decision_evidence_handle": page_handle,
        "scan": scan,
        "completed_session": expected_session,
    }


def test_strict_boundaries_still_reject_historical_producer_observation(
    retained: tuple[Path, producer.CurrentStockResearchResultV2, str, str, str],
) -> None:
    root, original, _, historical_handle, _ = retained
    scan = _scan()
    rows = _rows(historical_handle)
    page_handle = _record_page(root, scan, rows, original)

    with pytest.raises(StockObservationUnavailableV1):
        read_stock_observation_v1(root, historical_handle)
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        read_scan_decision_evidence_v1(root, page_handle)
    grading = read_scan_decision_evidence_for_grading_v1(root, page_handle)
    assert grading["scan"] == scan
    assert grading["symbol_evidence"] == rows
    assert "completed_session" not in grading


def test_current_producer_observation_projection_is_unchanged(
    retained: tuple[Path, producer.CurrentStockResearchResultV2, str, str, str],
) -> None:
    root, _, current_handle, _, expected_session = retained
    scan = _scan()
    page_handle = evidence_module._record_scan_decision_evidence_v1(
        root, scan, _rows(current_handle)
    )
    before = _snapshot(root)

    record = read_scan_decision_evidence_completed_session_v1(root, page_handle)

    assert _snapshot(root) == before
    assert set(record) == _ENVELOPE_KEYS
    assert record == {
        "schema": evidence_module.ENVELOPE_SCHEMA,
        "decision_evidence_handle": page_handle,
        "scan": scan,
        "completed_session": expected_session,
    }


@pytest.mark.parametrize("kind", _TAMPER_CASES)
def test_tampered_historical_observation_projection_fails_closed(
    retained: tuple[Path, producer.CurrentStockResearchResultV2, str, str, str],
    kind: str,
) -> None:
    root, original, current_handle, historical_handle, _ = retained
    tampered_handle = _publish_tampered_observation(root, historical_handle, kind)
    assert tampered_handle != current_handle
    assert tampered_handle != historical_handle
    scan = _scan()
    page_handle = _record_page(root, scan, _rows(tampered_handle), original)

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        read_scan_decision_evidence_completed_session_v1(root, page_handle)


@pytest.mark.parametrize("kind", _REBUILD_TAMPER_CASES)
def test_tampered_observation_fails_current_full_rebuild(
    retained: tuple[Path, producer.CurrentStockResearchResultV2, str, str, str],
    kind: str,
) -> None:
    root, _, current_handle, _, _ = retained
    raw = (root / "stock-observations-v1" / f"{current_handle}.json").read_bytes()
    saved = stock_observations._closed_json(raw)
    _mutate_observation(saved, kind)
    tampered_handle = _publish_observation(root, saved)

    with pytest.raises(StockObservationUnavailableV1):
        read_stock_observation_v1(root, tampered_handle)


@pytest.mark.parametrize("damage", ("missing", "mode", "symlink"))
def test_historical_observation_store_integrity_failure_fails_closed(
    retained: tuple[Path, producer.CurrentStockResearchResultV2, str, str, str],
    damage: str,
) -> None:
    root, original, _, historical_handle, _ = retained
    scan = _scan()
    page_handle = _record_page(root, scan, _rows(historical_handle), original)
    record = root / "stock-observations-v1" / f"{historical_handle}.json"
    if damage == "missing":
        record.unlink()
    elif damage == "mode":
        record.chmod(0o644)
    else:
        relocated = root / "relocated-observation.json"
        record.rename(relocated)
        record.symlink_to(relocated)

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        read_scan_decision_evidence_completed_session_v1(root, page_handle)
