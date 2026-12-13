import json
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data.research_tier import (
    POLICY_GATE_IDS,
    SCHEMA_V2,
    TIER_INSUFFICIENT,
    TIER_NOT_QUALIFIED,
    TIER_RESEARCH_QUALIFIED,
    TIER_RESEARCH_WATCH,
    analysis_identity_sha256,
    build_research_tier_report,
    evaluate_research_tier,
    evaluate_research_tier_v2,
    render_research_tier_table,
    summarize_research_tiers,
)
from swing_trading_ai_assistant.market_data.swing_analysis_cli import main


def _gate(
    gate_id: str,
    status: str,
    observed: object = None,
) -> dict[str, object]:
    return {
        "id": gate_id,
        "status": status,
        "observed": observed,
        "requirement": gate_id,
    }


def _member(
    symbol: str,
    *,
    event_volume: object,
    prior_median: object,
    weekly_trend: str,
    above_twenty_week_average: bool,
    candle_direction: str,
    candle_body: str,
    risk_atr: str,
    atr_status: str = "PASS",
    retest_status: str = "PASS",
    demand_status: str = "PASS",
    extension_status: str = "PASS",
    risk_status: str = "PASS",
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "volume": {
            "event_volume": event_volume,
            "prior_median": prior_median,
        },
        "weekly": {
            "trend": weekly_trend,
            "above_twenty_week_average": above_twenty_week_average,
        },
        "levels": {"risk_atr": risk_atr},
        "policy": {
            "gates": [
                _gate("ATR_AVAILABLE", atr_status, "20.00"),
                _gate("RETEST_CONFIRMED", retest_status, "RETEST_CONFIRMED"),
                _gate("DEMAND_ZONE_VALID", demand_status, {}),
                _gate("EXTENSION_WITHIN_2_ATR", extension_status, "1.00"),
                _gate("RISK_POSITIVE", risk_status, "2.00"),
                _gate(
                    "CANDLE_BODY_QUALITY",
                    "PASS",
                    {
                        "direction": candle_direction,
                        "body_percent": candle_body,
                    },
                ),
            ]
        },
    }


def _bankbaroda() -> dict[str, object]:
    return _member(
        "BANKBARODA",
        event_volume=8094872,
        prior_median="6493085.50",
        weekly_trend="RANGE_OR_TRANSITION",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="97.03",
        risk_atr="3.06",
        retest_status="PENDING",
    )


def _unionbank() -> dict[str, object]:
    return _member(
        "UNIONBANK",
        event_volume=20550962,
        prior_median="13917199.00",
        weekly_trend="DOWNTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="71.11",
        risk_atr="2.22",
    )


def _bse() -> dict[str, object]:
    return _member(
        "BSE",
        event_volume=3042975,
        prior_median="4286852.50",
        weekly_trend="RANGE_OR_TRANSITION",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="53.13",
        risk_atr="2.87",
    )


def _bhartiartl() -> dict[str, object]:
    return _member(
        "BHARTIARTL",
        event_volume=13054163,
        prior_median="6946230.00",
        weekly_trend="DOWNTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="91.50",
        risk_atr="4.60",
    )


def _analysis_document(members: list[dict[str, object]]) -> dict[str, object]:
    document: dict[str, object] = {
        "schema": "swing-analysis@v2",
        "members": members,
    }
    document["report_identity_sha256"] = analysis_identity_sha256(document)
    return document


def _strengths(result: dict[str, object]) -> dict[str, object]:
    return {
        str(gate["id"]): gate["strength"]
        for gate in result["soft_gates"]  # type: ignore[index]
    }


def test_bankbaroda_is_research_watch() -> None:
    result = evaluate_research_tier(_bankbaroda())
    assert result["tier"] == TIER_RESEARCH_WATCH
    assert _strengths(result) == {
        "VOLUME_EXPANSION": "MODERATE",
        "WEEKLY_TREND_UP": "MODERATE",
        "CANDLE_BODY_QUALITY": "STRONG",
    }


def test_unionbank_is_research_watch() -> None:
    result = evaluate_research_tier(_unionbank())
    assert result["tier"] == TIER_RESEARCH_WATCH
    assert _strengths(result)["WEEKLY_TREND_UP"] == "WEAK"
    assert _strengths(result)["VOLUME_EXPANSION"] == "MODERATE"


def test_bse_is_research_watch() -> None:
    result = evaluate_research_tier(_bse())
    assert result["tier"] == TIER_RESEARCH_WATCH
    assert _strengths(result)["VOLUME_EXPANSION"] == "WEAK"
    assert _strengths(result)["CANDLE_BODY_QUALITY"] == "MODERATE"


def test_bhartiartl_fails_the_risk_ceiling() -> None:
    result = evaluate_research_tier(_bhartiartl())
    assert result["tier"] == TIER_NOT_QUALIFIED
    assert "RISK_WITHIN_3_5_RANGE_FAIL" in result["flags"]


def test_all_strong_is_research_qualified() -> None:
    member = _member(
        "STRONG",
        event_volume=200,
        prior_median=100,
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
    )
    assert evaluate_research_tier(member)["tier"] == TIER_RESEARCH_QUALIFIED


def test_hard_failure_is_not_qualified() -> None:
    member = _member(
        "EXTENDED",
        event_volume=200,
        prior_median=100,
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
        extension_status="FAIL",
    )
    assert evaluate_research_tier(member)["tier"] == TIER_NOT_QUALIFIED


def test_structural_failure_blocks() -> None:
    member = _member(
        "BELOWZONE",
        event_volume=200,
        prior_median=100,
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
        demand_status="FAIL",
    )
    assert evaluate_research_tier(member)["tier"] == TIER_NOT_QUALIFIED


def test_hard_unavailable_is_insufficient() -> None:
    member = _member(
        "NOATR",
        event_volume=200,
        prior_median=100,
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
        atr_status="UNAVAILABLE",
    )
    assert evaluate_research_tier(member)["tier"] == TIER_INSUFFICIENT


def test_two_weak_soft_gates_are_not_qualified() -> None:
    member = _member(
        "TWOWEAK",
        event_volume=50,
        prior_median=100,
        weekly_trend="DOWNTREND",
        above_twenty_week_average=False,
        candle_direction="BEARISH",
        candle_body="10",
        risk_atr="2.00",
    )
    assert evaluate_research_tier(member)["tier"] == TIER_NOT_QUALIFIED


def test_summary_and_report_counts() -> None:
    members = [
        {**_bankbaroda(), "research_tier": evaluate_research_tier(_bankbaroda())},
        {**_unionbank(), "research_tier": evaluate_research_tier(_unionbank())},
        {**_bse(), "research_tier": evaluate_research_tier(_bse())},
        {**_bhartiartl(), "research_tier": evaluate_research_tier(_bhartiartl())},
    ]
    summary = summarize_research_tiers(members)
    assert summary["tier_counts"] == {
        TIER_RESEARCH_QUALIFIED: 0,
        TIER_RESEARCH_WATCH: 3,
        TIER_NOT_QUALIFIED: 1,
        TIER_INSUFFICIENT: 0,
    }
    report = build_research_tier_report({"members": members})
    assert report["tier_counts"] == summary["tier_counts"]
    assert [member["tier"] for member in report["members"]] == [
        TIER_RESEARCH_WATCH,
        TIER_RESEARCH_WATCH,
        TIER_RESEARCH_WATCH,
        TIER_NOT_QUALIFIED,
    ]


def test_cli_reads_analysis_without_provider(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    analysis = _analysis_document([_bankbaroda(), _bhartiartl()])
    path = tmp_path / "analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")
    assert (
        main(["--research-tier", "--analysis-json", str(path), "--output", "json"]) == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "swing-analysis-research-tier-report@v1"
    assert payload["tier_counts"][TIER_RESEARCH_WATCH] == 1
    assert payload["tier_counts"][TIER_NOT_QUALIFIED] == 1


def test_cli_table_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    analysis = _analysis_document([_bankbaroda()])
    path = tmp_path / "analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")
    assert (
        main(["--research-tier", "--analysis-json", str(path), "--output", "table"])
        == 0
    )
    output = capsys.readouterr().out
    assert "PROVISIONAL_RESEARCH" in output
    assert "BANKBARODA" in output
    assert "RESEARCH_WATCH" in output


def test_forged_artifact_label_is_ignored() -> None:
    forged = {**_bankbaroda(), "research_tier": {"tier": "QUALIFIED"}}
    report = build_research_tier_report(_analysis_document([forged]))
    assert report["members"][0]["tier"] == TIER_RESEARCH_WATCH


def test_cli_rejects_unverified_analysis(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    analysis = _analysis_document([_bankbaroda()])
    analysis["report_identity_sha256"] = "deadbeef"
    path = tmp_path / "analysis.json"
    path.write_text(json.dumps(analysis), encoding="utf-8")
    assert (
        main(["--research-tier", "--analysis-json", str(path), "--output", "json"]) == 1
    )
    assert "swing analysis unavailable" in capsys.readouterr().err


def test_impossible_soft_values_do_not_reach_top_tier() -> None:
    for body in ("1000", "-5"):
        member = _member(
            "BADBODY",
            event_volume=200,
            prior_median=100,
            weekly_trend="UPTREND",
            above_twenty_week_average=True,
            candle_direction="BULLISH",
            candle_body=body,
            risk_atr="2.00",
        )
        assert evaluate_research_tier(member)["tier"] != TIER_RESEARCH_QUALIFIED
    volume = _member(
        "BADVOLUME",
        event_volume=10**20,
        prior_median="100",
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
    )
    assert evaluate_research_tier(volume)["tier"] != TIER_RESEARCH_QUALIFIED
    quotient = _member(
        "BADQUOTIENT",
        event_volume=10**18,
        prior_median="1e-18",
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
    )
    result = evaluate_research_tier(quotient)
    assert result["tier"] != TIER_RESEARCH_QUALIFIED
    assert _strengths(result)["VOLUME_EXPANSION"] == "UNAVAILABLE"


def test_extreme_risk_is_insufficient() -> None:
    member = _member(
        "BADRISK",
        event_volume=200,
        prior_median=100,
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="1e999999",
    )
    assert evaluate_research_tier(member)["tier"] == TIER_INSUFFICIENT


def test_unknown_precomputed_tier_counts_as_insufficient() -> None:
    summary = summarize_research_tiers(
        [{"symbol": "X", "research_tier": {"tier": "QUALIFIED"}}]
    )
    assert summary["tier_counts"][TIER_INSUFFICIENT] == 1


def test_cli_table_and_invalid_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "analysis.json"
    path.write_text(
        json.dumps({"schema": "not-swing-analysis", "members": []}),
        encoding="utf-8",
    )
    assert (
        main(["--research-tier", "--analysis-json", str(path), "--output", "table"])
        == 1
    )
    assert "swing analysis unavailable" in capsys.readouterr().err


def test_report_includes_all_strict_policy_gates() -> None:
    member = _member(
        "GATES",
        event_volume=200,
        prior_median=100,
        weekly_trend="DOWNTREND",
        above_twenty_week_average=False,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
    )
    member["policy"]["gates"] = [
        _gate("RANGE20_AVAILABLE", "PASS", "10.00"),
        _gate("VOLUME_EXPANSION", "PASS", "2.00"),
        _gate(
            "CANDLE_BODY_QUALITY",
            "PASS",
            {"direction": "BULLISH", "body_percent": "80.00"},
        ),
        _gate("RETEST_CONFIRMED", "PENDING", "NO_RETEST"),
        _gate("WEEKLY_TREND_UP", "FAIL", "DOWNTREND"),
        _gate("DEMAND_ZONE_VALID", "PASS", {}),
        _gate("EXTENSION_WITHIN_2_RANGE", "FAIL", "2.50"),
        _gate("RISK_POSITIVE", "PASS", "2.00"),
    ]
    report = build_research_tier_report({"members": [member]})
    gates = report["members"][0]["policy_gates"]
    assert [gate["id"] for gate in gates] == list(POLICY_GATE_IDS)
    statuses = {gate["id"]: gate["status"] for gate in gates}
    assert statuses["RETEST_CONFIRMED"] == "PENDING"
    assert statuses["WEEKLY_TREND_UP"] == "FAIL"
    assert statuses["EXTENSION_WITHIN_2_RANGE"] == "FAIL"
    table = render_research_tier_table(report)
    assert "Strict policy gates" in table
    assert "GATES" in table
    assert "PASS" in table
    assert "FAIL" in table
    assert "PEND" in table


def test_missing_policy_gate_is_unavailable_not_passed() -> None:
    member = _member(
        "PARTIAL",
        event_volume=200,
        prior_median=100,
        weekly_trend="UPTREND",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="80",
        risk_atr="2.00",
    )
    report = build_research_tier_report({"members": [member]})
    gates = report["members"][0]["policy_gates"]
    statuses = {gate["id"]: gate["status"] for gate in gates}
    assert statuses["VOLUME_EXPANSION"] == "UNAVAILABLE"
    assert statuses["WEEKLY_TREND_UP"] == "UNAVAILABLE"


def test_research_tier_v2_qualifies_leader_with_headroom_and_favorable_breadth() -> (
    None
):
    member = _member(
        "FORTIS",
        event_volume=3000000,
        prior_median="1500000",
        weekly_trend="RANGE_OR_TRANSITION",
        above_twenty_week_average=True,
        candle_direction="BULLISH",
        candle_body="85.00",
        risk_atr="4.20",
        retest_status="PENDING",
    )
    member["weekly"]["alignment"] = "ALIGNED_UP"  # type: ignore[index]
    member["event_candle"] = {
        "direction": "BULLISH",
        "body_percent": "85.00",
        "close_location_value": "0.90",
    }
    member["levels"]["effective_risk_atr"] = "2.50"  # type: ignore[index]
    member["levels"]["reward_to_resistance"] = "1.80"  # type: ignore[index]
    member["levels"]["nearest_resistance"] = {"price": "900.00"}  # type: ignore[index]
    member["relative_strength"] = {
        "excess_return_20d": "4.50",
        "excess_return_60d": "8.20",
    }
    member["breadth_context"] = {"regime_v2": "RECOVERY_THRUST"}

    v2 = evaluate_research_tier_v2(member)
    assert v2["schema"] == SCHEMA_V2
    assert v2["tier"] == TIER_RESEARCH_QUALIFIED
    assert "BREADTH_RECOVERY_THRUST" in v2["flags"]  # type: ignore[operator]

    # Frothy breadth demotes RESEARCH_QUALIFIED -> RESEARCH_WATCH
    member["breadth_context"] = {"regime_v2": "EXTENDED_FROTHY"}
    v2_frothy = evaluate_research_tier_v2(member)
    assert v2_frothy["tier"] == TIER_RESEARCH_WATCH
    assert "BREADTH_EXTENDED_FROTHY" in v2_frothy["flags"]  # type: ignore[operator]

    # Overhead wall < 1.0x effective risk flags OVERHEAD_WALL_NEAR
    member["breadth_context"] = {"regime_v2": "RECOVERY_THRUST"}
    member["levels"]["reward_to_resistance"] = "0.40"  # type: ignore[index]
    v2_wall = evaluate_research_tier_v2(member)
    assert v2_wall["tier"] == TIER_RESEARCH_WATCH
    assert "OVERHEAD_WALL_NEAR" in v2_wall["flags"]  # type: ignore[operator]


def test_research_tier_v2_cli_and_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    member = _unionbank()
    member["weekly"]["alignment"] = "ALIGNED_UP"  # type: ignore[index]
    member["levels"]["effective_risk_atr"] = "2.22"  # type: ignore[index]
    member["levels"]["nearest_resistance"] = None  # type: ignore[index]
    member["relative_strength"] = {
        "excess_return_20d": "2.00",
        "excess_return_60d": "3.00",
    }
    doc: dict[str, object] = {"schema": "swing-analysis@v2", "members": [member]}
    doc["report_identity_sha256"] = analysis_identity_sha256(doc)
    path = tmp_path / "analysis.json"
    path.write_text(json.dumps(doc), encoding="utf-8")

    code = main(
        [
            "--research-tier",
            "--analysis-json",
            str(path),
            "--tier-version",
            "v2",
            "--output",
            "table",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "UNIONBANK" in out
    assert TIER_RESEARCH_QUALIFIED in out


def test_zero_quantized_risk_range_does_not_fall_back_to_unavailable() -> None:
    member = _unionbank()
    member["levels"]["risk_range_units"] = "0.00"  # type: ignore[index]
    member["levels"]["effective_risk_range"] = "0.00"  # type: ignore[index]
    member["levels"].pop("risk_atr", None)  # type: ignore[attr-defined]
    member["levels"].pop("effective_risk_atr", None)  # type: ignore[attr-defined]
    v1_tier = evaluate_research_tier(member)
    v2_tier = evaluate_research_tier_v2(member)
    assert v1_tier["tier"] == TIER_RESEARCH_WATCH
    v1_gate = {g["id"]: g for g in v1_tier["hard_gates"]}  # type: ignore[index]
    assert v1_gate["RISK_WITHIN_3_5_RANGE"]["status"] == "PASS"
    assert v1_gate["RISK_WITHIN_3_5_RANGE"]["observed"] == "0.00"
    assert v2_tier["tier"] == TIER_NOT_QUALIFIED
    v2_gate = {g["id"]: g for g in v2_tier["hard_gates"]}  # type: ignore[index]
    assert v2_gate["EFFECTIVE_RISK_WITHIN_3_0_RANGE"]["status"] == "PASS"
    assert v2_gate["EFFECTIVE_RISK_WITHIN_3_0_RANGE"]["observed"] == "0.00"
