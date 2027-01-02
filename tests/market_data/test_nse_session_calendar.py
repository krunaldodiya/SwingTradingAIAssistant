"""Composition and validation of the retained NSE session calendar."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import date, datetime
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


def _write_payload(
    root: Path, payload: dict[str, object], *, name: str | None = None
) -> Path:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    return _write(root, name=name or digest, raw=raw)


def test_session_dates_is_frozenset_and_supports_five_tuple_unpack() -> None:
    d1 = date(2027, 1, 4)
    d2 = date(2027, 1, 5)
    sessions = eligibility.SessionDates({d1}, unresolved={d2})

    assert isinstance(sessions, frozenset)
    assert sessions == frozenset({d1})
    assert sessions.unresolved == frozenset({d2})
    assert len(sessions) == 1
    assert hash(sessions) == hash(frozenset({d1}))
    item = (datetime.fromordinal(1), "a" * 64, d1, d2, sessions)
    _as_of, _digest, _start, _end, unpacked = item
    assert unpacked == frozenset({d1})
    assert unpacked is sessions


def test_special_session_closure_is_corroborated_by_official_bhavcopy(
    tmp_path: Path,
) -> None:
    special = date(2027, 1, 1)
    _raw_session(tmp_path, special)
    _write_payload(
        tmp_path,
        _window_payload(
            "2026-12-28",
            "2027-01-06",
            {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
        ),
    )

    retained = eligibility._retained_schedules(tmp_path)  # pyright: ignore[reportPrivateUsage]
    assert len(retained) == 1
    assert len(retained[0]) == 5
    as_of, digest, covered_from, covered_to, sessions = retained[0]
    assert (as_of, digest, covered_from, covered_to) == (
        datetime.fromisoformat("2027-01-01T12:00:00+00:00"),
        retained[0][1],
        date(2026, 12, 28),
        date(2027, 1, 6),
    )
    assert isinstance(sessions, frozenset)
    assert special in sessions
    assert sessions.unresolved == frozenset()
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 12, 31), date(2027, 1, 1), require_end=True
    ) == (date(2026, 12, 31), special)
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 12, 31), date(2027, 1, 4), require_end=True
    ) == (date(2026, 12, 31), special, date(2027, 1, 4))


def test_provider_closure_is_not_corroborated_in_readers_even_with_bhavcopy(
    tmp_path: Path,
) -> None:
    day = date(2027, 1, 5)
    _raw_session(tmp_path, day)
    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-06",
            {"2027-01-05": "UNRESOLVED_PROVIDER_CLOSURE"},
        ),
    )

    retained = eligibility._retained_schedules(tmp_path)  # pyright: ignore[reportPrivateUsage]
    assert len(retained) == 1
    assert len(retained[0]) == 5
    assert day not in retained[0][4]
    assert retained[0][4].unresolved == frozenset({day})
    with pytest.raises(ValueError) as error:
        eligibility.nse_expected_sessions(
            tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
        )
    assert str(error.value) == ("retained NSE schedule has unresolved date 2027-01-05")


@pytest.mark.parametrize(
    "reason",
    [
        "UNRESOLVED_REGULAR_OPEN_AGAINST_CLOSURE:NSE_CM_HOLIDAY:Special holiday",
        "UNRESOLVED_REGULAR_OPEN_AGAINST_CLOSURE",
        "UNRESOLVED_MISSING_TIMING",
        "UNRESOLVED_SPECIAL_SESSION:extra-suffix",
        "UNRESOLVED_OTHER",
    ],
)
def test_non_allowlisted_unresolved_reasons_are_never_corroborated_even_with_bhavcopy(
    tmp_path: Path, reason: str
) -> None:
    day = date(2027, 1, 5)
    _raw_session(tmp_path, day)
    _write_payload(
        tmp_path,
        _window_payload("2027-01-04", "2027-01-06", {"2027-01-05": reason}),
    )

    retained = eligibility._retained_schedules(tmp_path)  # pyright: ignore[reportPrivateUsage]
    assert len(retained) == 1
    assert len(retained[0]) == 5
    assert retained[0][4] == frozenset({date(2027, 1, 4), date(2027, 1, 6)})
    assert retained[0][4].unresolved == frozenset({day})
    with pytest.raises(ValueError) as error:
        eligibility.nse_expected_sessions(
            tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
        )
    assert str(error.value) == ("retained NSE schedule has unresolved date 2027-01-05")


def test_uncorroborated_special_session_without_bhavcopy_fails_closed(
    tmp_path: Path,
) -> None:
    _write_payload(
        tmp_path,
        _window_payload(
            "2026-12-31",
            "2027-01-04",
            {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
        ),
    )

    with pytest.raises(ValueError) as error:
        eligibility.nse_expected_sessions(
            tmp_path, date(2026, 12, 31), date(2027, 1, 4), require_end=False
        )
    assert str(error.value) == ("retained NSE schedule has unresolved date 2027-01-01")
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 12, 31), date(2026, 12, 31), require_end=True
    ) == (date(2026, 12, 31),)


def test_uncorroborated_unresolved_is_unknown_for_non_adjacent_windows_too(
    tmp_path: Path,
) -> None:
    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-01",
            "2027-01-08",
            {
                "2027-01-05": "UNRESOLVED_MISSING_TIMING",
                "2027-01-01": "UNRESOLVED_SPECIAL_SESSION",
            },
        ),
    )
    _raw_session(tmp_path, date(2027, 1, 1))

    assert eligibility.nse_expected_sessions(
        tmp_path, date(2027, 1, 4), date(2027, 1, 4), require_end=True
    ) == (date(2027, 1, 4),)
    with pytest.raises(ValueError) as error:
        eligibility.nse_expected_sessions(
            tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
        )
    assert str(error.value) == ("retained NSE schedule has unresolved date 2027-01-05")


def test_absent_coverage_error_precedes_unresolved_error(tmp_path: Path) -> None:
    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-05",
            {"2027-01-05": "UNRESOLVED_MISSING_TIMING"},
        ),
    )

    with pytest.raises(ValueError) as error:
        eligibility.nse_expected_sessions(
            tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
        )
    assert str(error.value) == (
        "retained NSE schedule does not cover the requested range"
    )


def test_require_end_semantics_for_holiday_corroborated_and_unresolved(
    tmp_path: Path,
) -> None:
    _write_payload(
        tmp_path,
        _window_payload(
            "2026-12-31",
            "2027-01-05",
            {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
        ),
    )
    _raw_session(tmp_path, date(2027, 1, 1))

    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 12, 31), date(2027, 1, 1), require_end=True
    ) == (date(2026, 12, 31), date(2027, 1, 1))
    with pytest.raises(ValueError) as closed_end:
        eligibility.nse_expected_sessions(
            tmp_path, date(2027, 1, 1), date(2027, 1, 2), require_end=True
        )
    assert str(closed_end.value) == (
        "retained NSE schedule does not include the end session"
    )
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2027, 1, 1), date(2027, 1, 2), require_end=False
    ) == (date(2027, 1, 1),)


def test_uncorroborated_end_raises_unresolved_before_require_end(
    tmp_path: Path,
) -> None:
    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-06",
            {"2027-01-06": "UNRESOLVED_MISSING_TIMING"},
        ),
    )

    for require_end in (True, False):
        with pytest.raises(ValueError) as error:
            eligibility.nse_expected_sessions(
                tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=require_end
            )
        assert str(error.value) == (
            "retained NSE schedule has unresolved date 2027-01-06"
        )


def test_newest_revision_overwrites_session_and_unresolved_flags_together(
    tmp_path: Path,
) -> None:
    target = date(2027, 1, 5)
    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-06",
            {},
            as_of="2027-01-04T12:00:00Z",
        ),
    )
    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-06",
            {target.isoformat(): "UNRESOLVED_MISSING_TIMING"},
            as_of="2027-01-05T12:00:00Z",
        ),
    )

    with pytest.raises(ValueError) as error:
        eligibility.nse_expected_sessions(
            tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
        )
    assert str(error.value) == ("retained NSE schedule has unresolved date 2027-01-05")

    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-06",
            {target.isoformat(): "NSE_CM_HOLIDAY:Declared holiday"},
            as_of="2027-01-05T13:00:00Z",
        ),
    )
    _clear()
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
    ) == (date(2027, 1, 4), date(2027, 1, 6))

    _write_payload(
        tmp_path,
        _window_payload(
            "2027-01-04",
            "2027-01-06",
            {},
            as_of="2027-01-05T14:00:00Z",
        ),
    )
    _clear()
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2027, 1, 4), date(2027, 1, 6), require_end=False
    ) == (date(2027, 1, 4), target, date(2027, 1, 6))


def _malformed_schedule_payloads() -> list[dict[str, object]]:
    base = _window_payload("2027-01-04", "2027-01-06", {})
    sessions = [dict(item) for item in base["sessions"]]  # type: ignore[union-attr]
    closures = [dict(item) for item in base["closures"]]  # type: ignore[union-attr]
    without_target = [item for item in sessions if item["trade_date"] != "2027-01-05"]

    overlap_session_unresolved = {
        **base,
        "closures": [
            *closures,
            {"trade_date": "2027-01-05", "reason": "UNRESOLVED_SPECIAL_SESSION"},
        ],
    }
    overlap_closed_and_unresolved = {
        **base,
        "sessions": without_target,
        "closures": [
            *closures,
            {"trade_date": "2027-01-05", "reason": "NSE_CM_HOLIDAY:One"},
            {"trade_date": "2027-01-05", "reason": "UNRESOLVED_SPECIAL_SESSION"},
        ],
    }
    omitted_day = {**base, "sessions": without_target}
    empty_reason = _window_payload("2027-01-04", "2027-01-06", {"2027-01-05": ""})
    non_string_reason = {
        **base,
        "sessions": without_target,
        "closures": [{"trade_date": "2027-01-05", "reason": 123}],
    }
    basic_format_date = {
        **base,
        "sessions": without_target,
        "closures": [
            *closures,
            {"trade_date": "20270105", "reason": "NSE_CM_HOLIDAY:Basic date"},
        ],
    }
    out_of_range_date = {
        **base,
        "closures": [
            *closures,
            {"trade_date": "2027-01-07", "reason": "UNRESOLVED_SPECIAL_SESSION"},
        ],
    }
    return [
        overlap_session_unresolved,
        overlap_closed_and_unresolved,
        omitted_day,
        empty_reason,
        non_string_reason,
        basic_format_date,
        out_of_range_date,
    ]


@pytest.mark.parametrize(
    "payload",
    _malformed_schedule_payloads(),
    ids=[
        "overlap-session-unresolved",
        "overlap-closed-unresolved",
        "omitted-day",
        "empty-reason",
        "non-string-reason",
        "basic-format-date",
        "out-of-range-date",
    ],
)
def test_malformed_partition_schedule_is_skipped_whole_and_never_corroborated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
) -> None:
    _write_payload(tmp_path, payload)
    calls: list[date] = []

    def spy_published(root: Path, session: date) -> bool:
        calls.append(session)
        return True

    monkeypatch.setattr(eligibility, "nse_raw_session_published", spy_published)

    assert eligibility._retained_schedules(tmp_path) == ()  # pyright: ignore[reportPrivateUsage]
    assert calls == []


def test_tampered_schedule_digest_mismatch_still_rejected(tmp_path: Path) -> None:
    payload = _window_payload(
        "2026-12-31",
        "2027-01-04",
        {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
    )
    _write(tmp_path, name="e" * 64, raw=json.dumps(payload).encode())
    _raw_session(tmp_path, date(2027, 1, 1))

    assert eligibility._retained_schedules(tmp_path) == ()  # pyright: ignore[reportPrivateUsage]


def test_corroboration_never_reenters_retained_schedule_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _raw_session(tmp_path, date(2027, 1, 1))
    _write_payload(
        tmp_path,
        _window_payload(
            "2026-12-31",
            "2027-01-01",
            {"2027-01-01": "UNRESOLVED_SPECIAL_SESSION"},
        ),
    )
    original = eligibility._retained_schedules  # pyright: ignore[reportPrivateUsage]
    depth = 0

    def guarded(root: Path):
        nonlocal depth
        assert depth == 0, "recursive retained schedule loading"
        depth += 1
        try:
            return original(root)
        finally:
            depth -= 1

    monkeypatch.setattr(eligibility, "_retained_schedules", guarded)
    assert eligibility.nse_expected_sessions(
        tmp_path, date(2026, 12, 31), date(2027, 1, 1), require_end=True
    ) == (date(2026, 12, 31), date(2027, 1, 1))
