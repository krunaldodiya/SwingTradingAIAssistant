#!/usr/bin/env python3
"""Render one research pass as a factual Markdown report.

A nightly pass already produces scan, analysis, dossiers, lifecycle, breadth and
freshness artifacts. Reading them requires an agent or a person. This command
turns them into one page that states only what the artifacts contain.

It does not interpret, rank, recommend, or predict. Every number is copied from a
retained artifact, and a missing artifact is reported as missing rather than
inferred.

Exit codes: 0 rendered, 1 no scan page for the requested date, 2 invalid input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import cast

from swing_trading_ai_assistant.market_data.research_tier import (
    evaluate_research_tier,
    evaluate_research_tier_v2,
)
from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    ScanDecisionEvidenceUnavailable,
    read_scan_decision_evidence_completed_session_v1,
)

Json = dict[str, object]

_POLICY_GATE_IDS = (
    "ATR_AVAILABLE",
    "VOLUME_EXPANSION",
    "CANDLE_BODY_QUALITY",
    "RETEST_CONFIRMED",
    "WEEKLY_TREND_UP",
    "DEMAND_ZONE_VALID",
    "EXTENSION_WITHIN_2_ATR",
    "RISK_POSITIVE",
)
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
                if gate.get("id") == "RISK_WITHIN_3_5_ATR"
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
                "support_distance_atr": _text(levels.get("support_distance_atr")),
                "resistance_distance_atr": _text(levels.get("resistance_distance_atr")),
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
        eff_risk_atr = _text(levels.get("effective_risk_atr")) or _text(
            levels.get("risk_atr")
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
                "effective_risk_atr": eff_risk_atr,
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


def build_report(
    storage_root: Path, day: str | None, artifacts_dir: Path | None = None
) -> Json | None:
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
    return {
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
        "outcomes": _mapping((analysis or {}).get("policy")).get("outcome_counts"),
        "rows": _candidate_rows(analysis, scan),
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


def _gate_cells(row: Json) -> str:
    statuses = _mapping(row.get("gate_status"))
    return " | ".join(
        f"`{_GATE_DISPLAY.get(str(statuses.get(gate_id) or ''), '—')}`"
        for gate_id in _POLICY_GATE_IDS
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
    return [
        f"- Breadth v2: `{breadth_v2.get('regime_v2')}` "
        f"(>20D SMA {breadth_v2.get('pct_above_sma20') or '—'} "
        f"[{breadth_v2.get('delta_5d_above_sma20') or '—'}], "
        f">50D SMA {breadth_v2.get('pct_above_sma50') or '—'}, "
        f">100D SMA {breadth_v2.get('pct_above_sma100') or '—'}; "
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
        "| Symbol | Tier | Weekly | Candle | Volume | RS | Headroom | Eff Risk ATR | Flags |",
        "|---|---|---|---|---|---|---|---:|---|",
    ]
    lines.extend(
        f"| {row.get('symbol') or '—'} | `{row.get('tier')}` | "
        f"{row.get('weekly') or '—'} | {row.get('candle') or '—'} | "
        f"{row.get('volume') or '—'} | {row.get('rs') or '—'} | "
        f"{row.get('headroom') or '—'} | {row.get('effective_risk_atr') or '—'} | "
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
        f"Showing all {len(rows)} qualifying 20D leadership breakout(s) (`PROVISIONAL_RESEARCH`), "
        "tight/standard non-extended bases first, then by performance; not a frozen "
        "`swing-trade-brief` decision or trading advice.",
        "",
        "| Rank | Symbol | Tier | Setup Tier | Perf Score | Price | Prior 20D High | ATR Stop (2.5x) | CLV | RS20 | RS60 | Ext (ATR) | 5D Range/ATR | Horizons | Regime Actionability |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    lines.extend(
        f"| {row.get('rank') or idx} | {row.get('symbol') or '—'} | `{row.get('universe_tier') or '—'}` | "
        f"`{row.get('setup_tier') or '—'}` | "
        f"{row.get('performance_score') or '—'} | {row.get('current_price_inr') or '—'} | "
        f"{row.get('prior_20d_high_inr') or '—'} | {row.get('atr_bounded_stop_inr') or '—'} | "
        f"{row.get('close_location_value') or '—'} | {row.get('excess_return_20d') or '—'} | "
        f"{row.get('excess_return_60d') or '—'} | {row.get('extension_atr') or '—'} | "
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


def render(report: Json) -> str:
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
        f"- Candidates: **{report['candidates']}**"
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
    lines.extend(["", "## Candidates", ""])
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
                "| Symbol | Outcome | ATR | VOL | CANDLE | RETEST | WEEKLY | DEMAND | EXT | RISK |",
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
                "| Symbol | Tier | Volume | Weekly | Candle | Risk ATR | Flags |",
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
                "| Symbol | Last | Vs level | Stop | Stop ATR | Retest | Age | Res ATR |",
                "|---|---:|---:|---:|---:|---|---:|---:|",
            ]
        )
        lines.extend(
            f"| {row.get('symbol') or '—'} | {row.get('last_close') or '—'} | "
            f"{row.get('vs_level_pct') or '—'} | {row.get('stop') or '—'} | "
            f"{row.get('support_distance_atr') or '—'} | "
            f"{row.get('retest_state') or '—'} | {row.get('age_sessions') if row.get('age_sessions') is not None else '—'} | "
            f"{row.get('resistance_distance_atr') or '—'} |"
            for row in research_rows
        )
    lines.extend(_render_research_v2_lines(_rows(report.get("research_rows_v2"))))
    lines.extend(_render_leadership_lines(_rows(report.get("leadership_watchlist"))))
    lines.extend(_render_paper_tracking_lines(_mapping(report.get("paper_tracking"))))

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", required=True)
    parser.add_argument("--date")
    parser.add_argument("--artifacts-dir")
    parser.add_argument("--output", choices=("markdown", "json"), default="markdown")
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

    report = build_report(
        root, args.date, Path(args.artifacts_dir) if args.artifacts_dir else None
    )
    if report is None:
        print("pass_report_unavailable: no scan page for that date", file=sys.stderr)
        return 1
    if args.output == "json":
        print(json.dumps(report, indent=1))
    else:
        print(render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
