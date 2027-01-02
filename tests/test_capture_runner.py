"""Composite capture writes both stores per cohort and independently."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast

import pytest

from swing_trading_ai_assistant.market_data.historical_nifty_universe import (
    build_historic_nifty_universe,
    retain_historic_nifty_universe,
)

_ROOT = Path(__file__).parents[1]
SCRIPT = _ROOT / "scripts" / "capture_provider_data.sh"
_PLANNER_SPEC = importlib.util.spec_from_file_location(
    "capture_adjusted_cohorts",
    _ROOT / "scripts" / "capture_adjusted_cohorts.py",
)
assert _PLANNER_SPEC is not None and _PLANNER_SPEC.loader is not None
planner = importlib.util.module_from_spec(_PLANNER_SPEC)
_PLANNER_SPEC.loader.exec_module(planner)
STAMP = "2026-11-14"
STAGE_START = "2026-10-01"
_NIFTY50 = tuple(f"A{index:03d}" for index in range(50))
_NIFTYNEXT50 = tuple(f"B{index:03d}" for index in range(50))
_NIFTY100 = _NIFTY50 + _NIFTYNEXT50
_NIFTY200 = _NIFTY100 + tuple(f"C{index:03d}" for index in range(100))
_URLS = {
    "nifty50": "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
    "niftynext50": (
        "https://nsearchives.nseindia.com/content/indices/ind_niftynext50list.csv"
    ),
    "nifty100": "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv",
    "nifty200": "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv",
}


def _csv(symbols: tuple[str, ...], *, isin_base: int) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(("Company Name", "Industry", "Symbol", "Series", "ISIN Code"))
    for offset, symbol in enumerate(symbols):
        writer.writerow(
            (
                f"Company {symbol}",
                "Industry",
                symbol,
                "EQ",
                f"INE{isin_base + offset:09d}",
            )
        )
    return buffer.getvalue().encode()


def _governed_snapshot(store: Path) -> None:
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    store.chmod(0o700)
    universe = build_historic_nifty_universe(
        _csv(_NIFTY50, isin_base=0),
        _csv(_NIFTYNEXT50, isin_base=50),
        _csv(_NIFTY100, isin_base=0),
        _csv(_NIFTY200, isin_base=0),
        window_start=date(2026, 1, 1),
        window_end=date(2026, 12, 31),
        nifty50_source_url=_URLS["nifty50"],
        niftynext50_source_url=_URLS["niftynext50"],
        nifty100_source_url=_URLS["nifty100"],
        nifty200_source_url=_URLS["nifty200"],
        retrieved_at=datetime(2026, 11, 14, tzinfo=UTC),
    )
    retain_historic_nifty_universe(store, universe)


def _member_keys() -> tuple[tuple[str, str], ...]:
    return tuple((f"INE{index:09d}", symbol) for index, symbol in enumerate(_NIFTY200))


def _key(index: int) -> str:
    isin, symbol = _member_keys()[index]
    return f"{isin}:NSE:{symbol}"


def _cohort_keys(index: int) -> tuple[str, ...]:
    return tuple(_key(position) for position in range(index * 100, (index + 1) * 100))


def _identity_columns(keys: tuple[str, ...]) -> dict[str, list[str]]:
    return {
        "isin": [key.split(":")[0] for key in keys],
        "exchange": [key.split(":")[1] for key in keys],
        "symbol": [key.split(":")[2] for key in keys],
    }


def _adjusted(
    store: Path,
    keys: tuple[str, ...],
    session: str,
    *,
    provider: str = "bharatstock",
) -> None:
    """Write the production adjusted schema: separate identity columns."""
    import pyarrow as pa  # noqa: PLC0415 - test-only optional dependency
    import pyarrow.parquet as pq  # noqa: PLC0415

    identity = hashlib.sha256(",".join(keys).encode()).hexdigest()
    directory = (
        store / "adjusted_daily" / f"provider={provider}" / f"request={identity}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                **_identity_columns(keys),
                "session": pa.array(
                    [date.fromisoformat(session)] * len(keys), type=pa.date32()
                ),
                "open": [100.0] * len(keys),
                "high": [101.0] * len(keys),
                "low": [99.0] * len(keys),
                "close": [100.5] * len(keys),
                "volume": [1000] * len(keys),
            }
        ),
        directory / "data.parquet",
    )


def _adjusted_sessions(
    store: Path,
    keys: tuple[str, ...],
    sessions: tuple[str, ...],
    *,
    provider: str = "bharatstock",
) -> None:
    """Write one adjusted dataset covering several sessions per instrument."""
    import pyarrow as pa  # noqa: PLC0415 - test-only optional dependency
    import pyarrow.parquet as pq  # noqa: PLC0415

    identity = hashlib.sha256(
        (",".join(keys) + "|" + ",".join(sessions)).encode()
    ).hexdigest()
    directory = (
        store / "adjusted_daily" / f"provider={provider}" / f"request={identity}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    session_dates = [date.fromisoformat(session) for session in sessions]
    row_count = len(keys) * len(session_dates)
    identity_columns = _identity_columns(keys)
    pq.write_table(
        pa.table(
            {
                "isin": identity_columns["isin"] * len(session_dates),
                "exchange": identity_columns["exchange"] * len(session_dates),
                "symbol": identity_columns["symbol"] * len(session_dates),
                "session": pa.array(
                    [session for session in session_dates for _ in keys],
                    type=pa.date32(),
                ),
                "open": [100.0] * row_count,
                "high": [101.0] * row_count,
                "low": [99.0] * row_count,
                "close": [100.5] * row_count,
                "volume": [1000] * row_count,
            }
        ),
        directory / "data.parquet",
    )


def _retain_schedule(
    store: Path,
    sessions: tuple[str, ...],
    *,
    covered_from: str = "2026-10-01",
    covered_to: str = "2026-11-14",
) -> None:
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
    payload = {
        "as_of": "2026-11-14T00:00:00Z",
        "closures": closures,
        "covered_from": covered_from,
        "covered_to": covered_to,
        "schema_version": 3,
        "sessions": [{"trade_date": session} for session in sessions],
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "a" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    directory = store / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{digest}.json").write_bytes(raw)


def _raw_script(
    path: Path,
    *,
    status: str = "COMPLETE",
    exit_code: int = 0,
    failed: int = 0,
    remaining_pending: int = 0,
    requests_used: int = 101,
    configured_max: int = 2400,
    latest_session: str = "2026-11-13",
) -> None:
    complete = status == "COMPLETE"
    payload = {
        "schema": "raw-session-capture@v1",
        "status": status,
        "members": 200,
        "completed": 200 if complete else 199,
        "skipped": 0,
        "failed": failed,
        "failed_isins": [] if failed == 0 else ["INE000000000"],
        "requests_used": requests_used,
        "requests_configured_max": configured_max,
        "no_newer_session": 1,
        "requests_configured_max_basis": (
            "MAX_REQUESTS_PER_MEMBER * PER_MEMBER_ATTEMPTS * symbols_considered"
        ),
        "max_requests_per_member": 8,
        "sessions_written": 101,
        "latest_session": latest_session,
        "remaining_pending": remaining_pending,
        "start": STAGE_START,
        "end": STAMP,
        "universe": {
            "path": "universe.json",
            "sha256": "f" * 64,
            "schema": "retained-nifty-universe@v3",
            "members": 200,
        },
        "universe_snapshot": "universe.json",
        "universe_snapshot_sha256": "f" * 64,
        "runtime": {"path": str(path), "sha256": "e" * 64, "python": "3.14.0"},
        "started_at": "2026-11-14T14:40:00Z",
        "completed_at": "2026-11-14T14:45:00Z",
        "symbols": {
            "S0": {"status": "FAILED" if failed else "COMPLETE", "requests_used": 1},
            "S1": {"status": "SKIPPED", "requests_used": 0},
            "S2": {"status": "NO_NEWER_SESSION", "requests_used": 1},
        },
    }
    path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"print(json.dumps({payload!r}))\n"
        f"raise SystemExit({exit_code})\n"
    )
    path.chmod(0o755)


_DOWNLOADER = """#!{python}
import json
import os
import sys
from datetime import date

args = sys.argv[1:]
instruments = [args[index + 1] for index, value in enumerate(args) if value == "--instrument"]
end = [args[index + 1] for index, value in enumerate(args) if value == "--end"][0]
root = [args[index + 1] for index, value in enumerate(args) if value == "--storage-root"][0]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as handle:
    handle.write(" ".join(args) + "\\n")
count_path = os.environ["STUB_COUNT"]
count = int(open(count_path, encoding="utf-8").read()) if os.path.exists(count_path) else 0
count += 1
open(count_path, "w", encoding="utf-8").write(str(count))
limit = int(os.environ.get("STUB_WRITE_LIMIT", "0"))
written = instruments[:limit] if limit else instruments
if os.environ.get("STUB_WRITE", "1") == "1" and written:
    import pyarrow as pa
    import pyarrow.parquet as pq

    directory = os.path.join(
        root,
        "adjusted_daily",
        "provider=bharatstock",
        "request=" + format(count, "064d"),
    )
    os.makedirs(directory, exist_ok=True)
    parts = [value.split(":") for value in written]
    pq.write_table(
        pa.table(
            {{
                "isin": [part[0] for part in parts],
                "exchange": [part[1] for part in parts],
                "symbol": [part[2] for part in parts],
                "session": pa.array(
                    [date.fromisoformat(end)] * len(written), type=pa.date32()
                ),
                "open": [100.0] * len(written),
                "high": [101.0] * len(written),
                "low": [95.0] * len(written),
                "close": [99.0] * len(written),
                "volume": [1000] * len(written),
            }}
        ),
        os.path.join(directory, "data.parquet"),
    )
if {exit_code} == 0 and os.environ.get("STUB_EMPTY", "0") != "1":
    print(
        json.dumps(
            {{
                "outcome": "INSERTED",
                "provider_requests_used": {requests},
            }}
        )
    )
message = os.environ.get("STUB_FAIL_MESSAGE", "")
if message:
    sys.stderr.write("download failed: " + message + "\\n")
raise SystemExit(int(os.environ.get("STUB_EXIT", "{exit_code}")))
"""


def _downloader(
    path: Path,
    *,
    provider_requests: int = 4,
    exit_code: int = 0,
) -> None:
    path.write_text(
        _DOWNLOADER.format(
            python=sys.executable,
            requests=provider_requests,
            exit_code=exit_code,
        )
    )
    path.chmod(0o755)


def _doppler(path: Path) -> None:
    path.write_text(
        "#!/usr/bin/env bash\n"
        'while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do shift; done\n'
        "shift\n"
        'exec "$@"\n'
    )
    path.chmod(0o755)


def _run(
    root: Path,
    raw: Path,
    downloader: Path,
    doppler: Path,
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ | {
        "SWING_REPO": str(SCRIPT.parents[1]),
        "SWING_SCAN_UNIVERSE": "nifty200",
        "SWING_STORAGE_ROOT": str(root / "store"),
        "SWING_LOG_DIR": str(root / "log"),
        "SWING_DATE_OVERRIDE": STAMP,
        "SWING_CAPTURE_START": STAGE_START,
        "SWING_CAPTURE_PYTHON": sys.executable,
        "SWING_CAPTURE_RAW_SCRIPT": str(raw),
        "SWING_CAPTURE_DOWNLOADER": str(downloader),
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(root / "calls.log"),
        "STUB_COUNT": str(root / "calls.count"),
    }
    if extra_env:
        env |= extra_env
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )


def _calls(root: Path) -> list[str]:
    path = root / "calls.log"
    return path.read_text().splitlines() if path.exists() else []


def _receipt(root: Path) -> dict[str, object]:
    return json.loads((root / "log" / f"capture-{STAMP}.json").read_text())


def _fixture(
    tmp_path: Path,
) -> tuple[Path, Path, Path]:
    _governed_snapshot(tmp_path / "store")
    raw = tmp_path / "raw.py"
    downloader = tmp_path / "downloader"
    doppler = tmp_path / "doppler"
    _raw_script(raw)
    _downloader(downloader)
    _doppler(doppler)
    return raw, downloader, doppler


def test_one_current_cohort_and_one_partially_stale_cohort(
    tmp_path: Path,
) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)
    # The second cohort is mixed: ten instruments are current, ninety are not.
    _adjusted(tmp_path / "store", _cohort_keys(1)[:10], STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1)[10:], "2026-11-10")

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 0, result.stderr
    calls = _calls(tmp_path)
    assert len(calls) == 1
    call = calls[0]
    # Only the stale cohort's missing members are requested, from the range
    # after its oldest missing instrument's retained session.
    assert call.count("--instrument") == 90
    assert all(key not in call for key in _cohort_keys(0))
    assert all(key not in call for key in _cohort_keys(1)[:10])
    assert all(key in call for key in _cohort_keys(1)[10:])
    assert "--start 2026-11-11" in call
    receipt = _receipt(tmp_path)
    adjusted = cast(dict[str, object], receipt["adjusted"])
    cohorts = cast(list[dict[str, object]], adjusted["cohorts"])
    assert cohorts[0]["status"] == "SKIPPED"
    assert cohorts[0]["start"] is None
    assert cohorts[1]["status"] == "COMPLETE"
    assert cohorts[1]["missing"] == 90
    assert cohorts[1]["oldest_missing"] == _cohort_keys(1)[10]
    assert cohorts[1]["missing_after_batch"] == 0
    assert receipt["status"] == "COMPLETE"
    # A second run has both cohorts current and makes no downloader call.
    result = _run(tmp_path, raw, downloader, doppler)
    assert result.returncode == 0, result.stderr
    assert len(_calls(tmp_path)) == 1
    again = _receipt(tmp_path)
    assert again["status"] == "COMPLETE"
    assert cast(dict[str, object], again["adjusted"])["status"] == "SKIPPED"
    assert cast(dict[str, object], again["adjusted"])["cohorts_skipped"] == 2


def test_partial_cohort_batch_is_incomplete_and_rerun_requests_only_missing(
    tmp_path: Path,
) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1), "2026-11-10")

    first = _run(
        tmp_path,
        raw,
        downloader,
        doppler,
        extra_env={"STUB_WRITE_LIMIT": "10"},
    )

    assert first.returncode == 1
    receipt = _receipt(tmp_path)
    assert receipt["status"] == "INCOMPLETE"
    adjusted = cast(dict[str, object], receipt["adjusted"])
    assert adjusted["status"] == "INCOMPLETE"
    cohorts = cast(list[dict[str, object]], adjusted["cohorts"])
    assert cohorts[1]["status"] == "INCOMPLETE"
    assert cohorts[1]["error"] == "COHORT_INCOMPLETE_AFTER_BATCH"
    assert cohorts[1]["missing_after_batch"] == 90
    assert "--start 2026-11-11" in _calls(tmp_path)[0]

    second = _run(tmp_path, raw, downloader, doppler)

    assert second.returncode == 0, second.stderr
    calls = _calls(tmp_path)
    assert len(calls) == 2
    second_call = calls[1]
    assert second_call.count("--instrument") == 90
    for key in _cohort_keys(1)[:10]:
        assert key not in second_call
    after = _receipt(tmp_path)
    assert after["status"] == "COMPLETE"
    assert cast(dict[str, object], after["adjusted"])["status"] == "COMPLETE"


def test_all_cohorts_current_make_no_downloader_call(tmp_path: Path) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1), STAMP)

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 0, result.stderr
    assert _calls(tmp_path) == []
    receipt = _receipt(tmp_path)
    adjusted = cast(dict[str, object], receipt["adjusted"])
    assert adjusted["status"] == "SKIPPED"
    assert adjusted["cohorts_skipped"] == 2
    assert adjusted["instruments_submitted"] == 0
    assert adjusted["provider_requests_used"] == 0
    assert adjusted["provider_request_budget"] == 0
    assert receipt["status"] == "COMPLETE"


def test_quota_labels_requests_and_instruments_separately(tmp_path: Path) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 0, result.stderr
    receipt = _receipt(tmp_path)
    assert "requests_used" not in receipt
    quota = cast(dict[str, dict[str, object]], receipt["quota"])
    assert quota["raw"]["provider_requests_used"] == 101
    assert quota["raw"]["basis"] == "PROVIDER_REQUESTS_INCLUDING_FAILED_ATTEMPTS"
    assert quota["adjusted"]["provider_requests_used"] == 4
    assert quota["adjusted"]["provider_requests_complete"] is True
    assert quota["adjusted"]["provider_request_budget"] == 2000
    assert quota["adjusted"]["instruments_submitted"] == 100
    assert quota["adjusted"]["basis"] == "DOWNLOADER_CLI_RECEIPT"
    adjusted = cast(dict[str, object], receipt["adjusted"])
    assert "requests_used" not in adjusted
    raw_stage = cast(
        dict[str, object], cast(dict[str, object], receipt["stages"])["raw"]
    )
    assert raw_stage["no_newer_session"] == 1
    assert receipt["symbols_no_newer_session"] == 1
    runtime = cast(dict[str, object], receipt["runtime"])
    adjusted_runtime = cast(dict[str, object], runtime["adjusted"])
    planner_runtime = cast(dict[str, object], adjusted_runtime["planner"])
    downloader_runtime = cast(dict[str, object], adjusted_runtime["downloader"])
    assert (
        planner_runtime["sha256"]
        == hashlib.sha256(
            (_ROOT / "scripts" / "capture_adjusted_cohorts.py").read_bytes()
        ).hexdigest()
    )
    assert (
        downloader_runtime["sha256"]
        == hashlib.sha256(
            (_ROOT / "src" / "equity_data_downloader" / "core.py").read_bytes()
        ).hexdigest()
    )


def test_raw_failure_is_an_incomplete_nonzero_receipt(tmp_path: Path) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _raw_script(raw, status="INCOMPLETE", exit_code=1, failed=1, remaining_pending=1)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1), STAMP)

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 1
    receipt = _receipt(tmp_path)
    assert receipt["status"] == "INCOMPLETE"
    assert receipt["failed"] == 1
    assert receipt["remaining_pending"] == 1
    assert receipt["failed_isins"] == ["INE000000000"]
    assert cast(dict[str, object], receipt["adjusted"])["status"] == "SKIPPED"


def test_adjusted_failure_preserves_raw_and_fails_the_receipt(
    tmp_path: Path,
) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _downloader(downloader, exit_code=1)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1), "2026-11-10")

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 1
    receipt = _receipt(tmp_path)
    assert receipt["status"] == "INCOMPLETE"
    assert cast(dict[str, object], receipt["sessions"])["status"] == "COMPLETE"
    assert (tmp_path / "log" / f"capture-sessions-{STAMP}.json").is_file()
    adjusted = cast(dict[str, object], receipt["adjusted"])
    assert adjusted["status"] == "INCOMPLETE"
    assert adjusted["provider_requests_used"] is None
    assert adjusted["provider_requests_complete"] is False
    cohorts = cast(list[dict[str, object]], adjusted["cohorts"])
    assert cohorts[1]["batch_exit_code"] == 1
    assert cohorts[1]["error"] == "COHORT_BATCH_FAILED"


def test_invalid_universe_snapshot_fails_before_any_provider_call(
    tmp_path: Path,
) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    snapshot = tmp_path / "store" / "universe_snapshots" / "nifty-universe-v3.json"
    payload = json.loads(snapshot.read_text())
    payload["schema"] = "retained-nifty-universe@v2"
    snapshot.write_text(json.dumps(payload))

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 2
    assert "capture_invalid" in result.stderr
    assert _calls(tmp_path) == []
    assert not (tmp_path / "log" / f"capture-{STAMP}.json").exists()


def test_planner_reads_the_production_identity_columns(tmp_path: Path) -> None:
    """The retained store stores bare symbols plus isin/exchange, not keys."""
    _governed_snapshot(tmp_path / "store")
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)

    retained = planner.retained_sessions(tmp_path / "store")

    assert retained[_key(0)] == date.fromisoformat(STAMP)
    # A bare symbol is not a universe key on its own.
    assert "C000" not in retained
    value = planner.plan(
        tmp_path / "store",
        date.fromisoformat(STAMP),
        date.fromisoformat(STAGE_START),
    )
    cohorts = cast(list[dict[str, object]], value["cohorts"])
    assert cohorts[0]["status"] == "SKIPPED"
    assert cohorts[1]["status"] == "PENDING"
    assert (
        cast(dict[str, object], value["runtime"])["sha256"]
        == hashlib.sha256(
            (_ROOT / "scripts" / "capture_adjusted_cohorts.py").read_bytes()
        ).hexdigest()
    )


def test_mixed_age_cohort_uses_the_oldest_missing_start(tmp_path: Path) -> None:
    """Only missing members ship; the bounded overlap re-fetch is explicit."""
    raw, downloader, doppler = _fixture(tmp_path)
    _adjusted(tmp_path / "store", _cohort_keys(0), STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1)[:10], STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(1)[10:15], "2026-11-12")
    _adjusted(tmp_path / "store", _cohort_keys(1)[15:], "2026-11-10")

    result = _run(tmp_path, raw, downloader, doppler)

    assert result.returncode == 0, result.stderr
    calls = _calls(tmp_path)
    assert len(calls) == 1
    call = calls[0]
    # The oldest missing member is 2026-11-10, so the cohort request starts at
    # 2026-11-11 for every missing member, including the five newer at
    # 2026-11-12 (bounded overlap re-fetch, never the full stage window).
    assert "--start 2026-11-11" in call
    assert call.count("--instrument") == 90
    assert _cohort_keys(1)[10] in call
    assert _cohort_keys(1)[15] in call
    receipt = _receipt(tmp_path)
    adjusted = cast(dict[str, object], receipt["adjusted"])
    cohorts = cast(list[dict[str, object]], adjusted["cohorts"])
    assert cohorts[1]["start"] == "2026-11-11"
    assert cast(dict[str, object], adjusted["range"])["start"] == "2026-11-11"


def test_adjusted_no_newer_session_is_a_typed_noop(tmp_path: Path) -> None:
    """A stamp with no published session is a no-op, not a data failure."""
    raw, downloader, doppler = _fixture(tmp_path)
    # Every member already has the previous session; the stamp is a non-trading
    # day, so the only requested session (the stamp itself) returns no rows.
    _adjusted(tmp_path / "store", _cohort_keys(0), "2026-11-13")
    _adjusted(tmp_path / "store", _cohort_keys(1), "2026-11-13")

    result = _run(
        tmp_path,
        raw,
        downloader,
        doppler,
        extra_env={
            "STUB_WRITE": "0",
            "STUB_EXIT": "1",
            "STUB_FAIL_MESSAGE": (
                "provider returned no valid requested member history"
            ),
        },
    )

    assert result.returncode == 0, result.stderr
    receipt = _receipt(tmp_path)
    assert receipt["status"] == "COMPLETE"
    adjusted = cast(dict[str, object], receipt["adjusted"])
    assert adjusted["status"] == "COMPLETE"
    assert adjusted["cohorts_no_newer_session"] == 2
    assert adjusted["cohorts_incomplete"] == 0
    cohorts = cast(list[dict[str, object]], adjusted["cohorts"])
    assert all(cohort["status"] == "NO_NEWER_SESSION" for cohort in cohorts)
    assert all(cohort["error"] is None for cohort in cohorts)
    assert all(cohort["missing_after_batch"] == 100 for cohort in cohorts)


def test_adjusted_failure_with_an_older_gap_is_not_a_noop(tmp_path: Path) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    _adjusted(tmp_path / "store", _cohort_keys(0), "2026-11-12")

    result = _run(
        tmp_path,
        raw,
        downloader,
        doppler,
        extra_env={
            "STUB_WRITE": "0",
            "STUB_EXIT": "1",
            "STUB_FAIL_MESSAGE": (
                "provider returned no valid requested member history"
            ),
        },
    )

    assert result.returncode == 1
    adjusted = cast(dict[str, object], _receipt(tmp_path)["adjusted"])
    assert adjusted["status"] == "INCOMPLETE"
    cohorts = cast(list[dict[str, object]], adjusted["cohorts"])
    # Cohort 0 starts at 2026-11-13 (older gap), not the stamp: a real failure.
    assert cohorts[0]["status"] == "INCOMPLETE"
    assert cohorts[0]["batch_exit_code"] == 1


def test_no_newer_noop_requires_the_raw_stage_to_see_no_stamp_session(
    tmp_path: Path,
) -> None:
    """A failed raw stage must not let a provider outage look like a no-op."""
    raw, downloader, doppler = _fixture(tmp_path)
    _raw_script(raw, latest_session=STAMP)
    _adjusted(tmp_path / "store", _cohort_keys(0), "2026-11-13")
    _adjusted(tmp_path / "store", _cohort_keys(1), "2026-11-13")

    result = _run(
        tmp_path,
        raw,
        downloader,
        doppler,
        extra_env={
            "STUB_WRITE": "0",
            "STUB_EXIT": "1",
            "STUB_FAIL_MESSAGE": (
                "provider returned no valid requested member history"
            ),
        },
    )

    assert result.returncode == 1
    adjusted = cast(dict[str, object], _receipt(tmp_path)["adjusted"])
    assert adjusted["status"] == "INCOMPLETE"
    assert adjusted["cohorts_no_newer_session"] == 0


def test_nse_planner_detects_a_middle_session_gap(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _governed_snapshot(store)
    sessions = ("2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14")
    _retain_schedule(store, sessions)
    keys = _cohort_keys(0) + _cohort_keys(1)
    gap_key = keys[0]
    complete_sessions = ("2026-11-11", "2026-11-12", "2026-11-14")
    _adjusted_sessions(store, keys, complete_sessions, provider="nse-bhavcopy")
    present = tuple(key for key in keys if key != gap_key)
    _adjusted_sessions(store, present, ("2026-11-13",), provider="nse-bhavcopy")

    value = planner.plan(
        store,
        date.fromisoformat(STAMP),
        date.fromisoformat(STAGE_START),
        provider="nse-bhavcopy",
    )

    cohorts = cast(list[dict[str, object]], value["cohorts"])
    assert cohorts[0]["status"] == "PENDING"
    assert cohorts[0]["missing"] == [gap_key]
    assert cohorts[0]["start"] == "2026-11-13"
    assert cohorts[1]["status"] == "SKIPPED"
    verified = planner.verify(
        store,
        date.fromisoformat(STAMP),
        0,
        provider="nse-bhavcopy",
        start=date.fromisoformat("2026-11-13"),
    )
    assert verified["status"] == "INCOMPLETE"
    assert verified["missing"] == [gap_key]


def test_verified_member_absence_is_not_requested_as_an_adjusted_print():
    absent = date(2026, 12, 8)
    ambiguous = date(2026, 12, 9)
    present = date(2026, 12, 10)
    unverified = date(2026, 12, 11)
    isin = "INE002A01018"
    key = f"{isin}:NSE:RELIANCE"
    records = {
        absent: (frozenset({("INE009A01021", "INFY")}), frozenset()),
        ambiguous: (frozenset(), frozenset({isin})),
        present: (frozenset({(isin, "RELIANCE")}), frozenset()),
    }
    expected = (absent, ambiguous, present, unverified)
    missing, starts = planner._nse_missing((key,), {key: {present}}, expected, records)
    assert missing == [key]
    assert starts == {key: ambiguous}
    assert planner._nse_missing((key,), {key: {ambiguous, present}}, expected, records)[
        1
    ] == {key: unverified}


def _window_schedule_with_unresolved(
    store: Path, unresolved_day: str, reason: str
) -> None:
    start = date.fromisoformat(STAGE_START)
    end = date.fromisoformat(STAMP)
    sessions: list[dict[str, str]] = []
    closures: list[dict[str, str]] = []
    ordinal = start.toordinal()
    while ordinal <= end.toordinal():
        day = date.fromordinal(ordinal)
        label = day.isoformat()
        if label == unresolved_day:
            closures.append({"trade_date": label, "reason": reason})
        elif day.weekday() < 5:
            sessions.append({"trade_date": label})
        else:
            closures.append({"trade_date": label, "reason": "WEEKEND"})
        ordinal += 1
    payload = {
        "as_of": "2026-11-14T00:00:00Z",
        "closures": closures,
        "covered_from": STAGE_START,
        "covered_to": STAMP,
        "schema_version": 3,
        "sessions": sessions,
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "a" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    directory = store / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{digest}.json").write_bytes(raw)


def _official_bhavcopy_zip(session: date) -> bytes:
    import zipfile  # noqa: PLC0415 - test fixture only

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


def _retain_raw_bhavcopy(store: Path, session: date) -> None:
    directory = (
        store
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    body = _official_bhavcopy_zip(session)
    sha = hashlib.sha256(body).hexdigest()
    (directory / f"{sha}.zip").write_bytes(body)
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


def test_adjusted_plan_cli_exit_codes_for_value_key_and_unexpected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "store"
    root.mkdir()
    base_args = [
        "plan",
        "--storage-root",
        str(root),
        "--stamp",
        STAMP,
        "--stage-start",
        STAGE_START,
    ]

    # Real deterministic ValueError: stage start after stamp.
    code = planner.main(
        [
            "plan",
            "--storage-root",
            str(root),
            "--stamp",
            STAGE_START,
            "--stage-start",
            STAMP,
        ]
    )
    assert code == 2
    assert capsys.readouterr().err.startswith("capture_invalid: ")

    def raise_key(*_args: object, **_kwargs: object) -> object:
        raise KeyError("universe")

    monkeypatch.setattr(planner, "plan", raise_key)
    assert planner.main(base_args) == 2
    assert capsys.readouterr().err.startswith("capture_invalid: ")

    def raise_runtime(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("unexpected planner failure")

    monkeypatch.setattr(planner, "plan", raise_runtime)
    with pytest.raises(RuntimeError, match="unexpected planner failure"):
        planner.main(base_args)

    # Non-plan KeyError behavior is unchanged (not converted to exit 2).
    monkeypatch.setattr(planner, "verify", raise_key)
    with pytest.raises(KeyError):
        planner.main(
            [
                "verify",
                "--storage-root",
                str(root),
                "--stamp",
                STAMP,
                "--cohort-index",
                "0",
            ]
        )


def test_real_adjusted_plan_cli_exits_2_on_uncorroborated_and_0_on_corroborated(
    tmp_path: Path,
) -> None:
    store = tmp_path / "store"
    _governed_snapshot(store)
    _window_schedule_with_unresolved(store, "2026-11-13", "UNRESOLVED_SPECIAL_SESSION")
    script = _ROOT / "scripts" / "capture_adjusted_cohorts.py"
    env = os.environ | {"PYTHONPATH": str(_ROOT / "src")}

    failed = subprocess.run(  # noqa: S603 - trusted repository script
        [
            sys.executable,
            str(script),
            "plan",
            "--storage-root",
            str(store),
            "--stamp",
            STAMP,
            "--stage-start",
            STAGE_START,
            "--provider",
            "nse-bhavcopy",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert failed.returncode == 2, failed.stderr
    assert failed.stderr.startswith("capture_invalid: "), failed.stderr

    _retain_raw_bhavcopy(store, date(2026, 11, 13))
    eligibility_cache_clear()
    passed = subprocess.run(  # noqa: S603 - trusted repository script
        [
            sys.executable,
            str(script),
            "plan",
            "--storage-root",
            str(store),
            "--stamp",
            STAMP,
            "--stage-start",
            STAGE_START,
            "--provider",
            "nse-bhavcopy",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert passed.returncode == 0, passed.stderr
    payload = json.loads(passed.stdout)
    assert payload["schema"] == "adjusted-cohort-plan@v1"
    assert payload["status"] in {"PENDING", "SKIPPED"}


def eligibility_cache_clear() -> None:
    from swing_trading_ai_assistant.market_data import (  # noqa: PLC0415
        stock_eligibility_v3,
    )

    stock_eligibility_v3._compose_expected_sessions.cache_clear()  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("plan_exit", "expected_capture_exit"),
    [(2, 65), (1, 1)],
)
def test_capture_runner_maps_plan_exit_2_to_nonretryable_65_only(
    tmp_path: Path, plan_exit: int, expected_capture_exit: int
) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    stub_planner = tmp_path / "stub_adjusted_cohorts.py"
    stub_planner.write_text(
        "import os, sys\n"
        "if sys.argv[1] == 'members':\n"
        "    real = os.environ['REAL_PLANNER']\n"
        "    os.execv(sys.executable, [sys.executable, real, *sys.argv[1:]])\n"
        "if sys.argv[1] == 'plan':\n"
        "    code = int(os.environ['STUB_PLAN_CODE'])\n"
        "    if code == 2:\n"
        "        sys.stderr.write('capture_invalid: synthetic invalid plan\\n')\n"
        "    else:\n"
        "        sys.stderr.write('transient planner failure\\n')\n"
        "    raise SystemExit(code)\n"
        "raise SystemExit(1)\n"
    )

    result = _run(
        tmp_path,
        raw,
        downloader,
        doppler,
        extra_env={
            "SWING_CAPTURE_ADJUSTED_SCRIPT": str(stub_planner),
            "REAL_PLANNER": str(_ROOT / "scripts" / "capture_adjusted_cohorts.py"),
            "STUB_PLAN_CODE": str(plan_exit),
        },
    )

    assert result.returncode == expected_capture_exit, (
        result.stdout,
        result.stderr,
    )
    receipt = _receipt(tmp_path)
    assert receipt["schema"] == "provider-capture@v3"
    assert receipt["status"] == "INCOMPLETE"
    adjusted = cast(dict[str, object], receipt["adjusted"])
    assert adjusted["status"] == "INCOMPLETE"
    assert adjusted["error"] == "ADJUSTED_PLAN_FAILED"
    stage = json.loads(
        (tmp_path / "log" / f"capture-adjusted-stage-{STAMP}.json").read_text()
    )
    assert stage["schema"] == "adjusted-capture-stage@v2"
    assert stage["error"] == "ADJUSTED_PLAN_FAILED"
    assert _calls(tmp_path) == []
    assert "plan_error_code" not in receipt
    assert "plan_error_code" not in stage


def test_capture_runner_real_uncorroborated_plan_exits_65_without_downloader(
    tmp_path: Path,
) -> None:
    raw, downloader, doppler = _fixture(tmp_path)
    store = tmp_path / "store"
    _window_schedule_with_unresolved(store, "2026-11-13", "UNRESOLVED_MISSING_TIMING")
    calendar_stub = tmp_path / "retain_calendar_stub.py"
    calendar_stub.write_text("print('{}')\n")
    eligibility_cache_clear()

    result = _run(
        tmp_path,
        raw,
        downloader,
        doppler,
        extra_env={
            "SWING_CAPTURE_PROVIDER": "nse-bhavcopy",
            "SWING_CAPTURE_CALENDAR_SCRIPT": str(calendar_stub),
        },
    )

    assert result.returncode == 65, (result.stdout, result.stderr)
    receipt = _receipt(tmp_path)
    assert receipt["status"] == "INCOMPLETE"
    assert cast(dict[str, object], receipt["adjusted"])["error"] == (
        "ADJUSTED_PLAN_FAILED"
    )
    adj_err = (tmp_path / "log" / f"capture-adjusted-{STAMP}.err").read_text()
    assert "capture_invalid: retained NSE schedule has unresolved date" in adj_err
    assert "2026-11-13" in adj_err
    assert _calls(tmp_path) == []
