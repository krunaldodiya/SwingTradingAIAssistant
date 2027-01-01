"""Offline preparatory diagnostics for Issue #667 Slice 2.

This module implements only the frozen preregistration in
``docs/prd/2026-12-30-scan-freshness-and-stock-shocks.md`` section 4:
independent sudden-shock and persistent-decline warning evaluation, causal
warning lifecycle, missing-evidence and eligibility traces, quarantine and
forward-window gates, sample-floor counting, frozen-control parity validation
at ``25`` and ``50`` bps, and a read-only check of committed public coverage
summaries.

It uses synthetic fixtures and committed public summaries only.  It does not
read private data, access the network, place orders, change a strategy or run
outcome comparisons.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any, Final

import reference_parity_runner as parity_runner

SCHEMA: Final = "stock-shock-preparatory-diagnostic@v1"
COVERAGE_SCHEMA: Final = "stock-shock-public-coverage@v1"
PARITY_SCHEMA: Final = "stock-shock-control-parity@v1"
WARNING_SCHEMA: Final = "stock-shock-warning-lifecycle@v1"
SAMPLE_FLOOR_SCHEMA: Final = "stock-shock-sample-floor@v1"

VERIFIED_PRICE_BASIS: Final = "SPLIT_AND_BONUS_ADJUSTED"
RESOLVED_ACTION_STATUS: Final = "RESOLVED"

QUARANTINE_START: Final = date(2026, 12, 24)
QUARANTINE_END: Final = date(2026, 12, 30)
PREREGISTRATION_EXCLUDED: Final = date(2026, 12, 31)
EMBARGO_START: Final = QUARANTINE_START
EMBARGO_END: Final = PREREGISTRATION_EXCLUDED
FORWARD_START: Final = date(2027, 1, 1)
FORWARD_END: Final = date(2027, 12, 31)
FORWARD_HALF_SPLIT: Final = date(2027, 7, 1)

SHOCK_LOOKBACK_SESSIONS: Final = 60
SHOCK_ORDER_STATISTIC: Final = 3
SHOCK_WARNING_ELIGIBLE_SESSIONS: Final = 2
PERSISTENT_TRANSITIONS: Final = 10
PERSISTENT_MIN_LOWER_CLOSES: Final = 6
PERSISTENT_BOTTOM_DECILE: Final = 0.10
PERSISTENT_MIN_PEERS: Final = 10
RANK_TRACE_SKIPPED_SESSIONS: Final = 20
RANK_TRACE_MIN_PRIOR_SESSIONS: Final = 240

SAMPLE_FLOOR_TOTAL: Final = 100
SAMPLE_FLOOR_PER_HALF: Final = 30
SAMPLE_FLOOR_ISSUERS: Final = 20

COST_LEVELS_BPS: Final = (25, 50)
CONTROL_PROFILE: Final = "BASELINE_R4"
SINGLE_CHANGE_ARMS: Final = (
    "warning_only_observation",
    "new_entry_deferral",
    "add_restriction",
    "reduced_sizing",
    "partial_trims",
)

STATUS_WARNING: Final = "WARNING"
STATUS_NO_WARNING: Final = "NO_WARNING"
STATUS_INSUFFICIENT: Final = "INSUFFICIENT_EVIDENCE"
STATUS_INELIGIBLE: Final = "INELIGIBLE"
STATUS_QUARANTINED: Final = "QUARANTINED"
STATUS_EXCLUDED_BY_WINDOW: Final = "EXCLUDED_BY_WINDOW"

# Retained public BASELINE_R4 metrics from
# research/rotation_challenger/stock_selection_research_v1.json (corrected
# Nifty 500, 2015-01-01..2026-12-14, 2,961 sessions, Rs 10,00,000).
EXPECTED_BASELINE_METRICS: Final[dict[str, dict[str, float]]] = {
    "25": {
        "ending_equity_inr": 5223817.0606604,
        "net_cagr_pct": 14.832627092805438,
        "win_rate_pct": 46.69144981412639,
        "max_drawdown_pct": 26.185272605089327,
        "mean_exposure_pct": 70.31819599264054,
        "fees_inr": 881095.3693395946,
        "turnover_inr": 437725111.99,
    },
    "50": {
        "ending_equity_inr": 4056376.848541471,
        "net_cagr_pct": 12.428267465614407,
        "win_rate_pct": 44.70938897168406,
        "max_drawdown_pct": 28.796714372994202,
        "mean_exposure_pct": 70.24818541662628,
        "fees_inr": 1264040.2314585305,
        "turnover_inr": 371086676.81999975,
    },
}

PUBLIC_RESEARCH_DIR: Final = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Constituent:
    """One current eligible peer on a session."""

    isin: str
    raw_rank: int | None = None
    symbol: str = ""


@dataclass(frozen=True)
class Bar:
    """One session/ISIN observation on a declared price basis."""

    session: date
    isin: str
    symbol: str
    open: float
    high: float
    low: float
    close: float
    adjusted_open: float
    adjusted_close: float
    price_basis: str = VERIFIED_PRICE_BASIS
    corporate_action_status: str = RESOLVED_ACTION_STATUS
    stale: bool = False
    volume: float | None = None
    traded_value: float | None = None
    raw_rank: int | None = None
    current_eligible: bool | None = None


@dataclass(frozen=True)
class Panel:
    """Verified aligned session grid plus bars and eligible peer membership."""

    sessions: tuple[date, ...]
    bars: Mapping[tuple[date, str], Bar]
    eligible_peers: Mapping[date, tuple[Constituent, ...]] = field(default_factory=dict)
    calendar_verified: bool = True

    def __post_init__(self) -> None:  # noqa: C901 - panel validation contract
        if not self.sessions:
            raise ValueError("panel sessions must not be empty")
        if len(set(self.sessions)) != len(self.sessions):
            raise ValueError("panel sessions must be unique")
        if list(self.sessions) != sorted(self.sessions):
            raise ValueError("panel sessions must be sorted")
        seen_symbols: dict[tuple[date, str], str] = {}
        for (session, isin), bar in self.bars.items():
            if bar.session != session or bar.isin != isin:
                raise ValueError("bar identity does not match panel key")
            if not isinstance(session, date) or not isinstance(isin, str) or not isin:
                raise ValueError("invalid panel bar identity")
            if bar.symbol:
                symbol_key = (session, bar.symbol)
                prior_isin = seen_symbols.get(symbol_key)
                if prior_isin is not None and prior_isin != isin:
                    raise ValueError("symbol/ISIN conflict on session")
                seen_symbols[symbol_key] = isin
        for session, peers in self.eligible_peers.items():
            if session not in self.sessions:
                raise ValueError("eligible peer session not in panel sessions")
            isins = [peer.isin for peer in peers]
            if len(set(isins)) != len(isins):
                raise ValueError("duplicate eligible peer isin")
            for peer in peers:
                if not peer.isin:
                    raise ValueError("eligible peer isin required")


def _finite_positive(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) > 0.0
    )


def _bar_issues(bar: Bar) -> list[str]:
    issues: list[str] = []
    if bar.stale:
        issues.append("STALE_BAR")
    if bar.corporate_action_status != RESOLVED_ACTION_STATUS:
        issues.append("UNRESOLVED_CORPORATE_ACTION")
    if bar.price_basis != VERIFIED_PRICE_BASIS:
        issues.append("MIXED_OR_UNVERIFIED_PRICE_BASIS")
    if not (
        _finite_positive(bar.open)
        and _finite_positive(bar.high)
        and _finite_positive(bar.low)
        and _finite_positive(bar.close)
        and _finite_positive(bar.adjusted_open)
        and _finite_positive(bar.adjusted_close)
    ):
        issues.append("INVALID_PRICE")
    return sorted(set(issues))


def _embargo_reason(session: date) -> str | None:
    if QUARANTINE_START <= session <= QUARANTINE_END:
        return "DATE_IN_QUARANTINE"
    if session == PREREGISTRATION_EXCLUDED:
        return "PREREGISTRATION_BUFFER_DATE"
    return None


def _window_gate(sessions: Sequence[date]) -> tuple[str, list[str]] | None:
    """Return a terminal time-window status when any required date is excluded."""

    reasons: list[str] = []
    status: str | None = None
    for session in sessions:
        reason = _embargo_reason(session)
        if reason is None:
            continue
        reasons.append(reason)
        if reason == "DATE_IN_QUARANTINE":
            status = STATUS_QUARANTINED
        elif status is None:
            status = STATUS_EXCLUDED_BY_WINDOW
    if status is None:
        return None
    return status, sorted(set(reasons))


def forward_window_status(
    session: date,
    required_sessions: Sequence[date] = (),
    horizon_sessions: Sequence[date] = (),
) -> dict[str, Any]:
    """Classify a session/lookback/horizon against the frozen 2027 forward window."""

    required = [*required_sessions, *horizon_sessions, session]
    gate = _window_gate(required)
    if gate is not None:
        status, reasons = gate
        return {
            "status": status,
            "reason_codes": reasons,
            "session": session.isoformat(),
            "forward_window_eligible": False,
            "half": None,
        }
    if not (FORWARD_START <= session <= FORWARD_END):
        return {
            "status": STATUS_EXCLUDED_BY_WINDOW,
            "reason_codes": ["OUTSIDE_FROZEN_FORWARD_WINDOW"],
            "session": session.isoformat(),
            "forward_window_eligible": False,
            "half": None,
        }
    if any(item <= PREREGISTRATION_EXCLUDED for item in required):
        return {
            "status": STATUS_EXCLUDED_BY_WINDOW,
            "reason_codes": ["LOOKBACK_NOT_STRICTLY_AFTER_EMBARGO"],
            "session": session.isoformat(),
            "forward_window_eligible": False,
            "half": None,
        }
    half = "FIRST_HALF" if session < FORWARD_HALF_SPLIT else "SECOND_HALF"
    return {
        "status": "ELIGIBLE",
        "reason_codes": [],
        "session": session.isoformat(),
        "forward_window_eligible": True,
        "half": half,
    }


def _session_index(panel: Panel, session: date) -> int | None:
    try:
        return panel.sessions.index(session)
    except ValueError:
        return None


def _get_bar(panel: Panel, session: date, isin: str) -> Bar | None:
    return panel.bars.get((session, isin))


def _bar_symbol(panel: Panel, session: date, isin: str) -> str:
    bar = _get_bar(panel, session, isin)
    return "" if bar is None else bar.symbol


def evaluate_sudden_shock(  # noqa: C901 - frozen shock contract
    panel: Panel, session: date, isin: str
) -> dict[str, Any]:
    """Evaluate the frozen single-day shock definition for one issuer-session."""

    base: dict[str, Any] = {
        "schema": SCHEMA,
        "diagnostic": "sudden_shock",
        "independent_of": "persistent_decline",
        "session": session.isoformat(),
        "isin": isin,
        "symbol": _bar_symbol(panel, session, isin),
        "status": STATUS_INSUFFICIENT,
        "reason_codes": [],
        "missing_evidence": [],
        "quarantine_overlap": False,
        "current_eligible": None,
        "action_at_signal_close": "FORBIDDEN",
        "first_possible_action": "NEXT_ELIGIBLE_OPEN",
        "warning_applies_to_next_eligible_sessions": SHOCK_WARNING_ELIGIBLE_SESSIONS,
        "threshold_order_statistic": SHOCK_ORDER_STATISTIC,
        "ties_qualify": True,
    }
    if not panel.calendar_verified:
        base["reason_codes"] = ["CALENDAR_UNVERIFIED"]
        return base
    index = _session_index(panel, session)
    if index is None:
        base["reason_codes"] = ["SESSION_NOT_IN_VERIFIED_CALENDAR"]
        return base
    if index < SHOCK_LOOKBACK_SESSIONS:
        gate = _window_gate(panel.sessions[: index + 1])
        if gate is not None:
            status, reasons = gate
            base["status"] = status
            base["reason_codes"] = reasons
            base["quarantine_overlap"] = status == STATUS_QUARANTINED
            return base
        base["reason_codes"] = ["INSUFFICIENT_PRIOR_SESSIONS"]
        base["available_prior_sessions"] = index
        base["required_prior_sessions"] = SHOCK_LOOKBACK_SESSIONS
        return base

    window_sessions = panel.sessions[index - SHOCK_LOOKBACK_SESSIONS : index + 1]
    gate = _window_gate(window_sessions)
    if gate is not None:
        status, reasons = gate
        base["status"] = status
        base["reason_codes"] = reasons
        base["quarantine_overlap"] = status == STATUS_QUARANTINED
        return base
    horizon_sessions = panel.sessions[
        index + 1 : index + 1 + SHOCK_WARNING_ELIGIBLE_SESSIONS
    ]
    if horizon_sessions:
        horizon_gate = _window_gate(horizon_sessions)
        if horizon_gate is not None:
            status, reasons = horizon_gate
            base["status"] = status
            base["reason_codes"] = sorted(
                {*reasons, "WARNING_HORIZON_OVERLAPS_EXCLUDED_WINDOW"}
            )
            base["quarantine_overlap"] = status == STATUS_QUARANTINED
            base["horizon_sessions"] = [item.isoformat() for item in horizon_sessions]
            return base

    current_bar = _get_bar(panel, session, isin)
    if current_bar is None:
        base["reason_codes"] = ["MISSING_BAR"]
        base["missing_evidence"] = [
            {"session": session.isoformat(), "reason": "MISSING_BAR"}
        ]
        return base
    current_issues = _bar_issues(current_bar)
    if current_issues:
        base["reason_codes"] = current_issues
        base["missing_evidence"] = [
            {"session": session.isoformat(), "reason": reason}
            for reason in current_issues
        ]
        return base
    base["current_eligible"] = current_bar.current_eligible
    if current_bar.current_eligible is None:
        base["reason_codes"] = ["ELIGIBILITY_EVIDENCE_MISSING"]
        base["missing_evidence"] = [
            {"session": session.isoformat(), "reason": "ELIGIBILITY_EVIDENCE_MISSING"}
        ]
        return base
    if current_bar.current_eligible is False:
        base["status"] = STATUS_INELIGIBLE
        base["reason_codes"] = ["TARGET_NOT_CURRENTLY_ELIGIBLE"]
        return base
    if session in panel.eligible_peers:
        eligible_peer_isins = {peer.isin for peer in panel.eligible_peers[session]}
        if isin not in eligible_peer_isins:
            base["reason_codes"] = ["ELIGIBILITY_EVIDENCE_CONFLICT"]
            base["missing_evidence"] = [
                {
                    "session": session.isoformat(),
                    "reason": "ELIGIBILITY_EVIDENCE_CONFLICT",
                }
            ]
            return base

    prior_returns: list[float] = []
    prior_sessions: list[str] = []
    missing: list[dict[str, str]] = []
    for prior_session in window_sessions[:-1]:
        prior_bar = _get_bar(panel, prior_session, isin)
        prior_sessions.append(prior_session.isoformat())
        if prior_bar is None:
            missing.append(
                {"session": prior_session.isoformat(), "reason": "MISSING_BAR"}
            )
            continue
        issues = _bar_issues(prior_bar)
        if issues:
            missing.extend(
                {"session": prior_session.isoformat(), "reason": reason}
                for reason in issues
            )
            continue
        prior_returns.append(
            (prior_bar.adjusted_close - prior_bar.adjusted_open)
            / prior_bar.adjusted_open
        )

    base["prior_count"] = len(prior_returns)
    base["prior_sessions"] = prior_sessions
    base["prior_returns"] = prior_returns
    if missing:
        reasons = sorted({entry["reason"] for entry in missing})
        base["status"] = STATUS_INSUFFICIENT
        base["reason_codes"] = reasons
        base["missing_evidence"] = missing
        return base

    current_return = (
        current_bar.adjusted_close - current_bar.adjusted_open
    ) / current_bar.adjusted_open
    ordered = sorted(prior_returns)
    threshold = ordered[SHOCK_ORDER_STATISTIC - 1]
    base["intraday_return"] = current_return
    base["threshold_third_smallest"] = threshold
    base["prior_smallest_three"] = ordered[:SHOCK_ORDER_STATISTIC]
    base["raw_rank"] = (
        current_bar.raw_rank
        if current_bar.raw_rank is not None
        else _raw_rank_for(panel, session, isin)
    )
    is_shock = current_return < 0.0 and current_return <= threshold
    if is_shock:
        base["status"] = STATUS_WARNING
        base["reason_codes"] = ["INTRADAY_LOSS_AT_OR_BELOW_THIRD_SMALLEST"]
    else:
        base["status"] = STATUS_NO_WARNING
        reasons = []
        if current_return >= 0.0:
            reasons.append("NONNEGATIVE_INTRADAY_RETURN")
        if current_return > threshold:
            reasons.append("ABOVE_THIRD_SMALLEST_THRESHOLD")
        base["reason_codes"] = sorted(reasons) or ["SHOCK_CRITERIA_NOT_MET"]
    return base


def _raw_rank_for(panel: Panel, session: date, isin: str) -> int | None:
    for peer in panel.eligible_peers.get(session, ()):
        if peer.isin == isin:
            return peer.raw_rank
    return None


def _rank_tiebreak(panel: Panel, session: date, isin: str) -> tuple[int, str]:
    rank = _raw_rank_for(panel, session, isin)
    bar = _get_bar(panel, session, isin)
    if rank is None and bar is not None and bar.raw_rank is not None:
        rank = bar.raw_rank
    return (rank if rank is not None else 10**9, isin)


def evaluate_sudden_shock_session(panel: Panel, session: date) -> list[dict[str, Any]]:
    """Evaluate all bars on a session in frozen original-rank/ISIN order."""

    isins = sorted(
        {isin for panel_session, isin in panel.bars if panel_session == session},
        key=lambda isin: _rank_tiebreak(panel, session, isin),
    )
    return [evaluate_sudden_shock(panel, session, isin) for isin in isins]


def evaluate_persistent_decline_session(
    panel: Panel, session: date
) -> list[dict[str, Any]]:
    """Evaluate current eligible peers in frozen original-rank/ISIN order."""

    peers = panel.eligible_peers.get(session, ())
    ordered = sorted(
        peers,
        key=lambda peer: (
            peer.raw_rank if peer.raw_rank is not None else 10**9,
            peer.isin,
        ),
    )
    return [evaluate_persistent_decline(panel, session, peer.isin) for peer in ordered]


def _target_constituent(
    panel: Panel, session: date, isin: str
) -> tuple[Constituent | None, list[Constituent], str | None]:
    if session not in panel.eligible_peers:
        return None, [], "ELIGIBILITY_EVIDENCE_MISSING"
    peers = list(panel.eligible_peers[session])
    if not peers:
        return None, [], "ELIGIBLE_PEER_UNIVERSE_EMPTY"
    target = next((peer for peer in peers if peer.isin == isin), None)
    if target is None:
        return None, peers, "TARGET_NOT_CURRENTLY_ELIGIBLE"
    return target, peers, None


def _ten_session_path(
    panel: Panel,
    index: int,
    isin: str,
) -> tuple[list[Bar] | None, list[dict[str, str]]]:
    bars: list[Bar] = []
    missing: list[dict[str, str]] = []
    for session in panel.sessions[index - PERSISTENT_TRANSITIONS : index + 1]:
        bar = _get_bar(panel, session, isin)
        if bar is None:
            missing.append({"session": session.isoformat(), "reason": "MISSING_BAR"})
            continue
        issues = _bar_issues(bar)
        if issues:
            missing.extend(
                {"session": session.isoformat(), "reason": reason} for reason in issues
            )
            continue
        bars.append(bar)
    if missing:
        return None, missing
    return bars, []


def _persistent_components(bars: Sequence[Bar]) -> tuple[float, int, float, float]:
    start_close = bars[0].adjusted_close
    end_close = bars[-1].adjusted_close
    ten_session_return = end_close / start_close - 1.0
    lower_closes = sum(
        bars[pos].adjusted_close < bars[pos - 1].adjusted_close
        for pos in range(1, len(bars))
    )
    overnight = 0.0
    intraday = 0.0
    for pos in range(1, len(bars)):
        overnight += math.log(bars[pos].adjusted_open / bars[pos - 1].adjusted_close)
        intraday += math.log(bars[pos].adjusted_close / bars[pos].adjusted_open)
    return ten_session_return, lower_closes, overnight, intraday


def _rank_order(
    scores: Mapping[str, float],
    peers: Mapping[str, Constituent],
) -> list[str]:
    return sorted(
        scores,
        key=lambda isin: (
            -scores[isin],
            peers[isin].raw_rank if peers[isin].raw_rank is not None else 10**9,
            isin,
        ),
    )


def _rank_sensitivity_trace(
    panel: Panel,
    index: int,
    peers: Sequence[Constituent],
    target_isin: str,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    if index < RANK_TRACE_MIN_PRIOR_SESSIONS:
        return None, [
            {
                "session": panel.sessions[index].isoformat(),
                "reason": "RANK_TRACE_HISTORY_INSUFFICIENT",
            }
        ]
    history_sessions = panel.sessions[index - RANK_TRACE_MIN_PRIOR_SESSIONS : index + 1]
    gate = _window_gate(history_sessions)
    if gate is not None:
        status, reasons = gate
        return None, [
            {"session": panel.sessions[index].isoformat(), "reason": reason}
            for reason in reasons
        ]
    missing: list[dict[str, str]] = []
    slow_scores: dict[str, float] = {}
    fast_scores: dict[str, float] = {}
    for peer in peers:
        closes: list[float] = []
        valid = True
        for session in history_sessions:
            bar = _get_bar(panel, session, peer.isin)
            if bar is None:
                missing.append(
                    {
                        "session": session.isoformat(),
                        "reason": "MISSING_BAR",
                        "isin": peer.isin,
                    }
                )
                valid = False
                continue
            issues = _bar_issues(bar)
            if issues:
                missing.extend(
                    {
                        "session": session.isoformat(),
                        "reason": reason,
                        "isin": peer.isin,
                    }
                    for reason in issues
                )
                valid = False
                continue
            closes.append(bar.adjusted_close)
        if not valid:
            continue
        slow_scores[peer.isin] = mean(
            (
                closes[-1 - RANK_TRACE_SKIPPED_SESSIONS] / closes[-1 - 120] - 1.0,
                closes[-1 - RANK_TRACE_SKIPPED_SESSIONS] / closes[-1 - 240] - 1.0,
            )
        )
        fast_scores[peer.isin] = mean(
            (
                closes[-1] / closes[-1 - 60] - 1.0,
                closes[-1] / closes[-1 - 120] - 1.0,
            )
        )
    if missing:
        return None, missing
    peer_map = {peer.isin: peer for peer in peers}
    slow_order = _rank_order(slow_scores, peer_map)
    fast_order = _rank_order(fast_scores, peer_map)
    slow_rank = slow_order.index(target_isin) + 1
    fast_rank = fast_order.index(target_isin) + 1
    changes = sum(slow_order[pos] != fast_order[pos] for pos in range(len(slow_order)))
    return {
        "method": "SLOW_VS_FAST_RANK_SENSITIVITY",
        "profile_substituted": False,
        "slow_score": slow_scores[target_isin],
        "fast_score": fast_scores[target_isin],
        "slow_rank": slow_rank,
        "fast_rank": fast_rank,
        "rank_changed": slow_rank != fast_rank,
        "rank_position_changes": changes,
        "peer_count": len(peers),
        "slow_score_formula": "mean(close[t-20]/close[t-120]-1, close[t-20]/close[t-240]-1)",
        "fast_score_formula": "mean(close[t]/close[t-60]-1, close[t]/close[t-120]-1)",
        "skipped_sessions": [
            session.isoformat()
            for session in panel.sessions[
                index - RANK_TRACE_SKIPPED_SESSIONS + 1 : index + 1
            ]
        ],
    }, []


def evaluate_persistent_decline(  # noqa: C901 - frozen persistent-decline contract
    panel: Panel, session: date, isin: str
) -> dict[str, Any]:
    """Evaluate the frozen 10-session persistent-decline diagnostic independently."""

    base: dict[str, Any] = {
        "schema": SCHEMA,
        "diagnostic": "persistent_decline",
        "independent_of": "sudden_shock",
        "session": session.isoformat(),
        "isin": isin,
        "symbol": _bar_symbol(panel, session, isin),
        "status": STATUS_INSUFFICIENT,
        "reason_codes": [],
        "missing_evidence": [],
        "quarantine_overlap": False,
        "current_eligible": None,
        "query_profile_substituted": False,
        "profile_substituted": False,
        "return_transitions": PERSISTENT_TRANSITIONS,
        "min_lower_closes": PERSISTENT_MIN_LOWER_CLOSES,
        "bottom_decile": PERSISTENT_BOTTOM_DECILE,
    }
    if not panel.calendar_verified:
        base["reason_codes"] = ["CALENDAR_UNVERIFIED"]
        return base
    index = _session_index(panel, session)
    if index is None:
        base["reason_codes"] = ["SESSION_NOT_IN_VERIFIED_CALENDAR"]
        return base
    if index < RANK_TRACE_MIN_PRIOR_SESSIONS:
        gate = _window_gate(panel.sessions[: index + 1])
        if gate is not None:
            status, reasons = gate
            base["status"] = status
            base["reason_codes"] = reasons
            base["quarantine_overlap"] = status == STATUS_QUARANTINED
            return base
        base["reason_codes"] = ["RANK_TRACE_HISTORY_INSUFFICIENT"]
        base["available_prior_sessions"] = index
        base["required_prior_sessions"] = RANK_TRACE_MIN_PRIOR_SESSIONS
        return base
    required_sessions = panel.sessions[
        index - RANK_TRACE_MIN_PRIOR_SESSIONS : index + 1
    ]
    gate = _window_gate(required_sessions)
    if gate is not None:
        status, reasons = gate
        base["status"] = status
        base["reason_codes"] = reasons
        base["quarantine_overlap"] = status == STATUS_QUARANTINED
        return base

    target_constituent, peers, eligibility_problem = _target_constituent(
        panel, session, isin
    )
    if eligibility_problem is not None:
        if eligibility_problem == "TARGET_NOT_CURRENTLY_ELIGIBLE":
            base["status"] = STATUS_INELIGIBLE
            base["current_eligible"] = False
        base["reason_codes"] = [eligibility_problem]
        base["eligible_peer_count"] = len(peers)
        return base
    if target_constituent is None:
        raise RuntimeError("eligibility resolution invariant failed")
    target_bar = _get_bar(panel, session, isin)
    if target_bar is not None and target_bar.current_eligible is False:
        base["current_eligible"] = False
        base["reason_codes"] = ["ELIGIBILITY_EVIDENCE_CONFLICT"]
        return base
    if target_bar is not None and target_bar.current_eligible is None:
        base["reason_codes"] = ["ELIGIBILITY_EVIDENCE_MISSING"]
        return base
    base["eligible_profile"] = "CURRENT_ELIGIBLE_PEER_UNIVERSE"
    base["raw_rank"] = (
        target_constituent.raw_rank
        if target_constituent.raw_rank is not None
        else _raw_rank_for(panel, session, isin)
    )
    base["current_eligible"] = True

    target_path, target_missing = _ten_session_path(panel, index, isin)
    if target_missing:
        base["missing_evidence"] = target_missing
        base["reason_codes"] = sorted({entry["reason"] for entry in target_missing})
        return base
    if target_path is None:
        raise RuntimeError("target path invariant failed")
    ten_return, lower_closes, overnight, intraday = _persistent_components(target_path)
    base["adjusted_inputs"] = [
        {
            "session": bar.session.isoformat(),
            "adjusted_open": bar.adjusted_open,
            "adjusted_close": bar.adjusted_close,
        }
        for bar in target_path
    ]
    base["adjusted_close_start"] = target_path[0].adjusted_close
    base["adjusted_close_end"] = target_path[-1].adjusted_close
    base["ten_session_return"] = ten_return
    base["lower_closes"] = lower_closes
    base["overnight_gap_component_log"] = overnight
    base["intraday_component_log"] = intraday
    base["overnight_gap_component"] = overnight
    base["intraday_component"] = intraday

    peer_returns: dict[str, float] = {}
    peer_missing: list[dict[str, str]] = []
    for peer in peers:
        if peer.isin == isin:
            peer_returns[peer.isin] = ten_return
            continue
        peer_bar = _get_bar(panel, session, peer.isin)
        if peer_bar is not None and peer_bar.current_eligible is False:
            peer_missing.append(
                {
                    "session": session.isoformat(),
                    "reason": "ELIGIBILITY_EVIDENCE_CONFLICT",
                    "isin": peer.isin,
                }
            )
            continue
        if peer_bar is not None and peer_bar.current_eligible is None:
            peer_missing.append(
                {
                    "session": session.isoformat(),
                    "reason": "ELIGIBILITY_EVIDENCE_MISSING",
                    "isin": peer.isin,
                }
            )
            continue
        peer_path, missing = _ten_session_path(panel, index, peer.isin)
        if missing:
            peer_missing.extend(missing)
            continue
        if peer_path is None:
            raise RuntimeError("peer path invariant failed")
        peer_returns[peer.isin] = (
            peer_path[-1].adjusted_close / peer_path[0].adjusted_close - 1.0
        )
    if peer_missing:
        base["missing_evidence"] = peer_missing
        base["reason_codes"] = sorted({entry["reason"] for entry in peer_missing})
        base["peer_evidence_missing_count"] = len(
            {entry.get("isin", "") for entry in peer_missing if entry.get("isin")}
        )
        return base
    peer_count = len(peer_returns)
    base["peer_count"] = peer_count
    if peer_count < PERSISTENT_MIN_PEERS:
        base["reason_codes"] = ["PEER_UNIVERSE_TOO_SMALL"]
        base["minimum_peer_count"] = PERSISTENT_MIN_PEERS
        return base

    peer_map = {peer.isin: peer for peer in peers}
    ordered_peers = sorted(
        peer_returns,
        key=lambda peer_isin: (
            -peer_returns[peer_isin],
            peer_map[peer_isin].raw_rank
            if peer_map[peer_isin].raw_rank is not None
            else 10**9,
            peer_isin,
        ),
    )
    peer_rank = ordered_peers.index(isin) + 1
    ascending = sorted(peer_returns.values())
    cutoff_index = math.ceil(PERSISTENT_BOTTOM_DECILE * peer_count) - 1
    cutoff = ascending[cutoff_index]
    in_bottom_decile = ten_return <= cutoff
    base["peer_rank"] = peer_rank
    base["peer_count"] = peer_count
    base["peer_return_ascending_cutoff"] = cutoff
    base["bottom_decile_cutoff_rank"] = cutoff_index + 1
    base["in_bottom_decile"] = in_bottom_decile

    rank_trace, trace_missing = _rank_sensitivity_trace(panel, index, peers, isin)
    if trace_missing:
        base["missing_evidence"] = trace_missing
        base["reason_codes"] = ["RANK_SENSITIVITY_HISTORY_INCOMPLETE"]
        base["rank_trace_missing"] = trace_missing
        return base
    if rank_trace is None:
        raise RuntimeError("rank trace invariant failed")
    base["rank_sensitivity"] = rank_trace

    reasons = []
    if ten_return >= 0.0:
        reasons.append("NONNEGATIVE_TEN_SESSION_RETURN")
    if lower_closes < PERSISTENT_MIN_LOWER_CLOSES:
        reasons.append("TOO_FEW_LOWER_CLOSES")
    if not in_bottom_decile:
        reasons.append("ABOVE_BOTTOM_DECILE")
    if intraday >= 0.0:
        reasons.append("OVERNIGHT_GAP_ONLY")
    if not reasons:
        base["status"] = STATUS_WARNING
        base["reason_codes"] = ["PERSISTENT_DECLINE_WARNING"]
    else:
        base["status"] = STATUS_NO_WARNING
        base["reason_codes"] = sorted(reasons)
    return base


def simulate_warning_lifecycle(
    sessions: Sequence[date],
    eligible_sessions_by_issuer: Mapping[str, Iterable[date]],
    signal_sessions_by_issuer: Mapping[str, Iterable[date]],
) -> dict[str, Any]:
    """Apply the frozen causal two-eligible-session warning refresh lifecycle."""

    ordered = tuple(sessions)
    if not ordered or list(ordered) != sorted(set(ordered)):
        raise ValueError("sessions must be non-empty, unique and sorted")
    session_set = set(ordered)
    issuers = sorted(set(eligible_sessions_by_issuer) | set(signal_sessions_by_issuer))
    records: dict[str, list[dict[str, Any]]] = {}
    for issuer in issuers:
        eligible = set(eligible_sessions_by_issuer.get(issuer, ()))
        signals = set(signal_sessions_by_issuer.get(issuer, ()))
        unknown_eligible = eligible - session_set
        unknown_signals = signals - session_set
        if unknown_eligible or unknown_signals:
            raise ValueError("issuer sessions must be panel sessions")
        remaining = 0
        source_signals: list[date] = []
        issuer_rows: list[dict[str, Any]] = []
        for session in ordered:
            is_eligible = session in eligible
            is_signal = session in signals
            remaining_before = remaining
            prior_sources = list(source_signals)
            was_active = remaining_before > 0 and is_eligible
            active_sources = list(prior_sources) if was_active else []
            if was_active:
                remaining -= 1
            skipped_ineligible = remaining_before > 0 and not is_eligible
            if is_signal:
                refreshed = remaining_before > 0
                source_signals = (
                    sorted({*prior_sources, session}) if refreshed else [session]
                )
                remaining = SHOCK_WARNING_ELIGIBLE_SESSIONS
            elif remaining == 0:
                source_signals = []
            if was_active:
                row_sources = active_sources
            elif is_signal or remaining > 0:
                row_sources = source_signals
            else:
                row_sources = []
            row = {
                "schema": WARNING_SCHEMA,
                "session": session.isoformat(),
                "issuer": issuer,
                "warning_active": was_active,
                "signal": is_signal,
                "refreshed": bool(is_signal and remaining_before > 0),
                "skipped_ineligible": skipped_ineligible,
                "active_source_signal_sessions": [
                    item.isoformat() for item in active_sources
                ],
                "source_signal_sessions": [item.isoformat() for item in row_sources],
                "first_possible_action": "OPEN" if was_active else None,
                "action_at_signal_close": "FORBIDDEN",
            }
            issuer_rows.append(row)
        records[issuer] = issuer_rows
    flat = [row for issuer in sorted(records) for row in records[issuer]]
    active_evenings = sum(bool(row["warning_active"]) for row in flat)
    signal_evenings = sum(bool(row["signal"]) for row in flat)
    return {
        "schema": WARNING_SCHEMA,
        "sessions": len(ordered),
        "issuers": len(records),
        "warning_active_issuer_evenings": active_evenings,
        "signal_issuer_evenings": signal_evenings,
        "no_stacking": True,
        "records_by_issuer": records,
    }


def sample_floor_status(
    warning_signal_evenings: Iterable[tuple[date, str]],
) -> dict[str, Any]:
    """Count distinct warning signal issuer-evenings against the frozen floor."""

    unique = set(warning_signal_evenings)
    if any(
        not isinstance(day, date) or not isinstance(issuer, str) or not issuer
        for day, issuer in unique
    ):
        raise ValueError("warning issuer-evenings must be (date, issuer) pairs")
    first_half = [
        pair for pair in unique if FORWARD_START <= pair[0] < FORWARD_HALF_SPLIT
    ]
    second_half = [
        pair for pair in unique if FORWARD_HALF_SPLIT <= pair[0] <= FORWARD_END
    ]
    outside = sorted(
        pair[0].isoformat()
        for pair in unique
        if not (FORWARD_START <= pair[0] <= FORWARD_END)
    )
    issuers = {issuer for _, issuer in unique}
    failures: list[str] = []
    if outside:
        failures.append("OUTSIDE_FROZEN_FORWARD_WINDOW")
    if len(unique) < SAMPLE_FLOOR_TOTAL:
        failures.append("TOTAL_WARNING_ISSUER_EVENINGS_BELOW_FLOOR")
    if len(first_half) < SAMPLE_FLOOR_PER_HALF:
        failures.append("FIRST_HALF_BELOW_FLOOR")
    if len(second_half) < SAMPLE_FLOOR_PER_HALF:
        failures.append("SECOND_HALF_BELOW_FLOOR")
    if len(issuers) < SAMPLE_FLOOR_ISSUERS:
        failures.append("DISTINCT_ISSUERS_BELOW_FLOOR")
    return {
        "schema": SAMPLE_FLOOR_SCHEMA,
        "status": "SAMPLE_FLOOR_MET" if not failures else "INSUFFICIENT_SAMPLE",
        "warning_issuer_evenings": len(unique),
        "first_half_evenings": len(first_half),
        "second_half_evenings": len(second_half),
        "distinct_issuers": len(issuers),
        "outside_frozen_window": outside,
        "failures": failures,
        "floors": {
            "total": SAMPLE_FLOOR_TOTAL,
            "per_half": SAMPLE_FLOOR_PER_HALF,
            "distinct_issuers": SAMPLE_FLOOR_ISSUERS,
        },
    }


def verify_control_parity(  # noqa: C901 - fail-closed parity contract
    observed: Mapping[str, Any] | None,
    *,
    profile: str = CONTROL_PROFILE,
) -> dict[str, Any]:
    """Fail-closed control parity check at both frozen cost levels."""

    if profile != CONTROL_PROFILE:
        raise ValueError("unsupported control profile")
    expected_hashes = parity_runner.DEFAULT_EXPECTED_CONTROLS[profile]
    expected_metrics = EXPECTED_BASELINE_METRICS
    result: dict[str, Any] = {
        "schema": PARITY_SCHEMA,
        "profile": profile,
        "required_costs_bps": list(COST_LEVELS_BPS),
        "passed": False,
        "costs": {},
        "reason_codes": [],
        "unexplained_parity_delta": False,
    }
    if observed is None or not isinstance(observed, Mapping):
        result["reason_codes"] = ["CONTROL_PARITY_EVIDENCE_MISSING"]
        return result
    profile_block = observed.get(profile)
    if not isinstance(profile_block, Mapping):
        result["reason_codes"] = ["CONTROL_PROFILE_MISSING"]
        return result
    all_cost_results: dict[str, Any] = {}
    reasons: list[str] = []
    for cost in COST_LEVELS_BPS:
        cost_key = str(cost)
        block = profile_block.get(cost_key)
        if not isinstance(block, Mapping):
            reasons.append(f"MISSING_COST_{cost}_BPS")
            all_cost_results[cost_key] = {
                "passed": False,
                "reason_codes": ["MISSING_COST"],
            }
            continue
        hash_checks = {}
        cost_reasons: list[str] = []
        for field_name in ("nav_sha256", "fills_sha256"):
            exact = block.get(field_name)
            expected = expected_hashes[cost_key][field_name]
            match = isinstance(exact, str) and exact == expected
            hash_checks[field_name] = {
                "expected": expected,
                "observed": exact if isinstance(exact, str) else None,
                "match": match,
            }
            if not match:
                cost_reasons.append(f"{field_name.upper()}_MISMATCH")
        metric_block = block.get("metrics")
        metric_checks: dict[str, Any] = {}
        if not isinstance(metric_block, Mapping):
            cost_reasons.append("METRICS_MISSING")
        else:
            for metric_name, expected_value in expected_metrics[cost_key].items():
                value = metric_block.get(metric_name)
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(float(value))
                    and math.isclose(
                        float(value), expected_value, rel_tol=0.0, abs_tol=1e-9
                    )
                ):
                    metric_checks[metric_name] = {
                        "expected": expected_value,
                        "observed": value,
                        "match": True,
                    }
                else:
                    metric_checks[metric_name] = {
                        "expected": expected_value,
                        "observed": value if isinstance(value, (int, float)) else None,
                        "match": False,
                    }
                    cost_reasons.append(f"METRIC_{metric_name.upper()}_MISMATCH")
        cost_passed = not cost_reasons
        all_cost_results[cost_key] = {
            "passed": cost_passed,
            "reason_codes": sorted(set(cost_reasons)),
            "hash_checks": hash_checks,
            "metric_checks": metric_checks,
        }
        reasons.extend(cost_reasons)
    passed = (
        all(
            all_cost_results.get(str(cost), {}).get("passed") is True
            for cost in COST_LEVELS_BPS
        )
        and not reasons
    )
    result["passed"] = passed
    result["costs"] = all_cost_results
    result["reason_codes"] = sorted(set(reasons))
    result["unexplained_parity_delta"] = bool(reasons)
    return result


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json_public(research_dir: Path, name: str) -> dict[str, Any]:
    path = research_dir / name
    if not path.is_file():
        raise ValueError(f"public coverage input missing: {name}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"public coverage input invalid: {name}")
    return payload


def public_control_parity(research_dir: Path | None = None) -> dict[str, Any]:
    """Validate the committed public BASELINE_R4 metrics against parity anchors."""

    root = PUBLIC_RESEARCH_DIR if research_dir is None else Path(research_dir)
    payload = _load_json_public(root, "stock_selection_research_v1.json")
    result = payload.get("result")
    if not isinstance(result, Mapping):
        raise ValueError("public control evidence missing result")
    metrics = result.get("baseline_replay_metrics")
    if not isinstance(metrics, Mapping):
        raise ValueError("public control evidence missing baseline_replay_metrics")
    observed = {CONTROL_PROFILE: {}}
    for cost in COST_LEVELS_BPS:
        block = metrics.get(str(cost))
        if not isinstance(block, Mapping):
            raise ValueError("public control evidence missing cost")
        observed[CONTROL_PROFILE][str(cost)] = {
            "nav_sha256": block.get("nav_sha256"),
            "fills_sha256": block.get("fills_sha256"),
            "metrics": {
                key: block.get(key) for key in EXPECTED_BASELINE_METRICS[str(cost)]
            },
        }
    parity = verify_control_parity(observed)
    parity["scope"] = "RETAINED_PUBLIC_BASELINE_SUMMARY_NOT_FRESH_REPLAY"
    return parity


def assess_public_coverage(research_dir: Path | None = None) -> dict[str, Any]:
    """Check committed public historical coverage without private data or network."""

    root = PUBLIC_RESEARCH_DIR if research_dir is None else Path(research_dir)
    names = [
        "historical_data_inventory_2026-12-21.json",
        "historical_membership_ledger_2026-12-25.json",
        "historical_corporate_action_evidence_2026-12-25.json",
        "historical_corporate_action_gaps_2026-12-25.json",
        "historical_security_identity_gaps_2026-12-25.json",
        "historical_data_coverage_matrix_2026-12-21.csv",
        "stock_selection_research_v1.json",
        "reference_parity_runner.py",
    ]
    inventory = _load_json_public(root, names[0])
    membership = _load_json_public(root, names[1])
    actions = _load_json_public(root, names[2])
    action_gaps = _load_json_public(root, names[3])
    identity_gaps = _load_json_public(root, names[4])
    coverage_matrix = root / names[5]
    if not coverage_matrix.is_file():
        raise ValueError(
            "public coverage input missing: historical_data_coverage_matrix"
        )
    if not (root / names[7]).is_file():
        raise ValueError(f"public coverage input missing: {names[7]}")
    parity = public_control_parity(root)

    raw = inventory["raw_nse_bhavcopy"]
    combined = raw["combined"]
    data_root = raw["data_root"]
    adjusted = inventory["adjusted_daily"]
    calendars = inventory["calendars"]
    sector = inventory["sector_industry"]
    membership_daily = inventory["universe_snapshots"]["membership_daily_coverage"]
    action_coverage = actions["coverage"]
    action_publication = actions["publication_timestamps"]
    action_status = actions["status_counts"]
    action_gaps_by_reason = action_gaps["gap_reasons"]
    identity_conflicts = identity_gaps["identity_conflict_counts"]

    max_public_session = max(
        str(combined["max_date"]),
        str(adjusted["max_date"]),
        str(calendars["covered_to_max"]),
    )
    forward_rows_available = FORWARD_START.isoformat() <= max_public_session
    quarantine_rows_available = QUARANTINE_START.isoformat() <= max_public_session
    artifacts = {
        name: _sha256_file(root / name) for name in names if (root / name).is_file()
    }
    reasons = [
        "POINT_IN_TIME_MEMBERSHIP_INCOMPLETE",
        "ADJUSTED_DAILY_LIMITED_TO_CURRENT_COHORT",
        "CORPORATE_ACTION_AND_PUBLICATION_COVERAGE_INCOMPLETE",
        "IDENTITY_AND_TERMINAL_EVIDENCE_INCOMPLETE",
        "AUTHORITATIVE_HISTORICAL_CALENDAR_INCOMPLETE",
        "SECTOR_CLASSIFICATION_RETROSPECTIVE_ONLY",
        "QUARANTINED_AND_FORWARD_WINDOWS_NOT_AVAILABLE_PUBLICLY",
        "FRESH_CONTROL_REPLAY_PARITY_NOT_RUN",
    ]
    return {
        "schema": COVERAGE_SCHEMA,
        "scope": "COMMITTED_PUBLIC_SUMMARIES_ONLY",
        "read_only": True,
        "private_data_used": False,
        "network_used": False,
        "outcome_comparisons_run": False,
        "offline_public_available": {
            "raw_bhavcopy_root": {
                "min_date": data_root.get("min_date"),
                "max_date": data_root.get("max_date"),
                "sessions": data_root.get("sessions"),
                "is_publicly_committed_raw_data": False,
                "verification": raw.get("verification"),
            },
            "raw_bhavcopy_combined_summary": {
                "min_date": combined.get("min_date"),
                "max_date": combined.get("max_date"),
                "sessions": combined.get("sessions"),
                "verification": combined.get("verification"),
            },
            "adjusted_daily": {
                "min_date": adjusted.get("min_date"),
                "max_date": adjusted.get("max_date"),
                "files": adjusted.get("files"),
                "distinct_isins": adjusted.get("distinct_isins"),
                "distinct_rows": adjusted.get("distinct_isin_session_rows"),
                "adjustment_basis": adjusted.get("adjustment_basis"),
                "limited_to_current_snapshot_symbols": True,
            },
            "corporate_actions": {
                "min_ex_date": action_coverage.get("min_ex_date"),
                "max_ex_date": action_coverage.get("max_ex_date"),
                "canonical_events": action_coverage.get("canonical_event_count"),
                "snapshot_count": action_coverage.get("snapshot_count"),
                "retrospective_only": actions.get("evidence", {}).get(
                    "retrospective_only"
                ),
                "publication_timestamps_all_null": action_publication.get("all_null"),
                "events_with_publication_timestamp": action_publication.get(
                    "events_with_timestamp"
                ),
                "admitted_unit_factors": action_status.get(
                    "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
                ),
                "conflict_quarantined": action_status.get("CONFLICT_QUARANTINED"),
                "action_term_conflict_groups": action_gaps_by_reason.get(
                    "ACTION_TERM_CONFLICT_GROUPS"
                ),
                "entitlement_gaps": {
                    key: action_gaps_by_reason.get(key)
                    for key in (
                        "CASH_DIVIDEND_ENTITLEMENT_NOT_ADMITTED",
                        "RIGHTS_ENTITLEMENT_NOT_ADMITTED",
                        "RESTRUCTURING_TERMS_AND_SUCCESSORS_UNRESOLVED",
                        "UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS",
                        "DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE",
                    )
                },
            },
            "membership": {
                "all_sessions_proven": membership.get("all_sessions_proven"),
                "as_of": membership.get("as_of"),
                "expected_monthly_report_months": membership.get(
                    "expected_monthly_report_month_count"
                ),
                "missing_monthly_report_months": membership.get(
                    "missing_monthly_report_month_count"
                ),
                "nifty500_official_snapshot_sessions": membership_daily.get(
                    "nifty500", {}
                ).get("official_snapshot_sessions"),
                "nifty200_official_snapshot_sessions": membership_daily.get(
                    "nifty200", {}
                ).get("official_snapshot_sessions"),
                "nifty500_retained_default_without_evidence_rows": (
                    membership_daily.get("nifty500", {}).get(
                        "retained_default_without_evidence_sum"
                    )
                ),
            },
            "identity": {
                "conflict_count": identity_conflicts.get("count"),
                "pre2015_unresolved": identity_gaps.get(
                    "pre2015_resolution_counts", {}
                ).get("unresolved"),
                "succession_unresolved": identity_gaps.get("gap_reasons", {}).get(
                    "SUCCESSION_UNRESOLVED"
                ),
            },
            "calendar": {
                "authoritative_historical_calendar_retained": calendars.get(
                    "authoritative_historical_calendar_retained"
                ),
                "covered_from": calendars.get("covered_from_min"),
                "covered_to": calendars.get("covered_to_max"),
                "holiday_closure_conflicts_with_raw": calendars.get(
                    "holiday_closure_conflicts_with_raw"
                ),
            },
            "sector_industry": {
                "verified_months": sector.get("archive_audit", {}).get(
                    "verified_months"
                ),
                "gap_months": sector.get("archive_audit", {})
                .get("gap_counts", {})
                .get("no report"),
                "publication_dates_verified": sector.get("archive_audit", {}).get(
                    "publication_dates_verified"
                ),
                "point_in_time_usable": False,
            },
        },
        "quarantine_and_forward": {
            "quarantine_start": QUARANTINE_START.isoformat(),
            "quarantine_end": QUARANTINE_END.isoformat(),
            "preregistration_buffer": PREREGISTRATION_EXCLUDED.isoformat(),
            "forward_start": FORWARD_START.isoformat(),
            "forward_end": FORWARD_END.isoformat(),
            "forward_half_split": FORWARD_HALF_SPLIT.isoformat(),
            "max_public_session": max_public_session,
            "quarantine_sessions_available_in_public_evidence": (
                quarantine_rows_available
            ),
            "forward_sessions_available_in_public_evidence": forward_rows_available,
            "retrospective_example_and_motivating_cohort_quarantined": True,
            "quarantine_applies_to": [
                "SIGNAL",
                "LOOKBACK",
                "WARNING_HORIZON",
                "OUTCOME_WINDOW",
            ],
            "forward_lookback_and_horizon_strictly_after": (
                PREREGISTRATION_EXCLUDED.isoformat()
            ),
            "standalone_fno_launch_knowledge_used": False,
        },
        "control_parity": parity,
        "public_artifacts_sha256": artifacts,
        "prerequisites": {
            "verified_point_in_time_eligible_universe": False,
            "verified_market_wide_aligned_adjusted_panel": False,
            "verified_authoritative_calendar": False,
            "verified_corporate_action_consistency": False,
            "verified_point_in_time_sector_evidence": False,
            "fresh_replay_control_parity_both_costs": False,
            "frozen_forward_window_completed": False,
        },
        "status": "OUTCOME_COMPARISON_BLOCKED",
        "reason_codes": sorted(reasons),
        "next_step": (
            "Complete prospective forward-window collection and point-in-time "
            "panel/calendar/action verification; then run fresh exact control "
            "parity at 25 and 50 bps before any arm outcome comparison."
        ),
    }


def frozen_contract() -> dict[str, Any]:
    """Return a sanitized snapshot of the frozen preregistration constants."""

    return {
        "schema": SCHEMA,
        "preregistered_on": "2026-12-31",
        "quarantine_start": QUARANTINE_START.isoformat(),
        "quarantine_end": QUARANTINE_END.isoformat(),
        "preregistration_buffer": PREREGISTRATION_EXCLUDED.isoformat(),
        "forward_start": FORWARD_START.isoformat(),
        "forward_end": FORWARD_END.isoformat(),
        "forward_half_split": FORWARD_HALF_SPLIT.isoformat(),
        "shock_lookback_sessions": SHOCK_LOOKBACK_SESSIONS,
        "shock_order_statistic": SHOCK_ORDER_STATISTIC,
        "shock_warning_eligible_sessions": SHOCK_WARNING_ELIGIBLE_SESSIONS,
        "persistent_transitions": PERSISTENT_TRANSITIONS,
        "persistent_min_lower_closes": PERSISTENT_MIN_LOWER_CLOSES,
        "persistent_bottom_decile": PERSISTENT_BOTTOM_DECILE,
        "persistent_min_peers": PERSISTENT_MIN_PEERS,
        "rank_trace_skipped_sessions": RANK_TRACE_SKIPPED_SESSIONS,
        "rank_trace_min_prior_sessions": RANK_TRACE_MIN_PRIOR_SESSIONS,
        "sample_floor_total": SAMPLE_FLOOR_TOTAL,
        "sample_floor_per_half": SAMPLE_FLOOR_PER_HALF,
        "sample_floor_distinct_issuers": SAMPLE_FLOOR_ISSUERS,
        "cost_levels_bps": list(COST_LEVELS_BPS),
        "control_profile": CONTROL_PROFILE,
        "single_change_arms": list(SINGLE_CHANGE_ARMS),
        "no_stacking": True,
        "outcome_comparison_allowed": False,
        "promotion": "none",
    }


def outcome_comparison_gate(
    *,
    parity_result: Mapping[str, Any] | None,
    coverage_report: Mapping[str, Any] | None,
    sample_floor: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Fail-closed gate before any arm outcome comparison."""

    reasons: list[str] = []
    if not parity_result or parity_result.get("passed") is not True:
        reasons.append("CONTROL_PARITY_NOT_PASSED")
    if parity_result and parity_result.get("unexplained_parity_delta") is not False:
        reasons.append("UNEXPLAINED_CONTROL_PARITY_DELTA")
    if parity_result and parity_result.get("reason_codes"):
        reasons.append("CONTROL_PARITY_REASON_CODES_PRESENT")
    if not coverage_report or coverage_report.get("status") != "PREREQUISITES_MET":
        reasons.append("PUBLIC_COVERAGE_PREREQUISITES_NOT_MET")
    if not sample_floor or sample_floor.get("status") != "SAMPLE_FLOOR_MET":
        reasons.append("SAMPLE_FLOOR_NOT_MET")
    return {
        "schema": SCHEMA,
        "status": "ALLOWED" if not reasons else "BLOCKED_PREREQUISITES_NOT_MET",
        "outcome_comparison_allowed": not reasons,
        "reason_codes": sorted(set(reasons)),
        "no_strategy_or_default_change": True,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Print the read-only public coverage report as deterministic JSON."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--research-dir",
        type=Path,
        default=PUBLIC_RESEARCH_DIR,
        help="directory containing committed public coverage summaries",
    )
    args = parser.parse_args(argv)
    report = assess_public_coverage(args.research_dir)
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
