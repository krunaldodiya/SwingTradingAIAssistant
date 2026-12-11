"""Composition and validation of the retained NSE session calendar."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

import swing_trading_ai_assistant.market_data.stock_eligibility_v3 as eligibility

_SOURCE = "nse-upstox-composed-calendar"
_RELEASE = "composed-calendar@v1=" + "a" * 64


def _clear() -> None:
    eligibility._compose_expected_sessions.cache_clear()  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    _clear()
    yield
    _clear()


def _payload(
    covered_from: str,
    covered_to: str,
    sessions: tuple[str, ...],
    *,
    as_of: str = "2026-12-10T00:00:00Z",
    source: str = _SOURCE,
    timezone: str = "Asia/Kolkata",
    schema_version: int = 3,
    include_closures: bool = True,
) -> dict[str, object]:
    session_dates = {date.fromisoformat(session) for session in sessions}
    start = date.fromisoformat(covered_from)
    end = date.fromisoformat(covered_to)
    closures = [
        {
            "reason": "COMPOSED_WEEKEND_POLICY",
            "trade_date": date.fromordinal(ordinal).isoformat(),
        }
        for ordinal in range(start.toordinal(), end.toordinal() + 1)
        if date.fromordinal(ordinal) not in session_dates
    ]
    payload: dict[str, object] = {
        "as_of": as_of,
        "covered_from": covered_from,
        "covered_to": covered_to,
        "schema_version": schema_version,
        "sessions": [{"trade_date": session} for session in sessions],
        "source": source,
        "source_release": _RELEASE,
        "timezone": timezone,
    }
    if include_closures:
        payload["closures"] = closures
    return payload


def _write(
    root: Path,
    *,
    name: str | None = None,
    raw: bytes | None = None,
    **payload: object,
) -> Path:
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    content = (
        raw
        if raw is not None
        else json.dumps(_payload(**payload), sort_keys=True).encode()
    )
    digest = name or hashlib.sha256(content).hexdigest()
    path = directory / f"{digest}.json"
    path.write_bytes(content)
    return path


def test_adjacent_schedules_compose_and_newest_revision_wins(tmp_path: Path) -> None:
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-31",
        sessions=("2026-10-01", "2026-10-02", "2026-10-05", "2026-10-16"),
        as_of="2026-10-01T00:00:00Z",
    )
    _write(
        tmp_path,
        covered_from="2026-10-15",
        covered_to="2026-11-15",
        sessions=("2026-10-15", "2026-10-19", "2026-10-20"),
        as_of="2026-10-20T00:00:00Z",
    )

    sessions = eligibility.nse_expected_sessions(
        tmp_path, date(2026, 10, 1), date(2026, 10, 20), require_end=False
    )

    assert sessions == (
        date(2026, 10, 1),
        date(2026, 10, 2),
        date(2026, 10, 5),
        date(2026, 10, 15),
        date(2026, 10, 19),
        date(2026, 10, 20),
    )


def test_missing_coverage_between_schedules_fails_closed(tmp_path: Path) -> None:
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
    )
    _write(
        tmp_path,
        covered_from="2026-10-12",
        covered_to="2026-10-20",
        sessions=("2026-10-12",),
    )

    with pytest.raises(ValueError, match="does not cover"):
        eligibility.nse_expected_sessions(
            tmp_path, date(2026, 10, 1), date(2026, 10, 20)
        )


def test_require_end_distinguishes_a_closure_from_a_covered_range(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01", "2026-10-02"),
    )

    with pytest.raises(ValueError, match="end session"):
        eligibility.nse_expected_sessions(
            tmp_path, date(2026, 10, 1), date(2026, 10, 3)
        )
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 10, 1), date(2026, 10, 3), require_end=False
    ) == (date(2026, 10, 1), date(2026, 10, 2))


def test_invalid_schedules_are_skipped_and_a_valid_one_still_composes(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
        as_of="2026-10-01T00:00:00Z",
    )
    _write(tmp_path, name="b" * 64, raw=b"not-json")
    _write(tmp_path, name="c" * 64, raw=json.dumps([]).encode())
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
        source="other-calendar",
    )
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
        timezone="UTC",
    )
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
        as_of="2026-10-01T00:00:00",
    )
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01", "2026-10-01"),
    )
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-11-01",),
    )
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
        schema_version=9,
    )
    _write(tmp_path, raw=b"not-json")
    _write(tmp_path, raw=b"[]")
    _write(tmp_path, raw=b"{}", name="not-a-digest")
    _write(
        tmp_path,
        covered_from="2026-10-10",
        covered_to="2026-10-01",
        sessions=("2026-10-01",),
    )
    _write(
        tmp_path,
        covered_from="2026-01-01",
        covered_to="2026-01-10",
        sessions=("2026-01-01",),
    )

    malformed = _payload("2026-10-01", "2026-10-10", ("2026-10-01",))
    cases = (
        {**malformed, "sessions": "2026-10-01"},
        {**malformed, "sessions": ["2026-10-01"]},
        {**malformed, "sessions": [{"trade_date": "2026-13-01"}]},
        {**malformed, "source_release": "bad"},
        {**malformed, "schema_version": "3"},
        {**malformed, "as_of": "2026-10-01T05:30:00+05:30"},
        {**malformed, "covered_from": "not-a-date"},
    )
    for payload in cases:
        _write(tmp_path, raw=json.dumps(payload).encode())

    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 10, 1), date(2026, 10, 10), require_end=False
    ) == (date(2026, 10, 1),)


def test_digest_mismatch_is_skipped(tmp_path: Path) -> None:
    _write(
        tmp_path,
        covered_from="2026-10-01",
        covered_to="2026-10-10",
        sessions=("2026-10-01",),
        name="d" * 64,
    )

    with pytest.raises(ValueError, match="does not cover"):
        eligibility.nse_expected_sessions(
            tmp_path, date(2026, 10, 1), date(2026, 10, 10)
        )


def test_invalid_range_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="invalid NSE session range"):
        eligibility.nse_expected_sessions(
            tmp_path, date(2026, 10, 2), date(2026, 10, 1)
        )


def test_a_partial_schedule_without_closures_is_not_usable(tmp_path: Path) -> None:
    _write(
        tmp_path,
        covered_from="2026-12-01",
        covered_to="2026-12-10",
        sessions=("2026-12-10",),
        include_closures=False,
    )

    with pytest.raises(ValueError, match="does not cover"):
        eligibility.nse_expected_sessions(
            tmp_path, date(2026, 12, 1), date(2026, 12, 10)
        )


def test_a_fully_classified_schedule_can_close_the_other_dates(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        covered_from="2026-12-01",
        covered_to="2026-12-10",
        sessions=("2026-12-10",),
    )

    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 12, 1), date(2026, 12, 10)
    ) == (date(2026, 12, 10),)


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


def _raw_session(root: Path, session: date, *, body: bytes | None = None) -> Path:
    directory = (
        root
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True)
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
        )
    )
    return directory


def test_raw_session_requires_a_complete_sidecar_and_zip(tmp_path: Path) -> None:
    session = date(2026, 12, 10)
    assert eligibility.nse_raw_session_published(tmp_path, session) is False
    directory = _raw_session(tmp_path, session)
    assert eligibility.nse_raw_session_published(tmp_path, session) is True

    next(path for path in directory.glob("*.zip")).unlink()
    assert eligibility.nse_raw_session_published(tmp_path, session) is False


def test_raw_session_rejects_an_empty_directory(tmp_path: Path) -> None:
    session = date(2026, 12, 10)
    directory = (
        tmp_path
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True)

    assert eligibility.nse_raw_session_published(tmp_path, session) is False


def test_raw_session_rejects_a_fabricated_zip(tmp_path: Path) -> None:
    session = date(2026, 12, 10)
    _raw_session(tmp_path, session, body=b"not an official bhavcopy")

    assert eligibility.nse_raw_session_published(tmp_path, session) is False


def test_raw_session_rejects_a_zip_with_a_non_bhavcopy_csv(tmp_path: Path) -> None:
    session = date(2026, 12, 10)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("foo.csv", "foo,bar\n")
    _raw_session(tmp_path, session, body=buffer.getvalue())

    assert eligibility.nse_raw_session_published(tmp_path, session) is False
