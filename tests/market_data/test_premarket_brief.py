from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from swing_trading_ai_assistant.historical_evaluation import strategy_report as sr
from swing_trading_ai_assistant.market_data.cli import main
from swing_trading_ai_assistant.market_data.premarket_brief import (
    SCHEMA,
    PremarketInvalidRequest,
    _bar_directions,
    _calendar_decision,
    _corporate_actions,
    _direction_row,
    _event_notices,
    _load_analysis,
    _load_benchmark,
    _load_breadth,
    _load_calendar,
    _load_lifecycle,
    _load_report,
    _load_scan,
    _prior_trading_session,
    _read_bar_table,
    _read_bytes,
    _read_json,
    _read_watchlist,
    build_premarket_brief,
    write_premarket_brief,
)

SCAN_IDENTITY = "a" * 64
REPORT_IDENTITY = "b" * 64


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    path.chmod(0o600)


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    root.mkdir()
    root.chmod(0o700)
    (root / "daily-scan").mkdir()
    return root


def _calendar(root: Path, *, closed: bool = False) -> None:
    _write(
        root / "calendar-schedules" / "sha256" / "calendar.json",
        {
            "covered_from": "2026-11-01",
            "covered_to": "2026-12-31",
            "as_of": "2026-11-30T12:00:00Z",
            "closures": [{"trade_date": "2026-12-01"}] if closed else [],
            "sessions": [
                {"trade_date": "2026-11-27"},
                {"trade_date": "2026-11-30"},
                {"trade_date": "2026-12-01"},
            ],
        },
    )


def _artifacts(root: Path, session: str = "2026-11-30") -> None:
    daily = root / "daily-scan"
    _write(
        daily / f"scan-{session}.json",
        {
            "schema": "scan-decision-evidence-envelope@v1",
            "scan": {
                "schema": "swing-trade-scan@v3",
                "result_identity_sha256": SCAN_IDENTITY,
                "runtime_code_identity_sha256": "c" * 64,
                "scan_timestamp": f"{session}T15:00:00Z",
                "universe_type": "NIFTY_200",
                "total_stocks_scanned": 200,
                "candidate_count": 2,
                "eligible_count": 115,
                "ineligible_count": 56,
                "unknown_count": 29,
                "market_regime": {"regime": "RANGE_OR_TRANSITION"},
                "benchmark_median_return_20d": "+9.80%",
            },
        },
    )
    _write(
        daily / f"analysis-{session}.json",
        {
            "schema": "swing-analysis@v2",
            "latest_session": session,
            "scan_result_identity_sha256": SCAN_IDENTITY,
            "report_identity_sha256": REPORT_IDENTITY,
            "members": [
                {
                    "symbol": "AAA",
                    "policy": {"outcome": "NOT_QUALIFIED"},
                    "research_tier": {"tier": "RESEARCH_WATCH"},
                },
                {
                    "symbol": "BBB",
                    "policy": {"outcome": "WATCH"},
                    "research_tier": {"tier": "RESEARCH_QUALIFIED"},
                },
            ],
            "policy": {
                "schema": "swing-analysis-policy@v1",
                "outcome_counts": {"NOT_QUALIFIED": 2},
            },
            "research_tier": {
                "schema": "swing-analysis-research-tier@v1",
                "tier_counts": {"RESEARCH_WATCH": 1},
            },
        },
    )
    (daily / f"report-{session}.md").write_text("# report\n", encoding="utf-8")
    _write(
        daily / f"breadth-{session}.json",
        {
            "schema": "market-breadth-trend@v1",
            "window": {"first": "2026-11-17", "last": session},
            "sessions_observed": 9,
            "trend": "DETERIORATING",
            "uptrend_last_percent": "16.5%",
            "downtrend_last_percent": "14.5%",
        },
    )
    _write(
        daily / f"lifecycle-{session}.json",
        {
            "schema": "swing-lifecycle@v1",
            "scan_result_identity_sha256": SCAN_IDENTITY,
            "analysis_report_identity_sha256": REPORT_IDENTITY,
            "members": [{}] * 200,
            "universe_type": "NIFTY_200",
        },
    )
    _write(
        daily / f"benchmark-freshness-{session}.json",
        {
            "schema": "benchmark-freshness@v1",
            "state": "FRESH",
            "expected_session": session,
            "store_last_session": session,
        },
    )


def _watchlist(path: Path, symbols: list[str]) -> None:
    _write(
        path,
        {
            "schema": "research-watchlist@v1",
            "updated_at": "2026-12-01T03:00:00Z",
            "symbols": symbols,
        },
    )


def test_existing_watchlist_still_loads(tmp_path: Path) -> None:
    path = tmp_path / "watchlist.json"
    _write(path, {"schema": "desktop-watchlist@v1", "symbols": ["TCS"]})
    assert _read_watchlist(path)["symbols"] == ["TCS"]


def _directions(
    _root: Path, symbols: list[str], _before: date, _as_of: date | None = None
) -> dict[str, dict[str, object]]:
    values = {
        "INDUSINDBK": "UP",
        "POLICYBZR": "DOWN",
        "TCS": "UNCHANGED",
    }
    return {
        symbol: {
            "direction": values.get(symbol, "UNAVAILABLE"),
            "prior_session": "2026-11-30",
            "previous_session": "2026-11-27",
            "close": "100",
            "previous_close": "99",
            "source_file": "part.parquet",
            "source_sha256": "d" * 64,
        }
        for symbol in symbols
    }


def test_generated_projection_copies_prior_facts_and_watchlist(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    watchlist = tmp_path / "watchlist.json"
    _watchlist(watchlist, ["INDUSINDBK", "POLICYBZR"])

    payload = build_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=watchlist,
        generated_at="2026-12-01T03:00:00Z",
        direction_reader=_directions,
    )

    assert payload["schema"] == SCHEMA
    assert payload["status"] == "GENERATED"
    assert payload["as_of_session"] == "2026-11-30"
    assert payload["latest_completed_session"] == "2026-11-30"
    context = payload["prior_context"]
    assert context["scan"]["availability"] == "AVAILABLE"
    assert context["analysis"]["facts"]["scan_result_identity_sha256"] == SCAN_IDENTITY
    assert context["analysis"]["facts"]["candidates"] == [
        {
            "symbol": "AAA",
            "outcome": "NOT_QUALIFIED",
            "research_tier": "RESEARCH_WATCH",
        },
        {"symbol": "BBB", "outcome": "WATCH", "research_tier": "RESEARCH_QUALIFIED"},
    ]
    assert context["analysis"]["facts"]["research_watch_symbols"] == [
        "AAA",
        "BBB",
    ]
    assert context["report"]["facts"]["bytes"] == 9
    assert context["breadth"]["facts"]["trend"] == "DETERIORATING"
    assert context["lifecycle"]["facts"]["member_count"] == 200
    assert context["benchmark"]["facts"]["state"] == "FRESH"
    rows = payload["watchlist"]["symbols"]
    assert [(row["symbol"], row["direction"]) for row in rows] == [
        ("INDUSINDBK", "UP"),
        ("POLICYBZR", "DOWN"),
    ]
    families = {item["family"] for item in payload["unavailable_families"]}
    assert families == {"GLOBAL_MARKETS", "FII_DII", "NEWS_SENTIMENT"}


def test_non_trading_day_is_skipped_and_exit_four(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root, closed=True)

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 4
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "SKIPPED_NON_TRADING_DAY"
    assert payload["reason"] == "NSE_CLOSED_OR_WEEKEND"
    artifact = root / "daily-scan" / "premarket" / "premarket-2026-12-01.json"
    assert artifact.is_file()
    assert artifact.stat().st_mode & 0o777 == 0o600
    assert artifact.parent.stat().st_mode & 0o777 == 0o700


def test_missing_prior_artifacts_block_without_fallback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root)

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 3
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert payload["reason"] == "SCAN_NO_RETAINED_SCAN"
    assert payload["as_of_session"] == "2026-11-30"


def test_identity_mismatch_blocks_the_projection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    analysis_path = root / "daily-scan" / "analysis-2026-11-30.json"
    analysis = json.loads(analysis_path.read_text())
    analysis["scan_result_identity_sha256"] = "e" * 64
    _write(analysis_path, analysis)

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 3
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"
    assert payload["reason"] == "SCAN_ANALYSIS_IDENTITY_MISMATCH"


def test_unsupported_scan_schema_blocks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    scan_path = root / "daily-scan" / "scan-2026-11-30.json"
    _write(
        scan_path,
        {
            "schema": "swing-trade-scan@v2",
            "result_identity_sha256": SCAN_IDENTITY,
        },
    )

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 3
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["reason"] == "SCAN_SCHEMA_UNSUPPORTED"


def test_duplicate_json_keys_are_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    scan_path = root / "daily-scan" / "scan-2026-11-30.json"
    scan_path.write_text(
        '{"schema":"scan-decision-evidence-envelope@v1",'
        '"scan":{"schema":"swing-trade-scan@v3"},'
        '"scan":{"schema":"swing-trade-scan@v3"}}',
        encoding="utf-8",
    )
    scan_path.chmod(0o600)

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 3
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["reason"] == "SCAN_UNREADABLE"


def test_symlinked_artifact_is_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    scan_path = root / "daily-scan" / "scan-2026-11-30.json"
    target = tmp_path / "scan-target.json"
    scan_path.replace(target)
    scan_path.symlink_to(target)

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 3
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "BLOCKED"


def test_watchlist_duplicates_and_bounds_are_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    duplicate = tmp_path / "duplicate.json"
    _watchlist(duplicate, ["TCS", "TCS"])
    oversized = tmp_path / "oversized.json"
    _watchlist(oversized, [f"S{index:03d}" for index in range(51)])

    for path in (duplicate, oversized):
        assert (
            main(
                [
                    "premarket-brief",
                    "--storage-root",
                    str(root),
                    "--for-session",
                    "2026-12-01",
                    "--watchlist-file",
                    str(path),
                    "--output",
                    "json",
                ]
            )
            == 2
        )
        assert capsys.readouterr().err == "request_invalid\n"


def test_storage_root_must_be_owner_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    root.chmod(0o755)

    assert (
        main(
            [
                "premarket-brief",
                "--storage-root",
                str(root),
                "--for-session",
                "2026-12-01",
                "--output",
                "json",
            ]
        )
        == 2
    )
    assert capsys.readouterr().err == "request_invalid\n"


def test_write_premarket_brief_returns_artifact_path(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)

    payload, path = write_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
        direction_reader=_directions,
    )

    assert payload["status"] == "GENERATED"
    assert path == root / "daily-scan" / "premarket" / "premarket-2026-12-01.json"
    stored = json.loads(path.read_text())
    assert (
        stored["runtime_code_identity_sha256"]
        == payload["runtime_code_identity_sha256"]
    )
    assert len(stored["runtime_code_identity_sha256"]) == 64


def test_weekend_without_calendar_coverage_is_skipped(tmp_path: Path) -> None:
    root = _root(tmp_path)
    payload = build_premarket_brief(
        root,
        date(2026, 12, 5),
        watchlist_file=None,
        generated_at="2026-12-05T03:00:00Z",
    )
    assert payload["status"] == "SKIPPED_NON_TRADING_DAY"
    assert payload["calendar"]["availability"] == "MISSING"


def test_watchlist_direction_uses_two_retained_sessions(tmp_path: Path) -> None:
    root = _root(tmp_path)
    directory = root / "adjusted_daily" / "provider=nse-bhavcopy" / "request=x"
    directory.mkdir(parents=True)
    table = pa.table(
        {
            "symbol": ["TCS", "TCS", "INFY", "INFY", "WIPRO"],
            "session": [
                date(2026, 11, 27),
                date(2026, 11, 30),
                date(2026, 11, 27),
                date(2026, 11, 30),
                date(2026, 11, 30),
            ],
            "close": [100.0, 105.0, 100.0, 95.0, 50.0],
        }
    )
    pq.write_table(table, directory / "data.parquet")

    rows = _bar_directions(
        root, ["TCS", "INFY", "WIPRO", "MISSING"], date(2026, 12, 1), date(2026, 11, 30)
    )

    assert rows["TCS"]["direction"] == "UP"
    assert rows["TCS"]["prior_session"] == "2026-11-30"
    assert rows["TCS"]["previous_session"] == "2026-11-27"
    assert rows["INFY"]["direction"] == "DOWN"
    assert rows["WIPRO"]["direction"] == "UNAVAILABLE"
    assert rows["MISSING"]["reason"] == "NO_RETAINED_BARS"
    assert len(rows["TCS"]["source_sha256"]) == 64


def test_event_context_projects_only_retained_admitted_events(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    _write(
        root
        / "corporate_action_snapshots"
        / "isin=INE009A01021"
        / "sha256=abc"
        / "snapshot.json",
        {
            "schema_version": 1,
            "isin": "INE009A01021",
            "source": "upstox-fundamentals-v2",
            "source_release": "corporate-actions-v1",
            "retrieved_at": "2026-11-29T10:00:00Z",
            "events": [
                {
                    "kind": "DIVIDEND",
                    "announced_at": "2026-11-28T10:00:00Z",
                    "effective_date": "2026-12-05",
                    "record_date": "2026-12-04",
                    "cash_amount_inr": "10.0",
                }
            ],
        },
    )
    _write(
        root / ".current-event-notice-v1" / "snapshot.snapshot.json",
        {
            "contract_version": "current-supplied-cohort-event-notice@v1",
            "members": [
                {
                    "notices": [
                        {
                            "affected_identity": {
                                "symbol": "INFY",
                                "isin": "INE009A01021",
                            },
                            "subject": "Board meeting",
                            "broadcast_at": "2026-11-28T12:00:00Z",
                            "observation_identity_sha256": "f" * 64,
                        }
                    ]
                }
            ],
        },
    )

    payload = build_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )

    corporate = payload["event_context"]["corporate_actions"]
    assert corporate["availability"] == "AVAILABLE"
    assert corporate["events"][0]["isin"] == "INE009A01021"
    assert corporate["events"][0]["kind"] == "DIVIDEND"
    notices = payload["event_context"]["notices"]
    assert notices["availability"] == "AVAILABLE"
    assert notices["notices"][0]["symbol"] == "INFY"
    assert notices["notices"][0]["subject"] == "Board meeting"


def test_monday_prior_session_is_friday(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root, "2026-11-27")
    _artifacts(root, "2026-11-30")

    payload = build_premarket_brief(
        root,
        date(2026, 11, 30),
        watchlist_file=None,
        generated_at="2026-11-30T03:00:00Z",
    )

    assert payload["status"] == "GENERATED"
    assert payload["as_of_session"] == "2026-11-27"


def test_retained_reader_and_artifact_availability_are_explicit(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert _load_scan(root, "2026-11-30")["availability"] == "MISSING"
    assert _load_analysis(root, "2026-11-30")["availability"] == "MISSING"
    assert _load_report(root, "2026-11-30")["availability"] == "MISSING"
    assert _load_breadth(root, "2026-11-30")["availability"] == "MISSING"
    assert _load_lifecycle(root, "2026-11-30")["availability"] == "MISSING"
    assert _load_benchmark(root, "2026-11-30")["availability"] == "MISSING"

    with pytest.raises(ValueError):
        _read_bytes(Path("relative.json"), 10)
    with pytest.raises(OSError):
        _read_json(root / "missing.json")

    daily = root / "daily-scan"
    _write(
        daily / "scan-2026-11-30.json",
        {"schema": "scan-decision-evidence-envelope@v1", "scan": {}},
    )
    assert _load_scan(root, "2026-11-30")["reason"] == "SCAN_ENVELOPE_BODY_MISSING"
    _write(daily / "scan-2026-11-30.json", {"schema": "swing-trade-scan@v3"})
    assert _load_scan(root, "2026-11-30")["availability"] == "CORRUPT"
    _write(
        daily / "scan-2026-11-30.json",
        {
            "schema": "swing-trade-scan@v3",
            "result_identity_sha256": SCAN_IDENTITY,
            "total_stocks_scanned": "200",
            "candidate_count": 1,
        },
    )
    assert _load_scan(root, "2026-11-30")["availability"] == "CORRUPT"

    _write(daily / "analysis-2026-11-30.json", {"schema": "swing-analysis@v1"})
    assert _load_analysis(root, "2026-11-30")["availability"] == "UNSUPPORTED_SCHEMA"
    _write(
        daily / "analysis-2026-11-30.json",
        {
            "schema": "swing-analysis@v2",
            "latest_session": "2026-11-29",
            "scan_result_identity_sha256": SCAN_IDENTITY,
            "report_identity_sha256": REPORT_IDENTITY,
        },
    )
    assert _load_analysis(root, "2026-11-30")["availability"] == "IDENTITY_MISMATCH"
    _write(
        daily / "analysis-2026-11-30.json",
        {
            "schema": "swing-analysis@v2",
            "latest_session": "2026-11-30",
            "scan_result_identity_sha256": "short",
            "report_identity_sha256": REPORT_IDENTITY,
        },
    )
    assert _load_analysis(root, "2026-11-30")["availability"] == "CORRUPT"

    (daily / "report-2026-11-30.md").write_bytes(b"\xff\xfe")
    assert _load_report(root, "2026-11-30")["availability"] == "CORRUPT"
    _write(daily / "breadth-2026-11-30.json", {"schema": "market-breadth-trend@v1"})
    assert _load_breadth(root, "2026-11-30")["availability"] == "IDENTITY_MISMATCH"
    _write(daily / "breadth-2026-11-30.json", {"schema": "other"})
    assert _load_breadth(root, "2026-11-30")["availability"] == "UNSUPPORTED_SCHEMA"
    _write(daily / "lifecycle-2026-11-30.json", {"schema": "other"})
    assert _load_lifecycle(root, "2026-11-30")["availability"] == "UNSUPPORTED_SCHEMA"
    _write(daily / "benchmark-freshness-2026-11-30.json", {"schema": "other"})
    assert _load_benchmark(root, "2026-11-30")["availability"] == "UNSUPPORTED_SCHEMA"
    (daily / "benchmark-freshness-2026-11-30.json").write_text("{", encoding="utf-8")
    assert _load_benchmark(root, "2026-11-30")["availability"] == "CORRUPT"


def test_calendar_selection_and_weekday_fallback(tmp_path: Path) -> None:
    root = _root(tmp_path)
    base = root / "calendar-schedules"
    _write(
        base / "old.json",
        {
            "covered_from": "2026-11-01",
            "covered_to": "2026-11-30",
            "as_of": "2026-11-01T00:00:00Z",
            "closures": [],
            "sessions": [{"trade_date": "2026-11-27"}],
        },
    )
    _write(
        base / "new.json",
        {
            "covered_from": "2026-11-01",
            "covered_to": "2026-12-31",
            "as_of": "2026-11-30T00:00:00Z",
            "closures": [{"trade_date": "2026-11-30"}],
            "sessions": [{"trade_date": "2026-11-27"}],
        },
    )
    _write(base / "malformed.json", {"covered_from": "bad"})

    coverage = _load_calendar(root)
    assert len(coverage) == 2
    assert _calendar_decision(coverage, date(2026, 11, 30))[0] == "CLOSED"
    assert _calendar_decision(coverage, date(2026, 11, 27))[0] == "TRADING"
    assert _calendar_decision(coverage, date(2026, 11, 26))[0] == "CLOSED"
    assert _prior_trading_session(coverage, date(2026, 11, 30)) == date(2026, 11, 27)
    assert _calendar_decision([], date(2026, 12, 5))[0] == "CLOSED"
    assert _calendar_decision([], date(2026, 12, 3))[0] == "UNKNOWN"


def test_watchlist_reader_rejects_invalid_files(tmp_path: Path) -> None:
    with pytest.raises(PremarketInvalidRequest):
        _read_watchlist(Path("relative.json"))
    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("{", encoding="utf-8")
    with pytest.raises(PremarketInvalidRequest):
        _read_watchlist(invalid_json)
    wrong_schema = tmp_path / "schema.json"
    _write(wrong_schema, {"schema": "other", "symbols": []})
    with pytest.raises(PremarketInvalidRequest):
        _read_watchlist(wrong_schema)
    bad_symbol = tmp_path / "symbol.json"
    _write(bad_symbol, {"schema": "research-watchlist@v1", "symbols": ["tcs"]})
    with pytest.raises(PremarketInvalidRequest):
        _read_watchlist(bad_symbol)
    duplicate = tmp_path / "duplicate.json"
    _write(
        duplicate,
        {"schema": "research-watchlist@v1", "symbols": ["TCS", "TCS"]},
    )
    with pytest.raises(PremarketInvalidRequest):
        _read_watchlist(duplicate)
    assert _read_watchlist(None)["availability"] == "NOT_CONFIGURED"


def test_bar_direction_limits_and_conflicts(tmp_path: Path) -> None:
    root = _root(tmp_path)
    directory = root / "adjusted_daily" / "provider=nse-bhavcopy"
    directory.mkdir(parents=True)
    for index in range(501):
        (directory / f"{index:04}.parquet").write_bytes(b"")
    limited = _bar_directions(root, ["TCS"], date(2026, 12, 1), date(2026, 11, 30))
    assert limited["TCS"]["reason"] == "RETAINED_BAR_FILE_LIMIT_EXCEEDED"

    for path in directory.iterdir():
        path.unlink()
    table = pa.table(
        {
            "symbol": ["TCS", "TCS", "TCS"],
            "session": [date(2026, 11, 27), date(2026, 11, 30), date(2026, 11, 30)],
            "close": [100.0, 105.0, 106.0],
        }
    )
    pq.write_table(table, directory / "a.parquet")
    conflict = _bar_directions(root, ["TCS"], date(2026, 12, 1), date(2026, 11, 30))
    assert conflict["TCS"]["reason"] == "CONFLICTING_RETAINED_BARS"

    pq.write_table(
        pa.table(
            {
                "symbol": ["TCS"],
                "session": [date(2026, 11, 30)],
                "close": [105.0],
            }
        ),
        directory / "a.parquet",
    )
    missing_prior = _bar_directions(
        root, ["TCS"], date(2026, 12, 1), date(2026, 11, 30)
    )
    assert missing_prior["TCS"]["reason"] == "NO_RETAINED_BARS"


def test_symlinked_parquet_cannot_supply_a_direction(tmp_path: Path) -> None:
    root = _root(tmp_path)
    directory = root / "adjusted_daily" / "provider=nse-bhavcopy"
    directory.mkdir(parents=True)
    outside = tmp_path / "outside.parquet"
    pq.write_table(
        pa.table(
            {
                "symbol": ["TCS", "TCS"],
                "session": [date(2026, 11, 27), date(2026, 11, 30)],
                "close": [100.0, 110.0],
            }
        ),
        outside,
    )
    (directory / "linked.parquet").symlink_to(outside)

    rows = _bar_directions(root, ["TCS"], date(2026, 12, 1), date(2026, 11, 30))
    assert rows["TCS"]["direction"] == "UNAVAILABLE"
    assert rows["TCS"]["reason"] == "NO_RETAINED_BARS"


def test_symlinked_provider_directory_cannot_supply_a_direction(
    tmp_path: Path,
) -> None:
    root = _root(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    pq.write_table(
        pa.table(
            {
                "symbol": ["TCS", "TCS"],
                "session": [date(2026, 11, 27), date(2026, 11, 30)],
                "close": [100.0, 130.0],
            }
        ),
        outside / "data.parquet",
    )
    adjusted = root / "adjusted_daily"
    adjusted.mkdir()
    (adjusted / "provider=nse-bhavcopy").symlink_to(outside)

    rows = _bar_directions(root, ["TCS"], date(2026, 12, 1), date(2026, 11, 30))
    assert rows["TCS"]["direction"] == "UNAVAILABLE"
    assert rows["TCS"]["reason"] == "NO_RETAINED_BARS"


def test_bar_size_is_checked_before_reading(tmp_path: Path) -> None:

    path = tmp_path / "data.parquet"
    pq.write_table(
        pa.table(
            {
                "symbol": ["TCS", "TCS"],
                "session": [date(2026, 11, 27), date(2026, 11, 30)],
                "close": [100.0, 110.0],
            }
        ),
        path,
    )
    with pytest.raises(ValueError):
        _read_bar_table(path, 1)


def test_unreadable_bar_source_does_not_emit_a_direction(tmp_path: Path) -> None:
    missing = tmp_path / "missing.parquet"
    bars = {
        date(2026, 11, 27): (Decimal("100"), missing),
        date(2026, 11, 30): (Decimal("110"), missing),
    }
    assert _direction_row("TCS", bars, False, tmp_path, date(2026, 11, 30)) == {
        "direction": "UNAVAILABLE",
        "reason": "UNREADABLE_BAR_SOURCE",
    }


def test_deeply_nested_json_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text('{"a":' + "[" * 80 + "0" + "]" * 80 + "}", encoding="utf-8")
    with pytest.raises(ValueError):
        _read_json(path)


def test_corporate_actions_and_notices_exclude_malformed_and_old_rows(
    tmp_path: Path,
) -> None:
    root = _root(tmp_path)
    assert _corporate_actions(root, date(2026, 12, 1))["availability"] == "MISSING"
    assert _event_notices(root, date(2026, 12, 1))["availability"] == "MISSING"
    _write(
        root
        / "corporate_action_snapshots"
        / "isin=INE1"
        / "sha256=a"
        / "snapshot.json",
        {
            "schema_version": 1,
            "isin": "INE1",
            "source": "upstox-fundamentals-v2",
            "source_release": "corporate-actions-v1",
            "events": [
                {"effective_date": "2026-11-01", "kind": "DIVIDEND"},
                {"kind": "SPLIT"},
            ],
        },
    )
    corporate = _corporate_actions(root, date(2026, 12, 1))
    assert corporate["availability"] == "PARTIAL"
    assert corporate["events"] == []

    _write(
        root / ".current-event-notice-v1" / "snapshot.snapshot.json",
        {
            "contract_version": "current-supplied-cohort-event-notice@v1",
            "members": [
                {
                    "notices": [
                        {
                            "affected_identity": {"symbol": "TCS"},
                            "subject": "old",
                            "broadcast_at": "2026-01-01T00:00:00Z",
                        }
                    ]
                },
                {"notices": [{"affected_identity": {"symbol": "TCS"}}]},
                "not-a-member",
            ],
        },
    )
    notices = _event_notices(root, date(2026, 12, 1))
    assert notices["availability"] == "PARTIAL"
    assert notices["notices"] == []


def test_symlinked_retained_directories_are_not_read(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _artifacts(root)
    outside = tmp_path / "outside-calendar"
    _write(
        outside / "calendar.json",
        {
            "covered_from": "2026-11-01",
            "covered_to": "2026-12-31",
            "as_of": "2026-11-30T00:00:00Z",
            "closures": [{"trade_date": "2026-12-01"}],
            "sessions": [{"trade_date": "2026-12-01"}],
        },
    )
    (root / "calendar-schedules").symlink_to(outside)
    corporate_outside = tmp_path / "outside-corporate"
    _write(
        corporate_outside / "isin=INE1" / "sha256=a" / "snapshot.json",
        {
            "schema_version": 1,
            "isin": "INE1",
            "source": "upstox-fundamentals-v2",
            "source_release": "corporate-actions-v1",
            "events": [{"effective_date": "2026-12-05", "kind": "DIVIDEND"}],
        },
    )
    (root / "corporate_action_snapshots").symlink_to(corporate_outside)
    notice_outside = tmp_path / "outside-notices"
    _write(
        notice_outside / "snapshot.snapshot.json",
        {
            "contract_version": "current-supplied-cohort-event-notice@v1",
            "members": [
                {
                    "notices": [
                        {
                            "affected_identity": {"symbol": "TCS"},
                            "subject": "outside",
                            "broadcast_at": "2026-11-28T00:00:00Z",
                        }
                    ]
                }
            ],
        },
    )
    (root / ".current-event-notice-v1").symlink_to(notice_outside)

    payload = build_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )

    assert payload["status"] == "GENERATED"
    assert payload["calendar"]["availability"] == "MISSING"
    assert payload["event_context"]["corporate_actions"]["availability"] == "MISSING"
    assert payload["event_context"]["notices"]["availability"] == "MISSING"


def test_fresh_store_writes_a_blocked_artifact(tmp_path: Path) -> None:
    root = tmp_path / "fresh"
    root.mkdir()
    root.chmod(0o700)

    payload, path = write_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )

    assert payload["status"] == "BLOCKED"
    assert payload["reason"] == "DAILY_SCAN_MISSING"
    assert path.is_file()
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert (root / "daily-scan").stat().st_mode & 0o777 == 0o700


def test_symlinked_daily_scan_blocks_the_projection(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _artifacts(root)
    outside = tmp_path / "outside-daily"
    (root / "daily-scan").rename(outside)
    (root / "daily-scan").symlink_to(outside)

    payload = build_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )
    assert payload["status"] == "BLOCKED"
    assert payload["reason"] == "DAILY_SCAN_UNSAFE"


def test_write_rejects_a_symlinked_premarket_directory(tmp_path: Path) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    target = tmp_path / "elsewhere"
    target.mkdir()
    (root / "daily-scan" / "premarket").symlink_to(target)

    with pytest.raises(PremarketInvalidRequest):
        write_premarket_brief(
            root,
            date(2026, 12, 1),
            watchlist_file=None,
            generated_at="2026-12-01T03:00:00Z",
            direction_reader=_directions,
        )


def test_scheduled_missing_decision_does_not_reuse_tier_watch(
    tmp_path: Path, monkeypatch
) -> None:
    root = _root(tmp_path)
    _calendar(root)
    _artifacts(root)
    monkeypatch.setenv("SWING_REQUIRE_STRATEGY", "1")
    payload = build_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )
    assert payload["strategy"]["status"] == "UNAVAILABLE"
    facts = payload["prior_context"]["analysis"]["facts"]
    assert facts["research_watch_symbols"] == []
    assert facts["diagnostic_tier_watch"] == ["AAA", "BBB"]


def test_partial_calendar_does_not_promote_stale_watch(tmp_path, monkeypatch):
    root = _root(tmp_path)
    _artifacts(root, "2026-11-27")
    _write(
        root / "calendar-schedules" / "sha256" / "calendar.json",
        {
            "covered_from": "2026-12-01",
            "covered_to": "2026-12-31",
            "as_of": "2026-12-01T00:00:00Z",
            "closures": [],
            "sessions": [{"trade_date": "2026-12-01"}],
        },
    )
    row = {
        "schema": sr.SCHEMA,
        "profile": sr.s.PROFILE,
        "universe": "NIFTY_500",
        "version": sr.version(),
        "session": "2026-11-27",
        "scan": SCAN_IDENTITY,
        "analysis": REPORT_IDENTITY,
        "portfolio": "UNAVAILABLE",
        "signals": ["AAA"],
        "research_watch": ["AAA"],
        "shortlist": [],
    }
    row["digest"] = sr.seal(row)
    daily = root / "daily-scan"
    _write(daily / "strategy-2026-11-27.json", row)
    (daily / "report-2026-11-27.md").write_text(
        f"- Decision digest `{row['digest']}`\n"
    )
    monday = build_premarket_brief(
        root,
        date(2026, 11, 30),
        watchlist_file=None,
        generated_at="2026-11-30T03:00:00Z",
    )
    assert monday["strategy"]["research_watch"] == ["AAA"]
    monkeypatch.setenv("SWING_REQUIRE_STRATEGY", "1")
    payload = build_premarket_brief(
        root,
        date(2026, 12, 1),
        watchlist_file=None,
        generated_at="2026-12-01T03:00:00Z",
    )
    assert payload["calendar"]["decision"] == "TRADING"
    assert payload["strategy"] == {"status": "UNAVAILABLE"}
