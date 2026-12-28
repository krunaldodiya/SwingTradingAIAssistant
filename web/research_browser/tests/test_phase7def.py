# ruff: noqa: S101, S105, S106
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client

from research_browser import jobs
from research_browser.evaluation_source import (
    BACKTEST_CASH_PRESETS,
    BACKTEST_PROFILES,
    load_backtest_report,
    load_paper_report,
    validate_backtest_report,
)
from research_browser.intelligence_source import (
    load_intelligence_snapshot,
    load_monitoring_snapshot,
)
from research_browser.models import ResearchJob
from research_browser.portfolio_source import load_portfolio_snapshot
from research_browser.tests.test_jobs_7c2 import FakeQueue

pytestmark = pytest.mark.django_db

PASSWORD = "ValidPass-7DEF-Test!"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture(autouse=True)
def fake_queue(monkeypatch: pytest.MonkeyPatch) -> FakeQueue:
    queue = FakeQueue()
    monkeypatch.setattr(jobs, "_redis_client", lambda *_args, **_kwargs: queue)
    return queue


def _make_user(username: str = "owner7def") -> Any:
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.test",
        password=PASSWORD,
    )


def _props(response: Any) -> dict[str, Any]:
    if response.get("X-Inertia") == "true":
        return json.loads(response.content)["props"]
    match = re.search(
        rb'<script data-page="app" type="application/json">(.*?)</script>',
        response.content,
        re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1).decode())["props"]


def _client(username: str = "owner7def") -> tuple[Client, Any]:
    user = _make_user(username)
    client = Client()
    response = client.post(
        "/login",
        {"identifier": username, "password": PASSWORD, "next": ""},
    )
    assert response.status_code == 302
    return client, user


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _copy_fixture(source_rel: str, tmp_path: Path, name: str) -> dict[str, Any]:
    raw = json.loads((FIXTURES / source_rel).read_text(encoding="utf-8"))
    _write_json(tmp_path / name, raw)
    return raw


def test_portfolio_snapshot_fixture_parity_and_null_preservation(
    tmp_path: Path, settings: Any
) -> None:
    _copy_fixture("portfolio/portfolio.json", tmp_path, "portfolio.json")
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    result = load_portfolio_snapshot()
    assert result["status"] == "AVAILABLE"
    portfolio = result["portfolio"]
    assert portfolio["schema"] == "portfolio-snapshot@v1"
    assert portfolio["classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
    assert portfolio["evidence_gate"]["status"] == "VERIFIED"
    assert portfolio["evidence_gate"]["issue"] == "#561"
    strategy = portfolio["strategy_holdings"]
    assert len(strategy) == 3
    withheld = next(row for row in strategy if row["symbol"] == "ORBITPHARM")
    assert withheld["quantity"] is None
    assert withheld["quantity_status"] == "WITHHELD"
    assert withheld["gate_status"] == "BLOCKED"
    external = portfolio["external_holdings"]
    assert external[0]["managed_by"] == "EXTERNAL"
    assert external[0]["ownership"] == "EXTERNAL"
    assert external[1]["quantity"] is None
    assert portfolio["commitments"][0]["kind"] == "GTT"
    assert portfolio["commitments"][1]["quantity"] is None
    assert all(row["quantity"] is None for row in portfolio["withheld_quantities"])
    assert portfolio["stock_blockers"][0]["reason_code"] == "PHASE1_GATE_BLOCKED"


def test_portfolio_routes_and_redaction_nulls(tmp_path: Path, settings: Any) -> None:
    raw = _copy_fixture("portfolio/portfolio.json", tmp_path, "portfolio.json")
    raw["strategy_holdings"][0]["blockers"] = []
    raw["strategy_holdings"][2]["blockers"] = ["PHASE1_GATE_BLOCKED"]
    raw["disclosure"] = (
        "Synthetic disclosure /home/alice/SwingTradingAIAssistantData/private.json"
    )
    _write_json(tmp_path / "portfolio.json", raw)
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    client, _ = _client()
    api = client.get("/api/portfolio")
    assert api.status_code == 200
    payload = api.json()
    assert payload["status"] == "AVAILABLE"
    assert payload["portfolio"]["strategy_holdings"][2]["quantity"] is None
    assert "/home/" not in api.content.decode()
    assert "alice" not in api.content.decode()
    assert "[redacted-path]" in payload["portfolio"]["disclosure"]
    page = client.get("/portfolio/")
    assert page.status_code == 200
    assert "encryptHistory" in page.content.decode()
    assert "/home/" not in page.content.decode()

    anonymous = Client()
    assert anonymous.get("/portfolio/").status_code == 302
    assert anonymous.get("/portfolio/", HTTP_X_INERTIA="true").status_code == 401
    assert anonymous.get("/api/portfolio").status_code == 401
    assert client.post("/portfolio/").status_code == 405
    assert client.post("/api/portfolio").status_code == 405
    assert client.put("/api/portfolio").status_code == 405
    assert api["Cache-Control"].startswith("no-store")
    assert api["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in api["Content-Security-Policy"]
    assert client.get("/portfolio/")["X-Content-Type-Options"] == "nosniff"


def test_snapshot_adapters_reject_fifo_nonfinite_duplicate_and_redact(
    tmp_path: Path, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    settings.SWING_WEB_EVALUATION_DIR = tmp_path
    settings.SWING_WEB_INTELLIGENCE_DIR = tmp_path
    mkfifo = getattr(os, "mkfifo", None)
    if mkfifo is not None:
        try:
            mkfifo(tmp_path / "portfolio.json")
        except OSError:
            mkfifo = None
    if mkfifo is not None:
        results: list[Any] = []
        started = time.monotonic()
        worker = threading.Thread(
            target=lambda: results.append(load_portfolio_snapshot()), daemon=True
        )
        worker.start()
        worker.join(2.0)
        elapsed = time.monotonic() - started
        if worker.is_alive():
            try:
                writer = os.open(
                    tmp_path / "portfolio.json",
                    os.O_WRONLY | getattr(os, "O_NONBLOCK", 0),
                )
            except OSError:
                pass
            else:
                os.close(writer)
            worker.join(1.0)
        assert not worker.is_alive()
        assert elapsed < 2.0
        assert results == [
            {
                "status": "UNAVAILABLE",
                "reason": "MALFORMED_PORTFOLIO_SNAPSHOT",
                "portfolio": None,
            }
        ]
        (tmp_path / "portfolio.json").unlink()

    for filename, loader, malformed_reason in (
        ("portfolio.json", load_portfolio_snapshot, "MALFORMED_PORTFOLIO_SNAPSHOT"),
        ("backtest.json", load_backtest_report, "MALFORMED_BACKTEST_REPORT"),
        ("paper.json", load_paper_report, "MALFORMED_PAPER_REPORT"),
        (
            "intelligence.json",
            load_intelligence_snapshot,
            "MALFORMED_INTELLIGENCE_SNAPSHOT",
        ),
        ("monitoring.json", load_monitoring_snapshot, "MALFORMED_MONITORING_SNAPSHOT"),
    ):
        for body in (
            '{"a":1,"a":2}',
            '{"schema":"portfolio-snapshot@v1","x":1e999}',
            '{"schema":"portfolio-snapshot@v1","x":NaN}',
            "{broken",
            "[]",
        ):
            (tmp_path / filename).write_text(body, encoding="utf-8")
            result = loader()
            assert result["status"] == "UNAVAILABLE", (filename, body)
            assert result["reason"] in {
                malformed_reason,
                "MALFORMED_PORTFOLIO_SNAPSHOT",
                "MALFORMED_BACKTEST_REPORT",
                "MALFORMED_PAPER_REPORT",
                "MALFORMED_INTELLIGENCE_SNAPSHOT",
                "MALFORMED_MONITORING_SNAPSHOT",
            }
            assert "1e999" not in json.dumps(result)
            assert "NaN" not in json.dumps(result)
        (tmp_path / filename).unlink()

    missing = load_portfolio_snapshot()
    assert missing == {
        "status": "UNAVAILABLE",
        "reason": "NO_RETAINED_PORTFOLIO",
        "portfolio": None,
    }
    assert load_backtest_report()["reason"] == "NO_RETAINED_BACKTEST_REPORT"
    assert load_paper_report()["reason"] == "NO_RETAINED_PAPER_REPORT"
    intel = load_intelligence_snapshot()
    assert intel["status"] == "UNAVAILABLE"
    assert intel["reason"] == "NO_RETAINED_INTELLIGENCE"
    assert {gate["status"] for gate in intel["gates"]} == {"UNAVAILABLE"}
    assert {gate["qualification"] for gate in intel["gates"]} == {"#571", "#567"}
    monitoring = load_monitoring_snapshot()
    assert monitoring["reason"] == "NO_RETAINED_MONITORING"
    assert monitoring["gates"][0]["qualification"] == "#567"
    assert monitoring["gates"][0]["status"] == "UNAVAILABLE"
    assert tmp_path.exists()


def test_evaluation_fixture_parity_and_paper_backtest_separation() -> None:
    backtest = load_backtest_report()
    paper = load_paper_report()
    assert backtest["status"] == "AVAILABLE"
    assert paper["status"] == "AVAILABLE"
    report = backtest["report"]
    assert report["schema"] == "backtest-report@v1"
    assert report["classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
    assert report["metrics"]["recovery_days"] is None
    assert report["monthly_returns"][0]["partial"] is True
    assert report["annual_returns"][0]["partial"] is True
    assert report["open_positions"][0]["market_price_inr"] is None
    assert report["trades"][0]["symbol"] == "NORTHSTAR"
    assert set(report["metrics"]) == {
        "net_return_percent",
        "cagr_percent",
        "win_rate_percent",
        "trade_count",
        "winning_trades",
        "losing_trades",
        "profit_factor",
        "max_winning_streak",
        "max_losing_streak",
        "max_drawdown_percent",
        "recovery_days",
        "fees_inr",
        "turnover_inr",
        "invested_capital_inr",
        "benchmark_return_percent",
    }
    paper_report = paper["report"]
    assert paper_report["schema"] == "paper-report@v1"
    assert paper_report["promotion_status"] == "NONE"
    assert {row["profile"] for row in paper_report["profiles"]} == {
        "BASELINE_R4",
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "NOVOL15_CLENOW10_BREADTH42_CAP30",
        "NOVOL15_CL10_WEEKLY3D_B42C30",
    }
    assert all(row["promotion"] == "NONE" for row in paper_report["profiles"])
    assert any(
        row["metrics"]["net_return_percent"] is None for row in paper_report["profiles"]
    )
    assert "paper" in paper_report["schema"]
    assert report["schema"] != paper_report["schema"]


def test_backtest_operation_validation_and_job_completion(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    params = {
        "profile": "NIFTY_500",
        "from_date": "2026-01-01",
        "to_date": "2026-12-31",
        "starting_cash_inr": 1_000_000,
        "cost_bps": 25,
    }
    preview = jobs.preview_job(
        user, {"operation": "backtest_run", "parameters": params}
    )
    assert preview["provider_impact"] is False
    assert preview["requires_confirmation"] is False
    assert preview["confirmation_token"] is None
    job = jobs.create_job(user, {"operation": "backtest_run", "parameters": params})
    assert job.operation == "backtest_run"
    assert job.parameters["profile"] == "NIFTY_500"
    assert job.parameters["starting_cash_inr"] == 1_000_000
    assert job.provider_impact is False
    assert job.execution_mode == "SANDBOXED_FIXTURE"
    fake_queue.items = [str(job.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-backtest",
    )
    job.refresh_from_db()
    assert job.status == "COMPLETED"
    summary = job.result_summary
    assert summary["execution_mode"] == "SANDBOXED_FIXTURE"
    assert summary["live_engine_execution"] is False
    assert summary["live_provider_effect"] is False
    assert summary["provider_requests"] == 0
    assert summary["fixture_label"] == "SANDBOXED_FIXTURE_REPLAY"
    assert summary["requested_parameters"]["profile"] == "NIFTY_500"
    assert summary["report"]["report_id"] == "BT-SYN-2026-001"
    assert validate_backtest_report(summary["report"])["profile"] == "NIFTY_500"

    duplicate_preview = jobs.preview_job(
        user, {"operation": "backtest_run", "parameters": params}
    )
    assert duplicate_preview["duplicate"] is True
    assert duplicate_preview["existing_job"]["id"] == str(job.id)
    with pytest.raises(jobs.JobConflict) as exc_info:
        jobs.create_job(user, {"operation": "backtest_run", "parameters": params})
    assert exc_info.value.code == "DUPLICATE_JOB"
    assert ResearchJob.objects.count() == 1

    assert BACKTEST_PROFILES[0] == "NIFTY_500"
    assert "V5" not in " ".join(BACKTEST_PROFILES)
    assert BACKTEST_CASH_PRESETS == (1_000_000, 2_500_000)

    for bad_params, reason in (
        ({**params, "profile": "V5"}, "INVALID_PROFILE"),
        ({**params, "profile": "../evil"}, "INVALID_PROFILE"),
        ({**params, "starting_cash_inr": 0}, "INVALID_STARTING_CASH"),
        ({**params, "starting_cash_inr": 1_500_000}, "INVALID_STARTING_CASH"),
        ({**params, "starting_cash_inr": True}, "INVALID_STARTING_CASH"),
        ({**params, "cost_bps": -1}, "INVALID_COST_BPS"),
        ({**params, "cost_bps": 501}, "INVALID_COST_BPS"),
        ({**params, "from_date": "1999-12-31"}, "UNSUPPORTED_DATE"),
        ({**params, "from_date": "2027-01-01"}, "INVALID_DATE_RANGE"),
        (
            {
                "profile": "NIFTY_500",
                "from_date": "2000-01-01",
                "to_date": "2020-01-01",
            },
            "DATE_RANGE_TOO_WIDE",
        ),
        ({**params, "extra": "x"}, "INVALID_PARAMETERS"),
        ({**params, "from_date": "bad"}, "INVALID_DATE"),
    ):
        with pytest.raises(jobs.JobValidationError) as exc:
            jobs.preview_job(
                user, {"operation": "backtest_run", "parameters": bad_params}
            )
        assert exc.value.code == reason


def test_evaluation_routes_csv_export_and_auth(
    tmp_path: Path, settings: Any, fake_queue: FakeQueue
) -> None:
    evaluation = tmp_path / "evaluation"
    evaluation.mkdir()
    backtest = json.loads(
        (FIXTURES / "evaluation" / "backtest.json").read_text(encoding="utf-8")
    )
    backtest["trades"][0]["entry_reason"] = "=CMD() custom reason"
    _write_json(evaluation / "backtest.json", backtest)
    _write_json(
        evaluation / "paper.json",
        json.loads(
            (FIXTURES / "evaluation" / "paper.json").read_text(encoding="utf-8")
        ),
    )
    settings.SWING_WEB_EVALUATION_DIR = evaluation
    client, user = _client()
    params = {
        "profile": "NIFTY_500",
        "from_date": "2026-01-01",
        "to_date": "2026-12-31",
        "starting_cash_inr": 1_000_000,
        "cost_bps": 25,
    }
    preview = client.post(
        "/api/jobs/preview",
        data=json.dumps({"operation": "backtest_run", "parameters": params}),
        content_type="application/json",
    )
    assert preview.status_code == 200
    created = client.post(
        "/api/jobs",
        data=json.dumps({"operation": "backtest_run", "parameters": params}),
        content_type="application/json",
    )
    assert created.status_code == 201
    job_id = created.json()["job"]["id"]
    fake_queue.items = [job_id]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-route",
    )

    backtests_page = client.get("/backtests/")
    assert backtests_page.status_code == 200
    page = _props(backtests_page)
    assert page["jobs"][0]["id"] == job_id
    assert page["options"]["profiles"] == list(BACKTEST_PROFILES)
    assert page["options"]["cash_presets"] == [1_000_000, 2_500_000]
    detail_page = client.get(f"/backtests/{job_id}/")
    assert detail_page.status_code == 200
    detail = _props(detail_page)
    assert detail["job"]["id"] == job_id
    assert detail["report"]["report_id"] == "BT-SYN-2026-001"
    assert detail["report"]["metrics"]["recovery_days"] is None
    api = client.get("/api/backtests")
    assert api.status_code == 200
    assert api.json()["status"] == "AVAILABLE"
    assert api.json()["report"]["schema"] == "backtest-report@v1"
    assert api.json()["jobs"][0]["id"] == job_id
    paper_page = client.get("/paper/")
    assert paper_page.status_code == 200
    assert _props(paper_page)["paper"]["status"] == "AVAILABLE"
    assert _props(paper_page)["paper"]["report"]["promotion_status"] == "NONE"
    assert client.get("/api/paper").json()["report"]["schema"] == "paper-report@v1"
    assert "SANDBOXED_FIXTURE_REPLAY" in detail_page.content.decode()

    csv_response = client.get(f"/exports/backtest/{job_id}/")
    assert csv_response.status_code == 200
    assert csv_response["Content-Type"].startswith("text/csv")
    assert "attachment" in csv_response["Content-Disposition"]
    assert csv_response["X-Content-Type-Options"] == "nosniff"
    assert csv_response["Cache-Control"].startswith("no-store")
    csv_text = csv_response.content.decode()
    assert "'=CMD() custom reason" in csv_text
    assert "trade_id,position_id,symbol" in csv_text
    assert "T-SYN-001" in csv_text

    other_client, _ = _client("other-7def")
    assert other_client.get(f"/backtests/{job_id}/").status_code == 404
    assert other_client.get("/api/backtests").json()["jobs"] == []
    assert other_client.get(f"/exports/backtest/{job_id}/").status_code == 404
    assert client.get(f"/backtests/{job_id}/", HTTP_X_INERTIA="true").status_code == 200
    assert "encryptHistory" in detail_page.content.decode()
    assert client.get("/backtests/")["Cache-Control"].startswith("no-store")
    assert client.get("/backtests/")["X-Content-Type-Options"] == "nosniff"

    anonymous = Client()
    for page_path, api_path in (
        ("/backtests/", "/api/backtests"),
        ("/paper/", "/api/paper"),
        ("/portfolio/", "/api/portfolio"),
        ("/intelligence/", "/api/intelligence"),
        ("/monitoring/", "/api/monitoring"),
    ):
        assert anonymous.get(page_path).status_code == 302
        assert anonymous.get(page_path, HTTP_X_INERTIA="true").status_code == 401
        assert anonymous.get(api_path).status_code == 401
        assert anonymous.post(page_path).status_code == 302
        assert anonymous.post(api_path).status_code == 401
        assert client.post(page_path).status_code == 405
        assert client.post(api_path).status_code == 405
    assert client.post(f"/exports/backtest/{job_id}/").status_code == 405
    assert client.delete("/api/jobs").status_code == 405


def test_intelligence_and_monitoring_qualified_filtering(
    tmp_path: Path, settings: Any
) -> None:
    directory = tmp_path / "intelligence"
    directory.mkdir()
    intelligence = json.loads(
        (FIXTURES / "intelligence" / "intelligence.json").read_text(encoding="utf-8")
    )
    intelligence["gates"][0]["status"] = "QUALIFIED"
    intelligence["gates"][0]["reason_code"] = "PHASE5_QUALIFIED"
    intelligence["evidence"] = [
        {
            "id": "EV-1",
            "capability": "events_news_conditions",
            "title": "Qualified synthetic evidence",
            "summary": "Dated evidence qualified for display.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "source_label": "Sanitized fixture",
            "qualified": True,
        },
        {
            "id": "EV-2",
            "capability": "events_news_conditions",
            "title": "Unqualified hidden evidence",
            "summary": "Must not display.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "source_label": "Sanitized fixture",
            "qualified": False,
        },
        {
            "id": "EV-3",
            "capability": "regime_signal_decay_monitoring",
            "title": "Gate-blocked evidence",
            "summary": "Must not display while #567 is unavailable.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "source_label": "Sanitized fixture",
            "qualified": True,
        },
    ]
    intelligence["alternative_explanations"] = [
        {
            "id": "ALT-1",
            "capability": "events_news_conditions",
            "topic": "Alternative explanation",
            "explanation": "Consider an alternative explanation.",
            "evidence_refs": ["EV-1"],
            "qualified": True,
        }
    ]
    intelligence["alerts"] = [
        {
            "id": "AL-1",
            "severity": "WARNING",
            "title": "Qualified alert",
            "detail": "Dated alert detail.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "capability": "events_news_conditions",
            "qualified": True,
        }
    ]
    _write_json(directory / "intelligence.json", intelligence)
    monitoring = json.loads(
        (FIXTURES / "intelligence" / "monitoring.json").read_text(encoding="utf-8")
    )
    monitoring["statuses"] = [
        {
            "id": "MON-1",
            "name": "Signal decay desk check",
            "status": "STALE",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "detail": "Unqualified fixture status withheld.",
            "qualified": True,
        }
    ]
    _write_json(directory / "monitoring.json", monitoring)
    settings.SWING_WEB_INTELLIGENCE_DIR = directory

    loaded = load_intelligence_snapshot()
    assert loaded["status"] == "AVAILABLE"
    snapshot = loaded["snapshot"]
    assert [item["id"] for item in snapshot["evidence"]] == ["EV-1"]
    assert snapshot["withheld_counts"]["evidence"] == 2
    assert snapshot["alerts"][0]["id"] == "AL-1"
    assert snapshot["gates"][0]["status"] == "QUALIFIED"
    assert snapshot["gates"][1]["status"] == "UNAVAILABLE"
    monitoring_loaded = load_monitoring_snapshot()
    assert monitoring_loaded["status"] == "AVAILABLE"
    assert monitoring_loaded["snapshot"]["statuses"] == []
    assert monitoring_loaded["snapshot"]["withheld_counts"]["statuses"] == 1
    assert monitoring_loaded["snapshot"]["gate"]["status"] == "UNAVAILABLE"

    client, _ = _client()
    intelligence_page = client.get("/intelligence/")
    assert intelligence_page.status_code == 200
    assert "Qualified synthetic evidence" in intelligence_page.content.decode()
    assert "Unqualified hidden evidence" not in intelligence_page.content.decode()
    assert "Gate-blocked evidence" not in intelligence_page.content.decode()
    assert "#571" in intelligence_page.content.decode()
    assert "#567" in intelligence_page.content.decode()
    monitoring_page = client.get("/monitoring/")
    assert monitoring_page.status_code == 200
    assert "Signal decay desk check" not in monitoring_page.content.decode()
    assert "PHASE5_QUALIFICATION_UNAVAILABLE" in monitoring_page.content.decode()
    api = client.get("/api/intelligence").json()
    assert api["status"] == "AVAILABLE"
    assert api["snapshot"]["evidence"][0]["id"] == "EV-1"
    assert (
        client.get("/api/monitoring").json()["snapshot"]["gate"]["status"]
        == "UNAVAILABLE"
    )

    (directory / "intelligence.json").write_text(
        json.dumps({**intelligence, "schema": "wrong"}), encoding="utf-8"
    )
    broken = load_intelligence_snapshot()
    assert broken["status"] == "UNAVAILABLE"
    assert broken["reason"] == "MALFORMED_INTELLIGENCE_SNAPSHOT"
    assert {gate["status"] for gate in broken["gates"]} == {"UNAVAILABLE"}


def test_phase7def_default_fixtures_have_no_qualified_items_and_public_assets_safe() -> (
    None
):
    assert load_portfolio_snapshot()["status"] == "AVAILABLE"
    assert load_backtest_report()["status"] == "AVAILABLE"
    assert load_paper_report()["status"] == "AVAILABLE"
    intelligence = load_intelligence_snapshot()
    assert intelligence["status"] == "AVAILABLE"
    assert intelligence["snapshot"]["evidence"] == []
    assert intelligence["snapshot"]["alerts"] == []
    assert {gate["status"] for gate in intelligence["gates"]} == {"UNAVAILABLE"}
    monitoring = load_monitoring_snapshot()
    assert monitoring["status"] == "AVAILABLE"
    assert monitoring["snapshot"]["statuses"] == []
    assert monitoring["snapshot"]["gate"]["status"] == "UNAVAILABLE"
    assert copy.deepcopy(monitoring["gates"]) == monitoring["gates"]


def _load_fixture_json(folder: str, name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / folder / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("gate_status", ["BLOCKED", "UNPROVEN", "UNAVAILABLE"])
def test_portfolio_withholds_rows_until_phase1_gate_verified(
    tmp_path: Path, settings: Any, gate_status: str
) -> None:
    raw = _load_fixture_json("portfolio", "portfolio.json")
    raw["evidence_gate"]["status"] = gate_status
    _write_json(tmp_path / "portfolio.json", raw)
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    loaded = load_portfolio_snapshot()
    assert loaded == {
        "status": "UNAVAILABLE",
        "reason": "PHASE1_GATE_NOT_VERIFIED",
        "portfolio": None,
    }
    client, _ = _client()
    api = client.get("/api/portfolio")
    assert api.status_code == 200
    assert api.json()["status"] == "UNAVAILABLE"
    assert api.json()["reason"] == "PHASE1_GATE_NOT_VERIFIED"
    assert api.json()["portfolio"] is None
    assert "NORTHSTAR" not in api.content.decode()
    page = client.get("/portfolio/")
    assert page.status_code == 200
    assert "PHASE1_GATE_NOT_VERIFIED" in page.content.decode()
    assert "NORTHSTAR" not in page.content.decode()


def test_non_string_enums_fail_closed_across_all_five_loaders(
    tmp_path: Path, settings: Any
) -> None:
    portfolio = _load_fixture_json("portfolio", "portfolio.json")
    portfolio["classification"] = []
    _write_json(tmp_path / "portfolio.json", portfolio)
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    assert load_portfolio_snapshot() == {
        "status": "UNAVAILABLE",
        "reason": "MALFORMED_PORTFOLIO_SNAPSHOT",
        "portfolio": None,
    }

    portfolio_nested = _load_fixture_json("portfolio", "portfolio.json")
    portfolio_nested["commitments"][0]["kind"] = {}
    _write_json(tmp_path / "portfolio.json", portfolio_nested)
    assert load_portfolio_snapshot()["reason"] == "MALFORMED_PORTFOLIO_SNAPSHOT"

    backtest = _load_fixture_json("evaluation", "backtest.json")
    backtest["classification"] = []
    _write_json(tmp_path / "backtest.json", backtest)
    paper = _load_fixture_json("evaluation", "paper.json")
    paper["profiles"][0]["status"] = {}
    _write_json(tmp_path / "paper.json", paper)
    settings.SWING_WEB_EVALUATION_DIR = tmp_path
    assert load_backtest_report()["reason"] == "MALFORMED_BACKTEST_REPORT"
    assert load_paper_report()["reason"] == "MALFORMED_PAPER_REPORT"

    intelligence = _load_fixture_json("intelligence", "intelligence.json")
    intelligence["gates"][0]["status"] = []
    _write_json(tmp_path / "intelligence.json", intelligence)
    monitoring = _load_fixture_json("intelligence", "monitoring.json")
    monitoring["classification"] = {}
    _write_json(tmp_path / "monitoring.json", monitoring)
    settings.SWING_WEB_INTELLIGENCE_DIR = tmp_path
    assert load_intelligence_snapshot()["reason"] == "MALFORMED_INTELLIGENCE_SNAPSHOT"
    assert load_monitoring_snapshot()["reason"] == "MALFORMED_MONITORING_SNAPSHOT"
