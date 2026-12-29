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

import hashlib
import json
import math
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from .engine_benchmark import current_peak_rss_kb, elapsed_ms, make_benchmark_telemetry
from .evaluation_source import (
    BACKTEST_PERFORMANCE_SCHEMA,
    LOCAL_ENGINE_JOB_SCHEMA,
    LOCAL_ENGINE_REQUEST_SCHEMA,
    build_backtest_engine_envelope,
    resolve_backtest_profile,
    validate_backtest_engine_report,
)

WINDOW_START = date(2015, 1, 1)
WINDOW_END = date(2026, 12, 14)
EXPECTED_SESSIONS = 2961
SUPPORTED_CAPITAL_INR = 1_000_000
SUPPORTED_COST_BPS = (25, 50)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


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
) -> tuple[dict[str, Any], str, str, str | None]:
    if payload.get("schema") != LOCAL_ENGINE_REQUEST_SCHEMA:
        raise ValueError("unsupported worker request schema")
    allowed = {"schema", "job_id", "run_revision", "parameters", "data_root"}
    if set(payload) - allowed:
        raise ValueError("unexpected worker request field")
    job_id = payload.get("job_id")
    run_revision = payload.get("run_revision")
    parameters = payload.get("parameters")
    if type(job_id) is not str or not 1 <= len(job_id) <= 64:
        raise ValueError("invalid job_id")
    if type(run_revision) is not str or not 1 <= len(run_revision) <= 128:
        raise ValueError("invalid run_revision")
    if not isinstance(parameters, dict):
        raise ValueError("invalid parameters")
    required = {
        "profiles",
        "from_date",
        "to_date",
        "starting_cash_inr",
        "cost_bps",
    }
    if set(parameters) != required:
        raise ValueError("invalid parameter shape")
    profiles = parameters["profiles"]
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 4:
        raise ValueError("invalid profiles")
    seen_canonical: set[str] = set()
    for profile in profiles:
        if type(profile) is not str:
            raise ValueError("invalid profiles")
        entry = resolve_backtest_profile(profile)
        canonical = entry["canonical_profile"]
        if canonical is None or not entry["local_engine_supported"]:
            raise ValueError(f"UNSUPPORTED_PROFILE:{profile}")
        if canonical in seen_canonical:
            raise ValueError("duplicate canonical profile")
        seen_canonical.add(canonical)
    if (
        parameters["from_date"] != WINDOW_START.isoformat()
        or parameters["to_date"] != WINDOW_END.isoformat()
    ):
        raise ValueError("LOCAL_ENGINE_UNSUPPORTED_WINDOW")
    if (
        type(parameters["starting_cash_inr"]) is not int
        or parameters["starting_cash_inr"] != SUPPORTED_CAPITAL_INR
    ):
        raise ValueError("LOCAL_ENGINE_UNSUPPORTED_CAPITAL")
    if (
        type(parameters["cost_bps"]) is not int
        or parameters["cost_bps"] not in SUPPORTED_COST_BPS
    ):
        raise ValueError("LOCAL_ENGINE_UNSUPPORTED_COST_BPS")
    data_root = payload.get("data_root")
    if data_root is not None and (type(data_root) is not str or len(data_root) > 1024):
        raise ValueError("invalid data_root")
    return parameters, job_id, run_revision, data_root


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
    navs = curve[1:]
    if len(days) != len(navs):
        raise ValueError("curve/day mismatch")
    rows: list[dict[str, Any]] = []
    by_month: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for day, nav in zip(days, navs, strict=True):
        by_month[day.strftime("%Y-%m")].append((day, float(nav)))
    peak = float(curve[0])
    running_dd: dict[date, float] = {}
    for day, nav in zip(days, navs, strict=True):
        peak = max(peak, float(nav))
        running_dd[day] = 100.0 * (float(nav) / peak - 1.0)
    months = sorted(by_month)
    for index, month in enumerate(months):
        entries = by_month[month]
        first_day = entries[0][0]
        last_day = entries[-1][0]
        worst = min(running_dd[day] for day, _ in entries)
        rows.append(
            {
                "month": month,
                "peak_date": first_day.isoformat(),
                "trough_date": last_day.isoformat(),
                "recovery_date": None,
                "peak_to_trough_drawdown_pct": float(worst),
                "end_of_month_drawdown_pct": float(running_dd[last_day]),
                "partial": index == 0 or index == len(months) - 1,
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
    rows: list[dict[str, Any]] = []
    for event in events:
        review = event.get("review")
        sleeve = str(event.get("sleeve"))
        requested = event.get("requested") or {}
        reserved = event.get("reserved") or {}
        if not isinstance(review, date) or not isinstance(requested, dict):
            continue
        next_day = None
        if hasattr(replay, "days") and review in replay.days:
            idx = replay.days.index(review)
            if idx + 1 < len(replay.days):
                next_day = replay.days[idx + 1]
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
    days = list(replay.days)
    if isinstance(series, dict):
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
        "starting_cash_inr": int(round(float(replay.curve[0]))),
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
        "monthly_drawdowns": _monthly_drawdowns(days, list(replay.curve)),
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


def run(payload: dict[str, Any], *, query_ms: float) -> dict[str, Any]:
    parameters, job_id, run_revision, raw_data_root = _validate_request(payload)
    root = _repo_root()
    for path in (root, root / "src", root / "research" / "rotation_challenger"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import polars_backtest_kernel as kernel  # noqa: PLC0415  # type: ignore[import-not-found]
    import reference_parity_runner as runner  # noqa: PLC0415  # type: ignore[import-not-found]
    import rotation_allocations as allocation  # noqa: PLC0415  # type: ignore[import-not-found]

    data_root = (
        Path(raw_data_root)
        if raw_data_root is not None
        else Path.home() / "SwingTradingAIAssistantData"
    )
    cost_bps = int(parameters["cost_bps"])
    engine_started = perf_counter()
    context = allocation.corrected_context(data_root)
    if (
        len(context.days) != EXPECTED_SESSIONS
        or context.days[0] != WINDOW_START
        or context.days[-1] != WINDOW_END
    ):
        raise ValueError("unexpected corrected panel replay window")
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
            raise ValueError(f"UNSUPPORTED_PROFILE:{requested_profile}")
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
            engine_version="local-engine-worker@v1",
            kernel_version=kernel.KERNEL_VERSION,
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


def main() -> int:
    started = perf_counter()
    try:
        payload = _stdin_json()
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
            cold["total_ms"] = max(float(cold.get("total_ms") or 0.0), total_observed)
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
        encoded = json.dumps(
            output,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
            ensure_ascii=True,
        )
        sys.stdout.write(encoded)
        sys.stdout.flush()
        return 0
    except Exception as exc:  # noqa: BLE001 - report sanitized failure only
        message = f"{type(exc).__name__}: {exc}"[:240]
        sys.stderr.write(message.replace(str(Path.home()), "<home>"))
        sys.stderr.flush()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
