#!/usr/bin/env python3
"""Render one research pass as a factual Markdown report.

A nightly pass already produces scan, analysis, dossiers, lifecycle, breadth and
freshness artifacts. Reading them requires an agent or a person. This command
turns them into one page that states only what the artifacts contain.

The scheduled path also retains ranked completed-close research signals.
Legacy policy outcomes remain separate diagnostics.

Exit codes: 0 rendered, 1 no scan page for the requested date, 2 invalid input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import cast

from swing_trading_ai_assistant.historical_evaluation import (
    outcome_monitor,
    strategy_report,
)
from swing_trading_ai_assistant.historical_evaluation.portfolio_risk import (
    normalize_regime_label,
)
from swing_trading_ai_assistant.market_data.research_tier import (
    evaluate_research_tier,
    evaluate_research_tier_v2,
)
from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    ScanDecisionEvidenceUnavailable,
    read_scan_decision_evidence_completed_session_v1,
)
from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
    _load_historical_bars_by_symbol,
)
from swing_trading_ai_assistant.portfolio.heat import (
    compute_candidate_sizing,
    load_heat_artifact,
)

Json = dict[str, object]

_POLICY_GATE_IDS = (
    "RANGE20_AVAILABLE",
    "VOLUME_EXPANSION",
    "CANDLE_BODY_QUALITY",
    "RETEST_CONFIRMED",
    "WEEKLY_TREND_UP",
    "DEMAND_ZONE_VALID",
    "EXTENSION_WITHIN_2_RANGE",
    "RISK_POSITIVE",
)
_LEGACY_GATE_ALIASES = {
    "RANGE20_AVAILABLE": "ATR_AVAILABLE",
    "EXTENSION_WITHIN_2_RANGE": "EXTENSION_WITHIN_2_ATR",
}
_CANONICAL_GATE_ALIASES = {v: k for k, v in _LEGACY_GATE_ALIASES.items()}
_GATE_DISPLAY = {
    "PASS": "PASS",
    "FAIL": "FAIL",
    "PENDING": "PEND",
    "UNAVAILABLE": "UNAV",
}


def _mapping(value: object) -> Json:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, object], value).items()}


def _rows(value: object) -> list[Json]:
    if not isinstance(value, list):
        return []
    return [_mapping(item) for item in cast(list[object], value)]


def _sequence(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _count(value: object) -> int:
    return value if isinstance(value, int) else 0


def _load(path: Path) -> Json | None:
    if not path.is_file():
        return None
    try:
        payload: object = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return _mapping(payload)


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def _valid_day(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _observation_layer_stopped(scan: Json) -> bool:
    """True when every member stopped before any market fact existed."""
    rows = _rows(scan.get("candidates")) + _rows(scan.get("other_stocks"))
    if not rows:
        return False
    return all(
        row.get("failed_rule") == "OBSERVATION_STRUCTURE_NOT_READY" for row in rows
    )


def _completed_session(
    storage_root: Path, scan: Json, handle: str | None
) -> str | None:
    """Return the session the page's evidence was bound to, when established.

    ``swing-trade-scan@v3`` projects no top-level session, so the run date is only
    a label. The admitted retained record is the authority; the run date is never
    promoted to a completed session.
    """
    direct = scan.get("latest_completed_session")
    if isinstance(direct, str):
        return direct[:10]
    if handle:
        try:
            record = read_scan_decision_evidence_completed_session_v1(
                storage_root, handle
            )
        except ScanDecisionEvidenceUnavailable:
            return None
        value = record.get("completed_session")
        return value if isinstance(value, str) else None
    return None


def _latest_session(directory: Path) -> str | None:
    days = sorted(
        day
        for path in directory.glob("scan-*.json")
        if _DAY.fullmatch(day := path.stem.removeprefix("scan-")) and _valid_day(day)
    )
    return days[-1] if days else None


def _scan(directory: Path, day: str) -> Json | None:
    page = _load(directory / f"scan-{day}.json")
    if page is None:
        return None
    inner = page.get("scan")
    return _mapping(cast(object, inner)) if isinstance(inner, dict) else page


def _soft_strength(tier: Json, gate_id: str) -> str | None:
    for gate in _rows(tier.get("soft_gates")):
        if gate.get("id") == gate_id:
            return _text(gate.get("strength"))
    return None


def _research_rows(analysis: Json | None) -> list[Json]:
    rows: list[Json] = []
    for member in _rows((analysis or {}).get("members")):
        tier = evaluate_research_tier(member)
        label = _text(tier.get("tier"))
        if label not in {"RESEARCH_QUALIFIED", "RESEARCH_WATCH"}:
            continue
        risk = next(
            (
                _text(_mapping(gate).get("observed"))
                for gate in _rows(tier.get("hard_gates"))
                if gate.get("id") in {"RISK_WITHIN_3_5_RANGE", "RISK_WITHIN_3_5_ATR"}
            ),
            None,
        )
        levels = _mapping(member.get("levels"))
        retest = _mapping(member.get("retest"))
        last_close = _text(retest.get("last_close"))
        broken_high = _text(levels.get("broken_high"))
        stop = _text(levels.get("display_stop")) or _text(levels.get("structural_stop"))
        vs_level_pct = None
        try:
            if last_close is not None and broken_high is not None:
                lc = float(last_close)
                bh = float(broken_high)
                if bh:
                    vs_level_pct = f"{((lc - bh) / bh) * 100:+.2f}%"
        except (TypeError, ValueError):
            vs_level_pct = None
        nearest_resistance = _mapping(levels.get("nearest_resistance"))
        policy = _mapping(member.get("policy"))
        policy_gates = _rows(policy.get("gates"))
        rows.append(
            {
                "symbol": _text(member.get("symbol")) or "?",
                "tier": label,
                "volume": _soft_strength(tier, "VOLUME_EXPANSION"),
                "weekly": _soft_strength(tier, "WEEKLY_TREND_UP"),
                "candle": _soft_strength(tier, "CANDLE_BODY_QUALITY"),
                "risk": risk,
                "policy_outcome": _text(policy.get("outcome")),
                "gate_status": {
                    _text(gate.get("id")) or "?": _text(gate.get("status"))
                    or "UNAVAILABLE"
                    for gate in policy_gates
                    if _text(gate.get("id")) is not None
                },
                "event_session": _text(member.get("event_session")),
                "age_sessions": retest.get("sessions_after_event"),
                "retest_state": _text(retest.get("state")),
                "last_close": last_close,
                "broken_high": broken_high,
                "vs_level_pct": vs_level_pct,
                "stop": stop,
                "support_distance_range": _text(levels.get("support_distance_range"))
                or _text(levels.get("support_distance_atr")),
                "resistance_distance_range": _text(
                    levels.get("resistance_distance_range")
                )
                or _text(levels.get("resistance_distance_atr")),
                "nearest_resistance": _text(nearest_resistance.get("price")),
                "flags": ", ".join(str(flag) for flag in _sequence(tier.get("flags"))),
            }
        )
    return rows


def _research_rows_v2(analysis: Json | None) -> list[Json]:
    if analysis is None:
        return []
    rows: list[Json] = []
    for member in _rows(analysis.get("members")):
        raw_t2 = member.get("research_tier_v2")
        has_v2_signals = isinstance(raw_t2, dict) or any(
            k in member for k in ("breadth_context", "relative_strength", "candle")
        )
        if not has_v2_signals:
            continue
        tier2 = (
            _mapping(cast(object, raw_t2))
            if isinstance(raw_t2, dict)
            else evaluate_research_tier_v2(member)
        )
        label = _text(tier2.get("tier"))
        if label not in {"RESEARCH_QUALIFIED", "RESEARCH_WATCH"}:
            continue
        levels = _mapping(member.get("levels"))
        eff_risk_range = (
            _text(levels.get("effective_risk_range"))
            or _text(levels.get("risk_range_units"))
            or _text(levels.get("effective_risk_atr"))
            or _text(levels.get("risk_atr"))
        )
        rows.append(
            {
                "symbol": _text(member.get("symbol")) or "?",
                "tier": label,
                "weekly": _soft_strength(tier2, "WEEKLY_ALIGNMENT"),
                "candle": _soft_strength(tier2, "CANDLE_QUALITY"),
                "volume": _soft_strength(tier2, "VOLUME_BALANCE"),
                "rs": _soft_strength(tier2, "LEADERSHIP_RS"),
                "headroom": _soft_strength(tier2, "RESISTANCE_HEADROOM"),
                "effective_risk_range": eff_risk_range,
                "weak_count": len(_sequence(tier2.get("weak_soft_gates"))),
                "flags": ", ".join(str(flag) for flag in _sequence(tier2.get("flags"))),
            }
        )
    strength_rank = {"STRONG": 0, "MODERATE": 1, "WEAK": 2}
    rows.sort(
        key=lambda row: (
            0 if row.get("tier") == "RESEARCH_QUALIFIED" else 1,
            int(cast(int, row.get("weak_count") or 0)),
            strength_rank.get(str(row.get("rs") or ""), 3),
            strength_rank.get(str(row.get("headroom") or ""), 3),
            strength_rank.get(str(row.get("volume") or ""), 3),
            str(row.get("symbol") or ""),
        )
    )
    return rows


def _paper_tracking_summary(directory: Path, session: str) -> Json | None:
    payload = _load(directory / f"paper-tracking-{session}.json")
    if payload is None:
        return None
    if "unique_events_count" in payload or "total_tracked_trades" in payload:
        return {
            "schema": _text(payload.get("schema")),
            "source": "unique_events",
            "total_trades": payload.get("unique_events_count")
            or payload.get("total_tracked_trades"),
            "closed_trades": payload.get("unique_resolved_count"),
            "open_trades": payload.get("unique_active_count")
            or payload.get("active_trades_count"),
            "win_rate_percent": payload.get("unique_win_rate_percent")
            or payload.get("win_rate_percent"),
            "avg_net_return_multiple_r": payload.get("unique_net_average_r_return")
            or payload.get("average_r_return"),
            "profit_factor": payload.get("unique_profit_factor"),
            "by_source": _mapping(payload.get("by_source")),
        }
    metrics = _mapping(payload.get("performance_metrics"))
    unique = _mapping(metrics.get("unique_events"))
    source = unique if unique else metrics
    if not source:
        return None
    return {
        "schema": _text(payload.get("schema")),
        "source": "unique_events" if unique else "aggregate",
        "total_trades": source.get("total_trades"),
        "closed_trades": source.get("closed_trades"),
        "open_trades": source.get("open_trades"),
        "win_rate_percent": source.get("win_rate_percent"),
        "avg_net_return_multiple_r": source.get("avg_net_return_multiple_r")
        or source.get("avg_return_multiple_r"),
        "profit_factor": source.get("profit_factor"),
        "by_source": _mapping(metrics.get("by_source")),
    }


def _candidate_rows(analysis: Json | None, scan: Json) -> list[Json]:
    policies = {
        _text(_mapping(member).get("symbol")): _mapping(_mapping(member).get("policy"))
        for member in _rows((analysis or {}).get("members"))
    }
    rows: list[Json] = []
    for candidate in _rows(scan.get("candidates")):
        symbol = _text(candidate.get("symbol")) or "?"
        summary = _mapping(candidate.get("candidate_summary"))
        policy = policies.get(symbol, {})
        gates = _rows(policy.get("gates"))
        rows.append(
            {
                "symbol": symbol,
                "tier": _text(candidate.get("universe_tier")),
                "industry": _text(summary.get("industry")),
                "safety_status": _text(
                    _mapping(candidate.get("safety_eligibility")).get("status")
                ),
                "setup_direction": _text(summary.get("setup_direction")),
                "event": _text(summary.get("setup_event")),
                "event_session": _text(summary.get("event_session")),
                "age": summary.get("age_completed_sessions"),
                "price": _text(summary.get("current_price_inr")),
                "broken_high": _text(summary.get("broken_high_level_inr")),
                "stop": _text(summary.get("supporting_stop_reference_inr")),
                "risk": _text(summary.get("risk_per_share_inr")),
                "breakout_percent": _text(
                    _mapping(summary.get("breakout_distance")).get("percent")
                ),
                "breakout_state": _text(
                    _mapping(summary.get("breakout_distance")).get("state")
                ),
                "breakout_stop_span": _text(
                    _mapping(summary.get("breakout_distance")).get("stop_span_inr")
                ),
                "breakout_volume": _mapping(summary.get("volume_analysis")).get(
                    "breakout_volume"
                ),
                "rvol": _text(_mapping(summary.get("volume_analysis")).get("rvol")),
                "twenty_day_avg_volume": _mapping(summary.get("volume_analysis")).get(
                    "twenty_day_avg_volume"
                ),
                "volume_expansion": _mapping(summary.get("volume_analysis")).get(
                    "volume_expansion"
                ),
                "candle_body_percent": _text(
                    _mapping(summary.get("price_action_quality")).get("body_percent")
                ),
                "candle_direction": _text(
                    _mapping(summary.get("price_action_quality")).get(
                        "candle_direction"
                    )
                ),
                "candle_quality": _text(
                    _mapping(summary.get("price_action_quality")).get("quality")
                ),
                "return_20d": _text(
                    _mapping(summary.get("relative_strength")).get("return_20d")
                ),
                "excess_return": _text(
                    _mapping(summary.get("relative_strength")).get("excess_return")
                ),
                "relative_strength": _text(
                    _mapping(summary.get("relative_strength")).get("relative_strength")
                ),
                "industry_candidate_count": _mapping(
                    summary.get("sector_participation")
                ).get("industry_candidate_count"),
                "industry_total_stocks": _mapping(
                    summary.get("sector_participation")
                ).get("industry_total_stocks"),
                "sector_participation_rate": _text(
                    _mapping(summary.get("sector_participation")).get(
                        "sector_participation_rate"
                    )
                ),
                "peer_candidates": _sequence(
                    _mapping(summary.get("sector_participation")).get("peer_candidates")
                ),
                "outcome": _text(policy.get("outcome")),
                "policy_outcome": _text(policy.get("outcome")),
                "gate_status": {
                    _text(gate.get("id")) or "?": _text(gate.get("status"))
                    or "UNAVAILABLE"
                    for gate in gates
                    if _text(gate.get("id")) is not None
                },
                "failed": [
                    _text(gate.get("id"))
                    for gate in gates
                    if gate.get("status") == "FAIL"
                ],
                "pending": [
                    _text(gate.get("id"))
                    for gate in gates
                    if gate.get("status") == "PENDING"
                ],
            }
        )
    return rows


def _dec(value: object) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return parsed if parsed.is_finite() else None


def _norm_heat_symbol(symbol: str) -> str:
    text = symbol.strip().upper()
    return text[:-3] if text.endswith("-EQ") else text


def _median_turnover_20(bars: object, as_of: date | None) -> Decimal | None:
    if not isinstance(bars, dict):
        return None
    values: list[Decimal] = []
    for day in sorted(bars):
        if as_of is not None and isinstance(day, date) and day > as_of:
            continue
        bar = bars[day]
        if not isinstance(bar, dict):
            continue
        close = _dec(bar.get("close"))
        volume = _dec(bar.get("volume"))
        if close is not None and volume is not None and volume > 0:
            values.append(close * volume)
    if len(values) < 20:
        return None
    values = sorted(values[-20:])
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    return (values[middle - 1] + values[middle]) / Decimal("2")


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 20 or len(xs) != len(ys):
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    den_x = sum((x - mean_x) ** 2 for x in xs)
    den_y = sum((y - mean_y) ** 2 for y in ys)
    if den_x <= 0 or den_y <= 0:
        return None
    return num / (den_x * den_y) ** 0.5


def _max_corr_vs_held(
    symbol: str,
    held: list[str],
    bars_by_symbol: dict[str, object],
    as_of: date | None,
) -> float | None:
    def closes(sym: str) -> dict[object, float]:
        raw = bars_by_symbol.get(sym)
        if not isinstance(raw, dict):
            return {}
        out: dict[object, float] = {}
        for day, bar in raw.items():
            if as_of is not None and isinstance(day, date) and day > as_of:
                continue
            close = _dec(_mapping(bar).get("close"))
            if close is not None and close > 0:
                out[day] = float(close)
        return out

    target = closes(symbol)
    best: float | None = None
    for held_symbol in held:
        if _norm_heat_symbol(held_symbol) == _norm_heat_symbol(symbol):
            continue
        other = closes(held_symbol)
        common = sorted(set(target) & set(other))[-61:]
        if len(common) < 21:
            continue
        xs = [
            target[common[i]] / target[common[i - 1]] - 1 for i in range(1, len(common))
        ]
        ys = [
            other[common[i]] / other[common[i - 1]] - 1 for i in range(1, len(common))
        ]
        corr = _pearson(xs, ys)
        if corr is not None and (best is None or corr > best):
            best = corr
    return round(best, 4) if best is not None else None


def _money2(value: Decimal | None) -> float | None:
    return float(value.quantize(Decimal("0.01"))) if value is not None else None


def _parity_eval_stop(
    bars: object, entry: Decimal, range20: Decimal | None, as_of: date | None
) -> Decimal | None:
    """Walkforward-parity stop: max(min low of last 10 sessions, entry-2.5*range20)."""
    if range20 is None or as_of is None or not isinstance(bars, dict):
        return None
    sessions = [
        day for day in sorted(bars) if not isinstance(day, date) or day <= as_of
    ]
    if any(not isinstance(day, date) for day in sessions):
        return None
    if len(sessions) < 10:
        return None
    lows: list[Decimal] = []
    for day in sessions[-10:]:
        bar = bars[day]
        low = _dec(_mapping(bar).get("low")) if isinstance(bar, dict) else None
        if low is None:
            return None
        lows.append(low)
    return max(min(lows), entry - Decimal("2.5") * range20)


_PROVIDER_IDS = ("bharatstock", "nse-bhavcopy", "upstox")


def _resolve_provider(
    storage_root: Path, scan: Json, explicit: str | None = None
) -> str:
    if explicit is not None:
        if explicit not in _PROVIDER_IDS:
            raise ValueError(f"unsupported provider: {explicit}")
        return explicit
    from_scan = _text(scan.get("price_provider"))
    if from_scan is not None:
        if from_scan not in _PROVIDER_IDS:
            raise ValueError(f"unsupported provider: {from_scan}")
        return from_scan
    adjusted = storage_root / "adjusted_daily"
    if (adjusted / "provider=bharatstock").exists():
        return "bharatstock"
    if (adjusted / "provider=nse-bhavcopy").exists():
        return "nse-bhavcopy"
    if (adjusted / "provider=upstox").exists():
        return "upstox"
    return "bharatstock"


def _apply_admission_gates(
    sizing: Json,
    *,
    industry: str | None,
    sector_counts: Json,
    corr: float | None,
    max_sector: int = 2,
    max_corr: float = 0.85,
) -> None:
    if industry is None:
        sector_headroom_ok: bool | None = None
    else:
        sector_count = sector_counts.get(industry, 0)
        sector_headroom_ok = (
            sector_count < max_sector if type(sector_count) is int else None
        )
    labels = list(cast(list[object], sizing.get("labels") or []))
    if corr is None:
        labels.append("CORRELATION_UNAVAILABLE")
    blocked = False
    if sector_headroom_ok is False:
        labels.append("SECTOR_CAP_REACHED")
        blocked = True
    if corr is not None and corr >= max_corr:
        labels.append("CORRELATION_CAP_REACHED")
        blocked = True
    sizing["sector_headroom_ok"] = sector_headroom_ok
    sizing["max_corr_vs_held"] = corr
    sizing["labels"] = labels
    if blocked:
        sizing["admission_status"] = "BLOCKED"
        sizing["shares"] = 0
        sizing["deployed_inr"] = 0.0
        sizing["risk_inr"] = 0.0
        sizing["risk_pct"] = 0.0
    else:
        sizing["admission_status"] = "ADMITTED"


def _load_sizing_bars(
    storage_root: Path,
    symbols: set[str],
    provider_name: str,
) -> dict[str, object]:
    if not symbols:
        return {}
    if provider_name not in _PROVIDER_IDS:
        raise ValueError(f"unsupported provider: {provider_name}")
    try:
        return _load_historical_bars_by_symbol(
            storage_root, symbols, provider=provider_name
        )
    except OSError:
        return {}


def _size_leadership_watchlist(
    leadership_watchlist: list[Json],
    *,
    bars_by_symbol: dict[str, object],
    held: list[str],
    sector_counts: Json,
    risk_budget: Decimal,
    remaining_cash: Decimal | None,
    basis: Decimal,
    session_date: date | None,
) -> list[Json]:
    sized: list[Json] = []
    for item in leadership_watchlist:
        symbol = _text(item.get("symbol")) or ""
        entry = _dec(item.get("current_price_inr"))
        stop = _dec(item.get("range_bounded_stop_inr")) or _dec(
            item.get("atr_bounded_stop_inr")
        )
        if (
            not symbol
            or entry is None
            or entry <= 0
            or stop is None
            or stop <= 0
            or stop >= entry
        ):
            continue
        if (entry - stop) / entry > Decimal("0.15"):
            sized.append(
                {
                    "rank": item.get("rank"),
                    "symbol": symbol,
                    "setup_tier": item.get("setup_tier"),
                    "regime_actionability": item.get("regime_actionability"),
                    "status": "BLOCKED_RISK_DISTANCE",
                    "admission_status": "BLOCKED",
                    "entry_inr": _money2(entry),
                    "stop_inr": _money2(stop),
                    "shares": 0,
                    "deployed_inr": 0.0,
                    "risk_inr": 0.0,
                    "risk_pct": None,
                    "cap_binding": "NONE",
                    "labels": ["STOP_RISK_EXCEEDS_15PCT"],
                    "sector_headroom_ok": None,
                    "max_corr_vs_held": None,
                }
            )
            continue
        sizing = compute_candidate_sizing(
            entry_inr=entry,
            stop_inr=stop,
            risk_budget_inr=risk_budget,
            remaining_cash_inr=remaining_cash,
            adv20_turnover_inr=_median_turnover_20(
                bars_by_symbol.get(symbol), session_date
            ),
            risk_basis_inr=basis,
        )
        corr = _max_corr_vs_held(symbol, held, bars_by_symbol, session_date)
        _apply_admission_gates(
            sizing,
            industry=_text(item.get("industry")),
            sector_counts=sector_counts,
            corr=corr,
        )
        sized.append(
            {
                "rank": item.get("rank"),
                "symbol": symbol,
                "setup_tier": item.get("setup_tier"),
                "regime_actionability": item.get("regime_actionability"),
                "entry_inr": _money2(entry),
                "stop_inr": _money2(stop),
                **sizing,
            }
        )
    return sized


def _attach_sizing(
    rows: list[Json],
    members_by_symbol: dict[str, Json],
    heat: Json,
    storage_root: Path,
    scan: Json,
    session_date: date | None,
    risk_pct: float,
    stop_basis: str,
    *,
    provider: str | None = None,
    leadership_watchlist: list[Json] | None = None,
) -> list[Json]:
    summary = _mapping(heat.get("summary"))
    basis = _dec(summary.get("account_equity_inr")) or _dec(
        summary.get("holdings_value_inr")
    )
    if basis is None or basis <= 0:
        return []
    risk_budget = basis * Decimal(str(risk_pct)) / Decimal("100")
    remaining_cash = _dec(summary.get("remaining_deployable_cash_inr"))
    held = [
        _norm_heat_symbol(str(r.get("symbol")))
        for r in _rows(heat.get("holdings"))
        if _text(r.get("symbol"))
    ]
    actionable = [r for r in rows if r.get("outcome") in ("WATCH", "QUALIFIED")]
    lead_rows = leadership_watchlist or []
    symbols_needed = (
        {str(r.get("symbol")) for r in actionable if _text(r.get("symbol"))}
        | {str(r.get("symbol")) for r in lead_rows if _text(r.get("symbol"))}
        | (set(held) if (actionable or lead_rows) else set())
    )
    provider_name = _resolve_provider(storage_root, scan, provider)
    bars_by_symbol = _load_sizing_bars(storage_root, symbols_needed, provider_name)
    sector_counts = _mapping(heat.get("sector_counts"))
    for row in actionable:
        entry = _dec(row.get("price"))
        symbol = str(row.get("symbol") or "")
        if entry is None or entry <= 0:
            row["sizing"] = {
                "status": "ENTRY_UNAVAILABLE",
                "admission_status": "BLOCKED",
                "shares": 0,
                "labels": ["ENTRY_UNAVAILABLE"],
            }
            continue
        member = members_by_symbol.get(symbol, {})
        range20 = _dec(member.get("range20"))
        if range20 is None:
            range20 = _dec(member.get("atr20"))
        eval_stop = _parity_eval_stop(
            bars_by_symbol.get(symbol), entry, range20, session_date
        )
        v3_stop = _dec(row.get("stop"))
        stop = v3_stop if stop_basis == "v3_causal_stop_inr" else eval_stop
        if stop is None:
            row["sizing"] = {
                "status": "STOP_UNAVAILABLE",
                "admission_status": "BLOCKED",
                "shares": 0,
                "labels": ["STOP_UNAVAILABLE"],
                "stop_basis": stop_basis,
                "stop_inr": None,
                "eval_stop_inr": _money2(eval_stop),
                "v3_causal_stop_inr": _money2(v3_stop),
            }
            continue
        if (
            stop_basis == "eval_stop_inr"
            and eval_stop is not None
            and entry > 0
            and (entry - eval_stop) / entry > Decimal("0.15")
        ):
            row["sizing"] = {
                "status": "BLOCKED_RISK_DISTANCE",
                "admission_status": "BLOCKED",
                "shares": 0,
                "deployed_inr": 0.0,
                "risk_inr": 0.0,
                "risk_pct": None,
                "cap_binding": "NONE",
                "labels": ["STOP_RISK_EXCEEDS_15PCT"],
                "stop_basis": stop_basis,
                "stop_inr": _money2(eval_stop),
                "eval_stop_inr": _money2(eval_stop),
                "v3_causal_stop_inr": _money2(v3_stop),
                "sector_headroom_ok": None,
                "max_corr_vs_held": None,
            }
            continue
        sizing = compute_candidate_sizing(
            entry_inr=entry,
            stop_inr=stop,
            risk_budget_inr=risk_budget,
            remaining_cash_inr=remaining_cash,
            adv20_turnover_inr=_median_turnover_20(
                bars_by_symbol.get(symbol), session_date
            ),
            risk_basis_inr=basis,
        )
        sizing["stop_basis"] = stop_basis
        sizing["eval_stop_inr"] = _money2(eval_stop)
        sizing["v3_causal_stop_inr"] = _money2(v3_stop)
        corr = _max_corr_vs_held(symbol, held, bars_by_symbol, session_date)
        _apply_admission_gates(
            sizing,
            industry=_text(row.get("industry")),
            sector_counts=sector_counts,
            corr=corr,
        )
        row["sizing"] = sizing
    return _size_leadership_watchlist(
        lead_rows,
        bars_by_symbol=bars_by_symbol,
        held=held,
        sector_counts=sector_counts,
        risk_budget=risk_budget,
        remaining_cash=remaining_cash,
        basis=basis,
        session_date=session_date,
    )


def _heat_context(
    heat: Json,
    rows: list[Json],
    members_by_symbol: dict[str, Json],
    storage_root: Path,
    scan: Json,
    session_date: date | None,
    risk_pct: float,
    stop_basis: str,
    *,
    provider: str | None = None,
    leadership_watchlist: list[Json] | None = None,
) -> tuple[Json, list[Json] | None]:
    if heat.get("schema") != "portfolio-heat@v1":
        return (
            {
                "status": "UNAVAILABLE",
                "warning": _text(heat.get("warning")) or "HEAT_ARTIFACT_INVALID",
            },
            None,
        )
    lead_sizing = _attach_sizing(
        rows,
        members_by_symbol,
        heat,
        storage_root,
        scan,
        session_date,
        risk_pct,
        stop_basis,
        provider=provider,
        leadership_watchlist=leadership_watchlist,
    )
    retrieved = _text(heat.get("retrieved_at"))
    age_seconds: int | None = None
    if retrieved:
        try:
            moment = datetime.fromisoformat(retrieved.replace("Z", "+00:00"))
            if moment.tzinfo is not None:
                age_seconds = max(0, int((datetime.now(UTC) - moment).total_seconds()))
        except ValueError:
            age_seconds = None
    unprotected = [
        str(r.get("symbol"))
        for r in _rows(heat.get("holdings"))
        if r.get("coverage_status") not in (None, "PROTECTED")
    ]
    return (
        {
            "status": "OK",
            "retrieved_at": retrieved,
            "age_seconds": age_seconds,
            "summary": _mapping(heat.get("summary")),
            "unprotected_symbols": unprotected,
        },
        lead_sizing,
    )


def _historical_watch_qualified(
    directory: Path, retained: Sequence[str]
) -> tuple[int, int]:
    total = 0
    analysed = 0
    for day in retained:
        past = _load(directory / f"analysis-{day}.json")
        if past is None:
            continue
        analysed += 1
        past_outcomes = _mapping(_mapping(past.get("policy")).get("outcome_counts"))
        total += _count(past_outcomes.get("WATCH")) + _count(
            past_outcomes.get("QUALIFIED")
        )
    return total, analysed


def _live_funnel(
    directory: Path,
    session: str,
    scan: Json,
    analysis: Json | None,
    *,
    threshold: int,
) -> Json:
    """Offline signal-funnel counters from retained artifacts only (Plan 92)."""
    has_analysis = analysis is not None
    outcomes = _mapping(_mapping(analysis).get("policy")).get("outcome_counts")
    outcomes_map = outcomes if isinstance(outcomes, dict) else {}

    def _oc(key: str) -> int | None:
        if not has_analysis:
            return None
        value = outcomes_map.get(key)
        return value if isinstance(value, int) else 0

    per_gate: dict[str, int | None] = dict.fromkeys(
        _POLICY_GATE_IDS, 0 if has_analysis else None
    )
    if has_analysis:
        for member in _rows(_mapping(analysis).get("members")):
            for gate in _rows(_mapping(member.get("policy")).get("gates")):
                raw_gate_id = _text(gate.get("id"))
                gate_id = (
                    _CANONICAL_GATE_ALIASES.get(raw_gate_id, raw_gate_id)
                    if raw_gate_id is not None
                    else None
                )
                if gate_id in per_gate and gate.get("status") == "PASS":
                    current = per_gate[gate_id]
                    per_gate[gate_id] = (current or 0) + 1
    tier_counts = _mapping(_mapping(analysis).get("research_tier")).get("tier_counts")
    tier_map = (
        cast(dict[str, object], tier_counts) if isinstance(tier_counts, dict) else {}
    )
    retained: list[str] = []
    historical_watch_qualified = 0
    analysed_sessions = 0
    for path in sorted(directory.glob("scan-*.json")):
        day = path.stem.removeprefix("scan-")
        if _DAY.fullmatch(day) and _valid_day(day) and day <= session:
            retained.append(day)
    historical_watch_qualified, analysed_sessions = _historical_watch_qualified(
        directory, retained
    )
    annualized = (
        round(historical_watch_qualified / (analysed_sessions / 252.0), 2)
        if analysed_sessions > 0
        else None
    )
    breadth_v2 = _mapping(_mapping(scan.get("market_regime")).get("breadth_v2"))
    regime_raw = (
        _text(breadth_v2.get("regime_v2"))
        or _text(_mapping(scan.get("market_regime")).get("regime"))
        or ""
    )
    return {
        "evaluated_members": _count(scan.get("total_stocks_scanned")),
        "safety_eligible": _count(scan.get("eligible_count")),
        "structure_breakout": _count(scan.get("candidate_count")),
        "per_gate_pass_counts": per_gate,
        "watch": _oc("WATCH"),
        "qualified": _oc("QUALIFIED"),
        "research_qualified": (
            _count(tier_map.get("RESEARCH_QUALIFIED")) if has_analysis else None
        ),
        "research_watch": (
            _count(tier_map.get("RESEARCH_WATCH")) if has_analysis else None
        ),
        "retained_sessions": len(retained),
        "annualized_watch_plus_qualified": annualized,
        "over_filtered_low_n": annualized is not None and annualized < threshold,
        "regime_evaluator_label": normalize_regime_label(regime_raw),
    }


def _load_staged_paper_scoreboard(storage_root: Path, session: str) -> Json | None:
    raw = _load(storage_root / "staged-paper-v1" / "scoreboard.json")
    if not isinstance(raw, dict):
        return None
    if str(raw.get("session") or "") != session:
        stale = dict(raw)
        stale["_stale_session"] = str(raw.get("session") or "unknown")
        return stale
    return raw


def build_report(
    storage_root: Path,
    day: str | None,
    artifacts_dir: Path | None = None,
    portfolio_heat: Json | None = None,
    risk_pct: float = 1.0,
    sizing_stop_basis: str = "eval_stop_inr",
    min_trades_per_year_warn: int = 12,
    provider: str | None = None,
) -> Json | None:
    if provider is not None and provider not in _PROVIDER_IDS:
        raise ValueError(f"unsupported provider: {provider}")
    directory = artifacts_dir or storage_root / "daily-scan"
    session = day or _latest_session(directory)
    if session is None:
        return None
    page = _load(directory / f"scan-{session}.json")
    scan = _scan(directory, session)
    if scan is None or page is None:
        return None
    analysis_raw = _load(directory / f"analysis-{session}.json")
    handle = _text(page.get("decision_evidence_handle"))
    scan_identity = _text(scan.get("result_identity_sha256"))
    analysis_identity = _text((analysis_raw or {}).get("scan_result_identity_sha256"))
    # An overwritten scan must not inherit a previous analysis of the same date,
    # and an unbound analysis cannot be shown to belong to this scan at all.
    analysis = (
        analysis_raw if scan_identity and analysis_identity == scan_identity else None
    )
    completed = _completed_session(storage_root, scan, handle)
    breadth = _load(directory / f"breadth-{session}.json")
    freshness = _load(directory / f"benchmark-freshness-{session}.json")
    regime = _mapping(scan.get("market_regime"))
    breadth_v2 = _mapping(regime.get("breadth_v2"))
    leadership_watchlist = _rows(breadth_v2.get("leadership_watchlist"))
    rows = _candidate_rows(analysis, scan)
    heat_context: Json | None = None
    lead_sizing: list[Json] | None = None
    if portfolio_heat is not None:
        members_by_symbol = {
            str(m.get("symbol")): _mapping(m)
            for m in _rows((analysis or {}).get("members"))
            if _text(m.get("symbol"))
        }
        try:
            session_date = date.fromisoformat(completed or session)
        except ValueError:
            session_date = None
        heat_context, lead_sizing = _heat_context(
            portfolio_heat,
            rows,
            members_by_symbol,
            storage_root,
            scan,
            session_date,
            risk_pct,
            sizing_stop_basis,
            provider=provider,
            leadership_watchlist=leadership_watchlist,
        )
    report: Json = {
        "run_label": session,
        "session": completed or "unestablished",
        "handle": handle,
        "members": _count(scan.get("total_stocks_scanned")),
        "eligible": _count(scan.get("eligible_count")),
        "ineligible": _count(scan.get("ineligible_count")),
        "unknown": _count(scan.get("unknown_count")),
        "candidates": _count(scan.get("candidate_count")),
        "regime": _text(regime.get("regime")),
        "uptrend": _text(regime.get("uptrend_percent")),
        "downtrend": _text(regime.get("downtrend_percent")),
        "breadth_v2": breadth_v2 or None,
        "leadership_watchlist": leadership_watchlist,
        **({"leadership_sizing": lead_sizing} if lead_sizing is not None else {}),
        "outcomes": _mapping((analysis or {}).get("policy")).get("outcome_counts"),
        "rows": rows,
        "funnel": _live_funnel(
            directory,
            session,
            scan,
            analysis,
            threshold=min_trades_per_year_warn,
        ),
        "research_rows": _research_rows(analysis),
        "research_rows_v2": _research_rows_v2(analysis),
        "paper_tracking": _paper_tracking_summary(directory, session),
        "observation_layer_stopped": _observation_layer_stopped(scan),
        "analysis_present": analysis is not None,
        "lifecycle_present": _load(directory / f"lifecycle-{session}.json") is not None,
        "research_present": _load(directory / f"research-{session}.json") is not None,
        "breadth": {
            "present": breadth is not None,
            "sessions": _count((breadth or {}).get("sessions_observed")),
            "trend": _text((breadth or {}).get("trend")),
            "first": _text((breadth or {}).get("uptrend_first_percent")),
            "last": _text((breadth or {}).get("uptrend_last_percent")),
            "change": _text((breadth or {}).get("uptrend_endpoint_change_pp")),
        },
        "freshness": {
            "present": freshness is not None,
            "state": _text((freshness or {}).get("state")),
            "store_last": _text((freshness or {}).get("store_last_session")),
            "expected": _text((freshness or {}).get("expected_session")),
        },
    }
    if heat_context is not None:
        report["portfolio_heat"] = heat_context
    staged_paper = _load_staged_paper_scoreboard(storage_root, session)
    if staged_paper is not None:
        report["staged_paper"] = staged_paper
    return report


def _admits_market_facts(report: Json) -> bool:
    """False when no member reached a safety outcome.

    Such a page records an upstream stop (for example a rejected credential), not
    a market observation, and must not be described as one.
    """
    return bool(
        _count(report.get("candidates"))
        or _count(report.get("eligible"))
        or _count(report.get("ineligible"))
    )


def gate_bullet(row: Json) -> str | None:
    """Render one candidate's failing and pending gates without interpreting them."""
    failed = [str(item) for item in cast(list[object], row.get("failed") or []) if item]
    pending = [
        str(item) for item in cast(list[object], row.get("pending") or []) if item
    ]
    if not failed and not pending:
        return None
    parts: list[str] = []
    if failed:
        parts.append("FAIL " + ", ".join(failed))
    if pending:
        parts.append("PENDING " + ", ".join(pending))
    return f"- `{row['symbol']}`: " + "; ".join(parts) + "."


def _gate_status_token(statuses: Json, gate_id: str) -> str:
    raw = statuses.get(gate_id)
    if raw is None and gate_id in _LEGACY_GATE_ALIASES:
        raw = statuses.get(_LEGACY_GATE_ALIASES[gate_id])
    return _GATE_DISPLAY.get(str(raw or ""), "—")


def _gate_cells(row: Json) -> str:
    statuses = _mapping(row.get("gate_status"))
    return " | ".join(
        f"`{_gate_status_token(statuses, gate_id)}`" for gate_id in _POLICY_GATE_IDS
    )


def _candidate_detail_lines(row: Json) -> list[str]:
    """Render the full candidate detail block from the retained summary."""
    details = [
        f"### {row['symbol']}",
        "",
        f"- Universe tier `{row.get('tier') or '—'}`; industry {row.get('industry') or '—'}; safety `{row.get('safety_status') or '—'}`.",
        f"- Setup {row.get('setup_direction') or '—'} `{row.get('event') or '—'}` on {row.get('event_session') or '—'}; age {row.get('age') if row.get('age') is not None else '—'} completed session(s).",
        f"- Price INR {row.get('price') or '—'}; broken high INR {row.get('broken_high') or '—'}; display stop reference INR {row.get('stop') or '—'}; display-implied risk per share INR {row.get('risk') or '—'}.",
        f"- Distance from broken high {row.get('breakout_percent') or '—'} (`{row.get('breakout_state') or '—'}`); structural span INR {row.get('breakout_stop_span') or '—'}.",
        f"- Breakout volume expansion {row.get('volume_expansion') if row.get('volume_expansion') is not None else '—'}; relative volume {row.get('rvol') or '—'}; 20-day average volume {row.get('twenty_day_avg_volume') or '—'}; breakout volume {row.get('breakout_volume') or '—'}.",
        f"- Event candle {row.get('candle_quality') or '—'} ({row.get('candle_direction') or '—'} body {row.get('candle_body_percent') or '—'} of range).",
        f"- 20-session relative strength `{row.get('relative_strength') or '—'}`: return {row.get('return_20d') or '—'}, excess {row.get('excess_return') or '—'}.",
        f"- Sector participation: {row.get('industry_candidate_count') or '—'} of {row.get('industry_total_stocks') or '—'} candidates in {row.get('industry') or '—'} ({row.get('sector_participation_rate') or '—'}); peers: {', '.join(str(peer) for peer in row.get('peer_candidates') or []) or '—'}.",
    ]
    return details


def _render_breadth_v2_lines(report: Json) -> list[str]:
    breadth_v2 = _mapping(report.get("breadth_v2"))
    if not breadth_v2:
        return []
    p20 = breadth_v2.get("pct_positive_20d") or breadth_v2.get("pct_above_sma20")
    d20 = breadth_v2.get("delta_5d_positive_20d") or breadth_v2.get(
        "delta_5d_above_sma20"
    )
    p60 = breadth_v2.get("pct_positive_60d") or breadth_v2.get("pct_above_sma50")
    p100 = breadth_v2.get("pct_positive_100d") or breadth_v2.get("pct_above_sma100")
    return [
        f"- Breadth v2: `{breadth_v2.get('regime_v2')}` "
        f"(>20D PA {p20 or '—'} "
        f"[{d20 or '—'}], "
        f">60D PA {p60 or '—'}, "
        f">100D PA {p100 or '—'}; "
        f"20D bm {breadth_v2.get('benchmark_median_return_20d') or '—'}, "
        f"60D bm {breadth_v2.get('benchmark_median_return_60d') or '—'})"
    ]


def _render_research_v2_lines(rows: list[Json]) -> list[str]:
    if not rows:
        return []
    lines = [
        "",
        "### Research tier v2 (calibrated causal context)",
        "",
        "| Symbol | Tier | Weekly | Candle | Volume | RS | Headroom | Eff Risk Rng | Flags |",
        "|---|---|---|---|---|---|---|---:|---|",
    ]
    lines.extend(
        f"| {row.get('symbol') or '—'} | `{row.get('tier')}` | "
        f"{row.get('weekly') or '—'} | {row.get('candle') or '—'} | "
        f"{row.get('volume') or '—'} | {row.get('rs') or '—'} | "
        f"{row.get('headroom') or '—'} | {row.get('effective_risk_range') or row.get('effective_risk_atr') or '—'} | "
        f"{row.get('flags') or '—'} |"
        for row in rows
    )
    return lines


def _render_leadership_lines(rows: list[Json]) -> list[str]:
    if not rows:
        return []
    lines = [
        "",
        "## Provisional leadership watchlist (20D high BO)",
        "",
        f"Showing all {len(rows)} qualifying 20D/60D leadership breakout and pullback-reclaim setup(s) (`PROVISIONAL_RESEARCH`), "
        "tight/standard non-extended bases first, then by performance; not a frozen "
        "`swing-trade-brief` decision or trading advice.",
        "",
        "| Rank | Symbol | Tier | Setup Tier | Perf Score | Price | Prior 20D High | Range Stop (2.5x) | CLV | RS20 | RS60 | Ext (Rng) | 5D Range/Rng20 | Horizons | Regime Actionability |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    lines.extend(
        f"| {row.get('rank') or idx} | {row.get('symbol') or '—'} | `{row.get('universe_tier') or '—'}` | "
        f"`{row.get('setup_tier') or '—'}` | "
        f"{row.get('performance_score') or '—'} | {row.get('current_price_inr') or '—'} | "
        f"{row.get('prior_20d_high_inr') or '—'} | {row.get('range_bounded_stop_inr') or row.get('atr_bounded_stop_inr') or '—'} | "
        f"{row.get('close_location_value') or '—'} | {row.get('excess_return_20d') or '—'} | "
        f"{row.get('excess_return_60d') or '—'} | {row.get('extension_range_units') or row.get('extension_atr') or '—'} | "
        f"{row.get('contraction_ratio_5d') or '—'} | "
        f"{', '.join(str(h) for h in row.get('breakout_horizons') or []) or '—'} | "
        f"`{row.get('regime_actionability') or '—'}` |"
        for idx, row in enumerate(rows, 1)
    )
    return lines


def _render_paper_tracking_lines(paper: Json) -> list[str]:
    if not paper:
        return []
    lines = [
        "",
        "## Paper tracking summary",
        "",
        f"- Scope `{paper.get('source')}`: total {paper.get('total_trades')}, "
        f"closed {paper.get('closed_trades')}, open {paper.get('open_trades')}, "
        f"win rate {paper.get('win_rate_percent') or '—'}, "
        f"avg net R {paper.get('avg_net_return_multiple_r') or '—'}"
        + (f", PF {paper.get('profit_factor')}" if paper.get("profit_factor") else "")
        + ".",
    ]
    by_source = _mapping(paper.get("by_source"))
    for src, raw_stats in by_source.items():
        stats = _mapping(cast(object, raw_stats))
        lines.append(
            f"- Source `{src}`: events {stats.get('unique_events_count')}, "
            f"resolved {stats.get('resolved_count')}, "
            f"win {stats.get('win_rate_percent') or '—'}, "
            f"net avg {stats.get('net_average_r_return') or '—'}."
        )
    return lines


def _render_staged_paper_lines(report: Json) -> list[str]:
    raw = report.get("staged_paper")
    if not isinstance(raw, dict):
        return []
    board = _mapping(raw)
    pass_bar = _mapping(board.get("pass_bar"))
    staged = _mapping(board.get("staged"))

    def fmt(value: object) -> str:
        return "—" if value is None else str(value)

    stale_note = (
        f" (stale: scoreboard session {board.get('_stale_session')})"
        if board.get("_stale_session")
        else ""
    )
    lines = [
        "",
        "## Staged paper test (fake money)",
        "",
        f"- Pass bar (Plan 94): `{pass_bar.get('status') or 'UNKNOWN'}`; "
        f"staged closed trades {fmt(staged.get('closed'))}; "
        f"sessions {fmt(board.get('session_count'))}.{stale_note}",
        "",
        "| Book | Trades | Closed | Win% | PF | Return% | MaxDD% |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, key in (
        ("Baseline (next-open)", "baseline"),
        ("Staged (retest)", "staged"),
        ("Dynamic scaled", "dynamic"),
    ):
        book = _mapping(board.get(key))
        lines.append(
            f"| {label} | {fmt(book.get('trades'))} | {fmt(book.get('closed'))} "
            f"| {fmt(book.get('win_pct'))} | {fmt(book.get('profit_factor'))} "
            f"| {fmt(book.get('return_pct'))} | {fmt(book.get('max_drawdown_pct'))} |"
        )
    lines.extend(
        [
            "",
            "- Paper research only: no orders were placed. All books use retained "
            "bars with identical exit rules; live promotion requires the frozen pass bar.",
        ]
    )
    return lines


def _render_portfolio_heat_lines(report: Json) -> list[str]:
    raw = report.get("portfolio_heat")
    if not isinstance(raw, dict):
        return []
    heat = _mapping(raw)
    if heat.get("status") != "OK":
        return [
            "",
            "## Portfolio heat (pre-captured)",
            "",
            f"- Heat artifact unavailable: `{heat.get('warning') or 'unknown'}`. Sizing omitted.",
        ]
    summary = _mapping(heat.get("summary"))
    unprotected = [
        str(item) for item in cast(list[object], heat.get("unprotected_symbols") or [])
    ]
    age_value = heat.get("age_seconds")
    age_text = f"{age_value}s" if isinstance(age_value, int) else "unknown"
    lines = [
        "",
        "## Portfolio heat (pre-captured)",
        "",
        f"- Retrieved {heat.get('retrieved_at') or '—'} (age {age_text}); "
        f"protected heat INR {summary.get('protected_heat_inr')} ({summary.get('protected_heat_pct')}% of {summary.get('equity_basis')}); "
        f"unprotected notional INR {summary.get('unprotected_notional_inr')}; cash {summary.get('cash_state') or '—'}.",
        f"- Unprotected/partial/unknown symbols: {', '.join(unprotected) or 'none'}.",
        "- Sizing below (when present) is cash-delivery decision support from this "
        "read-only heat artifact and retained bars; it is not a recommendation or an order.",
    ]
    sized = [
        row for row in _rows(report.get("rows")) if isinstance(row.get("sizing"), dict)
    ]
    if sized:
        lines.extend(
            [
                "",
                "| Symbol | Shares | Deployed INR | Risk INR | Cap | Stop INR | Stop basis | Sector ok | Max corr vs held | Labels |",
                "|---|---:|---:|---:|---|---:|---|---|---:|---|",
            ]
        )
        for row in sized:
            sizing = _mapping(row.get("sizing"))
            labels = ", ".join(
                str(v) for v in cast(list[object], sizing.get("labels") or [])
            )
            lines.append(
                f"| {row.get('symbol')} | {sizing.get('shares')} | {sizing.get('deployed_inr')} | "
                f"{sizing.get('risk_inr')} | {sizing.get('cap_binding')} | {sizing.get('stop_inr')} | {sizing.get('stop_basis') or '—'} | "
                f"{sizing.get('sector_headroom_ok')} | {sizing.get('max_corr_vs_held')} | {labels} |"
            )
    lead_sized = _rows(report.get("leadership_sizing"))
    if lead_sized:
        lines.extend(
            [
                "",
                "### Leadership sizing (pre-captured heat)",
                "",
                "| Rank | Symbol | Admission | Shares | Deployed INR | Risk INR | Cap | Stop INR | Max corr vs held | Labels |",
                "|---:|---|---|---:|---:|---:|---|---:|---:|---|",
            ]
        )
        for item in lead_sized:
            labels = ", ".join(
                str(v) for v in cast(list[object], item.get("labels") or [])
            )
            lines.append(
                f"| {item.get('rank') or '—'} | {item.get('symbol')} | {item.get('admission_status') or '—'} | "
                f"{item.get('shares')} | {item.get('deployed_inr')} | {item.get('risk_inr')} | "
                f"{item.get('cap_binding')} | {item.get('stop_inr')} | {item.get('max_corr_vs_held')} | {labels} |"
            )
    return lines


def _render_funnel_lines(report: Json) -> list[str]:
    funnel = _mapping(report.get("funnel"))
    if not funnel:
        return []
    gates = _mapping(funnel.get("per_gate_pass_counts"))
    gate_text = ", ".join(
        f"{gate_id} {gates.get(gate_id) if gates.get(gate_id) is not None else '—'}"
        for gate_id in _POLICY_GATE_IDS
    )
    lines = [
        "",
        "## Signal funnel",
        "",
        f"- Evaluated {funnel.get('evaluated_members')} -> safety-eligible {funnel.get('safety_eligible')} "
        f"-> structure breakout {funnel.get('structure_breakout')} -> watch {funnel.get('watch')} "
        f"-> qualified {funnel.get('qualified')} (research-qualified {funnel.get('research_qualified')}, "
        f"research-watch {funnel.get('research_watch')}).",
        f"- Per-gate passes (this session): {gate_text}.",
        f"- Retained sessions {funnel.get('retained_sessions')}; annualized "
        f"watch+qualified {funnel.get('annualized_watch_plus_qualified')}; "
        f"regime (evaluator label) `{funnel.get('regime_evaluator_label')}`.",
    ]
    if funnel.get("watch") is None:
        lines.append(
            "- Analysis artifact unavailable for this session; watch/qualified/gate "
            "counts are unavailable (not zero)."
        )
    if funnel.get("over_filtered_low_n"):
        lines.append(
            "- **OVER_FILTERED_LOW_N**: annualized watch+qualified is below threshold "
            "— the strict label may be starving (see Plan 92)."
        )
    return lines


def render(report: Json) -> str:  # noqa: C901 - typed optional report sections
    breadth = _mapping(report.get("breadth"))
    freshness = _mapping(report.get("freshness"))
    outcomes = _mapping(report.get("outcomes"))
    lines = [
        f"# Research pass — run label {report['run_label']}",
        "",
        f"- Completed session: **{report['session']}**",
        f"- Evidence handle: `{report.get('handle') or 'not retained'}`",
        f"- Members evaluated once: **{report['members']}** "
        f"(eligible {report['eligible']}, ineligible {report['ineligible']}, "
        f"unknown {report['unknown']})",
        f"- {'Scan diagnostics' if report.get('strategy') else 'Candidates'}: **{report['candidates']}**"
        + (
            " — "
            + ", ".join(f"{key} {value}" for key, value in sorted(outcomes.items()))
            if outcomes
            else ""
        ),
        f"- Regime: `{report.get('regime')}` "
        f"(uptrend {report.get('uptrend')}, downtrend {report.get('downtrend')})",
        *_render_breadth_v2_lines(report),
    ]
    strategy = _mapping(report.get("strategy"))
    if strategy:
        lines.extend(
            [
                "",
                "## Shared strategy research",
                f"- Profile `{strategy.get('profile')}` · completed close · next open pending",
                "- Ranked signals · "
                + (", ".join(map(str, _sequence(strategy.get("signals")))) or "none"),
                "- Safety-eligible research watch · "
                + (
                    ", ".join(map(str, _sequence(strategy.get("research_watch"))))
                    or "none"
                ),
                "- Portfolio shortlist · "
                + (
                    ", ".join(map(str, _sequence(strategy.get("shortlist"))))
                    or (
                        "none selected"
                        if strategy.get("portfolio") == "HOLDINGS_ONLY"
                        else "holdings unavailable"
                    )
                ),
                "- Research only. Account sizing, fills and current safety still require verification.",
                f"- Decision digest `{strategy.get('digest')}`",
                "- The separate scan and eight-gate results below are diagnostics.",
                "",
            ]
            if strategy.get("digest")
            else [
                "",
                "## Shared strategy research unavailable",
                "No strategy decision. Scan diagnostics only.",
                "",
            ]
        )
    if freshness.get("present"):
        if freshness.get("state") == "FRESH":
            lines.append("- Benchmark median and relative strength: measured")
        else:
            lines.append(
                "- Benchmark median and relative strength: **UNAVAILABLE** "
                f"(store ends {freshness.get('store_last')}, "
                f"scored session {freshness.get('expected')})"
            )
    else:
        lines.append("- Benchmark freshness: advisory missing for this pass")

    rows = _rows(report.get("rows"))
    coverage = _mapping(strategy.get("ranking_coverage")) if strategy else {}
    if coverage:
        lines.append(
            f"- V3 warm-up coverage {coverage.get('aligned_120_session_bars')} of "
            f"{coverage.get('supported_eq')} supported EQ members. "
            f"Terminal-session bars {coverage.get('terminal_session_bars')}."
        )
    lines.extend(["", "## Scan diagnostics" if strategy else "## Candidates", ""])
    if rows:
        lines.extend(
            [
                "| Symbol | Tier | Event | Age | Price | Stop | Risk/share | Outcome |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        lines.extend(
            f"| {row['symbol']} | {row.get('tier') or '—'} | "
            f"{row.get('event') or '—'} | {row.get('age') if row.get('age') is not None else '—'} | "
            f"{row.get('price') or '—'} | {row.get('stop') or '—'} | "
            f"{row.get('risk') or '—'} | `{row.get('outcome') or 'NOT_ANALYSED'}` |"
            for row in rows
        )
        lines.append("")
        lines.extend(
            bullet
            for bullet in (gate_bullet(row) for row in rows)
            if bullet is not None
        )
        lines.extend(
            [
                "",
                "### Strict policy gates (facts; not advice)",
                "",
                "Displayed from `swing-analysis-policy@v1`; no gate is re-evaluated here.",
                "",
                "| Symbol | Outcome | RNG | VOL | CANDLE | RETEST | WEEKLY | DEMAND | EXT | RISK |",
                "|---|---|---|---|---|---|---|---|---|---|",
            ]
        )
        lines.extend(
            f"| {row['symbol']} | `{row.get('policy_outcome') or '—'}` | "
            f"{_gate_cells(row)} |"
            for row in rows
        )
        for row in rows:
            lines.extend(_candidate_detail_lines(row))
    elif _admits_market_facts(report):
        lines.append("No candidate passed the causal and safety screen this session.")
    else:
        lines.append(
            "**The pass stopped upstream:** no member reached a safety outcome, so "
            "this page is not a zero-candidate market result."
        )

    research_rows = _rows(report.get("research_rows"))
    if research_rows:
        lines.extend(
            [
                "",
                "## Research watchlist",
                "",
                "Provisional watch tier only; not a strict finalist or a recommendation.",
                "The strict policy gate matrix above lists PASS/FAIL/PENDING/UNAVAILABLE for every candidate, including these watchlist symbols.",
                "",
                "| Symbol | Tier | Volume | Weekly | Candle | Risk Rng | Flags |",
                "|---|---|---|---|---|---:|---|",
            ]
        )
        lines.extend(
            f"| {row.get('symbol') or '—'} | `{row.get('tier')}` | "
            f"{row.get('volume') or '—'} | {row.get('weekly') or '—'} | "
            f"{row.get('candle') or '—'} | {row.get('risk') or '—'} | "
            f"{row.get('flags') or '—'} |"
            for row in research_rows
        )
        lines.extend(
            [
                "",
                "### Artifact-observed progress",
                "",
                "Progress is copied from retained analysis; no watchlist-entry price or position is tracked, and it is not P&L or a performance claim.",
                "",
                "| Symbol | Last | Vs level | Stop | Stop Rng | Retest | Age | Res Rng |",
                "|---|---:|---:|---:|---:|---|---:|---:|",
            ]
        )
        lines.extend(
            f"| {row.get('symbol') or '—'} | {row.get('last_close') or '—'} | "
            f"{row.get('vs_level_pct') or '—'} | {row.get('stop') or '—'} | "
            f"{row.get('support_distance_range') or row.get('support_distance_atr') or '—'} | "
            f"{row.get('retest_state') or '—'} | {row.get('age_sessions') if row.get('age_sessions') is not None else '—'} | "
            f"{row.get('resistance_distance_range') or row.get('resistance_distance_atr') or '—'} |"
            for row in research_rows
        )
    lines.extend(_render_research_v2_lines(_rows(report.get("research_rows_v2"))))
    lines.extend(_render_leadership_lines(_rows(report.get("leadership_watchlist"))))
    lines.extend(_render_paper_tracking_lines(_mapping(report.get("paper_tracking"))))

    lines.extend(_render_portfolio_heat_lines(report))
    lines.extend(_render_staged_paper_lines(report))
    lines.extend(_render_funnel_lines(report))
    lines.extend(["", "## Market breadth", ""])
    if breadth.get("present"):
        change = breadth.get("change")
        lines.append(
            f"- {breadth.get('sessions')} completed sessions, trend "
            f"`{breadth.get('trend') or 'unavailable'}`; uptrend "
            f"{breadth.get('first') or 'unavailable'} -> "
            f"{breadth.get('last') or 'unavailable'} "
            f"({change if change is not None else 'unavailable'} pp)."
        )
    else:
        lines.append("- No breadth artifact for this session.")

    lines.extend(["", "## Data quality", ""])
    lines.append(
        f"- Artifacts: analysis {'present' if report.get('analysis_present') else 'missing'}, "
        f"dossiers {'present' if report.get('research_present') else 'missing'}, "
        f"lifecycle {'present' if report.get('lifecycle_present') else 'missing'}."
    )
    if report.get("observation_layer_stopped"):
        lines.append(
            "- **Every member stopped at the observation layer** "
            "(`OBSERVATION_STRUCTURE_NOT_READY`). Verify provider credentials and "
            "Doppler scope before reading this page as a market result."
        )
    lines.extend(
        [
            "",
            "## Boundary",
            "",
            "Every value above is copied from a retained artifact. This report makes no",
            "recommendation, target, ranking, or performance claim, and it does not",
            "substitute for independent historical or forward validation.",
            "",
        ]
    )
    return "\n".join(lines)


def _retain_strategy(
    report: Json, root: Path, args: argparse.Namespace, heat_payload: Json | None
) -> None:
    directory = Path(args.artifacts_dir) if args.artifacts_dir else root / "daily-scan"
    day = str(report["run_label"])
    try:
        if report["session"] != day or not _DAY.fullmatch(day):
            raise ValueError("unbound session")
        session = date.fromisoformat(day)
        analysis = _load(directory / f"analysis-{day}.json")
        if report["candidates"] and not analysis:
            raise ValueError("missing analysis")
        snapshot = strategy_report.evening(
            root,
            session,
            _scan(directory, day) or {},
            analysis,
            heat_payload,
            args.provider,
            str(report["handle"]),
        )
        strategy_report.retain(directory, session, snapshot)
        report["strategy"] = snapshot
        try:
            outcome_monitor.update(root, directory, session)
        except (OSError, ValueError, TypeError) as error:
            print(
                f"research outcome evidence unavailable ({type(error).__name__})",
                file=sys.stderr,
            )
    except (ValueError, TypeError, KeyError, OSError) as error:
        print(f"strategy unavailable ({type(error).__name__})", file=sys.stderr)
        report["strategy"] = {"status": "UNAVAILABLE"}


def main(argv: list[str] | None = None) -> int:  # noqa: C901 - CLI input validation
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", required=True)
    parser.add_argument("--date")
    parser.add_argument("--retain-strategy", action="store_true")
    parser.add_argument("--decision-digest")
    parser.add_argument("--artifacts-dir")
    parser.add_argument(
        "--output", choices=("markdown", "json", "watch"), default="markdown"
    )
    parser.add_argument("--portfolio-heat-json")
    parser.add_argument("--risk-pct", type=float, default=1.0)
    parser.add_argument(
        "--sizing-stop-basis",
        choices=("eval_stop_inr", "v3_causal_stop_inr"),
        default="eval_stop_inr",
    )
    parser.add_argument("--min-trades-per-year-warn", type=int, default=12)
    parser.add_argument("--provider", choices=_PROVIDER_IDS)
    args = parser.parse_args(argv)

    root = Path(args.storage_root)
    if not root.is_dir():
        print("pass_report_invalid: storage root unavailable", file=sys.stderr)
        return 2
    if args.date:
        try:
            if not _DAY.fullmatch(args.date):
                raise ValueError(args.date)
            date.fromisoformat(args.date)
        except ValueError:
            print("pass_report_invalid: date must be YYYY-MM-DD", file=sys.stderr)
            return 2

    if args.min_trades_per_year_warn < 1:
        print(
            "pass_report_invalid: min trades per year warn must be >= 1",
            file=sys.stderr,
        )
        return 2
    if not (0 < args.risk_pct <= 100):
        print("pass_report_invalid: risk pct must be in (0, 100]", file=sys.stderr)
        return 2
    heat_payload: Json | None = None
    if args.portfolio_heat_json:
        loaded, warning = load_heat_artifact(Path(args.portfolio_heat_json))
        heat_payload = (
            loaded
            if loaded is not None
            else {"status": "UNAVAILABLE", "warning": warning}
        )
    report = build_report(
        root,
        args.date,
        Path(args.artifacts_dir) if args.artifacts_dir else None,
        portfolio_heat=heat_payload,
        risk_pct=args.risk_pct,
        sizing_stop_basis=args.sizing_stop_basis,
        min_trades_per_year_warn=args.min_trades_per_year_warn,
        provider=args.provider,
    )
    if report is None:
        print("pass_report_unavailable: no scan page for that date", file=sys.stderr)
        return 1
    if args.retain_strategy:
        _retain_strategy(report, root, args, heat_payload)
    if args.output == "watch":
        result = _mapping(report.get("strategy"))
        if not result.get("digest"):
            return 1
        print(result["digest"])
        for item in _sequence(result["research_watch"]):
            print(item)
        return 0
    if args.decision_digest:
        directory = (
            Path(args.artifacts_dir) if args.artifacts_dir else root / "daily-scan"
        )
        day = str(report["run_label"])
        row = _load(directory / f"strategy-{day}.json") or {}
        scan = _scan(directory, day) or {}
        analysis = _load(directory / f"analysis-{day}.json") or {}
        try:
            if args.decision_digest != row.get("digest") or day != report["session"]:
                raise ValueError("stale decision")
            report["strategy"] = strategy_report.projection(
                row,
                day,
                str(scan.get("result_identity_sha256")),
                _text(analysis.get("report_identity_sha256")),
                universe=_text(scan.get("universe_type")),
            )
        except (ValueError, KeyError, TypeError):
            report["strategy"] = {"status": "UNAVAILABLE"}
    if args.output == "json":
        print(json.dumps(report, indent=1))
    else:
        print(render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
