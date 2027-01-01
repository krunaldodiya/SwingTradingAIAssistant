"""Synthetic and committed-public tests for #667 Slice 2 preparation."""

from __future__ import annotations

import copy
import json
import math
import sys
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "rotation_challenger"))

import reference_parity_runner as parity_runner  # noqa: E402
import stock_shock_diagnostics as diagnostics  # noqa: E402


def _bar(
    session: date,
    isin: str,
    *,
    open_price: float = 100.0,
    close_price: float | None = None,
    adjusted_open: float | None = None,
    adjusted_close: float | None = None,
    symbol: str | None = None,
    basis: str = diagnostics.VERIFIED_PRICE_BASIS,
    action_status: str = diagnostics.RESOLVED_ACTION_STATUS,
    stale: bool = False,
    raw_rank: int | None = None,
    current_eligible: bool | None = True,
) -> diagnostics.Bar:
    close_price = open_price if close_price is None else close_price
    adjusted_open = open_price if adjusted_open is None else adjusted_open
    adjusted_close = close_price if adjusted_close is None else adjusted_close
    high = max(open_price, close_price, adjusted_open, adjusted_close)
    low = min(open_price, close_price, adjusted_open, adjusted_close)
    return diagnostics.Bar(
        session=session,
        isin=isin,
        symbol=symbol or isin,
        open=open_price,
        high=high,
        low=low,
        close=close_price,
        adjusted_open=adjusted_open,
        adjusted_close=adjusted_close,
        price_basis=basis,
        corporate_action_status=action_status,
        stale=stale,
        raw_rank=raw_rank,
        current_eligible=current_eligible,
    )


def _shock_panel(
    prior_returns: list[float],
    current_return: float,
    *,
    end: date = date(2025, 6, 30),
    session_dates: tuple[date, ...] | None = None,
) -> tuple[diagnostics.Panel, date, str]:
    isin = "INE000000001"
    sessions = (
        session_dates
        if session_dates is not None
        else tuple(end - timedelta(days=60 - index) for index in range(61))
    )
    bars: dict[tuple[date, str], diagnostics.Bar] = {}
    for index, session in enumerate(sessions):
        rate = current_return if index == 60 else prior_returns[index]
        bars[(session, isin)] = _bar(
            session,
            isin,
            open_price=100.0,
            close_price=100.0 * (1.0 + rate),
            raw_rank=7,
        )
    return diagnostics.Panel(sessions=sessions, bars=bars), sessions[-1], isin


def _persistent_panel(  # noqa: C901 - synthetic fixture matrix
    *,
    peer_count: int = 12,
    target_behavior: str = "decline",
    drop_peer_count: int = 0,
    end: date | None = None,
    target_index: int = 250,
    session_dates: tuple[date, ...] | None = None,
) -> tuple[diagnostics.Panel, date, str]:
    if session_dates is not None:
        sessions = session_dates
    else:
        base = date(2025, 1, 1) if end is None else end - timedelta(days=259)
        sessions = tuple(base + timedelta(days=index) for index in range(260))
    target_window_start = target_index - 10
    target_isin = "INE000000001"
    isins = [target_isin, *(f"INE{index:09d}" for index in range(2, peer_count + 1))]
    bars: dict[tuple[date, str], diagnostics.Bar] = {}
    closes: dict[str, list[float]] = {isin: [] for isin in isins}

    for peer_index, isin in enumerate(isins):
        start_price = 100.0 + peer_index
        close = start_price
        for index, session in enumerate(sessions):
            if index == 0:
                close = start_price
            else:
                close = closes[isin][-1] * (1.001 + 0.0001 * peer_index)
            in_target_window = target_window_start <= index <= target_index
            if peer_index > 0 and peer_index <= drop_peer_count and in_target_window:
                previous_close = closes[isin][-1]
                open_price = previous_close
                close = (
                    previous_close * 0.94
                    if index > target_window_start
                    else 1.0 * previous_close
                )
            elif isin == target_isin and in_target_window:
                previous_close = closes[isin][-1]
                if index == target_window_start:
                    open_price = previous_close
                    close = previous_close
                elif target_behavior == "decline":
                    open_price = previous_close
                    close = open_price * 0.99
                elif target_behavior == "overnight_only":
                    open_price = previous_close * 0.99
                    close = open_price
                elif target_behavior == "few_lower":
                    pattern = [0.95, 1.01] * 5
                    open_price = previous_close
                    close = open_price * pattern[index - target_window_start - 1]
                else:
                    open_price = previous_close
                    close = open_price
            else:
                open_price = close if index == 0 else closes[isin][-1] * 0.9998
            bars[(session, isin)] = _bar(
                session,
                isin,
                open_price=open_price,
                close_price=close,
                raw_rank=peer_index + 1,
                current_eligible=True,
            )
            closes[isin].append(close)
    constituents = tuple(
        diagnostics.Constituent(isin=isin, raw_rank=index + 1, symbol=isin)
        for index, isin in enumerate(isins)
    )
    panel = diagnostics.Panel(
        sessions=sessions,
        bars=bars,
        eligible_peers={sessions[target_index]: constituents},
    )
    return panel, sessions[target_index], target_isin


def test_frozen_contract_snapshot_matches_preregistration() -> None:
    contract = diagnostics.frozen_contract()
    assert contract["preregistered_on"] == "2026-12-31"
    assert contract["quarantine_start"] == "2026-12-24"
    assert contract["quarantine_end"] == "2026-12-30"
    assert contract["preregistration_buffer"] == "2026-12-31"
    assert contract["forward_start"] == "2027-01-01"
    assert contract["forward_end"] == "2027-12-31"
    assert contract["forward_half_split"] == "2027-07-01"
    assert contract["shock_lookback_sessions"] == 60
    assert contract["shock_order_statistic"] == 3
    assert contract["shock_warning_eligible_sessions"] == 2
    assert contract["persistent_transitions"] == 10
    assert contract["persistent_min_lower_closes"] == 6
    assert contract["persistent_bottom_decile"] == 0.10
    assert contract["persistent_min_peers"] == 10
    assert contract["rank_trace_skipped_sessions"] == 20
    assert contract["rank_trace_min_prior_sessions"] == 240
    assert contract["persistent_required_observations"] == 241
    assert contract["sample_floor_total"] == 100
    assert contract["sample_floor_per_half"] == 30
    assert contract["sample_floor_distinct_issuers"] == 20
    assert contract["cost_levels_bps"] == [25, 50]
    assert contract["control_profile"] == "BASELINE_R4"
    assert contract["single_change_arms"] == [
        "warning_only_observation",
        "new_entry_deferral",
        "add_restriction",
        "reduced_sizing",
        "partial_trims",
    ]
    assert contract["outcome_comparison_allowed"] is False
    assert contract["outcome_comparison_permanently_blocked"] is True
    assert contract["persistent_decline_h1_2027_structurally_deferred"] is True
    assert contract["persistent_decline_pass_claimed"] is False
    assert contract["promotion"] == "none"


def test_sudden_shock_threshold_ties_negative_and_no_gap_creation() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    panel, session, isin = _shock_panel(prior, -0.03)
    result = diagnostics.evaluate_sudden_shock(panel, session, isin)
    assert result["status"] == diagnostics.STATUS_WARNING
    assert result["reason_codes"] == ["INTRADAY_LOSS_AT_OR_BELOW_THIRD_SMALLEST"]
    assert result["threshold_third_smallest"] == pytest.approx(-0.03)
    assert result["prior_count"] == 60
    assert result["prior_smallest_three"] == pytest.approx([-0.05, -0.04, -0.03])
    assert result["action_at_signal_close"] == "FORBIDDEN"
    assert result["warning_applies_to_next_eligible_sessions"] == 2

    above_panel, above_session, above_isin = _shock_panel(prior, -0.029)
    above = diagnostics.evaluate_sudden_shock(above_panel, above_session, above_isin)
    assert above["status"] == diagnostics.STATUS_NO_WARNING
    assert above["reason_codes"] == ["ABOVE_THIRD_SMALLEST_THRESHOLD"]

    positive_panel, positive_session, positive_isin = _shock_panel(prior, 0.01)
    positive = diagnostics.evaluate_sudden_shock(
        positive_panel, positive_session, positive_isin
    )
    assert positive["status"] == diagnostics.STATUS_NO_WARNING
    assert "NONNEGATIVE_INTRADAY_RETURN" in positive["reason_codes"]

    # Open/close overnight gaps do not create an intraday shock.
    gap_panel, gap_session, gap_isin = _shock_panel(prior, 0.0)
    gap_bars = dict(gap_panel.bars)
    gap_bars[(gap_session, gap_isin)] = _bar(
        gap_session,
        gap_isin,
        open_price=80.0,
        close_price=80.0,
        adjusted_open=80.0,
        adjusted_close=80.0,
    )
    gap_result = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=gap_panel.sessions, bars=gap_bars),
        gap_session,
        gap_isin,
    )
    assert gap_result["status"] == diagnostics.STATUS_NO_WARNING


def test_sudden_shock_insufficient_evidence_and_missing_ledger() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    panel, session, isin = _shock_panel(prior, -0.04)

    fewer = diagnostics.Panel(
        sessions=panel.sessions[1:], bars=panel.bars, calendar_verified=True
    )
    fewer_result = diagnostics.evaluate_sudden_shock(fewer, session, isin)
    assert fewer_result["status"] == diagnostics.STATUS_INSUFFICIENT
    assert fewer_result["reason_codes"] == ["INSUFFICIENT_PRIOR_SESSIONS"]

    first_prior = panel.sessions[0]
    missing_bars = dict(panel.bars)
    del missing_bars[(first_prior, isin)]
    missing = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=panel.sessions, bars=missing_bars), session, isin
    )
    assert missing["status"] == diagnostics.STATUS_INSUFFICIENT
    assert missing["reason_codes"] == ["MISSING_BAR"]
    assert missing["missing_evidence"] == [
        {"session": first_prior.isoformat(), "reason": "MISSING_BAR"}
    ]

    stale_bars = dict(panel.bars)
    stale_bars[(first_prior, isin)] = _bar(
        first_prior, isin, open_price=100.0, close_price=100.0, stale=True
    )
    stale = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=panel.sessions, bars=stale_bars), session, isin
    )
    assert stale["status"] == diagnostics.STATUS_INSUFFICIENT
    assert stale["reason_codes"] == ["STALE_BAR"]

    unresolved_bars = dict(panel.bars)
    unresolved_bars[(first_prior, isin)] = _bar(
        first_prior,
        isin,
        open_price=100.0,
        close_price=100.0,
        action_status="UNRESOLVED",
    )
    unresolved = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=panel.sessions, bars=unresolved_bars), session, isin
    )
    assert unresolved["status"] == diagnostics.STATUS_INSUFFICIENT
    assert unresolved["reason_codes"] == ["UNRESOLVED_CORPORATE_ACTION"]

    mixed_bars = dict(panel.bars)
    mixed_bars[(first_prior, isin)] = _bar(
        first_prior, isin, open_price=100.0, close_price=100.0, basis="RAW"
    )
    mixed = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=panel.sessions, bars=mixed_bars), session, isin
    )
    assert mixed["status"] == diagnostics.STATUS_INSUFFICIENT
    assert mixed["reason_codes"] == ["MIXED_OR_UNVERIFIED_PRICE_BASIS"]

    future = date(2025, 7, 2)
    future_bars = dict(panel.bars)
    future_bars[(future, isin)] = _bar(
        future, isin, open_price=1.0, close_price=100000.0
    )
    extended = diagnostics.Panel(sessions=(*panel.sessions, future), bars=future_bars)
    assert diagnostics.evaluate_sudden_shock(extended, session, isin) == (
        diagnostics.evaluate_sudden_shock(panel, session, isin)
    )


def test_sudden_shock_quarantine_embargo_and_forward_window() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    quarantine_panel, quarantine_session, quarantine_isin = _shock_panel(
        prior, -0.04, end=date(2026, 12, 24)
    )
    quarantined = diagnostics.evaluate_sudden_shock(
        quarantine_panel, quarantine_session, quarantine_isin
    )
    assert quarantined["status"] == diagnostics.STATUS_QUARANTINED
    assert quarantined["quarantine_overlap"] is True
    assert "DATE_IN_QUARANTINE" in quarantined["reason_codes"]

    buffer_sessions = tuple(
        date(2026, 1, 1) + timedelta(days=index) for index in range(60)
    ) + (date(2026, 12, 31),)
    buffer_panel, buffer_session, buffer_isin = _shock_panel(
        prior, -0.04, session_dates=buffer_sessions
    )
    buffered = diagnostics.evaluate_sudden_shock(
        buffer_panel, buffer_session, buffer_isin
    )
    assert buffered["status"] == diagnostics.STATUS_QUARANTINED
    assert buffered["reason_codes"] == [
        "DATE_IN_QUARANTINE",
        "PREREGISTRATION_BUFFER_DATE",
    ]

    pure_buffer_session = date(2026, 12, 31)
    pure_buffer = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=(pure_buffer_session,), bars={}),
        pure_buffer_session,
        buffer_isin,
    )
    assert pure_buffer["status"] == diagnostics.STATUS_EXCLUDED_BY_WINDOW
    assert pure_buffer["reason_codes"] == ["PREREGISTRATION_BUFFER_DATE"]

    overlap_panel, overlap_session, overlap_isin = _shock_panel(
        prior, -0.04, end=date(2027, 1, 4)
    )
    overlap = diagnostics.evaluate_sudden_shock(
        overlap_panel, overlap_session, overlap_isin
    )
    assert overlap["status"] == diagnostics.STATUS_QUARANTINED

    assert diagnostics.forward_window_status(date(2027, 4, 5), [date(2027, 3, 1)]) == {
        "status": "ELIGIBLE",
        "reason_codes": [],
        "session": "2027-04-05",
        "forward_window_eligible": True,
        "half": "FIRST_HALF",
    }
    assert (
        diagnostics.forward_window_status(date(2027, 7, 5), [date(2027, 6, 1)])["half"]
        == "SECOND_HALF"
    )
    assert (
        diagnostics.forward_window_status(date(2027, 1, 5), [date(2026, 12, 30)])[
            "status"
        ]
        == diagnostics.STATUS_QUARANTINED
    )
    assert (
        diagnostics.forward_window_status(date(2027, 1, 5), [date(2026, 12, 23)])[
            "status"
        ]
        == diagnostics.STATUS_EXCLUDED_BY_WINDOW
    )
    assert (
        diagnostics.forward_window_status(date(2026, 12, 30), [date(2026, 11, 1)])[
            "status"
        ]
        == diagnostics.STATUS_QUARANTINED
    )
    assert (
        diagnostics.forward_window_status(date(2027, 12, 31), [date(2027, 12, 1)])[
            "status"
        ]
        == "ELIGIBLE"
    )
    assert (
        diagnostics.forward_window_status(date(2028, 1, 1), [date(2027, 12, 1)])[
            "status"
        ]
        == diagnostics.STATUS_EXCLUDED_BY_WINDOW
    )


def test_persistent_decline_warning_and_complete_trace() -> None:
    panel, session, isin = _persistent_panel()
    result = diagnostics.evaluate_persistent_decline(panel, session, isin)
    assert result["status"] == diagnostics.STATUS_WARNING
    assert result["reason_codes"] == ["PERSISTENT_DECLINE_WARNING"]
    assert result["independent_of"] == "sudden_shock"
    assert result["query_profile_substituted"] is False
    assert result["current_eligible"] is True
    assert result["ten_session_return"] < 0
    assert result["lower_closes"] >= 6
    assert result["intraday_component_log"] < 0
    assert result["overnight_gap_component_log"] == pytest.approx(0.0)
    assert result["in_bottom_decile"] is True
    assert result["peer_count"] == 12
    assert result["peer_rank"] >= 1
    assert result["raw_rank"] == 1
    assert len(result["adjusted_inputs"]) == 11
    assert (
        result["adjusted_inputs"][0]["session"]
        == (session - timedelta(days=10)).isoformat()
    )
    assert result["adjusted_inputs"][-1]["session"] == session.isoformat()
    trace = result["rank_sensitivity"]
    assert len(trace["skipped_sessions"]) == 20
    assert trace["skipped_sessions"][-1] == session.isoformat()
    assert trace["profile_substituted"] is False
    assert trace["peer_count"] == 12
    assert isinstance(trace["slow_rank"], int)
    assert isinstance(trace["fast_rank"], int)


def test_persistent_decline_requires_intraday_and_lower_closes_and_rank() -> None:
    overnight_panel, overnight_session, overnight_isin = _persistent_panel(
        target_behavior="overnight_only"
    )
    overnight = diagnostics.evaluate_persistent_decline(
        overnight_panel, overnight_session, overnight_isin
    )
    assert overnight["status"] == diagnostics.STATUS_NO_WARNING
    assert "OVERNIGHT_GAP_ONLY" in overnight["reason_codes"]

    lower_panel, lower_session, lower_isin = _persistent_panel(
        target_behavior="few_lower"
    )
    lower = diagnostics.evaluate_persistent_decline(
        lower_panel, lower_session, lower_isin
    )
    assert lower["status"] == diagnostics.STATUS_NO_WARNING
    assert "TOO_FEW_LOWER_CLOSES" in lower["reason_codes"]

    not_bottom_panel, not_bottom_session, not_bottom_isin = _persistent_panel(
        target_behavior="decline", drop_peer_count=2
    )
    not_bottom = diagnostics.evaluate_persistent_decline(
        not_bottom_panel, not_bottom_session, not_bottom_isin
    )
    assert not_bottom["status"] == diagnostics.STATUS_NO_WARNING
    assert "ABOVE_BOTTOM_DECILE" in not_bottom["reason_codes"]
    assert not_bottom["in_bottom_decile"] is False


def test_persistent_decline_intraday_sign_excludes_base_day_bar() -> None:
    overnight_panel, overnight_session, overnight_isin = _persistent_panel(
        target_behavior="overnight_only"
    )
    base_session = overnight_panel.sessions[
        overnight_panel.sessions.index(overnight_session) - 10
    ]
    base_bar = overnight_panel.bars[(base_session, overnight_isin)]
    loss_on_base = dict(overnight_panel.bars)
    loss_on_base[(base_session, overnight_isin)] = replace(
        base_bar, adjusted_open=base_bar.adjusted_close * 1.10
    )
    overnight = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=overnight_panel.sessions,
            bars=loss_on_base,
            eligible_peers=overnight_panel.eligible_peers,
        ),
        overnight_session,
        overnight_isin,
    )
    assert overnight["status"] == diagnostics.STATUS_NO_WARNING
    assert "OVERNIGHT_GAP_ONLY" in overnight["reason_codes"]
    assert overnight["intraday_component_log"] == pytest.approx(0.0)
    assert overnight["intraday_component"] == pytest.approx(0.0)

    decline_panel, decline_session, decline_isin = _persistent_panel(
        target_behavior="decline"
    )
    decline_base_session = decline_panel.sessions[
        decline_panel.sessions.index(decline_session) - 10
    ]
    decline_base_bar = decline_panel.bars[(decline_base_session, decline_isin)]
    gain_on_base = dict(decline_panel.bars)
    gain_on_base[(decline_base_session, decline_isin)] = replace(
        decline_base_bar, adjusted_open=decline_base_bar.adjusted_close / 2
    )
    decline = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=decline_panel.sessions,
            bars=gain_on_base,
            eligible_peers=decline_panel.eligible_peers,
        ),
        decline_session,
        decline_isin,
    )
    assert decline["status"] == diagnostics.STATUS_WARNING
    assert decline["reason_codes"] == ["PERSISTENT_DECLINE_WARNING"]
    assert decline["intraday_component_log"] < 0
    assert decline["intraday_component"] == decline["intraday_component_log"]

    first_transition = overnight_panel.sessions[
        overnight_panel.sessions.index(overnight_session) - 9
    ]
    first_bar = overnight_panel.bars[(first_transition, overnight_isin)]
    loss_on_first_transition = dict(overnight_panel.bars)
    loss_on_first_transition[(first_transition, overnight_isin)] = replace(
        first_bar, adjusted_close=first_bar.adjusted_open * 0.999
    )
    first_transition_result = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=overnight_panel.sessions,
            bars=loss_on_first_transition,
            eligible_peers=overnight_panel.eligible_peers,
        ),
        overnight_session,
        overnight_isin,
    )
    assert first_transition_result["status"] == diagnostics.STATUS_WARNING
    assert first_transition_result["intraday_component_log"] < 0


def test_persistent_decline_missing_evidence_and_eligibility_traces() -> None:
    panel, session, isin = _persistent_panel()

    missing_eligibility = diagnostics.Panel(sessions=panel.sessions, bars=panel.bars)
    result = diagnostics.evaluate_persistent_decline(missing_eligibility, session, isin)
    assert result["status"] == diagnostics.STATUS_INSUFFICIENT
    assert result["reason_codes"] == ["ELIGIBILITY_EVIDENCE_MISSING"]

    constituents = panel.eligible_peers[session]
    ineligible_peers = tuple(peer for peer in constituents if peer.isin != isin)
    ineligible = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=panel.bars,
            eligible_peers={session: ineligible_peers},
        ),
        session,
        isin,
    )
    assert ineligible["status"] == diagnostics.STATUS_INELIGIBLE
    assert ineligible["reason_codes"] == ["TARGET_NOT_CURRENTLY_ELIGIBLE"]

    small_peers = tuple(
        peer
        for peer in constituents
        if peer.isin in {isin, *[p.isin for p in constituents[:8]]}
    )
    too_small = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=panel.bars,
            eligible_peers={session: small_peers},
        ),
        session,
        isin,
    )
    assert too_small["status"] == diagnostics.STATUS_INSUFFICIENT
    assert too_small["reason_codes"] == ["PEER_UNIVERSE_TOO_SMALL"]

    missing_bars = dict(panel.bars)
    del missing_bars[(session, constituents[1].isin)]
    peer_missing = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=missing_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert peer_missing["status"] == diagnostics.STATUS_INSUFFICIENT
    assert peer_missing["reason_codes"] == ["MISSING_BAR"]

    stale_bars = dict(panel.bars)
    stale_bars[(panel.sessions[15], constituents[2].isin)] = _bar(
        panel.sessions[15],
        constituents[2].isin,
        open_price=100.0,
        close_price=100.0,
        stale=True,
    )
    history_missing = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=stale_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert history_missing["status"] == diagnostics.STATUS_INSUFFICIENT
    assert history_missing["reason_codes"] == ["RANK_SENSITIVITY_HISTORY_INCOMPLETE"]

    unhealthy_bars = dict(panel.bars)
    unhealthy_bars[(session, isin)] = _bar(
        session,
        isin,
        open_price=100.0,
        close_price=100.0,
        action_status="CONFLICT",
    )
    unhealthy = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=unhealthy_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert unhealthy["status"] == diagnostics.STATUS_INSUFFICIENT
    assert unhealthy["reason_codes"] == ["UNRESOLVED_CORPORATE_ACTION"]

    conflict_bars = dict(panel.bars)
    conflict_bars[(session, isin)] = _bar(
        session,
        isin,
        open_price=100.0,
        close_price=100.0,
        current_eligible=False,
    )
    conflict = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=conflict_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert conflict["reason_codes"] == ["ELIGIBILITY_EVIDENCE_CONFLICT"]


def test_session_evaluation_order_uses_raw_rank_then_isin() -> None:
    session = date(2027, 2, 1)
    bars = {
        (session, "INE000000003"): _bar(
            session, "INE000000003", raw_rank=2, current_eligible=True
        ),
        (session, "INE000000002"): _bar(
            session, "INE000000002", raw_rank=2, current_eligible=True
        ),
        (session, "INE000000001"): _bar(
            session, "INE000000001", raw_rank=1, current_eligible=True
        ),
    }
    peers = (
        diagnostics.Constituent("INE000000003", 2),
        diagnostics.Constituent("INE000000001", 1),
        diagnostics.Constituent("INE000000002", 2),
    )
    panel = diagnostics.Panel(
        sessions=(session,),
        bars=bars,
        eligible_peers={session: peers},
    )
    shock_results = diagnostics.evaluate_sudden_shock_session(panel, session)
    assert [item["isin"] for item in shock_results] == [
        "INE000000001",
        "INE000000002",
        "INE000000003",
    ]
    persistent_results = diagnostics.evaluate_persistent_decline_session(panel, session)
    assert [item["isin"] for item in persistent_results] == [
        "INE000000001",
        "INE000000002",
        "INE000000003",
    ]


def test_warning_lifecycle_causal_refresh_skip_and_no_stacking() -> None:
    sessions = tuple(date(2027, 1, 1) + timedelta(days=index) for index in range(8))
    result = diagnostics.simulate_warning_lifecycle(
        sessions,
        {"AAA": sessions},
        {"AAA": {sessions[1], sessions[3]}},
    )
    rows = result["records_by_issuer"]["AAA"]
    assert len(rows) == 8
    by_index = {sessions[index]: row for index, row in enumerate(rows)}
    assert by_index[sessions[1]]["signal"] is True
    assert by_index[sessions[1]]["warning_active"] is False
    assert by_index[sessions[1]]["refreshed"] is False
    assert by_index[sessions[2]]["warning_active"] is True
    assert by_index[sessions[2]]["first_possible_action"] == "OPEN"
    assert by_index[sessions[3]]["warning_active"] is True
    assert by_index[sessions[3]]["signal"] is True
    assert by_index[sessions[3]]["refreshed"] is True
    assert by_index[sessions[4]]["warning_active"] is True
    assert by_index[sessions[5]]["warning_active"] is True
    assert by_index[sessions[6]]["warning_active"] is False
    assert by_index[sessions[7]]["warning_active"] is False
    assert result["warning_active_issuer_evenings"] == 4
    assert result["signal_issuer_evenings"] == 2
    assert result["no_stacking"] is True
    assert all(row["action_at_signal_close"] == "FORBIDDEN" for row in rows)

    skipped = diagnostics.simulate_warning_lifecycle(
        sessions,
        {"BBB": {sessions[0], sessions[2], sessions[3], sessions[4]}},
        {"BBB": {sessions[0]}},
    )
    skipped_rows = {
        sessions[i]: row for i, row in enumerate(skipped["records_by_issuer"]["BBB"])
    }
    assert skipped_rows[sessions[1]]["skipped_ineligible"] is True
    assert skipped_rows[sessions[1]]["warning_active"] is False
    assert skipped_rows[sessions[2]]["warning_active"] is True
    assert skipped_rows[sessions[3]]["warning_active"] is True
    assert skipped_rows[sessions[4]]["warning_active"] is False


def test_warning_lifecycle_counts_ineligible_supplied_signals_once() -> None:
    sessions = tuple(date(2027, 1, 1) + timedelta(days=index) for index in range(5))
    result = diagnostics.simulate_warning_lifecycle(
        sessions,
        {"AAA": {sessions[0], sessions[2], sessions[4]}},
        {"AAA": {sessions[0], sessions[1], sessions[3]}},
    )
    rows = result["records_by_issuer"]["AAA"]
    by_index = {sessions[index]: row for index, row in enumerate(rows)}
    assert by_index[sessions[0]]["signal"] is True
    assert by_index[sessions[0]]["signal_suppressed"] is False
    assert by_index[sessions[1]]["signal"] is False
    assert by_index[sessions[1]]["signal_suppressed"] is True
    assert by_index[sessions[1]]["skipped_ineligible"] is True
    assert by_index[sessions[2]]["warning_active"] is True
    assert by_index[sessions[3]]["signal"] is False
    assert by_index[sessions[3]]["signal_suppressed"] is True
    assert by_index[sessions[3]]["skipped_ineligible"] is True
    assert result["signal_issuer_evenings"] == 1
    assert result["suppressed_signal_issuer_evenings"] == 2
    assert result["suppressed_signal_issuer_evenings"] == sum(
        bool(row["signal_suppressed"]) for row in rows
    )


def test_warning_lifecycle_suppressed_total_reconciles_boundary_and_gap_overlaps() -> (
    None
):
    boundary_sessions = (
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
    )
    boundary_result = diagnostics.simulate_warning_lifecycle(
        boundary_sessions,
        {"BBB": {boundary_sessions[0]}},
        {"BBB": set(boundary_sessions)},
    )
    boundary_rows = boundary_result["records_by_issuer"]["BBB"]
    boundary_by_session = {row["session"]: row for row in boundary_rows}
    quarantined = boundary_by_session["2026-12-24"]
    assert quarantined["signal_suppressed"] is True
    assert quarantined["skipped_ineligible"] is True
    assert quarantined["boundary_blocked"] is True
    assert quarantined["window_status"] == diagnostics.STATUS_QUARANTINED
    assert quarantined["boundary_reason_codes"] == ["DATE_IN_QUARANTINE"]
    assert boundary_by_session["2026-12-25"]["signal_suppressed"] is True
    assert boundary_result["suppressed_signal_issuer_evenings"] == 2
    assert boundary_result["suppressed_signal_issuer_evenings"] == sum(
        bool(row["signal_suppressed"]) for row in boundary_rows
    )

    gap_sessions = (
        date(2026, 12, 23),
        date(2027, 1, 3),
        date(2027, 1, 4),
    )
    gap_result = diagnostics.simulate_warning_lifecycle(
        gap_sessions,
        {"CCC": {gap_sessions[0], gap_sessions[2]}},
        {"CCC": {gap_sessions[0], gap_sessions[1]}},
    )
    gap_rows = gap_result["records_by_issuer"]["CCC"]
    gap_by_session = {row["session"]: row for row in gap_rows}
    gap_row = gap_by_session["2027-01-03"]
    assert gap_row["signal_suppressed"] is True
    assert gap_row["skipped_ineligible"] is True
    assert gap_row["boundary_blocked"] is True
    assert gap_row["window_status"] == diagnostics.STATUS_QUARANTINED
    assert "DATE_IN_QUARANTINE" in gap_row["boundary_reason_codes"]
    assert "PREREGISTRATION_BUFFER_DATE" in gap_row["boundary_reason_codes"]
    assert "WARNING_NOT_BACKFILLED_ACROSS_GAP" in gap_row["boundary_reason_codes"]
    assert gap_result["suppressed_signal_issuer_evenings"] == 1
    assert gap_result["suppressed_signal_issuer_evenings"] == sum(
        bool(row["signal_suppressed"]) for row in gap_rows
    )

    edge_sessions = (date(2026, 12, 31), date(2028, 1, 3))
    edge_result = diagnostics.simulate_warning_lifecycle(
        edge_sessions,
        {"DDD": set()},
        {"DDD": set(edge_sessions)},
    )
    edge_rows = edge_result["records_by_issuer"]["DDD"]
    edge_by_session = {row["session"]: row for row in edge_rows}
    assert edge_by_session["2026-12-31"]["window_status"] == (
        diagnostics.STATUS_EXCLUDED_BY_WINDOW
    )
    assert edge_by_session["2026-12-31"]["boundary_reason_codes"] == [
        "PREREGISTRATION_BUFFER_DATE"
    ]
    assert edge_by_session["2028-01-03"]["window_status"] == (
        diagnostics.STATUS_EXCLUDED_BY_WINDOW
    )
    assert edge_by_session["2028-01-03"]["boundary_reason_codes"] == [
        "OUTSIDE_FROZEN_FORWARD_WINDOW"
    ]
    assert edge_result["suppressed_signal_issuer_evenings"] == 2
    assert edge_result["suppressed_signal_issuer_evenings"] == sum(
        bool(row["signal_suppressed"]) for row in edge_rows
    )


def test_sample_floor_and_outcome_gate_fail_closed() -> None:
    first = date(2027, 1, 1)
    second = date(2027, 7, 1)
    issuers = [f"INE{index:09d}" for index in range(20)]
    pairs = {
        *(
            (first + timedelta(days=index % 100), issuers[index % 20])
            for index in range(50)
        ),
        *(
            (second + timedelta(days=index % 100), issuers[index % 20])
            for index in range(50)
        ),
    }
    assert len(pairs) == 100
    floor = diagnostics.sample_floor_status(pairs)
    assert floor["status"] == "SAMPLE_FLOOR_MET"
    assert floor["warning_issuer_evenings"] == 100
    assert floor["first_half_evenings"] == 50
    assert floor["second_half_evenings"] == 50
    assert floor["distinct_issuers"] == 20

    insufficient = diagnostics.sample_floor_status(
        {
            (first + timedelta(days=index % 100), issuers[index % 20])
            for index in range(99)
        }
    )
    assert insufficient["status"] == "INSUFFICIENT_SAMPLE"
    assert "TOTAL_WARNING_ISSUER_EVENINGS_BELOW_FLOOR" in insufficient["failures"]

    outside = diagnostics.sample_floor_status(
        {*pairs, (date(2026, 12, 31), "INE999999999")}
    )
    assert outside["status"] == "INSUFFICIENT_SAMPLE"
    assert "OUTSIDE_FROZEN_FORWARD_WINDOW" in outside["failures"]

    blocked = diagnostics.outcome_comparison_gate(
        parity_result={"passed": True, "unexplained_parity_delta": False},
        coverage_report={"status": "OUTCOME_COMPARISON_BLOCKED"},
        sample_floor=floor,
    )
    assert blocked["status"] == "BLOCKED_PREREQUISITES_NOT_MET"
    assert blocked["outcome_comparison_allowed"] is False
    assert "PUBLIC_COVERAGE_PREREQUISITES_NOT_MET" in blocked["reason_codes"]

    missing_parity = diagnostics.outcome_comparison_gate(
        parity_result=None,
        coverage_report={"status": "PREREQUISITES_MET"},
        sample_floor=floor,
    )
    assert "CONTROL_PARITY_NOT_PASSED" in missing_parity["reason_codes"]

    permanently_blocked = diagnostics.outcome_comparison_gate(
        parity_result={"passed": True, "unexplained_parity_delta": False},
        coverage_report={"status": "PREREQUISITES_MET"},
        sample_floor=floor,
    )
    assert permanently_blocked["outcome_comparison_allowed"] is False
    assert permanently_blocked["status"] == "BLOCKED_PREREQUISITES_NOT_MET"
    assert permanently_blocked["permanent_block"] is True
    assert (
        diagnostics.OUTCOME_PERMANENT_BLOCK_REASON
        in permanently_blocked["reason_codes"]
    )


def _valid_observed_controls() -> dict[str, Any]:
    observed = {diagnostics.CONTROL_PROFILE: {}}
    for cost in (25, 50):
        key = str(cost)
        expected = parity_runner.DEFAULT_EXPECTED_CONTROLS[diagnostics.CONTROL_PROFILE][
            key
        ]
        observed[diagnostics.CONTROL_PROFILE][key] = {
            "nav_sha256": expected["nav_sha256"],
            "fills_sha256": expected["fills_sha256"],
            "metrics": copy.deepcopy(diagnostics.EXPECTED_BASELINE_METRICS[key]),
        }
    return observed


def test_control_parity_both_costs_and_fail_closed_deltas() -> None:
    observed = _valid_observed_controls()
    passed = diagnostics.verify_control_parity(observed)
    assert passed["passed"] is True
    assert passed["unexplained_parity_delta"] is False
    assert set(passed["costs"]) == {"25", "50"}
    assert all(passed["costs"][key]["passed"] for key in ("25", "50"))

    changed_hash = copy.deepcopy(observed)
    changed_hash[diagnostics.CONTROL_PROFILE]["25"]["nav_sha256"] = "0" * 64
    bad_hash = diagnostics.verify_control_parity(changed_hash)
    assert bad_hash["passed"] is False
    assert bad_hash["unexplained_parity_delta"] is True
    assert "NAV_SHA256_MISMATCH" in bad_hash["reason_codes"]

    changed_metric = copy.deepcopy(observed)
    changed_metric[diagnostics.CONTROL_PROFILE]["50"]["metrics"]["net_cagr_pct"] += 0.01
    bad_metric = diagnostics.verify_control_parity(changed_metric)
    assert bad_metric["passed"] is False
    assert "METRIC_NET_CAGR_PCT_MISMATCH" in bad_metric["reason_codes"]

    missing_cost = copy.deepcopy(observed)
    del missing_cost[diagnostics.CONTROL_PROFILE]["50"]
    missing = diagnostics.verify_control_parity(missing_cost)
    assert missing["passed"] is False
    assert "MISSING_COST_50_BPS" in missing["reason_codes"]

    missing_metrics = copy.deepcopy(observed)
    del missing_metrics[diagnostics.CONTROL_PROFILE]["25"]["metrics"]
    no_metrics = diagnostics.verify_control_parity(missing_metrics)
    assert no_metrics["passed"] is False
    assert "METRICS_MISSING" in no_metrics["reason_codes"]

    none_result = diagnostics.verify_control_parity(None)
    assert none_result["passed"] is False
    assert none_result["reason_codes"] == ["CONTROL_PARITY_EVIDENCE_MISSING"]

    with pytest.raises(ValueError, match="unsupported control profile"):
        diagnostics.verify_control_parity(observed, profile="OTHER")


def test_committed_public_coverage_and_retained_control_parity_are_blocked() -> None:
    report = diagnostics.assess_public_coverage()
    raw = json.dumps(report, sort_keys=True, allow_nan=False)
    assert report["schema"] == diagnostics.COVERAGE_SCHEMA
    assert report["status"] == "OUTCOME_COMPARISON_BLOCKED"
    assert report["private_data_used"] is False
    assert report["network_used"] is False
    assert report["outcome_comparisons_run"] is False
    assert report["control_parity"]["passed"] is True
    assert report["control_parity"]["scope"] == (
        "RETAINED_PUBLIC_BASELINE_SUMMARY_NOT_FRESH_REPLAY"
    )
    assert report["quarantine_and_forward"]["max_public_session"] == "2026-12-22"
    assert (
        report["quarantine_and_forward"][
            "quarantine_sessions_available_in_public_evidence"
        ]
        is False
    )
    assert (
        report["quarantine_and_forward"][
            "forward_sessions_available_in_public_evidence"
        ]
        is False
    )
    assert report["prerequisites"]["verified_point_in_time_eligible_universe"] is False
    assert report["prerequisites"]["fresh_replay_control_parity_both_costs"] is False
    assert (
        report["quarantine_and_forward"][
            "retrospective_example_and_motivating_cohort_quarantined"
        ]
        is False
    )
    assert (
        report["quarantine_and_forward"]["motivating_cohort_quarantine_fully_enforced"]
        is False
    )
    assert report["quarantine_and_forward"]["quarantine_dates_only"] is True
    assert report["quarantine_and_forward"]["named_issuer_exclusion_enforced"] is False
    quarantine = report["structural_deferrals"]["motivating_cohort_quarantine"]
    assert quarantine["fully_quarantined"] is False
    assert quarantine["required_date_range_start"] == "2026-12-09"
    assert quarantine["required_date_range_end"] == "2026-12-30"
    assert quarantine["implemented_date_range_start"] == "2026-12-24"
    assert quarantine["implemented_date_range_end"] == "2026-12-30"
    assert quarantine["announcement_through_effective_dates_covered"] is False
    assert quarantine["named_issuer_exclusion_enforced"] is False
    persistent = report["structural_deferrals"]["persistent_decline_h1_2027"]
    assert persistent["status"] == diagnostics.STATUS_STRUCTURALLY_DEFERRED
    assert persistent["deferred"] is True
    assert persistent["pass_claimed"] is False
    assert persistent["required_prior_sessions"] == 240
    assert persistent["required_aligned_observations"] == 241
    assert persistent["h1_2027_cases_possible"] is False
    assert persistent["frozen_floor_met_in_h1"] is False
    assert persistent["original_criteria_preserved"] is True
    assert (
        report["structural_deferrals"]["outcome_comparison"][
            "outcome_comparison_allowed"
        ]
        is False
    )
    assert report["quarantine_and_forward"]["quarantine_applies_to"] == [
        "SIGNAL",
        "LOOKBACK",
        "WARNING_HORIZON",
        "OUTCOME_WINDOW",
    ]
    assert (
        report["quarantine_and_forward"]["standalone_fno_launch_knowledge_used"]
        is False
    )
    assert "POINT_IN_TIME_MEMBERSHIP_INCOMPLETE" in report["reason_codes"]
    assert (
        "QUARANTINED_AND_FORWARD_WINDOWS_NOT_AVAILABLE_PUBLICLY"
        in report["reason_codes"]
    )
    assert diagnostics.PERSISTENT_STRUCTURAL_DEFERRAL_REASON in report["reason_codes"]
    assert "MOTIVATING_COHORT_QUARANTINE_INCOMPLETE" in report["reason_codes"]
    assert all(len(value) == 64 for value in report["public_artifacts_sha256"].values())
    assert len(report["public_artifacts_sha256"]) == 8
    for marker in (
        "/home/",
        "krunaldodiya",
        "SwingTradingAIAssistantData",
        ".gemini",
        "antigravity",
    ):
        assert marker not in raw


def test_public_coverage_missing_or_malformed_files_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="public coverage input missing"):
        diagnostics.assess_public_coverage(tmp_path)

    (tmp_path / "historical_data_inventory_2026-12-21.json").write_text(
        "[]", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="public coverage input invalid"):
        diagnostics.assess_public_coverage(tmp_path)


def test_panel_validation_and_cli_sanitization(
    capsys: pytest.CaptureFixture[str],
) -> None:
    session = date(2027, 1, 4)
    with pytest.raises(ValueError, match="sorted"):
        diagnostics.Panel(sessions=(date(2027, 1, 5), session), bars={})
    with pytest.raises(ValueError, match="identity"):
        diagnostics.Panel(
            sessions=(session,),
            bars={(session, "A"): _bar(session, "B")},
        )
    with pytest.raises(ValueError, match="duplicate eligible peer"):
        diagnostics.Panel(
            sessions=(session,),
            bars={},
            eligible_peers={
                session: (
                    diagnostics.Constituent("A", 1),
                    diagnostics.Constituent("A", 2),
                )
            },
        )

    assert diagnostics.main([]) == 0
    output = capsys.readouterr().out
    parsed = json.loads(output)
    assert parsed["status"] == "OUTCOME_COMPARISON_BLOCKED"
    assert "/home/" not in output
    assert math.isfinite(1.0)


def test_calendar_and_session_gates_fail_closed() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    shock_panel, shock_session, shock_isin = _shock_panel(prior, -0.04)
    unverified_shock = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(
            sessions=shock_panel.sessions,
            bars=shock_panel.bars,
            calendar_verified=False,
        ),
        shock_session,
        shock_isin,
    )
    assert unverified_shock["status"] == diagnostics.STATUS_INSUFFICIENT
    assert unverified_shock["reason_codes"] == ["CALENDAR_UNVERIFIED"]
    missing_calendar_shock = diagnostics.evaluate_sudden_shock(
        shock_panel, date(2025, 7, 1), shock_isin
    )
    assert missing_calendar_shock["reason_codes"] == [
        "SESSION_NOT_IN_VERIFIED_CALENDAR"
    ]

    decline_panel, decline_session, decline_isin = _persistent_panel()
    unverified_decline = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=decline_panel.sessions,
            bars=decline_panel.bars,
            calendar_verified=False,
        ),
        decline_session,
        decline_isin,
    )
    assert unverified_decline["status"] == diagnostics.STATUS_INSUFFICIENT
    assert unverified_decline["reason_codes"] == ["CALENDAR_UNVERIFIED"]
    missing_calendar_decline = diagnostics.evaluate_persistent_decline(
        decline_panel, date(2025, 12, 1), decline_isin
    )
    assert missing_calendar_decline["reason_codes"] == [
        "SESSION_NOT_IN_VERIFIED_CALENDAR"
    ]


def test_sudden_shock_eligibility_gates_fail_closed() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    panel, session, isin = _shock_panel(prior, -0.04)

    ineligible_bars = dict(panel.bars)
    ineligible_bars[(session, isin)] = _bar(
        session, isin, open_price=100.0, close_price=96.0, current_eligible=False
    )
    ineligible = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=panel.sessions, bars=ineligible_bars),
        session,
        isin,
    )
    assert ineligible["status"] == diagnostics.STATUS_INELIGIBLE
    assert ineligible["reason_codes"] == ["TARGET_NOT_CURRENTLY_ELIGIBLE"]
    assert ineligible["current_eligible"] is False

    unknown_bars = dict(panel.bars)
    unknown_bars[(session, isin)] = _bar(
        session, isin, open_price=100.0, close_price=96.0, current_eligible=None
    )
    missing = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=panel.sessions, bars=unknown_bars),
        session,
        isin,
    )
    assert missing["status"] == diagnostics.STATUS_INSUFFICIENT
    assert missing["reason_codes"] == ["ELIGIBILITY_EVIDENCE_MISSING"]

    conflict = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=panel.bars,
            eligible_peers={session: (diagnostics.Constituent("INE999999999", 1),)},
        ),
        session,
        isin,
    )
    assert conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert conflict["reason_codes"] == ["ELIGIBILITY_EVIDENCE_CONFLICT"]


def test_motivating_quarantine_dates_and_horizon_are_excluded() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    for excluded, status, reason in (
        (date(2026, 12, 29), diagnostics.STATUS_QUARANTINED, "DATE_IN_QUARANTINE"),
        (date(2026, 12, 30), diagnostics.STATUS_QUARANTINED, "DATE_IN_QUARANTINE"),
        (
            date(2026, 12, 31),
            diagnostics.STATUS_QUARANTINED,
            "PREREGISTRATION_BUFFER_DATE",
        ),
    ):
        if excluded == date(2026, 12, 31):
            buffer_sessions = tuple(
                date(2026, 1, 1) + timedelta(days=index) for index in range(60)
            ) + (excluded,)
            panel, session, isin = _shock_panel(
                prior, -0.04, session_dates=buffer_sessions
            )
            decline_sessions = tuple(
                date(2025, 1, 1) + timedelta(days=index) for index in range(259)
            ) + (excluded,)
            decline_panel, decline_session, decline_isin = _persistent_panel(
                target_index=259, session_dates=decline_sessions
            )
        else:
            panel, session, isin = _shock_panel(prior, -0.04, end=excluded)
            decline_panel, decline_session, decline_isin = _persistent_panel(
                end=excluded, target_index=259
            )
        shock = diagnostics.evaluate_sudden_shock(panel, session, isin)
        assert shock["status"] == status
        assert reason in shock["reason_codes"]
        decline = diagnostics.evaluate_persistent_decline(
            decline_panel, decline_session, decline_isin
        )
        assert decline["status"] == status
        assert reason in decline["reason_codes"]

    isin = "INE000000001"
    prior_dates = tuple(date(2026, 9, 1) + timedelta(days=index) for index in range(60))
    sessions = (
        *prior_dates,
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
    )
    bars = {}
    for index, session in enumerate(sessions[:60]):
        rate = prior[index]
        bars[(session, isin)] = _bar(
            session, isin, open_price=100.0, close_price=100.0 * (1.0 + rate)
        )
    for session in sessions[60:]:
        bars[(session, isin)] = _bar(session, isin, open_price=100.0, close_price=96.0)
    horizon_panel = diagnostics.Panel(sessions=sessions, bars=bars)
    horizon = diagnostics.evaluate_sudden_shock(horizon_panel, date(2026, 12, 23), isin)
    assert horizon["status"] == diagnostics.STATUS_QUARANTINED
    assert "DATE_IN_QUARANTINE" in horizon["reason_codes"]
    assert "WARNING_HORIZON_OVERLAPS_EXCLUDED_WINDOW" in horizon["reason_codes"]
    assert horizon["horizon_sessions"] == ["2026-12-24", "2026-12-25"]

    horizon_forward = diagnostics.forward_window_status(
        date(2027, 1, 5),
        [date(2027, 1, 1)],
        horizon_sessions=[date(2026, 12, 31)],
    )
    assert horizon_forward["status"] == diagnostics.STATUS_EXCLUDED_BY_WINDOW
    assert horizon_forward["reason_codes"] == ["PREREGISTRATION_BUFFER_DATE"]


def test_persistent_decline_peer_eligibility_gates_fail_closed() -> None:
    panel, session, isin = _persistent_panel()
    constituents = panel.eligible_peers[session]

    peer_conflict_bars = dict(panel.bars)
    peer_conflict_bars[(session, constituents[1].isin)] = _bar(
        session,
        constituents[1].isin,
        open_price=100.0,
        close_price=100.0,
        current_eligible=False,
    )
    peer_conflict = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=peer_conflict_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert peer_conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert peer_conflict["reason_codes"] == ["ELIGIBILITY_EVIDENCE_CONFLICT"]

    peer_unknown_bars = dict(panel.bars)
    peer_unknown_bars[(session, constituents[2].isin)] = _bar(
        session,
        constituents[2].isin,
        open_price=100.0,
        close_price=100.0,
        current_eligible=None,
    )
    peer_unknown = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=peer_unknown_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert peer_unknown["status"] == diagnostics.STATUS_INSUFFICIENT
    assert peer_unknown["reason_codes"] == ["ELIGIBILITY_EVIDENCE_MISSING"]

    target_unknown_bars = dict(panel.bars)
    target_unknown_bars[(session, isin)] = _bar(
        session, isin, open_price=100.0, close_price=100.0, current_eligible=None
    )
    target_unknown = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=panel.sessions,
            bars=target_unknown_bars,
            eligible_peers={session: constituents},
        ),
        session,
        isin,
    )
    assert target_unknown["status"] == diagnostics.STATUS_INSUFFICIENT
    assert target_unknown["reason_codes"] == ["ELIGIBILITY_EVIDENCE_MISSING"]


def test_public_coverage_missing_reference_parity_anchor_fails_closed(
    tmp_path: Path,
) -> None:
    root = Path(__file__).resolve().parents[2] / "research" / "rotation_challenger"
    names = [
        "historical_data_inventory_2026-12-21.json",
        "historical_membership_ledger_2026-12-25.json",
        "historical_corporate_action_evidence_2026-12-25.json",
        "historical_corporate_action_gaps_2026-12-25.json",
        "historical_security_identity_gaps_2026-12-25.json",
        "historical_data_coverage_matrix_2026-12-21.csv",
        "stock_selection_research_v1.json",
    ]
    for name in names:
        (tmp_path / name).symlink_to(root / name)
    with pytest.raises(ValueError, match="reference_parity_runner.py"):
        diagnostics.assess_public_coverage(tmp_path)


def test_persistent_decline_bottom_decile_cutoff_ties_qualify() -> None:
    base = date(2025, 1, 1)
    sessions = tuple(base + timedelta(days=index) for index in range(260))
    target_index = 250
    target = "INE000000001"
    peer_drop = "INE000000002"
    peer_tie = "INE000000003"
    flat_peers = [f"INE{index:09d}" for index in range(4, 21)]
    isins = [target, peer_drop, peer_tie, *flat_peers]
    target_window_start = target_index - 10

    def _build_panel(target_drop_per_step: float) -> diagnostics.Panel:
        bars: dict[tuple[date, str], diagnostics.Bar] = {}
        for isin in isins:
            close = 100.0
            for index, session in enumerate(sessions):
                if index <= target_window_start:
                    open_price = 100.0
                    close = 100.0
                elif index <= target_index:
                    open_price = close
                    if isin == target:
                        close = open_price * (1.0 - target_drop_per_step)
                    elif isin == peer_drop:
                        close = open_price * 0.99
                    elif isin == peer_tie:
                        close = open_price * 0.995
                    else:
                        close = open_price
                else:
                    open_price = close
                bars[(session, isin)] = _bar(
                    session,
                    isin,
                    open_price=open_price,
                    close_price=close,
                    raw_rank=isins.index(isin) + 1,
                    current_eligible=True,
                )
        constituents = tuple(
            diagnostics.Constituent(isin=isin, raw_rank=index + 1)
            for index, isin in enumerate(isins)
        )
        return diagnostics.Panel(
            sessions=sessions,
            bars=bars,
            eligible_peers={sessions[target_index]: constituents},
        )

    # Target ties the cutoff at the second-smallest return; drop peer is lower.
    tied_panel = _build_panel(0.005)
    tied = diagnostics.evaluate_persistent_decline(
        tied_panel, sessions[target_index], target
    )
    assert tied["peer_count"] == 20
    assert tied["bottom_decile_cutoff_rank"] == 2
    assert tied["in_bottom_decile"] is True
    assert tied["status"] == diagnostics.STATUS_WARNING
    assert tied["overnight_gap_component"] == tied["overnight_gap_component_log"]
    assert tied["intraday_component"] == tied["intraday_component_log"]

    # Target returns -4.5%, strictly above the -5% cutoff, so no warning.
    above_panel = _build_panel(0.0045)
    above = diagnostics.evaluate_persistent_decline(
        above_panel, sessions[target_index], target
    )
    assert above["in_bottom_decile"] is False
    assert above["status"] == diagnostics.STATUS_NO_WARNING
    assert "ABOVE_BOTTOM_DECILE" in above["reason_codes"]


def test_outcome_gate_reason_codes_sample_floor_and_identity_fail_closed() -> None:
    floor = {
        "schema": diagnostics.SAMPLE_FLOOR_SCHEMA,
        "status": "SAMPLE_FLOOR_MET",
        "warning_issuer_evenings": 100,
        "first_half_evenings": 50,
        "second_half_evenings": 50,
        "distinct_issuers": 20,
        "outside_frozen_window": [],
        "failures": [],
        "floors": {
            "total": 100,
            "per_half": 30,
            "distinct_issuers": 20,
        },
    }
    blocked = diagnostics.outcome_comparison_gate(
        parity_result={
            "passed": True,
            "unexplained_parity_delta": False,
            "reason_codes": ["SOME_UNEXPLAINED_REASON"],
        },
        coverage_report={"status": "PREREQUISITES_MET"},
        sample_floor=floor,
    )
    assert blocked["status"] == "BLOCKED_PREREQUISITES_NOT_MET"
    assert "CONTROL_PARITY_REASON_CODES_PRESENT" in blocked["reason_codes"]

    with pytest.raises(ValueError, match="warning issuer-evenings"):
        diagnostics.sample_floor_status([(date(2027, 1, 1), "")])
    with pytest.raises(ValueError, match="symbol/ISIN conflict"):
        diagnostics.Panel(
            sessions=(date(2027, 1, 4),),
            bars={
                (date(2027, 1, 4), "INE1"): _bar(
                    date(2027, 1, 4), "INE1", symbol="SAME"
                ),
                (date(2027, 1, 4), "INE2"): _bar(
                    date(2027, 1, 4), "INE2", symbol="SAME"
                ),
            },
        )


def test_warning_horizons_actual_eligible_skip_quarantine_and_forward_boundary() -> (
    None
):
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    prior_dates = tuple(date(2026, 1, 1) + timedelta(days=index) for index in range(60))
    sessions = (
        *prior_dates,
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
    )
    isin = "INE000000001"
    bars: dict[tuple[date, str], diagnostics.Bar] = {}
    for index, session in enumerate(prior_dates):
        rate = prior[index]
        bars[(session, isin)] = _bar(
            session,
            isin,
            open_price=100.0,
            close_price=100.0 * (1.0 + rate),
        )
    bars[(date(2026, 12, 21), isin)] = _bar(
        date(2026, 12, 21), isin, open_price=100.0, close_price=94.0
    )
    bars[(date(2026, 12, 22), isin)] = _bar(
        date(2026, 12, 22),
        isin,
        open_price=100.0,
        close_price=96.0,
        current_eligible=False,
    )
    for session in (date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 25)):
        bars[(session, isin)] = _bar(session, isin, open_price=100.0, close_price=96.0)
    panel = diagnostics.Panel(sessions=sessions, bars=bars)
    shock = diagnostics.evaluate_sudden_shock(panel, date(2026, 12, 21), isin)
    assert shock["status"] == diagnostics.STATUS_QUARANTINED
    assert shock["quarantine_overlap"] is True
    assert shock["horizon_sessions"] == ["2026-12-23", "2026-12-24"]
    assert shock["skipped_horizon_sessions"] == [
        {
            "session": "2026-12-22",
            "isin": isin,
            "reason": "TARGET_NOT_CURRENTLY_ELIGIBLE",
        }
    ]
    assert "DATE_IN_QUARANTINE" in shock["reason_codes"]
    assert "WARNING_HORIZON_OVERLAPS_EXCLUDED_WINDOW" in shock["reason_codes"]

    # A live signal at t uses only observations through t; the full offline
    # observation is excluded because its future eligible horizon crosses embargo.
    live_panel = diagnostics.Panel(sessions=sessions[:61], bars=bars)
    live = diagnostics.evaluate_sudden_shock(live_panel, date(2026, 12, 21), isin)
    assert live["status"] == diagnostics.STATUS_WARNING
    assert "horizon_sessions" not in live

    # Missing (not merely ineligible) Dec22 is also skipped as a gap.
    missing_bars = dict(bars)
    del missing_bars[(date(2026, 12, 22), isin)]
    missing_panel = diagnostics.Panel(sessions=sessions, bars=missing_bars)
    missing_shock = diagnostics.evaluate_sudden_shock(
        missing_panel, date(2026, 12, 21), isin
    )
    assert missing_shock["status"] == diagnostics.STATUS_QUARANTINED
    assert missing_shock["skipped_horizon_sessions"][0]["reason"] == "MISSING_BAR"
    assert missing_shock["horizon_sessions"] == ["2026-12-23", "2026-12-24"]

    # Persistent-decline Dec23 has actual eligible horizon Dec24/Dec25.
    decline_sessions = tuple(
        date(2026, 12, 23) - timedelta(days=240 - index) for index in range(243)
    )
    decline_panel, decline_session, decline_isin = _persistent_panel(
        session_dates=decline_sessions, target_index=240
    )
    decline = diagnostics.evaluate_persistent_decline(
        decline_panel, decline_session, decline_isin
    )
    assert decline_session == date(2026, 12, 23)
    assert decline["status"] == diagnostics.STATUS_QUARANTINED
    assert decline["quarantine_overlap"] is True
    assert decline["horizon_sessions"] == ["2026-12-24", "2026-12-25"]
    assert "DATE_IN_QUARANTINE" in decline["reason_codes"]

    # Forward end boundary applies to actual eligible warning horizons too.
    forward_prior = tuple(
        date(2027, 12, 30) - timedelta(days=60 - index) for index in range(60)
    )
    forward_session = date(2027, 12, 30)
    forward_sessions = (
        *forward_prior,
        forward_session,
        date(2027, 12, 31),
        date(2028, 1, 3),
    )
    forward_bars: dict[tuple[date, str], diagnostics.Bar] = {}
    for index, session in enumerate(forward_prior):
        rate = prior[index]
        forward_bars[(session, isin)] = _bar(
            session, isin, open_price=100.0, close_price=100.0 * (1.0 + rate)
        )
    forward_bars[(forward_session, isin)] = _bar(
        forward_session, isin, open_price=100.0, close_price=94.0
    )
    forward_bars[(date(2027, 12, 31), isin)] = _bar(
        date(2027, 12, 31), isin, open_price=100.0, close_price=96.0
    )
    forward_bars[(date(2028, 1, 3), isin)] = _bar(
        date(2028, 1, 3), isin, open_price=100.0, close_price=96.0
    )
    forward_shock = diagnostics.evaluate_sudden_shock(
        diagnostics.Panel(sessions=forward_sessions, bars=forward_bars),
        forward_session,
        isin,
    )
    assert forward_shock["status"] == diagnostics.STATUS_EXCLUDED_BY_WINDOW
    assert forward_shock["horizon_sessions"] == ["2027-12-31", "2028-01-03"]
    assert "OUTSIDE_FROZEN_FORWARD_WINDOW" in forward_shock["reason_codes"]
    horizon_forward = diagnostics.forward_window_status(
        forward_session,
        [forward_prior[-1]],
        horizon_sessions=[date(2027, 12, 31), date(2028, 1, 3)],
    )
    assert horizon_forward["status"] == diagnostics.STATUS_EXCLUDED_BY_WINDOW
    assert "OUTSIDE_FROZEN_FORWARD_WINDOW" in horizon_forward["reason_codes"]
    horizon_quarantine = diagnostics.forward_window_status(
        date(2027, 1, 5),
        [date(2026, 12, 23)],
        horizon_sessions=[date(2026, 12, 24)],
    )
    assert horizon_quarantine["status"] == diagnostics.STATUS_QUARANTINED


def test_warning_lifecycle_forbids_boundary_dates_and_never_backfills_gaps() -> None:
    sessions = (
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
    )
    result = diagnostics.simulate_warning_lifecycle(
        sessions,
        {"AAA": {sessions[0], sessions[2], sessions[3], sessions[4]}},
        {"AAA": {sessions[0]}},
    )
    rows = {row["session"]: row for row in result["records_by_issuer"]["AAA"]}
    assert rows["2026-12-21"]["signal"] is True
    assert rows["2026-12-21"]["warning_active"] is False
    assert rows["2026-12-22"]["skipped_ineligible"] is True
    assert rows["2026-12-22"]["warning_active"] is False
    assert rows["2026-12-23"]["warning_active"] is True
    assert rows["2026-12-23"]["first_possible_action"] == "OPEN"
    assert rows["2026-12-24"]["warning_active"] is False
    assert rows["2026-12-24"]["boundary_blocked"] is True
    assert rows["2026-12-24"]["window_status"] == diagnostics.STATUS_QUARANTINED
    assert "DATE_IN_QUARANTINE" in rows["2026-12-24"]["boundary_reason_codes"]
    assert rows["2026-12-25"]["warning_active"] is False
    assert result["boundary_blocked_issuer_evenings"] == 2

    persistent_sessions = (date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 25))
    persistent_result = diagnostics.simulate_warning_lifecycle(
        persistent_sessions,
        {"PPP": set(persistent_sessions)},
        {"PPP": {persistent_sessions[0]}},
    )
    persistent_rows = {
        row["session"]: row for row in persistent_result["records_by_issuer"]["PPP"]
    }
    assert persistent_rows["2026-12-23"]["signal"] is True
    assert persistent_rows["2026-12-23"]["warning_active"] is False
    assert persistent_rows["2026-12-24"]["warning_active"] is False
    assert persistent_rows["2026-12-24"]["boundary_blocked"] is True
    assert persistent_rows["2026-12-25"]["warning_active"] is False
    assert persistent_rows["2026-12-25"]["boundary_blocked"] is True
    assert persistent_result["warning_active_issuer_evenings"] == 0

    gap_sessions = (
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2027, 1, 3),
    )
    gap_result = diagnostics.simulate_warning_lifecycle(
        gap_sessions,
        {"GAP": {gap_sessions[0], gap_sessions[2], gap_sessions[3]}},
        {"GAP": {gap_sessions[0]}},
    )
    gap_rows = {row["session"]: row for row in gap_result["records_by_issuer"]["GAP"]}
    assert gap_rows["2026-12-23"]["warning_active"] is True
    assert gap_rows["2027-01-03"]["warning_active"] is False
    assert gap_rows["2027-01-03"]["boundary_blocked"] is True
    assert (
        "WARNING_NOT_BACKFILLED_ACROSS_GAP"
        in gap_rows["2027-01-03"]["boundary_reason_codes"]
    )

    forward_sessions = (
        date(2027, 12, 30),
        date(2027, 12, 31),
        date(2028, 1, 3),
    )
    forward_result = diagnostics.simulate_warning_lifecycle(
        forward_sessions,
        {"FWD": set(forward_sessions)},
        {"FWD": {forward_sessions[0]}},
    )
    forward_rows = {
        row["session"]: row for row in forward_result["records_by_issuer"]["FWD"]
    }
    assert forward_rows["2027-12-31"]["warning_active"] is True
    assert forward_rows["2028-01-03"]["warning_active"] is False
    assert forward_rows["2028-01-03"]["window_status"] == (
        diagnostics.STATUS_EXCLUDED_BY_WINDOW
    )


def test_outcome_gate_permanently_blocks_retained_parity_and_zero_samples() -> None:
    report = diagnostics.assess_public_coverage()
    zero_floor = {
        "schema": diagnostics.SAMPLE_FLOOR_SCHEMA,
        "status": "SAMPLE_FLOOR_MET",
        "warning_issuer_evenings": 0,
        "first_half_evenings": 0,
        "second_half_evenings": 0,
        "distinct_issuers": 0,
        "outside_frozen_window": [],
        "failures": [],
    }
    gate = diagnostics.outcome_comparison_gate(
        parity_result=report["control_parity"],
        coverage_report=report,
        sample_floor=zero_floor,
    )
    assert gate["status"] == "BLOCKED_PREREQUISITES_NOT_MET"
    assert gate["outcome_comparison_allowed"] is False
    assert gate["permanent_block"] is True
    assert diagnostics.OUTCOME_PERMANENT_BLOCK_REASON in gate["reason_codes"]
    assert diagnostics.PERSISTENT_STRUCTURAL_DEFERRAL_REASON in gate["reason_codes"]
    assert "RETAINED_CONTROL_PARITY_NOT_FRESH_REPLAY" in gate["reason_codes"]
    assert "PUBLIC_COVERAGE_PREREQUISITES_NOT_MET" in gate["reason_codes"]
    assert "SAMPLE_FLOOR_NOT_MET" in gate["reason_codes"]

    fake_complete = diagnostics.outcome_comparison_gate(
        parity_result={
            "passed": True,
            "unexplained_parity_delta": False,
            "reason_codes": [],
            "fresh_replay": True,
        },
        coverage_report={
            "status": "PREREQUISITES_MET",
            "prerequisites": {"all": True},
            "outcome_comparisons_run": False,
        },
        sample_floor={
            "status": "SAMPLE_FLOOR_MET",
            "warning_issuer_evenings": 100,
            "first_half_evenings": 50,
            "second_half_evenings": 50,
            "distinct_issuers": 20,
            "outside_frozen_window": [],
            "failures": [],
        },
    )
    assert fake_complete["status"] == "BLOCKED_PREREQUISITES_NOT_MET"
    assert fake_complete["outcome_comparison_allowed"] is False
    assert diagnostics.OUTCOME_PERMANENT_BLOCK_REASON in fake_complete["reason_codes"]
    assert (
        diagnostics.PERSISTENT_STRUCTURAL_DEFERRAL_REASON
        in (fake_complete["reason_codes"])
    )

    deferral = diagnostics.structural_deferral_status()
    persistent = deferral["persistent_decline_h1_2027"]
    assert persistent["status"] == diagnostics.STATUS_STRUCTURALLY_DEFERRED
    assert persistent["sample_floor_status"] == "INSUFFICIENT_SAMPLE"
    assert persistent["pass_claimed"] is False
    assert persistent["original_criteria_preserved"] is True


def test_session_paths_explicit_missing_bars_and_identity_conflicts_both_signals() -> (
    None
):
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    panel, session, isin = _shock_panel(prior, -0.04)
    missing_isin = "INE000000002"
    peers = (
        diagnostics.Constituent(isin, raw_rank=1, symbol=isin),
        diagnostics.Constituent(missing_isin, raw_rank=2, symbol=missing_isin),
    )
    session_panel = diagnostics.Panel(
        sessions=panel.sessions,
        bars=panel.bars,
        eligible_peers={session: peers},
    )
    results = {
        item["isin"]: item
        for item in diagnostics.evaluate_sudden_shock_session(session_panel, session)
    }
    assert set(results) == {isin, missing_isin}
    missing = results[missing_isin]
    assert missing["status"] == diagnostics.STATUS_INSUFFICIENT
    assert missing["reason_codes"] == ["MISSING_BAR"]
    assert missing["missing_evidence"] == [
        {"session": session.isoformat(), "reason": "MISSING_BAR"}
    ]

    confirm_symbol = diagnostics.Panel(
        sessions=panel.sessions,
        bars=panel.bars,
        eligible_peers={
            session: (diagnostics.Constituent(isin, 7, symbol="PEER_SYMBOL"),)
        },
    )
    shock_symbol_conflict = diagnostics.evaluate_sudden_shock(
        confirm_symbol, session, isin
    )
    assert shock_symbol_conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert shock_symbol_conflict["reason_codes"] == [
        diagnostics.IDENTITY_EVIDENCE_CONFLICT
    ]

    decline_panel, decline_session, decline_isin = _persistent_panel()
    decline_missing_bars = dict(decline_panel.bars)
    del decline_missing_bars[(decline_session, decline_isin)]
    decline_missing = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=decline_panel.sessions,
            bars=decline_missing_bars,
            eligible_peers=decline_panel.eligible_peers,
        ),
        decline_session,
        decline_isin,
    )
    assert decline_missing["status"] == diagnostics.STATUS_INSUFFICIENT
    assert decline_missing["reason_codes"] == ["MISSING_BAR"]
    assert decline_missing["missing_evidence"] == [
        {
            "session": decline_session.isoformat(),
            "isin": decline_isin,
            "reason": "MISSING_BAR",
        }
    ]

    conflict_bars = dict(decline_panel.bars)
    conflict_bars[(decline_session, decline_isin)] = _bar(
        decline_session,
        decline_isin,
        open_price=100.0,
        close_price=91.0,
        symbol="OTHER_SYMBOL",
    )
    decline_symbol_conflict = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=decline_panel.sessions,
            bars=conflict_bars,
            eligible_peers=decline_panel.eligible_peers,
        ),
        decline_session,
        decline_isin,
    )
    assert decline_symbol_conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert decline_symbol_conflict["reason_codes"] == [
        diagnostics.IDENTITY_EVIDENCE_CONFLICT
    ]

    peers_constituents = decline_panel.eligible_peers[decline_session]
    peer_conflict_bars = dict(decline_panel.bars)
    other_peer = peers_constituents[1]
    peer_conflict_bars[(decline_session, other_peer.isin)] = _bar(
        decline_session,
        other_peer.isin,
        open_price=100.0,
        close_price=100.0,
        symbol="CONFLICTING_PEER_SYMBOL",
    )
    peer_symbol_conflict = diagnostics.evaluate_persistent_decline(
        diagnostics.Panel(
            sessions=decline_panel.sessions,
            bars=peer_conflict_bars,
            eligible_peers=decline_panel.eligible_peers,
        ),
        decline_session,
        decline_isin,
    )
    assert peer_symbol_conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert peer_symbol_conflict["reason_codes"] == [
        diagnostics.IDENTITY_EVIDENCE_CONFLICT
    ]
    assert any(
        entry.get("isin") == other_peer.isin
        and entry.get("reason") == diagnostics.IDENTITY_EVIDENCE_CONFLICT
        for entry in peer_symbol_conflict["missing_evidence"]
    )


def test_sudden_shock_exact_decimal_threshold_tie_and_near_misses() -> None:
    isin = "INE000000001"
    session = date(2025, 6, 30)
    sessions = tuple(session - timedelta(days=60 - index) for index in range(61))
    prior_prices = [
        (100.0, 95.0),
        (100.0, 95.0),
        (100.0, 97.0),
        *((100.0, 99.9) for _ in range(57)),
    ]
    assert len(prior_prices) == 60

    def _evaluate(open_price: float, close_price: float) -> dict[str, Any]:
        bars: dict[tuple[date, str], diagnostics.Bar] = {}
        for index, prior_session in enumerate(sessions[:-1]):
            prior_open, prior_close = prior_prices[index]
            bars[(prior_session, isin)] = _bar(
                prior_session,
                isin,
                open_price=prior_open,
                close_price=prior_close,
            )
        bars[(sessions[-1], isin)] = _bar(
            sessions[-1],
            isin,
            open_price=open_price,
            close_price=close_price,
        )
        return diagnostics.evaluate_sudden_shock(
            diagnostics.Panel(sessions=sessions, bars=bars),
            sessions[-1],
            isin,
        )

    exact_tie = _evaluate(110.0, 106.70)
    assert exact_tie["status"] == diagnostics.STATUS_WARNING
    assert exact_tie["intraday_return"] == pytest.approx(-0.03)
    assert exact_tie["threshold_third_smallest"] == pytest.approx(-0.03)

    near_miss_above = _evaluate(110.0, 106.71)
    assert near_miss_above["status"] == diagnostics.STATUS_NO_WARNING
    assert near_miss_above["reason_codes"] == ["ABOVE_THIRD_SMALLEST_THRESHOLD"]

    near_miss_below = _evaluate(110.0, 106.69)
    assert near_miss_below["status"] == diagnostics.STATUS_WARNING


def test_omitted_embargo_dates_gate_sparse_lookbacks_and_horizons() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    embargo = (
        diagnostics.QUARANTINE_START,
        diagnostics.QUARANTINE_END,
        diagnostics.PREREGISTRATION_EXCLUDED,
    )

    last_prior = date(2026, 12, 23)
    shock_prior = tuple(last_prior - timedelta(days=59 - index) for index in range(60))
    shock_sessions = (*shock_prior, date(2027, 1, 1))
    assert all(not (embargo[0] <= session <= embargo[2]) for session in shock_sessions)
    shock_panel, shock_session, shock_isin = _shock_panel(
        prior, -0.04, session_dates=shock_sessions
    )
    shock = diagnostics.evaluate_sudden_shock(shock_panel, shock_session, shock_isin)
    assert shock["status"] == diagnostics.STATUS_QUARANTINED
    assert shock["quarantine_overlap"] is True
    assert "DATE_IN_QUARANTINE" in shock["reason_codes"]
    assert "PREREGISTRATION_BUFFER_DATE" in shock["reason_codes"]

    decline_prior = tuple(
        last_prior - timedelta(days=249 - index) for index in range(250)
    )
    decline_sessions = (*decline_prior, date(2027, 1, 1))
    assert all(
        not (embargo[0] <= session <= embargo[2]) for session in decline_sessions
    )
    decline_panel, decline_session, decline_isin = _persistent_panel(
        session_dates=decline_sessions, target_index=250
    )
    decline = diagnostics.evaluate_persistent_decline(
        decline_panel, decline_session, decline_isin
    )
    assert decline["status"] == diagnostics.STATUS_QUARANTINED
    assert decline["quarantine_overlap"] is True
    assert "DATE_IN_QUARANTINE" in decline["reason_codes"]
    assert "PREREGISTRATION_BUFFER_DATE" in decline["reason_codes"]

    signal = date(2026, 12, 23)
    horizon_prior = tuple(signal - timedelta(days=60 - index) for index in range(60))
    base_panel, _, _ = _shock_panel(
        prior, -0.04, session_dates=(*horizon_prior, signal)
    )
    future_sessions = (date(2027, 1, 4), date(2027, 1, 5))
    horizon_bars = dict(base_panel.bars)
    for future_session in future_sessions:
        horizon_bars[(future_session, shock_isin)] = _bar(
            future_session, shock_isin, open_price=100.0, close_price=96.0
        )
    horizon_panel = diagnostics.Panel(
        sessions=(*horizon_prior, signal, *future_sessions),
        bars=horizon_bars,
    )
    horizon = diagnostics.evaluate_sudden_shock(horizon_panel, signal, shock_isin)
    assert horizon["status"] == diagnostics.STATUS_QUARANTINED
    assert "DATE_IN_QUARANTINE" in horizon["reason_codes"]
    assert "WARNING_HORIZON_OVERLAPS_EXCLUDED_WINDOW" in horizon["reason_codes"]


def test_historical_membership_identity_conflicts_reject_both_diagnostics() -> None:
    prior = [-0.05, -0.04, -0.03] + [-0.001] * 57
    shock_panel, shock_session, shock_isin = _shock_panel(prior, -0.04)
    shock_yesterday = shock_panel.sessions[-2]
    shock_conflict_panel = diagnostics.Panel(
        sessions=shock_panel.sessions,
        bars=shock_panel.bars,
        eligible_peers={
            shock_yesterday: (
                diagnostics.Constituent(shock_isin, raw_rank=7, symbol="DIFFERENT"),
            ),
        },
    )
    shock_conflict = diagnostics.evaluate_sudden_shock(
        shock_conflict_panel, shock_session, shock_isin
    )
    assert shock_conflict["status"] == diagnostics.STATUS_INSUFFICIENT
    assert diagnostics.IDENTITY_EVIDENCE_CONFLICT in shock_conflict["reason_codes"]
    assert any(
        entry.get("session") == shock_yesterday.isoformat()
        and entry.get("isin") == shock_isin
        and entry.get("reason") == diagnostics.IDENTITY_EVIDENCE_CONFLICT
        for entry in shock_conflict["missing_evidence"]
    )

    # Dated membership is optional and need not include the issuer continuously;
    # only conflicting dated identity evidence rejects the observation.
    shock_absent_membership = diagnostics.Panel(
        sessions=shock_panel.sessions,
        bars=shock_panel.bars,
        eligible_peers={
            shock_yesterday: (
                diagnostics.Constituent(
                    "INE999999998", raw_rank=1, symbol="INE999999998"
                ),
            ),
        },
    )
    assert (
        diagnostics.evaluate_sudden_shock(
            shock_absent_membership, shock_session, shock_isin
        )["status"]
        == diagnostics.STATUS_WARNING
    )

    decline_panel, decline_session, decline_isin = _persistent_panel()
    constituents = decline_panel.eligible_peers[decline_session]
    other_peer = constituents[1]
    yesterday = decline_panel.sessions[249]
    back_120 = decline_panel.sessions[250 - 120]
    targets = (
        (yesterday, decline_isin, "DIFFERENT_TARGET"),
        (back_120, decline_isin, "DIFFERENT_TARGET_120"),
        (yesterday, other_peer.isin, "DIFFERENT_PEER"),
        (back_120, other_peer.isin, "DIFFERENT_PEER_120"),
    )
    for conflict_session, conflict_isin, symbol in targets:
        peers_by_session = dict(decline_panel.eligible_peers)
        peers_by_session[conflict_session] = (
            diagnostics.Constituent(
                conflict_isin,
                raw_rank=1 if conflict_isin == decline_isin else 2,
                symbol=symbol,
            ),
        )
        conflict = diagnostics.evaluate_persistent_decline(
            diagnostics.Panel(
                sessions=decline_panel.sessions,
                bars=decline_panel.bars,
                eligible_peers=peers_by_session,
            ),
            decline_session,
            decline_isin,
        )
        assert conflict["status"] == diagnostics.STATUS_INSUFFICIENT
        assert diagnostics.IDENTITY_EVIDENCE_CONFLICT in conflict["reason_codes"]
        assert any(
            entry.get("session") == conflict_session.isoformat()
            and entry.get("isin") == conflict_isin
            and entry.get("reason") == diagnostics.IDENTITY_EVIDENCE_CONFLICT
            for entry in conflict["missing_evidence"]
        )

    consistent_membership = dict(decline_panel.eligible_peers)
    consistent_membership[yesterday] = (
        diagnostics.Constituent(decline_isin, raw_rank=1, symbol=decline_isin),
    )
    assert (
        diagnostics.evaluate_persistent_decline(
            diagnostics.Panel(
                sessions=decline_panel.sessions,
                bars=decline_panel.bars,
                eligible_peers=consistent_membership,
            ),
            decline_session,
            decline_isin,
        )["status"]
        == diagnostics.STATUS_WARNING
    )
