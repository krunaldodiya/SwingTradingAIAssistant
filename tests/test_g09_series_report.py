from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest


def _module() -> ModuleType:
    path = Path(__file__).parents[1] / "scripts" / "g09_series_report.py"
    spec = importlib.util.spec_from_file_location("g09_series_report", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_series_report_aggregates_pages(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _module()
    monkeypatch.setattr(module, "_select", lambda *args, **kwargs: ["a", "b"])

    def page(
        root: Path, handle: str, *, provider: str = "bharatstock"
    ) -> dict[str, object]:
        assert provider == "bharatstock"
        return {
            "handle": handle,
            "state": "COMPLETE",
            "scanner_runtime_code_identity_sha256": "a" * 64,
            "candidate_rows": 2,
            "candidate_hits": 1,
            "missed_opportunities": 0,
            "opportunities": 3,
        }

    monkeypatch.setattr(module, "_page", page)
    assert module.main(["--storage-root", str(tmp_path), "--output", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == "g09-series-report@v1"
    assert report["series_state"] == "COMPLETE"
    assert report["summary"] == {
        "pages": 2,
        "complete": 2,
        "partial": 0,
        "unavailable": 0,
        "candidate_rows": 4,
        "candidate_hits": 2,
        "missed_opportunities": 0,
        "opportunities": 6,
    }
    assert report["report_identity_sha256"]


def test_series_page_uses_grader_keyword(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _module()
    seen: list[str] = []

    def grade(
        root: Path,
        *,
        decision_evidence: str | None = None,
        provider: str = "bharatstock",
    ) -> dict[str, object]:
        assert root == tmp_path
        assert decision_evidence == "handle"
        assert provider == "nse-bhavcopy"
        seen.append("called")
        return {
            "report_state": "COMPLETE",
            "summary": {"candidate_rows": 1, "candidate_hits": 1},
            "window": {"decision_session": "2026-10-26", "state": "COMPLETE"},
            "page": {"scan_timestamp": "2026-10-26T15:00:00.000000Z"},
            "report_identity_sha256": "x",
        }

    monkeypatch.setattr(module, "grade_scan_decision_evidence_v1", grade)
    page = module._page(tmp_path, "handle", provider="nse-bhavcopy")
    assert seen == ["called"]
    assert page["state"] == "COMPLETE"
    assert page["candidate_rows"] == 1


def test_series_report_passes_and_records_the_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _module()
    seen: list[str] = []
    monkeypatch.setattr(module, "_select", lambda *args, **kwargs: ["a"])

    def page(
        root: Path, handle: str, *, provider: str = "bharatstock"
    ) -> dict[str, object]:
        seen.append(provider)
        return {
            "handle": handle,
            "state": "PARTIAL",
            "candidate_rows": 0,
            "candidate_hits": 0,
            "missed_opportunities": 0,
            "opportunities": 0,
        }

    monkeypatch.setattr(module, "_page", page)
    assert (
        module.main(
            [
                "--storage-root",
                str(tmp_path),
                "--provider",
                "nse-bhavcopy",
                "--output",
                "json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert seen == ["nse-bhavcopy"]
    assert report["selection"]["provider"] == "nse-bhavcopy"
    assert report["segments"][0]["provider"] == "nse-bhavcopy"
    assert report["series_state"] == "PENDING"


def test_series_report_groups_pages_by_scanner_segment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _module()
    monkeypatch.setattr(module, "_select", lambda *args, **kwargs: ["old", "new"])
    states = {
        "old": ("a" * 64, "COMPLETE"),
        "new": ("b" * 64, "PARTIAL"),
    }

    def page(
        root: Path, handle: str, *, provider: str = "bharatstock"
    ) -> dict[str, object]:
        identity, state = states[handle]
        return {
            "handle": handle,
            "state": state,
            "scanner_runtime_code_identity_sha256": identity,
            "candidate_rows": 0,
            "candidate_hits": 0,
            "missed_opportunities": 0,
            "opportunities": 0,
        }

    monkeypatch.setattr(module, "_page", page)
    assert module.main(["--storage-root", str(tmp_path), "--output", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    segments = {
        item["scanner_runtime_code_identity_sha256"]: item
        for item in report["segments"]
    }
    assert segments["a" * 64]["series_state"] == "COMPLETE"
    assert segments["b" * 64]["series_state"] == "PENDING"
    assert all(item["provider"] == "bharatstock" for item in report["segments"])
    assert report["series_state"] == "PENDING"


def test_series_page_keeps_the_recorded_identity_when_grading_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _module()
    monkeypatch.setattr(
        module,
        "read_scan_decision_evidence_metadata_v1",
        lambda root, handle: {
            "scan_timestamp": "2026-10-26T15:00:00.000000Z",
            "scanner_runtime_code_identity_sha256": "a" * 64,
        },
    )

    def refuse(*args: object, **kwargs: object) -> object:
        raise module.DecisionOpportunityUnavailable("OPPORTUNITY_STORAGE_UNAVAILABLE")

    monkeypatch.setattr(module, "grade_scan_decision_evidence_v1", refuse)
    page = module._page(tmp_path, "handle", provider="nse-bhavcopy")
    assert page["state"] == "UNAVAILABLE"
    assert page["scanner_runtime_code_identity_sha256"] == "a" * 64


def test_series_segment_does_not_hide_an_unavailable_page_with_the_same_identity(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _module()
    monkeypatch.setattr(module, "_select", lambda *args, **kwargs: ["old", "failed"])
    states = {
        "old": ("a" * 64, "COMPLETE"),
        "failed": ("a" * 64, "UNAVAILABLE"),
    }

    def page(
        root: Path, handle: str, *, provider: str = "bharatstock"
    ) -> dict[str, object]:
        identity, state = states[handle]
        return {
            "handle": handle,
            "state": state,
            "scanner_runtime_code_identity_sha256": identity,
            "candidate_rows": 0,
            "candidate_hits": 0,
            "missed_opportunities": 0,
            "opportunities": 0,
        }

    monkeypatch.setattr(module, "_page", page)
    assert module.main(["--storage-root", str(tmp_path), "--output", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    segment = next(
        item
        for item in report["segments"]
        if item["scanner_runtime_code_identity_sha256"] == "a" * 64
    )
    assert segment["pages"] == 2
    assert segment["complete"] == 1
    assert segment["unavailable"] == 1
    assert segment["series_state"] == "PENDING"


def test_series_selection_keeps_a_handle_with_unreadable_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _module()
    monkeypatch.setattr(
        module,
        "list_scan_decision_evidence_handles_v1",
        lambda root: ["good", "bad"],
    )

    def metadata(root: Path, handle: str) -> dict[str, object]:
        if handle == "bad":
            raise module.ScanDecisionEvidenceUnavailable(
                "DECISION_EVIDENCE_UNAVAILABLE"
            )
        return {"scan_timestamp": "2026-10-26T15:00:00.000000Z"}

    monkeypatch.setattr(module, "read_scan_decision_evidence_metadata_v1", metadata)
    assert module._select(tmp_path, None, True) == ["good", "bad"]
    assert module._select(tmp_path, "2026-10-01T00:00:00.000000Z", False) == ["good"]
