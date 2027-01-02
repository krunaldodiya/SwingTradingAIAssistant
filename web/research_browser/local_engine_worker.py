# ruff: noqa: E402
"""Isolated LOCAL_ENGINE backtest worker subprocess (stdin JSON -> stdout JSON).

The worker runs in its own process so rotation_allocations.py's process-global
PHASES override cannot leak into web worker processes or concurrent jobs.  It
is read-only against an optional data root, never touches broker/order state,
and emits only a validated LOCAL_ENGINE job envelope on stdout.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import contextlib
import hashlib
import json
import math
import os
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from .engine_benchmark import current_peak_rss_kb, elapsed_ms, make_benchmark_telemetry
from .evaluation_source import (
    BACKTEST_PERFORMANCE_SCHEMA,
    LOCAL_ENGINE_ERROR_SCHEMA,
    LOCAL_ENGINE_JOB_SCHEMA,
    LOCAL_ENGINE_REQUEST_SCHEMA,
    LOCAL_ENGINE_SLICE1_CAPITAL_INR,
    LOCAL_ENGINE_SLICE1_WINDOW_END,
    LOCAL_ENGINE_SLICE1_WINDOW_START,
    LOCAL_ENGINE_SUPPORTED_COST_BPS,
    BacktestProfileError,
    build_backtest_engine_envelope,
    resolve_backtest_profile,
    validate_backtest_engine_report,
)

PYTHON_REFERENCE_KERNEL_VERSION = "python-reference-local@v1"
WORKER_ENGINE_VERSION = "local-engine-worker@v1"
WINDOW_START = date.fromisoformat(LOCAL_ENGINE_SLICE1_WINDOW_START)
WINDOW_END = date.fromisoformat(LOCAL_ENGINE_SLICE1_WINDOW_END)
EXPECTED_SESSIONS = 2961
SUPPORTED_CAPITAL_INR = LOCAL_ENGINE_SLICE1_CAPITAL_INR
SUPPORTED_COST_BPS = LOCAL_ENGINE_SUPPORTED_COST_BPS

VALIDATION_ERROR_CODES = frozenset(
    {
        "LOCAL_ENGINE_INVALID_PARAMETERS",
        "LOCAL_ENGINE_UNSUPPORTED_WINDOW",
        "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
        "LOCAL_ENGINE_UNSUPPORTED_COST_BPS",
        "LOCAL_ENGINE_UNSUPPORTED_PROFILE",
        "LOCAL_ENGINE_DUPLICATE_PROFILE",
        "LOCAL_ENGINE_DATA_ROOT_REQUIRED",
    }
)
DATA_ERROR_CODES = frozenset(
    {
        "LOCAL_ENGINE_DATA_UNAVAILABLE",
        "LOCAL_ENGINE_WORKER_FAILED",
    }
)
WORKER_ERROR_CODES = VALIDATION_ERROR_CODES | DATA_ERROR_CODES


class WorkerRequestError(Exception):
    """Sanitized worker failure carrying a closed code and exit status."""

    def __init__(self, code: str) -> None:
        if code not in WORKER_ERROR_CODES:
            code = "LOCAL_ENGINE_WORKER_FAILED"
        self.code = code
        self.exit_status = 2 if code in VALIDATION_ERROR_CODES else 3
        super().__init__(code)


def _repo_root() -> Path:
    configured = os.environ.get("SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT", "").strip()
    if configured:
        candidate = Path(configured).resolve()
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[2]


def _configure_engine_path(root: Path) -> None:
    for path in (root, root / "src", root / "research" / "rotation_challenger"):
        text = str(path)
        if text not in sys.path:
            sys.path.insert(0, text)


def _configure_engine_data_root(data_root: Path) -> Path:
    resolved = data_root.resolve()
    # HOME is pointed at data_root.parent for frozen Path.home()-based helpers;
    # the explicit delivery_notice_supplement.ROOT and
    # selective_corrected_comparison.DATA_ROOT rebinding below covers every
    # context read (verified zero Path.home() reads on the context path).
    os.environ["HOME"] = str(resolved.parent)
    import delivery_notice_supplement  # noqa: PLC0415  # type: ignore[import-not-found]
    import selective_corrected_comparison  # noqa: PLC0415  # type: ignore[import-not-found]

    delivery_notice_supplement.ROOT = resolved
    selective_corrected_comparison.DATA_ROOT = resolved
    return resolved


def _stdin_json() -> dict[str, Any]:
    raw = sys.stdin.buffer.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("request too large")
    if not raw:
        raise ValueError("empty request")

    def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate request key")
            result[key] = value
        return result

    payload = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=_pairs,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
    )
    if not isinstance(payload, dict):
        raise ValueError("request must be object")
    return payload


def _validate_request(  # noqa: C901
    payload: dict[str, Any],
) -> tuple[dict[str, Any], str, str, str]:
    if payload.get("schema") != LOCAL_ENGINE_REQUEST_SCHEMA:
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    allowed = {"schema", "job_id", "run_revision", "parameters", "data_root"}
    if set(payload) - allowed:
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    job_id = payload.get("job_id")
    run_revision = payload.get("run_revision")
    parameters = payload.get("parameters")
    if type(job_id) is not str or not 1 <= len(job_id) <= 64:
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    if type(run_revision) is not str or not 1 <= len(run_revision) <= 128:
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    if not isinstance(parameters, dict):
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    required = {
        "profiles",
        "from_date",
        "to_date",
        "starting_cash_inr",
        "cost_bps",
    }
    if set(parameters) != required:
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    profiles = parameters["profiles"]
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 4:
        raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
    seen_canonical: set[str] = set()
    for profile in profiles:
        if type(profile) is not str:
            raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS")
        try:
            entry = resolve_backtest_profile(profile)
        except BacktestProfileError:
            raise WorkerRequestError("LOCAL_ENGINE_UNSUPPORTED_PROFILE") from None
        canonical = entry["canonical_profile"]
        if canonical is None or not entry["local_engine_supported"]:
            raise WorkerRequestError("LOCAL_ENGINE_UNSUPPORTED_PROFILE")
        if canonical in seen_canonical:
            raise WorkerRequestError("LOCAL_ENGINE_DUPLICATE_PROFILE")
        seen_canonical.add(canonical)
    if (
        parameters["from_date"] != WINDOW_START.isoformat()
        or parameters["to_date"] != WINDOW_END.isoformat()
    ):
        raise WorkerRequestError("LOCAL_ENGINE_UNSUPPORTED_WINDOW")
    if (
        type(parameters["starting_cash_inr"]) is not int
        or parameters["starting_cash_inr"] != SUPPORTED_CAPITAL_INR
    ):
        raise WorkerRequestError("LOCAL_ENGINE_UNSUPPORTED_CAPITAL")
    if (
        type(parameters["cost_bps"]) is not int
        or parameters["cost_bps"] not in SUPPORTED_COST_BPS
    ):
        raise WorkerRequestError("LOCAL_ENGINE_UNSUPPORTED_COST_BPS")
    data_root = payload.get("data_root")
    if (
        type(data_root) is not str
        or not data_root.strip()
        or len(data_root) > 1024
        or "\x00" in data_root
    ):
        raise WorkerRequestError("LOCAL_ENGINE_DATA_ROOT_REQUIRED")
    return parameters, job_id, run_revision, data_root.strip()


def _digest_json(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _timestamps(days: list[date]) -> tuple[str, str]:
    return days[0].isoformat(), days[-1].isoformat()


def _monthly_drawdowns(days: list[date], curve: list[float]) -> list[dict[str, Any]]:
    """Derive canonical monthly drawdown rows from daily close-mark NAVs.

    ``curve`` is ``[NAV_0, *daily_navs]`` with length ``len(days) + 1``.
    """
    if len(curve) != len(days) + 1:
        raise ValueError("curve/day mismatch")
    if any(left >= right for left, right in zip(days, days[1:], strict=False)):
        raise ValueError("drawdown session dates must be strictly increasing")
    nav0 = float(curve[0])
    navs = [float(value) for value in curve[1:]]
    nav_by_day = dict(zip(days, navs, strict=True))
    running_peak_nav = nav0
    running_peak_day: date | None = None
    by_month: dict[str, list[tuple[date, float, date | None, int]]] = defaultdict(list)
    for index, (day, nav) in enumerate(zip(days, navs, strict=True)):
        if nav > running_peak_nav:
            running_peak_nav = nav
            running_peak_day = day
        drawdown = 100.0 * (nav / running_peak_nav - 1.0)
        by_month[day.strftime("%Y-%m")].append((day, drawdown, running_peak_day, index))
    months = sorted(by_month)
    rows: list[dict[str, Any]] = []
    for month_index, month in enumerate(months):
        entries = by_month[month]
        worst_dd = min(entry[1] for entry in entries)
        trough_day, trough_dd, peak_day, trough_index = next(
            entry for entry in entries if entry[1] == worst_dd
        )
        if worst_dd == 0.0:
            first_day = entries[0][0].isoformat()
            peak_date = first_day
            trough_date = first_day
            recovery_date = first_day
        else:
            trough_date = trough_day.isoformat()
            if peak_day is not None:
                peak_date = peak_day.isoformat()
                recovery_threshold = nav_by_day[peak_day]
            else:
                # Governing peak is initial capital (NAV_0): the retained
                # backtest-performance@v1 fixture convention reports the trough
                # date as peak_date and recovers to that reported date's NAV.
                peak_date = trough_date
                recovery_threshold = nav_by_day[trough_day]
            recovery_date = None
            for later_index in range(trough_index + 1, len(days)):
                if navs[later_index] >= recovery_threshold:
                    recovery_date = days[later_index].isoformat()
                    break
        last_dd = entries[-1][1]
        rows.append(
            {
                "month": month,
                "peak_date": peak_date,
                "trough_date": trough_date,
                "recovery_date": recovery_date,
                "peak_to_trough_drawdown_pct": (
                    0.0 if trough_dd == 0.0 else round(trough_dd, 6)
                ),
                "end_of_month_drawdown_pct": (
                    0.0 if last_dd == 0.0 else round(last_dd, 6)
                ),
                "partial": month_index == 0 or month_index == len(months) - 1,
                "evaluated_sessions": len(entries),
            }
        )
    return rows


def _regime_breakdown(context: Any, replay: Any) -> list[dict[str, Any]]:
    if not replay.days or len(replay.curve) != len(replay.days) + 1:
        return []
    buckets: dict[str, list[float]] = defaultdict(list)
    for index, day in enumerate(replay.days):
        regime = context.regimes.get(day)
        label = (
            str(regime[0])
            if isinstance(regime, (tuple, list)) and regime
            else "unknown"
        )
        returns = replay.curve[index + 1] / replay.curve[index] - 1.0
        buckets[label].append(float(returns))
    rows: list[dict[str, Any]] = []
    for label in sorted(buckets):
        values = buckets[label]
        wealth = 1.0
        for value in values:
            wealth *= 1.0 + value
        rows.append(
            {
                "regime": label,
                "sessions": len(values),
                "net_return_percent": 100.0 * (wealth - 1.0),
                "trades": 0,
            }
        )
    return rows


def _engine_trade_rows(  # noqa: C901
    context: Any, replay: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Derive bounded-format trade/open details from the replay ledger."""
    import portfolio_research as research  # noqa: PLC0415  # type: ignore[import-not-found]
    import rotation_allocations as allocation  # noqa: PLC0415  # type: ignore[import-not-found]
    import round_trips  # noqa: PLC0415  # type: ignore[import-not-found]

    day_set = set(replay.days)
    actions = context.filtered_mapping(context.actions, day_set)
    transfers = context.filtered_mapping(context.transfers, day_set)
    terminal = research.terminal_unit_fills(replay.fills, actions, transfers)
    final_marks = allocation.final_marks(context, replay)
    book = round_trips.aggregate(
        terminal,
        final_marks,
        0.0,
        starting_equity=replay.curve[0],
    )
    if abs(book["nav"] - replay.curve[-1]) > 0.02:
        raise ValueError("engine trade ledger does not reconcile to NAV")

    # Collect per-symbol episode fill aggregates in the same chronological order
    # used by round_trips.aggregate so displayed details remain reconcilable.
    grouped: dict[tuple[date, str, str], list[tuple[Any, ...]]] = defaultdict(list)
    for row in terminal:
        day, phase, symbol, side, quantity, price, fee, _sleeve = row
        if phase not in ("OPEN", "INTRADAY"):
            continue
        grouped[(day, phase, str(symbol))].append(
            (str(side), float(quantity), float(price), float(fee))
        )
    opens: dict[str, dict[str, Any]] = {}
    details: list[dict[str, Any]] = []
    global_order = sorted(
        grouped,
        key=lambda key: (key[0], 0 if key[1] == "OPEN" else 1, key[2]),
    )
    for day_key, _phase, symbol in global_order:
        rows = grouped[(day_key, _phase, symbol)]
        buys = sum(q for side, q, _, _ in rows if side == "BUY")
        sells = sum(q for side, q, _, _ in rows if side == "SELL")
        buy_value = sum(q * p for side, q, p, _ in rows if side == "BUY")
        sell_value = sum(q * p for side, q, p, _ in rows if side == "SELL")
        fees = sum(f for _, _, _, f in rows)
        episode = opens.get(symbol)
        if episode is None:
            episode = {
                "symbol": symbol,
                "entry": day_key,
                "buy_qty": 0.0,
                "sell_qty": 0.0,
                "buy_value": 0.0,
                "sell_value": 0.0,
                "fees": 0.0,
            }
            opens[symbol] = episode
        episode["buy_qty"] += buys
        episode["sell_qty"] += sells
        episode["buy_value"] += buy_value
        episode["sell_value"] += sell_value
        episode["fees"] += fees
        remaining = episode["buy_qty"] - episode["sell_qty"]
        if remaining <= 1e-9:
            if abs(remaining) > 1e-6:
                raise ValueError("engine episode quantity mismatch")
            net_pnl = episode["sell_value"] - episode["buy_value"] - episode["fees"]
            qty_float = episode["buy_qty"]
            if qty_float <= 0:
                opens.pop(symbol, None)
                continue
            qty = max(1, int(round(qty_float)))
            entry_price = episode["buy_value"] / qty_float if qty_float > 0 else 0.0
            fees_value = episode["fees"]
            # Keep displayed entry price actual and reconcile exit price to the
            # fee-inclusive episode P&L for whole-share schema compatibility.
            exit_price = entry_price + (net_pnl + fees_value) / qty
            if not math.isfinite(exit_price) or exit_price < 0:
                exit_price = max(0.0, episode["sell_value"] / max(qty_float, 1e-9))
            details.append(
                {
                    "symbol": symbol,
                    "entry_date": episode["entry"],
                    "exit_date": day_key,
                    "entry_price_inr": float(entry_price),
                    "exit_price_inr": float(exit_price),
                    "quantity": qty,
                    "fees_inr": float(fees_value),
                    "net_pnl_inr": float(net_pnl),
                    "holding_days": max(0, (day_key - episode["entry"]).days),
                }
            )
            opens.pop(symbol, None)
    # Match canonical trip ordering by exit/entry/symbol and assign stable ids.
    details.sort(key=lambda row: (row["exit_date"], row["entry_date"], row["symbol"]))
    trades: list[dict[str, Any]] = []
    for index, detail in enumerate(details, start=1):
        trades.append(
            {
                "trade_id": f"TRD-{index:06d}",
                "position_id": f"POS-{index:06d}",
                "symbol": detail["symbol"],
                "entry_date": detail["entry_date"].isoformat(),
                "exit_date": detail["exit_date"].isoformat(),
                "entry_price_inr": detail["entry_price_inr"],
                "exit_price_inr": detail["exit_price_inr"],
                "quantity": detail["quantity"],
                "fees_inr": detail["fees_inr"],
                "net_pnl_inr": detail["net_pnl_inr"],
                "holding_days": detail["holding_days"],
                "entry_reason": "engine_replay_entry",
                "exit_reason": "engine_replay_exit",
                "entry_fill_ref": f"FILL-{index:06d}A",
                "exit_fill_ref": f"FILL-{index:06d}B",
            }
        )
    open_rows: list[dict[str, Any]] = []
    last_day = replay.days[-1] if replay.days else None
    for index, open_position in enumerate(book["open_positions"], start=1):
        symbol = str(open_position["symbol"])
        qty_float = float(open_position["quantity"])
        qty = max(0, int(round(qty_float)))
        basis = float(open_position["basis"])
        entry_price = basis / qty_float if qty_float > 0 else 0.0
        market = final_marks.get(symbol) if last_day is not None else None
        entry_date = str(open_position["entry"])
        holding_days = (
            max(0, (last_day - date.fromisoformat(entry_date)).days)
            if last_day is not None
            else 0
        )
        open_rows.append(
            {
                "symbol": symbol,
                "entry_date": entry_date,
                "quantity": qty,
                "entry_price_inr": max(0.0, float(entry_price)),
                "market_price_inr": float(market) if market is not None else None,
                "unrealized_pnl_inr": (
                    float(qty_float * float(market) - basis)
                    if market is not None
                    else None
                ),
                "holding_days": holding_days,
                "entry_reason": f"engine_open_position_{index}",
            }
        )
    open_rows.sort(key=lambda row: row["symbol"])
    return trades, open_rows


def _unfilled_signal_rows(replay: Any) -> list[dict[str, Any]]:
    fills_by_key: dict[tuple[str, str, str], int] = defaultdict(int)
    for day, _phase, symbol, side, qty, _price, _fee, sleeve in replay.fills:
        if side == "BUY":
            fills_by_key[(day.isoformat(), str(sleeve), str(symbol))] += int(qty)
    events = list(getattr(replay, "selection_events", []) or [])
    days = list(getattr(replay, "days", []) or [])
    # Match base days.index(day) semantics: first occurrence wins on duplicates.
    day_index = dict(zip(reversed(days), reversed(range(len(days))), strict=True))
    rows: list[dict[str, Any]] = []
    for event in events:
        review = event.get("review")
        sleeve = str(event.get("sleeve"))
        requested = event.get("requested") or {}
        reserved = event.get("reserved") or {}
        if not isinstance(review, date) or not isinstance(requested, dict):
            continue
        next_day = None
        if review in day_index:
            idx = day_index[review]
            if idx + 1 < len(days):
                next_day = days[idx + 1]
        for symbol in sorted(requested):
            requested_qty = int(requested.get(symbol, 0) or 0)
            reserved_qty = int(reserved.get(symbol, 0) or 0)
            filled_qty = (
                fills_by_key.get((next_day.isoformat(), sleeve, str(symbol)), 0)
                if next_day is not None
                else 0
            )
            if requested_qty > filled_qty:
                rows.append(
                    {
                        "symbol": str(symbol),
                        "signal_date": review.isoformat(),
                        "reason": (
                            "unreserved_or_unfilled_purchase"
                            if reserved_qty < requested_qty or filled_qty < reserved_qty
                            else "unfilled_purchase"
                        ),
                    }
                )
    rows.sort(key=lambda row: (row["signal_date"], row["symbol"]))
    for index, row in enumerate(rows, start=1):
        row["signal_id"] = f"SIG-{index:06d}"
    return [
        {
            "signal_id": row["signal_id"],
            "symbol": row["symbol"],
            "signal_date": row["signal_date"],
            "reason": row["reason"],
        }
        for row in rows
    ]


def _build_web_report(
    context: Any,
    replay: Any,
    *,
    requested_profile: str,
    cost_bps: int,
    run_revision: str,
    job_id: str,
) -> dict[str, Any]:
    import portfolio_research as research  # noqa: PLC0415  # type: ignore[import-not-found]
    import rotation_allocations as allocation  # noqa: PLC0415  # type: ignore[import-not-found]

    compact = allocation.compact_account_metrics(context, replay, cost_bps=cost_bps)
    contract = compact["performance_contract"]
    provenance = dict(contract.get("provenance") or {})
    provenance["metric_contract_version"] = BACKTEST_PERFORMANCE_SCHEMA
    series = contract.get("series")
    if not isinstance(series, dict):
        raise ValueError("performance contract missing canonical series")
    days = list(replay.days)
    series_days = [date.fromisoformat(item) for item in series["session_dates"]]
    monthly_curve = [
        float(series["starting_capital_inr"]),
        *(float(value) for value in series["nav_inr"]),
    ]
    provenance.setdefault(
        "requested_window", [days[0].isoformat(), days[-1].isoformat()]
    )
    provenance["effective_window"] = [
        series["session_dates"][0],
        series["session_dates"][-1],
    ]
    provenance.setdefault("first_evaluated_date", series["session_dates"][0])
    provenance.setdefault("last_evaluated_date", series["session_dates"][-1])
    provenance.setdefault("start_date", series["session_dates"][0])
    provenance.setdefault("end_date", series["session_dates"][-1])
    provenance.setdefault(
        "day_count_convention",
        "account_cagr_365.25_inclusive_calendar_days; daily_risk_252_sessions_per_year",
    )
    provenance.setdefault("periodicity", "SESSION")
    provenance.setdefault("periods_per_year", 252)
    benchmark_relative = dict(contract.get("benchmark_relative") or {})
    benchmark_reason = (
        provenance.get("benchmark_unavailable_reason")
        if benchmark_relative.get("status") == "UNAVAILABLE"
        else None
    )
    if benchmark_relative.get("status") == "UNAVAILABLE" and benchmark_reason is None:
        benchmark_reason = benchmark_relative.get("reason") or "BENCHMARK_UNAVAILABLE"
    trades, open_positions = _engine_trade_rows(context, replay)
    unfilled = _unfilled_signal_rows(replay)
    metrics = dict(contract["metrics"])
    metrics["open_positions"] = len(open_positions)
    generated_at = (
        datetime.now(UTC).replace(tzinfo=None).isoformat(timespec="microseconds") + "Z"
    )
    report_id = f"ENG-{job_id[:44].upper()}"
    report = {
        "schema": BACKTEST_PERFORMANCE_SCHEMA,
        "scope": "ACCOUNT",
        "status": "COMPLETE",
        "report_id": report_id,
        "classification": "RETAINED_ENGINE_REPORT",
        "synthetic": False,
        "generated_at": generated_at,
        "engine_revision": run_revision,
        "profile": requested_profile,
        "profile_version": f"local-engine@{run_revision}"[:64],
        "research_label": "Isolated local engine historical replay",
        "supported_history": "Verified local corrected panel and calendar",
        "calendar": "NSE verified historical session calendar",
        "actual_sessions": len(days),
        "indicator_warmup_sessions": 0,
        "starting_cash_inr": int(round(float(series["starting_capital_inr"]))),
        "cost_bps": int(cost_bps),
        "accounting_policy": "FIFO_ADJUSTED_PRICE_DELIVERY_TARIFF",
        "input_fingerprints": [
            {"name": "nav", "sha256": research.paper_digest(list(replay.curve))},
            {
                "name": "fills",
                "sha256": research.paper_digest(
                    [[str(day), *row] for day, *row in replay.fills]
                ),
            },
        ],
        "provenance": provenance,
        "metrics": metrics,
        "unavailable": dict(contract.get("unavailable") or {}),
        "series": series,
        "monthly_drawdowns": _monthly_drawdowns(series_days, monthly_curve),
        "benchmark_relative": benchmark_relative,
        "benchmark_unavailable_reason": benchmark_reason,
        "period_returns": contract["period_returns"],
        "regime_breakdown": _regime_breakdown(context, replay),
        "trades": trades,
        "open_positions": open_positions,
        "unfilled_signals": unfilled,
        "disclosure": (
            "Validated LOCAL_ENGINE historical replay output; research only, "
            "not investment advice, not a sandboxed synthetic fixture."
        ),
    }
    # Drop any contradictory null-reason entries that cannot occur for the
    # complete engine path; validator fails closed if a null lacks a reason.
    return report


def _build_context(data_root: Path) -> Any:
    import rotation_allocations as allocation  # noqa: PLC0415  # type: ignore[import-not-found]

    return allocation.corrected_context(data_root)


def _is_directory(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def run(payload: dict[str, Any], *, query_ms: float) -> dict[str, Any]:
    parameters, job_id, run_revision, raw_data_root = _validate_request(payload)
    data_root = Path(raw_data_root)
    if not _is_directory(data_root):
        raise WorkerRequestError("LOCAL_ENGINE_DATA_UNAVAILABLE")
    root = _repo_root()
    _configure_engine_path(root)
    resolved_data_root = _configure_engine_data_root(data_root)
    import reference_parity_runner as runner  # noqa: PLC0415  # type: ignore[import-not-found]
    import rotation_allocations as allocation  # noqa: PLC0415  # type: ignore[import-not-found]

    cost_bps = int(parameters["cost_bps"])
    engine_started = perf_counter()
    try:
        context = _build_context(resolved_data_root)
    except WorkerRequestError:
        raise
    except (OSError, ValueError, KeyError):
        raise WorkerRequestError("LOCAL_ENGINE_DATA_UNAVAILABLE") from None
    if (
        len(context.days) != EXPECTED_SESSIONS
        or context.days[0] != WINDOW_START
        or context.days[-1] != WINDOW_END
    ):
        raise WorkerRequestError("LOCAL_ENGINE_DATA_UNAVAILABLE")
    metrics, flags, diagnostics, ref_curve = allocation.compute_daily_reference(
        context, cost_bps
    )
    context.daily_reference_metrics[cost_bps] = metrics
    context.trigger_flags[cost_bps] = flags
    context.trigger_diagnostics[cost_bps] = diagnostics
    context.daily_reference_curves[cost_bps] = ref_curve
    novol_rankings: dict[int, list[str]] | None = None
    profiles_param = list(parameters["profiles"])
    reports: list[dict[str, Any]] = []
    for requested_profile in profiles_param:
        entry = resolve_backtest_profile(requested_profile)
        canonical = entry["canonical_profile"]
        if canonical == "BASELINE_R4":
            replay = allocation.run_variant(context, 4, cost_bps=cost_bps, flags=flags)
        elif canonical == "GATE_RANK_NOVOL_PLUS_RETAIN":
            if novol_rankings is None:
                novol_rankings = runner._novol25_rankings(context)
            replay = runner._run_novol25_replay(
                context,
                novol_rankings,
                flags=flags,
                cost_bps=cost_bps,
            )
        else:
            raise WorkerRequestError("LOCAL_ENGINE_UNSUPPORTED_PROFILE")
        report = _build_web_report(
            context,
            replay,
            requested_profile=requested_profile,
            cost_bps=cost_bps,
            run_revision=run_revision,
            job_id=job_id,
        )
        # Bind engine data/context digests from the verified context itself.
        digests = {
            "panel_sha256": _digest_json(
                {
                    "context_sha256": context.context_sha256,
                    "data_sha256": context.data_sha256,
                    "sessions": len(context.days),
                    "symbols": len(context.panel[0]),
                }
            ),
            "data_sha256": context.data_sha256,
            "context_sha256": context.context_sha256,
        }
        envelope = build_backtest_engine_envelope(
            report,
            requested_profile=requested_profile,
            start_date=parameters["from_date"],
            end_date=parameters["to_date"],
            starting_capital_inr=int(parameters["starting_cash_inr"]),
            cost_bps=cost_bps,
            universe="NIFTY_500",
            input_digests=digests,
            run_revision=run_revision,
            engine_version=WORKER_ENGINE_VERSION,
            kernel_version=PYTHON_REFERENCE_KERNEL_VERSION,
            job_id=job_id,
            job_parameters=parameters,
            benchmark=make_benchmark_telemetry(cold=None, warm=None),
        )
        reports.append(envelope)
    simulation_ms = elapsed_ms(engine_started)
    total_so_far = query_ms + simulation_ms
    for report in reports:
        # Fill cold timing slots on each envelope with measured values only;
        # unmeasured stages remain explicit nulls.
        report["benchmark"] = make_benchmark_telemetry(
            cold={
                "query_ms": query_ms,
                "simulation_ms": simulation_ms,
                "total_ms": total_so_far,
            },
            warm=None,
            cold_peak_rss_kb=current_peak_rss_kb(),
        )
        validate_backtest_engine_report(report)
    return {
        "schema": LOCAL_ENGINE_JOB_SCHEMA,
        "execution_mode": "LOCAL_ENGINE",
        "job_id": job_id,
        "run_revision": run_revision,
        "reports": reports,
    }


def _emit_error(stream: Any, code: str, exit_status: int) -> int:
    if code not in WORKER_ERROR_CODES:
        code = "LOCAL_ENGINE_WORKER_FAILED"
        exit_status = 3
    encoded = (
        json.dumps(
            {"code": code, "schema": LOCAL_ENGINE_ERROR_SCHEMA},
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )
    with contextlib.suppress(Exception):
        sys.stderr.write(f"{code}\n")
        sys.stderr.flush()
    stream.write(encoded)
    stream.flush()
    return exit_status


def main() -> int:
    started = perf_counter()
    real_stdout = sys.stdout
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                payload = _stdin_json()
            except ValueError:
                raise WorkerRequestError("LOCAL_ENGINE_INVALID_PARAMETERS") from None
            query_ms = elapsed_ms(started)
            output = run(payload, query_ms=query_ms)
            # Measure serialization explicitly and seal it into each envelope's
            # benchmark block before emitting the final immutable stdout JSON.
            serialize_started = perf_counter()
            _ = json.dumps(
                output,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
                ensure_ascii=True,
            )
            serialization_ms = elapsed_ms(serialize_started)
            total_observed = elapsed_ms(started)
            for report in output["reports"]:
                benchmark = report["benchmark"]
                cold = dict(benchmark["cold"])
                cold["serialization_ms"] = serialization_ms
                cold["total_ms"] = max(
                    float(cold.get("total_ms") or 0.0), total_observed
                )
                report["benchmark"] = make_benchmark_telemetry(
                    cold={
                        key: cold.get(key)
                        for key in (
                            "query_ms",
                            "hash_ms",
                            "features_ms",
                            "rank_ms",
                            "simulation_ms",
                            "serialization_ms",
                            "total_ms",
                        )
                    },
                    warm=None,
                    cold_peak_rss_kb=int(benchmark["peak_rss_kb"]),
                )
                validate_backtest_engine_report(report)
            encoded = (
                json.dumps(
                    output,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                    ensure_ascii=True,
                )
                + "\n"
            )
    except WorkerRequestError as exc:
        return _emit_error(real_stdout, exc.code, exc.exit_status)
    except Exception:  # noqa: BLE001 - report sanitized closed code only
        return _emit_error(real_stdout, "LOCAL_ENGINE_WORKER_FAILED", 3)
    real_stdout.write(encoded)
    real_stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
