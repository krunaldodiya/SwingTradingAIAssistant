# ruff: noqa: S101, S105, S106
from __future__ import annotations

import io
import json
import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from research_browser import evaluation_source
from research_browser import local_engine_worker as worker

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
VALID_REQUEST: dict[str, Any] = {
    "schema": evaluation_source.LOCAL_ENGINE_REQUEST_SCHEMA,
    "job_id": "12345678-1234-1234-1234-123456789abc",
    "run_revision": "local-engine-worker@v1",
    "parameters": {
        "profiles": ["BASELINE_R4"],
        "from_date": "2015-01-01",
        "to_date": "2026-12-14",
        "starting_cash_inr": 1_000_000,
        "cost_bps": 25,
    },
    "data_root": "synthetic-local-engine-data",
}


def _fixture_reports() -> list[dict[str, Any]]:
    suite = json.loads(
        (FIXTURES / "evaluation" / "backtest-performance.json").read_text(
            encoding="utf-8"
        )
    )
    return list(suite["reports"])


def test_monthly_drawdowns_exact_fixture_parity_for_all_reports() -> None:
    reports = _fixture_reports()
    assert len(reports) == 8
    checked_rows = 0
    for report in reports:
        series = report["series"]
        days = [date.fromisoformat(item) for item in series["session_dates"]]
        curve = [
            float(series["starting_capital_inr"]),
            *(float(value) for value in series["nav_inr"]),
        ]
        produced = worker._monthly_drawdowns(days, curve)
        assert produced == report["monthly_drawdowns"], report["profile"]
        checked_rows += len(produced)
    assert checked_rows == 192


def test_monthly_drawdowns_synthetic_edge_cases() -> None:
    # 2025-01-31 peak precedes 2025-02 trough and recovers in 2025-03.
    days = [
        date(2025, 1, 30),
        date(2025, 1, 31),
        date(2025, 2, 3),
        date(2025, 2, 28),
        date(2025, 3, 3),
        date(2025, 3, 31),
    ]
    curve = [
        1_000_000.0,
        1_000_000.0,
        1_100_000.0,
        1_045_000.0,
        1_034_000.0,
        1_100_000.0,
        1_120_000.0,
    ]
    rows = worker._monthly_drawdowns(days, curve)
    assert rows == [
        {
            "month": "2025-01",
            "peak_date": "2025-01-30",
            "trough_date": "2025-01-30",
            "recovery_date": "2025-01-30",
            "peak_to_trough_drawdown_pct": 0.0,
            "end_of_month_drawdown_pct": 0.0,
            "partial": True,
            "evaluated_sessions": 2,
        },
        {
            "month": "2025-02",
            "peak_date": "2025-01-31",
            "trough_date": "2025-02-28",
            "recovery_date": "2025-03-03",
            "peak_to_trough_drawdown_pct": round(
                100.0 * (1_034_000.0 / 1_100_000.0 - 1.0), 6
            ),
            "end_of_month_drawdown_pct": round(
                100.0 * (1_034_000.0 / 1_100_000.0 - 1.0), 6
            ),
            "partial": False,
            "evaluated_sessions": 2,
        },
        {
            "month": "2025-03",
            "peak_date": "2025-03-03",
            "trough_date": "2025-03-03",
            "recovery_date": "2025-03-03",
            "peak_to_trough_drawdown_pct": 0.0,
            "end_of_month_drawdown_pct": 0.0,
            "partial": True,
            "evaluated_sessions": 2,
        },
    ]

    # Initial-capital peak fallback and multi-month unrecovered drawdown.
    days2 = [
        date(2025, 1, 15),
        date(2025, 1, 31),
        date(2025, 2, 14),
        date(2025, 2, 28),
    ]
    curve2 = [1_000_000.0, 998_000.0, 990_000.0, 985_000.0, 980_000.0]
    rows2 = worker._monthly_drawdowns(days2, curve2)
    assert rows2[0]["peak_date"] == "2025-01-31"
    assert rows2[0]["trough_date"] == "2025-01-31"
    assert rows2[0]["recovery_date"] is None
    assert rows2[1]["peak_date"] == "2025-02-28"
    assert rows2[1]["trough_date"] == "2025-02-28"
    assert rows2[1]["recovery_date"] is None
    assert rows2[1]["end_of_month_drawdown_pct"] == round(
        100.0 * (980_000.0 / 1_000_000.0 - 1.0), 6
    )
    assert rows2[1]["partial"] is True


def test_monthly_drawdowns_rejects_mismatched_or_unsorted_inputs() -> None:
    with pytest.raises(ValueError):
        worker._monthly_drawdowns([date(2025, 1, 1)], [1_000_000.0])
    with pytest.raises(ValueError):
        worker._monthly_drawdowns(
            [date(2025, 1, 2), date(2025, 1, 1)],
            [1_000_000.0, 1_000_000.0, 1_000_000.0],
        )


def _revise_request(**parameter_updates: Any) -> dict[str, Any]:
    payload = json.loads(json.dumps(VALID_REQUEST))
    payload["parameters"].update(parameter_updates)
    return payload


def test_validate_request_closed_codes() -> None:
    parameters, job_id, run_revision, data_root = worker._validate_request(
        VALID_REQUEST
    )
    assert parameters == VALID_REQUEST["parameters"]
    assert job_id == VALID_REQUEST["job_id"]
    assert run_revision == "local-engine-worker@v1"
    assert data_root == "synthetic-local-engine-data"

    cases: list[tuple[dict[str, Any], str, int]] = []

    bad_schema = json.loads(json.dumps(VALID_REQUEST))
    bad_schema["schema"] = "local-engine-request@v0"
    cases.append((bad_schema, "LOCAL_ENGINE_INVALID_PARAMETERS", 2))
    extra = json.loads(json.dumps(VALID_REQUEST))
    extra["extra"] = 1
    cases.append((extra, "LOCAL_ENGINE_INVALID_PARAMETERS", 2))
    bad_job = json.loads(json.dumps(VALID_REQUEST))
    bad_job["job_id"] = ""
    cases.append((bad_job, "LOCAL_ENGINE_INVALID_PARAMETERS", 2))
    bad_rev = json.loads(json.dumps(VALID_REQUEST))
    bad_rev["run_revision"] = ""
    cases.append((bad_rev, "LOCAL_ENGINE_INVALID_PARAMETERS", 2))
    bad_profiles_type = _revise_request(profiles="BASELINE_R4")
    cases.append((bad_profiles_type, "LOCAL_ENGINE_INVALID_PARAMETERS", 2))
    cases.append((_revise_request(profiles=[]), "LOCAL_ENGINE_INVALID_PARAMETERS", 2))
    cases.append(
        (
            _revise_request(profiles=["BASELINE_R4"] * 5),
            "LOCAL_ENGINE_INVALID_PARAMETERS",
            2,
        )
    )
    cases.append(
        (_revise_request(profiles=[123]), "LOCAL_ENGINE_INVALID_PARAMETERS", 2)
    )
    cases.append(
        (
            _revise_request(profiles=["UNKNOWN_PROFILE"]),
            "LOCAL_ENGINE_UNSUPPORTED_PROFILE",
            2,
        )
    )
    cases.append(
        (
            _revise_request(profiles=["NOVOL15_CLENOW10_BREADTH42_CAP30"]),
            "LOCAL_ENGINE_UNSUPPORTED_PROFILE",
            2,
        )
    )
    cases.append(
        (
            _revise_request(profiles=["NIFTY_500"]),
            "LOCAL_ENGINE_UNSUPPORTED_PROFILE",
            2,
        )
    )
    cases.append(
        (
            _revise_request(profiles=["NOVOL25_RETAIN", "GATE_RANK_NOVOL_PLUS_RETAIN"]),
            "LOCAL_ENGINE_DUPLICATE_PROFILE",
            2,
        )
    )
    cases.append(
        (
            _revise_request(from_date="2020-01-01"),
            "LOCAL_ENGINE_UNSUPPORTED_WINDOW",
            2,
        )
    )
    cases.append(
        (
            _revise_request(to_date="2026-12-15"),
            "LOCAL_ENGINE_UNSUPPORTED_WINDOW",
            2,
        )
    )
    cases.append(
        (
            _revise_request(starting_cash_inr=2_500_000),
            "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
            2,
        )
    )
    cases.append(
        (
            _revise_request(starting_cash_inr=True),
            "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
            2,
        )
    )
    cases.append(
        (
            _revise_request(starting_cash_inr=1_000_000.0),
            "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
            2,
        )
    )
    cases.append(
        (
            _revise_request(cost_bps=30),
            "LOCAL_ENGINE_UNSUPPORTED_COST_BPS",
            2,
        )
    )
    cases.append(
        (
            _revise_request(cost_bps=True),
            "LOCAL_ENGINE_UNSUPPORTED_COST_BPS",
            2,
        )
    )
    missing_data = json.loads(json.dumps(VALID_REQUEST))
    del missing_data["data_root"]
    cases.append((missing_data, "LOCAL_ENGINE_DATA_ROOT_REQUIRED", 2))
    for bad_root in (None, "", "   ", 123, "x" * 1025):
        bad = json.loads(json.dumps(VALID_REQUEST))
        bad["data_root"] = bad_root
        cases.append((bad, "LOCAL_ENGINE_DATA_ROOT_REQUIRED", 2))

    for payload, expected_code, expected_status in cases:
        with pytest.raises(worker.WorkerRequestError) as exc_info:
            worker._validate_request(payload)
        assert exc_info.value.code == expected_code
        assert exc_info.value.exit_status == expected_status


def _run_main(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw_stdin: bytes,
) -> tuple[int, str, str]:
    monkeypatch.setattr(
        sys,
        "stdin",
        io.TextIOWrapper(io.BytesIO(raw_stdin), encoding="utf-8"),
    )
    code = worker.main()
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_main_emits_strict_error_envelope_and_isolates_prints(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for raw in (b"", b"not-json", b'{"a":1,"a":2}', b'{"a":NaN}'):
        code, stdout, stderr = _run_main(monkeypatch, capsys, raw)
        assert code == 2
        assert stdout == (
            '{"code":"LOCAL_ENGINE_INVALID_PARAMETERS",'
            '"schema":"local-engine-error@v1"}\n'
        )
        assert "Traceback" not in stderr
        assert "not-json" not in stderr

    code, stdout, stderr = _run_main(
        monkeypatch,
        capsys,
        json.dumps(_revise_request(from_date="2024-01-01")).encode(),
    )
    assert code == 2
    assert json.loads(stdout) == {
        "code": "LOCAL_ENGINE_UNSUPPORTED_WINDOW",
        "schema": "local-engine-error@v1",
    }
    assert stdout.count("\n") == 1
    assert set(json.loads(stdout)) == {"code", "schema"}
    assert "Traceback" not in stderr
    assert VALID_REQUEST["data_root"] not in stdout

    def noisy_run(payload: dict[str, Any], *, query_ms: float) -> dict[str, Any]:
        print("ENGINE DEBUG NOISE", flush=True)
        return {
            "schema": evaluation_source.LOCAL_ENGINE_JOB_SCHEMA,
            "execution_mode": "LOCAL_ENGINE",
            "job_id": payload["job_id"],
            "run_revision": payload["run_revision"],
            "reports": [],
        }

    monkeypatch.setattr(worker, "run", noisy_run)
    code, stdout, stderr = _run_main(
        monkeypatch, capsys, json.dumps(VALID_REQUEST).encode()
    )
    assert code == 0
    parsed = json.loads(stdout)
    assert parsed["schema"] == evaluation_source.LOCAL_ENGINE_JOB_SCHEMA
    assert parsed["reports"] == []
    assert "ENGINE DEBUG NOISE" not in stdout
    assert "ENGINE DEBUG NOISE" in stderr


def test_run_fails_closed_for_unusable_data_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "missing-data-root"
    payload = {**VALID_REQUEST, "data_root": str(missing)}
    with pytest.raises(worker.WorkerRequestError) as exc_info:
        worker.run(payload, query_ms=1.0)
    assert exc_info.value.code == "LOCAL_ENGINE_DATA_UNAVAILABLE"
    assert exc_info.value.exit_status == 3

    present = tmp_path / "present-data-root"
    present.mkdir()

    for failure in (
        FileNotFoundError("private location hidden"),
        ValueError("CANARY"),
        KeyError("CANARY"),
    ):

        def failing_build(data_root: Path, *, exc: Exception = failure) -> Any:
            raise exc

        monkeypatch.setattr(worker, "_build_context", failing_build)
        with pytest.raises(worker.WorkerRequestError) as exc_info:
            worker.run({**VALID_REQUEST, "data_root": str(present)}, query_ms=1.0)
        assert exc_info.value.code == "LOCAL_ENGINE_DATA_UNAVAILABLE"
        assert exc_info.value.exit_status == 3
        assert "CANARY" not in str(exc_info.value)
        assert exc_info.value.__suppress_context__ is True

    monkeypatch.setattr(
        worker,
        "_build_context",
        lambda data_root: SimpleNamespace(
            days=[date(2015, 1, 1), date(2015, 1, 2), date(2015, 1, 5)]
        ),
    )
    with pytest.raises(worker.WorkerRequestError) as exc_info:
        worker.run({**VALID_REQUEST, "data_root": str(present)}, query_ms=1.0)
    assert exc_info.value.code == "LOCAL_ENGINE_DATA_UNAVAILABLE"


def test_main_maps_unreadable_and_empty_data_root_to_sanitized_exit_3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    worker._configure_engine_path(worker._repo_root())
    import delivery_notice_supplement  # noqa: PLC0415
    import selective_corrected_comparison  # noqa: PLC0415

    monkeypatch.setenv("HOME", os.environ.get("HOME", str(tmp_path)))
    monkeypatch.setattr(
        delivery_notice_supplement, "ROOT", delivery_notice_supplement.ROOT
    )
    monkeypatch.setattr(
        selective_corrected_comparison,
        "DATA_ROOT",
        selective_corrected_comparison.DATA_ROOT,
    )
    expected_stdout = (
        '{"code":"LOCAL_ENGINE_DATA_UNAVAILABLE","schema":"local-engine-error@v1"}\n'
    )

    if os.geteuid() != 0:
        blocker = tmp_path / "blocked-parent"
        blocker.mkdir()
        unreadable_root = blocker / "local-engine"
        unreadable_root.mkdir()
        blocker.chmod(0o000)
        try:
            code, stdout, stderr = _run_main(
                monkeypatch,
                capsys,
                json.dumps(
                    {**VALID_REQUEST, "data_root": str(unreadable_root)}
                ).encode(),
            )
        finally:
            blocker.chmod(0o700)
        assert code == 3
        assert stdout == expected_stdout
        assert "Traceback" not in stderr
        assert str(unreadable_root) not in stderr

    empty_root = tmp_path / "empty-data-root"
    empty_root.mkdir()
    code, stdout, stderr = _run_main(
        monkeypatch,
        capsys,
        json.dumps({**VALID_REQUEST, "data_root": str(empty_root)}).encode(),
    )
    assert code == 3
    assert stdout == expected_stdout
    assert "Traceback" not in stderr
    assert str(empty_root) not in stderr
    assert "retained derived snapshots" not in stderr

    for exception_type in (ValueError, KeyError):

        def failing_build(
            data_root: Path, *, exc: type[Exception] = exception_type
        ) -> Any:
            raise exc("CANARY")

        monkeypatch.setattr(worker, "_build_context", failing_build)
        code, stdout, stderr = _run_main(
            monkeypatch,
            capsys,
            json.dumps({**VALID_REQUEST, "data_root": str(empty_root)}).encode(),
        )
        assert code == 3
        assert stdout == expected_stdout
        assert "CANARY" not in stdout
        assert "CANARY" not in stderr
        assert "Traceback" not in stderr


def test_engine_root_data_root_configuration_and_kernel_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_root = worker._repo_root()
    assert repo_root == Path(__file__).resolve().parents[3]

    monkeypatch.setenv("SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT", str(tmp_path))
    assert worker._repo_root() == tmp_path.resolve()
    monkeypatch.delenv("SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT")
    assert worker._repo_root() == Path(__file__).resolve().parents[3]

    worker._configure_engine_path(worker._repo_root())
    import delivery_notice_supplement  # noqa: PLC0415
    import selective_corrected_comparison  # noqa: PLC0415

    original_home = os.environ.get("HOME")
    original_notice_root = delivery_notice_supplement.ROOT
    original_comparison_root = selective_corrected_comparison.DATA_ROOT
    configured = tmp_path / "local-engine"
    configured.mkdir()
    try:
        resolved = worker._configure_engine_data_root(configured)
        assert resolved == configured.resolve()
        assert os.environ["HOME"] == str(configured.resolve().parent)
        assert configured.resolve() == delivery_notice_supplement.ROOT
        assert configured.resolve() == selective_corrected_comparison.DATA_ROOT
    finally:
        delivery_notice_supplement.ROOT = original_notice_root
        selective_corrected_comparison.DATA_ROOT = original_comparison_root
        if original_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = original_home

    assert worker.WORKER_ENGINE_VERSION == "local-engine-worker@v1"
    assert worker.PYTHON_REFERENCE_KERNEL_VERSION == "python-reference-local@v1"
    source = Path(worker.__file__).read_text(encoding="utf-8")
    assert "polars_backtest_kernel" not in source


def test_unfilled_signal_rows_matches_reference_and_uses_day_index() -> None:  # noqa: C901
    days = [
        date(2025, 1, 2),
        date(2025, 1, 3),
        date(2025, 1, 6),
    ]

    def reference(replay: Any) -> list[dict[str, Any]]:
        fills_by_key: dict[tuple[str, str, str], int] = {}
        for day, _phase, symbol, side, qty, _price, _fee, sleeve in replay.fills:
            if side == "BUY":
                key = (day.isoformat(), str(sleeve), str(symbol))
                fills_by_key[key] = fills_by_key.get(key, 0) + int(qty)
        rows: list[dict[str, Any]] = []
        for event in replay.selection_events:
            review = event.get("review")
            sleeve = str(event.get("sleeve"))
            requested = event.get("requested") or {}
            reserved = event.get("reserved") or {}
            if not isinstance(review, date) or not isinstance(requested, dict):
                continue
            next_day = None
            if review in replay.days:
                idx = replay.days.index(review)
                if idx + 1 < len(replay.days):
                    next_day = replay.days[idx + 1]
            for symbol in sorted(requested):
                requested_qty = int(requested.get(symbol, 0) or 0)
                reserved_qty = int(reserved.get(symbol, 0) or 0)
                filled_qty = (
                    fills_by_key.get((next_day.isoformat(), sleeve, str(symbol)), 0)
                    if next_day is not None
                    else 0
                )
                if requested_qty > filled_qty:
                    rows.append(
                        {
                            "symbol": str(symbol),
                            "signal_date": review.isoformat(),
                            "reason": (
                                "unreserved_or_unfilled_purchase"
                                if reserved_qty < requested_qty
                                or filled_qty < reserved_qty
                                else "unfilled_purchase"
                            ),
                        }
                    )
        rows.sort(key=lambda row: (row["signal_date"], row["symbol"]))
        for index, row in enumerate(rows, start=1):
            row["signal_id"] = f"SIG-{index:06d}"
        return [
            {
                "signal_id": row["signal_id"],
                "symbol": row["symbol"],
                "signal_date": row["signal_date"],
                "reason": row["reason"],
            }
            for row in rows
        ]

    replay = SimpleNamespace(
        days=days,
        fills=[
            (days[1], "OPEN", "AAA", "BUY", 5, 100.0, 1.0, 0),
            (days[1], "OPEN", "BBB", "SELL", 5, 100.0, 1.0, 0),
        ],
        selection_events=[
            {
                "review": days[0],
                "sleeve": 0,
                "requested": {"AAA": 10, "BBB": 5, "CCC": 1},
                "reserved": {"AAA": 5, "BBB": 5},
            },
            {
                "review": days[1],
                "sleeve": 0,
                "requested": {"AAA": 5},
                "reserved": {"AAA": 5},
            },
            {
                "review": days[2],
                "sleeve": 0,
                "requested": {"AAA": 5},
                "reserved": {"AAA": 5},
            },
            {"review": "bad-date", "sleeve": 0, "requested": {"X": 1}},
        ],
    )
    produced = worker._unfilled_signal_rows(replay)
    assert produced == reference(replay)
    assert len(produced) == 5
    source = Path(worker.__file__).read_text(encoding="utf-8")
    assert "replay.days.index" not in source


def test_unfilled_signal_rows_duplicate_days_use_first_index() -> None:
    first = date(2025, 1, 2)
    second = date(2025, 1, 3)
    duplicate = date(2025, 1, 2)
    fourth = date(2025, 1, 6)
    days = [first, second, duplicate, fourth]
    assert days.index(first) == 0
    replay = SimpleNamespace(
        days=days,
        fills=[
            (fourth, "OPEN", "AAA", "BUY", 10, 100.0, 0.0, 0),
        ],
        selection_events=[
            {
                "review": first,
                "sleeve": 0,
                "requested": {"AAA": 10},
                "reserved": {"AAA": 10},
            }
        ],
    )
    assert worker._unfilled_signal_rows(replay) == [
        {
            "signal_id": "SIG-000001",
            "symbol": "AAA",
            "signal_date": first.isoformat(),
            "reason": "unreserved_or_unfilled_purchase",
        }
    ]


def test_build_web_report_uses_canonical_series_and_monthly_drawdowns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = next(
        item for item in _fixture_reports() if item["profile"] == "BASELINE_R4"
    )
    series = report["series"]
    days = [date.fromisoformat(item) for item in series["session_dates"]]
    curve = [float(series["starting_capital_inr"]), *map(float, series["nav_inr"])]
    replay = SimpleNamespace(
        days=days,
        curve=curve,
        fills=[],
        selection_events=[],
    )
    context = SimpleNamespace(
        days=days,
        regimes=dict.fromkeys(days, ("positive", 0, 0, 0.0)),
    )
    contract = {
        "provenance": {"research_only": True},
        "series": series,
        "metrics": report["metrics"],
        "unavailable": report["unavailable"],
        "benchmark_relative": report["benchmark_relative"],
        "period_returns": report["period_returns"],
    }

    worker._configure_engine_path(worker._repo_root())
    import rotation_allocations  # noqa: PLC0415

    monkeypatch.setattr(
        rotation_allocations,
        "compact_account_metrics",
        lambda context_arg, replay_arg, *, cost_bps: {"performance_contract": contract},
    )
    monkeypatch.setattr(
        worker, "_engine_trade_rows", lambda context_arg, replay_arg: ([], [])
    )
    built = worker._build_web_report(
        context,
        replay,
        requested_profile="BASELINE_R4",
        cost_bps=25,
        run_revision="local-engine-worker@v1",
        job_id="12345678-1234-1234-1234-123456789abc",
    )
    assert built["starting_cash_inr"] == 1_000_000
    assert built["actual_sessions"] == len(days)
    assert built["monthly_drawdowns"] == report["monthly_drawdowns"]
    assert built["series"] == series
    assert built["provenance"]["effective_window"] == [
        series["session_dates"][0],
        series["session_dates"][-1],
    ]

    broken = {**contract, "series": None}
    monkeypatch.setattr(
        rotation_allocations,
        "compact_account_metrics",
        lambda context_arg, replay_arg, *, cost_bps: {"performance_contract": broken},
    )
    with pytest.raises(ValueError, match="canonical series"):
        worker._build_web_report(
            context,
            replay,
            requested_profile="BASELINE_R4",
            cost_bps=25,
            run_revision="local-engine-worker@v1",
            job_id="12345678-1234-1234-1234-123456789abc",
        )


def test_emit_error_normalizes_unknown_code() -> None:
    stream = io.StringIO()
    code = worker._emit_error(stream, "NOT_A_CLOSED_CODE", 2)
    assert code == 3
    assert json.loads(stream.getvalue()) == {
        "code": "LOCAL_ENGINE_WORKER_FAILED",
        "schema": "local-engine-error@v1",
    }
