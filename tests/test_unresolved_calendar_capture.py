"""Synthetic regressions for unresolved NSE calendar corroboration (#680)."""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

import swing_trading_ai_assistant.market_data.stock_eligibility_v3 as eligibility
from swing_trading_ai_assistant.market_data import current_evidence_acquisition as cea
from swing_trading_ai_assistant.market_data.bharatstock import (
    BharatStockDailyPrice,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from swing_trading_ai_assistant.market_data.http import (
    HttpResponse,
    HttpResponseHeaders,
)
from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ScheduleEvidenceStore,
    ScheduleOutcome,
    canonical_schedule_bytes,
    parse_canonical_schedule_bytes,
)
from swing_trading_ai_assistant.market_data.storage_root_lease import StorageRootLease

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / "scripts" / "research_default_freshness.py"
_SOURCE = "nse-upstox-composed-calendar"
_RELEASE = "composed-calendar@v1=" + "a" * 64
_SEGMENTS = (
    "CBM",
    "CD",
    "CM",
    "CMOT",
    "COM",
    "EGR",
    "FO",
    "IRD",
    "MF",
    "NDM",
    "NTRP",
    "SLBS",
)
_SPECIAL_DAY = date(2027, 1, 1)
_SPECIAL_OPEN_IST = time(10, 0)
_SPECIAL_CLOSE_IST = time(14, 0)


def _load_freshness() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "research_default_freshness_calendar_test", HELPER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


freshness = _load_freshness()


@pytest.fixture(autouse=True)
def _fresh_compose_cache() -> Any:
    eligibility._compose_expected_sessions.cache_clear()  # pyright: ignore[reportPrivateUsage]
    yield
    eligibility._compose_expected_sessions.cache_clear()  # pyright: ignore[reportPrivateUsage]


def _official_zip(session: date) -> bytes:
    lines = [
        "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,"
        "OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol,"
        "TtlTrfVal,TtlNbOfTxsExctd",
        f"{session},{session},CM,NSE,STK,1,INE002A01018,RELIANCE,EQ,"
        "100,101,99,100.5,100.5,100,1000,1000000,10",
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            f"BhavCopy_NSE_CM_0_0_0_{session:%Y%m%d}_F_0000.csv",
            "\n".join(lines) + "\n",
        )
    return buffer.getvalue()


def _raw_session(root: Path, session: date, *, body: bytes | None = None) -> str:
    directory = (
        root
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    payload = _official_zip(session) if body is None else body
    sha = hashlib.sha256(payload).hexdigest()
    (directory / f"{sha}.zip").write_bytes(payload)
    (directory / f"{sha}.json").write_text(
        json.dumps(
            {
                "schema": "nse-bhavcopy-raw@v1",
                "session": session.isoformat(),
                "format": "udiff",
                "sha256": sha,
            }
        ),
        encoding="utf-8",
    )
    return sha


def _window_payload(
    covered_from: str,
    covered_to: str,
    closure_reasons: dict[str, str] | None = None,
    *,
    as_of: str = "2027-01-01T12:00:00Z",
) -> dict[str, object]:
    reasons = closure_reasons or {}
    start = date.fromisoformat(covered_from)
    end = date.fromisoformat(covered_to)
    sessions: list[dict[str, str]] = []
    closures: list[dict[str, str]] = []
    ordinal = start.toordinal()
    while ordinal <= end.toordinal():
        day = date.fromordinal(ordinal)
        label = day.isoformat()
        if label in reasons:
            closures.append({"trade_date": label, "reason": reasons[label]})
        elif day.weekday() < 5:
            sessions.append({"trade_date": label})
        else:
            closures.append(
                {"trade_date": label, "reason": f"COMPOSED_WEEKEND_POLICY:{day}"}
            )
        ordinal += 1
    return {
        "as_of": as_of,
        "covered_from": covered_from,
        "covered_to": covered_to,
        "closures": closures,
        "sessions": sessions,
        "schema_version": 3,
        "source": _SOURCE,
        "source_release": _RELEASE,
        "timezone": "Asia/Kolkata",
    }


def _closed_window_except(
    covered_from: str,
    covered_to: str,
    session_day: date,
    *,
    session_reason: str = "UNRESOLVED_SPECIAL_SESSION",
    as_of: str = "2027-01-01T12:00:00Z",
) -> dict[str, object]:
    start = date.fromisoformat(covered_from)
    end = date.fromisoformat(covered_to)
    closures = []
    ordinal = start.toordinal()
    while ordinal <= end.toordinal():
        day = date.fromordinal(ordinal)
        closures.append(
            {
                "trade_date": day.isoformat(),
                "reason": (
                    session_reason
                    if day == session_day
                    else "NSE_CM_HOLIDAY:Fixture closure"
                ),
            }
        )
        ordinal += 1
    return {
        "as_of": as_of,
        "covered_from": covered_from,
        "covered_to": covered_to,
        "closures": closures,
        "sessions": [],
        "schema_version": 3,
        "source": _SOURCE,
        "source_release": _RELEASE,
        "timezone": "Asia/Kolkata",
    }


def _write_schedule(root: Path, payload: dict[str, object]) -> Path:
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    root.chmod(0o700)
    (root / "calendar-schedules").chmod(0o700)
    directory.chmod(0o700)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = directory / f"{digest}.json"
    path.write_bytes(raw)
    path.chmod(0o644)
    return path


def _unresolved_of(sessions: object) -> frozenset[date]:
    return getattr(sessions, "unresolved", frozenset())


def _plain_5(records: tuple[Any, ...]) -> tuple[Any, ...]:
    return tuple(
        (
            item[0],
            item[1],
            item[2],
            item[3],
            frozenset(item[4]),
            _unresolved_of(item[4]),
        )
        for item in records
    )


def _calendar_status_cli(
    root: Path, day: str, *, python_bin: str, with_pythonpath: bool = True
) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(root.parent),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if with_pythonpath:
        env["PYTHONPATH"] = str(REPO / "src")
    return subprocess.run(  # noqa: S603 - trusted repository script
        [
            python_bin,
            str(HELPER),
            "calendar-status",
            "--storage-root",
            str(root),
            "--date",
            day,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_loaders_five_tuple_and_unresolved_attribute_parity(tmp_path: Path) -> None:
    cases = [
        (
            _window_payload(
                "2026-12-31", "2027-01-04", {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"}
            ),
            True,
        ),
        (
            _window_payload(
                "2026-12-31", "2027-01-04", {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"}
            ),
            False,
        ),
        # Readers corroborate ONLY exact UNRESOLVED_SPECIAL_SESSION, not provider closure.
        (
            _window_payload(
                "2027-01-04",
                "2027-01-06",
                {"2027-01-05": "UNRESOLVED_PROVIDER_CLOSURE"},
            ),
            True,
        ),
        (
            _window_payload(
                "2027-01-04", "2027-01-06", {"2027-01-05": "UNRESOLVED_MISSING_TIMING"}
            ),
            True,
        ),
        (
            _window_payload(
                "2027-01-04",
                "2027-01-06",
                {"2027-01-05": "UNRESOLVED_REGULAR_OPEN_AGAINST_CLOSURE:Holiday"},
            ),
            True,
        ),
    ]
    for index, (payload, publish_bhavcopy) in enumerate(cases):
        root = tmp_path / f"case-{index}"
        if publish_bhavcopy:
            for closure in payload["closures"]:  # type: ignore[union-attr]
                if closure["reason"] in (  # type: ignore[index]
                    "UNRESOLVED_SPECIAL_SESSION",
                    "UNRESOLVED_PROVIDER_CLOSURE",
                ):
                    _raw_session(root, date.fromisoformat(closure["trade_date"]))  # type: ignore[arg-type]
        _write_schedule(root, payload)
        from_repo = eligibility._retained_schedules(root)  # pyright: ignore[reportPrivateUsage]
        from_script = freshness._load_schedules(root)
        assert len(from_repo) == 1
        assert len(from_repo[0]) == 5
        assert tuple(from_script) == tuple(from_repo)
        assert _plain_5(tuple(from_script)) == _plain_5(tuple(from_repo))
        unpacked_as_of, _d, _cf, _ct, unpacked_sessions = from_script[0]
        assert unpacked_as_of == from_repo[0][0]
        assert isinstance(unpacked_sessions, frozenset)


def test_loaders_parity_on_malformed_partitions(tmp_path: Path) -> None:
    good = _window_payload("2027-01-04", "2027-01-06", {})
    overlap = {
        **good,
        "closures": [
            *good["closures"],  # type: ignore[misc]
            {"trade_date": "2027-01-04", "reason": "UNRESOLVED_SPECIAL_SESSION"},
        ],
    }
    omitted = {
        **good,
        "sessions": [
            s
            for s in good["sessions"]  # type: ignore[union-attr]
            if s["trade_date"] != "2027-01-05"
        ],
    }
    bad_reason = _window_payload("2027-01-04", "2027-01-06", {"2027-01-05": ""})
    for index, payload in enumerate((overlap, omitted, bad_reason)):
        root = tmp_path / f"case-{index}"
        _write_schedule(root, payload)
        assert tuple(freshness._load_schedules(root)) == tuple(
            eligibility._retained_schedules(root)  # pyright: ignore[reportPrivateUsage]
        )
        assert freshness._load_schedules(root) == ()


def test_calendar_day_status_and_resolve_on_corroborated_jan1(
    tmp_path: Path,
) -> None:
    _raw_session(tmp_path, _SPECIAL_DAY)
    _write_schedule(
        tmp_path,
        _window_payload(
            "2026-12-28",
            "2027-01-06",
            {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
            as_of="2027-01-01T11:00:00Z",
        ),
    )
    schedules = freshness._load_schedules(tmp_path)
    cutoff = date(2027, 1, 4)
    for day, expected_state in (
        (date(2026, 12, 31), "TRADING"),
        (date(2027, 1, 1), "TRADING"),
        (date(2027, 1, 2), "CLOSED"),
        (date(2027, 1, 4), "TRADING"),
    ):
        assert freshness._calendar_day_status(schedules, day, cutoff) == expected_state

    assert freshness._resolve_expected_session(schedules, date(2027, 1, 4)) == (
        date(2027, 1, 1),
        "RETAINED_NSE_CALENDAR",
        "TRADING",
    )
    assert freshness._age_sessions(schedules, date(2026, 12, 31), date(2027, 1, 1)) == (
        1,
        "RETAINED_NSE_CALENDAR",
    )

    for python_bin, with_pp in (
        (sys.executable, False),
        ("python3", True),
        ("python3", False),
    ):
        for label, expected_out in (
            ("2027-01-01", "TRADING"),
            ("2027-01-02", "CLOSED"),
            ("2027-01-04", "TRADING"),
        ):
            proc = _calendar_status_cli(
                tmp_path, label, python_bin=python_bin, with_pythonpath=with_pp
            )
            assert proc.returncode == 0, proc.stderr
            assert proc.stdout.strip() == expected_out, (
                python_bin,
                with_pp,
                proc.stdout,
            )


def test_uncorroborated_unresolved_is_unknown_and_adjacent_days_unaffected(
    tmp_path: Path,
) -> None:
    _write_schedule(
        tmp_path,
        _window_payload(
            "2026-12-28",
            "2027-01-06",
            {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
            as_of="2027-01-01T11:00:00Z",
        ),
    )
    schedules = freshness._load_schedules(tmp_path)
    cutoff = date(2027, 1, 4)
    assert (
        freshness._calendar_day_status(schedules, date(2027, 1, 1), cutoff) == "UNKNOWN"
    )
    proc = _calendar_status_cli(
        tmp_path, "2027-01-01", python_bin="python3", with_pythonpath=False
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "UNKNOWN"
    assert (
        freshness._calendar_day_status(schedules, date(2027, 1, 2), cutoff) == "CLOSED"
    )
    assert (
        freshness._calendar_day_status(schedules, date(2027, 1, 4), cutoff) == "TRADING"
    )


def test_calendar_status_same_as_of_unknown_conflict(tmp_path: Path) -> None:
    unresolved_payload = _window_payload(
        "2027-01-04",
        "2027-01-05",
        {"2027-01-05": "UNRESOLVED_MISSING_TIMING"},
        as_of="2027-01-05T00:00:00Z",
    )
    closed_payload = _window_payload(
        "2027-01-04",
        "2027-01-05",
        {"2027-01-05": "NSE_CM_HOLIDAY:Closed"},
        as_of="2027-01-05T00:00:00Z",
    )
    root = tmp_path / "conflict"
    _write_schedule(root, unresolved_payload)
    _write_schedule(root, closed_payload)
    schedules = freshness._load_schedules(root)
    assert len(schedules) == 2
    assert (
        freshness._calendar_day_status(schedules, date(2027, 1, 5), date(2027, 1, 5))
        == "CONFLICT"
    )


def test_validate_recent_nse_history_and_scan_series_consistency(
    tmp_path: Path,
) -> None:
    from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (  # noqa: PLC0415
        _drop_inexact_nse_series,
    )

    end = _SPECIAL_DAY
    recent_start = end - timedelta(days=38)
    root = tmp_path / "corr"
    _raw_session(root, end)
    _write_schedule(
        root, _closed_window_except(recent_start.isoformat(), end.isoformat(), end)
    )
    instrument = BharatStockInstrument("INE002A01018", "NSE", "RELIANCE")
    history = BharatStockHistory(
        instrument,
        (
            BharatStockDailyPrice(
                end,
                Decimal("100"),
                Decimal("101"),
                Decimal("99"),
                Decimal("100.5"),
                1000,
                None,
                None,
            ),
        ),
        datetime(2027, 1, 1, 12, tzinfo=UTC),
        ("a" * 64, "b" * 64),
        2,
    )
    eligibility._validate_recent_nse_history(root, history, end)  # pyright: ignore[reportPrivateUsage]
    bars: dict[str, dict[date, dict[str, Any]]] = {
        "RELIANCE": {end: {"close": Decimal("100.5")}}
    }
    _drop_inexact_nse_series(root, bars)
    assert bars["RELIANCE"] == {end: {"close": Decimal("100.5")}}

    unc_root = tmp_path / "unc"
    _write_schedule(
        unc_root,
        _closed_window_except(
            recent_start.isoformat(),
            end.isoformat(),
            end,
            session_reason="UNRESOLVED_MISSING_TIMING",
        ),
    )
    with pytest.raises(BharatStockError) as error:
        eligibility._validate_recent_nse_history(unc_root, history, end)  # pyright: ignore[reportPrivateUsage]
    assert error.value.category == "HISTORY_INCOMPLETE"
    bars_unc: dict[str, dict[date, dict[str, Any]]] = {"RELIANCE": {end: {}}}
    _drop_inexact_nse_series(unc_root, bars_unc)
    assert bars_unc["RELIANCE"] == {}


def test_frozen_portfolio_helper_consumes_five_tuple_session_dates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(REPO / "research" / "rotation_challenger"))
    paper = importlib.import_module("portfolio_research")
    _raw_session(tmp_path, _SPECIAL_DAY)
    _write_schedule(
        tmp_path,
        _window_payload(
            "2026-12-31", "2027-01-04", {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"}
        ),
    )
    records = paper.verified_paper_schedules(tmp_path)
    assert len(records) == 1
    assert len(records[0]) == 5
    stamp, digest, start, end, sessions = records[0]
    assert stamp.tzinfo is not None and len(digest) == 64 and start <= end
    assert paper.paper_calendar_status(records, _SPECIAL_DAY) == "TRADING"
    assert paper.paper_calendar_status(records, date(2027, 1, 2)) == "CLOSED"
    # Unresolved attribute does not change frozenset equality semantics.
    assert records[0][4] == frozenset(sessions)


# --- Composition-level corroboration fixtures and tests ---


def _epoch_ms(day: date, value: time) -> int:
    local = datetime.combine(day, value, ZoneInfo("Asia/Kolkata"))
    return int(local.timestamp()) * 1000


def _nse_master_body(rows: list[dict[str, object]]) -> bytes:
    payload: dict[str, list[object]] = {seg: [] for seg in _SEGMENTS}
    payload["CM"] = rows
    return json.dumps(payload, separators=(",", ":")).encode()


def _closure_row(day: date) -> dict[str, object]:
    return {
        "tradingDate": day.strftime("%d-%b-%Y"),
        "weekDay": day.strftime("%A"),
        "description": "Official holiday",
        "morning_session": None,
        "evening_session": None,
    }


def _special_bodies(
    coverage_from: date,
    coverage_to: date,
    *,
    special_open: time = _SPECIAL_OPEN_IST,
    special_close: time = _SPECIAL_CLOSE_IST,
    official_closed_day: date | None = None,
) -> dict[str, tuple[bytes, str]]:
    rows = [
        {
            "date": _SPECIAL_DAY.isoformat(),
            "description": "Special trading session",
            "holiday_type": "SPECIAL_TIMING",
            "closed_exchanges": [],
            "open_exchanges": [
                {
                    "exchange": "NSE",
                    "start_time": _epoch_ms(_SPECIAL_DAY, special_open),
                    "end_time": _epoch_ms(_SPECIAL_DAY, special_close),
                }
            ],
        }
    ]
    bodies: dict[str, tuple[bytes, str]] = {
        cea.UPSTOX_HOLIDAYS_URL: (
            json.dumps(
                {"status": "success", "data": rows}, separators=(",", ":")
            ).encode(),
            "application/json",
        )
    }
    for year in range(coverage_from.year, coverage_to.year + 1):
        if year == 2027:
            closed_rows = [
                _closure_row(official_closed_day)
                if official_closed_day is not None and official_closed_day.year == 2027
                else _closure_row(date(2027, 1, 26))
            ]
            if (
                official_closed_day is not None
                and official_closed_day.year == 2027
                and official_closed_day != date(2027, 1, 26)
            ):
                closed_rows.append(_closure_row(date(2027, 1, 26)))
        else:
            closed_rows = [_closure_row(date(year, 8, 15))]
        bodies[cea.nse_holiday_master_url_v1(year)] = (
            _nse_master_body(closed_rows),
            "application/json",
        )
    cursor = coverage_from
    while cursor < date(coverage_to.year, 1, 1):
        timing_rows = []
        if cursor.weekday() < 5:
            timing_rows.append(
                {
                    "exchange": "NSE",
                    "start_time": _epoch_ms(cursor, time(9, 15)),
                    "end_time": _epoch_ms(cursor, time(15, 30)),
                }
            )
        bodies[cea.upstox_market_timings_url_v1(cursor)] = (
            json.dumps(
                {"status": "success", "data": timing_rows}, separators=(",", ":")
            ).encode(),
            "application/json",
        )
        cursor += timedelta(days=1)
    return bodies


class _SpecialTransport:
    def __init__(self, bodies: dict[str, tuple[bytes, str]]) -> None:
        self._bodies = bodies
        self.urls: list[str] = []

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        del headers
        self.urls.append(url)
        body, content_type = self._bodies[url]
        return HttpResponse(
            200,
            body,
            HttpResponseHeaders.from_items(
                (
                    ("Content-Type", content_type),
                    ("Content-Encoding", "identity"),
                    ("Date", "Fri, 01 Jan 2027 10:59:00 GMT"),
                )
            ),
            request_url=url,
            response_url=url,
        )


def _acquire_special(
    *,
    storage_root: Path | None,
    special_open: time = _SPECIAL_OPEN_IST,
    special_close: time = _SPECIAL_CLOSE_IST,
    official_closed_day: date | None = None,
    coverage_from: date = date(2026, 12, 28),
    as_of: datetime = datetime(2027, 1, 1, 11, 0, tzinfo=UTC),
) -> Any:
    coverage_to = as_of.astimezone(ZoneInfo("Asia/Kolkata")).date()
    return cea.acquire_current_calendar_evidence_v1(
        transport=_SpecialTransport(
            _special_bodies(
                coverage_from,
                coverage_to,
                special_open=special_open,
                special_close=special_close,
                official_closed_day=official_closed_day,
            )
        ),
        clock=lambda: as_of,
        coverage_from=coverage_from,
        as_of=as_of,
        storage_root=storage_root,
    )


def _canon(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def test_composition_corroborates_special_session_into_real_schedule_sessions(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    bsha = _raw_session(root, _SPECIAL_DAY)

    bundle = _acquire_special(storage_root=root)
    schedule = bundle.schedule

    matched = [s for s in schedule.sessions if s.trade_date == _SPECIAL_DAY]
    assert len(matched) == 1
    special = matched[0]
    assert special.kind == "SPECIAL"
    assert special.open_at == datetime(2027, 1, 1, 4, 30, tzinfo=UTC)  # 10:00 IST
    assert special.close_at == datetime(2027, 1, 1, 8, 30, tzinfo=UTC)  # 14:00 IST
    assert all(c.trade_date != _SPECIAL_DAY for c in schedule.closures)
    manifest = json.loads(bundle.source_manifest_bytes)
    assert manifest["official_bhavcopy_corroboration"] == {
        "policy": "OFFICIAL_NSE_BHAVCOPY_PUBLICATION@v1",
        "sessions": [
            {
                "trade_date": "2027-01-01",
                "open_at": "2027-01-01T04:30:00+00:00",
                "close_at": "2027-01-01T08:30:00+00:00",
                "bhavcopy_sha256": bsha,
            }
        ],
    }
    assert cea.validate_current_calendar_evidence_bundle_v1(bundle) is True
    replayed = cea.parse_current_calendar_evidence_v1(bundle.canonical_json_bytes())
    assert replayed.schedule == schedule
    assert replayed.source_manifest_bytes == bundle.source_manifest_bytes
    assert cea.validate_current_calendar_evidence_bundle_v1(replayed) is True

    after_close = datetime(2027, 1, 1, 11, 30, tzinfo=UTC)
    official_completed = tuple(
        s.trade_date for s in schedule.sessions if s.close_at <= after_close
    )
    assert official_completed[-1] == _SPECIAL_DAY
    assert (
        cea.first_unresolved_window_closure(
            schedule.closures,
            official_completed,
            (1, 2, 21),
            sessions_back=0,
            selection_date=date(2027, 1, 1),
        )
        is None
    )

    lease_result = StorageRootLease.try_acquire(root)
    assert lease_result.lease is not None
    with lease_result.lease as lease:
        retained = ScheduleEvidenceStore(root, lease).retain(schedule)
        assert retained.outcome is not ScheduleOutcome.FAILED
        assert retained.schedule is not None
        resolved = ScheduleEvidenceStore(root, lease).resolve(retained.digest)
    assert resolved.schedule is not None
    resolved_special = [
        s for s in resolved.schedule.sessions if s.trade_date == _SPECIAL_DAY
    ]
    assert len(resolved_special) == 1
    assert resolved_special[0].open_at == special.open_at
    assert resolved_special[0].close_at == special.close_at

    # Readers on that retained store also classify it TRADING via normal sessions.
    r_retained = eligibility._retained_schedules(root)  # pyright: ignore[reportPrivateUsage]
    assert any(_SPECIAL_DAY in item[4] for item in r_retained)
    assert (
        freshness._calendar_day_status(
            freshness._load_schedules(root), _SPECIAL_DAY, _SPECIAL_DAY
        )
        == "TRADING"
    )


@pytest.mark.parametrize("corruption", ["none", "bad_zip", "truncated_sidecar_sha"])
def test_composition_without_verified_bhavcopy_keeps_unresolved_and_base_manifest(
    tmp_path: Path, corruption: str
) -> None:
    plain_root = tmp_path / "plain"
    plain_root.mkdir(mode=0o700)
    plain_root.chmod(0o700)
    plain_bundle = _acquire_special(storage_root=None)

    root = tmp_path / f"corrupt-{corruption}"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    if corruption != "none":
        if corruption == "bad_zip":
            _raw_session(root, _SPECIAL_DAY, body=b"not a bhavcopy zip")
        else:
            _raw_session(root, _SPECIAL_DAY)
            cache_dir = (
                root
                / "bhavcopy-raw"
                / "source=nse-cm"
                / "format=udiff"
                / "session=2027-01-01"
            )
            sidecar = next(cache_dir.glob("*.json"))
            payload = json.loads(sidecar.read_text())
            payload["sha256"] = "0" * 64
            sidecar.write_text(json.dumps(payload))
            sidecar.rename(sidecar.with_name("0" * 64 + ".json"))

    corroborated_root_bundle = _acquire_special(storage_root=root)
    with_root_plain_bundle = _acquire_special(storage_root=plain_root)

    for bundle in (corroborated_root_bundle, with_root_plain_bundle):
        schedule = bundle.schedule
        matched_closures = [
            c for c in schedule.closures if c.trade_date == _SPECIAL_DAY
        ]
        assert len(matched_closures) == 1
        assert matched_closures[0].reason == "UNRESOLVED_SPECIAL_SESSION"
        assert all(s.trade_date != _SPECIAL_DAY for s in schedule.sessions)
        manifest = json.loads(bundle.source_manifest_bytes)
        assert "official_bhavcopy_corroboration" not in manifest

    # Nothing corroborated -> exact byte-identical manifest/schedule to storage_root=None.
    assert (
        with_root_plain_bundle.source_manifest_bytes
        == plain_bundle.source_manifest_bytes
    )
    assert with_root_plain_bundle.schedule == plain_bundle.schedule
    assert (
        with_root_plain_bundle.schedule.source_release
        == plain_bundle.schedule.source_release
    )

    # Also byte-identical to frozen base manifest apart from writer source identity hash.
    base_doc = json.loads(_BASE_MANIFEST_JSON)
    new_doc = json.loads(plain_bundle.source_manifest_bytes)
    base_doc["runtime_code_identity_sha256"] = new_doc["runtime_code_identity_sha256"]
    assert _canon(new_doc) == _canon(base_doc)
    assert new_doc["composition_policy"] == base_doc["composition_policy"]


def test_corroboration_adds_only_provenance_key_and_new_release(tmp_path: Path) -> None:
    root = tmp_path / "corr"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _raw_session(root, _SPECIAL_DAY)
    plain = _acquire_special(storage_root=None)
    corr = _acquire_special(storage_root=root)

    assert corr.schedule.source_release != plain.schedule.source_release
    plain_manifest = json.loads(plain.source_manifest_bytes)
    corr_manifest = json.loads(corr.source_manifest_bytes)
    assert set(corr_manifest) - set(plain_manifest) == {
        "official_bhavcopy_corroboration"
    }
    assert corr_manifest["composition_policy"] == plain_manifest["composition_policy"]
    assert (
        corr_manifest["runtime_code_identity_sha256"]
        == plain_manifest["runtime_code_identity_sha256"]
    )
    # Canonical schedule bytes round-trip with SPECIAL kind and exact times.
    parsed = parse_canonical_schedule_bytes(canonical_schedule_bytes(corr.schedule))
    special = next(s for s in parsed.sessions if s.trade_date == _SPECIAL_DAY)
    assert special.kind == "SPECIAL"


def test_official_nse_holiday_closure_never_overridden_by_bhavcopy(
    tmp_path: Path,
) -> None:
    root = tmp_path / "holiday"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _raw_session(root, _SPECIAL_DAY)
    bundle = _acquire_special(storage_root=root, official_closed_day=_SPECIAL_DAY)
    schedule = bundle.schedule

    assert all(s.trade_date != _SPECIAL_DAY for s in schedule.sessions)
    closures = [c for c in schedule.closures if c.trade_date == _SPECIAL_DAY]
    assert len(closures) == 1
    assert closures[0].reason.startswith("NSE_CM_HOLIDAY:")
    assert "official_bhavcopy_corroboration" not in json.loads(
        bundle.source_manifest_bytes
    )


def test_minute_unaligned_upstox_epoch_is_rejected_at_http_parse_boundary(
    tmp_path: Path,
) -> None:
    from swing_trading_ai_assistant.market_data.current_evidence_acquisition import (  # noqa: PLC0415
        CurrentEvidenceAcquisitionError,
    )

    root = tmp_path / "unaligned-http"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _raw_session(root, _SPECIAL_DAY)
    with pytest.raises(CurrentEvidenceAcquisitionError):
        _acquire_special(storage_root=root, special_open=time(10, 0, 30))


def test_special_session_validation_error_falls_back_to_unresolved_without_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from swing_trading_ai_assistant.market_data.schedule_evidence import (  # noqa: PLC0415
        ScheduleEvidenceValidationError,
    )

    root = tmp_path / "unaligned"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _raw_session(root, _SPECIAL_DAY)
    real_session_cls = cea.ScheduleSession

    def guarded_session(
        trade_date: date, open_at: datetime, close_at: datetime, kind: str
    ):
        if kind == "SPECIAL":
            raise ScheduleEvidenceValidationError("simulated special session rejection")
        return real_session_cls(trade_date, open_at, close_at, kind)

    monkeypatch.setattr(cea, "ScheduleSession", guarded_session)
    bundle = _acquire_special(storage_root=root)
    schedule = bundle.schedule

    assert all(s.trade_date != _SPECIAL_DAY for s in schedule.sessions)
    closures = [c for c in schedule.closures if c.trade_date == _SPECIAL_DAY]
    assert len(closures) == 1
    assert closures[0].reason == "UNRESOLVED_SPECIAL_SESSION"
    assert "official_bhavcopy_corroboration" not in json.loads(
        bundle.source_manifest_bytes
    )


def test_stock_eligibility_quote_integrity_accepts_corroborated_raw_session_times(
    tmp_path: Path,
) -> None:
    root = tmp_path / "elig"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _raw_session(root, _SPECIAL_DAY)
    corr_bundle = _acquire_special(storage_root=root)
    unc_bundle = _acquire_special(storage_root=None)

    lease_result = StorageRootLease.try_acquire(root)
    assert lease_result.lease is not None
    with lease_result.lease as lease:
        store = ScheduleEvidenceStore(root, lease)
        corr_ret = store.retain(corr_bundle.schedule)
        unc_ret = store.retain(unc_bundle.schedule)
        assert corr_ret.schedule is not None and unc_ret.schedule is not None
        corr_sched = store.resolve(corr_ret.digest).schedule
        unc_sched = store.resolve(unc_ret.digest).schedule
    assert corr_sched is not None and unc_sched is not None

    quote = SimpleNamespace(
        quote_timestamp=datetime(2027, 1, 1, 8, 29, tzinfo=UTC),
        retrieved_at=datetime(2027, 1, 1, 8, 35, tzinfo=UTC),
        lower_circuit_limit=Decimal("90"),
        last_price=Decimal("100"),
        upper_circuit_limit=Decimal("110"),
    )
    ok, code, _details = eligibility._quote_integrity(quote, _SPECIAL_DAY, corr_sched)  # pyright: ignore[reportPrivateUsage,arg-type]
    assert ok is True
    assert code == "CURRENT_QUOTE_IS_FRESH_AND_INTERNALLY_COHERENT"
    found = eligibility._scheduled_session(corr_sched, _SPECIAL_DAY)  # pyright: ignore[reportPrivateUsage]
    assert found is not None
    assert found.open_at == datetime(2027, 1, 1, 4, 30, tzinfo=UTC)
    assert found.close_at == datetime(2027, 1, 1, 8, 30, tzinfo=UTC)

    assert eligibility._scheduled_session(unc_sched, _SPECIAL_DAY) is None  # pyright: ignore[reportPrivateUsage]
    bad_ok, bad_code, _ = eligibility._quote_integrity(quote, _SPECIAL_DAY, unc_sched)  # pyright: ignore[reportPrivateUsage,arg-type]
    assert bad_ok is False
    assert bad_code == "RETAINED_SCHEDULE_MISSING_COMPLETED_SESSION"


# Frozen base manifest bytes for fixture coverage 2026-12-28..2027-01-01,
# special open 10:00 / close 14:00 IST, SPECIAL_TIMING, NSE closure absent on Jan 1.
_BASE_MANIFEST_JSON = (
    '{"as_of":"2027-01-01T11:00:00.000000Z","composition_policy":{"date_local_ambiguity":{"blocked_claim":"ONLY_WINDOWS_CONTA'
    'INING_THE_UNRESOLVED_DATE","policy":"UNRESOLVED_CLOSURE_AND_CONTINUE","reason_prefix":"UNRESOLVED_"},"fail_closed_on":["'
    'HTTP_OR_PARSE_FAILURE","SOURCE_CONFLICT","DUPLICATE_DATE_OR_NSE_OPEN","EMPTY_OR_INCOMPLETE_SOURCE","NSE_BOTH_OPEN_AND_CL'
    'OSED","INVALID_OR_NONLOCAL_PROVIDER_TIMES","UNRECOGNIZED_HOLIDAY_TYPE"],"non_regular_provider_opening":{"admission":"INA'
    'DMISSIBLE_WITHOUT_SEALED_OFFICIAL_SPECIAL_SESSION","against_official_closure":"OFFICIAL_CLOSURE_APPLIES","against_weeken'
    'd":"WEEKEND_CLOSURE_APPLIES","otherwise":"UNRESOLVED_SPECIAL_SESSION"},"precedence":["UPSTOX_NSE_EXPLICIT","NSE_CM_CLOSU'
    'RE","WEEKEND_POLICY","REGULAR_WEEKDAY_POLICY_CURRENT_YEAR_ONLY"],"provider_closure_without_official_closure":"UNRESOLVED'
    '_PROVIDER_CLOSURE","regular_open_against_official_closure":"UNRESOLVED_REGULAR_OPEN_AGAINST_CLOSURE","version":"nse-equi'
    'ty-composed-calendar@v2"},"contract_version":"nse-upstox-composed-calendar-source@v1","coverage_from":"2026-12-28","cove'
    'rage_to":"2027-01-01","inputs":{"nse_holiday_masters":[{"content_encoding":"identity","content_type":"application/json",'
    '"cookie_aggregate_bytes":0,"cookie_count":0,"decoded_byte_length":237,"decoded_sha256":"00b42edc9b7663fd4a9afd74f8d91ea8'
    '724af5ee57bf4cf83804051e620bcd12","etag":null,"http_date":"Fri, 01 Jan 2027 10:59:00 GMT","known_at":"2027-01-01T11:00:0'
    '0.000000Z","last_modified":null,"observation_identity_sha256":"08e674b43a20b9fb66f82cdafa60bd1402715c9b4d7f2508925fa6809'
    'fadfa3c","redirected":false,"request_url":"https://www.nseindia.in/api/holiday-master?type=trading&year=2026","response_'
    'headers":[["Content-Type","application/json"],["Content-Encoding","identity"],["Date","Fri, 01 Jan 2027 10:59:00 GMT"]],'
    '"response_url":"https://www.nseindia.in/api/holiday-master?type=trading&year=2026","segment":"CM","status":200},{"conten'
    't_encoding":"identity","content_type":"application/json","cookie_aggregate_bytes":0,"cookie_count":0,"decoded_byte_lengt'
    'h":236,"decoded_sha256":"682028e01ca7e31d98ccbdb5571294c38c5ac1fa383c305d1f29910288c30d1c","etag":null,"http_date":"Fri,'
    ' 01 Jan 2027 10:59:00 GMT","known_at":"2027-01-01T11:00:00.000000Z","last_modified":null,"observation_identity_sha256":"'
    'fc2ca954cac93e4b9587ebed1b300272ab06f8b39e82d54521a35008daa299d0","redirected":false,"request_url":"https://www.nseindia'
    '.in/api/holiday-master?type=trading&year=2027","response_headers":[["Content-Type","application/json"],["Content-Encodin'
    'g","identity"],["Date","Fri, 01 Jan 2027 10:59:00 GMT"]],"response_url":"https://www.nseindia.in/api/holiday-master?type'
    '=trading&year=2027","segment":"CM","status":200}],"upstox_current_year_market_holidays":{"content_encoding":"identity","'
    'content_type":"application/json","cookie_aggregate_bytes":0,"cookie_count":0,"decoded_byte_length":235,"decoded_sha256":'
    '"07ac929b9980646114743d816a4a6f0de16e852204b923000223e9e3ff5a398d","etag":null,"http_date":"Fri, 01 Jan 2027 10:59:00 GM'
    'T","known_at":"2027-01-01T11:00:00.000000Z","last_modified":null,"observation_identity_sha256":"a72c2124ea70453eb462391e'
    '0e6dfa9e48986d96d2487ddf20f516ef30f4fd49","redirected":false,"request_url":"https://api.upstox.com/v2/market/holidays","'
    'response_headers":[["Content-Type","application/json"],["Content-Encoding","identity"],["Date","Fri, 01 Jan 2027 10:59:0'
    '0 GMT"]],"response_url":"https://api.upstox.com/v2/market/holidays","status":200},"upstox_prior_year_market_timings":[{"'
    'content_encoding":"identity","content_type":"application/json","cookie_aggregate_bytes":0,"cookie_count":0,"decoded_byte'
    '_length":100,"decoded_sha256":"a0fe10b6aa0d32de410a2d8ed5bd4caa94fc72742861ba2dfaa856d0163dd020","etag":null,"http_date"'
    ':"Fri, 01 Jan 2027 10:59:00 GMT","known_at":"2027-01-01T11:00:00.000000Z","last_modified":null,"observation_identity_sha'
    '256":"7d13866c4bba3da853fdf3938d82f8630eca33ff4ebf3ba5d729664227ed9cac","redirected":false,"request_url":"https://api.up'
    'stox.com/v2/market/timings/2026-12-28","response_headers":[["Content-Type","application/json"],["Content-Encoding","iden'
    'tity"],["Date","Fri, 01 Jan 2027 10:59:00 GMT"]],"response_url":"https://api.upstox.com/v2/market/timings/2026-12-28","s'
    'tatus":200},{"content_encoding":"identity","content_type":"application/json","cookie_aggregate_bytes":0,"cookie_count":0'
    ',"decoded_byte_length":100,"decoded_sha256":"f87fb22f777f478e8eec0bb583c946ed9c52632eea7a8b6aa5616205c246b690","etag":nu'
    'll,"http_date":"Fri, 01 Jan 2027 10:59:00 GMT","known_at":"2027-01-01T11:00:00.000000Z","last_modified":null,"observatio'
    'n_identity_sha256":"07347cb5946ebbd2134749b30265ae2a4d5edc4148abd6b11136a52622264121","redirected":false,"request_url":"'
    'https://api.upstox.com/v2/market/timings/2026-12-29","response_headers":[["Content-Type","application/json"],["Content-E'
    'ncoding","identity"],["Date","Fri, 01 Jan 2027 10:59:00 GMT"]],"response_url":"https://api.upstox.com/v2/market/timings/'
    '2026-12-29","status":200},{"content_encoding":"identity","content_type":"application/json","cookie_aggregate_bytes":0,"c'
    'ookie_count":0,"decoded_byte_length":100,"decoded_sha256":"a0b66e4906a7c8d4f8e841a5e727d0bd8606ff838f0ddb4c4c60b5713d6c9'
    '129","etag":null,"http_date":"Fri, 01 Jan 2027 10:59:00 GMT","known_at":"2027-01-01T11:00:00.000000Z","last_modified":nu'
    'll,"observation_identity_sha256":"2cb70b6bb62712bad697bed5e9e1328b68537d9fc30b5def973e1c35b7ba3b72","redirected":false,"'
    'request_url":"https://api.upstox.com/v2/market/timings/2026-12-30","response_headers":[["Content-Type","application/json'
    '"],["Content-Encoding","identity"],["Date","Fri, 01 Jan 2027 10:59:00 GMT"]],"response_url":"https://api.upstox.com/v2/m'
    'arket/timings/2026-12-30","status":200},{"content_encoding":"identity","content_type":"application/json","cookie_aggrega'
    'te_bytes":0,"cookie_count":0,"decoded_byte_length":100,"decoded_sha256":"f7d90955cc31f0c668c7e8b5dc6d1b07f51624ffb3ab759'
    'dfd9e9bbb5de442c8","etag":null,"http_date":"Fri, 01 Jan 2027 10:59:00 GMT","known_at":"2027-01-01T11:00:00.000000Z","las'
    't_modified":null,"observation_identity_sha256":"325c7168aaf9a6fca7aa12275c936e51d7b9804231de593cff37f3e22a7abc9f","redir'
    'ected":false,"request_url":"https://api.upstox.com/v2/market/timings/2026-12-31","response_headers":[["Content-Type","ap'
    'plication/json"],["Content-Encoding","identity"],["Date","Fri, 01 Jan 2027 10:59:00 GMT"]],"response_url":"https://api.u'
    'pstox.com/v2/market/timings/2026-12-31","status":200}]},"official_nse_regular_session_policy":{"applies_to":"NSE_EQUITY_'
    'CAPITAL_MARKET","regular_close_local":"15:30","regular_open_local":"09:15","regular_weekdays":["MONDAY","TUESDAY","WEDNE'
    'SDAY","THURSDAY","FRIDAY"],"source_url":"https://www.nseindia.com/resources/exchange-communication-holidays","weekend_da'
    'ys":["SATURDAY","SUNDAY"]},"runtime_code_identity_sha256":"12223fb93261122ef1fc06d16cef2b457d5c192d68b0cd14a8e1767352403'
    '691","timezone":"Asia/Kolkata"}'
)


# --- Security round-1 hardening regressions (B1 corrupt zip, B2 deep JSON) ---


def _write_cache_zip_bytes(root: Path, session: date, payload: bytes) -> None:
    directory = (
        root
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(payload).hexdigest()
    (directory / f"{sha}.zip").write_bytes(payload)
    (directory / f"{sha}.json").write_text(
        json.dumps(
            {
                "schema": "nse-bhavcopy-raw@v1",
                "session": session.isoformat(),
                "format": "udiff",
                "sha256": sha,
            }
        ),
        encoding="utf-8",
    )


def _corrupt_official_zip(session: date, mode: str) -> bytes:
    import struct  # noqa: PLC0415 - test fixture header offset only

    valid = _official_zip(session)
    raw = bytearray(valid)
    with zipfile.ZipFile(io.BytesIO(valid)) as archive:
        info = archive.infolist()[0]
    if mode == "flipped_deflate":
        offset = info.header_offset
        name_len = struct.unpack_from("<H", raw, offset + 26)[0]
        extra_len = struct.unpack_from("<H", raw, offset + 28)[0]
        data_start = offset + 30 + name_len + extra_len
        # Raw deflate first two bits BFINAL=1, BTYPE=11 (reserved invalid block):
        # deterministic zlib.error before any CRC check, with zip layout intact.
        raw[data_start] = 0xFF
        raw[data_start + 1] = 0xFF
    elif mode == "corrupt_crc":
        central = valid.find(b"PK\x01\x02")
        assert central >= 0
        raw[central + 16] ^= 0xFF
    elif mode == "truncated_zip":
        return valid[: int(len(valid) * 0.6)]
    else:
        raise ValueError(mode)
    return bytes(raw)


@pytest.mark.parametrize("mode", ["flipped_deflate", "corrupt_crc", "truncated_zip"])
def test_b1_corrupt_bhavcopy_cache_fails_closed_in_provider_and_both_readers(
    tmp_path: Path, mode: str
) -> None:
    from swing_trading_ai_assistant.market_data.nse_bhavcopy import (  # noqa: PLC0415
        NseBhavcopyProvider,
    )

    root = tmp_path / f"store-{mode}"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    corrupt_day = date(2027, 1, 1)
    good_day = date(2026, 12, 31)
    _write_cache_zip_bytes(root, corrupt_day, _corrupt_official_zip(corrupt_day, mode))
    _raw_session(root, good_day)
    _write_schedule(
        root,
        _window_payload(
            "2026-12-30",
            "2027-01-04",
            {
                good_day.isoformat(): "UNRESOLVED_SPECIAL_SESSION",
                corrupt_day.isoformat(): "UNRESOLVED_SPECIAL_SESSION",
            },
        ),
    )

    provider = NseBhavcopyProvider(storage_root=root, as_of=corrupt_day)
    assert provider.cached_session_published(corrupt_day) is False
    assert provider.cached_session_published(good_day) is True
    assert eligibility.nse_raw_session_published(root, corrupt_day) is False
    assert eligibility.nse_raw_session_published(root, good_day) is True

    retained = eligibility._retained_schedules(root)  # pyright: ignore[reportPrivateUsage]
    loaded = freshness._load_schedules(root)
    assert len(retained) == 1
    assert len(retained[0]) == 5
    assert _plain_5(tuple(loaded)) == _plain_5(tuple(retained))
    sessions = retained[0][4]
    assert good_day in sessions
    assert corrupt_day not in sessions
    assert getattr(sessions, "unresolved", frozenset()) == frozenset({corrupt_day})

    with pytest.raises(ValueError, match="unresolved date 2027-01-01"):
        eligibility.nse_expected_sessions(
            root, date(2026, 12, 30), date(2027, 1, 4), require_end=False
        )
    assert eligibility.nse_expected_sessions(
        root, date(2026, 12, 31), date(2026, 12, 31), require_end=True
    ) == (good_day,)
    assert (
        freshness._calendar_day_status(loaded, corrupt_day, date(2027, 1, 4))
        == "UNKNOWN"
    )
    assert (
        freshness._calendar_day_status(loaded, good_day, date(2027, 1, 4)) == "TRADING"
    )

    proc = _calendar_status_cli(
        root, "2027-01-01", python_bin="python3", with_pythonpath=False
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == "UNKNOWN"
    assert proc.stderr == ""


@pytest.mark.parametrize("mode", ["flipped_deflate", "corrupt_crc", "truncated_zip"])
def test_b1_corrupt_bhavcopy_zip_composition_stays_unresolved_with_base_manifest(
    tmp_path: Path, mode: str
) -> None:
    root = tmp_path / f"compose-{mode}"
    plain_root = tmp_path / f"plain-{mode}"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    plain_root.mkdir(mode=0o700)
    plain_root.chmod(0o700)
    _write_cache_zip_bytes(
        root, _SPECIAL_DAY, _corrupt_official_zip(_SPECIAL_DAY, mode)
    )

    assert cea._official_bhavcopy_corroboration(root, _SPECIAL_DAY) == (False, "")  # pyright: ignore[reportPrivateUsage]

    bundle = _acquire_special(storage_root=root)
    plain_bundle = _acquire_special(storage_root=plain_root)
    unc_bundle = _acquire_special(storage_root=None)

    schedule = bundle.schedule
    assert all(s.trade_date != _SPECIAL_DAY for s in schedule.sessions)
    closures = [c for c in schedule.closures if c.trade_date == _SPECIAL_DAY]
    assert len(closures) == 1
    assert closures[0].reason == "UNRESOLVED_SPECIAL_SESSION"
    assert bundle.source_manifest_bytes == plain_bundle.source_manifest_bytes
    assert bundle.source_manifest_bytes == unc_bundle.source_manifest_bytes
    assert "official_bhavcopy_corroboration" not in json.loads(
        bundle.source_manifest_bytes
    )
    assert bundle.schedule == unc_bundle.schedule
    assert cea.validate_current_calendar_evidence_bundle_v1(bundle) is True


def _deep_json_payload(depth: int, kind: str) -> bytes:
    if kind == "array":
        return b"[" * depth + b"]" * depth
    return b'{"a":' * depth + b"1" + b"}" * depth


@pytest.mark.parametrize("depth", [1000, 5000])
@pytest.mark.parametrize("kind", ["array", "object"])
def test_b2_deeply_nested_manifest_json_replay_helper_raises_value_error(
    depth: int, kind: str
) -> None:
    payload = _deep_json_payload(depth, kind)
    with pytest.raises(ValueError):
        cea._corroboration_replay_from_manifest(payload)  # pyright: ignore[reportPrivateUsage]


def test_b2_deeply_nested_manifest_json_public_bundle_parser_and_validators_fail_closed(
    tmp_path: Path,
) -> None:
    import base64  # noqa: PLC0415
    from dataclasses import replace  # noqa: PLC0415

    from swing_trading_ai_assistant.market_data.schedule_evidence import (  # noqa: PLC0415
        schedule_digest,
    )

    root = tmp_path / "b2-store"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _raw_session(root, _SPECIAL_DAY)
    bundle = _acquire_special(storage_root=root)

    for deep_manifest in (
        _deep_json_payload(5000, "array"),
        _deep_json_payload(20000, "array"),
        _deep_json_payload(3000, "object"),
    ):
        release = "composed-calendar@v1=" + hashlib.sha256(deep_manifest).hexdigest()
        new_schedule = replace(bundle.schedule, source_release=release)
        outer = json.loads(bundle.canonical_json_bytes())
        outer["source_manifest_b64"] = base64.b64encode(deep_manifest).decode("ascii")
        outer["source_manifest_sha256"] = hashlib.sha256(deep_manifest).hexdigest()
        outer["schedule_b64"] = base64.b64encode(
            canonical_schedule_bytes(new_schedule)
        ).decode("ascii")
        outer["schedule_evidence_sha256"] = schedule_digest(new_schedule)
        forged_raw = json.dumps(
            outer, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode()

        with pytest.raises(ValueError, match="invalid current calendar evidence"):
            cea.parse_current_calendar_evidence_v1(forged_raw)

        fake = SimpleNamespace(
            observations=bundle.observations,
            schedule=bundle.schedule,
            source_manifest_bytes=deep_manifest,
            source_manifest_sha256=hashlib.sha256(deep_manifest).hexdigest(),
            schedule_evidence_sha256=bundle.schedule_evidence_sha256,
            runtime_code_identity_sha256=bundle.runtime_code_identity_sha256,
        )
        assert cea._calendar_bundle_components_are_exact_v1(fake) is False  # pyright: ignore[reportPrivateUsage,arg-type]

    # Deeply nested top-level bundle JSON also maps to documented ValueError.
    with pytest.raises(ValueError, match="invalid current calendar evidence"):
        cea.parse_current_calendar_evidence_v1(_deep_json_payload(5000, "array"))


def test_b2_replay_helper_rejects_extra_block_keys_directly() -> None:
    raw = json.dumps(
        {
            "official_bhavcopy_corroboration": {
                "policy": "OFFICIAL_NSE_BHAVCOPY_PUBLICATION@v1",
                "sessions": [
                    {
                        "trade_date": "2027-01-01",
                        "open_at": "2027-01-01T03:45:00+00:00",
                        "close_at": "2027-01-01T10:00:00+00:00",
                        "bhavcopy_sha256": "a" * 64,
                    }
                ],
                "unexpected": True,
            }
        }
    ).encode()
    with pytest.raises(ValueError):
        cea._corroboration_replay_from_manifest(raw)  # pyright: ignore[reportPrivateUsage]
