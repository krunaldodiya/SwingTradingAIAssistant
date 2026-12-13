"""Forward paper test for staged lifecycle + dynamic scaling (Plan 94).

Maintains three paper books over live scan candidates — baseline (next-open
after the breakout event), staged (next-open after retest confirmation), and
dynamic (staged entries risk-scaled by the PR2 rules mapped to live regimes) —
all evaluated with the existing paper-tracking forward evaluator on retained
bars only. No broker calls, no orders: this module is research bookkeeping.

State lives in ``<storage-root>/staged-paper-v1/state.json`` and is rewritten
atomically under the storage lease on every update; re-running a session is
idempotent because transitions are replayed deterministically from bars.
"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
from collections.abc import Mapping
from contextlib import suppress
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

from swing_trading_ai_assistant.historical_evaluation import (
    walkforward_eval as _walkforward_eval,
)

from . import paper_tracking as _paper_tracking
from . import signal_decisions_scan_v3 as _signal_decisions_scan_v3
from .storage_root_lease import LeaseOutcome, StorageRootLease, StorageRootLeaseError

_MAX_SINGLE_DAY_MOVE = _walkforward_eval._MAX_SINGLE_DAY_MOVE  # pyright: ignore[reportPrivateUsage]
_MIN_MEDIAN_TURNOVER_INR = _walkforward_eval._MIN_MEDIAN_TURNOVER_INR  # pyright: ignore[reportPrivateUsage]
_MIN_PRICE_INR = _walkforward_eval._MIN_PRICE_INR  # pyright: ignore[reportPrivateUsage]
_decimal_text = _paper_tracking._decimal_text  # pyright: ignore[reportPrivateUsage]
_evaluate_forward_trade = _paper_tracking._evaluate_forward_trade  # pyright: ignore[reportPrivateUsage]
_load_historical_bars_by_symbol = (
    _signal_decisions_scan_v3._load_historical_bars_by_symbol  # pyright: ignore[reportPrivateUsage]
)

STORE_DIRNAME = "staged-paper-v1"
STATE_FILENAME = "state.json"
SCOREBOARD_FILENAME = "scoreboard.json"
SCHEMA = "staged-paper@v1"
EXPIRY_SESSIONS = 10
PASS_MIN_TRADES = 15
PASS_MIN_SESSIONS = 30
PASS_MIN_PF = 1.10
BASE_RISK_FRACTION = 0.01
_HEALTHY_MAX_PCT50 = 55.0


def _pending_outcome() -> dict[str, Any]:
    return {"status": None, "net_r": None, "exit_session": None}


def _decimal(value: object) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return parsed if parsed.is_finite() else None


def _regime_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().rstrip("%"))
        except ValueError:
            return None
    return None


def _regime_entry(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    mapping = cast(Mapping[str, Any], raw)
    pct_pos = _regime_number(
        mapping.get("pct_positive_60d")
        if mapping.get("pct_positive_60d") is not None
        else mapping.get("pct_above_sma50")
    )
    delta20 = _regime_number(
        mapping.get("delta_5d_positive_20d")
        if mapping.get("delta_5d_positive_20d") is not None
        else mapping.get("delta_5d_above_sma20")
    )
    return {
        "pct50": pct_pos,
        "delta20": delta20,
        "label": str(mapping.get("regime_v2") or ""),
    }


def _is_healthy(entry: dict[str, Any] | None) -> bool:
    if entry is None:
        return False
    pct50 = entry.get("pct50")
    delta20 = entry.get("delta20")
    return (
        isinstance(pct50, float)
        and isinstance(delta20, float)
        and pct50 < _HEALTHY_MAX_PCT50
        and delta20 >= 0
    )


def _bar_float(bar: Mapping[str, Any], key: str) -> float:
    value = _decimal(bar.get(key))
    return float(value) if value is not None else 0.0


def _safety_ok(bar_list: list[Mapping[str, Any]], idx: int) -> bool:
    """Live mirror of walkforward ``_passes_common_safety`` thresholds."""
    close = _bar_float(bar_list[idx], "close")
    if close < _MIN_PRICE_INR:
        return False
    window_start = max(0, idx - 19)
    window = bar_list[window_start : idx + 1]
    turnovers = [_bar_float(bar, "close") * _bar_float(bar, "volume") for bar in window]
    # Upper median, mirroring the walkforward safety definition.
    if (
        not turnovers
        or sorted(turnovers)[len(turnovers) // 2] < _MIN_MEDIAN_TURNOVER_INR
    ):
        return False
    for pos in range(max(1, window_start), idx + 1):
        prev_close = _bar_float(bar_list[pos - 1], "close")
        if prev_close <= 0:
            return False
        if (
            abs(_bar_float(bar_list[pos], "close") - prev_close) / prev_close
            > _MAX_SINGLE_DAY_MOVE
        ):
            return False
    return True


def _median_range20(bar_list: list[Mapping[str, Any]], idx: int) -> float:
    """20-session median high-low candle range (pure price action, no ATR)."""
    start = max(0, idx - 19)
    ranges = [
        _bar_float(bar_list[pos], "high") - _bar_float(bar_list[pos], "low")
        for pos in range(start, idx + 1)
    ]
    return float(statistics.median(ranges)) if ranges else 0.0


def _dynamic_scale(
    bar_list: list[Mapping[str, Any]],
    confirm_idx: int,
    broken_high: Decimal,
    entry_regime_raw: object,
) -> float | None:
    entry_regime = _regime_entry(entry_regime_raw)
    if entry_regime is None:
        return None
    if _is_healthy(entry_regime):
        return 1.0
    if entry_regime.get("label") != "EXTENDED_FROTHY":
        return 0.0
    range20 = _median_range20(bar_list, confirm_idx)
    if range20 <= 0:
        return 0.0
    extension = (
        _bar_float(bar_list[confirm_idx], "close") - float(broken_high)
    ) / range20
    window = bar_list[max(0, confirm_idx - 4) : confirm_idx + 1]
    contraction = (
        statistics.fmean(
            _bar_float(bar, "high") - _bar_float(bar, "low") for bar in window
        )
        / range20
    )
    return 0.5 if extension <= 2.0 and contraction <= 0.90 else 0.0


def _outcome(
    entry_price: Decimal,
    stop_price: Decimal,
    discovery_session: date,
    *,
    bars_slice: dict[date, dict[str, Any]],
) -> dict[str, Any]:
    risk = entry_price - stop_price
    if risk <= 0:
        return {"status": "INVALID_RISK", "net_r": None, "exit_session": None}
    if not bars_slice:
        return _pending_outcome()
    record: dict[str, object] = {
        "entry_price_inr": _decimal_text(entry_price),
        "stop_reference_inr": _decimal_text(stop_price),
        "risk_per_share_inr": _decimal_text(risk),
        "target_2r_inr": _decimal_text(entry_price + (risk * 2)),
        "entry_session": discovery_session.isoformat(),
        "discovery_session": discovery_session.isoformat(),
    }
    evaluated = _evaluate_forward_trade(record, bars_slice)
    net_raw = evaluated.get("net_return_multiple_r")
    net_r: float | None = None
    if isinstance(net_raw, str):
        try:
            net_r = float(net_raw.rstrip("R"))
        except ValueError:
            net_r = None
    exit_session = evaluated.get("exit_session")
    return {
        "status": str(evaluated.get("status") or "ACTIVE"),
        "net_r": net_r,
        "exit_session": exit_session if isinstance(exit_session, str) else None,
    }


def _candidates_from_scan(
    scan: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], int, int]:
    candidates = scan.get("candidates")
    rows: list[Any] = (
        cast(list[Any], candidates) if isinstance(candidates, list) else []
    )
    created: list[dict[str, Any]] = []
    skipped_invalid = 0
    skipped_filtered = 0
    for candidate in rows:
        if not isinstance(candidate, Mapping):
            skipped_invalid += 1
            continue
        candidate_map = cast(Mapping[str, Any], candidate)
        summary_raw = candidate_map.get("candidate_summary")
        summary: Mapping[str, Any] = (
            cast(Mapping[str, Any], summary_raw)
            if isinstance(summary_raw, Mapping)
            else {}
        )
        safety_raw = candidate_map.get("safety_eligibility")
        safety: Mapping[str, Any] = (
            cast(Mapping[str, Any], safety_raw)
            if isinstance(safety_raw, Mapping)
            else {}
        )
        symbol = candidate_map.get("symbol")
        event_raw = summary.get("event_session")
        broken = _decimal(summary.get("broken_high_level_inr"))
        stop = _decimal(summary.get("supporting_stop_reference_inr"))
        try:
            event_session = date.fromisoformat(str(event_raw))
        except (TypeError, ValueError):
            event_session = None
        if (
            event_session is None
            or broken is None
            or stop is None
            or not isinstance(symbol, str)
            or not symbol
        ):
            skipped_invalid += 1
            continue
        if summary.get("setup_direction") != "UP" or safety.get("status") != "ELIGIBLE":
            skipped_filtered += 1
            continue
        created.append(
            {
                "symbol": symbol,
                "isin": str(candidate_map.get("isin") or ""),
                "exchange": str(candidate_map.get("exchange") or "NSE"),
                "event_session": event_session.isoformat(),
                "broken_high_inr": _decimal_text(broken),
                "stop_reference_inr": _decimal_text(stop),
            }
        )
    return created, skipped_invalid, skipped_filtered


def candidate_symbols(scan: Mapping[str, Any]) -> list[str]:
    """Symbols whose retained bars the CLI/update path needs for a scan page."""
    candidates, _, _ = _candidates_from_scan(scan)
    return [str(item["symbol"]) for item in candidates]


def _candidate_id(symbol: str, event_session: str, provider: str) -> str:
    seed = f"{symbol}|{event_session}|{provider}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


def _is_valid_session_str(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _load_state(
    store_dir: Path,
) -> tuple[list[dict[str, Any]], list[str]] | None:
    """Return (records, update_sessions); ([], []) when absent, None when malformed."""
    path = store_dir / STATE_FILENAME
    if not path.exists():
        return [], []
    try:
        payload_any: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(payload_any, dict):
        return None
    payload = cast(dict[str, Any], payload_any)
    if payload.get("schema") != SCHEMA:
        return None
    records_raw = payload.get("records")
    if not isinstance(records_raw, list):
        return None
    records_list = cast(list[Any], records_raw)
    if not all(isinstance(item, dict) for item in records_list):
        return None
    sessions_raw = payload.get("update_sessions")
    sessions: list[str] = (
        [item for item in cast(list[Any], sessions_raw) if isinstance(item, str)]
        if isinstance(sessions_raw, list)
        else []
    )
    return [cast(dict[str, Any], item) for item in records_list], sessions


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp-{os.getpid()}"
    data = (
        json.dumps(payload, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        with suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def _populate_baseline(
    record: dict[str, Any],
    *,
    dates: list[date],
    bar_list: list[Mapping[str, Any]],
    event_idx: int,
    event_date: date,
    stop: Decimal,
    sliced: dict[date, dict[str, Any]],
) -> None:
    record["baseline_entry"] = None
    record["baseline_outcome"] = _pending_outcome()
    if event_idx + 1 >= len(dates):
        return
    entry_price = _decimal(bar_list[event_idx + 1].get("open"))
    if entry_price is None:
        return
    record["baseline_entry"] = {
        "session": dates[event_idx + 1].isoformat(),
        "price_inr": _decimal_text(entry_price),
    }
    record["baseline_outcome"] = _outcome(
        entry_price, stop, event_date, bars_slice=sliced
    )


def _confirm_ok(
    bar_list: list[Mapping[str, Any]],
    pos: int,
    *,
    broken: Decimal,
    signal_low10: Decimal | None,
    regime_raw: object,
) -> bool:
    close = _decimal(bar_list[pos].get("close"))
    return (
        close is not None
        and close > broken
        and signal_low10 is not None
        and close >= signal_low10
        and _safety_ok(bar_list, pos)
        and _is_healthy(_regime_entry(regime_raw))
    )


def _find_transition(
    *,
    dates: list[date],
    bar_list: list[Mapping[str, Any]],
    event_idx: int,
    broken: Decimal,
    signal_low10: Decimal | None,
    regime_by_date: Mapping[date, Any] | None,
) -> tuple[int | None, int | None]:
    touch_idx: int | None = None
    confirm_idx: int | None = None
    last_idx = min(len(dates) - 1, event_idx + EXPIRY_SESSIONS)
    for pos in range(event_idx + 1, last_idx + 1):
        low = _decimal(bar_list[pos].get("low"))
        if low is None:
            continue
        if touch_idx is None and low <= broken:
            touch_idx = pos
        if confirm_idx is None and touch_idx is not None and pos > touch_idx:
            regime_raw = regime_by_date.get(dates[pos]) if regime_by_date else None
            if _confirm_ok(
                bar_list,
                pos,
                broken=broken,
                signal_low10=signal_low10,
                regime_raw=regime_raw,
            ):
                confirm_idx = pos
    return touch_idx, confirm_idx


def _populate_staged(
    record: dict[str, Any],
    *,
    dates: list[date],
    bar_list: list[Mapping[str, Any]],
    event_idx: int,
    broken: Decimal,
    stop: Decimal,
    sliced: dict[date, dict[str, Any]],
    touch_idx: int | None,
    confirm_idx: int | None,
    regime_by_date: Mapping[date, Any] | None,
) -> None:
    record["touched_session"] = (
        dates[touch_idx].isoformat() if touch_idx is not None else None
    )
    record["staged_entry"] = None
    record["staged_outcome"] = _pending_outcome()
    record["dynamic_scale"] = None
    if confirm_idx is None:
        record["confirm_session"] = None
        record["state"] = (
            "EXPIRED" if len(dates) - 1 > event_idx + EXPIRY_SESSIONS else "WATCH"
        )
        return
    record["state"] = "CONFIRMED"
    record["confirm_session"] = dates[confirm_idx].isoformat()
    if confirm_idx + 1 >= len(dates):
        return
    entry_price = _decimal(bar_list[confirm_idx + 1].get("open"))
    if entry_price is None:
        return
    record["staged_entry"] = {
        "session": dates[confirm_idx + 1].isoformat(),
        "price_inr": _decimal_text(entry_price),
    }
    record["staged_outcome"] = _outcome(
        entry_price, stop, dates[confirm_idx], bars_slice=sliced
    )
    record["dynamic_scale"] = _dynamic_scale(
        bar_list,
        confirm_idx,
        broken,
        regime_by_date.get(dates[confirm_idx + 1]) if regime_by_date else None,
    )


def _refresh_record(
    record: dict[str, Any],
    *,
    session_date: date,
    bars_all: Mapping[date, dict[str, Any]] | None,
    regime_by_date: Mapping[date, Any] | None,
) -> None:
    record.setdefault("baseline_entry", None)
    record.setdefault("baseline_outcome", _pending_outcome())
    record.setdefault("staged_entry", None)
    record.setdefault("staged_outcome", _pending_outcome())
    record.setdefault("dynamic_scale", None)
    if not bars_all:
        return
    dates = sorted(day for day in bars_all if day <= session_date)
    if not dates:
        return
    bar_list: list[Mapping[str, Any]] = [bars_all[day] for day in dates]
    try:
        event_date = date.fromisoformat(str(record.get("event_session", "")))
    except ValueError:
        return
    index_by_date = {day: idx for idx, day in enumerate(dates)}
    event_idx = index_by_date.get(event_date)
    if event_idx is None:
        return
    broken = _decimal(record.get("broken_high_inr"))
    stop = _decimal(record.get("stop_reference_inr"))
    if broken is None or stop is None:
        return
    sliced: dict[date, dict[str, Any]] = {day: bars_all[day] for day in dates}
    low_window = [
        _decimal(bar_list[pos].get("low"))
        for pos in range(max(0, event_idx - 9), event_idx + 1)
    ]
    lows = [value for value in low_window if value is not None]
    signal_low10 = min(lows) if lows else None
    if signal_low10 is not None:
        record["signal_low10_inr"] = _decimal_text(signal_low10)

    _populate_baseline(
        record,
        dates=dates,
        bar_list=bar_list,
        event_idx=event_idx,
        event_date=event_date,
        stop=stop,
        sliced=sliced,
    )

    touch_idx, confirm_idx = _find_transition(
        dates=dates,
        bar_list=bar_list,
        event_idx=event_idx,
        broken=broken,
        signal_low10=signal_low10,
        regime_by_date=regime_by_date,
    )
    _populate_staged(
        record,
        dates=dates,
        bar_list=bar_list,
        event_idx=event_idx,
        broken=broken,
        stop=stop,
        sliced=sliced,
        touch_idx=touch_idx,
        confirm_idx=confirm_idx,
        regime_by_date=regime_by_date,
    )


def _book_stats(
    entries: list[tuple[float | None, str | None, float]],
) -> dict[str, Any]:
    closed = [entry for entry in entries if entry[0] is not None]
    gains = sum(value for value, _, _ in closed if value is not None and value > 0)
    losses = sum(value for value, _, _ in closed if value is not None and value < 0)
    if losses < 0:
        profit_factor: float | None = round(gains / abs(losses), 4)
    elif gains > 0:
        # No losses to divide by: documented all-wins sentinel (Plan 94 §3.4).
        profit_factor = 999.0
    else:
        profit_factor = None
    wins = sum(1 for value, _, _ in closed if value is not None and value > 0)
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    for net_r, _, fraction in sorted(closed, key=lambda entry: entry[1] or ""):
        if net_r is None:
            continue
        equity *= 1.0 + fraction * net_r
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)
    return {
        "trades": len(entries),
        "closed": len(closed),
        "win_pct": round(100.0 * wins / len(closed), 2) if closed else None,
        "profit_factor": profit_factor,
        "total_r": round(sum(value for value, _, _ in closed if value is not None), 4),
        "return_pct": round((equity - 1.0) * 100.0, 2),
        "max_drawdown_pct": round(-max_drawdown * 100.0, 2),
    }


def evaluate_pass_bar(
    scoreboard: Mapping[str, Any],
    *,
    session_count: int,
    min_trades: int = PASS_MIN_TRADES,
    min_sessions: int = PASS_MIN_SESSIONS,
    min_pf: float = PASS_MIN_PF,
) -> dict[str, Any]:
    """Frozen before forward data (Plan 94 §3.5); never retroactively widened."""
    staged_raw = scoreboard.get("staged")
    staged: Mapping[str, Any] = (
        cast(Mapping[str, Any], staged_raw) if isinstance(staged_raw, Mapping) else {}
    )
    baseline_raw = scoreboard.get("baseline")
    baseline: Mapping[str, Any] = (
        cast(Mapping[str, Any], baseline_raw)
        if isinstance(baseline_raw, Mapping)
        else {}
    )
    reasons: list[str] = []
    closed = int(staged.get("closed") or 0)
    if closed < min_trades:
        reasons.append(f"staged closed trades {closed} below minimum {min_trades}")
    if session_count < min_sessions:
        reasons.append(f"sessions {session_count} below minimum {min_sessions}")
    base = {
        "min_trades": min_trades,
        "min_sessions": min_sessions,
        "min_pf": min_pf,
        "reasons": reasons,
    }
    if reasons:
        return {"status": "IN_PROGRESS", **base}
    profit_factor = staged.get("profit_factor")
    if not isinstance(profit_factor, (int, float)) or profit_factor < min_pf:
        reasons.append(f"staged profit factor {profit_factor} below {min_pf}")
    if not float(staged.get("return_pct") or 0.0) > float(
        baseline.get("return_pct") or 0.0
    ):
        reasons.append("staged return does not beat baseline return")
    if not float(staged.get("max_drawdown_pct") or 0.0) >= float(
        baseline.get("max_drawdown_pct") or 0.0
    ):
        reasons.append("staged max drawdown worse than baseline")
    return {"status": "PASS" if not reasons else "FAIL", **base}


def build_scoreboard(
    records: list[dict[str, Any]], *, session_count: int
) -> dict[str, Any]:
    baseline_entries: list[tuple[float | None, str | None, float]] = []
    staged_entries: list[tuple[float | None, str | None, float]] = []
    dynamic_entries: list[tuple[float | None, str | None, float]] = []
    for record in records:
        baseline_outcome = record.get("baseline_outcome")
        if record.get("baseline_entry") is not None and isinstance(
            baseline_outcome, Mapping
        ):
            baseline_map = cast(Mapping[str, Any], baseline_outcome)
            net_r = baseline_map.get("net_r")
            baseline_entries.append(
                (
                    float(net_r) if isinstance(net_r, (int, float)) else None,
                    str(baseline_map.get("exit_session") or "") or None,
                    BASE_RISK_FRACTION,
                )
            )
        if record.get("state") != "CONFIRMED" or record.get("staged_entry") is None:
            continue
        staged_outcome = record.get("staged_outcome")
        staged_map: Mapping[str, Any] = (
            cast(Mapping[str, Any], staged_outcome)
            if isinstance(staged_outcome, Mapping)
            else {}
        )
        net_r = staged_map.get("net_r")
        exit_session = str(staged_map.get("exit_session") or "") or None
        staged_value = float(net_r) if isinstance(net_r, (int, float)) else None
        staged_entries.append((staged_value, exit_session, BASE_RISK_FRACTION))
        scale = record.get("dynamic_scale")
        scale_value = float(scale) if isinstance(scale, (int, float)) else 0.0
        if scale_value > 0:
            dynamic_entries.append(
                (staged_value, exit_session, BASE_RISK_FRACTION * scale_value)
            )
    board: dict[str, Any] = {
        "baseline": _book_stats(baseline_entries),
        "staged": _book_stats(staged_entries),
        "dynamic": _book_stats(dynamic_entries),
        "session_count": session_count,
    }
    board["pass_bar"] = evaluate_pass_bar(board, session_count=session_count)
    return board


def update_staged_paper(
    storage_root: Path,
    session_date: date,
    scan: Mapping[str, Any],
    *,
    bars_by_symbol: Mapping[str, Mapping[date, dict[str, Any]]] | None = None,
    regime_by_date: Mapping[date, Any] | None = None,
    provider: str | None = None,
) -> dict[str, Any]:
    """Advance every watch to ``session_date`` and persist state + scoreboard."""
    resolved_provider = provider or str(scan.get("price_provider") or "bharatstock")
    store_dir = storage_root / STORE_DIRNAME
    unavailable: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "session": session_date.isoformat(),
        "warnings": [],
        "scoreboard": {"status": "UNAVAILABLE"},
    }
    try:
        lease_result = StorageRootLease.try_acquire(storage_root)
    except StorageRootLeaseError:
        unavailable["warnings"].append("STORAGE_LEASE_UNAVAILABLE")
        return unavailable
    if lease_result.outcome is not LeaseOutcome.ACQUIRED or lease_result.lease is None:
        unavailable["warnings"].append(
            f"STORAGE_LEASE_{lease_result.failure_code.value}"
        )
        return unavailable
    lease = lease_result.lease
    try:
        loaded_state = _load_state(store_dir)
        if loaded_state is None:
            unavailable["warnings"].append("MALFORMED_STATE")
            return unavailable
        records, prior_sessions = loaded_state
        raw_candidates, skipped_invalid, skipped_filtered = _candidates_from_scan(scan)
        by_id = {
            str(record.get("candidate_id")): record
            for record in records
            if isinstance(record.get("candidate_id"), str)
        }
        created = 0
        new_records: list[dict[str, Any]] = []
        for raw in raw_candidates:
            candidate_id = _candidate_id(
                str(raw["symbol"]), str(raw["event_session"]), resolved_provider
            )
            if candidate_id in by_id:
                continue
            record = {
                "candidate_id": candidate_id,
                "symbol": raw["symbol"],
                "isin": raw["isin"],
                "exchange": raw["exchange"],
                "price_provider": resolved_provider,
                "event_session": raw["event_session"],
                "broken_high_inr": raw["broken_high_inr"],
                "signal_low10_inr": None,
                "stop_reference_inr": raw["stop_reference_inr"],
                "state": "WATCH",
                "touched_session": None,
                "confirm_session": None,
                "baseline_entry": None,
                "baseline_outcome": _pending_outcome(),
                "staged_entry": None,
                "staged_outcome": _pending_outcome(),
                "dynamic_scale": None,
            }
            new_records.append(record)
            by_id[candidate_id] = record
            created += 1
        records = records + new_records
        symbols = {str(record.get("symbol") or "") for record in records} - {""}
        if bars_by_symbol is None:
            loaded = _load_historical_bars_by_symbol(
                storage_root, symbols, provider=resolved_provider
            )
            bars_map: Mapping[str, Mapping[date, dict[str, Any]]] = loaded
        else:
            bars_map = bars_by_symbol
        for record in records:
            _refresh_record(
                record,
                session_date=session_date,
                bars_all=bars_map.get(str(record.get("symbol") or "")),
                regime_by_date=regime_by_date,
            )
        # Forward-test sessions only: distinct update sessions persisted in the
        # store (never the full retained bar history).
        update_sessions = sorted(
            {
                *(s for s in prior_sessions if _is_valid_session_str(s)),
                session_date.isoformat(),
            }
        )
        session_count = len(update_sessions)
        scoreboard = build_scoreboard(records, session_count=session_count)
        _write_json_atomic(
            store_dir / STATE_FILENAME,
            {
                "schema": SCHEMA,
                "updated_session": session_date.isoformat(),
                "update_sessions": update_sessions,
                "records": records,
            },
        )
        _write_json_atomic(
            store_dir / SCOREBOARD_FILENAME,
            {
                "schema": SCHEMA,
                "status": "OK",
                "session": session_date.isoformat(),
                **scoreboard,
            },
        )
        return {
            "status": "OK",
            "session": session_date.isoformat(),
            "created": created,
            "skipped_invalid": skipped_invalid,
            "skipped_filtered": skipped_filtered,
            "records": len(records),
            "warnings": [],
            "scoreboard": scoreboard,
        }
    finally:
        lease.close()
