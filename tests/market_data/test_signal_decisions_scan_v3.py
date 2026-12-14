"""Unit, contract, and adversarial tests for signal-decisions scan v3."""

from __future__ import annotations

import hashlib
import io
import json
import os
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_current_stock_research import _NOW
from test_stock_eligibility_v3 import (
    _actions,
    _history,
    _immediate_successor_session,
    _Providers,
    _quote,
    _structure_observation,
)

import swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 as scan_module
import swing_trading_ai_assistant.market_data.signal_decisions_v3 as decision_module
import swing_trading_ai_assistant.market_data.stock_eligibility_v3 as stock_eligibility_v3_module
from swing_trading_ai_assistant.market_data.current_stock_research_v2 import (
    CurrentStockResearchResultV2,
)
from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    _SCAN_KEYS_V2,
)
from swing_trading_ai_assistant.market_data.scanner_observation_pair_state_v1 import (
    read_scanner_pair_state_v1,
)
from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
    BRIEF_SCHEMA,
    SCAN_SCHEMA,
    _evaluate_anti_manipulation_safety,
    _load_historical_bars_for_symbol,
    build_trade_brief,
    format_scan_table,
    scan_signal_decisions_v3,
)
from swing_trading_ai_assistant.market_data.signal_decisions_v3_cli import (
    main as cli_main,
)
from swing_trading_ai_assistant.market_data.stock_observations import (
    record_stock_observation_v1,
)

_SYMBOL = "RELIANCE"


def _install_providers(monkeypatch: pytest.MonkeyPatch, providers: _Providers) -> None:
    """Install one provider stack for both the scan safety and canonical policy paths."""

    def factory(*, clock: object) -> _Providers:
        return providers

    monkeypatch.setattr(stock_eligibility_v3_module, "_LiveProviders", factory)
    monkeypatch.setattr(decision_module, "_LiveProviders", factory)


def _write_adjusted_day_bars(storage_root: Path, rows: list[dict[str, object]]) -> None:
    directory = storage_root / "adjusted_daily" / "provider=bharatstock" / "request-a"
    directory.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "symbol": [row["symbol"] for row in rows],
            "session": [row["session"] for row in rows],
            "open": [row["open"] for row in rows],
            "high": [row["high"] for row in rows],
            "low": [row["low"] for row in rows],
            "close": [row["close"] for row in rows],
            "volume": [row["volume"] for row in rows],
        }
    )
    pq.write_table(table, directory / "data.parquet")


def test_load_historical_bars_filters_to_requested_symbol(tmp_path: Path) -> None:
    first = date(2026, 10, 12)
    second = date(2026, 10, 13)
    _write_adjusted_day_bars(
        tmp_path,
        [
            {
                "symbol": "ALPHA",
                "session": first,
                "open": 100,
                "high": 110,
                "low": 90,
                "close": 105,
                "volume": 1_000,
            },
            {
                "symbol": "ALPHA",
                "session": second,
                "open": 105,
                "high": 115,
                "low": 95,
                "close": 112,
                "volume": 2_000,
            },
            {
                "symbol": "ZULU",
                "session": first,
                "open": 500,
                "high": 510,
                "low": 490,
                "close": 505,
                "volume": 5_000,
            },
            {
                "symbol": "ZULU",
                "session": second,
                "open": 505,
                "high": 515,
                "low": 495,
                "close": 512,
                "volume": 6_000,
            },
        ],
    )

    bars = _load_historical_bars_for_symbol(tmp_path, "ALPHA")

    assert bars == {
        first: {
            "open": Decimal("100"),
            "high": Decimal("110"),
            "low": Decimal("90"),
            "close": Decimal("105"),
            "volume": 1_000,
        },
        second: {
            "open": Decimal("105"),
            "high": Decimal("115"),
            "low": Decimal("95"),
            "close": Decimal("112"),
            "volume": 2_000,
        },
    }


def test_scan_signal_decisions_v3_returns_valid_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    latest_session = source.admitted_sessions[-1]

    providers = _Providers(
        _quote(latest_session),
        _history(observation, volume=3_000_000),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    result = scan_signal_decisions_v3(
        tmp_path,
        symbols=(_SYMBOL,),
        clock=lambda: _NOW,
    )

    assert result["schema"] == SCAN_SCHEMA
    assert result["universe_type"] == "EXPLICIT"
    assert result["total_stocks_scanned"] == 1
    assert result["eligible_count"] == 1
    assert result["ineligible_count"] == 0
    assert result["unknown_count"] == 0
    assert "result_identity_sha256" in result


def test_produced_scan_keys_equal_retained_evidence_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    latest_session = source.admitted_sessions[-1]

    providers = _Providers(
        _quote(latest_session),
        _history(observation, volume=3_000_000),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    result = scan_signal_decisions_v3(
        tmp_path,
        symbols=(_SYMBOL,),
        clock=lambda: _NOW,
    )

    assert set(result) == _SCAN_KEYS_V2


def test_scan_signal_decisions_v3_invalid_inputs(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="invalid storage root"):
        scan_signal_decisions_v3(Path("relative/path"), symbols=(_SYMBOL,))

    with pytest.raises(ValueError, match="must supply 1 to 100 valid symbols"):
        scan_signal_decisions_v3(tmp_path, symbols=())

    with pytest.raises(
        ValueError, match="cannot supply both explicit symbols and a universe flag"
    ):
        scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), universe="NIFTY_100")

    with pytest.raises(ValueError, match="invalid symbol"):
        scan_signal_decisions_v3(tmp_path, symbols=("invalid symbol!",))


def test_format_scan_table_renders_summary_and_candidates() -> None:
    sample_scan: dict[str, object] = {
        "schema": SCAN_SCHEMA,
        "scan_timestamp": "2026-10-16T09:30:00.000000Z",
        "storage_root_sha256": "a" * 64,
        "universe_type": "EXPLICIT",
        "market_regime": {
            "regime": "RANGE_OR_TRANSITION",
            "uptrend_percent": "40.0%",
            "downtrend_percent": "30.0%",
        },
        "benchmark_median_return_20d": "+1.50%",
        "total_stocks_scanned": 2,
        "candidate_count": 1,
        "eligible_count": 1,
        "ineligible_count": 1,
        "unknown_count": 0,
        "candidates": [
            {
                "schema": BRIEF_SCHEMA,
                "symbol": "TECHM",
                "isin": "INE669C01036",
                "exchange": "NSE",
                "decision": "RESEARCH_CANDIDATE",
                "candidate_summary": {
                    "current_price_inr": "1758.1",
                    "setup_event": "CHOCH",
                    "setup_direction": "UP",
                    "event_session": "2026-10-15",
                    "age_completed_sessions": 2,
                    "broken_high_level_inr": "1561.0",
                    "supporting_stop_reference_inr": "1442.5",
                    "risk_per_share_inr": "315.6",
                    "invalidation_condition": "Daily close strictly below supporting stop reference",
                    "breakout_distance": {
                        "state": "ABOVE_BROKEN_HIGH",
                        "percent": "+12.63%",
                        "stop_span_inr": "118.5",
                    },
                    "industry": "Information Technology",
                    "volume_analysis": {"rvol": "1.25x", "volume_expansion": True},
                    "price_action_quality": {
                        "body_percent": "85.0%",
                        "quality": "DECISIVE_BODY",
                    },
                    "relative_strength": {
                        "relative_strength": "OUTPERFORMING",
                        "excess_return": "+4.50%",
                    },
                },
                "safety_eligibility": {"status": "ELIGIBLE"},
            }
        ],
        "other_stocks": [
            {
                "symbol": "TCS",
                "decision": "NO_TRADE",
                "safety_status": "INELIGIBLE",
                "failed_rule": "SUPPORTED_CORPORATE_ACTION_BLACKOUT",
                "current_price_inr": "2428.3",
            }
        ],
    }

    table_text = format_scan_table(sample_scan)
    assert "SWING TRADING CANDIDATE SCAN — EXPLICIT" in table_text
    assert "TECHM" in table_text
    assert "INR 1758.1" in table_text
    assert "CHOCH" in table_text
    assert "INR 1442.5" in table_text
    assert "FILTERED BY SAFETY POLICY" in table_text
    assert "SUPPORTED_CORPORATE_ACTION_BLACKOUT" in table_text


def test_cli_scan_subcommand_json_and_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    latest_session = source.admitted_sessions[-1]

    providers = _Providers(
        _quote(latest_session),
        _history(observation, volume=3_000_000),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    code_table = cli_main(
        [
            "scan",
            "--storage-root",
            str(tmp_path),
            "--symbol",
            _SYMBOL,
            "--output",
            "table",
        ]
    )
    captured_table = capsys.readouterr()
    assert code_table == 0
    assert "SWING TRADING CANDIDATE SCAN" in captured_table.out
    assert "BOOTSTRAP: 1 symbol" in captured_table.err

    code_json = cli_main(
        [
            "scan",
            "--storage-root",
            str(tmp_path),
            "--symbol",
            _SYMBOL,
            "--output",
            "json",
        ]
    )
    captured_json = capsys.readouterr()
    assert code_json == 0
    assert "swing-trade-scan@v3" in captured_json.out
    assert "BOOTSTRAP" not in captured_json.err


def test_cli_rejects_explicit_bound_plus_one_before_scan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["scan", "--storage-root", str(tmp_path)]
    for index in range(101):
        argv.extend(["--symbol", f"DEMO{index}"])

    code = cli_main(argv)
    captured = capsys.readouterr()

    assert code == 2
    assert captured.err == "request_invalid\n"
    assert captured.out == ""


def test_cli_rejects_conflicting_universe_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [
        "scan",
        "--storage-root",
        str(tmp_path),
        "--nifty100",
        "--nifty200",
    ]

    code = cli_main(argv)
    captured = capsys.readouterr()

    assert code == 2
    assert captured.err == "request_invalid\n"
    assert captured.out == ""


def test_cli_universe_scan_requires_retained_witness(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli_main(
        ["scan", "--storage-root", str(tmp_path), "--nifty200", "--output", "json"]
    )
    captured = capsys.readouterr()

    assert code == 1
    assert "swing-trade-scan@v3" in captured.out
    assert "UNAVAILABLE" in captured.out


def test_anti_manipulation_safety_filters() -> None:
    # 1. Healthy large-cap/midcap passes
    pass_ok, reason = _evaluate_anti_manipulation_safety(
        "LTM",
        Decimal("4390.00"),
        {},
        {
            "verified_evidence": {
                "history_sessions_count": 252,
                "median_daily_cash_turnover_inr": "2210000000",
            }
        },
    )
    assert pass_ok is True
    assert reason is None

    # 2. Sub-50 penny stock rejected
    penny_ok, penny_reason = _evaluate_anti_manipulation_safety(
        "UCOBANK",
        Decimal("23.56"),
        {},
        {
            "verified_evidence": {
                "history_sessions_count": 252,
                "median_daily_cash_turnover_inr": "100000000",
            }
        },
    )
    assert penny_ok is False
    assert "PENNY_STOCK_EXCLUDED" in str(penny_reason)

    # 3. Illiquid small-cap rejected (< 25 Cr turnover)
    illiquid_ok, illiquid_reason = _evaluate_anti_manipulation_safety(
        "ZYDUSWELL",
        Decimal("509.95"),
        {},
        {
            "verified_evidence": {
                "history_sessions_count": 252,
                "median_daily_cash_turnover_inr": "86000000",
            }
        },
    )
    assert illiquid_ok is False
    assert "ILLIQUID_SMALLCAP_EXCLUDED" in str(illiquid_reason)

    # 4. Newly listed stock rejected (< 120 sessions)
    ipo_ok, ipo_reason = _evaluate_anti_manipulation_safety(
        "NEW_IPO",
        Decimal("350.00"),
        {},
        {
            "verified_evidence": {
                "history_sessions_count": 45,
                "median_daily_cash_turnover_inr": "500000000",
            }
        },
    )
    assert ipo_ok is False
    assert "NEWLY_LISTED_EXCLUDED" in str(ipo_reason)


def test_scan_first_observation_records_explicit_non_candidate_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation, volume=3_000_000),
            _actions(observation),
        ),
    )

    result = scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)

    assert result["candidate_count"] == 0
    assert result["eligible_count"] == 1
    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert len(rows) == 1
    assert rows[0]["decision"] == "UNKNOWN"
    assert rows[0]["safety_status"] == "ELIGIBLE"
    assert rows[0]["failed_rule"] == "OBSERVATION_PAIR_SEEDED_BOOTSTRAP"

    state = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state is not None
    assert state.sequence == 1
    assert state.previous_observation_identity_sha256 is None
    assert state.current_observation_identity_sha256 == handle


def test_scan_advances_distinct_observation_with_canonical_pair_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    previous = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    previous_handle = record_stock_observation_v1(tmp_path, previous)
    previous_source = previous.packet.source("MARKET_STRUCTURE")
    assert previous_source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(previous_source.admitted_sessions[-1]),
            _history(previous, volume=3_000_000),
            _actions(previous),
        ),
    )
    first = scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)
    assert first["candidate_count"] == 0

    current = cast(
        CurrentStockResearchResultV2, _structure_observation(tmp_path, later=True)
    )
    current_handle = record_stock_observation_v1(tmp_path, current)
    successor = _immediate_successor_session(tmp_path, current)
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(
                successor.trade_date,
                timestamp=successor.open_at + timedelta(minutes=45),
            ),
            _history(current, volume=3_000_000),
            _actions(current),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: current
    )

    result = scan_signal_decisions_v3(
        tmp_path, symbols=(_SYMBOL,), refresh=True, clock=lambda: _NOW
    )

    assert result["candidate_count"] == 1
    candidates = cast(list[dict[str, object]], result["candidates"])
    candidate = candidates[0]
    policy = cast(dict[str, object], candidate["policy_decision"])
    assert policy["disposition"] == "RESEARCH_CANDIDATE"
    assert policy["decision_code"] == "SUPPORTED_CAUSAL_POLICY_PASSED"
    assert type(candidate["candidate_summary"]) is dict
    evidence = cast(dict[str, object], policy["causal_evidence"])
    assert candidate["optional_context"] == {
        "level_range_inclusion_status": evidence["level_range_inclusion_status"],
        "level_range_inclusion_observed": evidence["level_range_inclusion_observed"],
        "first_inclusion_close_status": evidence["first_inclusion_close_status"],
        "first_inclusion_close_relation": evidence["first_inclusion_close_relation"],
    }
    guidance = cast(dict[str, object], candidate["ai_guidance"])
    claims = cast(list[str], guidance["allowed_claims"])
    assert len(claims) == 12
    assert claims[0].startswith("State the display projection shows a")
    assert "policy_decision" in claims[0]
    assert "display-implied risk per share" in claims[3]
    assert "policy_decision.causal_evidence" in claims[4]
    assert all(not claim.startswith("State confirmed") for claim in claims)

    state = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state is not None
    assert state.sequence == 2
    assert state.previous_observation_identity_sha256 == previous_handle
    assert state.current_observation_identity_sha256 == current_handle

    replay = scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)
    assert replay["candidate_count"] == 1
    replay_candidates = cast(list[dict[str, object]], replay["candidates"])
    assert replay_candidates[0]["symbol"] == _SYMBOL
    replay_policy = cast(dict[str, object], replay_candidates[0]["policy_decision"])
    assert replay_policy["decision_code"] == policy["decision_code"]
    state_after = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state_after == state

    refreshed = scan_signal_decisions_v3(
        tmp_path, symbols=(_SYMBOL,), refresh=True, clock=lambda: _NOW
    )
    assert refreshed["candidate_count"] == 1
    refreshed_candidates = cast(list[dict[str, object]], refreshed["candidates"])
    assert refreshed_candidates[0]["symbol"] == _SYMBOL
    state_refreshed = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state_refreshed == state

    revised_handle = "b" * 64
    assert revised_handle != state.current_observation_identity_sha256
    monkeypatch.setattr(
        scan_module,
        "record_stock_observation_v1",
        lambda *_args, **_kwargs: revised_handle,
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: current
    )
    built_observations: list[object] = []
    real_builder = scan_module._build_candidate_display_summary

    def builder_spy(observation: object, *args: object, **kwargs: object) -> object:
        built_observations.append(observation)
        return real_builder(observation, *args, **kwargs)

    monkeypatch.setattr(scan_module, "_build_candidate_display_summary", builder_spy)
    (
        revised_brief,
        revised_candidate,
        _revised_safety,
        _revised_price,
        _revised_rule,
        _revised_trend,
        revised_result_handle,
    ) = scan_module._scan_stock(  # pyright: ignore[reportPrivateUsage]
        _SYMBOL, tmp_path, True, "Testing", Decimal("0")
    )
    assert revised_candidate is True
    assert revised_result_handle == state.current_observation_identity_sha256
    revised_policy = cast(dict[str, object], revised_brief["policy_decision"])
    assert (
        revised_policy["current_observation_identity_sha256"]
        == state.current_observation_identity_sha256
    )
    assert (
        revised_policy["previous_observation_identity_sha256"]
        == state.previous_observation_identity_sha256
    )
    revised_summary = cast(dict[str, object], revised_brief["candidate_summary"])
    original_summary = cast(dict[str, object], candidate["candidate_summary"])
    assert revised_summary["event_session"] == original_summary["event_session"]
    assert revised_summary["current_price_inr"] == original_summary["current_price_inr"]
    assert built_observations
    assert built_observations[-1] is not current
    assert getattr(built_observations[-1], "symbol", None) == _SYMBOL
    assert read_scanner_pair_state_v1(tmp_path, _SYMBOL) == state


def test_scan_replay_returns_canonical_policy_without_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation, volume=3_000_000),
            _actions(observation),
        ),
    )

    scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)
    result = scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)

    assert result["candidate_count"] == 0
    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert len(rows) == 1
    assert rows[0]["decision"] == "UNKNOWN"
    assert rows[0]["failed_rule"] == "OBSERVATION_PAIR_AWAITING_NEXT_SESSION"

    state = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state is not None
    assert state.sequence == 1
    assert state.current_observation_identity_sha256 == handle


def test_scan_fails_closed_when_pair_state_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation, volume=3_000_000),
            _actions(observation),
        ),
    )
    scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)

    state_file = next((tmp_path / "scanner-pair-state-v1").glob("*/*/*.json"))
    os.chmod(state_file, 0o600)
    state_file.write_bytes(b"{}\n")
    os.chmod(state_file, 0o400)

    def forbidden(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("pair policy must not run without admitted state")

    monkeypatch.setattr(
        scan_module, "evaluate_signal_decision_from_records_v3", forbidden
    )

    result = scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)

    assert result["candidate_count"] == 0
    assert result["unknown_count"] == 1
    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert len(rows) == 1
    assert rows[0]["decision"] == "UNKNOWN"
    assert rows[0]["safety_status"] == "UNKNOWN"
    assert rows[0]["failed_rule"] == "OBSERVATION_PAIR_STATE_UNAVAILABLE"


def test_retained_unselected_candidates_expose_explicit_basket_reason() -> None:
    selected: list[dict[str, object]] = [
        {
            "symbol": "ALPHA",
            "decision": "RESEARCH_CANDIDATE",
            "candidate_summary": {"industry": "IT", "current_price_inr": "100.00"},
            "safety_eligibility": {"status": "ELIGIBLE"},
        }
    ]
    overflow: list[dict[str, object]] = [
        {
            "symbol": "BETA",
            "decision": "RESEARCH_CANDIDATE",
            "candidate_summary": {"industry": "FMCG", "current_price_inr": "200.00"},
            "safety_eligibility": {"status": "ELIGIBLE"},
        }
    ]

    retained = scan_module._retained_unselected_stocks(  # pyright: ignore[reportPrivateUsage]
        [*selected, *overflow], selected, reason="BASKET_CAPACITY_OR_NIFTY100_PRIORITY"
    )

    assert retained == [
        {
            "symbol": "BETA",
            "industry": "FMCG",
            "decision": "RESEARCH_CANDIDATE",
            "safety_status": "ELIGIBLE",
            "failed_rule": "BASKET_CAPACITY_OR_NIFTY100_PRIORITY",
            "current_price_inr": "200.00",
        }
    ]


def test_scan_stock_anti_manipulation_rejection_agrees_with_brief_and_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation),
            _actions(observation),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: observation
    )

    (
        brief,
        is_candidate,
        safety_status,
        _price,
        failed_rule,
        _trend,
        handle,
    ) = scan_module._scan_stock(  # pyright: ignore[reportPrivateUsage]
        _SYMBOL, tmp_path, False, "Testing", Decimal("0")
    )

    assert is_candidate is False
    assert safety_status == "INELIGIBLE"
    assert brief["decision"] == "NO_TRADE"
    assert "policy_decision" not in brief
    assert "optional_context" not in brief
    eligibility = cast(dict[str, object], brief["safety_eligibility"])
    assert eligibility["status"] == "INELIGIBLE"
    ledger = cast(list[dict[str, object]], eligibility["explanation_ledger"])
    failed = [entry for entry in ledger if entry["outcome"] == "FAIL"]
    assert len(failed) == 1
    assert failed[0]["rule_id"] == failed_rule
    assert str(failed_rule).startswith("ILLIQUID_SMALLCAP_EXCLUDED")
    assert handle is not None
    state = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state is not None
    assert state.sequence == 1


def test_scan_preserves_every_requested_symbol_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation, volume=3_000_000),
            _actions(observation),
        ),
    )

    def research(symbol: str, *_args: object, **_kwargs: object) -> object:
        if symbol == _SYMBOL:
            return observation
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(scan_module, "research_current_stock_v2", research)

    result = scan_signal_decisions_v3(
        tmp_path, symbols=(_SYMBOL, "ZULU"), clock=lambda: _NOW
    )

    assert result["total_stocks_scanned"] == 2
    candidates = cast(list[dict[str, object]], result["candidates"])
    rows = cast(list[dict[str, object]], result["other_stocks"])
    by_symbol = {str(row["symbol"]): row for row in [*candidates, *rows]}
    assert sorted(by_symbol) == ["RELIANCE", "ZULU"]
    assert by_symbol[_SYMBOL]["decision"] == "UNKNOWN"
    assert by_symbol[_SYMBOL]["safety_status"] == "ELIGIBLE"
    assert by_symbol[_SYMBOL]["failed_rule"] == "OBSERVATION_PAIR_SEEDED_BOOTSTRAP"
    assert by_symbol["ZULU"]["decision"] == "UNKNOWN"
    assert by_symbol["ZULU"]["safety_status"] == "UNKNOWN"
    assert by_symbol["ZULU"]["failed_rule"] == "OBSERVATION_OR_PROVIDER_UNAVAILABLE"
    assert result["eligible_count"] == 1
    assert result["unknown_count"] == 1


def test_cli_scan_first_observation_then_pair_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    previous = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    previous_source = previous.packet.source("MARKET_STRUCTURE")
    assert previous_source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(previous_source.admitted_sessions[-1]),
            _history(previous, volume=3_000_000),
            _actions(previous),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: previous
    )

    first_code = cli_main(
        [
            "scan",
            "--storage-root",
            str(tmp_path),
            "--symbol",
            _SYMBOL,
            "--output",
            "json",
        ]
    )
    first_output = capsys.readouterr()
    assert first_code == 0
    first_scan = cast(dict[str, object], json.loads(first_output.out))
    assert first_scan["candidate_count"] == 0
    first_rows = cast(list[dict[str, object]], first_scan["other_stocks"])
    assert first_rows[0]["failed_rule"] == "OBSERVATION_PAIR_SEEDED_BOOTSTRAP"
    assert "BOOTSTRAP: 1 symbol" in first_output.err

    current = cast(
        CurrentStockResearchResultV2, _structure_observation(tmp_path, later=True)
    )
    successor = _immediate_successor_session(tmp_path, current)
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(
                successor.trade_date,
                timestamp=successor.open_at + timedelta(minutes=45),
            ),
            _history(current, volume=3_000_000),
            _actions(current),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: current
    )

    second_code = cli_main(
        [
            "scan",
            "--storage-root",
            str(tmp_path),
            "--symbol",
            _SYMBOL,
            "--output",
            "json",
            "--refresh",
        ]
    )
    second_output = capsys.readouterr()
    assert second_code == 0
    second_scan = cast(dict[str, object], json.loads(second_output.out))
    assert second_scan["candidate_count"] == 1
    candidates = cast(list[dict[str, object]], second_scan["candidates"])
    policy = cast(dict[str, object], candidates[0]["policy_decision"])
    assert policy["disposition"] == "RESEARCH_CANDIDATE"
    assert policy["decision_code"] == "SUPPORTED_CAUSAL_POLICY_PASSED"
    assert "optional_context" in candidates[0]

    state = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state is not None
    assert state.sequence == 2


def test_scan_stock_safety_override_drops_stale_policy_candidacy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    previous = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    previous_source = previous.packet.source("MARKET_STRUCTURE")
    assert previous_source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(previous_source.admitted_sessions[-1]),
            _history(previous, volume=3_000_000),
            _actions(previous),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: previous
    )
    scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)

    current = cast(
        CurrentStockResearchResultV2, _structure_observation(tmp_path, later=True)
    )
    successor = _immediate_successor_session(tmp_path, current)
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(
                successor.trade_date,
                timestamp=successor.open_at + timedelta(minutes=45),
            ),
            _history(current, volume=3_000_000),
            _actions(current),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: current
    )

    def rejecting_gate(**_kwargs: object) -> tuple[bool, str | None]:
        return False, "TEST_GATE_REJECTED"

    monkeypatch.setattr(
        scan_module, "_evaluate_anti_manipulation_safety", rejecting_gate
    )

    recorded: list[dict[str, object]] = []
    real_policy = scan_module.evaluate_signal_decision_from_records_v3

    def spying_policy(*args: object, **kwargs: object) -> dict[str, object]:
        result = real_policy(*args, **kwargs)
        recorded.append(result)
        return result

    monkeypatch.setattr(
        scan_module, "evaluate_signal_decision_from_records_v3", spying_policy
    )

    (
        brief,
        is_candidate,
        safety_status,
        _price,
        failed_rule,
        _trend,
        handle,
    ) = scan_module._scan_stock(  # pyright: ignore[reportPrivateUsage]
        _SYMBOL, tmp_path, True, "Testing", Decimal("0")
    )

    assert recorded
    assert recorded[0]["disposition"] == "RESEARCH_CANDIDATE"
    assert is_candidate is False
    assert safety_status == "INELIGIBLE"
    assert brief["decision"] == "NO_TRADE"
    assert "policy_decision" not in brief
    assert "optional_context" not in brief
    assert failed_rule == "TEST_GATE_REJECTED"
    assert handle is not None


def test_format_scan_table_tolerates_candidate_without_display_summary() -> None:
    scan: dict[str, object] = {
        "schema": SCAN_SCHEMA,
        "scan_timestamp": "2026-10-17T09:30:00.000000Z",
        "storage_root_sha256": "a" * 64,
        "universe_type": "EXPLICIT",
        "market_regime": {
            "regime": "RANGE_OR_TRANSITION",
            "uptrend_percent": "40.0%",
            "downtrend_percent": "30.0%",
        },
        "benchmark_median_return_20d": "+0.00%",
        "total_stocks_scanned": 1,
        "candidate_count": 1,
        "eligible_count": 1,
        "ineligible_count": 0,
        "unknown_count": 0,
        "candidates": [
            {
                "schema": BRIEF_SCHEMA,
                "symbol": _SYMBOL,
                "decision": "RESEARCH_CANDIDATE",
                "candidate_summary": None,
            }
        ],
        "other_stocks": [],
    }

    rendered = format_scan_table(scan)

    assert _SYMBOL in rendered
    assert "CONFIRMED RESEARCH CANDIDATES" in rendered


def test_scan_retains_capacity_overflow_and_every_universe_symbol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    symbols = tuple(f"TEST{index:02d}" for index in range(12))

    def fake_resolve(
        *_args: object, **_kwargs: object
    ) -> tuple[tuple[str, ...], str, frozenset[str], dict[str, object] | None]:
        return (
            symbols,
            "NIFTY_200",
            frozenset(symbols),
            {"source": "test"},
        )

    def fake_scan(
        symbol: str, *_args: object, **_kwargs: object
    ) -> tuple[dict[str, object], bool, str, str, None, str, None]:
        brief: dict[str, object] = {
            "schema": BRIEF_SCHEMA,
            "symbol": symbol,
            "decision": "RESEARCH_CANDIDATE",
            "candidate_summary": {
                "industry": "Testing",
                "current_price_inr": "100.00",
            },
            "safety_eligibility": {"status": "ELIGIBLE", "explanation_ledger": []},
            "ai_guidance": {"allowed_claims": [], "forbidden_claims": []},
        }
        return brief, True, "ELIGIBLE", "100.00", None, "UPTREND", None

    monkeypatch.setattr(scan_module, "_resolve_target_symbols", fake_resolve)
    monkeypatch.setattr(scan_module, "_scan_stock", fake_scan)

    result = scan_signal_decisions_v3(tmp_path, symbols=symbols, clock=lambda: _NOW)

    assert result["universe_type"] == "NIFTY_200"
    assert result["total_stocks_scanned"] == 12
    assert result["priority_validated_candidate_count"] == 12
    assert result["tier2_fallback_triggered"] is False
    assert result["candidate_count"] == 12
    candidates = cast(list[dict[str, object]], result["candidates"])
    retained = cast(list[dict[str, object]], result["other_stocks"])
    observed = [str(row["symbol"]) for row in candidates]
    assert sorted(observed) == list(symbols)
    assert retained == []


def _candidate_display_summary_fixture() -> dict[str, object]:
    """Minimal display projection covering every field the candidate claims use."""
    return {
        "current_price_inr": "4387.4",
        "setup_event": "CHOCH",
        "setup_direction": "UP",
        "event_session": "2026-10-13",
        "age_completed_sessions": 3,
        "broken_high_level_inr": "4183.6",
        "supporting_stop_reference_inr": "3905.6",
        "risk_per_share_inr": "481.8",
        "invalidation_condition": "Daily close strictly below supporting stop reference",
        "breakout_distance": {
            "state": "ABOVE_BROKEN_HIGH",
            "percent": "+4.87%",
            "stop_span_inr": "118.5",
        },
        "industry": "Information Technology",
        "volume_analysis": {"rvol": "1.25x", "volume_expansion": True},
        "price_action_quality": {"body_percent": "85.0%", "quality": "DECISIVE_BODY"},
        "relative_strength": {
            "relative_strength": "OUTPERFORMING",
            "excess_return": "+4.50%",
        },
    }


def test_build_trade_brief_candidate_claims_attribute_display_anchors() -> None:
    summary = _candidate_display_summary_fixture()
    policy: dict[str, object] = {
        "disposition": "RESEARCH_CANDIDATE",
        "decision_code": "SUPPORTED_CAUSAL_POLICY_PASSED",
        "causal_evidence": {"candidate_age_sessions": 4},
    }
    context: dict[str, object] = {"level_range_inclusion_status": "IN_RANGE"}

    brief = build_trade_brief(
        symbol="LTM",
        isin="INE214T01019",
        decision="RESEARCH_CANDIDATE",
        candidate_summary=summary,
        eligibility_result={"status": "ELIGIBLE"},
        policy_decision=policy,
        optional_context=context,
    )
    guidance = cast(dict[str, object], brief["ai_guidance"])
    claims = cast(list[str], guidance["allowed_claims"])

    assert len(claims) == 12
    # Display anchors are attributed, never asserted as confirmed policy facts.
    assert all("State confirmed" not in claim for claim in claims)
    assert claims[0] == (
        "State the display projection shows a CHOCH setup at level INR 4183.6 "
        "on session 2026-10-13; the canonical pair-policy result and evidence "
        "remain authoritative in policy_decision."
    )
    assert claims[2] == (
        "State the display projection's supporting stop reference is INR 3905.6 "
        "(not a policy anchor; canonical relations are in "
        "policy_decision.causal_evidence)."
    )
    assert claims[3] == (
        "State the display-implied risk per share is INR 481.8 "
        "(current price minus the display stop reference)."
    )
    assert claims[4] == (
        "State the display projection's candidate age is 3 completed session(s) "
        "(within the 1–5 freshness window); the canonical candidate age is in "
        "policy_decision.causal_evidence."
    )
    assert claims[6] == (
        "State the display projection's price is +4.87% from the broken high "
        "(ABOVE_BROKEN_HIGH); this is a price-distance fact, not a "
        "completed-bar retest."
    )
    assert claims[7] == (
        "State the display projection's stop reference is INR 3905.6; the "
        "displayed span to the broken high is INR 118.5 and is not an order "
        "block or SMC zone."
    )
    # Non-anchor claims are unchanged and authority attachments stay intact.
    assert claims[1] == "State current quote price is INR 4387.4."
    assert claims[5] == "State candidate belongs to Information Technology industry."
    assert brief["policy_decision"] is policy
    assert brief["optional_context"] is context
    assert brief["candidate_summary"] is summary
    assert brief["decision"] == "RESEARCH_CANDIDATE"


def test_build_trade_brief_non_candidate_claims_unchanged() -> None:
    brief = build_trade_brief(
        symbol="LTM",
        isin="INE214T01019",
        decision="NO_TRADE",
        candidate_summary=None,
        eligibility_result={"status": "INELIGIBLE"},
    )

    guidance = cast(dict[str, object], brief["ai_guidance"])
    assert guidance["allowed_claims"] == [
        "State stock decision is NO_TRADE with safety eligibility status INELIGIBLE."
    ]
    assert "policy_decision" not in brief
    assert "optional_context" not in brief


def test_no_refresh_bootstrap_with_stale_handle_requires_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    handle = record_stock_observation_v1(tmp_path, observation)
    monkeypatch.setattr(
        scan_module,
        "_retained_structure_handles",
        lambda root: {_SYMBOL: handle},
    )
    original = scan_module.read_stock_observation_v1

    def guarded(root, candidate):
        if candidate == handle:
            raise RuntimeError("stale generation")
        return original(root, candidate)

    monkeypatch.setattr(scan_module, "read_stock_observation_v1", guarded)

    result = scan_signal_decisions_v3(tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW)

    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert rows[0]["failed_rule"] == "OBSERVATION_PAIR_BOOTSTRAP_REQUIRES_REFRESH"
    assert read_scanner_pair_state_v1(tmp_path, _SYMBOL) is None


def test_scan_bootstrap_warning_survives_safety_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation),
            _actions(observation),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: observation
    )

    warnings: list[str] = []
    result = scan_signal_decisions_v3(
        tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW, warnings=warnings
    )

    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert rows[0]["safety_status"] == "INELIGIBLE"
    assert str(rows[0]["failed_rule"]).startswith("ILLIQUID_SMALLCAP_EXCLUDED")
    assert warnings == [
        "BOOTSTRAP: 1 symbol(s) seeded a new pair-state generation; "
        "this page is not a no-candidate market result."
    ]


def test_scan_bootstrap_warning_survives_eligibility_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = cast(CurrentStockResearchResultV2, _structure_observation(tmp_path))
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    _install_providers(
        monkeypatch,
        _Providers(
            _quote(source.admitted_sessions[-1]),
            _history(observation),
            _actions(observation),
        ),
    )
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: observation
    )

    def raising_eligibility(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise RuntimeError("eligibility provider down")

    monkeypatch.setattr(
        scan_module, "evaluate_stock_eligibility_from_record_v3", raising_eligibility
    )

    warnings: list[str] = []
    result = scan_signal_decisions_v3(
        tmp_path, symbols=(_SYMBOL,), clock=lambda: _NOW, warnings=warnings
    )

    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert rows[0]["failed_rule"] == "OBSERVATION_OR_PROVIDER_UNAVAILABLE"
    assert warnings == [
        "BOOTSTRAP: 1 symbol(s) seeded a new pair-state generation; "
        "this page is not a no-candidate market result."
    ]
    state = read_scanner_pair_state_v1(tmp_path, _SYMBOL)
    assert state is not None
    assert state.sequence == 1


def test_scan_uses_latest_available_session_when_today_unpublished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    symbols = ("RELIANCE",)
    seen: list[int] = []
    probes: list[int] = []

    def fake_resolve(
        *_args: object, **_kwargs: object
    ) -> tuple[tuple[str, ...], str, frozenset[str], dict[str, object] | None]:
        return (symbols, "NIFTY_200", frozenset(symbols), {"source": "test"})

    feature = type(
        "Feature",
        (),
        {"feature": "MARKET_STRUCTURE", "reason": "LATEST_SESSION_MISSING"},
    )()
    member = type("Member", (), {"features": (feature,)})()
    missing_packet = type(
        "Packet",
        (),
        {"execution_state": "COMPLETED", "feature_slots": (), "members": (member,)},
    )()
    missing = type("Probe", (), {"status": "NOT_READY", "packet": missing_packet})()
    ready = type("Probe", (), {"status": "READY", "packet": None})()

    def fake_probe(*_args: object, **kwargs: object) -> object:
        n = cast(int, kwargs["sessions_back"])
        probes.append(n)
        return missing if n == 0 else ready

    monkeypatch.setattr(scan_module, "_resolve_target_symbols", fake_resolve)
    monkeypatch.setattr(scan_module, "research_current_stock_v2", fake_probe)

    def fake_scan(symbol: str, *_args: object, **kwargs: object) -> tuple[object, ...]:
        back = cast(int, kwargs["sessions_back"])
        seen.append(back)
        bound = kwargs.get("bound_symbols")
        if back and type(bound) is list:
            bound.append(symbol)
        seeded = kwargs.get("seeded_symbols")
        if back == 2:
            if type(seeded) is list:
                seeded.append(symbol)
            return scan_module._unavailable_result(  # pyright: ignore[reportPrivateUsage]
                symbol, "LOW_PRICE_AND_CIRCUIT_DISTANCE"
            )
        return scan_module._unavailable_result(  # pyright: ignore[reportPrivateUsage]
            symbol, "OBSERVATION_STRUCTURE_NOT_READY"
        )

    monkeypatch.setattr(scan_module, "_scan_stock", fake_scan)

    warnings: list[str] = []
    scan_signal_decisions_v3(
        tmp_path, symbols=symbols, refresh=True, clock=lambda: _NOW, warnings=warnings
    )

    assert probes == [0, 1]
    assert seen == [2, 1]
    assert warnings == [
        "BOOTSTRAP_PAIR: seeded the prior completed session for symbols "
        "without pair state so this request evaluates the newest available pair.",
        "LATEST_AVAILABLE: this page binds a completed session 1 before the "
        "newest official close (1 symbol(s) newly bound).",
    ]


def test_scan_does_not_fall_back_for_unrelated_not_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    symbols = ("RELIANCE",)
    seen: list[int] = []

    def fake_resolve(
        *_args: object, **_kwargs: object
    ) -> tuple[tuple[str, ...], str, frozenset[str], dict[str, object] | None]:
        return (symbols, "NIFTY_200", frozenset(symbols), {"source": "test"})

    feature = type(
        "Feature",
        (),
        {"feature": "MARKET_STRUCTURE", "reason": "HISTORY_INCOMPLETE"},
    )()
    member = type("Member", (), {"features": (feature,)})()
    packet = type(
        "Packet",
        (),
        {"execution_state": "COMPLETED", "feature_slots": (), "members": (member,)},
    )()
    probe = type("Probe", (), {"status": "NOT_READY", "packet": packet})()

    monkeypatch.setattr(scan_module, "_resolve_target_symbols", fake_resolve)
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: probe
    )

    def fake_scan(symbol: str, *_args: object, **kwargs: object) -> tuple[object, ...]:
        back = cast(int, kwargs["sessions_back"])
        seen.append(back)
        bound = kwargs.get("bound_symbols")
        if back and type(bound) is list:
            bound.append(symbol)
        return scan_module._unavailable_result(  # pyright: ignore[reportPrivateUsage]
            symbol, "OBSERVATION_STRUCTURE_NOT_READY"
        )

    monkeypatch.setattr(scan_module, "_scan_stock", fake_scan)

    warnings: list[str] = []
    scan_signal_decisions_v3(
        tmp_path, symbols=symbols, refresh=True, clock=lambda: _NOW, warnings=warnings
    )

    assert seen == [0]
    assert warnings == []


def test_scan_rejects_invalid_sessions_back(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        scan_signal_decisions_v3(
            tmp_path, symbols=("RELIANCE",), refresh=True, sessions_back=-1
        )
    with pytest.raises(ValueError):
        scan_signal_decisions_v3(
            tmp_path, symbols=("RELIANCE",), refresh=False, sessions_back=1
        )


def test_latest_session_missing_reads_member_reason() -> None:
    feature = type(
        "Feature",
        (),
        {"feature": "MARKET_STRUCTURE", "reason": "LATEST_SESSION_MISSING"},
    )()
    packet = type(
        "Packet",
        (),
        {
            "execution_state": "COMPLETED",
            "members": (type("Member", (), {"features": (feature,)})(),),
        },
    )()
    assert scan_module._latest_session_missing(  # pyright: ignore[reportPrivateUsage]
        type("Result", (), {"packet": packet})()
    )


def test_latest_session_missing_false_on_shared_stop() -> None:
    feature = type(
        "Feature",
        (),
        {"feature": "MARKET_STRUCTURE", "reason": "LATEST_SESSION_MISSING"},
    )()
    packet = type(
        "Packet",
        (),
        {
            "execution_state": "STOPPED",
            "members": (type("Member", (), {"features": (feature,)})(),),
        },
    )()
    assert not scan_module._latest_session_missing(  # pyright: ignore[reportPrivateUsage]
        type("Result", (), {"packet": packet})()
    )


def test_structure_session_reads_requested_sessions() -> None:
    slot = type(
        "Slot",
        (),
        {
            "feature": "MARKET_STRUCTURE",
            "requested_sessions": (date(2026, 10, 21), date(2026, 10, 22)),
        },
    )()
    packet = type("Packet", (), {"feature_slots": (slot,)})()
    assert scan_module._structure_session(packet) == date(  # pyright: ignore[reportPrivateUsage]
        2026, 10, 22
    )


def test_cli_rejects_sessions_back_without_refresh(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli_main(
        [
            "scan",
            "--storage-root",
            str(tmp_path),
            "--symbol",
            "RELIANCE",
            "--sessions-back",
            "1",
            "--output",
            "json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "request_invalid" in captured.err


def test_scan_probe_skips_unreadable_pair_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    symbols = ("RELIANCE",)

    def fake_resolve(
        *_args: object, **_kwargs: object
    ) -> tuple[tuple[str, ...], str, frozenset[str], dict[str, object] | None]:
        return (symbols, "NIFTY_200", frozenset(symbols), {"source": "test"})

    ready = type("Probe", (), {"status": "READY", "packet": None})()

    def raising_state(*_args: object, **_kwargs: object) -> object:
        raise scan_module.ScannerPairStateUnavailableV1("corrupt")

    monkeypatch.setattr(scan_module, "_resolve_target_symbols", fake_resolve)
    monkeypatch.setattr(
        scan_module, "research_current_stock_v2", lambda *_args, **_kwargs: ready
    )
    monkeypatch.setattr(scan_module, "read_scanner_pair_state_v1", raising_state)

    def fake_scan(symbol: str, *_args: object, **_kwargs: object) -> tuple[object, ...]:
        return scan_module._unavailable_result(  # pyright: ignore[reportPrivateUsage]
            symbol, "OBSERVATION_PAIR_STATE_UNAVAILABLE"
        )

    monkeypatch.setattr(scan_module, "_scan_stock", fake_scan)

    result = scan_signal_decisions_v3(
        tmp_path, symbols=symbols, refresh=True, clock=lambda: _NOW
    )

    assert result["unknown_count"] == 1
    rows = cast(list[dict[str, object]], result["other_stocks"])
    assert rows[0]["failed_rule"] == "OBSERVATION_PAIR_STATE_UNAVAILABLE"


def _write_industry_mapping(root: Path, count: int = 200) -> dict[str, str]:
    directory = root / ".nifty200-industry-mapping-v1"
    directory.mkdir(mode=0o700)
    lines = ["Company Name,Industry,Symbol,Series,ISIN Code"]
    expected: dict[str, str] = {}
    for index in range(count):
        symbol = f"SYM{index:03d}"
        industry = "Financial Services"
        expected[symbol] = industry
        lines.append(f"Company {index},{industry},{symbol},EQ,INE000000{index:03d}")
    raw = ("\n".join(lines) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    (directory / f"raw-{digest}.csv").write_bytes(raw)
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "nifty200-industry-mapping@v1",
                "source_url": "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv",
                "retrieved_at": "2026-10-24T00:00:00Z",
                "sha256": digest,
                "row_count": count,
            }
        )
    )
    return expected


def test_nifty200_industry_mapping_is_preferred(tmp_path: Path) -> None:
    expected = _write_industry_mapping(tmp_path)
    mapping = scan_module._load_industry_mapping(tmp_path)
    assert mapping == expected


def test_nifty200_industry_mapping_rejects_tampering(tmp_path: Path) -> None:
    _write_industry_mapping(tmp_path)
    raw = next((tmp_path / ".nifty200-industry-mapping-v1").glob("raw-*.csv"))
    raw.write_bytes(b"tampered\n")
    assert scan_module._load_industry_mapping(tmp_path) == {}


def test_scan_probe_reuses_the_captured_terminal_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The session-back probe must not issue a duplicate terminal request.

    ``scan_signal_decisions_v3`` probes the first member before the per-symbol
    pass. With a complete capture receipt the caller passes
    ``reuse_captured_terminal``; the probe must forward it so the captured
    terminal session is read from cache instead of re-fetched.
    """
    calls: list[dict[str, object]] = []

    def _research(*_args: object, **kwargs: object) -> object:
        calls.append(dict(kwargs))
        return SimpleNamespace(
            question="CURRENT_STRUCTURE",
            symbol=_SYMBOL,
            status="INCOMPLETE",
            packet=None,
            limitations=(),
        )

    monkeypatch.setattr(scan_module, "research_current_stock_v2", _research)

    scan_signal_decisions_v3(
        tmp_path,
        symbols=(_SYMBOL,),
        refresh=True,
        reuse_captured_terminal=True,
        clock=lambda: _NOW,
    )

    assert calls
    probe = calls[0]
    assert probe["refresh"] is True
    assert probe["question"] == "CURRENT_STRUCTURE"
    assert probe["sessions_back"] == 0
    assert probe["reuse_captured_terminal"] is True
    assert all(call["reuse_captured_terminal"] is True for call in calls)


def test_compute_breakout_analytics_unavailable_and_clv() -> None:
    vol_missing, pa_missing = scan_module._compute_breakout_analytics({}, None)
    assert vol_missing["rvol"] is None
    assert vol_missing["prior_median_rvol"] is None
    assert vol_missing["volume_expansion"] is None
    assert pa_missing["candle_direction"] == "UNAVAILABLE"
    assert pa_missing["body_percent"] is None
    assert pa_missing["close_location_value"] is None
    assert pa_missing["quality"] == "UNAVAILABLE"

    summary = _candidate_display_summary_fixture()
    summary["volume_analysis"] = vol_missing
    summary["price_action_quality"] = pa_missing
    brief = build_trade_brief(
        symbol="LTM",
        isin="INE214T01019",
        decision="RESEARCH_CANDIDATE",
        candidate_summary=summary,
        eligibility_result={"status": "ELIGIBLE"},
    )
    claims = cast(
        list[str], cast(dict[str, object], brief["ai_guidance"])["allowed_claims"]
    )
    assert any("volume analytics are UNAVAILABLE" in c for c in claims)
    assert any("candle quality is UNAVAILABLE" in c for c in claims)

    bars: dict[date, dict[str, object]] = {}
    start = date(2026, 1, 1)
    for i in range(20):
        d = start + timedelta(days=i)
        bars[d] = {
            "open": Decimal("100"),
            "high": Decimal("102"),
            "low": Decimal("98"),
            "close": Decimal("101"),
            "volume": 100_000,
        }
    ev_day = start + timedelta(days=20)
    bars[ev_day] = {
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("100"),
        "close": Decimal("109"),
        "volume": 200_000,
    }
    vol_ok, pa_ok = scan_module._compute_breakout_analytics(bars, ev_day)
    assert vol_ok["rvol"] == "2.00x"
    assert vol_ok["prior_median_rvol"] == "2.00x"
    assert vol_ok["volume_expansion"] is True
    assert pa_ok["close_location_value"] == "0.90"
    assert pa_ok["quality"] == "DECISIVE_BODY"


def test_load_historical_bars_by_symbol_single_pass_parity(tmp_path: Path) -> None:
    d1, d2 = date(2026, 2, 2), date(2026, 2, 3)
    pq_path = (
        tmp_path
        / "adjusted_daily"
        / "provider=bharatstock"
        / "year=2026"
        / "part.parquet"
    )
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["ALPHA", "ALPHA", "BETA", "GAMMA"],
                "session": [d1, d2, d1, d2],
                "open": [100.0, 102.0, 200.0, 300.0],
                "high": [105.0, 106.0, 205.0, 305.0],
                "low": [99.0, 101.0, 198.0, 295.0],
                "close": [102.0, 104.0, 202.0, 301.0],
                "volume": [10_000, 12_000, 20_000, 30_000],
            }
        ),
        pq_path,
    )
    loaded = scan_module._load_historical_bars_by_symbol(tmp_path, ("ALPHA", "BETA"))
    assert set(loaded.keys()) == {"ALPHA", "BETA"}
    assert loaded["ALPHA"] == _load_historical_bars_for_symbol(tmp_path, "ALPHA")
    assert loaded["BETA"] == _load_historical_bars_for_symbol(tmp_path, "BETA")


def test_breadth_v2_regimes_and_leadership_watchlist(tmp_path: Path) -> None:
    assert (
        scan_module._classify_breadth_regime_v2(
            Decimal("48.0"), Decimal("60.0"), Decimal("8.0"), Decimal("2.0")
        )
        == "RECOVERY_THRUST"
    )
    assert (
        scan_module._classify_breadth_regime_v2(
            Decimal("70.0"), Decimal("75.0"), Decimal("1.0"), Decimal("2.0")
        )
        == "EXTENDED_FROTHY"
    )
    assert (
        scan_module._classify_breadth_regime_v2(
            Decimal("45.0"), Decimal("30.0"), Decimal("-8.0"), Decimal("-4.0")
        )
        == "DETERIORATING"
    )
    assert (
        scan_module._classify_breadth_regime_v2(
            Decimal("20.0"), Decimal("15.0"), Decimal("-2.0"), Decimal("-3.0")
        )
        == "BEAR_WASHOUT"
    )

    def _make_series(
        closes: list[float], *, last_clv: float = 0.9
    ) -> dict[date, dict[str, object]]:
        out: dict[date, dict[str, object]] = {}
        start = date(2026, 1, 1)
        for i, close in enumerate(closes):
            d = start + timedelta(days=i)
            low = close - 5.0
            high = low + 10.0
            if i == len(closes) - 1:
                low = close - 10.0 * last_clv
                high = low + 10.0
            out[d] = {
                "open": Decimal(str(round(close - 1.0, 2))),
                "high": Decimal(str(round(high, 2))),
                "low": Decimal(str(round(low, 2))),
                "close": Decimal(str(round(close, 2))),
                "volume": 3_000_000,
            }
        return out

    # LEAD1 breaks out of 20D high on strong RS20/RS60 and CLV=0.9
    lead1_closes = [100.0 + i * 0.2 for i in range(124)] + [150.0]
    # LAGGARD1 breaks out slightly but negative excess 60d return
    flat_closes = [200.0] * 124 + [206.0]
    # LOWCLV breaks out with weak close location value (0.2)
    lowclv_closes = [100.0 + i * 0.25 for i in range(124)] + [145.0]
    bars_by_symbol = {
        "LEAD1": _make_series(lead1_closes, last_clv=0.9),
        "LAGGARD1": _make_series(flat_closes, last_clv=0.9),
        "LOWCLV": _make_series(lowclv_closes, last_clv=0.2),
    }
    bm20, breadth = scan_module._compute_breadth_and_benchmarks_v2(
        tmp_path,
        bars_by_symbol,
        ("LEAD1", "LAGGARD1", "LOWCLV"),
        ("LEAD1", "LAGGARD1", "LOWCLV"),
        frozenset({"LEAD1"}),
        "NIFTY_200",
        {"LEAD1": "Industrials", "LAGGARD1": "Utilities", "LOWCLV": "Metals"},
    )
    assert isinstance(bm20, Decimal)
    assert breadth["cohort_size"] == 3
    watchlist = cast(list[dict[str, object]], breadth["leadership_watchlist"])
    assert [w["symbol"] for w in watchlist] == ["LEAD1"]
    assert watchlist[0]["mode"] == "PROVISIONAL_RESEARCH"
    assert watchlist[0]["universe_tier"] == "NIFTY_100"
    assert watchlist[0]["rank"] == 1


def test_leadership_watchlist_is_unbounded_and_ranked_by_performance_first(
    tmp_path: Path,
) -> None:
    def _series(final_close: float) -> dict[date, dict[str, object]]:
        out: dict[date, dict[str, object]] = {}
        start = date(2026, 1, 1)
        for i in range(124):
            c = 100.0 + i * 0.2
            out[start + timedelta(days=i)] = {
                "open": Decimal(str(round(c - 1.0, 2))),
                "high": Decimal(str(round(c + 2.0, 2))),
                "low": Decimal(str(round(c - 2.0, 2))),
                "close": Decimal(str(round(c, 2))),
                "volume": 3_000_000,
            }
        d_last = start + timedelta(days=124)
        out[d_last] = {
            "open": Decimal("125"),
            "high": Decimal(str(round(final_close + 0.5, 2))),
            "low": Decimal(str(round(final_close - 9.5, 2))),
            "close": Decimal(str(round(final_close, 2))),
            "volume": 3_000_000,
        }
        return out

    # 12 qualifying leaders (exceeding the old 10-slot limit) + 13 flat laggards
    bars_by_symbol: dict[str, dict[date, dict[str, object]]] = {}
    targets: list[str] = []
    priority: set[str] = set()
    # Best performer is T2_BEST in NIFTY_200_EX_NIFTY_100
    for idx in range(12):
        sym = f"TOP_{idx:02d}"
        targets.append(sym)
        if idx >= 1:
            priority.add(sym)
        bars_by_symbol[sym] = _series(160.0 - idx * 1.2)
    for idx in range(13):
        lag = f"FLAT_{idx:02d}"
        targets.append(lag)
        bars_by_symbol[lag] = {
            date(2026, 1, 1) + timedelta(days=i): {
                "open": Decimal("100"),
                "high": Decimal("102"),
                "low": Decimal("98"),
                "close": Decimal("100"),
                "volume": 3_000_000,
            }
            for i in range(125)
        }

    _, breadth = scan_module._compute_breadth_and_benchmarks_v2(
        tmp_path,
        bars_by_symbol,
        tuple(targets),
        tuple(targets),
        frozenset(priority),
        "NIFTY_200",
        dict.fromkeys(targets, "Industrials"),
    )
    watchlist = cast(list[dict[str, object]], breadth["leadership_watchlist"])
    assert len(watchlist) == 12
    assert breadth["leadership_watchlist_count"] == 12
    assert [w["rank"] for w in watchlist] == list(range(1, 13))
    # TOP_00 is NIFTY_200_EX_NIFTY_100 yet ranked #1 due to highest performance
    assert watchlist[0]["symbol"] == "TOP_00"
    assert watchlist[0]["universe_tier"] == "NIFTY_200_EX_NIFTY_100"
    assert watchlist[-1]["symbol"] == "TOP_11"


def test_leadership_ranking_prefers_non_extended_base_over_higher_score(
    tmp_path: Path,
) -> None:
    tight = _leadership_sequence(Decimal("103.5"), Decimal("104"))
    extended = _leadership_sequence(Decimal("125"), Decimal("126"))
    flat = {
        date(2026, 1, 1) + timedelta(days=i): {
            "open": Decimal("100"),
            "high": Decimal("101"),
            "low": Decimal("99"),
            "close": Decimal("100"),
            "volume": 5_000_000,
        }
        for i in range(125)
    }
    bars_by_symbol: dict[str, dict[date, dict[str, object]]] = {
        "TIGHT": {
            cast(date, bar["session"]): {
                key: value for key, value in bar.items() if key != "session"
            }
            for bar in tight
        },
        "EXTENDED": {
            cast(date, bar["session"]): {
                key: value for key, value in bar.items() if key != "session"
            }
            for bar in extended
        },
        "LAG1": flat,
        "LAG2": flat,
        "LAG3": flat,
    }
    targets = tuple(bars_by_symbol)
    _, breadth = scan_module._compute_breadth_and_benchmarks_v2(
        tmp_path,
        bars_by_symbol,
        targets,
        targets,
        frozenset({"TIGHT", "EXTENDED"}),
        "NIFTY_200",
        dict.fromkeys(targets, "Industrials"),
    )
    watchlist = cast(list[dict[str, object]], breadth["leadership_watchlist"])
    assert [row["symbol"] for row in watchlist] == ["TIGHT", "EXTENDED"]
    assert watchlist[0]["setup_tier"] != "EXTENDED_BREAKOUT"
    assert watchlist[1]["setup_tier"] == "EXTENDED_BREAKOUT"


def _leadership_sequence(
    final_close: Decimal, final_high: Decimal
) -> list[dict[str, object]]:
    start = date(2026, 1, 1)
    seq: list[dict[str, object]] = []
    for i in range(124):
        bar_low = Decimal("99.5") if i >= 119 else Decimal("99")
        bar_high = Decimal("100.5") if i >= 119 else Decimal("101")
        seq.append(
            {
                "open": Decimal("100"),
                "high": bar_high,
                "low": bar_low,
                "close": Decimal("100"),
                "volume": 5_000_000,
                "session": start + timedelta(days=i),
            }
        )
    seq.append(
        {
            "open": Decimal("101"),
            "high": final_high,
            "low": Decimal("102"),
            "close": final_close,
            "volume": 6_000_000,
            "session": start + timedelta(days=124),
        }
    )
    return seq


def test_leadership_candidate_tags_extension_contraction_and_regime() -> None:
    seq = _leadership_sequence(Decimal("103.5"), Decimal("104"))
    candidate = scan_module._evaluate_leadership_candidate(
        "LEAD",
        seq,
        bm20=Decimal("-10"),
        bm60=Decimal("-10"),
        is_priority=True,
        universe_type="NIFTY_200",
        industry="Industrials",
        regime_v2="RECOVERY_THRUST",
        pct_positive_60d=Decimal("44.0"),
        delta_5d_positive_20d=Decimal("8.0"),
        isin="INE002A01018",
    )
    assert candidate is not None
    _, entry = candidate
    assert entry["setup_tier"] == "TIGHT_BASE_LEADER"
    assert entry["regime_actionability"] == "ACTIONABLE_RECOVERY_THRUST"
    assert entry["isin"] == "INE002A01018"
    assert entry["breakout_horizons"] == ["20D", "60D"]
    assert Decimal(str(entry["extension_range_units"])) <= Decimal("2.00")
    assert Decimal(str(entry["contraction_ratio_5d"])) <= Decimal("0.90")
    assert Decimal(str(entry["volume_ratio_20d"])) >= Decimal("1.20")
    assert "range20_inr" in entry
    assert "range_bounded_stop_inr" in entry

    extended = scan_module._evaluate_leadership_candidate(
        "SPIKE",
        _leadership_sequence(Decimal("125"), Decimal("126")),
        bm20=Decimal("-10"),
        bm60=Decimal("-10"),
        is_priority=False,
        universe_type="NIFTY_200",
        industry="Metals",
        regime_v2="EXTENDED_FROTHY",
        pct_positive_60d=Decimal("70.0"),
        delta_5d_positive_20d=Decimal("1.0"),
    )
    assert extended is not None
    extended_key, extended_entry = extended
    assert extended_entry["setup_tier"] == "EXTENDED_BREAKOUT"
    assert extended_entry["regime_actionability"] == "FROTHY_CAUTION"
    assert extended_key[0] == 1


def test_leadership_candidate_accepts_standalone_60d_breakout() -> None:
    start = date(2026, 1, 1)
    seq: list[dict[str, object]] = []
    for i in range(124):
        close = Decimal("100") if i < 64 else Decimal("107")
        high = Decimal("103") if i < 64 else Decimal("108")
        low = Decimal("99") if i < 64 else Decimal("106")
        if i == 90:
            high = Decimal("110")
        if i >= 104:
            close = Decimal("108")
            high = Decimal("107.5")
            low = Decimal("106")
        seq.append(
            {
                "open": close,
                "high": high,
                "low": low,
                "close": close,
                "volume": 5_000_000,
                "session": start + timedelta(days=i),
            }
        )
    seq.append(
        {
            "open": Decimal("110.5"),
            "high": Decimal("111.5"),
            "low": Decimal("110"),
            "close": Decimal("111"),
            "volume": 6_000_000,
            "session": start + timedelta(days=124),
        }
    )
    candidate = scan_module._evaluate_leadership_candidate(
        "LEAD60",
        seq,
        bm20=Decimal("-10"),
        bm60=Decimal("-10"),
        is_priority=False,
        universe_type="NIFTY_200",
        industry="Industrials",
        regime_v2="RECOVERY_THRUST",
        pct_positive_60d=Decimal("44.0"),
        delta_5d_positive_20d=Decimal("8.0"),
    )
    assert candidate is not None
    _, entry = candidate
    assert entry["breakout_horizons"] == ["60D"]
    # Extension must be measured from the 60D high, not the older 20D high.
    assert Decimal(str(entry["extension_range_units"])) <= Decimal("2.00")
    assert entry["setup_tier"] != "EXTENDED_BREAKOUT"


def test_regime_actionability_fails_closed_for_weak_and_unknown() -> None:
    for regime in ("DETERIORATING", "BEAR_WASHOUT", "NEUTRAL_ROTATION", "UNKNOWN"):
        assert (
            scan_module._regime_actionability(regime, Decimal("40.0"), Decimal("1.0"))
            == "WEAK_REGIME_BLOCK"
        )
    assert (
        scan_module._regime_actionability(
            "RECOVERY_THRUST", Decimal("56.0"), Decimal("8.0")
        )
        == "WEAK_REGIME_BLOCK"
    )
    assert (
        scan_module._regime_actionability(
            "RECOVERY_THRUST", Decimal("44.0"), Decimal("-1.0")
        )
        == "WEAK_REGIME_BLOCK"
    )


def test_contraction_ratio_is_unavailable_without_five_prior_sessions() -> None:
    assert scan_module._contraction_ratio_5d([], Decimal("2.0")) is None
    assert (
        scan_module._contraction_ratio_5d(
            [{"high": Decimal("101"), "low": Decimal("99")}] * 5,
            Decimal("2.0"),
        )
        is None
    )


def test_isin_resolution_reads_the_retained_session_cache(tmp_path: Path) -> None:
    directory = (
        tmp_path / "bharatstock-session-cache-v1" / "isin=INE002A01018" / "exchange=NSE"
    )
    directory.mkdir(parents=True)
    (directory / "session=2026-01-05.json").write_text(
        json.dumps({"symbol": "RELIANCE", "isin": "INE002A01018"})
    )
    assert scan_module._load_isin_by_symbol(tmp_path, ("RELIANCE",)) == {
        "RELIANCE": "INE002A01018"
    }


def test_scan_signal_decisions_v3_attaches_breadth_v2_preserving_closed_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        scan_module,
        "_scan_stock",
        lambda sym, *_args, **_kwargs: (
            build_trade_brief(
                sym, "INE002A01018", "NO_TRADE", None, {"status": "ELIGIBLE"}
            ),
            False,
            "ELIGIBLE",
            "100.0",
            None,
            "UPTREND",
            None,
        ),
    )
    scan = scan_signal_decisions_v3(
        tmp_path,
        symbols=(_SYMBOL,),
        refresh=False,
        clock=lambda: _NOW,
    )
    assert set(scan.keys()) == set(_SCAN_KEYS_V2)
    regime = cast(dict[str, object], scan["market_regime"])
    assert "breadth_v2" in regime
    breadth_v2 = cast(dict[str, object], regime["breadth_v2"])
    assert breadth_v2["regime_v2"] == "UNKNOWN"
    assert breadth_v2["leadership_watchlist"] == []


def _write_nse_schedule(
    root: Path,
    *,
    covered_from: date,
    covered_to: date,
    sessions: tuple[date, ...],
) -> None:
    session_dates = set(sessions)
    closures = [
        {
            "reason": "COMPOSED_WEEKEND_POLICY",
            "trade_date": date.fromordinal(ordinal).isoformat(),
        }
        for ordinal in range(covered_from.toordinal(), covered_to.toordinal() + 1)
        if date.fromordinal(ordinal) not in session_dates
    ]
    raw = json.dumps(
        {
            "as_of": "2026-10-15T00:00:00Z",
            "closures": closures,
            "covered_from": covered_from.isoformat(),
            "covered_to": covered_to.isoformat(),
            "schema_version": 3,
            "sessions": [{"trade_date": session.isoformat()} for session in sessions],
            "source": "nse-upstox-composed-calendar",
            "source_release": "composed-calendar@v1=" + "a" * 64,
            "timezone": "Asia/Kolkata",
        }
    ).encode()
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)


def _write_nse_bars(root: Path, rows: list[dict[str, object]]) -> None:
    directory = root / "adjusted_daily" / "provider=nse-bhavcopy" / "req=fixture"
    directory.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "symbol": [row["symbol"] for row in rows],
            "session": [row["session"] for row in rows],
            "open": [100.0] * len(rows),
            "high": [101.0] * len(rows),
            "low": [99.0] * len(rows),
            "close": [100.5] * len(rows),
            "volume": [1000] * len(rows),
        }
    )
    pq.write_table(table, directory / "data.parquet")


def test_nse_store_reader_drops_a_recent_gap_series(tmp_path: Path) -> None:
    sessions = (
        date(2026, 10, 12),
        date(2026, 10, 13),
        date(2026, 10, 14),
        date(2026, 10, 15),
    )
    _write_nse_schedule(
        tmp_path,
        covered_from=date(2026, 9, 1),
        covered_to=date(2026, 10, 15),
        sessions=sessions,
    )
    rows = [{"symbol": "AAA", "session": session} for session in sessions] + [
        {"symbol": "BBB", "session": session}
        for session in (sessions[0], sessions[2], sessions[3])
    ]
    _write_nse_bars(tmp_path, rows)

    bars = scan_module._load_historical_bars_by_symbol(  # pyright: ignore[reportPrivateUsage]
        tmp_path, ("AAA", "BBB"), provider="nse-bhavcopy"
    )

    assert set(bars["AAA"]) == set(sessions)
    assert bars["BBB"] == {}


def test_nse_store_reader_fails_closed_without_a_schedule(tmp_path: Path) -> None:
    _write_nse_bars(
        tmp_path,
        [{"symbol": "AAA", "session": date(2026, 10, 12)}],
    )

    bars = scan_module._load_historical_bars_by_symbol(  # pyright: ignore[reportPrivateUsage]
        tmp_path, ("AAA",), provider="nse-bhavcopy"
    )

    assert bars["AAA"] == {}


def test_nse_store_reader_leaves_an_empty_store_empty(tmp_path: Path) -> None:
    bars = scan_module._load_historical_bars_by_symbol(  # pyright: ignore[reportPrivateUsage]
        tmp_path, ("AAA",), provider="nse-bhavcopy"
    )

    assert bars == {"AAA": {}}


def test_nse_store_reader_leaves_an_empty_provider_dir_empty(tmp_path: Path) -> None:
    (tmp_path / "adjusted_daily" / "provider=nse-bhavcopy").mkdir(parents=True)

    bars = scan_module._load_historical_bars_by_symbol(  # pyright: ignore[reportPrivateUsage]
        tmp_path, ("AAA",), provider="nse-bhavcopy"
    )

    assert bars == {"AAA": {}}


def _write_nse_raw_session(root: Path, session: date) -> None:
    directory = (
        root
        / "bhavcopy-raw"
        / "source=nse-cm"
        / "format=udiff"
        / f"session={session.isoformat()}"
    )
    directory.mkdir(parents=True)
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
    body = buffer.getvalue()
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


def test_nse_store_reader_keeps_a_published_special_session(tmp_path: Path) -> None:
    sessions = (
        date(2026, 10, 12),
        date(2026, 10, 13),
        date(2026, 10, 14),
        date(2026, 10, 15),
    )
    special = date(2026, 10, 11)
    _write_nse_schedule(
        tmp_path,
        covered_from=date(2026, 9, 1),
        covered_to=date(2026, 10, 15),
        sessions=sessions,
    )
    _write_nse_raw_session(tmp_path, special)
    _write_nse_bars(
        tmp_path,
        [{"symbol": "AAA", "session": session} for session in (*sessions, special)],
    )

    bars = scan_module._load_historical_bars_by_symbol(  # pyright: ignore[reportPrivateUsage]
        tmp_path, ("AAA",), provider="nse-bhavcopy"
    )

    assert set(bars["AAA"]) == {*sessions, special}


def test_nse_store_reader_drops_an_unpublished_special_session(tmp_path: Path) -> None:
    sessions = (
        date(2026, 10, 12),
        date(2026, 10, 13),
        date(2026, 10, 14),
        date(2026, 10, 15),
    )
    special = date(2026, 10, 11)
    _write_nse_schedule(
        tmp_path,
        covered_from=date(2026, 9, 1),
        covered_to=date(2026, 10, 15),
        sessions=sessions,
    )
    _write_nse_bars(
        tmp_path,
        [{"symbol": "AAA", "session": session} for session in (*sessions, special)],
    )

    bars = scan_module._load_historical_bars_by_symbol(  # pyright: ignore[reportPrivateUsage]
        tmp_path, ("AAA",), provider="nse-bhavcopy"
    )

    assert bars["AAA"] == {}


def test_read_parquet_bars_applies_source_adjustment_factor(tmp_path: Path) -> None:
    d1, d2 = date(2026, 2, 2), date(2026, 2, 3)
    pq_path = (
        tmp_path
        / "adjusted_daily"
        / "provider=bharatstock"
        / "year=2026"
        / "part.parquet"
    )
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["ALPHA", "ALPHA", "ALPHA"],
                "session": [d1, d2, d2 + timedelta(days=1)],
                "open": [1000.0, 102.0, 103.0],
                "high": [1050.0, 106.0, 107.0],
                "low": [980.0, 100.0, 101.0],
                "close": [1020.0, 104.0, 105.0],
                "volume": [100_000, 1_000_000, 900_000],
                "source_adjustment_factor": ["0.1", "1", "bad"],
            }
        ),
        pq_path,
    )
    loaded = scan_module._load_historical_bars_by_symbol(tmp_path, ("ALPHA",))
    assert loaded["ALPHA"][d1]["open"] == Decimal("100.0")
    assert loaded["ALPHA"][d1]["close"] == Decimal("102.0")
    assert loaded["ALPHA"][d1]["volume"] == 1_000_000
    assert loaded["ALPHA"][d2]["close"] == Decimal("104.0")
    assert loaded["ALPHA"][d2]["volume"] == 1_000_000
    assert scan_module._parse_decimal_adjustment_factor(None) == Decimal("1")
    assert scan_module._parse_decimal_adjustment_factor(True) == Decimal("1")
    assert scan_module._parse_decimal_adjustment_factor("-2") == Decimal("1")


def test_breadth_v2_exposes_cohort_trend_positive_and_trend_actionable(
    tmp_path: Path,
) -> None:
    seq = _leadership_sequence(Decimal("103.5"), Decimal("104"))
    bars_by_symbol: dict[str, dict[date, dict[str, object]]] = {
        "LEAD": {
            cast(date, bar["session"]): {
                key: value for key, value in bar.items() if key != "session"
            }
            for bar in seq
        }
    }
    for peer_idx in range(3):
        bars_by_symbol[f"BULL_{peer_idx}"] = {
            date(2026, 1, 1) + timedelta(days=i): {
                "open": Decimal(str(round(100 + i * 0.02, 2))),
                "high": Decimal(str(round(101 + i * 0.02, 2))),
                "low": Decimal(str(round(99 + i * 0.02, 2))),
                "close": Decimal(str(round(100 + i * 0.02, 2))),
                "volume": 5_000_000,
            }
            for i in range(125)
        }
    targets = tuple(bars_by_symbol)
    _, breadth = scan_module._compute_breadth_and_benchmarks_v2(
        tmp_path,
        bars_by_symbol,
        targets,
        targets,
        frozenset({"LEAD"}),
        "NIFTY_200",
        dict.fromkeys(targets, "Industrials"),
    )
    assert breadth["regime_v2"] == "EXTENDED_FROTHY"
    assert breadth["cohort_trend_positive"] is True
    watchlist = cast(list[dict[str, object]], breadth["leadership_watchlist"])
    assert watchlist[0]["regime_actionability"] == "FROTHY_CAUTION"
    assert watchlist[0]["trend_actionable"] is True


def test_leadership_candidate_surfaces_stage2_pullback_reclaim_and_rejects_failures() -> (
    None
):
    start = date(2026, 1, 1)

    def _pb_seq(
        *,
        final_open: Decimal = Decimal("116.5"),
        final_high: Decimal = Decimal("122.0"),
        final_low: Decimal = Decimal("116.0"),
        final_close: Decimal = Decimal("121.0"),
        final_volume: int = 6_000_000,
        tight_pullback: bool = False,
    ) -> list[dict[str, object]]:
        seq: list[dict[str, object]] = []
        for idx in range(125):
            day = start + timedelta(days=idx)
            if idx < 109:
                row = {
                    "open": Decimal("100"),
                    "high": Decimal("102"),
                    "low": Decimal("99"),
                    "close": Decimal("100"),
                    "volume": 3_500_000,
                }
            elif idx <= (112 if tight_pullback else 115):
                row = {
                    "open": Decimal("117"),
                    "high": Decimal("124"),
                    "low": Decimal("116"),
                    "close": Decimal("122"),
                    "volume": 4_000_000,
                }
            elif idx < 123:
                row = (
                    {
                        "open": Decimal("117.5"),
                        "high": Decimal("118.0"),
                        "low": Decimal("116.5"),
                        "close": Decimal("117.0"),
                        "volume": 3_000_000,
                    }
                    if tight_pullback
                    else {
                        "open": Decimal("119"),
                        "high": Decimal("121"),
                        "low": Decimal("116"),
                        "close": Decimal("117.5"),
                        "volume": 3_000_000,
                    }
                )
            elif idx == 123:
                row = (
                    {
                        "open": Decimal("117.5"),
                        "high": Decimal("118.0"),
                        "low": Decimal("116.0"),
                        "close": Decimal("116.5"),
                        "volume": 3_000_000,
                    }
                    if tight_pullback
                    else {
                        "open": Decimal("119"),
                        "high": Decimal("119.5"),
                        "low": Decimal("115"),
                        "close": Decimal("116"),
                        "volume": 3_000_000,
                    }
                )
            else:
                row = {
                    "open": final_open,
                    "high": final_high,
                    "low": final_low,
                    "close": final_close,
                    "volume": final_volume,
                }
            seq.append({**row, "session": day})
        return seq

    candidate = scan_module._evaluate_leadership_candidate(
        "PBLDR",
        _pb_seq(),
        bm20=Decimal("2.0"),
        bm60=Decimal("2.0"),
        is_priority=True,
        universe_type="NIFTY_200",
        industry="Industrials",
        regime_v2="RECOVERY_THRUST",
        pct_positive_60d=Decimal("44.0"),
        delta_5d_positive_20d=Decimal("5.0"),
        isin="INE002A01018",
    )
    assert candidate is not None
    key, entry = candidate
    assert key[0] == 0
    assert entry["setup_tier"] == "PULLBACK_RECLAIM_LEADER"
    assert entry["breakout_horizons"] == ["PB_RECLAIM"]
    assert entry["trend_actionable"] is True
    assert Decimal(str(entry["volume_ratio_20d"])) >= Decimal("1.20")

    # Rejects low RS (< 15%), weak candle body (< 0.55), and low RVOL (< 1.2x).
    assert (
        scan_module._evaluate_leadership_candidate(
            "PBLDR",
            _pb_seq(),
            bm20=Decimal("15.0"),
            bm60=Decimal("15.0"),
            is_priority=True,
            universe_type="NIFTY_200",
            industry="Industrials",
        )
        is None
    )
    assert (
        scan_module._evaluate_leadership_candidate(
            "PBLDR",
            _pb_seq(final_open=Decimal("119.5")),
            bm20=Decimal("2.0"),
            bm60=Decimal("2.0"),
            is_priority=True,
            universe_type="NIFTY_200",
            industry="Industrials",
        )
        is None
    )
    assert (
        scan_module._evaluate_leadership_candidate(
            "PBLDR",
            _pb_seq(final_volume=1_000_000),
            bm20=Decimal("2.0"),
            bm60=Decimal("2.0"),
            is_priority=True,
            universe_type="NIFTY_200",
            industry="Industrials",
        )
        is None
    )

    # Over-extended single-bar reclaim (> 2.00 range units above prev high) is demoted, not actionable.
    extended = scan_module._evaluate_leadership_candidate(
        "PBLDR",
        _pb_seq(
            final_open=Decimal("118.2"),
            final_high=Decimal("124.0"),
            final_low=Decimal("117.5"),
            final_close=Decimal("123.5"),
            tight_pullback=True,
        ),
        bm20=Decimal("2.0"),
        bm60=Decimal("2.0"),
        is_priority=True,
        universe_type="NIFTY_200",
        industry="Industrials",
        regime_v2="RECOVERY_THRUST",
        pct_positive_60d=Decimal("44.0"),
        delta_5d_positive_20d=Decimal("5.0"),
    )
    assert extended is not None
    ext_key, ext_entry = extended
    assert ext_key[0] == 1
    assert ext_entry["setup_tier"] == "EXTENDED_BREAKOUT"
    assert ext_entry["trend_actionable"] is False

    # Exact minimum-history boundary (120 bars) admits valid pullback reclaim cleanly.
    min_hist = scan_module._evaluate_leadership_candidate(
        "PBLDR",
        _pb_seq()[5:],
        bm20=Decimal("2.0"),
        bm60=Decimal("2.0"),
        is_priority=True,
        universe_type="NIFTY_200",
        industry="Industrials",
    )
    assert min_hist is not None
    assert min_hist[1]["setup_tier"] == "PULLBACK_RECLAIM_LEADER"
