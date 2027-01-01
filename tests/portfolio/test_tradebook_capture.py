from __future__ import annotations

import copy
import json
import stat
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import smartapi_section_document

from swing_trading_ai_assistant.portfolio import statement_common as common
from swing_trading_ai_assistant.portfolio import tradebook_capture as capture
from swing_trading_ai_assistant.portfolio.errors import PortfolioError
from swing_trading_ai_assistant.portfolio.records import TradeRecord, TradesSnapshot

SESSION = date(2026, 12, 18)


def _row(**overrides: Any) -> TradeRecord:
    values: dict[str, Any] = {
        "trade_id": "TRD1",
        "order_id": "ORD1",
        "symbol": "SYNTH1",
        "exchange": "NSE",
        "symbol_token": "1001",
        "side": "BUY",
        "product_type": "DELIVERY",
        "quantity": Decimal("10"),
        "price": Decimal("100.00"),
        "trade_value": Decimal("1000.00"),
        "reported_at": "2026-12-18T10:15:00+05:30",
    }
    values.update(overrides)
    return TradeRecord(**values)


def _snapshot(*rows: TradeRecord) -> TradesSnapshot:
    return TradesSnapshot(
        rows=tuple(rows) if rows else (_row(),),
        limitations=("POINT_IN_TIME_SNAPSHOT",),
        retrieved_at="2026-12-18T10:30:00+00:00",
    )


class _FakeClient:
    def __init__(self, snapshot: TradesSnapshot | Exception) -> None:
        self._snapshot = snapshot
        self.calls: list[str] = []

    def trades(self) -> TradesSnapshot:
        self.calls.append("trades")
        if isinstance(self._snapshot, Exception):
            raise self._snapshot
        return self._snapshot

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"forbidden attribute access: {name}")


def _ist_clock(
    year: int, month: int, day: int, hour: int, minute: int, second: int = 0
) -> Any:
    return lambda: datetime(
        year, month, day, hour, minute, second, tzinfo=capture.IST_TZ
    )


def test_build_capture_receipt_fields_and_classifications() -> None:
    equity = _row()
    external = _row(
        trade_id="TRD2",
        order_id="ORD2",
        symbol="SYNTHFUT",
        exchange="NFO",
        product_type="FUTURES",
        side="SELL",
        quantity=Decimal("2"),
        price=Decimal("250.00"),
        trade_value=Decimal("500.00"),
    )
    receipt = capture.build_tradebook_capture_receipt(
        snapshot=_snapshot(equity, external),
        expected_session=SESSION,
        account_label="SYNTH_ACC",
    )
    assert receipt["schema"] == capture.TRADEBOOK_CAPTURE_SCHEMA
    assert receipt["expected_session"] == "2026-12-18"
    assert receipt["window"] == capture.AFTER_CLOSE_WINDOW
    assert receipt["account_label"] == "SYNTH_ACC"
    assert receipt["row_count"] == 2
    assert receipt["external_row_count"] == 1
    assert receipt["requires_human_confirmation"] is True
    assert receipt["ledger_mutated"] is False
    assert receipt["auto_ledger_write_supported"] is False
    assert receipt["equity_allocation_assigned"] is False
    assert receipt["broker_read_only"] is True
    assert "captured_at_ist" not in receipt
    rows = receipt["rows"]
    assert rows[0] == {
        "trade_id": "TRD1",
        "order_id": "ORD1",
        "symbol": "SYNTH1",
        "exchange": "NSE",
        "symbol_token": "1001",
        "side": "BUY",
        "product_type": "DELIVERY",
        "quantity": 10.0,
        "price": 100.0,
        "trade_value": 1000.0,
        "reported_at": "2026-12-18T10:15:00+05:30",
    }
    classifications = receipt["row_classifications"]
    assert classifications[0]["classification"] == "EQUITY_CASH_DELIVERY"
    assert classifications[0]["attribution"] == "UNATTRIBUTED_EQUITY"
    assert classifications[0]["allocation"] is None
    assert classifications[0]["ownership_confirmation_required"] is False
    assert classifications[0]["managed_by"] is None
    assert classifications[0]["trade_id"] == "TRD1"
    assert classifications[1]["classification"] == "EXTERNAL"
    assert classifications[1]["attribution"] is None
    assert classifications[1]["allocation"] is None
    assert classifications[1]["managed_by"] == "EXTERNAL"
    assert classifications[1]["ownership_confirmation_required"] is False
    assert receipt["semantic_sha256"] == common.canonical_sha256(
        {
            "expected_session": "2026-12-18",
            "rows": rows,
            "row_classifications": classifications,
        }
    )
    again = capture.build_tradebook_capture_receipt(
        snapshot=_snapshot(equity, external),
        expected_session=SESSION,
        account_label="SYNTH_ACC",
    )
    assert again == receipt
    assert common.canonical_json(again) == common.canonical_json(receipt)


def test_build_receipt_session_binding_and_validation_fail_closed() -> None:
    bad_rows = [
        _row(reported_at=None),
        _row(reported_at="13:27:53"),
        _row(reported_at="2026-12-18T10:15:00"),
        _row(reported_at="2026-12-17T10:15:00+05:30"),
        _row(reported_at="2026-12-18T20:00:00Z"),
        _row(reported_at="bad"),
    ]
    for row in bad_rows:
        with pytest.raises(PortfolioError) as exc:
            capture.build_tradebook_capture_receipt(
                snapshot=_snapshot(row), expected_session=SESSION
            )
        assert exc.value.code == "MALFORMED_RESPONSE"
        assert exc.value.message == "captured trade book does not bind expected session"
    with pytest.raises(PortfolioError) as exc:
        capture.build_tradebook_capture_receipt(
            snapshot=_snapshot(), expected_session=date(2026, 12, 19)
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    assert exc.value.message == "expected session must be a weekday"
    with pytest.raises(PortfolioError) as exc:
        capture.build_tradebook_capture_receipt(
            snapshot=_snapshot(), expected_session=SESSION, account_label="bad label"
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    with pytest.raises(PortfolioError) as exc:
        capture.build_tradebook_capture_receipt(
            snapshot="not-a-snapshot",  # type: ignore[arg-type]
            expected_session=SESSION,
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
    bad_snapshot = TradesSnapshot(
        rows=("not-a-trade",),  # type: ignore[assignment]
        limitations=(),
        retrieved_at="x",
    )
    with pytest.raises(PortfolioError) as exc:
        capture.build_tradebook_capture_receipt(
            snapshot=bad_snapshot, expected_session=SESSION
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
    empty = capture.build_tradebook_capture_receipt(
        snapshot=TradesSnapshot(rows=(), limitations=(), retrieved_at="x"),
        expected_session=SESSION,
    )
    assert empty["row_count"] == 0
    assert empty["external_row_count"] == 0


def test_capture_window_guards_and_weekends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    client = _FakeClient(_snapshot())
    invalid_times = [
        _ist_clock(2026, 12, 18, 15, 29, 59),
        _ist_clock(2026, 12, 18, 23, 59, 59),
        _ist_clock(2026, 12, 19, 0, 0, 0),
        _ist_clock(2026, 12, 17, 16, 0, 0),
    ]
    for clock in invalid_times:
        with pytest.raises(PortfolioError) as exc:
            capture.capture_after_close_tradebook(
                client=client,
                storage_root=tmp_path,
                expected_session=SESSION,
                clock=clock,
            )
        assert exc.value.code == "INVALID_ARGUMENT"
        assert exc.value.message == "capture is outside the after-close session window"
    assert client.calls == []
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=date(2026, 12, 19),
            clock=_ist_clock(2026, 12, 19, 16, 0),
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    assert exc.value.message == "expected session must be a weekday"
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=lambda: datetime(2026, 12, 18, 16, 0),
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    assert exc.value.message == "clock must return a timezone-aware datetime"
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=lambda: "2027-01-01",  # type: ignore[arg-type,return-value]
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    assert exc.value.message == "clock must return a timezone-aware datetime"
    assert not list(tmp_path.rglob("tradebook-close-*.json"))
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=_ist_clock(2026, 12, 18, 16, 0),
            account_label="bad label",
        )
    assert exc.value.code == "INVALID_ARGUMENT"
    assert client.calls == []
    for _label, hour, minute, second in (
        ("start", 15, 30, 0),
        ("late", 23, 59, 58),
    ):
        receipt = capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=_ist_clock(2026, 12, 18, hour, minute, second),
        )
        assert receipt["expected_session"] == "2026-12-18"
    assert client.calls == ["trades", "trades"]


def test_capture_writes_0600_private_idempotent_and_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    client = _FakeClient(_snapshot())
    clock = _ist_clock(2026, 12, 18, 16, 0)
    receipt = capture.capture_after_close_tradebook(
        client=client,
        storage_root=tmp_path,
        expected_session=SESSION,
        clock=clock,
        account_label="SYNTH_ACC",
    )
    capture_dir = tmp_path / "tradebook-close-captures"
    assert stat.S_IMODE(capture_dir.stat().st_mode) == 0o700
    filename = f"tradebook-close-2026-12-18-{receipt['semantic_sha256'][:16]}.json"
    target = capture_dir / filename
    assert target.exists()
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert target.read_text(encoding="utf-8") == common.canonical_json(receipt)
    assert client.calls == ["trades"]

    real_atomic_write = common.atomic_write
    calls = {"count": 0}

    def counting_atomic_write(*args: Any, **kwargs: Any) -> Path:
        calls["count"] += 1
        return real_atomic_write(*args, **kwargs)

    monkeypatch.setattr(common, "atomic_write", counting_atomic_write)
    repeat = capture.capture_after_close_tradebook(
        client=_FakeClient(_snapshot()),
        storage_root=tmp_path,
        expected_session=SESSION,
        clock=clock,
        account_label="SYNTH_ACC",
    )
    assert repeat == receipt
    assert calls["count"] == 0
    monkeypatch.setattr(common, "atomic_write", real_atomic_write)

    original = target.read_bytes()
    target.write_text('{"different": true}\n', encoding="utf-8")
    target.chmod(0o600)
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
            account_label="SYNTH_ACC",
        )
    assert exc.value.code == "IO_ERROR"
    assert exc.value.message == "conflicting capture receipt"
    assert target.read_bytes() != original
    target.chmod(0o644)
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
            account_label="SYNTH_ACC",
        )
    assert exc.value.code == "REGISTRY_PERMISSIONS"


def test_capture_failures_write_no_file_and_client_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    clock = _ist_clock(2026, 12, 18, 16, 0)
    bad_client = _FakeClient(_snapshot(_row(reported_at=None)))
    with pytest.raises(PortfolioError) as exc:
        capture.capture_after_close_tradebook(
            client=bad_client,
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
    assert not list(tmp_path.rglob("tradebook-close-*.json"))

    provider = capture.capture_after_close_tradebook
    with pytest.raises(PortfolioError) as exc:
        provider(
            client=_FakeClient(PortfolioError("PROVIDER_UNAVAILABLE", "down")),
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
        )
    assert exc.value.code == "PROVIDER_UNAVAILABLE"

    with pytest.raises(PortfolioError) as exc:
        provider(
            client=_FakeClient(RuntimeError("boom")),
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
        )
    assert exc.value.code == "PROVIDER_UNAVAILABLE"
    assert exc.value.message == "trade book is unavailable"

    with pytest.raises(PortfolioError) as exc:
        provider(
            client=_FakeClient(_snapshot()),
            storage_root=tmp_path / "missing",
            expected_session=SESSION,
            clock=clock,
        )
    assert exc.value.code == "IO_ERROR"
    with pytest.raises(PortfolioError) as exc:
        provider(
            client=_FakeClient("bad-snapshot"),  # type: ignore[arg-type]
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
    monkeypatch.setattr(capture, "validate_storage_root", lambda value: tmp_path)
    with pytest.raises(PortfolioError):
        provider(
            client=_FakeClient("bad-snapshot"),  # type: ignore[arg-type]
            storage_root=tmp_path,
            expected_session=SESSION,
            clock=clock,
        )


def test_offline_records_document_and_module_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = smartapi_section_document()
    receipt = capture.build_receipt_from_records_document(doc, expected_session=SESSION)
    assert receipt["row_count"] == 1
    assert receipt["rows"][0]["symbol"] == "SYNTH1"
    for shape in (
        {"rows": doc["records"]},
        {"tradebook_snapshot": {"records": doc["records"]}},
        {"section_body": {"rows": doc["records"]}},
    ):
        assert (
            capture.build_receipt_from_records_document(
                shape, expected_session=SESSION
            )["semantic_sha256"]
            == receipt["semantic_sha256"]
        )
    missing_trade_value = copy.deepcopy(doc["records"][0])
    missing_trade_value.pop("trade_value")
    computed = capture.build_receipt_from_records_document(
        {"rows": [missing_trade_value]}, expected_session=SESSION
    )
    assert computed["row_count"] == 1
    for bad_doc in (
        {},
        {"rows": "bad"},
        {"rows": ["bad"]},
        {
            "rows": [
                {
                    key: value
                    for key, value in doc["records"][0].items()
                    if key != "symbol"
                }
            ]
        },
    ):
        with pytest.raises(PortfolioError) as exc:
            capture.build_receipt_from_records_document(
                bad_doc, expected_session=SESSION
            )
        assert exc.value.code == "MALFORMED_RESPONSE"
    bad_field_doc = copy.deepcopy(doc)
    bad_field_doc["records"][0]["quantity"] = "ten"
    with pytest.raises(PortfolioError) as exc:
        capture.build_receipt_from_records_document(
            bad_field_doc, expected_session=SESSION
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
    bad_float = copy.deepcopy(doc)
    bad_float["records"][0]["price"] = float("nan")
    with pytest.raises(PortfolioError) as exc:
        capture.build_receipt_from_records_document(bad_float, expected_session=SESSION)
    assert exc.value.code == "MALFORMED_RESPONSE"

    source = tmp_path / "records.json"
    source.write_text(json.dumps(doc), encoding="utf-8")
    assert (
        capture.main(
            ["--expected-session", "2026-12-18", "--from-records-json", str(source)]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert json.loads(output) == receipt
    assert (
        capture.main(["--expected-session", "bad", "--from-records-json", str(source)])
        == 2
    )
    err = capsys.readouterr().err
    assert json.loads(err)["code"] == "INVALID_ARGUMENT"
    assert str(tmp_path) not in err
    assert (
        capture.main(
            [
                "--expected-session",
                "2026-12-18",
                "--from-records-json",
                str(tmp_path / "missing.json"),
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().err)["code"] == "IO_ERROR"
    with pytest.raises(PortfolioError) as exc:
        capture.parse_expected_session("bad")
    assert exc.value.code == "INVALID_ARGUMENT"
    assert capture.parse_expected_session("2026-12-18") == SESSION
