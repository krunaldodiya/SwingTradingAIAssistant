"""Contract tests for immutable scanner decision evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import swing_trading_ai_assistant.market_data.scan_decision_evidence as evidence_module
from scripts import pass_report
from swing_trading_ai_assistant.historical_evaluation import (
    walkforward_eval as walkforward,
)
from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (
    capture_nifty500,
    read_nifty500,
)
from swing_trading_ai_assistant.market_data.corporate_actions import (
    _valid_isin,
)
from swing_trading_ai_assistant.market_data.premarket_brief import (
    build_premarket_brief,
)
from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    ScanDecisionEvidenceUnavailable,
    _record_scan_decision_evidence_v1,
    list_scan_decision_evidence_handles_v1,
    read_scan_decision_evidence_completed_session_v1,
    read_scan_decision_evidence_for_grading_v1,
    read_scan_decision_evidence_v1,
)
from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
    SCAN_SCHEMA,
    _runtime_identity,
)
from swing_trading_ai_assistant.market_data.storage_root_lease import (
    StorageRootLease,
)


def _scan(schema: str = "swing-trade-scan@v2") -> dict[str, object]:
    value: dict[str, object] = {
        "schema": schema,
        "scan_timestamp": "2026-10-17T00:00:00.000000Z",
        "storage_root_sha256": "a" * 64,
        "universe_type": "EXPLICIT",
        "universe_evidence": None,
        "priority_validated_candidate_count": None,
        "tier2_fallback_triggered": False,
        "market_regime": {},
        "benchmark_median_return_20d": "+0.00%",
        "total_stocks_scanned": 1,
        "evaluated_symbols": ["DEMO"],
        "candidate_count": 0,
        "eligible_count": 0,
        "ineligible_count": 0,
        "unknown_count": 1,
        "candidates": [],
        "other_stocks": [
            {"symbol": "DEMO", "decision": "UNKNOWN", "safety_status": "UNKNOWN"}
        ],
        "runtime_code_identity_sha256": _runtime_identity(),
    }
    return _reseal(value)


def _reseal(value: dict[str, object]) -> dict[str, object]:
    value.pop("result_identity_sha256", None)
    raw = (
        json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )
    value["result_identity_sha256"] = hashlib.sha256(raw).hexdigest()
    return value


def _rows() -> list[dict[str, object]]:
    return [
        {
            "symbol": "DEMO",
            "decision": "UNKNOWN",
            "safety_status": "UNKNOWN",
            "observation_handle": None,
        }
    ]


def _retired_v2_scan(
    universe_type: str,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    symbols = [f"L{index:03d}" for index in range(500)]
    scan: dict[str, object] = {
        "schema": "swing-trade-scan@v2",
        "scan_timestamp": "2026-10-17T00:00:00.000000Z",
        "storage_root_sha256": "a" * 64,
        "universe_type": universe_type,
        "universe_evidence": {"nifty100_source_url": "https://example.invalid"},
        "priority_validated_candidate_count": 0,
        "tier2_fallback_triggered": True,
        "market_regime": {},
        "benchmark_median_return_20d": "+0.00%",
        "total_stocks_scanned": len(symbols),
        "evaluated_symbols": symbols,
        "candidate_count": 0,
        "eligible_count": 0,
        "ineligible_count": 0,
        "unknown_count": len(symbols),
        "candidates": [],
        "other_stocks": [
            {"symbol": symbol, "decision": "UNKNOWN", "safety_status": "UNKNOWN"}
            for symbol in symbols
        ],
        "runtime_code_identity_sha256": _runtime_identity(),
    }
    _reseal(scan)
    rows: list[dict[str, object]] = [
        {
            "symbol": symbol,
            "decision": "UNKNOWN",
            "safety_status": "UNKNOWN",
            "observation_handle": None,
        }
        for symbol in symbols
    ]
    return scan, rows


def test_stale_scanner_runtime_refuses_publication(tmp_path: Path) -> None:
    scan = _scan()
    scan["runtime_code_identity_sha256"] = "b" * 64
    scan.pop("result_identity_sha256")
    raw = (
        json.dumps(
            scan,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )
    scan["result_identity_sha256"] = hashlib.sha256(raw).hexdigest()

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        _record_scan_decision_evidence_v1(tmp_path, scan, _rows())


def test_unavailable_row_cannot_be_relabelled(tmp_path: Path) -> None:
    rows = _rows()
    rows[0]["decision"] = "NO_TRADE"

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        _record_scan_decision_evidence_v1(tmp_path, _scan(), rows)


def test_retained_terminal_unavailable_evidence_round_trips(tmp_path: Path) -> None:
    handle = _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows())

    result = read_scan_decision_evidence_v1(tmp_path, handle)

    assert result["decision_evidence_handle"] == handle
    assert result["scan"] == _scan()


def test_current_v3_scan_is_admitted(tmp_path: Path) -> None:
    scan = _scan(SCAN_SCHEMA)
    handle = _record_scan_decision_evidence_v1(tmp_path, scan, _rows())

    result = read_scan_decision_evidence_v1(tmp_path, handle)

    assert result["scan"]["schema"] == SCAN_SCHEMA


def test_completed_session_projects_non_candidate_observation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real zero-candidate market page retains its completed session."""
    scan = _scan(SCAN_SCHEMA)
    scan.update(
        {
            "eligible_count": 1,
            "unknown_count": 0,
            "other_stocks": [
                {"symbol": "DEMO", "decision": "NO_TRADE", "safety_status": "ELIGIBLE"}
            ],
        }
    )
    _reseal(scan)
    observation = SimpleNamespace(
        question="CURRENT_STRUCTURE",
        status="READY",
        symbol="DEMO",
        packet=SimpleNamespace(
            feature_slots=(
                SimpleNamespace(
                    source=SimpleNamespace(requested_sessions=(date(2026, 10, 29),))
                ),
            )
        ),
    )
    monkeypatch.setattr(
        evidence_module, "read_stock_observation_v1", lambda root, handle: observation
    )
    handle = _record_scan_decision_evidence_v1(
        tmp_path,
        scan,
        [
            {
                "symbol": "DEMO",
                "decision": "NO_TRADE",
                "safety_status": "ELIGIBLE",
                "observation_handle": "a" * 64,
            }
        ],
    )

    record = read_scan_decision_evidence_completed_session_v1(tmp_path, handle)

    assert record["completed_session"] == "2026-10-29"


def test_tampered_evidence_fails_closed(tmp_path: Path) -> None:
    handle = _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows())
    path = tmp_path / "scan-decision-evidence-v1" / f"{handle}.json"
    path.unlink()
    path.write_text("{}\n")
    path.chmod(0o400)

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        read_scan_decision_evidence_v1(tmp_path, handle)


def test_duplicate_symbol_evidence_refuses_publication(tmp_path: Path) -> None:
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows() + _rows())


def test_non_ready_observation_reference_refuses_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan = _scan()
    scan.update(
        {
            "candidate_count": 1,
            "eligible_count": 1,
            "unknown_count": 0,
            "candidates": [
                {
                    "symbol": "DEMO",
                    "decision": "RESEARCH_CANDIDATE",
                    "safety_eligibility": {"status": "ELIGIBLE"},
                }
            ],
            "other_stocks": [],
        }
    )
    _reseal(scan)
    rows: list[dict[str, object]] = [
        {
            "symbol": "DEMO",
            "decision": "RESEARCH_CANDIDATE",
            "safety_status": "ELIGIBLE",
            "observation_handle": "b" * 64,
        }
    ]

    class _NotReadyObservation:
        question = "CURRENT_STRUCTURE"
        status = "UNAVAILABLE"
        symbol = "DEMO"

    monkeypatch.setattr(
        evidence_module,
        "read_stock_observation_v1",
        lambda *_args, **_kwargs: _NotReadyObservation(),
    )

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        _record_scan_decision_evidence_v1(tmp_path, scan, rows)


def test_legacy_v1_nifty500_scan_shape_is_admitted(tmp_path: Path) -> None:
    symbols = [f"L{index:03d}" for index in range(500)]
    scan: dict[str, object] = {
        "schema": "swing-trade-scan@v1",
        "scan_timestamp": "2026-10-17T00:00:00.000000Z",
        "storage_root_sha256": "a" * 64,
        "universe_type": "NIFTY_100_PRIORITY_NIFTY_500",
        "universe_evidence": {"nifty100_source_url": "https://example.invalid"},
        "nifty100_validated_candidate_count": 0,
        "nifty500_fallback_triggered": True,
        "market_regime": {},
        "benchmark_median_return_20d": "+0.00%",
        "total_stocks_scanned": 500,
        "evaluated_symbols": symbols,
        "candidate_count": 0,
        "eligible_count": 0,
        "ineligible_count": 0,
        "unknown_count": 500,
        "candidates": [],
        "other_stocks": [
            {"symbol": symbol, "decision": "UNKNOWN", "safety_status": "UNKNOWN"}
            for symbol in symbols
        ],
        "runtime_code_identity_sha256": _runtime_identity(),
    }
    _reseal(scan)
    rows: list[dict[str, object]] = [
        {
            "symbol": symbol,
            "decision": "UNKNOWN",
            "safety_status": "UNKNOWN",
            "observation_handle": None,
        }
        for symbol in symbols
    ]

    handle = _record_scan_decision_evidence_v1(tmp_path, scan, rows)

    assert read_scan_decision_evidence_v1(tmp_path, handle)["scan"] == scan


@pytest.mark.parametrize("universe_type", ("NIFTY_500", "NIFTY_100_PRIORITY_NIFTY_500"))
def test_v2_scan_with_retired_or_legacy_universe_type_is_rejected(
    tmp_path: Path, universe_type: str
) -> None:
    scan, rows = _retired_v2_scan(universe_type)

    with pytest.raises(ScanDecisionEvidenceUnavailable) as unavailable:
        _record_scan_decision_evidence_v1(tmp_path, scan, rows)

    assert str(unavailable.value.__cause__) == "invalid universe type"


def test_lister_treats_only_a_fully_uninitialized_root_as_empty(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    root.chmod(0o700)

    assert list_scan_decision_evidence_handles_v1(root) == ()
    assert list(root.iterdir()) == []

    lock = root / ".ingestion.lock"
    lock.write_text("")
    lock.chmod(0o600)
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        list_scan_decision_evidence_handles_v1(root)

    lock.unlink()
    namespace = root / "scan-decision-evidence-v1"
    namespace.mkdir()
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        list_scan_decision_evidence_handles_v1(root)
    namespace.rmdir()

    target = tmp_path / "target"
    target.write_text("")
    lock.symlink_to(target)
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        list_scan_decision_evidence_handles_v1(root)
    lock.unlink()

    lock.write_text("")
    lock.chmod(0o644)
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        list_scan_decision_evidence_handles_v1(root)
    lock.unlink()

    lock.mkdir()
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        list_scan_decision_evidence_handles_v1(root)


def test_lister_redacts_unexpected_lease_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    root.chmod(0o700)

    def fail(_root: object) -> object:
        raise OSError("unexpected lease failure")

    monkeypatch.setattr(evidence_module, "_lease", fail)
    with pytest.raises(ScanDecisionEvidenceUnavailable):
        list_scan_decision_evidence_handles_v1(root)


def test_validate_scan_rejects_a_non_mapping() -> None:
    with pytest.raises(ValueError, match="invalid scan"):
        evidence_module._validate_scan(None, require_current_runtime=False)


@pytest.mark.parametrize(
    ("mutate", "message"),
    (
        (lambda value: value.pop("schema"), "invalid scan schema"),
        (lambda value: value.__setitem__("extra", 1), "invalid scan schema"),
        (
            lambda value: value.__setitem__("runtime_code_identity_sha256", "bad"),
            "invalid scanner runtime identity",
        ),
        (
            lambda value: value.__setitem__("result_identity_sha256", "bad"),
            "invalid scan identity",
        ),
        (
            lambda value: value.__setitem__("result_identity_sha256", "0" * 64),
            "unadmitted scan",
        ),
    ),
)
def test_validate_scan_rejects_malformed_shapes(mutate, message: str) -> None:
    scan = _scan("swing-trade-scan@v3")
    mutate(scan)

    with pytest.raises(ValueError, match=message):
        evidence_module._validate_scan(scan, require_current_runtime=False)


def _canonical(value: object) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
        + b"\n"
    )


def _write_tampered_page(root: Path, raw: bytes) -> str:
    handle = hashlib.sha256(raw).hexdigest()
    path = root / "scan-decision-evidence-v1" / f"{handle}.json"
    path.write_bytes(raw)
    path.chmod(0o400)
    return handle


def test_grading_reader_rejects_a_row_that_contradicts_the_scan(
    tmp_path: Path,
) -> None:
    handle = _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows())
    raw = (tmp_path / "scan-decision-evidence-v1" / f"{handle}.json").read_bytes()
    value = json.loads(raw)
    value["symbol_evidence"][0]["decision"] = "RESEARCH_CANDIDATE"
    value["symbol_evidence"][0]["safety_status"] = "ELIGIBLE"
    tampered = _write_tampered_page(tmp_path, _canonical(value))

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        read_scan_decision_evidence_for_grading_v1(tmp_path, tampered)


def test_grading_reader_rejects_non_canonical_bytes(tmp_path: Path) -> None:
    handle = _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows())
    raw = (tmp_path / "scan-decision-evidence-v1" / f"{handle}.json").read_bytes()
    pretty = json.dumps(json.loads(raw), indent=2, sort_keys=True).encode() + b"\n"
    tampered = _write_tampered_page(tmp_path, pretty)

    with pytest.raises(ScanDecisionEvidenceUnavailable):
        read_scan_decision_evidence_for_grading_v1(tmp_path, tampered)


def test_metadata_reader_exposes_a_valid_scanner_identity(tmp_path: Path) -> None:
    handle = _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows())

    metadata = evidence_module.read_scan_decision_evidence_metadata_v1(tmp_path, handle)

    assert metadata["scanner_runtime_code_identity_sha256"] == _runtime_identity()


def test_metadata_reader_omits_a_malformed_scanner_identity(tmp_path: Path) -> None:
    handle = _record_scan_decision_evidence_v1(tmp_path, _scan(), _rows())
    raw = (tmp_path / "scan-decision-evidence-v1" / f"{handle}.json").read_bytes()
    value = json.loads(raw)
    value["scan"]["runtime_code_identity_sha256"] = "not-a-digest"
    tampered = _write_tampered_page(tmp_path, _canonical(value))

    metadata = evidence_module.read_scan_decision_evidence_metadata_v1(
        tmp_path, tampered
    )

    assert "scanner_runtime_code_identity_sha256" not in metadata


def test_default_nifty500_evening_decision_projects_to_next_morning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    lease = StorageRootLease.try_acquire_private_empty(tmp_path).lease
    assert lease is not None
    lease.close()
    monkeypatch.delenv("SWING_SCAN_UNIVERSE", raising=False)
    monkeypatch.setenv("SWING_REQUIRE_STRATEGY", "1")
    day, tomorrow = date(2026, 11, 30), date(2026, 12, 1)
    symbols = [f"SIM{i:03}" for i in range(500)]
    roster = ["Company Name,Industry,Symbol,Series,ISIN Code"]
    for i, symbol in enumerate(symbols):
        isin = next(
            f"INE{i:08}{digit}"
            for digit in range(10)
            if _valid_isin(f"INE{i:08}{digit}")
        )
        roster.append(
            f"{symbol},Sector {i % 10},{symbol},{'EQ' if i < 496 else 'RR'},{isin}"
        )
    capture_nifty500(
        tmp_path,
        day,
        ("\n".join(roster) + "\n").encode(),
        datetime(2026, 11, 30, 11, tzinfo=UTC),
    )
    members, source, _ = read_nifty500(tmp_path, day=day)
    rows = [
        {"symbol": symbol, "decision": "NO_TRADE", "safety_status": "ELIGIBLE"}
        if i < 4
        else {"symbol": symbol, "decision": "UNKNOWN", "safety_status": "UNKNOWN"}
        for i, symbol in enumerate(symbols)
    ]
    envelope = _scan(SCAN_SCHEMA)
    envelope.update(
        {
            "scan_timestamp": "2026-11-30T11:15:00.000000Z",
            "universe_type": "NIFTY_500",
            "universe_evidence": source,
            "total_stocks_scanned": 500,
            "evaluated_symbols": symbols,
            "eligible_count": 4,
            "unknown_count": 496,
            "other_stocks": rows,
        }
    )
    _reseal(envelope)
    handles = {str(i + 1) * 64: symbol for i, symbol in enumerate(symbols[:4])}

    def observation(_root, handle):
        return SimpleNamespace(
            question="CURRENT_STRUCTURE",
            status="READY",
            symbol=handles[handle],
            packet=SimpleNamespace(
                feature_slots=(
                    SimpleNamespace(source=SimpleNamespace(requested_sessions=(day,))),
                )
            ),
        )

    monkeypatch.setattr(evidence_module, "read_stock_observation_v1", observation)
    retained = _record_scan_decision_evidence_v1(
        tmp_path,
        envelope,
        [
            {**row, "observation_handle": str(i + 1) * 64 if i < 4 else None}
            for i, row in enumerate(rows)
        ],
    )
    sessions = [day - timedelta(days=119 - i) for i in range(120)]
    normal = [walkforward.DailyBar(d, 100, 102, 98, 100, 4_000_000) for d in sessions]
    normal[-1] = walkforward.DailyBar(day, 101, 103, 99, 101, 4_000_000)
    ready = walkforward.DailyBar(day, 101, 106, 100, 105, 6_000_000)

    def price_history(_root, wanted, *, provider, expected_isins):
        assert provider == "nse-bhavcopy" and wanted == set(symbols[:496])
        assert expected_isins == {key: row[0] for key, row in members.items()}
        return {
            key: [*normal[:-1], ready] if key in symbols[:4] else normal
            for key in wanted
        }

    monkeypatch.setattr(walkforward, "load_provider_daily_bars", price_history)
    captures = tmp_path / "daily-scan"
    captures.mkdir()
    scan_path = captures / f"scan-{day}.json"

    def write_scan():
        data = {
            "schema": evidence_module.ENVELOPE_SCHEMA,
            "decision_evidence_handle": retained,
            "scan": envelope,
        }
        scan_path.write_text(
            json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n"
        )

    write_scan()
    report = {
        "run_label": str(day),
        "session": str(day),
        "handle": retained,
        "members": 500,
        "candidates": 0,
        "eligible": 4,
        "ineligible": 0,
        "unknown": 496,
    }
    monkeypatch.setattr(pass_report.outcome_monitor, "update", lambda *_: None)
    pass_report._retain_strategy(
        report,
        tmp_path,
        argparse.Namespace(artifacts_dir=None, provider="nse-bhavcopy"),
        None,
    )
    evening = report["strategy"]
    assert evening["research_watch"] == symbols[:4]
    (captures / f"report-{day}.md").write_text(pass_report.render(report))
    calendar = tmp_path / "calendar-schedules" / "sha256"
    calendar.mkdir(parents=True)
    (calendar / "fixture.json").write_text(
        json.dumps(
            {
                "covered_from": str(day),
                "covered_to": str(tomorrow),
                "as_of": "2026-11-30T11:15:00Z",
                "closures": [],
                "sessions": [{"trade_date": str(day)}, {"trade_date": str(tomorrow)}],
            }
        )
    )

    def blocked_reader(*_args, **_kwargs):
        raise AssertionError("morning must reuse the retained decision")

    monkeypatch.setattr(walkforward, "load_provider_daily_bars", blocked_reader)
    morning = build_premarket_brief(
        tmp_path,
        tomorrow,
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )
    projection = morning["strategy"]
    for key in (
        "digest",
        "profile",
        "universe",
        "signals",
        "research_watch",
        "shortlist",
    ):
        assert projection[key] == evening[key]
    assert projection["ranking_coverage"]["aligned_120_session_bars"] == 496
    assert projection["phase"] == "PRIOR_CLOSE_ONLY"

    monkeypatch.setenv("SWING_SCAN_UNIVERSE", "nifty200")
    wrong_scope = build_premarket_brief(
        tmp_path,
        tomorrow,
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )
    assert wrong_scope.get("strategy", {}).get("research_watch", []) == []
    assert "digest" not in wrong_scope.get("strategy", {})
    monkeypatch.delenv("SWING_SCAN_UNIVERSE")
    envelope["eligible_count"] = 5
    write_scan()
    corrupted = build_premarket_brief(
        tmp_path,
        tomorrow,
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )
    assert corrupted["status"] == "BLOCKED"
    assert "strategy" not in corrupted
