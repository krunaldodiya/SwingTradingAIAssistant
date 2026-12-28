# ruff: noqa: S101, S105
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from research_browser.market_data_source import (
    load_coverage_report,
    load_query_report,
    redact_private_text,
    sanitize_public_json,
)

pytestmark = pytest.mark.django_db

PASSWORD = "ValidPass-7C1-Test!"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "data"


def _make_user(username: str = "owner7c1") -> Any:
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.test",
        password=PASSWORD,
    )


def _login(client: Client, username: str = "owner7c1") -> None:
    response = client.post(
        "/login",
        {"identifier": username, "password": PASSWORD, "next": ""},
    )
    assert response.status_code == 302


def _authenticated_client(username: str = "owner7c1") -> Client:
    _make_user(username)
    client = Client()
    _login(client, username)
    return client


def _page(response: Any) -> dict[str, Any]:
    if response.get("X-Inertia") == "true":
        return json.loads(response.content)
    match = re.search(
        rb'<script data-page="app" type="application/json">(.*?)</script>',
        response.content,
        re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1).decode())


def _fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _write_snapshots(
    directory: Path,
    *,
    coverage: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
) -> None:
    (directory / "coverage.json").write_text(
        json.dumps(
            coverage if coverage is not None else _fixture("coverage.json"), indent=2
        ),
        encoding="utf-8",
    )
    (directory / "query.json").write_text(
        json.dumps(query if query is not None else _fixture("query.json"), indent=2),
        encoding="utf-8",
    )


def _query_row(timestamp: str) -> dict[str, Any]:
    return {
        "ts": timestamp,
        "open": 1280.0,
        "high": 1292.5,
        "low": 1275.0,
        "close": 1288.0,
        "volume": 1430000,
    }


def _max_date_query_report(rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    report = _fixture("query.json")
    payload = report["payload"]
    payload["request"]["from_date"] = "9999-01-01"
    payload["request"]["to_date"] = "9999-12-31"
    base_month = payload["months"][0]
    months: list[dict[str, Any]] = []
    for month_number in range(1, 13):
        month = dict(base_month)
        month["month"] = f"9999-{month_number:02d}"
        month["actual_from_ts"] = f"9999-{month_number:02d}-01T03:45:00.000000Z"
        month["actual_to_ts"] = f"9999-{month_number:02d}-28T09:59:00.000000Z"
        month["data_cutoff"] = month["actual_to_ts"]
        months.append(month)
    payload["months"] = months
    payload["rows"] = rows or []
    payload["row_count"] = len(payload["rows"])
    return report


def test_fixture_parity_matches_public_report_allowlists(
    tmp_path: Path, settings
) -> None:
    _write_snapshots(tmp_path)
    settings.SWING_WEB_DATA_DIR = tmp_path
    coverage_bytes = (tmp_path / "coverage.json").read_bytes()
    query_bytes = (tmp_path / "query.json").read_bytes()

    coverage = load_coverage_report()
    query = load_query_report()

    assert coverage == {
        "status": "AVAILABLE",
        "reason": None,
        "report": _fixture("coverage.json"),
    }
    assert query == {
        "status": "AVAILABLE",
        "reason": None,
        "report": _fixture("query.json"),
    }
    assert list(coverage["report"]) == [
        "contract_version",
        "command",
        "status",
        "failure",
        "provider_attempt_count",
        "payload",
    ]
    assert list(query["report"]) == [
        "contract_version",
        "command",
        "status",
        "failure",
        "provider_attempt_count",
        "payload",
    ]
    assert list(query["report"]["payload"]["rows"][0]) == [
        "ts",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    assert coverage["report"]["provider_attempt_count"] == 0
    assert query["report"]["provider_attempt_count"] == 0
    assert coverage["report"]["command"] == "coverage"
    assert query["report"]["command"] == "query"
    assert coverage["report"]["payload"]["request"] == {
        "segment": "NSE_EQ",
        "symbol": "NORTHSTAR",
        "from_date": "2026-10-01",
        "to_date": "2026-12-24",
    }
    assert query["report"]["payload"]["calculation_version"] == "nse-session-ohlcv@v1"
    assert query["report"]["payload"]["adjustment_state"] == "raw"
    # Reads are read-only and never rewrite the retained snapshot bytes.
    assert (tmp_path / "coverage.json").read_bytes() == coverage_bytes
    assert (tmp_path / "query.json").read_bytes() == query_bytes


def test_coverage_request_filters_validate_allowlists_and_match_snapshot(
    tmp_path: Path, settings
) -> None:
    _write_snapshots(tmp_path)
    settings.SWING_WEB_DATA_DIR = tmp_path

    matched = load_coverage_report(
        {
            "segment": "NSE_EQ",
            "symbol": "NORTHSTAR",
            "from_date": "2026-10-01",
            "to_date": "2026-12-24",
        }
    )
    assert matched["status"] == "AVAILABLE"

    partial = load_coverage_report({"symbol": "NORTHSTAR"})
    assert partial["status"] == "AVAILABLE"

    invalid_cases = [
        ({"segment": "NSE_FO"}, "UNSUPPORTED_SEGMENT"),
        ({"symbol": "../evil"}, "INVALID_SYMBOL"),
        ({"symbol": "northstar"}, "INVALID_SYMBOL"),
        ({"from_date": "2026-2-01"}, "INVALID_DATE"),
        ({"to_date": "2026-02-30"}, "INVALID_DATE"),
        ({"from_date": "2021-12-31"}, "UNSUPPORTED_DATE"),
        (
            {"from_date": "2026-12-24", "to_date": "2026-10-01"},
            "INVALID_DATE_RANGE",
        ),
        (
            {"from_date": "2024-12-01", "to_date": "2025-12-31"},
            "DATE_RANGE_TOO_WIDE",
        ),
        ({"symbol": "https://evil.invalid/x"}, "INVALID_SYMBOL"),
        ({"symbol": "NSE_EQ; DROP TABLE"}, "INVALID_SYMBOL"),
        ({"symbol": "/home/alice/report.json"}, "INVALID_SYMBOL"),
        ({"unknown": "value"}, "INVALID_COVERAGE_REQUEST"),
        ({"symbol": 123}, "INVALID_COVERAGE_REQUEST"),
    ]
    for query, reason in invalid_cases:
        result = load_coverage_report(query)
        assert result == {
            "status": "UNAVAILABLE",
            "reason": reason,
            "report": None,
        }, query

    mismatched = load_coverage_report({"symbol": "OTHERSTOCK"})
    assert mismatched["reason"] == "COVERAGE_NOT_RETAINED"


def test_query_request_filters_validate_allowlists_and_match_snapshot(
    tmp_path: Path, settings
) -> None:
    _write_snapshots(tmp_path)
    settings.SWING_WEB_DATA_DIR = tmp_path

    exact = {
        "segment": "NSE_EQ",
        "symbol": "NORTHSTAR",
        "from_date": "2026-12-22",
        "to_date": "2026-12-24",
        "timeframe": "1d",
        "fields": "ts,open,high,low,close,volume",
        "max_rows": "10",
    }
    assert load_query_report(exact)["status"] == "AVAILABLE"
    assert load_query_report({"timeframe": "1d"})["status"] == "AVAILABLE"

    invalid_cases = [
        ({"segment": "NSE_FO"}, "UNSUPPORTED_SEGMENT"),
        ({"symbol": "../evil"}, "INVALID_SYMBOL"),
        ({"from_date": "2026-02-30"}, "INVALID_DATE"),
        ({"from_date": "2021-12-31"}, "UNSUPPORTED_DATE"),
        (
            {"from_date": "2026-12-24", "to_date": "2026-12-22"},
            "INVALID_DATE_RANGE",
        ),
        (
            {"from_date": "2024-12-01", "to_date": "2025-12-31"},
            "DATE_RANGE_TOO_WIDE",
        ),
        ({"timeframe": "2h"}, "UNSUPPORTED_TIMEFRAME"),
        ({"fields": "ts,ts"}, "INVALID_FIELDS"),
        ({"fields": "close,ts"}, "INVALID_FIELDS"),
        ({"fields": "ts,unknown"}, "INVALID_FIELDS"),
        ({"fields": ""}, "INVALID_FIELDS"),
        ({"max_rows": "0"}, "INVALID_MAX_ROWS"),
        ({"max_rows": "10001"}, "INVALID_MAX_ROWS"),
        ({"max_rows": "-1"}, "INVALID_MAX_ROWS"),
        ({"max_rows": "10.5"}, "INVALID_MAX_ROWS"),
        ({"timeframe": "1d", "max_rows": "367"}, "QUERY_BOUNDS_EXCEEDED"),
        ({"fields": "ts,open", "symbol": "https://evil.invalid"}, "INVALID_SYMBOL"),
        ({"query": "SELECT * FROM x"}, "INVALID_QUERY_REQUEST"),
        ({"fields": ["ts", "open"]}, "INVALID_QUERY_REQUEST"),
    ]
    for query, reason in invalid_cases:
        result = load_query_report(query)
        assert result == {
            "status": "UNAVAILABLE",
            "reason": reason,
            "report": None,
        }, query

    mismatch = load_query_report({"symbol": "OTHERSTOCK"})
    assert mismatch["reason"] == "QUERY_NOT_RETAINED"
    mismatch_daily = load_query_report(
        {"from_date": "2026-12-22", "to_date": "2026-12-23"}
    )
    assert mismatch_daily["reason"] == "QUERY_NOT_RETAINED"


def test_missing_root_and_symlinks_fail_closed(tmp_path: Path, settings) -> None:
    missing_dir = tmp_path / "missing"
    settings.SWING_WEB_DATA_DIR = missing_dir
    assert load_coverage_report()["reason"] == "NO_RETAINED_COVERAGE"
    assert load_query_report()["reason"] == "NO_RETAINED_QUERY"

    outside = tmp_path / "outside"
    outside.mkdir()
    _write_snapshots(outside)
    linked_root = tmp_path / "linked-root"
    linked_root.symlink_to(outside, target_is_directory=True)
    settings.SWING_WEB_DATA_DIR = linked_root
    assert load_coverage_report()["status"] == "UNAVAILABLE"
    assert load_query_report()["status"] == "UNAVAILABLE"

    root = tmp_path / "root"
    root.mkdir()
    settings.SWING_WEB_DATA_DIR = root
    (root / "coverage.json").symlink_to(outside / "coverage.json")
    (root / "query.json").mkdir()
    assert load_coverage_report()["reason"] == "MALFORMED_COVERAGE_REPORT"
    assert load_query_report()["reason"] == "MALFORMED_QUERY_REPORT"


def test_malformed_and_oversize_snapshots_fail_closed(tmp_path: Path, settings) -> None:
    settings.SWING_WEB_DATA_DIR = tmp_path
    for name, payload in (
        ("coverage.json", "{broken"),
        ("coverage.json", '{"a": 1, "a": 2}'),
        ("coverage.json", '{"provider_attempt_count": 1e999}'),
        ("coverage.json", '{"status": NaN}'),
        ("query.json", '{"rows": [{"close": NaN}]}'),
        ("query.json", "[]"),
    ):
        (tmp_path / name).write_text(payload, encoding="utf-8")
        loader = load_coverage_report if name == "coverage.json" else load_query_report
        result = loader()
        assert result["status"] == "UNAVAILABLE", (name, payload)

    _write_snapshots(tmp_path)
    original = (tmp_path / "coverage.json").read_bytes()
    (tmp_path / "coverage.json").write_bytes(original + b" " * 2_000)
    settings.SWING_WEB_DATA_MAX_BYTES = 1_000
    assert load_coverage_report()["reason"] == "MALFORMED_COVERAGE_REPORT"
    settings.SWING_WEB_DATA_MAX_BYTES = 64
    assert load_query_report()["reason"] == "MALFORMED_QUERY_REPORT"


@pytest.mark.parametrize(
    ("filename", "loader", "reason"),
    (
        ("coverage.json", load_coverage_report, "MALFORMED_COVERAGE_REPORT"),
        ("query.json", load_query_report, "MALFORMED_QUERY_REPORT"),
    ),
)
def test_fifo_snapshot_fails_closed_without_blocking(
    tmp_path: Path,
    settings,
    filename: str,
    loader: Any,
    reason: str,
) -> None:
    mkfifo = getattr(os, "mkfifo", None)
    if mkfifo is None:
        pytest.skip("os.mkfifo is unavailable")
    settings.SWING_WEB_DATA_DIR = tmp_path
    try:
        mkfifo(tmp_path / filename)
    except (AttributeError, NotImplementedError, OSError) as exc:
        pytest.skip(f"FIFO snapshot unsupported: {exc}")

    result: dict[str, Any] = {}

    def _load() -> None:
        result["value"] = loader()

    worker = threading.Thread(target=_load, daemon=True)
    started = time.monotonic()
    worker.start()
    worker.join(2.0)
    elapsed = time.monotonic() - started
    if worker.is_alive():
        try:
            writer = os.open(
                tmp_path / filename,
                os.O_WRONLY | getattr(os, "O_NONBLOCK", 0),
            )
        except OSError:
            pass
        else:
            os.close(writer)
        worker.join(1.0)
    assert not worker.is_alive(), "snapshot loader blocked on FIFO"
    assert elapsed < 2.0
    assert result["value"] == {
        "status": "UNAVAILABLE",
        "reason": reason,
        "report": None,
    }


def test_max_date_query_snapshot_and_routes_do_not_overflow(
    tmp_path: Path, settings
) -> None:
    settings.SWING_WEB_DATA_DIR = tmp_path
    _write_snapshots(tmp_path, query=_max_date_query_report())
    empty_result = load_query_report()
    assert empty_result["status"] == "AVAILABLE"
    assert empty_result["report"]["payload"]["rows"] == []

    boundary_row = _query_row("9999-12-31T03:45:00.000000Z")
    _write_snapshots(tmp_path, query=_max_date_query_report([boundary_row]))
    loaded = load_query_report()
    assert loaded["status"] == "AVAILABLE"
    assert loaded["report"]["payload"]["rows"] == [boundary_row]

    outside_row = _query_row("9999-12-31T23:45:00.000000Z")
    _write_snapshots(tmp_path, query=_max_date_query_report([outside_row]))
    assert load_query_report()["reason"] == "MALFORMED_QUERY_REPORT"

    client = _authenticated_client()
    for api_status, page_status, rows in (
        (200, 200, []),
        (200, 200, [boundary_row]),
        (503, 503, [outside_row]),
    ):
        _write_snapshots(tmp_path, query=_max_date_query_report(rows))
        api_response = client.get("/api/query")
        page_response = client.get("/query/")
        assert api_response.status_code == api_status
        assert page_response.status_code == page_status
        if api_status == 200:
            assert api_response.json()["status"] == "AVAILABLE"
            assert _page(page_response)["props"]["query"]["status"] == "AVAILABLE"
        else:
            assert api_response.json()["reason"] == "MALFORMED_QUERY_REPORT"
            assert (
                _page(page_response)["props"]["query"]["reason"]
                == "MALFORMED_QUERY_REPORT"
            )


def test_snapshot_schema_rejects_tampered_reports(  # noqa: C901
    tmp_path: Path, settings
) -> None:
    settings.SWING_WEB_DATA_DIR = tmp_path

    def mutate_attempts(data: dict[str, Any]) -> None:
        data["provider_attempt_count"] = 1

    def mutate_extra_key(data: dict[str, Any]) -> None:
        data["provider_key"] = "never"

    def mutate_sensitive_key(data: dict[str, Any]) -> None:
        data["api_key"] = "never"

    def mutate_segment(data: dict[str, Any]) -> None:
        data["payload"]["request"]["segment"] = "NSE_FO"

    def mutate_symbol(data: dict[str, Any]) -> None:
        data["payload"]["request"]["symbol"] = "northstar"

    def mutate_old_date(data: dict[str, Any]) -> None:
        data["payload"]["request"]["from_date"] = "2021-12-01"

    def mutate_date_order(data: dict[str, Any]) -> None:
        data["payload"]["request"]["from_date"] = "2026-12-25"

    def mutate_counts(data: dict[str, Any]) -> None:
        data["payload"]["verified_count"] = 1

    def mutate_month_state(data: dict[str, Any]) -> None:
        data["payload"]["months"][0]["coverage_state"] = "MISSING"

    def mutate_month_private(data: dict[str, Any]) -> None:
        data["payload"]["months"][0]["validation_policy_version"] = (
            "/home/alice/SwingTradingAIAssistantData/schedule.json"
        )

    def mutate_nonfinite_price(data: dict[str, Any]) -> None:
        data["payload"]["rows"][0]["close"] = float("inf")

    def mutate_int_price(data: dict[str, Any]) -> None:
        data["payload"]["rows"][0]["close"] = 1300

    def mutate_row_fields(data: dict[str, Any]) -> None:
        data["payload"]["rows"][0]["extra"] = 1

    def mutate_row_order(data: dict[str, Any]) -> None:
        data["payload"]["rows"] = list(reversed(data["payload"]["rows"]))

    def mutate_row_window(data: dict[str, Any]) -> None:
        data["payload"]["rows"][0]["ts"] = "2026-12-25T03:45:00.000000Z"

    def mutate_daily_version(data: dict[str, Any]) -> None:
        data["payload"]["calculation_version"] = "raw@v1"

    def mutate_daily_adjustment(data: dict[str, Any]) -> None:
        data["payload"]["adjustment_state"] = "adjusted"

    def mutate_insufficient_failure(data: dict[str, Any]) -> None:
        data["status"] = "INSUFFICIENT_EVIDENCE"
        data["failure"] = {
            "code": "COVERAGE_INSUFFICIENT",
            "run_failure_code": None,
            "historical_fetch_code": None,
            "failure_category": None,
            "validation_reason": None,
            "months": ["2026-10"],
        }

    for name, mutator in (
        ("coverage.json", mutate_attempts),
        ("coverage.json", mutate_extra_key),
        ("coverage.json", mutate_sensitive_key),
        ("coverage.json", mutate_segment),
        ("coverage.json", mutate_old_date),
        ("coverage.json", mutate_date_order),
        ("coverage.json", mutate_counts),
        ("coverage.json", mutate_month_state),
        ("coverage.json", mutate_month_private),
        ("query.json", mutate_attempts),
        ("query.json", mutate_symbol),
        ("query.json", mutate_nonfinite_price),
        ("query.json", mutate_int_price),
        ("query.json", mutate_row_fields),
        ("query.json", mutate_row_order),
        ("query.json", mutate_row_window),
        ("query.json", mutate_daily_version),
        ("query.json", mutate_daily_adjustment),
        ("query.json", mutate_insufficient_failure),
    ):
        data = _fixture(name)
        mutator(data)
        _write_snapshots(
            tmp_path,
            coverage=data if name == "coverage.json" else None,
            query=data if name == "query.json" else None,
        )
        loader = load_coverage_report if name == "coverage.json" else load_query_report
        result = loader()
        assert result["status"] == "UNAVAILABLE", mutator.__name__
        assert result["report"] is None
        assert "alice" not in json.dumps(result)
        assert "api_key" not in json.dumps(result)

    raw_query = (FIXTURES / "query.json").read_text(encoding="utf-8")
    (tmp_path / "coverage.json").write_text(
        (FIXTURES / "coverage.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tmp_path / "query.json").write_text(
        raw_query.replace("1300.5", "1e999", 1), encoding="utf-8"
    )
    assert load_query_report()["reason"] == "MALFORMED_QUERY_REPORT"


def test_missing_month_is_not_zero_filled(tmp_path: Path, settings) -> None:
    two_month = _fixture("coverage.json")
    two_month["payload"]["request"]["to_date"] = "2026-11-30"
    two_month["payload"]["months"] = [
        two_month["payload"]["months"][0],
        {
            "month": "2026-11",
            "coverage_state": "MISSING",
            "actual_from_ts": None,
            "actual_to_ts": None,
            "row_count": None,
            "checksum_sha256": None,
            "candle_schema_version": None,
            "validation_policy_version": None,
            "schedule_digest_sha256": None,
            "failure_category": None,
            "validation_reason": None,
            "data_cutoff": None,
            "session_complete": None,
        },
    ]
    two_month["payload"].update(
        {
            "planned_count": 2,
            "verified_count": 1,
            "provisional_count": 0,
            "missing_count": 1,
            "overall_state": "MISSING",
        }
    )
    two_month["status"] = "INSUFFICIENT_EVIDENCE"
    two_month["failure"] = {
        "code": "COVERAGE_INSUFFICIENT",
        "run_failure_code": None,
        "historical_fetch_code": None,
        "failure_category": None,
        "validation_reason": None,
        "months": ["2026-11"],
    }
    _write_snapshots(tmp_path, coverage=two_month)
    settings.SWING_WEB_DATA_DIR = tmp_path
    result = load_coverage_report()
    assert result["status"] == "AVAILABLE"
    missing = result["report"]["payload"]["months"][1]
    assert missing["row_count"] is None
    assert missing["actual_from_ts"] is None
    assert missing["checksum_sha256"] is None
    assert result["report"]["failure"]["months"] == ["2026-11"]


def test_redaction_is_linear_and_keys_are_collision_safe() -> None:
    long_clean = "a" * 100_000
    long_marked = "p" * 20_000 + "/SwingTradingAIAssistantData/" + "q" * 20_000
    start = time.monotonic()
    sanitized = sanitize_public_json(
        {
            "long_clean": long_clean,
            "long_marked": long_marked,
            "/home/alice/a.json": {"count": 1},
            "/home/alice/b.json": {"count": 2},
            "[redacted-path]#2": {"count": 3},
        }
    )
    assert time.monotonic() - start < 1.0
    assert sanitized["long_clean"] == long_clean
    assert sanitized["long_marked"] == "[redacted-path]"
    counts = sorted(
        value["count"]
        for value in sanitized.values()
        if isinstance(value, dict) and "count" in value
    )
    assert counts == [1, 2, 3]
    assert "alice" not in json.dumps(sanitized).lower()
    assert redact_private_text(r"see C:\Users\Bob\secret.csv") == "see [redacted-path]"
    with pytest.raises(ValueError):
        sanitize_public_json({"nested": [{"password": "never"}]})


def test_assets_reject_private_paths_and_unbounded_structures(
    tmp_path: Path, settings
) -> None:
    settings.SWING_WEB_DATA_DIR = tmp_path
    private = _fixture("coverage.json")
    private["payload"]["request"]["symbol"] = "/home/alice/secret"
    _write_snapshots(tmp_path, coverage=private)
    result = load_coverage_report()
    assert result["reason"] == "MALFORMED_COVERAGE_REPORT"
    assert "alice" not in json.dumps(result)
    deep: Any = 0
    for _ in range(20):
        deep = {"nested": deep, "secret": "never"}
    with pytest.raises(ValueError):
        sanitize_public_json(deep)
    with pytest.raises(ValueError):
        sanitize_public_json({"items": list(range(10_001))})


def test_phase7c1_routes_require_auth_and_are_get_only() -> None:
    anonymous = Client()
    for page in ("/coverage/", "/query/"):
        response = anonymous.get(page)
        assert response.status_code == 302
        assert "/login" in response["Location"]
        partial = anonymous.get(page, HTTP_X_INERTIA="true")
        assert partial.status_code == 401
        assert "report" not in partial.content.decode().lower()
        assert anonymous.post(page).status_code == 302
    for api in ("/api/coverage", "/api/query"):
        response = anonymous.get(api)
        assert response.status_code == 401
        assert response.json() == {"error": "authentication_required"}
        assert anonymous.post(api).status_code == 401

    client = _authenticated_client()
    for url in ("/coverage/", "/query/", "/api/coverage", "/api/query"):
        post = client.post(url)
        assert post.status_code == 405, url
        assert "GET" in post["Allow"]
        put = client.put(url)
        assert put.status_code == 405, url
        delete = client.delete(url)
        assert delete.status_code == 405, url


def test_authenticated_pages_and_apis_render_contract_snapshots_with_private_headers(
    tmp_path: Path, settings
) -> None:
    _write_snapshots(tmp_path)
    settings.SWING_WEB_DATA_DIR = tmp_path
    client = _authenticated_client()

    for page_path, component, prop_name, command in (
        ("/coverage/", "Coverage", "coverage", "coverage"),
        ("/query/", "Query", "query", "query"),
    ):
        page_response = client.get(page_path)
        assert page_response.status_code == 200
        page = _page(page_response)
        assert page["component"] == component
        assert page["encryptHistory"] is True
        assert page["props"][prop_name]["status"] == "AVAILABLE"
        assert page["props"][prop_name]["report"] == _fixture(f"{command}.json")
        assert page_response["Cache-Control"].startswith("no-store")
        assert "frame-ancestors 'none'" in page_response["Content-Security-Policy"]
        assert page_response["X-Content-Type-Options"] == "nosniff"
        partial_response = client.get(page_path, HTTP_X_INERTIA="true")
        assert partial_response.status_code == 200
        assert partial_response["X-Inertia"] == "true"
        partial = json.loads(partial_response.content)
        assert partial["encryptHistory"] is True
        assert partial["props"][prop_name]["report"] == _fixture(f"{command}.json")

    for api_path, command in (
        ("/api/coverage", "coverage"),
        ("/api/query", "query"),
    ):
        api_response = client.get(api_path)
        assert api_response.status_code == 200
        assert api_response.json() == {
            "status": "AVAILABLE",
            "reason": None,
            "report": _fixture(f"{command}.json"),
        }
        assert api_response["Cache-Control"].startswith("no-store")
        assert "frame-ancestors 'none'" in api_response["Content-Security-Policy"]
        assert api_response["X-Content-Type-Options"] == "nosniff"
        assert api_response["Pragma"] == "no-cache"


def test_api_and_page_filters_validate_bounds_and_exact_snapshot(
    tmp_path: Path, settings
) -> None:
    _write_snapshots(tmp_path)
    settings.SWING_WEB_DATA_DIR = tmp_path
    client = _authenticated_client()

    assert client.get("/api/coverage?symbol=NORTHSTAR").status_code == 200
    mismatch = client.get("/api/coverage?symbol=OTHERSTOCK")
    assert mismatch.status_code == 404
    assert mismatch.json() == {
        "status": "UNAVAILABLE",
        "reason": "COVERAGE_NOT_RETAINED",
        "report": None,
    }
    invalid = client.get("/api/coverage?symbol=../evil")
    assert invalid.status_code == 400
    assert invalid.json()["reason"] == "INVALID_SYMBOL"
    duplicate = client.get("/api/coverage?symbol=NORTHSTAR&symbol=OTHERSTOCK")
    assert duplicate.status_code == 400
    assert duplicate.json()["reason"] == "INVALID_COVERAGE_REQUEST"
    mismatch_query = client.get(
        "/api/query?symbol=NORTHSTAR&from_date=2026-12-22&to_date=2026-12-24"
        "&timeframe=1d&fields=ts%2Cclose&max_rows=10"
    )
    assert mismatch_query.status_code == 404
    assert mismatch_query.json()["reason"] == "QUERY_NOT_RETAINED"
    matching_query = client.get(
        "/api/query?symbol=NORTHSTAR&from_date=2026-12-22&to_date=2026-12-24"
        "&timeframe=1d&fields=ts%2Copen%2Chigh%2Clow%2Cclose%2Cvolume&max_rows=10"
    )
    assert matching_query.status_code == 200
    bad_query = client.get("/api/query?max_rows=10001")
    assert bad_query.status_code == 400
    assert bad_query.json()["reason"] == "INVALID_MAX_ROWS"
    cross_bound = client.get("/api/query?max_rows=400")
    assert cross_bound.status_code == 400
    assert cross_bound.json()["reason"] == "QUERY_BOUNDS_EXCEEDED"
    cross_range = client.get("/api/coverage?from_date=2025-01-01")
    assert cross_range.status_code == 400
    assert cross_range.json()["reason"] == "DATE_RANGE_TOO_WIDE"
    page_bad = client.get("/coverage/?segment=NSE_FO")
    assert page_bad.status_code == 400
    props = _page(page_bad)["props"]["coverage"]
    assert props == {
        "status": "UNAVAILABLE",
        "reason": "UNSUPPORTED_SEGMENT",
        "report": None,
    }
    assert _page(page_bad)["encryptHistory"] is True


def test_unavailable_snapshots_render_explicit_states_and_headers(
    tmp_path: Path, settings
) -> None:
    settings.SWING_WEB_DATA_DIR = tmp_path
    client = _authenticated_client()
    for page_path, component, prop_name, default_reason in (
        ("/coverage/", "Coverage", "coverage", "NO_RETAINED_COVERAGE"),
        ("/query/", "Query", "query", "NO_RETAINED_QUERY"),
    ):
        response = client.get(page_path)
        assert response.status_code == 503
        page = _page(response)
        assert page["component"] == component
        assert page["encryptHistory"] is True
        assert page["props"][prop_name] == {
            "status": "UNAVAILABLE",
            "reason": default_reason,
            "report": None,
        }
        assert response["Cache-Control"].startswith("no-store")
        assert response["X-Content-Type-Options"] == "nosniff"
    for api_path, command in (("/api/coverage", "coverage"), ("/api/query", "query")):
        response = client.get(api_path)
        assert response.status_code == 503
        assert response.json() == {
            "status": "UNAVAILABLE",
            "reason": f"NO_RETAINED_{command.upper()}",
            "report": None,
        }
        assert response["Cache-Control"].startswith("no-store")
        assert response["X-Content-Type-Options"] == "nosniff"
        assert "NORTHSTAR" not in response.content.decode()
    malformed = tmp_path / "coverage.json"
    malformed.write_text("{broken", encoding="utf-8")
    response = client.get("/api/coverage")
    assert response.status_code == 503
    assert response.json()["reason"] == "MALFORMED_COVERAGE_REPORT"
    assert "broken" not in response.content.decode()
    page = client.get("/coverage/")
    assert page.status_code == 503
    assert _page(page)["props"]["coverage"]["reason"] == "MALFORMED_COVERAGE_REPORT"


def test_no_private_fixture_content_leaks_into_public_api_or_page(
    tmp_path: Path, settings
) -> None:
    _write_snapshots(tmp_path)
    settings.SWING_WEB_DATA_DIR = tmp_path
    client = _authenticated_client()
    for path in ("/coverage/", "/query/", "/api/coverage", "/api/query"):
        body = client.get(path).content.decode()
        assert str(tmp_path) not in body
        assert "fixtures/data" not in body
        assert "/home/" not in body
        assert "storage_root" not in body


def test_loader_does_not_use_shell_network_or_dynamic_paths() -> None:
    source = (Path(__file__).resolve().parents[1] / "market_data_source.py").read_text(
        encoding="utf-8"
    )
    assert "subprocess" not in source
    assert "os.system" not in source
    assert "urllib" not in source
    assert "requests" not in source
    assert "sqlite" not in source.lower()
    assert "{command}.json" in source
