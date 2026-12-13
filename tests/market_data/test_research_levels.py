from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest

from swing_trading_ai_assistant.market_data import research_levels as module
from swing_trading_ai_assistant.market_data import swing_analysis_cli as cli
from swing_trading_ai_assistant.market_data.research_tier import (
    analysis_identity_sha256,
)

_FORBIDDEN = {
    "target",
    "reward",
    "take_profit",
    "recommendation",
    "buy",
    "sell",
    "hold",
}


def _member(**overrides: object) -> dict[str, object]:
    member: dict[str, object] = {
        "symbol": "TEST",
        "isin": "INE000000001",
        "exchange": "NSE",
        "latest_session": "2026-03-20",
        "atr20": "10.00",
        "atr_percent": "10.00",
        "levels": {
            "broken_high": "100.00",
            "structural_stop": "90.00",
            "structural_stop_source": "POLICY_STRUCTURAL",
            "risk_per_share": "10.00",
            "risk_atr": "1.00",
            "extension_atr": "0.00",
            "resistance": [
                {
                    "kind": "SWING_HIGH",
                    "price": "112.00",
                    "touches": 3,
                    "last_session": "2026-03-18",
                },
                {
                    "kind": "SWING_HIGH",
                    "price": "120.00",
                    "touches": 2,
                    "last_session": "2026-03-12",
                },
            ],
            "support": [
                {
                    "kind": "SWING_LOW",
                    "price": "95.00",
                    "touches": 2,
                    "last_session": "2026-03-15",
                }
            ],
            "nearest_resistance": {
                "kind": "SWING_HIGH",
                "price": "112.00",
                "touches": 3,
                "last_session": "2026-03-18",
            },
            "nearest_support": {
                "kind": "SWING_LOW",
                "price": "95.00",
                "touches": 2,
                "last_session": "2026-03-15",
            },
            "resistance_distance_atr": "1.20",
            "support_distance_atr": "0.50",
        },
        "analysis_identity_sha256": "b" * 64,
    }
    member.update(overrides)
    return member


def _analysis(member: dict[str, object] | None = None) -> dict[str, object]:
    document: dict[str, object] = {
        "schema": "swing-analysis@v2",
        "scan_result_identity_sha256": "a" * 64,
        "members": [member or _member()],
    }
    document["report_identity_sha256"] = analysis_identity_sha256(document)
    return document


def _scan(
    *, identity: str = "a" * 64, price: str | None = "100.00"
) -> dict[str, object]:
    candidate: dict[str, object] = {"symbol": "TEST"}
    if price is not None:
        candidate["candidate_summary"] = {"current_price_inr": price}
    return {
        "schema": "swing-trade-scan@v3",
        "result_identity_sha256": identity,
        "candidates": [candidate],
    }


def _keys(value: object) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(str(key))
            found |= _keys(item)
    elif isinstance(value, list):
        for item in value:
            found |= _keys(item)
    return found


def test_available_levels_are_exact_and_not_targets() -> None:
    report = module.build_research_levels_report(
        _analysis(),
        _scan(),
        analysis_document_sha256="c" * 64,
        scan_document_sha256="d" * 64,
    )
    member = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert member["schema"] == "research-levels@v1"
    assert member["status"] == "AVAILABLE"
    assert member["current_price_inr"] == "100.00"
    assert member["nearest_resistance"]["price_inr"] == "112.00"  # type: ignore[index]
    assert member["nearest_resistance"]["distance_inr"] == "12.00"  # type: ignore[index]
    assert member["nearest_resistance"]["distance_range"] == "1.20"  # type: ignore[index]
    assert member["nearest_support"]["price_inr"] == "95.00"  # type: ignore[index]
    assert member["nearest_support"]["distance_inr"] == "5.00"  # type: ignore[index]
    assert member["nearest_support"]["distance_range"] == "0.50"  # type: ignore[index]
    assert member["not_a_target"] is True
    assert len(cast(list[object], member["resistance_levels"])) == 2
    assert len(cast(list[object], member["support_levels"])) == 1
    assert len(str(member["identity_sha256"])) == 64
    assert report["source_identity_verified"] is True
    assert not (_FORBIDDEN & _keys(report))


def test_one_sided_levels_are_partial() -> None:
    member = _member()
    levels = cast(dict[str, object], member["levels"])
    levels["resistance"] = []
    levels["nearest_resistance"] = None
    report = module.build_research_levels_report(_analysis(member), _scan())
    result = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert result["status"] == "PARTIAL"
    assert "NO_RESISTANCE_ABOVE_CLOSE" in cast(list[str], result["limitations"])


def test_missing_range20_is_partial_and_distances_are_null() -> None:
    member = _member()
    member["atr20"] = None
    levels = cast(dict[str, object], member["levels"])
    levels["resistance_distance_atr"] = None
    levels["support_distance_atr"] = None
    report = module.build_research_levels_report(_analysis(member), _scan())
    result = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert result["status"] == "PARTIAL"
    assert "RANGE20_UNAVAILABLE" in cast(list[str], result["limitations"])
    assert result["nearest_resistance"]["distance_range"] is None  # type: ignore[index]


def test_no_levels_is_unavailable() -> None:
    member = _member()
    levels = cast(dict[str, object], member["levels"])
    levels.update(
        {
            "resistance": [],
            "support": [],
            "nearest_resistance": None,
            "nearest_support": None,
        }
    )
    report = module.build_research_levels_report(_analysis(member), _scan())
    result = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert result["status"] == "UNAVAILABLE"
    assert "NO_ADMITTED_LEVELS" in cast(list[str], result["limitations"])


def test_missing_current_price_is_unavailable() -> None:
    report = module.build_research_levels_report(_analysis(), _scan(price=None))
    result = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert result["status"] == "UNAVAILABLE"
    assert "CURRENT_PRICE_UNAVAILABLE" in cast(list[str], result["limitations"])
    assert result["nearest_resistance"] is None
    assert result["nearest_support"] is None


def test_scan_analysis_identity_mismatch_fails_closed() -> None:
    with pytest.raises(ValueError, match="identities do not match"):
        module.build_research_levels_report(_analysis(), _scan(identity="b" * 64))


def test_unknown_symbol_fails_closed() -> None:
    with pytest.raises(ValueError, match="symbol not found"):
        module.build_research_levels_report(_analysis(), _scan(), symbol="OTHER")


def test_publication_gate_rejects_target_field() -> None:
    report = module.build_research_levels_report(_analysis(), _scan())
    report["target_price_inr"] = "120.00"
    with pytest.raises(ValueError, match="forbidden level field"):
        module.assert_publishable(report)


def test_publication_gate_rejects_advice_wording() -> None:
    report = module.build_research_levels_report(_analysis(), _scan())
    report["note"] = "Buy at 100 with a target price of 120"
    with pytest.raises(ValueError, match="forbidden advice wording"):
        module.assert_publishable(report)


def test_publication_gate_accepts_not_a_target_disclaimer() -> None:
    report = module.build_research_levels_report(_analysis(), _scan())
    module.assert_publishable(report)
    assert report["publication_gate"] == "PASS"
    member = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert member["not_a_target"] is True


def test_nearest_distance_range_reuses_analysis_value() -> None:
    member = _member()
    levels = cast(dict[str, object], member["levels"])
    levels["resistance_distance_range"] = "9.99"
    report = module.build_research_levels_report(_analysis(member), _scan())
    result = cast(dict[str, object], report["members"][0])  # type: ignore[index]
    assert result["nearest_resistance"]["distance_range"] == "9.99"  # type: ignore[index]


def test_report_is_deterministic() -> None:
    first = module.build_research_levels_report(_analysis(), _scan())
    second = module.build_research_levels_report(_analysis(), _scan())
    assert first == second


def test_tampered_analysis_identity_fails_closed() -> None:
    analysis = _analysis()
    analysis["members"] = []
    with pytest.raises(ValueError, match="identity is not verified"):
        module.build_research_levels_report(analysis, _scan())


def test_unsupported_analysis_schema_fails_closed() -> None:
    analysis = _analysis()
    analysis["schema"] = "swing-analysis@v1"
    with pytest.raises(ValueError, match="unsupported analysis schema"):
        module.build_research_levels_report(analysis, _scan())


def test_table_has_no_advice_wording() -> None:
    report = module.build_research_levels_report(_analysis(), _scan())
    table = module.render_research_levels_table(report).casefold()
    for phrase in module._FORBIDDEN_PHRASES:  # pyright: ignore[reportPrivateUsage]
        assert phrase not in table


def test_cli_levels_rejects_lifecycle_combination(tmp_path: Path, capsys) -> None:
    code = cli.main(
        [
            "--levels",
            "--lifecycle",
            "--scan-json",
            str(tmp_path / "scan.json"),
            "--analysis-json",
            str(tmp_path / "analysis.json"),
            "--output",
            "json",
        ]
    )
    assert code == 1
    assert "swing analysis unavailable: ValueError" in capsys.readouterr().err


def test_cli_levels_rejects_relative_path(capsys) -> None:
    code = cli.main(
        [
            "--levels",
            "--scan-json",
            "scan.json",
            "--analysis-json",
            "analysis.json",
            "--output",
            "json",
        ]
    )
    assert code == 1
    assert "swing analysis unavailable: ValueError" in capsys.readouterr().err


def test_cli_levels_rejects_storage_root(tmp_path: Path, capsys) -> None:
    code = cli.main(
        [
            "--levels",
            "--storage-root",
            str(tmp_path),
            "--scan-json",
            str(tmp_path / "scan.json"),
            "--analysis-json",
            str(tmp_path / "analysis.json"),
            "--output",
            "json",
        ]
    )
    assert code == 1
    assert "swing analysis unavailable: ValueError" in capsys.readouterr().err


def test_cli_levels_json(tmp_path: Path, monkeypatch, capsys) -> None:
    analysis = _analysis()
    scan = _scan()
    monkeypatch.setattr(cli, "_read_analysis", lambda path: (analysis, "c" * 64))
    monkeypatch.setattr(cli, "_read_scan", lambda path: (scan, "d" * 64))

    code = cli.main(
        [
            "--levels",
            "--scan-json",
            str(tmp_path / "scan.json"),
            "--analysis-json",
            str(tmp_path / "analysis.json"),
            "--symbol",
            "TEST",
            "--output",
            "json",
        ]
    )

    assert code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["schema"] == "research-levels-report@v1"
    assert captured["members"][0]["symbol"] == "TEST"
    assert captured["members"][0]["status"] == "AVAILABLE"


def test_cli_levels_table(tmp_path: Path, monkeypatch, capsys) -> None:
    analysis = _analysis()
    scan = _scan()
    monkeypatch.setattr(cli, "_read_analysis", lambda path: (analysis, "c" * 64))
    monkeypatch.setattr(cli, "_read_scan", lambda path: (scan, "d" * 64))

    code = cli.main(
        [
            "--levels",
            "--scan-json",
            str(tmp_path / "scan.json"),
            "--analysis-json",
            str(tmp_path / "analysis.json"),
            "--output",
            "table",
        ]
    )

    assert code == 0
    output = capsys.readouterr().out
    assert "DESCRIPTIVE STRUCTURAL LEVELS" in output
    assert "TEST" in output
    assert "112.00" in output
