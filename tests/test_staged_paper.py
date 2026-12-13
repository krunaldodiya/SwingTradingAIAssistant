"""Tests for the staged paper tracker (Plan 94): state machine, scoreboard, pass bar."""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from swing_trading_ai_assistant.market_data import staged_paper as sp
from swing_trading_ai_assistant.market_data.storage_root_lease import (
    LeaseOutcome,
    StorageRootLease,
)

BASE = date(2026, 1, 1)


def _day(index: int) -> date:
    return BASE + timedelta(days=index)


def _bars(
    closes: list[float],
    *,
    opens: dict[int, float] | None = None,
    ranges: dict[int, float] | None = None,
) -> dict[date, dict[str, Any]]:
    """Date->bar map; default range 2.0 (high=close+1, low=close-1)."""
    opens = opens or {}
    ranges = ranges or {}
    bars: dict[date, dict[str, Any]] = {}
    for idx, close in enumerate(closes):
        half = ranges.get(idx, 2.0) / 2.0
        bars[_day(idx)] = {
            "open": Decimal(str(opens.get(idx, close))),
            "high": Decimal(str(close + half)),
            "low": Decimal(str(close - half)),
            "close": Decimal(str(close)),
            "volume": Decimal("9000000"),
        }
    return bars


def _regime(
    dates: Any,
    *,
    pct60: float = 40.0,
    delta20: float = 0.0,
    label: str = "RECOVERY_THRUST",
) -> dict[date, dict[str, Any]]:
    return {
        d: {
            "pct_positive_60d": pct60,
            "delta_5d_positive_20d": delta20,
            "regime_v2": label,
        }
        for d in dates
    }


def _scan(
    *, event_idx: int = 10, broken: float = 126.0, stop: float = 110.0
) -> dict[str, Any]:
    return {
        "candidates": [
            {
                "symbol": "AAA",
                "isin": "INE000A01001",
                "safety_eligibility": {"status": "ELIGIBLE"},
                "candidate_summary": {
                    "setup_direction": "UP",
                    "event_session": _day(event_idx).isoformat(),
                    "broken_high_level_inr": str(broken),
                    "supporting_stop_reference_inr": str(stop),
                    "current_price_inr": str(broken - 1),
                },
            }
        ]
    }


def _root(tmp_path: Path) -> Path:
    os.chmod(tmp_path, 0o700)
    return tmp_path


def _confirm_closes() -> list[float]:
    # idx0-9 drift 100..109, idx10 event close 125, idx11 touch (low 124),
    # idx12 confirm close 128, idx13 entry bar opens 127 then fade to stop.
    closes = [100.0 + i for i in range(10)] + [
        125.0,
        125.0,
        128.0,
        126.0,
        122.0,
        118.0,
        114.0,
        111.0,
        109.0,
        108.0,
        107.0,
        106.0,
    ]
    return closes


def _state(root: Path) -> dict[str, Any]:
    return json.loads((root / "staged-paper-v1" / "state.json").read_text())


def test_touch_then_later_close_confirms_and_enters_next_open(tmp_path: Path) -> None:
    root = _root(tmp_path)
    bars = _bars(_confirm_closes(), opens={11: 126.0, 13: 127.0})
    result = sp.update_staged_paper(
        root,
        _day(12),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    assert result["status"] == "OK" and result["created"] == 1
    record = _state(root)["records"][0]
    assert record["state"] == "CONFIRMED"
    assert record["confirm_session"] == _day(12).isoformat()
    assert record["touched_session"] == _day(11).isoformat()
    # No bar after confirmation yet in this run -> entry pending.
    assert record["staged_entry"] is None
    result2 = sp.update_staged_paper(
        root,
        _day(20),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    record = _state(root)["records"][0]
    assert record["staged_entry"]["session"] == _day(13).isoformat()
    assert record["staged_entry"]["price_inr"] == "127"
    assert record["staged_outcome"]["status"] == "INVALIDATED"
    assert record["baseline_outcome"]["status"] in {"INVALIDATED", "ACTIVE"}
    assert result2["scoreboard"]["staged"]["trades"] == 1


def test_same_bar_touch_and_close_above_does_not_confirm(tmp_path: Path) -> None:
    closes = [100.0 + i for i in range(10)] + [125.0, 130.0, 131.0, 132.0]
    bars = _bars(closes, opens={11: 126.0, 13: 131.0})
    # idx11: close 130 > broken 126 but touch happens on the same bar (low 129? no:
    # default low = close-1 = 129 > 126 -> widen range so low dips to touch).
    bars[_day(11)]["low"] = Decimal("120")
    root = _root(tmp_path)
    regime = _regime(bars)
    sp.update_staged_paper(
        root, _day(11), _scan(), bars_by_symbol={"AAA": bars}, regime_by_date=regime
    )
    record = _state(root)["records"][0]
    assert record["state"] == "WATCH"
    assert record["confirm_session"] is None
    sp.update_staged_paper(
        root, _day(13), _scan(), bars_by_symbol={"AAA": bars}, regime_by_date=regime
    )
    record = _state(root)["records"][0]
    assert record["state"] == "CONFIRMED"
    assert record["confirm_session"] == _day(12).isoformat()


def test_expiry_without_confirmation(tmp_path: Path) -> None:
    root = _root(tmp_path)
    closes = [100.0 + i for i in range(10)] + [125.0] + [124.0] * 20
    bars = _bars(closes, opens={11: 126.0})
    bars[_day(11)]["low"] = Decimal("120")  # touch, never closes above 126
    sp.update_staged_paper(
        root,
        _day(25),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    record = _state(root)["records"][0]
    assert record["state"] == "EXPIRED"
    assert record["staged_outcome"]["status"] is None
    scoreboard = sp.build_scoreboard([record], session_count=30)
    assert scoreboard["staged"]["trades"] == 0
    assert scoreboard["baseline"]["trades"] == 1


def test_idempotent_rerun_creates_nothing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    bars = _bars(_confirm_closes(), opens={11: 126.0, 13: 127.0})
    first = sp.update_staged_paper(
        root,
        _day(20),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    second = sp.update_staged_paper(
        root,
        _day(20),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    assert first["created"] == 1 and second["created"] == 0
    assert len(_state(root)["records"]) == 1


def test_lease_busy_degrades_without_mutation(tmp_path: Path) -> None:
    root = _root(tmp_path)
    bars = _bars(_confirm_closes(), opens={11: 126.0, 13: 127.0})
    lease_result = StorageRootLease.try_acquire(root)
    assert lease_result.outcome is LeaseOutcome.ACQUIRED
    lease = lease_result.lease
    assert lease is not None
    try:
        result = sp.update_staged_paper(
            root,
            _day(20),
            _scan(),
            bars_by_symbol={"AAA": bars},
            regime_by_date=_regime(bars),
        )
    finally:
        lease.close()
    assert result["status"] == "UNAVAILABLE"
    assert not (root / "staged-paper-v1" / "state.json").exists()


def test_dynamic_scale_half_for_frothy_tight_entry(tmp_path: Path) -> None:
    root = _root(tmp_path)
    # Tight ranges (1.0) around confirmation idx8-12; entry bar idx13 regime frothy.
    bars = _bars(
        _confirm_closes(),
        opens={11: 126.0, 13: 127.0},
        ranges={8: 1.0, 9: 1.0, 10: 1.0, 11: 1.0, 12: 1.0},
    )
    regime = _regime(bars)
    regime[_day(13)] = {
        "pct_positive_60d": 75.0,
        "delta_5d_positive_20d": 2.0,
        "regime_v2": "EXTENDED_FROTHY",
    }
    sp.update_staged_paper(
        root,
        _day(20),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=regime,
    )
    record = _state(root)["records"][0]
    assert record["state"] == "CONFIRMED"
    assert record["dynamic_scale"] == pytest.approx(0.5)


def _fake_record(net_r: float, *, exit_idx: int, scale: float = 1.0) -> dict[str, Any]:
    return {
        "symbol": "AAA",
        "state": "CONFIRMED",
        "baseline_entry": {"session": _day(11).isoformat(), "price_inr": "126"},
        "staged_entry": {"session": _day(13).isoformat(), "price_inr": "127"},
        "baseline_outcome": {
            "status": "WINDOW_EXPIRED",
            "net_r": -0.5,
            "exit_session": _day(exit_idx).isoformat(),
        },
        "staged_outcome": {
            "status": "WINDOW_EXPIRED",
            "net_r": net_r,
            "exit_session": _day(exit_idx).isoformat(),
        },
        "dynamic_scale": scale,
    }


def test_pass_bar_minimums_and_verdicts() -> None:
    winners = [_fake_record(1.0, exit_idx=20 + i) for i in range(14)]
    board = sp.build_scoreboard(winners, session_count=40)
    assert board["pass_bar"]["status"] == "IN_PROGRESS"

    winners15 = winners + [_fake_record(1.0, exit_idx=40)]
    board = sp.build_scoreboard(winners15, session_count=40)
    assert board["pass_bar"]["status"] == "PASS"

    losers = [_fake_record(-1.0, exit_idx=20 + i) for i in range(15)]
    board = sp.build_scoreboard(losers, session_count=40)
    assert board["pass_bar"]["status"] == "FAIL"

    board = sp.build_scoreboard(winners15, session_count=10)
    assert board["pass_bar"]["status"] == "IN_PROGRESS"


def test_session_count_counts_forward_updates_only(tmp_path: Path) -> None:
    root = _root(tmp_path)
    closes = [100.0 + i for i in range(10)] + [125.0] + [124.0] * 390
    bars = _bars(closes, opens={11: 126.0})
    regime = _regime(bars)
    first = sp.update_staged_paper(
        root, _day(30), _scan(), bars_by_symbol={"AAA": bars}, regime_by_date=regime
    )
    assert first["scoreboard"]["session_count"] == 1
    assert any(
        "sessions 1 below" in reason
        for reason in first["scoreboard"]["pass_bar"]["reasons"]
    )
    second = sp.update_staged_paper(
        root, _day(31), _scan(), bars_by_symbol={"AAA": bars}, regime_by_date=regime
    )
    assert second["scoreboard"]["session_count"] == 2
    rerun = sp.update_staged_paper(
        root, _day(31), _scan(), bars_by_symbol={"AAA": bars}, regime_by_date=regime
    )
    assert rerun["scoreboard"]["session_count"] == 2


def test_malformed_and_deeply_nested_state_degrades(tmp_path: Path) -> None:
    root = _root(tmp_path)
    store = root / "staged-paper-v1"
    store.mkdir()
    bars = _bars(_confirm_closes(), opens={11: 126.0, 13: 127.0})
    (store / "state.json").write_text("{not json")
    result = sp.update_staged_paper(
        root,
        _day(20),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    assert result["status"] == "UNAVAILABLE"
    assert "MALFORMED_STATE" in result["warnings"]
    (store / "state.json").write_text("[" * 5000 + "]" * 5000)
    result2 = sp.update_staged_paper(
        root,
        _day(20),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    assert result2["status"] == "UNAVAILABLE"


def test_future_bars_do_not_leak_into_earlier_update(tmp_path: Path) -> None:
    root = _root(tmp_path)
    bars = _bars(_confirm_closes(), opens={11: 126.0, 13: 127.0})
    sp.update_staged_paper(
        root,
        _day(12),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    record = _state(root)["records"][0]
    assert record["state"] == "CONFIRMED"
    assert record["staged_entry"] is None
    assert record["baseline_outcome"]["status"] == "ACTIVE"


def test_confirm_at_expiry_boundary(tmp_path: Path) -> None:
    root = _root(tmp_path)
    closes = [100.0 + i for i in range(10)] + [125.0] + [124.0] * 9 + [128.0, 127.0]
    bars = _bars(closes, opens={11: 126.0, 21: 127.0})
    sp.update_staged_paper(
        root,
        _day(21),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    record = _state(root)["records"][0]
    assert record["state"] == "CONFIRMED"
    assert record["confirm_session"] == _day(20).isoformat()


def test_safety_jump_blocks_confirmation(tmp_path: Path) -> None:
    root = _root(tmp_path)
    closes = [100.0 + i for i in range(10)] + [125.0, 120.0, 170.0, 171.0]
    bars = _bars(closes, opens={11: 126.0, 13: 171.0})
    sp.update_staged_paper(
        root,
        _day(13),
        _scan(),
        bars_by_symbol={"AAA": bars},
        regime_by_date=_regime(bars),
    )
    record = _state(root)["records"][0]
    assert record["state"] == "WATCH"
    assert record["confirm_session"] is None
