import base64
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from math import sqrt
from statistics import stdev
from types import SimpleNamespace
from zipfile import ZipFile

import delivery_session_ledger as simulation_ledger
import delivery_session_plan as planner
import portfolio_research
import portfolio_research as r
import portfolio_research as research
import pytest
from portfolio_research import (
    PAPER_PROFILE,
    PAPER_RISK_PROFILE,
    apply_roster_transitions,
    blended_medium_momentum,
    breadth_recovery_attribution,
    breadth_recovery_weights,
    breadth_review_schedule,
    calendar_review_schedules,
    calibration_forecasts,
    cap_market_volatility_weights,
    capacity_fill_audit,
    check_annual_entries,
    exact_notice_members,
    expanded_selection_attribution,
    fixed_chronological_folds,
    historical_identity_sessions,
    lagged_high_proximity,
    market_volatility_schedule,
    membership_aliases,
    membership_intervals,
    membership_notices,
    membership_panel,
    observe_equity_series_marks,
    official_nifty500_price_responses,
    opposite_open_fills,
    paper_absolute_phase,
    paper_calendar_pair,
    paper_digest,
    paper_followup_action_notices,
    paper_followup_calendar,
    paper_followup_payoff,
    paper_followup_quote,
    paper_forward_actions,
    paper_morning,
    paper_replay_decision,
    paper_risk_tradeoff,
    paper_sleeve_preview,
    paper_warmup_row,
    paper_watch_decision,
    paper_watch_exposure,
    parse_monthly_membership_pdf,
    price_outcome_mark_20,
    published_nifty500_notices,
    rank_with_high_proximity,
    read_paper_replay,
    rebase_timing_feature_actions,
    recovered_roster_eligibility,
    residual_shortlists,
    residual_stock_returns,
    retain_paper_inception,
    retain_paper_replay,
    selection_stage,
    sparse_membership_schedule,
    split_successor_units,
    terminal_unit_fills,
    timing_be_valuation_marks,
    timing_eq_feature_panel,
    timing_review_sleeves,
    unresolved_positions_during_replay,
    verify_archived_constituent_payload,
    verify_pdf_membership_columns,
    volatility_execution_windows,
)
from portfolio_utilization import reconstruct
from practical_gates import compare, return_band
from precommitted import LiquidityBudget, plan, prior_traded_value, simulate
from round_trips import aggregate
from study import w

from swing_trading_ai_assistant.historical_evaluation.bounded_actions import (
    request_url,
    retain,
)
from swing_trading_ai_assistant.historical_evaluation.outcome_evidence_adapter import (
    inspect_actions,
)
from swing_trading_ai_assistant.market_data import corporate_actions as ca
from swing_trading_ai_assistant.market_data import nse_bhavcopy
from swing_trading_ai_assistant.market_data.corporate_actions import (
    CorporateActionSnapshotV1,
)
from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ExpectedSessionSchedule,
    ScheduleClosure,
    ScheduleSession,
    canonical_schedule_bytes,
)


def test_ties_are_symmetric_and_exactly_one_point_is_meaningful():
    control = {"cagr": 16.1, "win_rate_pct": 53.1, "dd": -21.1}
    ties = {"cagr": 15.11, "win_rate_pct": 54.09, "dd": -22.09}
    assert set(compare(ties, control)["comparisons"].values()) == {"tie"}
    boundary = {"cagr": 15.1, "win_rate_pct": 54.1, "dd": -20.1}
    assert compare(boundary, control)["comparisons"] == {
        "cagr": "regresses",
        "win_rate_pct": "improves",
        "dd": "improves",
    }
    assert compare({**ties, "dd": -25.0}, {**control, "dd": -24.5})["status"] == "pass"
    assert compare({**ties, "dd": -25.01}, {**control, "dd": -24.5})["status"] == "fail"
    assert compare({**ties, "win_rate_pct": None}, control)["status"] == "inconclusive"
    assert [return_band(x) for x in (14.99, 15, 24.99, 25, 30, 30.01)] == [
        "below_target",
        "fallback",
        "fallback",
        "primary",
        "primary",
        "above_target",
    ]


def test_signal_close_places_the_exit_at_the_next_open():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(3)]
    series = SimpleNamespace(
        sma50=[95, 95, 95],
        bars=[
            SimpleNamespace(open=opening, close=close)
            for opening, close in [(100, 100), (101, 90), (83, 100)]
        ],
        date_to_idx=dict(zip(days, range(3), strict=True)),
    )
    fills = []
    simulate(
        ({"A": series}, None, None, None, days),
        {0: {"breadth": {"A": 0.1}}},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        exit_below_sma50=True,
    )
    assert [(f[0], f[3], f[5]) for f in fills] == [
        (days[1], "BUY", 101),
        (days[2], "SELL", 83),
    ]


def test_dated_membership_handles_revision_exit_reentry_and_anchor(tmp_path):

    source = "https://www.niftyindices.com/Press_Release/example.pdf"
    first = date(2020, 1, 1)
    days = tuple(first + timedelta(days=n) for n in range(220))
    path = tmp_path / "notices.csv"
    notices = [
        (0, 5, "add", "A"),
        (2, 5, "cancel_add", "A"),
        (10, 20, "remove", "B"),
        (170, 190, "add", "B"),
        (170, 190, "add", "C"),
    ]
    lines = ["index,published,effective,state_change,symbol,source"]
    lines += [
        f"nifty200,{days[published]},{days[effective]},{action},{symbol},{source}"
        for published, effective, action, symbol in notices
    ]
    path.write_text("\n".join(lines))
    events = membership_notices(path)["nifty200"]
    windows, conflicts = membership_intervals(events, days[200], {"A", "B"})
    assert conflicts == [("C", str(days[190]), "post_notice_state_differs")]
    series = {s: SimpleNamespace(date_to_idx=dict.fromkeys(days, 0)) for s in "ABC"}
    panel, blocked, coverage = membership_panel(
        (series, (days,), {}, None, days), {"A", "B"}, {"A", "B"}, days[200], windows
    )
    member = panel[3].snapshot_for
    assert member(days[5]).members == {"A", "B"}
    assert member(days[19]).members == {"A", "B"}
    assert member(days[20]).members == {"A"}
    assert member(days[165]).members == {"A"}
    assert member(days[190]).members == {"A", "B", "C"}
    assert member(days[200]).members == {"A", "B"}
    assert "B" in blocked[days[20]]
    assert sum(row["official_snapshot"] for row in coverage) == 1


def test_membership_entry_block_keeps_exit_at_the_raw_open():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(3)]
    series = SimpleNamespace(
        sma50=[95, 95, 95],
        bars=[
            SimpleNamespace(open=o, close=c)
            for o, c in [(100, 100), (101, 90), (83, 100)]
        ],
        date_to_idx=dict(zip(days, range(3), strict=True)),
    )
    fills = []
    simulate(
        ({"A": series, "B": series}, None, None, None, days),
        {0: {"breadth": {"A": 0.1, "B": 0.1}}},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        exit_below_sma50=True,
        entry_blocked={days[1]: {"B"}, days[2]: {"A"}},
    )
    assert [(f[0], f[2], f[3]) for f in fills] == [
        (days[1], "A", "BUY"),
        (days[2], "A", "SELL"),
    ]


def test_membership_alias_requires_unique_isin_and_consistent_effective_state():

    publication = date(2020, 1, 1)
    date_a = date(2020, 1, 10)
    date_b = date(2020, 6, 15)
    anchored = {"NEW": ("I", "Financials", "EQ"), "NEW_B": ("J", "Energy", "EQ")}
    observed = {"OLD": {"I"}, "OLD_B": {"J"}, "AMBIGUOUS": {"I", "K"}}
    events = {
        ("OLD", date_a, "add"): (publication, "add", "lookup"),
        ("OLD_B", date_b, "remove"): (publication, "remove", "lookup"),
        ("NEW_B", date_b, "add"): (publication, "add", "lookup"),
        ("AMBIGUOUS", date_a, "remove"): (publication, "remove", "lookup"),
    }
    resolved, aliases = membership_aliases(events, anchored, observed)
    assert aliases == {"OLD": "NEW"}
    assert ("NEW", date_a, "add") in resolved
    assert ("OLD_B", date_b, "remove") in resolved
    assert ("AMBIGUOUS", date_a, "remove") in resolved


def test_missing_holding_keeps_quantity_and_sells_only_at_observed_reopen():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(5)]
    series = SimpleNamespace(
        bars=[
            SimpleNamespace(open=o, close=c)
            for o, c in [(100, 100), (101, 102), (61, 65)]
        ],
        date_to_idx={days[0]: 0, days[1]: 1, days[4]: 2},
    )
    fills = []
    curve, *_ = simulate(
        ({"A": series}, None, None, None, days),
        {0: {"breadth": {"A": 0.1}}},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        gap_marks={days[2]: {"A": 0}, days[3]: {"A": 0}},
    )
    assert [(f[0], f[3], f[5]) for f in fills] == [
        (days[1], "BUY", 101),
        (days[4], "SELL", 61),
    ]
    assert curve[3] == curve[4] < curve[5] < curve[0]


def test_historical_identity_uses_only_known_prints_and_invalidates_collisions():

    days = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(6))
    quotes = {
        days[1]: {"OLD": [("I", "EQ")]},
        days[2]: {"RENAMED": [("I", "EQ")]},
        days[3]: {"OLD": [("I", "EQ"), ("II", "BE")]},
        days[4]: {"OLD": [("II", "BE")]},
        days[5]: {"OLD": [("II", "EQ")]},
    }
    identities = historical_identity_sessions(quotes, days)
    assert identities[days[0]][1] == {}
    assert identities[days[2]][1]["OLD"] == "I"
    assert "OLD" not in identities[days[3]][1]
    assert identities[days[4]][1]["OLD"] == "II"
    panel, blocked, _, _ = sparse_membership_schedule(
        ({"I": None, "II": None}, (days,), {}, None, days),
        {"I": "I", "II": "II"},
        {},
        days[0],
        identities,
        [("OLD", days[0], date(2020, 1, 10), True, "notice")],
    )
    assert [panel[3].snapshot_for(day).members for day in days] == [
        set(),
        {"I"},
        {"I"},
        set(),
        set(),
        {"II"},
    ]
    assert blocked[days[4]] == {"I", "II"}


def test_announced_exit_uses_observed_open_without_fabricating_a_tender():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(4)]
    series = SimpleNamespace(
        bars=[
            SimpleNamespace(open=o, close=c)
            for o, c in [(100, 100), (101, 102), (90, 92)]
        ],
        date_to_idx={days[0]: 0, days[1]: 1, days[2]: 2},
    )
    fills = []
    simulate(
        ({"A": series}, None, None, None, days),
        {0: {"breadth": {"A": 0.1}}},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        announced_exits={days[2]: {"A"}},
    )
    assert [(f[0], f[3], f[5]) for f in fills] == [
        (days[1], "BUY", 101),
        (days[2], "SELL", 90),
    ]


def test_annual_audit_counts_entries_in_opening_year_including_carry():

    daily = [
        {"day": "2025-12-31", "new_entries": 1},
        {"day": "2026-01-02", "new_entries": 1},
    ]
    trips = [{"entry": "2025-12-31", "exit": "2026-01-02"}]
    opened = [{"entry": "2026-01-02"}]
    assert check_annual_entries(daily, trips, opened) == {"2025": 1, "2026": 1}
    opened[0]["entry"] = "2025-12-31"
    with pytest.raises(ValueError, match="annual entry count"):
        check_annual_entries(daily, trips, opened)


def test_capacity_uses_prior_only_and_shares_gross_budget():

    days = [date(2020, 1, 1) + timedelta(days=n) for n in range(22)]
    series = SimpleNamespace(
        date_to_idx={day: n for n, day in enumerate(days)},
        bars=[
            SimpleNamespace(close=100, volume=1000 if n < 20 else 50_000)
            for n in range(22)
        ],
    )
    reference = prior_traded_value({"A": series}, days)
    day = days[20]
    assert reference("A", days[19]) == 0
    assert reference("A", day) == 100_000
    book = LiquidityBudget(reference, 0.01)
    assert book.take(day, "A", "BUY", 7, 100) == 7
    assert book.take(day, "A", "SELL", 8, 100) == 3
    assert book.take(day, "A", "BUY", 1, 100) == 0
    assert book.take(days[21], "A", "SELL", 8, 100) == 8


def test_capacity_exit_residual_retries_at_later_observed_opens():

    days = [date(2020, 1, 1) + timedelta(days=n) for n in range(5)]
    series = SimpleNamespace(
        date_to_idx={d: n for n, d in enumerate(days)},
        bars=[SimpleNamespace(open=100, close=100) for _ in days],
    )
    fills = []
    cap = LiquidityBudget(
        lambda _symbol, day: 60_000 if day == days[1] else 30_000, 0.01
    )
    simulate(
        ({"A": series}, None, None, None, days),
        {0: {"breadth": {"A": 0.5}}},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        announced_exits={days[2]: {"A"}},
        liquidity=cap,
    )
    assert [(row[0], row[3], row[4]) for row in fills] == [
        (days[1], "BUY", 6),
        (days[2], "SELL", 3),
        (days[3], "SELL", 3),
    ]


def test_account_participation_audit_aggregates_sleeves_and_both_sides():

    day = date(2024, 1, 2)

    def reference(_symbol, _day):
        return 100_000

    budget = LiquidityBudget(reference, 0.01)
    first = budget.take(day, "A", "SELL", 7, 100)
    second = budget.take(day, "A", "BUY", 7, 100)
    rows = [
        (day, "OPEN", "A", "SELL", first, 100, 0, "0"),
        (day, "OPEN", "A", "BUY", second, 100, 0, "5"),
    ]
    stats = capacity_fill_audit(rows, reference, budget, 1000)
    assert stats["traded_instrument_sessions_multiple_sleeves"] == 1
    assert stats["traded_instrument_sessions_both_sides"] == 1
    assert stats["max_gross_participation_pct"] == pytest.approx(1)
    rows[1] = (day, "OPEN", "A", "BUY", 7, 100, 0, "5")
    with pytest.raises(ValueError, match="aggregate liquidity cap mismatch"):
        capacity_fill_audit(rows, reference, budget, 1400)


def test_whole_share_capacity_keeps_unsettled_fraction_out_of_fills():

    days = [date(2024, 1, 1) + timedelta(days=n) for n in range(5)]
    data = {
        "A": SimpleNamespace(
            date_to_idx={d: n for n, d in enumerate(days)},
            bars=[
                SimpleNamespace(open=100 if i < 2 else 67, close=100 if i < 2 else 67)
                for i in range(len(days))
            ],
        )
    }
    fills, terminal = [], {}
    budget = LiquidityBudget(lambda _symbol, _day: 100_000, 0.01)
    curve, *_ = simulate(
        (data, None, None, None, days),
        {0: {"breadth": {"A": 1}}},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        whole_shares=True,
        capital=320,
        liquidity=budget,
        terminal_state=terminal,
        share_actions={days[2]: {"A": Fraction(3, 2)}},
        announced_exits={days[3]: {"A"}},
    )
    assert [(row[3], row[4]) for row in fills] == [("BUY", 3), ("SELL", 4)]
    assert terminal["0"]["holdings"] == {"A": Fraction(1, 2)}
    assert curve[-1] == pytest.approx(320 - 300 * 1.00125 + 4.5 * 67 * 0.99875)
    _, buys = plan(
        {"A": Fraction(3, 2)},
        1000,
        {"A": 1},
        {"A": 100},
        400,
        0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert buys["A"][0] == 2


def test_archive_reader_uses_only_reference_score_dates(tmp_path, monkeypatch):

    folder = tmp_path / "bhavcopy-raw"
    folder.mkdir()
    for day in ("2014-12-31", "2020-07-13", "2020-07-14"):
        (folder / f"{day}.json").write_text(json.dumps({"session": day, "sha256": day}))
    seen = []

    def read(_, day):
        seen.append(str(day))
        return SimpleNamespace(sha256=str(day), rows=[], invalid_keys=set())

    monkeypatch.setattr(
        portfolio_research.NseBhavcopyProvider, "_read_cached_session", read
    )
    _, accepted, rejected = portfolio_research.archived_prices(
        tmp_path, set(), {"2020-07-14"}
    )
    assert seen == ["2014-12-31", "2020-07-14"]
    assert len(accepted) == 2
    assert rejected == {}


def test_official_monthly_report_requires_date_complete_symbols_and_weights():

    date_header = "    Constituents of CNX 500\n     January 30, 2015\n\n"
    rows = [
        f"CODE{i}    Issuer Ltd.    INDUSTRY    100.00    1000    0.20"
        for i in range(499)
    ]
    wrapped = "          A long issuer name    INDUSTRY   21.00   50   0.20\nLASTCO\n          Ltd."
    publication, names, weight = parse_monthly_membership_pdf(
        date_header + "\n\n".join([*rows, wrapped]),
        2015,
        1,
    )
    assert publication == date(2015, 1, 30)
    assert len(names) == 500 and "LASTCO" in names
    assert weight == pytest.approx(100)
    with pytest.raises(ValueError, match="does not look complete"):
        parse_monthly_membership_pdf(date_header + "\n\n".join(rows[:450]), 2015, 1)
    with pytest.raises(ValueError, match="requested period"):
        parse_monthly_membership_pdf(
            date_header + "\n\n".join([*rows, wrapped]), 2015, 2
        )


def test_monthly_report_recheck_detects_nested_pdfs_and_preserves_receipt(
    tmp_path, monkeypatch
):
    directory = tmp_path / "universe_snapshots" / "official-nifty500-monthly"
    directory.mkdir(parents=True)
    receipt = directory / "2014-02.json"
    receipt.write_text('{"status":"archive_without_nifty500_report"}')
    retained = receipt.read_bytes()
    archive_bytes = io.BytesIO()
    with ZipFile(archive_bytes, "w") as archive:
        archive.writestr("indices_dataFeb2014/cnx500_Feb2014.pdf", b"layout PDF")
        archive.writestr("indices_dataFeb2014/cnx500_Feb2014.csv", b"not a PDF")
        archive.writestr("cnx500_document.pdf/", b"")
    monkeypatch.setattr(
        r.NseBhavcopyProvider,
        "_get",
        lambda *args: SimpleNamespace(
            status_code=200, headers=(), body=archive_bytes.getvalue()
        ),
    )
    monkeypatch.setattr(r, "which", lambda name: name)
    monkeypatch.setattr(
        r.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=b"")
    )
    monkeypatch.setattr(
        r,
        "parse_monthly_membership_pdf",
        lambda *args: (date(2014, 2, 28), ["ABC"], 100),
    )

    assert r.recover_monthly_membership_report(tmp_path, 2014, 2) == "cached"
    assert (
        r.recover_monthly_membership_report(
            tmp_path, 2014, 2, nested_member_recheck=True
        )
        == "full_dated_report"
    )
    assert receipt.read_bytes() == retained
    revised = json.loads((directory / "2014-02.nested-member-v1.json").read_bytes())
    assert revised["archive_member"] == "indices_dataFeb2014/cnx500_Feb2014.pdf"
    assert (
        revised["archive_sha256"]
        == hashlib.sha256(archive_bytes.getvalue()).hexdigest()
    )
    assert (directory / f"{revised['pdf_sha256']}.pdf").read_bytes() == b"layout PDF"
    assert r.load_monthly_membership_reports(tmp_path) == []


def test_later_opposite_notice_cannot_extend_proven_membership_past_cutoff():

    start = date(2019, 1, 10)
    review = date(2019, 5, 20)
    removal = date(2019, 7, 25)
    earlier = {("A", start, "add"): (date(2018, 12, 20), "add", "official")}
    later = {("A", removal, "remove"): (date(2019, 6, 25), "remove", "official")}
    observed = {
        review: ({"A": ("SAME-ISIN", "EQ")}, {}),
        start: ({"A": ("SAME-ISIN", "EQ")}, {}),
    }
    prefix, _ = membership_intervals(earlier, date.max, {})
    hindsight, _ = membership_intervals({**earlier, **later}, date.max, {})
    assert not any(
        member and first <= review < end for _, first, end, member, _ in prefix
    )
    assert any(
        member and first <= review < end and basis == "between_opposite_notices"
        for _, first, end, member, basis in hindsight
    )
    assert exact_notice_members({**earlier, **later}, observed, review, None) == {}
    assert exact_notice_members(earlier, observed, start, None) == {"SAME-ISIN": "add"}
    assert exact_notice_members({**earlier, **later}, observed, start, None) == {
        "SAME-ISIN": "add"
    }


def test_pdf_coordinate_verification_checks_symbols_and_weights_separately():

    bbox = b"""
    <doc><page>
      <word xMin="46" xMax="79" yMin="116" yMax="125">Symbol</word>
      <word xMin="519" xMax="564" yMin="111" yMax="120">Weightage</word>
      <word xMin="555" xMax="568" yMin="140" yMax="149">0.20</word>
      <word xMin="28" xMax="55" yMin="144" yMax="152">RELIANCE</word>
      <word xMin="140" xMax="160" yMin="145" yMax="152">COMPANY</word>
    </page></doc>
    """
    symbols, weights = verify_pdf_membership_columns(bbox)
    assert symbols == ["RELIANCE"]
    assert [float(w) for w in weights] == [0.2]


def test_notice_replay_uses_publication_prefix_even_with_later_rows_retained(tmp_path):

    path = tmp_path / "notices.csv"
    url = "https://www.niftyindices.com/Press_Release/example.pdf"
    earlier = (
        "index,symbol,published,effective,state_change,source\n"
        + f"nifty500,A,2018-12-20,2019-01-10,add,{url}\n"
    )
    path.write_text(earlier)
    reviews = [date(2019, 5, 20), date(2019, 6, 25)]
    original = list(published_nifty500_notices(path, reviews, {}))
    path.write_text(earlier + f"nifty500,A,2019-06-25,2019-07-25,remove,{url}\n")
    later = list(published_nifty500_notices(path, [*reviews, date(2019, 6, 26)], {}))
    assert later[:2] == original
    assert "A" not in later[0][2]
    assert later[-1][2] == {"A": True}


def test_lagged_roster_changes_require_effective_day_and_stable_identity():

    first = date(2024, 1, 5)
    no_session = date(2024, 1, 6)
    next_session = date(2024, 1, 8)
    identity = {
        first: ({"OLD": ("A", "EQ")}, {}),
        next_session: ({"NEW": ("B", "EQ")}, {}),
    }
    events = {
        ("OLD", next_session, "remove"): (first, "remove", "receipt"),
        ("NEW", no_session, "add"): (first, "add", "receipt"),
        ("CANCEL", next_session, "add"): (first, "cancel_add", "receipt"),
    }
    days = sorted(identity)
    assert apply_roster_transitions(
        {"A"}, first, no_session, events, identity, days
    ) == ({"A"}, 1)
    assert apply_roster_transitions(
        {"A"}, first, next_session, events, identity, days
    ) == ({"B"}, 0)


def test_archive_csv_replay_rejects_payload_substitution_and_capture_time_drift():

    body = b""
    digest = "3I42H3S6NNFQ2MSVX7XZKYAYSCX5QBYJ"
    captured = datetime(2024, 2, 7, 23, 39, 33, tzinfo=UTC)
    with pytest.raises(ValueError, match="CDX digest"):
        verify_archived_constituent_payload(
            b"substituted response", digest, captured, "bad"
        )
    with pytest.raises(ValueError, match="replay time"):
        verify_archived_constituent_payload(
            body, digest, captured, "Thu, 08 Feb 2024 01:00:00 GMT"
        )


def test_snapshot_panel_reports_gapped_identity_without_using_old_marks():

    start = date(2014, 1, 1)
    days = [start + timedelta(days=index) for index in range(370)]
    bars = {day: w.DailyBar(day, 100, 101, 99, 100, 1_000_000) for day in days}
    broken = {day: bar for day, bar in bars.items() if day != days[-2]}
    snapshots = {
        "COMPLETE": ("one", "Industry", "EQ"),
        "GAPPED": ("two", "Industry", "EQ"),
    }
    panel, coverage = portfolio_research.build_panel(
        snapshots, {"one": bars, "two": broken}, days
    )
    assert set(panel[0]) == {"COMPLETE"}
    assert coverage[1]["status"] == "gaps_after_first_bar"
    assert coverage[1]["missing_after_first"] == 1


def test_capital_sensitivity_preserves_default_and_reconciles_requested_nav():

    day = date(2026, 1, 1)
    days = [day, day + timedelta(days=1)]
    series = SimpleNamespace(
        bars=[SimpleNamespace(open=100, close=100)] * 2,
        date_to_idx={d: i for i, d in enumerate(days)},
    )
    panel = ({"A": series}, (days, {}), {}, None, days)
    orders = {0: {"breadth": {"A": 0.1}}}
    fills = []
    unchanged, *_ = simulate(panel, orders, "breadth", 0, 25, {})
    larger, *_ = simulate(
        panel, orders, "breadth", 0, 25, {}, capital=625_000, fills=fills
    )
    assert unchanged[0] == 250_000
    assert larger[0] == 625_000
    raw = [
        dict(
            zip(
                (
                    "day",
                    "phase",
                    "symbol",
                    "side",
                    "quantity",
                    "price",
                    "fee",
                    "sleeve",
                ),
                (str(row[0]), *row[1:]),
                strict=True,
            )
        )
        for row in fills
    ]
    ledger = reconstruct(days, panel[0], panel[1], raw, 25, starting_equity=larger[0])
    assert abs(ledger[-1]["nav"] - larger[-1]) <= 0.01


def test_quality_and_combined_use_only_common_evidenced_candidates():
    from portfolio_research import quality_rank_arms  # noqa: PLC0415

    momentum = {f"A{i}": float(i) for i in range(12)}
    sectors = dict.fromkeys(momentum, "industrial")
    facts = {f"A{i}": (1.0 / (i + 1), float(10 - i), -float(i)) for i in range(10)}
    assert quality_rank_arms(momentum, sectors, dict(list(facts.items())[:-1])) is None
    arms = quality_rank_arms(momentum, sectors, facts)
    assert arms is not None and all(
        set(scores) == set(facts) for scores in arms.values()
    )
    assert max(arms["matched_momentum"], key=arms["matched_momentum"].get) == "A9"
    assert max(arms["quality"], key=arms["quality"].get) == "A0"


def test_single_year_quality_keeps_missing_names_at_baseline_momentum():
    from portfolio_research import single_year_quality_rank  # noqa: PLC0415
    from rotation import percentiles  # noqa: PLC0415

    momentum = {f"A{i}": float(i) for i in range(20)}
    roe = {f"A{i}": float(10 - i) for i in range(10)}
    assert (
        single_year_quality_rank(
            momentum, {name: roe[name] for name in sorted(roe)[:9]}
        )
        is None
    )
    ranked = single_year_quality_rank(momentum, roe)
    baseline = percentiles(momentum)
    assert ranked.keys() == baseline.keys()
    assert all(ranked[name] == baseline[name] for name in baseline.keys() - roe.keys())
    assert ranked["A0"] - baseline["A0"] == 0.1
    assert abs(ranked["A9"] - baseline["A9"] + 0.1) < 1e-12


def test_market_volatility_uses_twenty_observed_returns_and_no_future_close():

    days = [date(2020, 1, 1) + timedelta(days=2 * i) for i in range(24)]
    quotes = {day: 100 if i % 2 else 101 for i, day in enumerate(days)}
    schedule = market_volatility_schedule(days, quotes)
    expected = sqrt(252) * stdev(
        quotes[b] / quotes[a] - 1 for a, b in zip(days[:20], days[1:21], strict=True)
    )
    assert all(schedule[day] is None for day in days[:20])
    assert schedule[days[20]] == pytest.approx(expected)
    new_quotes = {**quotes, days[-1]: 1}
    assert (
        list(market_volatility_schedule(days, new_quotes).values())[:-1]
        == list(schedule.values())[:-1]
    )
    del new_quotes[days[5]]
    with pytest.raises(ValueError, match="real positive"):
        market_volatility_schedule(days, new_quotes)


def test_market_volatility_cap_preserves_rank_and_existing_breadth_budget():

    full = {"Z": 0.4, "A": 0.4}
    half = {"Z": 0.25, "A": 0.25}
    assert cap_market_volatility_weights(full, None) is full
    assert cap_market_volatility_weights(full, 0.25) is full
    assert cap_market_volatility_weights(half, 0.50) is half
    result = cap_market_volatility_weights(full, 0.2501)
    assert list(result) == ["Z", "A"]
    assert result == half
    assert full == {"Z": 0.4, "A": 0.4}


def test_market_volatility_attribution_uses_prior_close_and_deduplicates_rebounds():

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(22)]
    schedule = dict.fromkeys(days, 0.1)
    schedule[days[0]] = None
    schedule[days[1]] = schedule[days[6]] = 0.30
    risk, rebounds = volatility_execution_windows(days, schedule)
    assert risk[days[1]] == "warmup"
    assert risk[days[2]] == risk[days[7]] == "elevated"
    assert risk[days[3]] == risk[days[8]] == "ordinary"
    assert rebounds == set(days[3:18])


@pytest.mark.parametrize("bad_factor", [False, True])
def test_irctc_successor_requires_one_old_unit_split_and_official_eq_prints(
    monkeypatch, tmp_path, bad_factor
):

    prior, split, transition = (date(2021, 10, day) for day in (27, 28, 29))
    old, new = "INE335Y01012", "INE335Y01020"
    records = {
        prior: (old, "4130.15"),
        split: (old, "913.5"),
        transition: (new, "845.7"),
    }
    receipts = {
        day: SimpleNamespace(
            rows=[
                SimpleNamespace(
                    symbol="IRCTC", isin=isin, close=close, series="EQ", volume=100
                )
            ],
            sha256=str(day),
            invalid_keys=set(),
        )
        for day, (isin, close) in records.items()
    }
    monkeypatch.setattr(
        research.NseBhavcopyProvider,
        "_read_cached_session",
        lambda _, day: receipts[day],
    )
    panel = (
        {
            old: SimpleNamespace(date_to_idx={prior: 0, split: 1}),
            new: SimpleNamespace(date_to_idx={transition: 0}),
        },
    )
    actions = {split: {old: 5, **({new: 5} if bad_factor else {})}}
    keys = {isin: isin for isin in (old, new)}
    if bad_factor:
        with pytest.raises(ValueError, match="single already-booked"):
            research.irctc_successor_evidence(tmp_path, keys, panel, actions, {})
        return
    transfers, locks, evidence = research.irctc_successor_evidence(
        tmp_path, keys, panel, actions, {}
    )
    assert transfers == {transition: {old: new}}
    assert locks == {split: {old, new}, transition: {old, new}}
    assert evidence["split_factor"] == 5
    assert actions == {split: {old: 5}}


def test_high_proximity_window_is_exact_and_ends_at_slow_momentum_cutoff():

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(310)]
    review = 299
    bars = [SimpleNamespace(session=day, close=100) for day in days]
    bars[27].close = 6000  # One observation before the 252-session window.
    bars[28].close = 120
    bars[279].close = 90
    bars[280].close = 999  # First observation after the common skip date.
    series = SimpleNamespace(
        bars=bars, date_to_idx={b.session: i for i, b in enumerate(bars)}
    )
    assert lagged_high_proximity(series, days, review) == pytest.approx(0.75)
    assert lagged_high_proximity(series, days, 270) is None
    missing = [b for b in bars if b.session != days[140]]
    partial = SimpleNamespace(
        bars=missing, date_to_idx={b.session: i for i, b in enumerate(missing)}
    )
    assert lagged_high_proximity(partial, days, review) is None


def test_high_proximity_rank_keeps_eligible_set_and_neutral_missing_component():

    existing = {"A": 0.9, "B": 0.8, "C": 0.2}
    scores = rank_with_high_proximity(
        existing, {"A": 0.8, "B": None, "C": 1.0, "UNRANKED": 1.0}
    )
    assert scores == {"A": 0.75, "B": 0.50, "C": 0.25}


def test_core_probability_excludes_same_day_maturity_and_later_rows():

    earlier = [
        (
            i,
            [
                {"regime": "bear", "quintile": 4, "gross": 1.1 if i < 5 else 0.9}
                for _ in range(10)
            ],
        )
        for i in range(10)
    ]
    a = {"regime": "bear", "quintile": 4, "gross": 1.2}
    b = {"regime": "sideways", "quintile": 0, "gross": 0.2}
    data = [*earlier, (29, [a]), (30, [a, b])]
    first = list(calibration_forecasts(data, 25))
    changed = list(
        calibration_forecasts(
            [*earlier, (29, [{**a, "gross": 0.9}]), (30, [{**a, "gross": 0.1}, b])], 25
        )
    )
    assert first[-3][1] is None and first[-3][2] is None
    assert first[-2][1] == first[-2][2] == changed[-2][1] == changed[-2][2]
    assert first[-2][1][0] == pytest.approx(0.5)
    assert first[-2][1][1] == pytest.approx(
        100 * ((1 - 25 / 20000) / (1 + 25 / 20000) - 1)
    )
    assert first[-2][4] is False
    assert first[-1][1] == first[-1][2] and first[-1][4] is True


def test_twenty_session_outcome_requires_entry_limit_and_action_free_complete_path():

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(22)]
    bars = [
        SimpleNamespace(open=100, close=100 if i != 20 else 110)
        for i in range(len(days))
    ]
    series = SimpleNamespace(
        bars=bars, date_to_idx={day: i for i, day in enumerate(days)}
    )
    panel = ({"A": series}, None, None, None, days)
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {}, set()) == (
        "observed",
        1.1,
    )
    assert price_outcome_mark_20(
        panel, 0, "A", {}, {}, {}, {days[20]: {"A"}}, set()
    ) == ("action_or_exit_uncertain", None)
    assert price_outcome_mark_20(panel, 2, "A", {}, {}, {}, {}, set()) == (
        "right_censored",
        None,
    )
    bars[1].open = 104
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {}, set()) == (
        "next_open_above_limit",
        None,
    )
    bars[1].open = 100
    del series.date_to_idx[days[19]]
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {}, set()) == (
        "incomplete_price_path",
        None,
    )


def test_recovered_membership_eligibility_is_prefix_invariant_and_resets_on_quote_gap():

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(245)]
    rosters = {day: {"A", "B"} for day in days}
    quotes = {day: {"A", "B"} for day in days}
    quotes[days[241]].remove("A")
    result = recovered_roster_eligibility(days, rosters, quotes)
    prefix = recovered_roster_eligibility(days[:241], rosters, quotes)
    assert all(result[day] == names for day, names in prefix.items())
    assert result[days[239]] == set()
    assert result[days[240]] == {"A", "B"}
    assert result[days[244]] == {"B"}


def test_recovered_portfolio_action_conflict_is_flagged_without_excluding_earlier_entry():

    start = date(2024, 1, 1)
    days = [start + timedelta(days=i) for i in range(3)]
    fills = [
        (days[0], "OPEN", "A", "BUY", 1, 100, 0, "0"),
        (days[1], "OPEN", "A", "SELL", 1, 100, 0, "0"),
        (days[2], "OPEN", "B", "BUY", 1, 100, 0, "0"),
    ]
    uncertain = {days[1]: {"A"}, days[2]: {"A", "B"}}
    assert unresolved_positions_during_replay(days, fills, {}, uncertain) == [
        (str(days[1]), "A"),
        (str(days[2]), "B"),
    ]


def test_equal_medium_momentum_blend_uses_existing_candidates_and_same_skip():

    calendar = [date(2021, 1, 1) + timedelta(days=i) for i in range(110)]
    start, cutoff, review = 20, 80, 100
    series = {}
    for name, prior, later in (("A", 100, 110), ("B", 100, 145)):
        bars = [
            SimpleNamespace(session=day, close=1000 if index > cutoff else 100)
            for index, day in enumerate(calendar)
        ]
        bars[start].close = prior
        bars[cutoff].close = later
        series[name] = SimpleNamespace(
            bars=bars, date_to_idx={bar.session: i for i, bar in enumerate(bars)}
        )
    series["UNRANKED"] = series["A"]
    assert blended_medium_momentum(
        {"A": 0.6, "B": 0.3}, series, calendar, calendar[review]
    ) == {"A": 0.5, "B": 0.5}
    series["A"].bars[cutoff + 1].close = 1
    series["B"].bars[review].close = 1
    assert blended_medium_momentum(
        {"A": 0.6, "B": 0.3}, series, calendar, calendar[review]
    ) == {"A": 0.5, "B": 0.5}


def test_selection_pairs_keep_first_near_miss_even_when_its_outcome_is_unscored():

    day = date(2021, 1, 4)
    days = [day, day + timedelta(days=1)]
    ranked = {day: ("A", "B", "C", "D")}
    review = {
        "review": day,
        "sleeve": "0",
        "held": set(),
        "shortlist": ("A", "B"),
        "requested": {"A": 5, "B": 4},
        "reserved": {"A": 3},
    }
    fills = [(days[1], "OPEN", "A", "BUY", 3, 100, 0, "0")]
    outcomes = {
        (0, "A"): ("observed", 1.1),
        (0, "B"): ("observed", 1.2),
        (0, "C"): ("incomplete_price_path", None),
        (0, "D"): ("observed", 4.0),
    }
    cross = (days, {day: 0}, {}, {}, {})
    assert selection_stage("B", review, {"A"}) == "cash_denied"
    report = expanded_selection_attribution(
        days,
        ranked,
        [review],
        fills,
        25,
        outcomes,
        cross,
        dict.fromkeys(ranked[day], "industry"),
    )
    assert len(report["paired_review_events"]) == 1
    assert report["paired_review_events"][0]["near_miss"] == "C"
    assert report["paired_review_events"][0]["near_miss_constraint"] == "industry_cap"
    assert report["paired_review_events"][0]["near_miss_net_pct"] is None
    row = next(
        x
        for x in report["stage_outcomes"]
        if x["dimension"] == "all" and x["stage"] == "entered_partially_reserved"
    )
    assert row["count"] == 1


@pytest.mark.parametrize("switch_trial", [False, True])
def test_expanded_research_dispatch_keeps_custody_and_selected_study_enabled(
    monkeypatch, switch_trial
):

    repaired = ("repaired-roster",)
    monkeypatch.setattr(
        research,
        "membership_integrity_schedules",
        lambda *args: ({"lagged_rosters": (repaired, {"excluded"})}, [], {}),
    )
    captured = []
    monkeypatch.setattr(
        research,
        "recovered_quote_baseline",
        lambda *args, **kwargs: captured.append((args, kwargs)),
    )
    research.membership_integrity_accounts(
        None,
        None,
        ([],),
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        recovered_quotes_trial=True,
        custody_repair_trial=True,
        selection_trial=True,
        switch_trial=switch_trial,
    )
    assert len(captured) == 1
    args, kwargs = captured[0]
    assert args[5] == repaired
    assert kwargs == {
        "custody_repair": True,
        "selection_trial": True,
        "breadth_recovery_trial": False,
        "calendar_receipt": None,
        "paper_output": None,
        "verified_forward": None,
        "chronological_policy": None,
        "switch_trial": switch_trial,
        "residual_trial": False,
    }
    research.membership_integrity_accounts(
        None,
        None,
        ([],),
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        recovered_quotes_trial=True,
        custody_repair_trial=True,
        breadth_recovery_trial=True,
    )
    assert captured[1][1] == {
        "custody_repair": True,
        "selection_trial": False,
        "breadth_recovery_trial": True,
        "calendar_receipt": None,
        "paper_output": None,
        "verified_forward": None,
        "chronological_policy": None,
        "switch_trial": False,
        "residual_trial": False,
    }


def test_calendar_restoration_preserves_old_review_dates_and_assigns_new_phase():

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(26)]
    restored = days[10]
    result = calendar_review_schedules(days, restored)
    assert result["frozen_review_dates"] == {
        days[i]: phase for i, phase in [(0, 0), (5, 5), (11, 10), (16, 15), (21, 0)]
    }
    assert result["session_count_reviews"] == {
        days[i]: i % 20 for i in range(0, len(days), 5)
    }


def test_paper_preview_binds_actual_sleeve_plan_without_order_details(tmp_path):

    day, following = date(2026, 12, 14), date(2026, 12, 15)
    states = {
        str(phase): {
            "cash_inr": 240000.0,
            "close_nav_inr": 250000.0,
            "holdings": {"OLD": 1},
            "unpriced": [],
            "buy_plan": {"NEW": (1, 100.0)} if phase == 0 else {},
            "sell_plan": {"OLD": 1} if phase == 0 else {},
            "rebalance_at_close": phase == 0,
        }
        for phase in (0, 5, 10, 15)
    }
    row = paper_replay_decision(
        day, following, {"NEW": 0.1}, states, 1_000_000.0, {"archive_sha256": "a" * 64}
    )
    assert row["profile"] == "nifty500-industry-buffered-breadth-rank-first"
    assert row["status"] == "REPLAY_ONLY"
    assert row["shortlist"] == ["NEW"]
    assert row["review"]["new_names"] == ["NEW"] and row["review"]["reduce_names"] == [
        "OLD"
    ]
    assert "buy_plan" not in str(row) and "sell_plan" not in str(row)
    retain_paper_replay(tmp_path, row)
    retain_paper_replay(tmp_path, row)
    assert paper_morning(tmp_path, day, following)["decision"] == row
    with pytest.raises(ValueError, match="session"):
        paper_morning(tmp_path, day, date(2026, 12, 16))
    path = next(tmp_path.glob("*.json"))
    path.write_text(path.read_text().replace("NEW", "BAD"))
    with pytest.raises(ValueError, match="digest"):
        paper_morning(tmp_path, day, following)


def test_paper_preview_does_not_invent_missing_or_unpriced_state():

    with pytest.raises(ValueError, match="state"):
        paper_replay_decision(
            date(2026, 12, 14), date(2026, 12, 15), {"NEW": 0.1}, {}, 1_000_000.0, {}
        )


@pytest.mark.parametrize("next_open", [100, 104])
def test_paper_forward_replay_preserves_prefix_and_carries_pending_plan(
    monkeypatch, tmp_path, next_open
):

    warm, end = date(2026, 12, 1), date(2026, 12, 21)
    days = [warm + timedelta(days=i) for i in range(22)]
    session = days[-1]
    source = {
        "candidate_session": "2020-07-13",
        "candidate_bhavcopy_sha256": "a" * 64,
        "pinned_sources_sha256": "b" * 64,
    }
    monkeypatch.setattr(research.study, "START", warm)
    monkeypatch.setattr(research.study, "END", end)
    monkeypatch.setattr(research.study, "HERE", tmp_path)
    monkeypatch.setattr(
        research.rotation,
        "targets",
        lambda _features, i, **kwargs: {"breadth": {"A": 0.5} if i == 20 else {}},
    )
    cross = (days, {}, {}, {}, {})
    array = [
        w.DailyBar(
            day,
            next_open if day == session else 100,
            max(next_open, 103) if day == session else 103,
            100,
            102 if day == session else 100,
            1000,
        )
        for day in days
    ]
    before = (
        {"A": w.prepare_symbol_series(array[:-1])},
        cross,
        {"A": "industry"},
        None,
        days[:-1],
    )
    after = (
        {"A": w.prepare_symbol_series(array)},
        cross,
        {"A": "industry"},
        None,
        days,
    )
    weights = {i: {"breadth": {"A": 0.5} if i == 20 else {}} for i in range(0, 21, 5)}
    curve, fills = research.matrix_account(
        before,
        before,
        {},
        weights,
        "breadth_buffer",
        25,
        1_000_000,
        {},
        {},
        gap_marks={},
        reserve_by_rank=True,
    )
    summary, _ = research.summarize(before, curve, fills, 25, cross, gap_marks={})
    control = {
        "arm": "session_count_reviews",
        "bps": 25,
        "ending_nav_inr": curve[-1],
        "accounting_valid_for_comparison": True,
        **summary,
    }
    (tmp_path / "nifty500_expanded_calendar_restoration.json").write_text(
        json.dumps(
            {
                "window": [str(warm), str(end)],
                "archive_audit_receipt": source,
                "results": [control],
            }
        )
    )
    research.expanded_paper_replay(
        before,
        before,
        {},
        {},
        {},
        {},
        {},
        {},
        cross,
        {},
        {},
        {},
        source,
        tmp_path,
        session,
        {},
        {"ISIN": "A"},
    )
    seed = research.paper_morning(tmp_path, end, session)["decision"]
    assert seed["review"]["new_names"] == ["A"]
    assert seed["closing_nav_inr"] == 1_000_000

    monkeypatch.setattr(research.study, "END", session)
    following = session + timedelta(days=1)
    forwarded = {
        session: {"members": {"ISIN": ("A", "industry")}, "archive_sha256": "c" * 64}
    }
    research.expanded_paper_replay(
        after,
        after,
        {},
        {},
        {},
        {},
        {},
        {},
        cross,
        {},
        {},
        {},
        source,
        tmp_path,
        following,
        forwarded,
        {"ISIN": "A"},
    )
    decision = research.paper_morning(tmp_path, session, following)["decision"]
    assert decision["review"] is None and decision["shortlist"] == []
    native_states = {}
    native_curve, native_fills = research.matrix_account(
        after,
        after,
        {},
        weights,
        "breadth_buffer",
        25,
        1_000_000,
        {},
        {},
        gap_marks={},
        reserve_by_rank=True,
        terminal_state=native_states,
    )
    assert decision["closing_nav_inr"] == pytest.approx(native_curve[-1])
    assert native_states.keys() == {str(p) for p in r.rotation.PHASES}
    if next_open <= 103:
        assert len(native_fills) == 1
        _, _, symbol, side, qty, price, fee, phase = native_fills[0]
        assert (symbol, side, price, phase) == ("A", "BUY", next_open, "0")
        assert fee == pytest.approx(qty * price * 25 / 20_000)
        assert native_states["0"]["holdings"] == {"A": qty}
        assert native_states["0"]["cash_inr"] == pytest.approx(
            250_000 - qty * price - fee
        )
    else:
        assert native_fills == []
        assert native_states["0"]["holdings"] == {}
        assert native_states["0"]["cash_inr"] == 250_000
    assert decision["sources"]["terminal_sleeve_state_sha256"] == r.paper_digest(
        native_states
    )
    assert decision["sources"]["fill_ledger_sha256"] == r.paper_digest(
        [[str(day), *row] for day, *row in native_fills]
    )
    assert (
        decision["sources"]["fill_ledger_sha256"]
        != seed["sources"]["fill_ledger_sha256"]
    ) == bool(native_fills)
    assert decision["sources"]["forward_sessions"] == {
        str(session): {"archive_sha256": "c" * 64}
    }
    (tmp_path / f"paper-rank-first-{end}.json").unlink()
    with pytest.raises(ValueError, match="checkpoint missing"):
        research.expanded_paper_replay(
            after,
            after,
            {},
            {},
            {},
            {},
            {},
            {},
            cross,
            {},
            {},
            {},
            source,
            tmp_path,
            following,
            forwarded,
            {"ISIN": "A"},
        )


def test_paper_forward_sources_require_matching_eq_identity_and_action_window(
    monkeypatch, tmp_path
):

    baseline, day = date(2026, 12, 14), date(2026, 12, 15)
    rows = [
        SimpleNamespace(isin="INE002A01018", symbol="RELIANCE", series="EQ", volume=10)
    ]
    archive = SimpleNamespace(rows=rows, sha256="a" * 64, invalid_keys=set())
    monkeypatch.setattr(research, "paper_extension_sessions", lambda *args: [day])
    monkeypatch.setattr(
        research,
        "paper_member_evidence",
        lambda *args: (
            {"INE002A01018": ("RELIANCE", "Energy")},
            "b" * 64,
            "c" * 64,
        ),
    )
    monkeypatch.setattr(
        research.NseBhavcopyProvider, "_read_cached_session", lambda *args: archive
    )
    with pytest.raises(ValueError, match="action coverage is unavailable"):
        research.forward_paper_sources(tmp_path, baseline, day)
    monkeypatch.setattr(research, "paper_forward_actions", lambda *args: ("d" * 64, []))
    sources = research.forward_paper_sources(tmp_path, baseline, day)
    assert (
        sources[day]["bhavcopy_sha256"] == "a" * 64
        and sources[day]["action_sha256"] == "d" * 64
    )
    archive.rows[0].series = "BE"
    with pytest.raises(ValueError, match="closing prices"):
        research.forward_paper_sources(tmp_path, baseline, day)


def test_paper_calendar_stops_at_an_unknown_interior_session(monkeypatch, tmp_path):

    baseline, first, unknown, last = (date(2026, 12, day) for day in (14, 15, 16, 17))
    coverage = [
        (None, "first", first, first, {first}),
        (None, "last", last, last, {last}),
    ]
    monkeypatch.setattr(research, "verified_paper_schedules", lambda _root: coverage)
    assert research.paper_extension_sessions(tmp_path, baseline, first) == [first]
    with pytest.raises(ValueError, match=str(unknown)):
        research.paper_extension_sessions(tmp_path, baseline, last)


def test_paper_action_evidence_requires_completeness_and_observable_timestamp(tmp_path):

    day = date(2020, 7, 13)
    directory = tmp_path / "strategy-action-evidence"
    directory.mkdir()
    body = b"[]"
    manifest = {
        "schema": "nse-bounded-action-response@v1",
        "request_url": request_url(day, day),
        "from": str(day),
        "through": str(day),
        "response_sha256": hashlib.sha256(body).hexdigest(),
        "response_bytes": len(body),
        "row_count": 0,
        "retrieved_at": "2020-07-13T11:30:00+00:00",
        "completeness": "UNVERIFIED_NO_PAGINATION_OR_COVERAGE_ASSERTION",
    }

    def capture():
        raw = json.dumps(
            {"manifest": manifest, "response_base64": base64.b64encode(body).decode()}
        ).encode()
        identity = hashlib.sha256(raw).hexdigest()
        (directory / f"{identity}.json").write_bytes(raw)
        return identity

    capture()
    with pytest.raises(ValueError, match="action coverage is unavailable"):
        paper_forward_actions(tmp_path, day)
    with pytest.raises(ValueError, match="action coverage is unavailable"):
        paper_forward_actions(tmp_path, day, datetime(2020, 7, 14, 3, 45, tzinfo=UTC))
    with pytest.raises(ValueError, match="invalid authenticated action coverage"):
        paper_forward_actions(tmp_path, day, datetime(2020, 7, 13, 11, tzinfo=UTC))


def test_paper_watchlist_shares_rank_and_keeps_fresh_cash_separate(tmp_path):

    days = [date(2025, 12, 31) + timedelta(days=i) for i in range(241)]
    members = {"ISINA": ("ALPHA", "Industry 1"), "ISINB": ("BETA", "Industry 2")}
    bars = {
        symbol: [
            w.DailyBar(
                day,
                100 + i * rate,
                104 + i * rate,
                96 + i * rate,
                100 + i * rate,
                5_000_000,
            )
            for i, day in enumerate(days)
        ]
        for symbol, rate in (("ALPHA", 0.25), ("BETA", 0.13))
    }
    raw = {key: w.prepare_symbol_series(values[-1:]) for key, values in bars.items()}
    prepared = {key: w.prepare_symbol_series(values) for key, values in bars.items()}
    cross = w.compute_daily_cross_section(prepared)
    panel = (
        prepared,
        cross,
        dict(members.values()),
        SimpleNamespace(snapshot_for=lambda _day: None),
        (days[-1],),
    )
    expected = list(
        research.rotation.targets(panel, 0, raw_series=raw, peer_relative=True)[
            "breadth"
        ]
    )
    shortlist, coverage = research.paper_watch_selection(
        days[-1], members, raw, bars, days
    )
    assert shortlist == expected and shortlist
    inception = research.retain_paper_inception(tmp_path, days[-1], coverage)
    assert (
        not inception["holdings"]
        and sum(inception["sleeve_cash_inr"].values()) == 1_000_000
    )
    assert inception["close_session"] == str(days[-1])
    row = research.paper_watch_decision(
        days[-1], None, shortlist, coverage, inception["digest"]
    )
    research.retain_paper_replay(tmp_path, row)
    assert (
        research.paper_morning(tmp_path, days[-1], days[-1] + timedelta(days=1))[
            "decision"
        ]
        == row
    )
    assert row["status"] == "WATCHLIST_ONLY" and row["review"] is None
    with pytest.raises(ValueError, match="conflicting"):
        research.retain_paper_inception(
            tmp_path, days[-1] + timedelta(days=1), coverage
        )
    with pytest.raises(ValueError, match="stale or future"):
        research.paper_watch_selection(
            days[-1],
            members,
            raw,
            {"ALPHA": bars["ALPHA"][:-1], "BETA": bars["BETA"]},
            days,
        )


def test_paper_warmup_plan_keeps_short_or_interrupted_raw_history_out_of_repair():

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(8)]
    names = ("complete", "recoverable", "short", "gap")
    results = [
        paper_warmup_row("ID", name, days, days[3:], raw, set(adjusted))
        for name, raw, adjusted in zip(
            names,
            (days, days, days[4:], days[:4] + days[5:]),
            (days, days[5:], days[4:], days[5:]),
            strict=True,
        )
    ]
    assert [r["status"] for r in results] == [
        "aligned",
        "recoverable_from_verified_raw",
        "short_observed_history",
        "raw_history_gap",
    ]
    assert results[1]["adjusted_missing_sessions"] == list(map(str, days[3:5]))


def test_paper_risk_exception_requires_large_drawdown_gain_and_bounded_sacrifices():

    def evidence(gain, loss):
        return [
            {
                "bps": bps,
                "arm": arm,
                "sessions": 2961,
                "accounting_valid_for_comparison": True,
                "cagr": 15.0 if arm == "reference" else 15 - loss,
                "win_rate_pct": 53.0,
                "dd": -25.0 if arm == "reference" else -25 + gain,
            }
            for bps in (25, 50)
            for arm in ("reference", "breadth_recovery")
        ]

    assert all(
        result["qualifies"]
        for result in paper_risk_tradeoff(evidence(4, 1.05)).values()
    )
    assert not any(
        result["qualifies"]
        for result in paper_risk_tradeoff(evidence(3.99, 1.05)).values()
    )
    assert not any(
        result["qualifies"]
        for result in paper_risk_tradeoff(evidence(5, 1.51)).values()
    )
    damaged = evidence(5, 1)
    damaged[-1]["accounting_valid_for_comparison"] = False
    assert paper_risk_tradeoff(damaged) is None


def test_paper_policy_reports_target_without_inventing_a_lagged_breadth(tmp_path):

    lag = date(2026, 11, 16)
    assert (
        paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 40, str(lag))["target_pct"]
        == 50
    )
    assert (
        paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 55, str(lag))["target_pct"]
        == 100
    )
    retain_paper_replay(
        tmp_path,
        paper_watch_decision(
            lag, None, [], {"breadth_pct": 35}, profile=PAPER_RISK_PROFILE
        ),
    )
    assert (
        paper_watch_exposure(tmp_path, PAPER_PROFILE, 40, str(lag))["lag_breadth_pct"]
        is None
    )
    assert (
        paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 40, str(lag))["target_pct"]
        == 75
    )
    assert (
        paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 25, str(lag))["target_pct"]
        == 25
    )
    plain = paper_watch_exposure(tmp_path, PAPER_PROFILE, 40, str(lag))
    assert plain["target_pct"] == 50 and plain["status"] == "POLICY_TARGET_ONLY"


def test_fixed_chronology_flags_missing_pre_window_and_partial_terminal_year():

    start, end = date(2014, 3, 1), date(2026, 12, 14)
    dates = [
        start + timedelta(days=i)
        for i in range((end - start).days + 1)
        if (start + timedelta(days=i)).weekday() < 5
    ]
    days = [d for d in dates if d.year >= 2015]
    folds = fixed_chronological_folds(days, dates, {"2012": 252}, [])
    lookup = {f["scored_year"]: f for f in folds}
    assert lookup[2015]["missing_full_matched_panel_years"] == list(range(2009, 2015))
    assert lookup[2018]["raw_observed_sessions_in_required_years"]["2012"] == 252
    assert not lookup[2021]["retrospective_price_supported"]
    assert lookup[2022]["retrospective_price_supported"]
    assert lookup[2022]["development_years"] == list(range(2016, 2021))
    assert lookup[2022]["validation_year"] == 2021
    assert lookup[2026]["partial_scored_year"]
    assert not any(
        f["genuinely_unseen"] or f["point_in_time_admitted_for_promotion"]
        for f in folds
    )


def test_2021_chronology_requires_matched_price_history_to_add_warmup_dates():
    first = date(2013, 12, 19)
    added = [date(2013, 12, n) for n in r.CHRONOLOGY_2021_WARMUP]
    days = [date(year, 1, 2) for year in range(2015, 2027)]
    warmup_2014 = [date(2014, 1, 1) + timedelta(days=n) for n in range(244)]
    calendar = [*added, *warmup_2014, *days]
    receipts = {str(day): "a" * 64 for day in added}
    raw = {
        "A": SimpleNamespace(
            date_to_idx={day: i for i, day in enumerate(added)},
            bars=[SimpleNamespace(volume=100) for day in added],
        ),
    }
    members = SimpleNamespace(
        snapshot_for=lambda day: SimpleNamespace(members={"A"}),
    )
    panel = raw, (calendar,), {}, members, days
    assert r.chronology_warmup_evidence(panel, panel, receipts)[
        "matched_eq_feature_members"
    ] == dict.fromkeys(receipts, 1)
    expected = {
        row["scored_year"]: row
        for row in r.fixed_chronological_folds(days, calendar, {}, [])
    }
    assert expected[2021]["retrospective_price_supported"]
    assert expected[2021]["feature_warmup_sessions_before_development"] == 252
    assert expected[2020]["missing_full_matched_panel_years"] == [2014]
    without_first = r.fixed_chronological_folds(days, calendar[1:], {}, [])
    assert not next(row for row in without_first if row["scored_year"] == 2021)[
        "retrospective_price_supported"
    ]
    raw["A"].date_to_idx.pop(first)
    with pytest.raises(ValueError, match="lacks matched EQ feature bars"):
        r.chronology_warmup_evidence(panel, panel, receipts)


def test_issuer_cap_counts_split_units_other_sleeves_and_pending_buys():
    day = date(2025, 1, 7)

    def reserve(held_quantity, close):
        data = {
            "A": SimpleNamespace(
                date_to_idx={day: 0}, bars=[SimpleNamespace(close=close)]
            )
        }
        states = [
            {
                "sleeve": 0,
                "book": {"A": held_quantity},
                "equity": 20000,
                "pending": ({"A": held_quantity}, {"A": (12, 60)}),
            },
            {
                "sleeve": 5,
                "book": {"A": held_quantity / 2},
                "equity": 20000,
                "pending": ({}, {"OLD": (5, 80)}),
            },
        ]
        events = []
        r.cap_issuer_reservations(states, 0, data, day, {}, {"OLD": "A"}, events)
        assert states[0]["pending"][0] == {"A": held_quantity}
        assert states[0]["pending"][1] == {"A": (1, 60)}
        assert states[1]["pending"][1] == {"OLD": (5, 80)}
        assert events[0]["held_value_inr"] == 1500
        assert events[0]["committed_value_inr"] == 1900
        return events

    assert reserve(10, 100) == reserve(20, 50)


def test_cap_replacement_uses_only_fully_blocked_new_slots_and_original_close():
    decision, next_open = date(2025, 1, 7), date(2025, 1, 8)
    fee = 25 / 20_000
    weights = dict.fromkeys(("A", "D", "C", "E", "F"), 0.1)
    close_order = (*weights, "ALIAS", "VETO", "GROUP", "EXPENSIVE", "B", "LATER")
    sectors = {name: name for name in close_order}
    sectors.update(E="one", F="one", GROUP="one")
    successors = {"ALIAS": "HELD"}

    def reserve(future_open, missing=False):
        data = {
            name: SimpleNamespace(
                date_to_idx={decision: 0, next_open: 1},
                bars=[SimpleNamespace(close=price), SimpleNamespace(open=future_open)],
            )
            for name, price in {
                **dict.fromkeys((*close_order, "HELD"), 100),
                "B": 50,
                "EXPENSIVE": 900,
            }.items()
        }
        if missing:
            data["HELD"].date_to_idx.pop(decision)
        sells = {"D": 5}
        states = [
            {
                "sleeve": 0,
                "book": {"D": 60},
                "cash": 1500,
                "equity": 25_000,
                "pending": (sells.copy(), dict.fromkeys(("A", "D", "C"), (4, 103))),
            },
            {
                "sleeve": 5,
                "book": {"A": 60, "C": 48, "HELD": 1},
                "equity": 25_000,
                "pending": ({}, {}),
            },
            {"sleeve": 10, "book": {}, "equity": 25_000, "pending": ({}, {})},
            {"sleeve": 15, "book": {}, "equity": 25_000, "pending": ({}, {})},
        ]
        events, slots = [], []
        marked, pending = r.cap_issuer_reservations(
            states, 0, data, decision, {}, successors, events
        )
        r.replace_cap_blocked_slots(
            states[0],
            data,
            decision,
            fee,
            weights,
            close_order,
            sectors,
            successors,
            marked,
            pending,
            {"VETO"},
            events,
            events.copy(),
            slots,
        )
        assert states[0]["pending"][0] == sells
        return states[0], events, slots

    state, events, slots = reserve(50)
    assert reserve(90) == (state, events, slots)
    assert reserve(50, missing=True)[2] == []
    assert [
        (row["blocked_symbol"], row["replacement"], row["rank"]) for row in slots
    ] == [("A", "B", 10)]
    assert state["pending"][1] == {"C": (1, 103), "B": (8, 51.5)}
    assert slots[0]["reservation_inr"] == pytest.approx(
        slots[0]["blocked_reservation_inr"]
    )
    # The original quantity and limit, rather than a repriced substitute, own the opening fill.
    actual = dict(state["book"])
    r.precommitted.execute(actual, state["cash"], *state["pending"], {"B": 52}, fee)
    assert "B" not in actual and "LATER" not in actual
    fills = [(next_open, "OPEN", "B", "BUY", 8, 50, 8 * 50 * fee, "0")]
    r.verify_issuer_cap_fills([decision, next_open], fills, events)
    audit = r.audit_cap_replacements(
        [decision, next_open],
        {0: {"breadth": weights}},
        {0: close_order},
        events,
        slots,
        fee,
    )
    assert audit["counts"] == {"filled": 1}


def test_trend_cap_uses_same_close_adjusted_returns_without_inheriting_successor_bars():
    days = [date(2025, 1, 6) + timedelta(days=i) for i in range(22)]
    feature_day = days[20]
    window = days[:21]

    def series(future_close):
        closes = [100] * 10 + [51] * 11 + [future_close]
        return r.study.w.prepare_symbol_series(
            [
                r.study.w.DailyBar(day, close, close, close, close, 100)
                for day, close in zip(days, closes, strict=True)
            ]
        )

    raw = series(500)
    panel = {"A": raw}, (days,), {}, None, days
    actions = {days[10]: {"A": 2}}
    adjusted = r.causal_feature_panel(panel, actions, compute_cross=False)[0]["A"]
    assert r.issuer_cap_close_return(raw, window, False) == pytest.approx(-0.49)
    assert r.issuer_cap_close_return(adjusted, window, False) == pytest.approx(0.02)
    varied = r.causal_feature_panel(
        ({"A": series(1)}, *panel[1:]),
        actions,
        compute_cross=False,
    )[0]["A"]
    assert r.issuer_cap_close_return(varied, window, False) == pytest.approx(0.02)
    assert r.issuer_cap_close_return(adjusted, window, True) is None
    assert r.issuer_cap_close_return(adjusted, window[1:], False) is None

    successor = r.study.w.prepare_symbol_series(adjusted.bars[10:])
    gapped = r.study.w.prepare_symbol_series([*adjusted.bars[:5], *adjusted.bars[6:]])
    assert r.issuer_cap_close_return(successor, window, False) is None
    assert r.issuer_cap_close_return(gapped, window, False) is None
    featured = {"A": adjusted, "NEW": successor}, (days,), {}, None, days
    returns = r.issuer_cap_trailing_returns(
        featured, {20: {"breadth": {"A": 0.1, "NEW": 0.1}}}, {days[21]: {"A"}}
    )
    assert returns[feature_day, "A"] == pytest.approx(0.02)
    assert returns[feature_day, "NEW"] is None


def test_trend_cap_preserves_positive_reservations_and_caps_flat_weak_or_missing():
    day, next_day = date(2025, 1, 7), date(2025, 1, 8)
    symbols = ("POS", "WEAK", "FLAT", "UNKNOWN")
    data = {
        name: SimpleNamespace(date_to_idx={day: 0}, bars=[SimpleNamespace(close=100)])
        for name in (*symbols, "OLD")
    }
    states = [
        {
            "sleeve": 0,
            "book": {"POS": 15, "WEAK": 8},
            "equity": 10_000,
            "pending": ({"WEAK": 8}, dict.fromkeys(symbols, (5, 103))),
        },
        {
            "sleeve": 5,
            "book": {"OLD": 4, "UNKNOWN": 10},
            "equity": 10_000,
            "pending": ({}, {}),
        },
    ]
    result = []
    r.cap_issuer_reservations(
        states,
        0,
        data,
        day,
        {},
        {"OLD": "WEAK"},
        result,
        trend={(day, "POS"): 0.01, (day, "WEAK"): -0.01, (day, "FLAT"): 0},
    )
    assert states[0]["pending"] == ({"WEAK": 8}, {"POS": (5, 103), "FLAT": (5, 103)})
    assert [row["cap_applied"] for row in result] == [False, True, True, True]
    assert [row["reserved"] for row in result] == [5, 0, 5, 0]
    fills = [(next_day, "OPEN", "POS", "BUY", 5, 101, 0, "0")]
    r.verify_issuer_cap_fills([day, next_day], fills, result)
    with pytest.raises(ValueError, match="invalid reservation"):
        r.verify_issuer_cap_fills(
            [day, next_day], fills, [{**result[0], "own_return_20": 0}, *result[1:]]
        )


def test_issuer_cap_marks_at_close_and_does_not_chase_the_next_open():
    day, following = date(2025, 1, 7), date(2025, 1, 8)

    def reserve(next_open, mark):
        data = {
            "GAP": SimpleNamespace(
                date_to_idx={following: 0},
                bars=[SimpleNamespace(open=next_open, close=10000)],
            )
        }
        states = [
            {
                "sleeve": 0,
                "book": {},
                "equity": 7500,
                "pending": ({}, {"GAP": (20, 50)}),
            },
            {"sleeve": 5, "book": {"GAP": 10}, "equity": 7500, "pending": ({}, {})},
        ]
        events = []
        r.cap_issuer_reservations(states, 0, data, day, mark, {}, events)
        actual = {}
        r.precommitted.execute(
            actual, 7500, *states[0]["pending"], {"GAP": next_open}, 0
        )
        return events[0], actual

    high, high_book = reserve(51, {"GAP": 50})
    low, low_book = reserve(49, {"GAP": 50})
    assert high == low and high["reserved"] == 5
    assert not high_book and low_book == {"GAP": 5}
    missing, unknown_book = reserve(49, {})
    assert missing["reserved"] == 0 and missing["missing_held_marks"] == ["GAP"]
    assert not unknown_book


def test_issuer_cap_audit_rejects_late_or_oversized_fills():
    day, following = date(2025, 1, 7), date(2025, 1, 8)
    row = {
        "decision": str(day),
        "sleeve": 0,
        "symbol": "A",
        "reserved": 1,
        "requested": 2,
        "limit": 100,
        "committed_value_inr": 4900,
        "cap_inr": 5000,
        "missing_held_marks": [],
    }
    fill = following, "OPEN", "A", "BUY", 1, 99, 0, "0"
    r.verify_issuer_cap_fills([day, following], [fill], [row])
    assert row["filled"]
    with pytest.raises(ValueError, match="prior-close"):
        r.verify_issuer_cap_fills([day, following], [(day, *fill[1:])], [row])
    with pytest.raises(ValueError, match="invalid reservation"):
        r.verify_issuer_cap_fills([day, following], [], [{**row, "reserved": 2}])
    with pytest.raises(ValueError, match="filled more than once"):
        r.verify_issuer_cap_fills([day, following], [fill, fill], [row])


def test_issuer_cap_replay_preserves_native_review_and_exit_dates():
    days = [date(2025, 1, 6) + timedelta(days=i) for i in range(23)]
    series = r.study.w.prepare_symbol_series(
        [r.study.w.DailyBar(day, 100, 100, 100, 100, 1000) for day in days]
    )
    raw = {"A": series}
    panel = raw, (days, {}), {"A": "Industry"}, None, days
    orders = {
        i: {"breadth": {"A": 0.1} if i < 20 else {}} for i in range(0, len(days), 5)
    }
    control, capped, events = [], [], []
    r.run_rotation(
        panel,
        orders,
        "breadth_buffer",
        25,
        control,
        [],
        reserve_by_rank=True,
        whole_shares=True,
    )
    r.run_rotation(
        panel,
        orders,
        "breadth_buffer",
        25,
        capped,
        [],
        reserve_by_rank=True,
        whole_shares=True,
        issuer_cap_audit=(events, {}),
    )
    capped_buys = [fill for fill in capped if fill[3] == "BUY"]
    control_buys = [fill for fill in control if fill[3] == "BUY"]
    assert capped_buys[0] == control_buys[0]
    assert capped_buys[1][:4] == control_buys[1][:4]
    assert capped_buys[1][4] == 242 < control_buys[1][4]
    assert [fill[0] for fill in capped if fill[3] == "SELL"] == [days[21]]
    assert [fill[0] for fill in control if fill[3] == "SELL"] == [days[21]]
    r.verify_issuer_cap_fills(days, capped, events)


def test_combined_daily_cap_advances_each_sleeve_once_and_caps_off_review_buys():
    days = [date(2025, 1, 6) + timedelta(days=i) for i in range(3)]
    phases = (0, 5, 10, 15)
    visited = []
    raw = {
        name: SimpleNamespace(
            date_to_idx={day: i for i, day in enumerate(days)},
            bars=[SimpleNamespace(close=100) for _ in days],
        )
        for name in ("CORE", "OLD", "NEW", "FRESH")
    }
    features = (
        raw,
        (days, {}, {}, {}, dict.fromkeys(days, 100)),
        {name: name for name in raw},
        None,
        days,
    )
    orders = {
        1: {"breadth": {"OLD": 0.1, "NEW": 0.1, "FRESH": 0.1}},
        2: {"breadth": {}},
    }
    caps = []
    daily = {
        "native_review_days": 0,
        "off_review_days": 0,
        "assessment_counts": Counter(),
        "reservations": [],
    }

    def sleeve(phase):
        for i in range(len(days)):
            visited.append((i, phase))
            equity = 220_000 if phase == 0 else 20_000
            yield {
                "sleeve": phase,
                "equity": equity,
                "cash": equity,
                "gross_mark": 0,
                "missing": False,
                "book": {"NEW": 1} if i == 1 and phase == 5 else {},
                "pending": ({"NEW": 1}, {})
                if i == 1 and phase == 5
                else ({}, {"CORE": (50, 103)})
                if i == 0 and phase == 0
                else ({}, {}),
            }

    r.audit_rotation_closes(
        [sleeve(phase) for phase in phases],
        features,
        orders,
        0.00125,
        (features, daily),
        (caps, {}),
        {days[1]: {"OLD": "NEW"}},
        {},
        {},
        {},
        {},
    )
    assert visited == [(i, phase) for i in range(len(days)) for phase in phases]
    assert daily["assessment_counts"]["already_held_or_reserved"] == 2
    assert [(row["symbol"], row["reserved"]) for row in caps] == [
        ("CORE", 50),
        ("FRESH", 135),
    ]
    fills = [
        (days[1], "OPEN", "CORE", "BUY", 50, 100, 0, "0"),
        (days[2], "OPEN", "FRESH", "BUY", 135, 100, 0, "0"),
    ]
    r.verify_issuer_cap_fills(days, fills, caps)
    r.audit_supplemental_fills(days, fills, daily, caps)
    assert daily["reservations"][0]["shares"] == 220
    assert daily["reservations"][0]["capped_shares"] == 135
    assert daily["filled_reservations"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        r.audit_supplemental_fills(days, [*fills, fills[-1]], daily, caps)


def test_supplemental_audit_rejects_two_aliases_for_one_issuer():
    review, opening = date(2025, 1, 6), date(2025, 1, 7)
    daily = {
        "reservations": [
            {
                "review": str(review),
                "opening": str(opening),
                "symbol": name,
                "sleeve": sleeve,
                "shares": 1,
                "limit": 100,
            }
            for name, sleeve in (("OLD", "0"), ("NEW", "5"))
        ]
    }
    caps = [
        {
            "decision": str(review),
            "symbol": name,
            "sleeve": sleeve,
            "issuer": "NEW",
            "requested": 1,
            "reserved": 1,
            "limit": 100,
        }
        for name, sleeve in (("OLD", 0), ("NEW", 5))
    ]
    with pytest.raises(ValueError, match="duplicate an issuer"):
        r.audit_supplemental_fills([review, opening], [], daily, caps)


def test_drawdown_vintages_reconcile_peak_units_later_buys_and_custody():
    days = [date(2025, 1, 6) + timedelta(days=i) for i in range(4)]
    peak, ex_day, transfer, trough = days

    def series(values):
        return SimpleNamespace(
            date_to_idx={day: i for i, day in enumerate(values)},
            bars=[SimpleNamespace(close=close) for close in values.values()],
        )

    data = {
        "A": series({peak: 12}),
        "B": series({ex_day: 6, transfer: 5, trough: 3}),
        "C": series({transfer: 4, trough: 2}),
    }
    bps = 50
    fills = [
        (
            day,
            "OPEN",
            name,
            side,
            quantity,
            price,
            price * quantity * bps / 20000,
            sleeve,
        )
        for day, name, side, quantity, price, sleeve in (
            (peak, "A", "BUY", 10, 8, 0),
            (peak, "A", "BUY", 10, 8, 5),
            (ex_day, "B", "BUY", 10, 5, 5),
            (transfer, "B", "BUY", 5, 5, 0),
            (trough, "C", "SELL", 5, 3, 0),
            (trough, "C", "BUY", 5, 3, 5),
        )
    ]
    actions = {ex_day: {"A": 2}}
    transfers = {transfer: {"A": "C"}}
    marks = {ex_day: {"A": 5}}
    cross = (days, {})
    keys = ("day", "phase", "symbol", "side", "quantity", "price", "fee", "sleeve")
    rows = r.utilization.reconstruct(
        days,
        data,
        cross,
        [dict(zip(keys, (str(fill[0]), *fill[1:]), strict=True)) for fill in fills],
        bps,
        starting_equity=1000,
        share_actions=actions,
        position_transfers=transfers,
        gap_marks=marks,
        verified_close_marks=marks,
    )
    curve = [1000, *(row["nav"] for row in rows)]
    panel = data, cross, {"A": "Tech", "B": "Retail", "C": "Tech"}, None, days
    out = r.drawdown_vintages(
        panel, curve, fills, actions, transfers, marks, marks, bps
    )
    assert out["nav_change_inr"] == pytest.approx(curve[-1] - curve[1])
    assert out["peak_exposure"]["C"]["sleeves"] == [0, 5]
    assert len(out["booked_held_action_legs"]) == 4
    assert len(out["verified_be_mark_legs"]) == 2
    assert len(out["buys_with_other_sleeve_already_holding"]) == 2
    components = out["by_vintage"]
    assert {
        key: row["gross_price_and_trade_pnl_inr"] for key, row in components.items()
    } == {
        "held_at_peak": -155,
        "later_buy_peak_issuer": -5,
        "later_buy_other_issuer": -30,
    }
    assert sum(
        row["paid_fill_fees_inr"] for row in components.values()
    ) == pytest.approx(105 * 0.0025)


def test_eq_chronology_allows_control_stops_but_never_valuation_only_fills():
    day = date(2022, 6, 6)
    opening = (day, "OPEN", "EQ", "BUY", 10, 100.0, 1.25, "portfolio")
    stop = (day, "INTRADAY", "EQ", "SELL", 10, 94.0, 1.175, "portfolio")
    intraday_buy = (day, "INTRADAY", "EQ", "BUY", *opening[4:])
    valuation_only = (day, "OPEN", "BE", "BUY", *opening[4:])
    marks = {day: {"BE": 100.0}}

    r.check_eq_chronology_fills([opening], marks)
    r.check_eq_chronology_fills([opening, stop], marks, control_exits=True)
    with pytest.raises(ValueError, match="invalid fill phase"):
        r.check_eq_chronology_fills([stop], marks)
    for invalid in (intraday_buy, valuation_only):
        with pytest.raises(ValueError, match="invalid fill phase"):
            r.check_eq_chronology_fills([invalid], marks, control_exits=True)


def test_paper_forward_calendar_uses_positive_trade_dates_and_vetoes_conflicts():
    day = date(2026, 12, 18)
    opening = datetime(2026, 12, 18, 3, 45, tzinfo=UTC)
    continuous_end = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    normal = SimpleNamespace(trade_date=day, open_at=opening, close_at=continuous_end)
    no_quote = SimpleNamespace(trade_date=day, open_at=None, close_at=None)
    absent = {"state": "CALENDAR_UNKNOWN"}
    positive = {day: 2026239}
    cases = (
        (positive, set(), normal, absent, "SCHEDULED_TRADING"),
        ({}, set(), normal, absent, "UNRESOLVED_EXCEPTION"),
        ({}, set(), no_quote, absent, "UNKNOWN"),
        ({}, {day}, no_quote, absent, "PUBLISHED_CLOSURE"),
        (positive, {day}, normal, absent, "CONFLICT"),
        (positive, set(), no_quote, absent, "AWAITING_DATED_TIMING"),
        (positive, set(), normal, {"state": "CALENDAR_CONFLICT"}, "CONFLICT"),
        (positive, set(), normal, {"state": "CLOSED"}, "CONFLICT"),
        (
            positive,
            set(),
            normal,
            {"state": "TRADING", "open": opening + timedelta(minutes=1)},
            "CONFLICT",
        ),
        (
            positive,
            set(),
            SimpleNamespace(
                trade_date=day,
                open_at=opening,
                close_at=continuous_end + timedelta(minutes=10),
            ),
            absent,
            "UNRESOLVED_EXCEPTION",
        ),
    )
    for trades, holidays, timing, current, label in cases:
        assert (
            r.paper_forward_session_fact(day, trades, holidays, timing, current)
            == label
        )


def test_paper_forward_annex_rejects_duplicates_and_skips_other_settlement_columns():
    market_days = [
        date(2026, 12, n)
        for n in range(1, 32)
        if date(2026, 12, n).weekday() < 5 and n != 25
    ]
    rows = [
        f" M {2026226 + i} {day:%d-%b-%y} {day:%d-%b-%y} "
        f"{day + timedelta(days=1):%d-%b-%y} {day + timedelta(days=1):%d-%b-%y}"
        for i, day in enumerate(market_days)
    ]
    head = "SEGMENT: CAPITAL MARKET SEGMENT\nNCL/CMPT/77281 Date: Nov 04, 2026\nSettlement calendar for December 2026\n"
    annex = "SETTLEMENT CALENDAR NORMAL SEGMENT (ROLLING T+1)\n"
    tail = "\nAnnexure 'B'\n M 2026248 25-Dec-26 25-Dec-26 28-Dec-26 28-Dec-26\n"
    decoded = r.paper_december_rolling_dates(head + annex + "\n".join(rows) + tail)
    assert len(decoded) == 22 and decoded[date(2026, 12, 18)] == 2026239
    assert date(2026, 12, 25) not in decoded and date(2027, 1, 1) not in decoded
    with pytest.raises(ValueError, match="incomplete"):
        r.paper_december_rolling_dates(head + annex + "\n".join(rows[:21]) + tail)
    with pytest.raises(ValueError, match="conflicting"):
        r.paper_december_rolling_dates(
            head + annex + "\n".join([rows[0], *rows]) + tail
        )


def test_paper_forward_preview_rejects_backdating_before_acquisition(tmp_path):
    with pytest.raises(ValueError, match="current local decision date"):
        r.paper_forward_calendar_preview(
            tmp_path,
            date(2026, 12, 16),
            clock=lambda: datetime(2026, 12, 17, 8, 0, tzinfo=UTC),
        )


def test_isolated_morning_reads_verified_schedule_beyond_first_200(tmp_path):

    base = tmp_path / "calendar-schedules" / "sha256"
    base.mkdir(parents=True)
    prior, target = date(2020, 12, 16), date(2020, 12, 17)

    def encoded(session, revision):
        payload = {
            "schema_version": 1,
            "source": "nse-upstox-composed-calendar",
            "source_release": f"composed-calendar@v1={revision:064x}",
            "timezone": "Asia/Kolkata",
            "covered_from": str(session),
            "covered_to": str(session),
            "as_of": "2020-12-17T02:00:00Z",
            "sessions": [{"trade_date": str(session)}],
            "closures": [],
        }
        raw = json.dumps(payload).encode()
        return hashlib.sha256(raw).hexdigest(), raw

    first = []
    for revision in range(205):
        digest, raw = encoded(prior, revision)
        (base / f"{digest}.json").write_bytes(raw)
        first.append(digest)
    with pytest.raises(ValueError, match="calendar evidence"):
        paper_calendar_pair(tmp_path, target, morning=True)
    boundary = sorted(first)[199]
    digest, raw = next(
        value
        for revision in range(1024)
        if (value := encoded(target, revision))[0] > boundary
    )
    (base / f"{digest}.json").write_bytes(raw)
    assert paper_calendar_pair(tmp_path, target, morning=True) == (prior, target)


def test_breadth_recovery_uses_only_exact_review_and_lag_closes():

    calendar = [date(2024, 1, 1) + timedelta(days=i) for i in range(46)]
    values = {
        calendar[i]: v
        for i, v in {
            0: 30,
            1: 45,
            2: 45,
            3: 20,
            20: 45,
            21: 40,
            22: 45,
            23: 50,
            24: 40,
        }.items()
    }
    orders = list(range(20, 26))
    schedule = breadth_review_schedule(calendar, orders, calendar, values)
    assert [schedule[calendar[i]][0] for i in orders] == [
        "rising",
        "falling",
        "flat",
        "at_or_above_50",
        "unavailable",
        "unavailable",
    ]
    assert schedule == breadth_review_schedule(
        calendar[:26], orders, calendar[:26], values
    )
    assert schedule[calendar[21]][1] == calendar[1]
    weights = {"Z": 0.05, "A": 0.05}
    for i, expected in zip(orders, [0.075, 0.025, 0.05, 0.05, 0.05, 0.05], strict=True):
        result = breadth_recovery_weights(weights, *schedule[calendar[i]][2:])
        assert list(result) == list(weights)
        assert all(abs(w - expected) < 1e-9 for w in result.values())


def test_breadth_recovery_attribution_starts_after_review_close_and_censors_latest():

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(22)]
    schedule = {days[i]: ("rising", None, 42, 30) for i in (0, 2)}
    base = [10, *([100] * 22)]
    candidate = [10, *([100] * 20), 110, 999]
    daily = [{"exposure_pct": float(i)} for i in range(22)]
    first, last = breadth_recovery_attribution(
        days, schedule, base, candidate, daily, daily, (days, {})
    )
    assert first["opening"] == str(days[1])
    assert abs(first["candidate_next20_return_pct"] - 10) < 1e-9
    assert first["reference_next20_exposure_pct"] == 10.5
    assert last["candidate_next20_return_pct"] is None


def test_residual_index_alias_is_preperiod_only_and_validates_request_hash():

    body = json.dumps(
        {
            "data": [
                {
                    "EOD_INDEX_NAME": "S&P CNX 500",
                    "EOD_TIMESTAMP": "02-JAN-2012",
                    "EOD_CLOSE_INDEX_VAL": 3800.0,
                }
            ]
        }
    )
    r = {
        "url": "https://www.nseindia.com/api/historicalOr/indicesHistory?indexType=NIFTY+500&from=01-01-2012&to=31-03-2012",
        "start": "2012-01-01",
        "end": "2012-03-31",
        "row_count": 1,
        "raw_response": body,
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
    }
    assert official_nifty500_price_responses([r], warmup=True) == {
        date(2012, 1, 2): 3800.0
    }
    with pytest.raises(ValueError, match="different benchmark"):
        official_nifty500_price_responses([r])
    with pytest.raises(ValueError, match="provenance"):
        official_nifty500_price_responses([{**r, "sha256": "0" * 64}], warmup=True)
    with pytest.raises(ValueError, match="reported coverage"):
        official_nifty500_price_responses([{**r, "row_count": 2}], warmup=True)


def test_residual_raw_returns_track_action_units_and_reset_on_missing_day():

    dates = [date(2013, 1, day) for day in (2, 3, 4, 7, 8)]
    bars = {
        d: SimpleNamespace(close=c, volume=100)
        for d, c in zip(dates, (100, 50, 55, 50, 55), strict=True)
    }
    returns = list(residual_stock_returns(dates, bars, {dates[1]: 2}, {dates[2]}))
    assert returns[:4] == [None, 0.0, None, None]
    assert returns[-1] == pytest.approx(0.1)


def test_residual_comparison_preserves_full_raw_pool_and_matches_covered_names():

    raw = {"A": 0.9, "B": 0.7, "C": 0.4}
    sectors = {"A": "Bank", "B": "Bank", "C": "Bank"}
    alternative = {"B": 0.9, "C": 0.1}
    full = residual_shortlists(raw, alternative, alternative, sectors, strict=False)
    strict = residual_shortlists(raw, alternative, alternative, sectors, strict=True)
    assert full["raw"] == ["A", "B"]
    assert strict["raw"] == ["B", "C"]
    assert all(set(picks) == {"B", "C"} for picks in strict.values())


def test_paper_breadth_includes_short_or_gapped_names_but_entry_requires_241_exact_sessions():

    days = [date(2025, 1, 1) + timedelta(days=2 * i) for i in range(241)]
    day = days[-1]
    names = {"UP": 0.25, "DOWN": -0.14, "SHORT": -0.12, "GAP": 0.10}
    prices = {
        name: [
            w.DailyBar(d, v, v + 4, v - 4, v, 5_000_000)
            for i, d in enumerate(days)
            for v in [150 + i * rate]
        ]
        for name, rate in names.items()
    }
    prices["SHORT"] = prices["SHORT"][-60:]
    prices["GAP"].pop(90)
    for count, breadth, exposure in ((3, 100 / 3, 0.5), (4, 50, 1.0)):
        members = {
            f"ID{n}": (name, f"Industry {n}")
            for n, name in enumerate(tuple(prices)[:count])
        }
        sectors = dict(members.values())
        bars = {name: prices[name] for name in sectors}
        raw = {name: w.prepare_symbol_series(rows[-1:]) for name, rows in bars.items()}
        shortlist, paper = research.paper_watch_selection(day, members, raw, bars, days)
        historical = research.membership_cross_section(
            (
                {name: w.prepare_symbol_series(rows) for name, rows in bars.items()},
                (tuple(days),),
                sectors,
                SimpleNamespace(
                    snapshot_for=lambda _, sectors=sectors: SimpleNamespace(
                        members=set(sectors)
                    )
                ),
                (day,),
            )
        )
        target = research.rotation.targets(
            historical, 0, raw_series=raw, peer_relative=True
        )["breadth"]
        assert paper["breadth_pct"] == pytest.approx(breadth)
        assert historical[1][4][day] == pytest.approx(breadth)
        assert shortlist == list(target) == ["UP"]
        assert target["UP"] * 10 == pytest.approx(exposure)
    off_date = days[90] + timedelta(days=1)
    correct = prices["GAP"][89]
    prices["GAP"].insert(
        90,
        w.DailyBar(
            off_date,
            correct.open,
            correct.high,
            correct.low,
            correct.close,
            correct.volume,
        ),
    )
    with pytest.raises(ValueError, match="off-calendar"):
        research.paper_watch_selection(day, members, raw, prices, days)
    replacement = prices["GAP"].pop(90)
    assert replacement.session == off_date
    terminal = prices["GAP"][-1]
    prices["GAP"][-1] = w.DailyBar(
        day,
        terminal.open,
        terminal.high,
        terminal.low,
        terminal.close,
        terminal.volume + 1,
    )
    with pytest.raises(ValueError, match="closing volume"):
        research.paper_watch_selection(day, members, raw, prices, days)


def test_followup_keeps_action_unknown_and_provisional_prices_separate(tmp_path):

    isin, first, end = "INE002A01018", date(2026, 1, 1), date(2026, 1, 6)
    close = datetime(2026, 1, 6, 10, tzinfo=UTC)
    anchor = SimpleNamespace(close=Decimal("100"))
    entry = SimpleNamespace(open=Decimal("103"))
    terminal = SimpleNamespace(close=Decimal("109"))
    missing = inspect_actions(tmp_path, isin, first, end, close)
    assert "provisional_raw_price_diagnostic" not in paper_followup_payoff(
        anchor, entry, terminal, missing["state"]
    )
    snapshot = CorporateActionSnapshotV1(
        1,
        isin,
        "upstox-fundamentals-v2",
        "corporate-actions-v1",
        close + timedelta(hours=1),
        (),
    )
    raw = snapshot.canonical_json_bytes()
    folder = (
        tmp_path
        / "corporate_action_snapshots"
        / f"isin={isin}"
        / f"sha256={hashlib.sha256(raw).hexdigest()}"
    )
    folder.mkdir(parents=True)
    (folder / "snapshot.json").write_bytes(raw)
    unknown = inspect_actions(tmp_path, isin, first, end, close)
    result = paper_followup_payoff(anchor, entry, terminal, unknown["state"])
    assert result["state"] == "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN"
    assert "net_return_pct" not in result
    diagnostic = result["provisional_raw_price_diagnostic"]
    assert diagnostic["state"] == "PROVISIONAL_RAW_OBSERVED"
    assert diagnostic["net_return_pct"]["25"] == pytest.approx(
        100 * (109 * 0.99875 - 103 * 1.00125) / (103 * 1.00125)
    )
    assert diagnostic["net_return_pct"]["25"] > diagnostic["net_return_pct"]["50"]
    above = SimpleNamespace(open=Decimal("103.01"))
    assert (
        paper_followup_payoff(anchor, above, terminal, unknown["state"])[
            "provisional_raw_price_diagnostic"
        ]["state"]
        == "PROVISIONAL_RAW_ENTRY_ABOVE_LIMIT"
    )
    assert paper_followup_payoff(
        anchor, above, terminal, "UNAVAILABLE_ACTION_IN_WINDOW"
    ) == {
        "state": "UNAVAILABLE_ACTION_IN_WINDOW",
    }
    stale = inspect_actions(tmp_path, isin, first, end, close + timedelta(hours=2))
    assert "provisional_raw_price_diagnostic" not in paper_followup_payoff(
        anchor, entry, terminal, stale["state"]
    )


def test_followup_quote_distinguishes_identity_change_from_missing_and_duplicate():

    isin = "INE000A01000"
    original = SimpleNamespace(symbol="ALPHA", isin=isin, series="EQ", volume=50)
    renamed = SimpleNamespace(symbol="BETA", isin=isin, series="EQ", volume=50)
    archive = SimpleNamespace(rows=[original], invalid_keys=set())
    evidence = {"state": "PRICE_VERIFIED", "archive": archive}
    assert paper_followup_quote(evidence, "ALPHA", isin) == ("PRICE_VERIFIED", original)
    archive.rows[:] = [renamed]
    assert paper_followup_quote(evidence, "ALPHA", isin) == ("IDENTITY_CHANGED", None)
    archive.rows.clear()
    assert paper_followup_quote(evidence, "ALPHA", isin) == (
        "INSTRUMENT_PRICE_MISSING",
        None,
    )
    archive.rows[:] = [original, original]
    assert paper_followup_quote(evidence, "ALPHA", isin) == ("IDENTITY_AMBIGUOUS", None)


def test_linked_watchlist_morning_refuses_missing_wrong_or_late_inception(tmp_path):

    day = date(2026, 12, 16)
    decision = paper_watch_decision(day, None, ["ALPHA"], {}, "a" * 64)
    retain_paper_replay(tmp_path, decision)
    with pytest.raises(ValueError, match="inception unavailable"):
        paper_morning(tmp_path, day, day + timedelta(days=1))
    retain_paper_inception(tmp_path, day + timedelta(days=1), {})
    with pytest.raises(
        ValueError, match="inception digest, profile or session mismatch"
    ):
        paper_morning(tmp_path, day, day + timedelta(days=1))


def test_paper_morning_cannot_skip_a_disputed_session(tmp_path):

    day = date(2026, 12, 16)
    stamp = datetime(2026, 12, 16, tzinfo=UTC)
    first = day - timedelta(days=2)
    trading = (stamp, "a", first, day, {first, first + timedelta(days=1), day})
    closed = (stamp, "b", first, day, {first, day})
    for pair in ((trading, closed), (closed, trading)):
        with pytest.raises(ValueError, match="adjacent paper session"):
            paper_calendar_pair(tmp_path, day, morning=True, calendar=pair)
    updated = (stamp + timedelta(minutes=1), *closed[1:])
    assert paper_calendar_pair(
        tmp_path, day, morning=True, calendar=(trading, closed, updated)
    ) == (first, day)


def test_followup_calendar_cutoff_and_bounded_action_revision(tmp_path):

    day = date(2026, 1, 5)
    stamp = datetime(2026, 1, 5, 12, tzinfo=UTC)
    start = datetime(2026, 1, 5, 4, tzinfo=UTC)
    end = datetime(2026, 1, 5, 10, tzinfo=UTC)
    directory = tmp_path / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True)
    payload = {
        "sessions": [
            {
                "trade_date": str(day),
                "open_at": start.isoformat(),
                "close_at": end.isoformat(),
            }
        ]
    }
    digest = paper_digest(payload)
    (directory / f"{digest}.json").write_text(json.dumps(payload, sort_keys=True))
    schedule = ((stamp, digest, day, day, frozenset({day})),)
    assert (
        paper_followup_calendar(tmp_path, schedule, day, stamp - timedelta(seconds=1))[
            "state"
        ]
        == "CALENDAR_UNKNOWN"
    )
    assert (
        paper_followup_calendar(tmp_path, schedule, day + timedelta(days=1), stamp)[
            "state"
        ]
        == "CALENDAR_UNKNOWN"
    )
    assert paper_followup_calendar(tmp_path, schedule, day, stamp)["close"] == end
    notice = [
        {
            "symbol": "ALPHA",
            "isin": "INE000A01000",
            "exDate": "05-Jan-2026",
            "subject": "Split",
        }
    ]
    receipt = retain(tmp_path, day, day, json.dumps(notice).encode(), stamp, None)
    assert paper_followup_action_notices(
        tmp_path, day, day + timedelta(days=4), stamp
    ) == [
        (receipt["identity"], ((day, "ALPHA", "INE000A01000"),)),
    ]
    assert (
        paper_followup_action_notices(
            tmp_path, day, day + timedelta(days=4), stamp - timedelta(seconds=1)
        )
        == []
    )


def test_followup_matures_without_crossing_calendar_gap_and_keeps_price_correction(
    tmp_path, monkeypatch
):

    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    day = date(2026, 1, 1)
    name, isin = "ALPHA", "INE002A01018"
    decision = r.paper_watch_decision(day, None, [name], {"bhavcopy_sha256": "a" * 64})
    retained = directory / f"paper-rank-first-{day}.json"
    retained.write_text(
        json.dumps({"decision": decision, "recorded_at": "2026-01-01T11:00:00+00:00"})
    )
    days = [day + timedelta(days=n) for n in range(21)]
    gap = set()
    late = set()
    correction = set()

    def timing(_, _schedules, current, _cutoff):
        if current in gap or current not in days:
            return {"state": "CALENDAR_UNKNOWN"}
        opening = datetime.combine(current, time(4), tzinfo=UTC)
        if current in late:
            opening = datetime.combine(day, time(10, 30), tzinfo=UTC)
        return {
            "state": "TRADING",
            "open": opening,
            "close": datetime.combine(current, time(10), tzinfo=UTC),
            "digests": ["d" * 64],
        }

    def prices(_provider, current, _closed, _cutoff, pinned=None):
        source = SimpleNamespace(
            symbol=name,
            isin=isin,
            series="EQ",
            volume=100,
            open=Decimal("100"),
            close=Decimal("102" if current in correction or current != day else "100"),
        )
        return {
            "state": "PRICE_VERIFIED",
            "digest": pinned or ("f" if current in correction else "b") * 64,
            "archive": SimpleNamespace(rows=[source], invalid_keys=set()),
        }

    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: ())
    monkeypatch.setattr(r, "paper_followup_calendar", timing)
    monkeypatch.setattr(r, "paper_followup_identities", lambda *_: {name: isin})
    monkeypatch.setattr(r, "paper_followup_archive", prices)
    gap.add(days[3])
    pending = r.paper_measure_watchlist(tmp_path, day)
    assert pending["counts"]["5"] == {"PENDING_CALENDAR_EVIDENCE": 1}
    assert pending["rows"][0]["completed_sessions"] == 2
    gap.clear()
    late.add(days[1])
    assert r.paper_measure_watchlist(tmp_path, day)["counts"]["5"] == {
        "LATE_DECISION": 1
    }
    late.clear()
    before = r.paper_measure_watchlist(tmp_path, day)
    assert before["counts"]["5"] == {"UNAVAILABLE_ACTION_SNAPSHOT": 1}
    assert before["provisional_counts"] == {"5": {}, "20": {}}
    snapshot = CorporateActionSnapshotV1(
        1,
        isin,
        "upstox-fundamentals-v2",
        "corporate-actions-v1",
        datetime(2026, 1, 21, 12, tzinfo=UTC),
        (),
    )
    raw = snapshot.canonical_json_bytes()
    folder = (
        tmp_path
        / "corporate_action_snapshots"
        / f"isin={isin}"
        / f"sha256={hashlib.sha256(raw).hexdigest()}"
    )
    folder.mkdir(parents=True)
    (folder / "snapshot.json").write_bytes(raw)
    previous = tmp_path / "first-followup.json"
    previous.write_text(json.dumps(before))
    correction.add(days[5])
    after = r.paper_measure_watchlist(tmp_path, day, previous)
    assert after["counts"] == {
        "5": {"UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN": 1},
        "20": {"UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN": 1},
    }
    assert after["provisional_counts"] == {
        "5": {"PROVISIONAL_RAW_OBSERVED": 1},
        "20": {"PROVISIONAL_RAW_OBSERVED": 1},
    }
    assert after["corrected_price_sessions"] == [str(days[5])]
    assert after["prior_followup_digest"] == before["digest"]
    assert after["revised_action_evidence"] == [
        {"symbol": name, "horizon": h} for h in (5, 20)
    ]
    retained.write_text(
        json.dumps({"decision": decision, "recorded_at": "2026-01-01T11:01:00+00:00"})
    )
    with pytest.raises(ValueError, match="previous paper follow-up"):
        r.paper_measure_watchlist(tmp_path, day, previous)


def test_followup_reconciles_next_open_before_horizons_with_retained_zip(
    tmp_path, monkeypatch
):
    day, following = date(2024, 1, 4), date(2024, 1, 5)

    def at(session, hour):
        return datetime.combine(session, time(hour), UTC)

    symbols = {"ALPHA": "INE002A01018", "BETA": "INE467B01029", "GAMMA": "INE009A01021"}
    provider = r.NseBhavcopyProvider(storage_root=tmp_path)

    def store_archive(session, rows, retrieved):
        csv_header = (
            "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,"
            "OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol,"
            "TtlTrfVal,TtlNbOfTxsExctd"
        )
        csv_rows = [
            f"{session},{session},CM,NSE,STK,{instrument},{isin},{name},EQ,"
            f"{opening},110,100,105,105,100,500,52500,20"
            for instrument, (name, isin, opening) in enumerate(rows, 1)
        ]
        blob = io.BytesIO()
        with ZipFile(blob, "w") as zipped:
            zipped.writestr(
                f"BhavCopy_NSE_CM_0_0_0_{session:%Y%m%d}_F_0000.csv",
                "\n".join([csv_header, *csv_rows]),
            )
        body = blob.getvalue()
        source = provider._parse_session(session, body)
        provider._write_cached_session(source, body)
        receipt = provider._cache_directory(session) / f"{source.sha256}.json"
        captured = json.loads(receipt.read_bytes())
        receipt.write_text(
            json.dumps({**captured, "retrieved_at": retrieved.isoformat()})
        )
        return source.sha256

    anchor_digest = store_archive(
        day, [(s, i, "105") for s, i in symbols.items()], at(day, 11)
    )
    next_rows = [
        ("ALPHA", symbols["ALPHA"], "108.15"),
        ("BETA", symbols["BETA"], "108.16"),
        ("RENAMED", symbols["GAMMA"], "106"),
    ]
    opening_digest = store_archive(following, next_rows, at(following, 11))
    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    sealed = r.paper_watch_decision(
        day, following, list(symbols), {"bhavcopy_sha256": anchor_digest}
    )
    retained = directory / f"paper-rank-first-{day}.json"
    retained.write_text(
        json.dumps({"decision": sealed, "recorded_at": at(day, 12).isoformat()})
    )
    original = retained.read_bytes()

    calendar_directory = tmp_path / "calendar-schedules" / "sha256"
    calendar_directory.mkdir(parents=True)
    calendar = {
        "sessions": [
            {
                "trade_date": str(d),
                "open_at": at(d, 4).isoformat(),
                "close_at": at(d, 10).isoformat(),
            }
            for d in (day, following)
        ]
    }
    calendar_digest = r.paper_digest(calendar)
    (calendar_directory / f"{calendar_digest}.json").write_text(
        json.dumps(calendar, sort_keys=True)
    )
    monkeypatch.setattr(
        r,
        "verified_paper_schedules",
        lambda _: ((at(day, 11), calendar_digest, day, following, {day, following}),),
    )
    monkeypatch.setattr(r, "paper_followup_identities", lambda *_: symbols)

    preclose = r.paper_measure_watchlist(tmp_path, day, as_of=at(following, 9))
    assert preclose["next_open"]["counts"] == {"SESSION_NOT_CLOSED": 3}
    assert r.paper_measure_watchlist(tmp_path, day, as_of=at(following, 10))[
        "next_open"
    ]["counts"] == {
        "PRICE_RETAINED_AFTER_CUTOFF": 3,
    }
    at_first_quote = r.paper_measure_watchlist(tmp_path, day, as_of=at(following, 11))
    assert at_first_quote["next_open"]["counts"] == {
        "OPEN_PRICE_OBSERVED": 2,
        "IDENTITY_CHANGED": 1,
    }
    assert at_first_quote["next_open"]["provisional_counts"] == {}
    assert at_first_quote["price_sources"][str(following)]["digest"] == opening_digest

    for isin in symbols.values():
        snapshot = CorporateActionSnapshotV1(
            1,
            isin,
            "upstox-fundamentals-v2",
            "corporate-actions-v1",
            at(following, 12),
            (),
        )
        raw = snapshot.canonical_json_bytes()
        path = (
            tmp_path
            / "corporate_action_snapshots"
            / f"isin={isin}"
            / f"sha256={hashlib.sha256(raw).hexdigest()}"
        )
        path.mkdir(parents=True)
        (path / "snapshot.json").write_bytes(raw)

    provisional = r.paper_measure_watchlist(tmp_path, day, as_of=at(following, 12))
    rows = provisional["next_open"]["rows"]
    assert rows[0]["official_open"] == "108.15"
    assert rows[0]["provisional_opening_diagnostic"][
        "opening_gap_pct"
    ] == pytest.approx(3)
    assert provisional["next_open"]["provisional_counts"] == {
        "PROVISIONAL_RAW_OPEN_WITHIN_LIMIT": 1,
        "PROVISIONAL_RAW_OPEN_ABOVE_LIMIT": 1,
    }
    assert provisional["counts"] == {
        "5": {"PENDING_SESSIONS": 3},
        "20": {"PENDING_SESSIONS": 3},
    }
    assert all("net_return_pct" not in row for row in rows)

    notice = [
        {
            "symbol": "BETA",
            "isin": symbols["BETA"],
            "exDate": "05-Jan-2024",
            "subject": "Split",
        }
    ]
    retain(
        tmp_path,
        following,
        following,
        json.dumps(notice).encode(),
        at(following, 13),
        None,
    )
    earlier_report = tmp_path / "opening-followup.json"
    earlier_report.write_text(json.dumps(provisional))
    revised = r.paper_measure_watchlist(
        tmp_path, day, earlier_report, as_of=at(following, 13)
    )
    newer = revised["next_open"]["rows"][1]
    assert newer["state"] == "UNAVAILABLE_ACTION_IN_WINDOW"
    assert (
        "official_open" not in newer and "provisional_opening_diagnostic" not in newer
    )
    assert revised["next_open_changes"] == [
        {
            "symbol": "BETA",
            "prior": "OPEN_PRICE_OBSERVED",
            "current": "UNAVAILABLE_ACTION_IN_WINDOW",
        }
    ]
    assert (
        r.paper_measure_watchlist(tmp_path, day, as_of=at(following, 12)) == provisional
    )
    assert (
        r.paper_measure_watchlist(tmp_path, day, as_of=at(following, 11))
        == at_first_quote
    )
    assert retained.read_bytes() == original


def test_paper_forecast_baseline_admits_only_strictly_prior_matured_native_labels(
    tmp_path, monkeypatch
):
    current = r.paper_pooled_forecast_baseline(date(2026, 12, 17))
    equal_maturity = r.paper_pooled_forecast_baseline(date(2026, 12, 14))
    assert current["observed_labels"] == 5208
    assert current["positive_labels"] == {"25": 2747, "50": 2692}
    assert current["observed_review_dates"] == 589
    assert equal_maturity["latest_admitted_maturity"] < "2026-12-14"
    assert equal_maturity["historical_status_counts"]["not_prior_matured"] > 0
    assert r.paper_pooled_forecast_baseline(date(2015, 1, 2))["pooled_probability"] == {
        "25": None,
        "50": None,
    }
    monkeypatch.setattr(r.study, "HERE", tmp_path)
    (tmp_path / r.PAPER_FORECAST_SOURCE).write_text("{}")
    with pytest.raises(ValueError, match="frozen native shortlist"):
        r.paper_pooled_forecast_baseline(date(2026, 12, 17))


def test_prospective_forecast_receipt_rejects_late_or_substituted_evidence_and_scores_only_verified(
    tmp_path, monkeypatch
):
    day, following = (date(2026, 12, n) for n in (17, 18))
    upcoming = [following + timedelta(days=offset) for offset in range(31)]
    trading = [d for d in upcoming if d.weekday() < 5][:20]
    maturity = trading[-1]
    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)

    def at(d, hour):
        return datetime.combine(d, time(hour), UTC)

    current = [at(following, 3)]
    clock_steps = []

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return (clock_steps.pop(0) if clock_steps else current[0]).astimezone(tz)

    monkeypatch.setattr(r, "datetime", Clock)
    seed = r.retain_paper_inception(directory, day, {})
    names = {
        "A": "INE002A01018",
        "B": "INE467B01029",
        "C": "INE009A01021",
        "D": "INE237A01036",
        "E": "INE155A01022",
    }
    watch = r.paper_watch_decision(day, following, list(names), {}, seed["digest"])

    def write_envelope(path, decision, recorded):
        envelope = {"decision": decision, "recorded_at": recorded.isoformat()}
        path.write_text(
            json.dumps({**envelope, "receipt_digest": r.paper_digest(envelope)})
        )

    watch_file = directory / f"paper-rank-first-{day}.json"
    write_envelope(watch_file, watch, at(day, 11))
    original = watch_file.read_bytes()
    monkeypatch.setattr(
        r,
        "verified_paper_schedules",
        lambda _: ((at(day, 10), "d" * 64, day, following, {day, following}),),
    )
    monkeypatch.setattr(r, "paper_reference_phase", lambda *_: (day, 2963, 2963, ()))
    monkeypatch.setattr(r, "paper_followup_identities", lambda *_: names)
    monkeypatch.setattr(
        r,
        "paper_followup_calendar",
        lambda _r, _s, d, _t: {
            "state": "TRADING",
            "open": at(d, 4),
            "close": at(d, 10),
            "digests": ["d" * 64],
        },
    )
    receipt = directory / f"paper-rank-first-forecast-{day}.json"
    clock_steps.extend((at(following, 3), at(following, 4)))
    with pytest.raises(ValueError, match="retention missed the opening cutoff"):
        r.retain_paper_forecast(tmp_path, day)
    assert not receipt.exists()
    clock_steps.extend((at(following, 3), at(following, 3), at(following, 4)))
    with pytest.raises(ValueError, match="retention missed the opening cutoff"):
        r.retain_paper_forecast(tmp_path, day)
    assert not receipt.exists()
    saved = r.retain_paper_forecast(tmp_path, day)
    assert saved["forecast_scope"] == "off_review"
    assert saved["ranks"] == [
        {"rank": rank, "symbol": name, "isin": isin}
        for rank, (name, isin) in enumerate(names.items(), 1)
    ]
    first_bytes = receipt.read_bytes()
    assert r.retain_paper_forecast(tmp_path, day) == saved
    assert receipt.read_bytes() == first_bytes
    current[0] = at(following, 4)
    with pytest.raises(ValueError, match="opening that has not occurred"):
        r.retain_paper_forecast(tmp_path, day)
    write_envelope(receipt, saved, current[0])
    with pytest.raises(ValueError, match="late paper forecast"):
        r.read_paper_forecast(receipt)
    receipt.write_bytes(first_bytes)

    cutoff = at(maturity, 11)
    current[0] = cutoff
    outcomes = [
        {"symbol": name, "isin": isin, "horizon": 20, "state": state}
        for (name, isin), state in zip(
            names.items(),
            (
                "OBSERVED",
                "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN",
                "ENTRY_ABOVE_LIMIT",
                "PENDING_SESSIONS",
                "UNAVAILABLE_ACTION_IN_WINDOW",
            ),
            strict=True,
        )
    ]
    outcomes[0].update(
        completed_sessions=20,
        entry_session=str(following),
        terminal_session=str(maturity),
        action_evidence={
            "state": "VERIFIED_NO_ACTION",
            "snapshot_sha256": "b" * 64,
            "retrieved_at": cutoff.isoformat(),
        },
        entry_open="100",
        entry_limit="103",
        net_return_pct={"25": 0.2, "50": -0.1},
    )
    outcomes[1]["provisional_raw_price_diagnostic"] = {
        "state": "PROVISIONAL_RAW_OBSERVED",
        "net_return_pct": {"25": 10, "50": 9},
    }
    report = {
        "schema": "rank-first-paper-followup@v1",
        "decision_digest": watch["digest"],
        "decision_session": str(day),
        "inception_digest": seed["digest"],
        "profile": watch["profile"],
        "as_of": cutoff.isoformat(),
        "rows": outcomes,
        "digest": "synthetic-followup",
        "calendar_facts": {
            str(d): ["TRADING", at(d, 4).isoformat(), at(d, 10).isoformat()]
            if d in trading
            else ["CLOSED", None, None]
            for d in upcoming
            if d <= maturity
        },
        "price_sources": {
            str(d): {
                "state": "PRICE_VERIFIED",
                "retrieved_at": at(d, 11).isoformat(),
                "digest": "a" * 64,
            }
            for d in trading
        },
    }
    monkeypatch.setattr(r, "paper_measure_watchlist", lambda *_a, **_kw: report)
    evidence = r.score_paper_forecasts(tmp_path)
    rows = evidence["scopes"]["off_review"]
    assert rows["outcome_counts"] == {
        "VERIFIED_MATURE": 1,
        "PROVISIONAL_EXCLUDED": 1,
        "ENTRY_ABOVE_LIMIT": 1,
        "PENDING_SESSIONS": 1,
        "UNAVAILABLE_ACTION_IN_WINDOW": 1,
    }
    assert rows["costs"]["25"]["pooled"]["brier"] == pytest.approx(
        (1 - saved["baseline"]["pooled_probability"]["25"]) ** 2
    )
    assert rows["costs"]["50"]["pooled"]["brier"] == pytest.approx(
        saved["baseline"]["pooled_probability"]["50"] ** 2
    )
    assert rows["costs"]["25"]["fixed_50_percent"]["brier"] == 0.25
    assert (
        evidence["scopes"]["scheduled_review"]["costs"]["25"]["pooled"]["scored"] == 0
    )

    missing_day = str(trading[5])
    lost_quote = report["price_sources"].pop(missing_day)
    assert (
        r.score_paper_forecasts(tmp_path)["scopes"]["all"]["outcome_counts"][
            "UNVERIFIED_MATURITY_OR_PAYOFF"
        ]
        == 1
    )
    report["price_sources"][missing_day] = lost_quote
    outcomes[0]["action_evidence"]["retrieved_at"] = (
        cutoff + timedelta(seconds=1)
    ).isoformat()
    assert (
        r.score_paper_forecasts(tmp_path)["scopes"]["all"]["outcome_counts"][
            "UNVERIFIED_MATURITY_OR_PAYOFF"
        ]
        == 1
    )
    outcomes[0]["action_evidence"]["retrieved_at"] = cutoff.isoformat()

    outcomes[1]["isin"] = names["A"]
    invalid = r.score_paper_forecasts(tmp_path)
    assert "substituted" in invalid["invalid_receipts"][0]["reason"]
    assert invalid["scopes"]["all"]["costs"]["25"]["pooled"]["scored"] == 0
    outcomes[1]["isin"] = names["B"]
    different = {**saved, "baseline": {**saved["baseline"], "source_sha256": "0" * 64}}
    different["digest"] = r.paper_digest(
        {k: v for k, v in different.items() if k != "digest"}
    )
    write_envelope(receipt, different, at(following, 3))
    assert (
        "source" in r.score_paper_forecasts(tmp_path)["invalid_receipts"][0]["reason"]
    )
    assert watch_file.read_bytes() == original


def test_all_timing_offsets_cover_each_session_phase_once_and_gross_opposing_fills():

    phases = timing_review_sleeves()
    assert phases["offset_0"] == (0, 5, 10, 15)
    assert sorted(phase for p in range(5) for phase in phases[f"offset_{p}"]) == list(
        range(20)
    )
    assert phases["twenty_sleeves"] == tuple(range(20))
    day = date(2026, 1, 6)
    fills = [
        (day, "OPEN", "A", "BUY", 5, 100, 0.5, "0"),
        (day, "OPEN", "A", "SELL", 8, 100, 0.8, "5"),
        (day, "OPEN", "B", "BUY", 12, 50, 0.6, "10"),
        (day, "CLOSE", "A", "SELL", 2, 100, 0.2, "15"),
    ]
    assert opposite_open_fills(fills) == {
        "security_open_collisions": 1,
        "opposing_gross_one_side_inr": 500,
        "opposing_shares": 5,
    }


def test_new_paper_receipts_bind_recorded_at_and_refuse_downgrade(tmp_path):

    day = date(2026, 12, 17)
    row = paper_watch_decision(day, None, ["ALPHA"], {})
    retain_paper_replay(tmp_path, row)
    path = tmp_path / f"paper-rank-first-{day}.json"
    assert read_paper_replay(path) == row
    record = json.loads(path.read_bytes())
    record["recorded_at"] = "2026-12-17T01:00:00+00:00"
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="receipt digest"):
        read_paper_replay(path)
    del record["receipt_digest"]
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="receipt digest"):
        read_paper_replay(path)


def test_be_mark_requires_preceding_exact_unambiguous_eq_identity_and_current_volume():

    isin, other = "INE000A01000", "INE001B01000"
    days = [date(2021, 6, 1) + timedelta(days=i) for i in range(7)]
    observations = defaultdict(dict)
    state = {}

    def row(series, volume=10, symbol="A", identity=isin):
        return SimpleNamespace(
            series=series, volume=volume, symbol=symbol, isin=identity, close=101
        )

    candidates = (
        [row("BE")],
        [row("EQ")],
        [row("BE", volume=0)],
        [row("BE", symbol="NEW")],
        [row("BE"), row("EQ", identity=other)],
        [row("BE")],
        [row("BE")],
    )
    for day, quotes in zip(days, candidates, strict=True):
        observe_equity_series_marks(
            SimpleNamespace(
                rows=quotes, session=day, sha256=str(day), invalid_keys=set()
            ),
            {isin},
            state,
            observations,
            defaultdict(set),
        )
    assert set(observations) == {days[5], days[6]}
    series = SimpleNamespace(date_to_idx={days[1]: 0, days[6]: 1})
    marks, audit = timing_be_valuation_marks(
        {"A": series}, {isin: "A"}, observations, days
    )
    assert marks == {days[5]: {"A": 101.0}}
    assert audit[days[5]]["A"]["isin"] == isin
    assert audit[days[5]]["A"]["sha256"] == str(days[5])


def test_be_marks_only_revalue_existing_units_and_exit_stays_on_eq_open():

    days = [date(2021, 6, 1) + timedelta(days=i) for i in range(5)]
    a = w.prepare_symbol_series(
        [
            w.DailyBar(days[i], v, v, v, v, 200000)
            for i, v in ((0, 100), (1, 100), (4, 130))
        ]
    )
    b = w.prepare_symbol_series(
        [w.DailyBar(days[i], 100, 100, 100, 100, 200000) for i in (0, 1, 4)]
    )
    data = {"A": a, "B": b}
    panel = data, (days, {}), {}, SimpleNamespace(), days
    orders = {0: {"breadth": {"A": 0.2}}, 2: {"breadth": {"B": 0.2}}}
    fills, reasons = [], []
    marks = {days[2]: {"A": 120}, days[3]: {"A": 125, "B": 115}}
    curve, *_ = simulate(
        panel,
        orders,
        "breadth",
        0,
        25,
        {},
        capital=1000,
        fills=fills,
        fill_reasons=reasons,
        gap_marks=marks,
        whole_shares=True,
        review_schedule={days[0]: 0, days[2]: 0},
    )
    assert [(fill[0], fill[2], fill[3], fill[5]) for fill in fills] == [
        (days[1], "A", "BUY", 100),
        (days[4], "A", "SELL", 130),
    ]
    assert reasons[-1][-1] == "mark_gap_exit"
    raw = [
        dict(
            zip(
                (
                    "day",
                    "phase",
                    "symbol",
                    "side",
                    "quantity",
                    "price",
                    "fee",
                    "sleeve",
                ),
                (str(f[0]), *f[1:]),
                strict=True,
            )
        )
        for f in fills
    ]
    reconciled = reconstruct(
        days,
        data,
        panel[1],
        raw,
        25,
        starting_equity=1000,
        gap_marks=marks,
        verified_close_marks=marks,
    )
    assert [r["nav"] for r in reconciled] == pytest.approx(curve[1:])
    assert reconciled[2]["verified_close_positions"] == {"A": 2}
    assert reconciled[3]["verified_close_positions"] == {"A": 2}
    assert reconciled[2]["unpriced_positions"] == {}
    assert a.date_to_idx.keys() == {days[0], days[1], days[4]}


def test_timing_removes_inherited_non_eq_bars_before_features_and_fills():

    days = [date(2021, 6, 1) + timedelta(days=i) for i in range(3)]
    full = w.prepare_symbol_series(
        [
            w.DailyBar(day, value, value, value, value, 1000)
            for day, value in zip(days, (100, 900, 110), strict=True)
        ]
    )
    data = {"A": full, "NOEQ": full}
    cross = (days, {}, {}, {}, {})
    panel = (
        data,
        cross,
        {"A": "Industry", "NOEQ": "Industry"},
        SimpleNamespace(snapshot_for=lambda _: None),
        days,
    )
    cleaned, featured, removed, projections = timing_eq_feature_panel(
        panel,
        panel,
        {"INE000A01000": "A", "INE001B01000": "NOEQ"},
        {"INE000A01000": {days[0], days[-1]}},
        {},
    )
    assert not projections
    assert removed == {"A": [days[1]], "NOEQ": days}
    assert list(cleaned[0]) == list(featured[0]) == ["A"]
    assert tuple(bar.close for bar in cleaned[0]["A"].bars) == (100, 110)
    assert tuple(bar.close for bar in featured[0]["A"].bars) == (100, 110)
    assert len(panel[0]["A"].bars) == 3


def test_timing_eq_feature_scale_carries_split_through_a_removed_bar_only_once():

    days = [date(2021, 6, 1) + timedelta(days=i) for i in range(4)]
    raw = w.prepare_symbol_series(
        [
            w.DailyBar(day, value, value, value, value, 1000)
            for day, value in zip(days, (100, 50, 55, 60), strict=True)
        ]
    )
    panel = (
        {"A": raw},
        (days, {}, {}, {}, {}),
        {"A": "Industry"},
        SimpleNamespace(snapshot_for=lambda _: None),
        days,
    )
    actions = {days[1]: {"A": 2}}
    inputs = panel, panel, {"ID": "A"}, {"ID": {days[0], days[2], days[3]}}, actions
    cleaned, featured, _, moves = timing_eq_feature_panel(
        *inputs, scale_across_gaps=True
    )
    assert moves == [
        {
            "symbol": "A",
            "effective_session": str(days[1]),
            "first_retained_eq_session": str(days[2]),
            "factor": 2,
        }
    ]
    assert [bar.close for bar in cleaned[0]["A"].bars] == [100, 55, 60]
    assert [bar.close for bar in featured[0]["A"].bars] == [100, 110, 120]
    assert [bar.volume for bar in featured[0]["A"].bars] == [1000, 500, 500]
    assert actions == {days[1]: {"A": 2}}
    seven = [(days[0], "OPEN", "OLD", "BUY", 7, 100, 0, "0")]
    evidence = split_successor_units(seven, "OLD", "NEW", days[1], days[2], 5)
    assert evidence["units_before_split"] == 7
    assert evidence["units_transferred_at_close"] == 35
    with pytest.raises(ValueError, match="while its identity was locked"):
        split_successor_units(
            seven + [(days[2], "OPEN", "NEW", "BUY", 1, 22, 0, "0")],
            "OLD",
            "NEW",
            days[1],
            days[2],
            5,
        )


def test_timing_feature_scale_compounds_two_notices_at_first_possible_eq_only():

    days = [date(2021, 6, 1) + timedelta(days=i) for i in range(5)]
    synthetic = {
        "A": SimpleNamespace(
            bars=[SimpleNamespace(session=d) for d in [days[0], days[3], days[4]]]
        )
    }
    actions = {days[1]: {"A": 2, "OTHER": 5}, days[2]: {"A": 3}, days[3]: {"A": 2}}
    rebased, audit = rebase_timing_feature_actions(actions, synthetic)
    assert rebased == {days[1]: {"OTHER": 5}, days[2]: {}, days[3]: {"A": 12}}
    assert [row["factor"] for row in audit] == [2, 3]
    assert actions[days[3]] == {"A": 2}


def test_split_successor_preserves_cost_basis_and_books_only_two_eq_fills():

    days = [date(2022, 3, 22) + timedelta(days=i) for i in range(5)]

    def series(prices):
        return w.prepare_symbol_series(
            [w.DailyBar(days[i], px, px, px, px, 10000) for i, px in prices]
        )

    data = {
        "OLD": series([(0, 100), (1, 100), (2, 20)]),
        "NEW": series([(3, 21), (4, 22)]),
    }
    panel = data, (days, {}), {}, SimpleNamespace(), days
    split = {days[2]: {"OLD": 5}}
    transfers = {days[3]: {"OLD": "NEW"}}
    locks = {days[2]: {"OLD", "NEW"}, days[3]: {"OLD", "NEW"}}
    fills = []
    equity, *_ = simulate(
        panel,
        {0: {"breadth": {"OLD": 0.2}}, 3: {"breadth": {}}},
        "breadth",
        0,
        0,
        {},
        fills=fills,
        capital=1000,
        share_actions=split,
        position_transfers=transfers,
        locked_symbols=locks,
        whole_shares=True,
        review_schedule={days[0]: 0, days[3]: 0},
    )
    assert [(f[0], f[2], f[3], f[4]) for f in fills] == [
        (days[1], "OLD", "BUY", 2),
        (days[4], "NEW", "SELL", 10),
    ]
    assert equity == pytest.approx([1000, 1000, 1000, 1000, 1010, 1020])
    ledger = aggregate(
        terminal_unit_fills(fills, split, transfers), {}, 0, starting_equity=1000
    )
    assert len(ledger["round_trips"]) == 1
    assert ledger["round_trips"][0]["net_pnl"] == pytest.approx(20)


def test_paper_absolute_phase_separates_daily_assessment_from_review_schedule():

    dates = [date(2026, 12, 14) + timedelta(days=i) for i in range(8)]
    calendar = (
        (
            datetime(2026, 12, 21, 12, tzinfo=UTC),
            "e" * 64,
            dates[0],
            dates[-1],
            frozenset(dates[:5] + dates[7:]),
        ),
    )
    index, sessions = paper_absolute_phase(calendar, dates[2], dates[0], 2960)
    assert index == 2962
    assert [x["absolute_index"] for x in sessions] == [2961, 2962]
    index, _ = paper_absolute_phase(calendar, dates[-1], dates[0], 2960)
    assert index == 2965
    with pytest.raises(ValueError, match="lacks verified calendar"):
        paper_absolute_phase(calendar, dates[-1] + timedelta(days=1), dates[0], 2960)


def test_paper_sleeve_preview_reserves_before_fills_and_enforces_existing_industry_cap():

    preview = paper_sleeve_preview(
        ["B", "C"],
        {"B": "one", "C": "one"},
        {"A": 100.0, "B": 20.0, "C": 100.0},
        {"A": 5},
        30,
        100,
    )
    assert preview["sale_proceeds_reserved_inr"] == 0
    assert preview["reductions"] == [{"symbol": "A", "shares": 5}]
    assert [p["symbol"] for p in preview["additions"]] == ["B"]
    assert preview["additions"][0]["shares"] == 1
    assert preview["cash_after_reservation_inr"] > 0
    with pytest.raises(ValueError, match="caps"):
        paper_sleeve_preview(
            ["A", "B", "C"],
            dict.fromkeys("ABC", "one"),
            dict.fromkeys("ABC", 20.0),
            {},
            10000,
            100,
        )


def test_daily_entry_morning_reuses_exact_sealed_off_review_assessment(
    tmp_path, monkeypatch
):

    day, following = date(2026, 1, 5), date(2026, 1, 6)
    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    cash = r.retain_paper_inception(directory, day, {})
    watch = r.paper_watch_decision(day, None, ["A"], {}, cash["digest"])
    (directory / f"paper-rank-first-{day}.json").write_text(
        json.dumps(
            {
                "decision": watch,
                "recorded_at": "2026-01-05T10:30:00+00:00",
            }
        )
    )
    report = {
        "schema": "rank-first-paper-daily-entry@v1",
        "recorded_at": "2026-01-05T11:00:00+00:00",
        "session": str(day),
        "next_session": None,
        "profile": watch["profile"],
        "inception_digest": cash["digest"],
        "watchlist_digest": watch["digest"],
        "review_status": "NO_SCHEDULED_REBALANCE",
        "scheduled_sleeve_preview": None,
        "universe": watch["universe"],
        "signal_candidates": [
            {
                "symbol": "A",
                "isin": "INE002A01018",
                "rank": 1,
                "signal": "QUALIFIED",
                "next_open_entry": "INSUFFICIENT_EVIDENCE",
                "reasons": ["NEXT_SESSION_CALENDAR_UNVERIFIED"],
            }
        ],
        "portfolio_capacity": {
            "status": "NO_VERIFIED_INCEPTION",
            "sleeve_cash_inr": None,
        },
        "daily_reservation_state": "NO_ACCOUNT_RESERVATION",
    }
    original = {**report, "digest": r.paper_digest(report)}
    path = tmp_path / "entry.json"
    path.write_text(json.dumps(original))
    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: ())
    monkeypatch.setattr(r, "paper_calendar_pair", lambda *_a, **_k: (day, following))
    monkeypatch.setattr(
        r,
        "paper_followup_calendar",
        lambda *_: {"open": datetime(2026, 1, 6, 4, tzinfo=UTC)},
    )
    monkeypatch.setattr(
        r, "paper_followup_identities", lambda *_: {"A": "INE002A01018"}
    )
    carried = r.paper_daily_entry_morning(tmp_path, following, path)
    assert carried["decision"] == watch
    assert carried["paper_summary"]["late_projection"] is True
    assert carried["assessment"] == original
    assert carried["action_vetoes"] == []
    notice = json.dumps(
        [{"symbol": "OLD", "isin": "INE002A01018", "exDate": "06-Jan-2026"}]
    ).encode()
    opening = datetime(2026, 1, 6, 4, tzinfo=UTC)
    with monkeypatch.context() as patch:
        # The first schedule became available only at the opening bell.
        patch.setattr(
            r,
            "paper_followup_calendar",
            lambda _root, _calendar, _day, cutoff: (
                {"open": opening}
                if cutoff >= opening
                else {"state": "CALENDAR_UNKNOWN"}
            ),
        )
        with pytest.raises(ValueError, match="pre-open calendar"):
            r.paper_daily_entry_morning(tmp_path, following, path)
    retain(tmp_path, following, following, notice, opening, None)
    assert r.paper_daily_entry_morning(tmp_path, following, path)["action_vetoes"] == []
    prior = retain(
        tmp_path, following, following, notice, opening - timedelta(seconds=1), None
    )
    exchange = r.paper_daily_entry_morning(tmp_path, following, path)
    assert exchange["action_vetoes"] == ["A"]
    assert exchange["nse_action_matches"] == {"A": [prior["identity"]]}
    assert exchange["assessment"] == original
    assert json.loads(path.read_text()) == original
    monkeypatch.setattr(
        r, "paper_action_observations", lambda *_: {"matching_snapshots": ["a" * 64]}
    )
    revised = r.paper_daily_entry_morning(tmp_path, following, path)
    assert revised["action_vetoes"] == ["A"]
    assert revised["assessment"] == original and revised["decision"] == watch
    first = report["signal_candidates"][0]
    for rows in (
        [],
        [first, first],
        [{**first, "rank": 2}],
        [{**first, "symbol": "B"}],
        [{**first, "isin": "INE009A01021"}],
    ):
        changed = {**report, "signal_candidates": rows}
        path.write_text(json.dumps({**changed, "digest": r.paper_digest(changed)}))
        with pytest.raises(ValueError, match="sealed evening shortlist"):
            r.paper_daily_entry_morning(tmp_path, following, path)
    report["recorded_at"] = "2026-01-06T04:00:00+00:00"
    path.write_text(json.dumps({**report, "digest": r.paper_digest(report)}))
    with pytest.raises(ValueError, match="original timely"):
        r.paper_daily_entry_morning(tmp_path, following, path)


def test_daily_fresh_entry_reserves_only_once_and_ignores_potential_sale_proceeds():

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(4)]
    series = SimpleNamespace(
        date_to_idx={d: i for i, d in enumerate(days)},
        bars=[SimpleNamespace(close=100) for _ in days],
    )
    symbols = ["HELD", "FRESH", "SLOW"]
    raw = dict.fromkeys(symbols, series)
    features = (
        raw,
        (days, {}, {}, {}, {days[1]: 40}),
        dict.fromkeys(symbols, "one"),
        None,
        days,
    )
    orders = {1: {"breadth": dict.fromkeys(symbols, 0.05)}}
    states = [
        {
            "sleeve": 0,
            "book": {"HELD": 15},
            "pending": ({"HELD": 15}, {}),
            "cash": 0.0,
            "equity": 1500.0,
            "gross_mark": 1500.0,
            "missing": False,
        },
        {
            "sleeve": 5,
            "book": {},
            "pending": ({}, {}),
            "cash": 5000.0,
            "equity": 5000.0,
            "gross_mark": 0.0,
            "missing": False,
        },
        {
            "sleeve": 10,
            "book": {},
            "pending": ({}, {}),
            "cash": 3000.0,
            "equity": 3000.0,
            "gross_mark": 0.0,
            "missing": False,
        },
    ]
    events = {
        "native_review_days": 0,
        "off_review_days": 0,
        "assessment_counts": Counter(),
        "reservations": [],
    }
    r.reserve_daily_fresh_entries(
        states, raw, features, orders, 1, 0.00125, events, {}, {}, {}, {}
    )
    assert events["assessment_counts"] == {
        "qualified": 3,
        "already_held_or_reserved": 1,
        "reserved": 2,
    }
    assert states[0]["pending"][1] == {}
    assert states[1]["pending"][1] == {"FRESH": (2, 103.0), "SLOW": (2, 103.0)}
    assert states[2]["pending"][1] == {}
    assert all(
        o["opening"] == str(days[2]) and o["review"] == str(days[1])
        for o in events["reservations"]
    )
    assert sum(o["reserved_inr"] for o in events["reservations"]) <= 2500


def test_due_day_preview_uses_fresh_cash_and_does_not_invent_overdue_plans(
    tmp_path, monkeypatch
):

    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    anchor, inception, due, following = (date(2026, 12, d) for d in (14, 16, 21, 22))
    cash = r.retain_paper_inception(directory, inception, {})
    decision = r.paper_watch_decision(
        due,
        str(following),
        ["ALPHA"],
        {"bhavcopy_sha256": "a" * 64},
        cash["digest"],
        target_exposure={"target_pct": 100},
    )
    envelope = {"recorded_at": "2026-12-21T11:00:00+00:00", "decision": decision}
    (directory / f"paper-rank-first-{due}.json").write_text(
        json.dumps(
            {
                **envelope,
                "receipt_digest": r.paper_digest(envelope),
            }
        )
    )
    classified = [(anchor + timedelta(days=n)) for n in [0, 1, 2, 3, 4, 7, 8]]
    monkeypatch.setattr(
        r,
        "verified_paper_schedules",
        lambda _: (
            (
                datetime(2026, 12, 14, 10, tzinfo=UTC),
                "e" * 64,
                anchor,
                following,
                frozenset(classified),
            ),
        ),
    )
    monkeypatch.setattr(
        r,
        "paper_followup_calendar",
        lambda _r, _s, d, _c: {
            "state": "TRADING",
            "open": datetime.combine(d, time(4), tzinfo=UTC),
            "close": datetime.combine(d, time(10), tzinfo=UTC),
        },
    )
    monkeypatch.setattr(
        r,
        "paper_followup_identities",
        lambda *a, **k: {"ALPHA": ("INE002A01018", "Industry")},
    )
    monkeypatch.setattr(r, "paper_followup_archive", lambda *a, **k: {})
    monkeypatch.setattr(
        r,
        "paper_followup_quote",
        lambda *a, **k: ("PRICE_VERIFIED", SimpleNamespace(close=Decimal(100))),
    )
    day_result = r.paper_daily_entry_assessment(
        tmp_path, due, now=datetime(2026, 12, 21, 12, tzinfo=UTC)
    )
    assert day_result["absolute_session_index"] == 2965
    assert day_result["review_due"]
    assert day_result["signal_candidates"][0]["next_open_entry"] == "QUALIFIED"
    assert day_result["scheduled_sleeve_preview"]["additions"][0]["shares"] == 250
    assert day_result["portfolio_capacity"]["holdings"] == []
    old_result = r.paper_daily_entry_assessment(
        tmp_path, due, now=datetime(2026, 12, 22, 12, tzinfo=UTC)
    )
    assert old_result["review_status"] == "EARLIER_REVIEW_NO_RETROACTIVE_PLAN"
    assert old_result["scheduled_sleeve_preview"] is None


def test_explicit_no_order_carry_rechecks_sealed_review_and_completed_session(
    tmp_path, monkeypatch
):
    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    day, following = (date(2026, 12, d) for d in (21, 22))
    anchor, inception = (date(2026, 12, d) for d in (14, 16))
    seed = r.retain_paper_inception(directory, inception, {})

    def stamp(d, hour):
        return datetime.combine(d, time(hour), UTC)

    classified = frozenset(anchor + timedelta(days=n) for n in (0, 1, 2, 3, 4, 7, 8))
    calendar = ((stamp(anchor, 10), "e" * 64, anchor, following, classified),)
    open_at = stamp(following, 4)
    official = {
        "state": "PRICE_VERIFIED",
        "digest": "c" * 64,
        "archive": SimpleNamespace(rows=[1]),
    }
    current_open = [open_at]

    def sealed(path, row, at):
        envelope = {"recorded_at": at.isoformat(), "decision": row}
        path.write_text(
            json.dumps({**envelope, "receipt_digest": r.paper_digest(envelope)})
        )

    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: calendar)
    monkeypatch.setattr(
        r,
        "paper_followup_calendar",
        lambda _, __, d, cutoff: {
            "state": "TRADING",
            "open": current_open[0]
            if d == following and cutoff > open_at
            else stamp(d, 4),
            "close": stamp(d, 10),
            "digests": ["e" * 64],
        },
    )
    monkeypatch.setattr(
        r,
        "paper_followup_identities",
        lambda *_, with_industry=False: {
            "ALPHA": ("INE002A01018", "Industry") if with_industry else "INE002A01018"
        },
    )
    monkeypatch.setattr(r, "paper_followup_archive", lambda *_: official)
    monkeypatch.setattr(
        r,
        "paper_followup_quote",
        lambda *_: ("PRICE_VERIFIED", SimpleNamespace(close=Decimal(100))),
    )
    for d, next_day in ((day, following), (following, None)):
        decision = r.paper_watch_decision(
            d,
            next_day,
            ["ALPHA"],
            {"bhavcopy_sha256": "a" * 64},
            seed["digest"],
            target_exposure={"target_pct": 100},
        )
        sealed(directory / f"paper-rank-first-{d}.json", decision, stamp(d, 11))
    assessment_path = directory / f"paper-rank-first-entry-{day}.json"
    assessment = r.paper_daily_entry_assessment(tmp_path, day, now=stamp(day, 12))
    assert assessment["scheduled_sleeve_preview"]["additions"]
    sealed(assessment_path, assessment, stamp(day, 12))
    after = stamp(following, 12)

    def capacity():
        return r.paper_daily_entry_assessment(tmp_path, following, now=after)[
            "portfolio_capacity"
        ]

    assert capacity()["status"] == "PAPER_STATE_CHECKPOINT_REQUIRED"
    confirmed_at = stamp(following, 3)
    path = directory / f"paper-rank-first-no-order-{day}.json"

    class PreopenClock(datetime):
        @classmethod
        def now(cls, tz):
            return confirmed_at.astimezone(tz)

    with monkeypatch.context() as clock:
        clock.setattr(r, "datetime", PreopenClock)
        confirmation = r.retain_paper_no_order_confirmation(tmp_path, following)
        saved = path.read_bytes()
        assert r.retain_paper_no_order_confirmation(tmp_path, following) == confirmation
        assert path.read_bytes() == saved
    state = capacity()
    assert state["status"] == "VERIFIED_NO_ORDER_CASH_CARRY"
    assert state["sleeve_cash_inr"] == dict.fromkeys(
        map(str, r.rotation.PHASES), 250_000
    )
    assert state["holdings"] == [] and state["fees_inr"] == state["pending_orders"] == 0
    proof = state["rebalance_confirmations"]
    assert len(proof) == 1 and proof[0]["confirmation_digest"] == confirmation["digest"]

    with pytest.raises(ValueError, match="timely cash-book review"):
        r.paper_no_order_confirmation(tmp_path, following, now=open_at)
    sealed(path, confirmation, open_at)
    assert capacity()["status"] == "PAPER_STATE_CHECKPOINT_REQUIRED"

    altered = {**confirmation, "fills": [["ALPHA", 1], ["ALPHA", 1]]}
    altered["digest"] = r.paper_digest(
        {k: v for k, v in altered.items() if k != "digest"}
    )
    sealed(path, altered, confirmed_at)
    assert capacity()["status"] == "PAPER_STATE_CHECKPOINT_REQUIRED"

    sealed(path, confirmation, confirmed_at)
    different = {
        **assessment,
        "signal_candidates": [
            {**assessment["signal_candidates"][0], "isin": "INE467B01029"}
        ],
    }
    different["digest"] = r.paper_digest(
        {k: v for k, v in different.items() if k != "digest"}
    )
    sealed(assessment_path, different, stamp(day, 12))
    assert capacity()["status"] == "PAPER_STATE_CHECKPOINT_REQUIRED"

    sealed(assessment_path, assessment, stamp(day, 12))
    for price_state in (
        "PRICE_MISSING",
        "PRICE_RETAINED_AFTER_CUTOFF",
        "PRICE_REVISION_CONFLICT",
    ):
        official["state"] = price_state
        assert capacity()["status"] == "PAPER_STATE_CHECKPOINT_REQUIRED"
    official["state"] = "PRICE_VERIFIED"
    current_open[0] = open_at + timedelta(minutes=15)
    assert capacity()["status"] == "PAPER_STATE_CHECKPOINT_REQUIRED"


def test_paper_action_cutoff_and_positive_only_veto(tmp_path):

    isin = "INE002A01018"
    stamp = datetime(2026, 1, 5, 12, tzinfo=UTC)
    session = date(2026, 1, 6)
    fields = (ca.CorporateActionKindV1.BONUS, stamp, session, session, None, 1, 1)
    event = ca.CorporateActionEventV1(ca._event_digest_fields(*fields), *fields)

    def retain(at, events):
        snapshot = ca.CorporateActionSnapshotV1(
            1, isin, "upstox-fundamentals-v2", "corporate-actions-v1", at, events
        )
        raw = snapshot.canonical_json_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        directory = (
            tmp_path
            / "corporate_action_snapshots"
            / f"isin={isin}"
            / f"sha256={digest}"
        )
        directory.mkdir(parents=True)
        (directory / "snapshot.json").write_bytes(raw)
        return digest

    digest = retain(stamp, (event,))
    late = stamp + timedelta(hours=1)
    empty = retain(late, ())
    check = r.paper_action_observations
    assert (
        check(tmp_path, isin, session, stamp - timedelta(seconds=1))["latest_snapshot"]
        is None
    )
    assert check(tmp_path, isin, session, stamp)["matching_snapshots"] == [digest]
    assert check(tmp_path, isin, session, late)["latest_snapshot"] == empty
    assert check(tmp_path, isin, session, late)["matching_snapshots"] == [digest]
    assert not check(tmp_path, isin, session, late)["coverage_proven"]
    assert not check(tmp_path, isin, session + timedelta(days=1), late)[
        "matching_snapshots"
    ]


def test_daily_entry_counts_pending_names_once_for_industry_and_slots():

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(3)]
    raw = {
        "NEW": SimpleNamespace(
            date_to_idx={days[1]: 0}, bars=[SimpleNamespace(close=100)]
        )
    }
    for book, pending_name, expected in [
        ({"A": 1}, "B", False),
        (dict.fromkeys("ACDEFGHIJ", 1), "A", True),
    ]:
        sectors = {name: name for name in book}
        sectors.update(dict.fromkeys(("A", "B", "NEW"), "one"))
        features = raw, (days, {}, {}, {}, {days[1]: 80}), sectors, None, days
        pending = {pending_name: (1, 103.0)}
        state = {
            "sleeve": 0,
            "book": book,
            "pending": ({}, pending),
            "cash": 10000.0,
            "equity": 11000.0,
            "gross_mark": 1000.0,
            "missing": False,
        }
        events = {
            "off_review_days": 0,
            "assessment_counts": Counter(),
            "reservations": [],
        }
        orders = {1: {"breadth": {"NEW": 0.1}}}
        r.reserve_daily_fresh_entries(
            [state], raw, features, orders, 1, 0.00125, events, {}, {}, {}, {}
        )
        assert ("NEW" in pending) is expected


def test_bear_daily_additions_use_decision_close_only_and_leave_native_reviews_untouched():
    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(4)]
    cross = (days, {days[1]: -2.01, days[2]: 8}, {}, {}, {days[1]: 48})
    assert r.decision_close_is_bear(cross, days[1])
    cross[1][days[2]] = -80
    assert r.decision_close_is_bear(cross, days[1])
    cross[1][days[1]] = -2
    assert not r.decision_close_is_bear(cross, days[1])
    assert not r.decision_close_is_bear(cross, days[0])

    raw = {
        "A": SimpleNamespace(
            date_to_idx={days[1]: 0}, bars=[SimpleNamespace(close=100)]
        )
    }
    panel = raw, cross, {"A": "sector"}, None, days
    orders = {1: {"breadth": {"A": 0.05}}}
    state = {
        "sleeve": 0,
        "book": {},
        "pending": ({}, {}),
        "cash": 5000.0,
        "equity": 5000.0,
        "gross_mark": 0.0,
        "missing": False,
    }
    events = {
        "native_review_days": 0,
        "off_review_days": 0,
        "assessment_counts": Counter(),
        "reservations": [],
        "regime_blocked_closes": 0,
        "bear_eligible_closes": 0,
        "bear_only_decision_days": set(),
    }
    r.reserve_daily_fresh_entries(
        [state], raw, panel, orders, 0, 0.00125, events, {}, {}, {}, {}
    )
    assert events["native_review_days"] == 1
    r.reserve_daily_fresh_entries(
        [state], raw, panel, orders, 1, 0.00125, events, {}, {}, {}, {}
    )
    assert events["regime_blocked_closes"] == 1 and not state["pending"][1]
    events["bear_only_decision_days"] = {days[1]}
    r.reserve_daily_fresh_entries(
        [state], raw, panel, orders, 1, 0.00125, events, {}, {}, {}, {}
    )
    assert events["bear_eligible_closes"] == 1
    assert events["reservations"][0]["review"] == str(days[1])
    assert events["reservations"][0]["opening"] == str(days[2])
    assert state["pending"][1] == {"A": (2, 103.0)}


def test_paper_summary_never_substitutes_for_vetoed_addition():
    report = {
        "session": "2026-01-05",
        "next_session": "2026-01-06",
        "digest": "a" * 64,
        "review_status": "SIMULATED_REBALANCE_PREVIEW",
        "daily_reservation_state": "NO_ACCOUNT_RESERVATION",
        "portfolio_capacity": {
            "status": "VERIFIED_FRESH_INCEPTION_CASH",
            "sleeve_cash_inr": {"0": 10000},
        },
        "scheduled_sleeve_preview": {
            "additions": [{"symbol": "A", "shares": 10, "maximum_reserved_inr": 1000}]
        },
        "signal_candidates": [
            {
                "symbol": name,
                "rank": i,
                "signal": "QUALIFIED",
                "next_open_entry": "QUALIFIED",
                "reasons": [],
            }
            for i, name in enumerate(("A", "B"), 1)
        ],
    }
    original = json.dumps(report)
    evening = r.paper_entry_summary(report)
    assert (
        evening["preview_count"] == 1
        and evening["candidates"][0]["hypothetical_shares"] == 10
    )
    late = r.paper_entry_summary(report, late_projection=True)
    assert late["preview_count"] == 0
    assert late["candidates"][0]["reasons"] == ["NEXT_OPEN_HAS_PASSED"]
    assert late["candidates"][0]["hypothetical_shares"] is None
    assert late["candidates"][0]["preview_cost_limit_inr"] is None
    morning = r.paper_entry_summary(report, ["A"])
    assert morning["preview_count"] == 0 and morning["cash_before_inr"] == 10000
    assert morning["candidates"][0]["reasons"] == ["MORNING_ACTION_VETO"]
    assert morning["candidates"][1]["reasons"] == ["NO_MODELED_ALLOCATION"]
    assert all(row["hypothetical_shares"] is None for row in morning["candidates"])
    assert original == json.dumps(report)
    report["portfolio_capacity"]["status"] = "PAPER_STATE_CHECKPOINT_REQUIRED"
    missing = r.paper_entry_summary(report)
    assert missing["cash_before_inr"] is None and missing["preview_count"] == 0


def test_entry_assessment_requires_timely_receipt_after_legacy_cutoff(tmp_path):
    target = tmp_path / "assessment.json"
    payload = {
        "schema": "rank-first-paper-daily-entry@v1",
        "session": "2026-12-17",
        "recorded_at": "2026-12-17T11:00:00+00:00",
    }
    report = {**payload, "digest": r.paper_digest(payload)}
    target.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="missing evening receipt"):
        r.read_paper_entry_assessment(target)
    opening = datetime(2026, 12, 18, 3, 45, tzinfo=UTC)
    for stamp in (opening, opening - timedelta(microseconds=1)):
        receipt = {"decision": report, "recorded_at": stamp.isoformat()}
        target.write_text(
            json.dumps({**receipt, "receipt_digest": r.paper_digest(receipt)})
        )
        if stamp == opening:
            with pytest.raises(ValueError, match="late evening receipt"):
                r.read_paper_entry_assessment(
                    target, available_by=opening - timedelta(microseconds=1)
                )
        else:
            assert r.read_paper_entry_assessment(target, available_by=stamp) == report


def test_morning_requires_post_cutover_companion_and_same_decision(
    tmp_path, monkeypatch
):
    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    day = date(2026, 12, 17)
    following = date(2026, 12, 18)
    watch = {"status": "WATCHLIST_ONLY", "shortlist": ["A"]}
    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: ())
    monkeypatch.setattr(r, "paper_calendar_pair", lambda *_a, **_k: (day, following))
    monkeypatch.setattr(r, "paper_morning", lambda *_: {"decision": watch})
    monkeypatch.setattr(r, "paper_followup_calendar", lambda *_: {})
    with pytest.raises(ValueError, match="missing evening assessment"):
        r.paper_morning_projection(tmp_path, directory, following)
    (directory / f"paper-rank-first-entry-{day}.json").touch()
    monkeypatch.setattr(
        r, "paper_daily_entry_morning", lambda *_: {"decision": {"shortlist": ["B"]}}
    )
    with pytest.raises(ValueError, match="changed during projection"):
        r.paper_morning_projection(tmp_path, directory, following)


@pytest.fixture
def forward_handoff(tmp_path, monkeypatch):
    day, following = date(2026, 12, 17), date(2026, 12, 18)
    watch_at = datetime(2026, 12, 17, 11, 5, tzinfo=UTC)
    assessment_at = watch_at + timedelta(minutes=2)
    opening = datetime(2026, 12, 18, 3, 45, tzinfo=UTC)
    now = opening - timedelta(minutes=5)
    directory = tmp_path / "paper-observations-v1" / "rank-first"
    directory.mkdir(parents=True)
    calendar = tmp_path / "calendar-schedules" / "sha256"
    calendar.mkdir(parents=True)

    def seal(path, data, stamp):
        payload = {k: v for k, v in data.items() if k != "digest"}
        row = {**payload, "digest": r.paper_digest(payload)}
        envelope = {"recorded_at": stamp.isoformat(), "decision": row}
        envelope["receipt_digest"] = r.paper_digest(envelope)
        path.write_text(json.dumps(envelope))
        return envelope

    def schedule(stamp, *, changed_open=None, closure=None):
        sessions = [
            ScheduleSession(
                day,
                opening - timedelta(days=1),
                datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
                "REGULAR",
            )
        ]
        if closure is None:
            sessions.append(
                ScheduleSession(
                    following,
                    changed_open or opening,
                    datetime(2026, 12, 18, 10, 0, tzinfo=UTC),
                    "REGULAR",
                )
            )
        value = ExpectedSessionSchedule(
            3,
            "nse-upstox-composed-calendar",
            f"composed-calendar@v1={'a' * 64}",
            stamp,
            "Asia/Kolkata",
            day,
            following,
            tuple(sessions),
            (ScheduleClosure(following, closure),) if closure else (),
        )
        body = canonical_schedule_bytes(value)
        path = calendar / f"{hashlib.sha256(body).hexdigest()}.json"
        path.write_bytes(body)
        return path

    initial = schedule(now - timedelta(minutes=10))
    prior_body = canonical_schedule_bytes(
        ExpectedSessionSchedule(
            3,
            "nse-upstox-composed-calendar",
            f"composed-calendar@v1={'d' * 64}",
            watch_at - timedelta(hours=1),
            "Asia/Kolkata",
            day,
            day,
            (
                ScheduleSession(
                    day,
                    opening - timedelta(days=1),
                    datetime(2026, 12, 17, 10, 0, tzinfo=UTC),
                    "REGULAR",
                ),
            ),
        )
    )
    prior = calendar / f"{hashlib.sha256(prior_body).hexdigest()}.json"
    prior.write_bytes(prior_body)
    watch = seal(
        directory / f"paper-rank-first-{day}.json",
        {
            "schema": r.PAPER_SCHEMA,
            "status": "WATCHLIST_ONLY",
            "profile": r.PAPER_PROFILE,
            "universe": "NIFTY_500",
            "session": str(day),
            "next_session": None,
            "inception_digest": None,
            "shortlist": ["A", "B"],
            "sources": {"bhavcopy_sha256": "a" * 64},
        },
        watch_at,
    )
    seen = watch_at - timedelta(hours=1)
    preview = {
        "schema": "rank-first-forward-calendar-preview@v1",
        "status": "SCHEDULED_TRADING",
        "decision_session": str(day),
        "adjacent_calendar_date": str(following),
        "as_of": seen.isoformat(),
        "scheduled_open": opening.isoformat(),
        "confirmed_morning_schedule_required": True,
        "used_for_entry_assessment": False,
        "rolling_coverage": ["2026-12-01", "2026-12-31"],
        "positive_trade_dates_in_release": 22,
        "target_normal_t1_settlement_number": 2026239,
        "sources": [
            {
                "url": url,
                "sha256": sha,
                "observed_at": (seen - timedelta(seconds=3 - i)).isoformat(),
            }
            for i, (url, sha) in enumerate(
                (
                    (r._DECEMBER_CM_ROLLING_URL, r._DECEMBER_CM_ROLLING_SHA256),
                    (
                        "https://www.nseindia.in/api/holiday-master?type=trading&year=2026",
                        "b" * 64,
                    ),
                    ("https://api.upstox.com/v2/market/timings/2026-12-18", "c" * 64),
                )
            )
        ],
    }
    forward_path = directory / f"paper-rank-first-forward-calendar-{day}.json"
    proof = seal(
        forward_path,
        {
            "schema": "rank-first-forward-calendar-receipt@v1",
            "session": str(day),
            "recorded_at": (watch_at + timedelta(minutes=1)).isoformat(),
            "profile": r.PAPER_PROFILE,
            "universe": "NIFTY_500",
            "inception_digest": None,
            "watchlist_digest": watch["decision"]["digest"],
            "watchlist_receipt_digest": watch["receipt_digest"],
            "evidence": preview,
        },
        assessment_at - timedelta(seconds=1),
    )["decision"]
    identities = {"A": "INE001A01036", "B": "INE002A01018"}
    assessment_path = directory / f"paper-rank-first-entry-{day}.json"
    assessment = seal(
        assessment_path,
        {
            "schema": "rank-first-paper-daily-entry@v1",
            "recorded_at": assessment_at.isoformat(),
            "session": str(day),
            "profile": r.PAPER_PROFILE,
            "universe": "NIFTY_500",
            "inception_digest": None,
            "watchlist_digest": watch["decision"]["digest"],
            "next_session": None,
            "planned_next_session": str(following),
            "planned_next_open": opening.isoformat(),
            "forward_calendar_receipt_digest": proof["digest"],
            "scheduled_sleeve_preview": None,
            "review_status": "REVIEW_DUE_NEXT_SESSION_UNVERIFIED",
            "daily_reservation_state": "NO_ACCOUNT_RESERVATION",
            "portfolio_capacity": {
                "status": "VERIFIED_FRESH_INCEPTION_CASH",
                "sleeve_cash_inr": {"0": 250000},
            },
            "signal_candidates": [
                {
                    "rank": i,
                    "symbol": symbol,
                    "isin": isin,
                    "signal": "QUALIFIED",
                    "next_open_entry": "INSUFFICIENT_EVIDENCE",
                    "reasons": ["NEXT_SESSION_CALENDAR_UNVERIFIED"],
                }
                for i, (symbol, isin) in enumerate(identities.items(), 1)
            ],
        },
        assessment_at + timedelta(seconds=1),
    )["decision"]
    monkeypatch.setattr(r, "paper_followup_identities", lambda *_: identities)
    monkeypatch.setattr(r, "paper_followup_action_notices", lambda *_: ())
    monkeypatch.setattr(
        r,
        "paper_action_observations",
        lambda *_: {"matching_snapshots": [], "coverage_proven": False},
    )
    return SimpleNamespace(
        root=tmp_path,
        day=day,
        following=following,
        now=now,
        opening=opening,
        watch=watch,
        proof=proof,
        forward_path=forward_path,
        assessment=assessment,
        path=assessment_path,
        seal=seal,
        schedule=schedule,
        initial=initial,
        prior=prior,
        assessment_at=assessment_at,
    )


def test_forward_handoff_confirms_calendar_and_applies_action_veto_without_sizing(
    forward_handoff, monkeypatch
):
    case = forward_handoff
    monkeypatch.setattr(
        r,
        "paper_followup_action_notices",
        lambda *_: (("later-nse-notice", ((case.following, "A", "INE001A01036"),)),),
    )
    sealed = case.path.read_bytes()
    report = r.paper_daily_entry_morning(
        case.root, case.following, case.path, now=case.now
    )
    check = report["calendar_confirmation"]
    assert check["status"] == "CONFIRMED_PREOPEN"
    assert check["confirmed_open"] == case.opening.isoformat()
    assert check["candidate_confirmation"] == {
        "A": "ACTION_VETO",
        "B": "ACTION_COVERAGE_UNVERIFIED",
    }
    assert report["decision"]["shortlist"] == ["A", "B"]
    assert report["paper_summary"]["preview_count"] == 0
    assert all(
        row["hypothetical_shares"] is None
        for row in report["paper_summary"]["candidates"]
    )
    summary = report["paper_summary"]
    assert summary["qualified_signals"] == 2
    reasons = summary["blocked_reason_counts"]
    assert "NEXT_SESSION_CALENDAR_UNVERIFIED" not in reasons
    assert reasons["NO_SEALED_EVENING_ALLOCATION"] == 2
    assert reasons["MORNING_ACTION_VETO"] == 1
    assert reasons["ACTION_COVERAGE_UNVERIFIED"] == 1
    assert all(
        row["evening_reasons"] == ["NEXT_SESSION_CALENDAR_UNVERIFIED"]
        for row in summary["candidates"]
    )
    evening = r.paper_entry_summary(report["assessment"])
    assert evening["blocked_reason_counts"]["NEXT_SESSION_CALENDAR_UNVERIFIED"] == 2
    with pytest.raises(ValueError, match="original planned opening"):
        r.paper_entry_summary(
            report["assessment"],
            forward_check={**check, "confirmed_session": "2027-01-01"},
        )
    assert case.path.read_bytes() == sealed


def test_forward_handoff_binds_fresh_evening_assessment_and_reuses_sealed_ranks(
    forward_handoff, monkeypatch
):
    case = forward_handoff
    case.path.unlink()
    case.forward_path.unlink()
    evening = case.assessment_at + timedelta(minutes=1)

    class EveningClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return evening.astimezone(tz) if tz else evening.replace(tzinfo=None)

    monkeypatch.setattr(r, "datetime", EveningClock)
    monkeypatch.setattr(
        r, "paper_forward_calendar_preview", lambda *_: case.proof["evidence"]
    )
    monkeypatch.setattr(r, "paper_absolute_phase", lambda *_: (2963, []))
    monkeypatch.setattr(
        r,
        "paper_followup_identities",
        lambda *_a, **kw: {
            "A": ("INE001A01036", "Auto") if kw else "INE001A01036",
            "B": ("INE002A01018", "Energy") if kw else "INE002A01018",
        },
    )
    monkeypatch.setattr(r, "paper_followup_archive", lambda *_: object())
    monkeypatch.setattr(
        r,
        "paper_followup_quote",
        lambda *_: ("PRICE_VERIFIED", SimpleNamespace(close=Decimal("100"))),
    )
    directory = case.path.parent
    old_watch = (directory / f"paper-rank-first-{case.day}.json").read_bytes()
    assessment = r.retain_current_paper_entry_assessment(
        case.root, directory, case.day, with_forward=True
    )
    assert assessment["next_session"] is None and assessment[
        "planned_next_session"
    ] == str(case.following)
    assert (
        r.paper_entry_summary(assessment)["calendar_confirmation"]["status"]
        == "PLANNED_ONLY"
    )
    assert assessment["scheduled_sleeve_preview"] is None
    assert (
        r.read_paper_forward_receipt(case.forward_path)["digest"]
        == assessment["forward_calendar_receipt_digest"]
    )
    assert (
        r.retain_current_paper_entry_assessment(
            case.root, directory, case.day, with_forward=True
        )
        == assessment
    )
    morning = r.paper_daily_entry_morning(
        case.root, case.following, case.path, now=case.now
    )
    assert morning["calendar_confirmation"]["status"] == "CONFIRMED_PREOPEN"
    assert morning["paper_summary"]["preview_count"] == 0
    assert (directory / f"paper-rank-first-{case.day}.json").read_bytes() == old_watch


@pytest.mark.parametrize(
    "fault",
    [
        "source",
        "date",
        "settlement",
        "unbound",
        "late_receipt",
        "identity",
        "buy_preview",
    ],
)
def test_forward_handoff_rejects_substitution_or_late_evidence(forward_handoff, fault):
    case = forward_handoff
    proof = json.loads(json.dumps(case.proof))
    assessment = json.loads(json.dumps(case.assessment))
    if fault == "source":
        proof["evidence"]["sources"][2]["url"] = (
            "https://api.upstox.com/v2/market/timings/2026-12-19"
        )
    elif fault == "date":
        proof["evidence"]["adjacent_calendar_date"] = "2026-12-19"
    elif fault == "settlement":
        proof["evidence"]["target_normal_t1_settlement_number"] = 2026240
    elif fault == "unbound":
        for key in (
            "forward_calendar_receipt_digest",
            "planned_next_session",
            "planned_next_open",
        ):
            del assessment[key]
    elif fault == "identity":
        assessment["signal_candidates"][0]["isin"] = "INE002A01018"
    elif fault == "buy_preview":
        assessment["next_session"] = str(case.following)
        assessment["scheduled_sleeve_preview"] = {
            "additions": [{"symbol": "A", "shares": 1}]
        }
    stamp = case.assessment_at + timedelta(seconds=1 if fault == "late_receipt" else -1)
    resealed = case.seal(case.forward_path, proof, stamp)["decision"]
    if fault != "unbound":
        assessment["forward_calendar_receipt_digest"] = resealed["digest"]
    case.seal(case.path, assessment, case.assessment_at + timedelta(seconds=2))
    with pytest.raises(ValueError, match="forward|identity|confirmation"):
        r.paper_daily_entry_morning(case.root, case.following, case.path, now=case.now)


@pytest.mark.parametrize(
    "fault",
    [
        "unknown",
        "after_open",
        "changed_open",
        "unresolved_amendment",
        "closure",
        "prior_close_unverified",
    ],
)
def test_forward_handoff_fails_closed_on_calendar_amendments(forward_handoff, fault):
    case = forward_handoff
    if fault == "unknown":
        case.initial.unlink()
    elif fault == "prior_close_unverified":
        case.prior.unlink()
    elif fault == "after_open":
        case.initial.unlink()
        case.schedule(case.opening + timedelta(minutes=1))
    elif fault == "changed_open":
        case.schedule(
            case.now - timedelta(minutes=1),
            changed_open=case.opening + timedelta(minutes=10),
        )
    else:
        case.schedule(
            case.now - timedelta(minutes=1),
            closure=(
                "UNRESOLVED_SPECIAL_SESSION"
                if fault == "unresolved_amendment"
                else "NSE_CM_HOLIDAY"
            ),
        )
    with pytest.raises(ValueError, match="calendar|confirmation"):
        r.paper_daily_entry_morning(
            case.root,
            case.following,
            case.path,
            now=case.opening + timedelta(minutes=2)
            if fault == "after_open"
            else case.now,
        )


def test_paper_price_gate_preserves_prior_and_special_closes():
    for day, hour, minute, wait in (
        (date(2026, 12, 4), 10, 0, 0),
        (date(2026, 12, 7), 10, 0, 15),
        (date(2026, 12, 17), 10, 15, 0),
        (date(2026, 12, 17), 12, 30, 0),
    ):
        close = datetime.combine(day, time(hour, minute), UTC)
        assert r.paper_price_ready_at(day, close) == close + timedelta(minutes=wait)
    with pytest.raises(ValueError, match="dated exchange close"):
        r.paper_price_ready_at(day, close.replace(tzinfo=None))
    with pytest.raises(ValueError, match="dated exchange close"):
        r.paper_price_ready_at(day + timedelta(days=1), close)


def test_paper_archive_cannot_become_valid_by_waiting_after_early_capture(tmp_path):

    day = date(2026, 12, 17)
    close = datetime.combine(day, time(10), UTC)
    ready = close + timedelta(minutes=15)
    provider = SimpleNamespace(
        _cache_directory=lambda _: tmp_path,
        _parse_session=lambda *_: "verified",
    )
    blob = b"synthetic"
    sha = hashlib.sha256(blob).hexdigest()
    (tmp_path / f"{sha}.zip").write_bytes(blob)
    for stamp, state in (
        (ready - timedelta(microseconds=1), "PRICE_RETAINED_BEFORE_CLOSE"),
        (ready, "PRICE_VERIFIED"),
    ):
        row = {
            "schema": "nse-bhavcopy-raw@v1",
            "sha256": sha,
            "session": str(day),
            "retrieved_at": stamp.isoformat(),
            "format": "udiff",
            "url": nse_bhavcopy._session_url(day),
            "bytes": len(blob),
        }
        (tmp_path / f"{sha}.json").write_text(json.dumps(row))
        result = r.paper_followup_archive(
            provider, day, close, ready + timedelta(hours=1)
        )
        assert result["state"] == state


def test_paper_watchlist_rejects_early_manual_run_before_reading_prices(
    monkeypatch, tmp_path
):
    day = date(2026, 12, 17)
    close = datetime.combine(day, time(10), UTC)
    clock = SimpleNamespace(now=(close + timedelta(minutes=14)).astimezone)
    monkeypatch.setattr(r, "datetime", clock)
    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: ())
    monkeypatch.setattr(r, "paper_calendar_status", lambda *_: "TRADING")
    monkeypatch.setattr(
        r, "paper_followup_calendar", lambda *_: {"state": "TRADING", "close": close}
    )
    monkeypatch.setattr(
        r, "paper_watch_inputs", lambda *_: pytest.fail("premature price read")
    )
    with pytest.raises(ValueError, match="completed closing auction"):
        r.paper_watchlist(tmp_path, day, tmp_path)
    assert not list(tmp_path.iterdir())


def test_forecast_binds_planned_handoff_and_rejects_conflicting_open(
    forward_handoff, monkeypatch
):
    case = forward_handoff
    monkeypatch.setattr(
        r, "paper_reference_phase", lambda *_: (case.day, 2963, 2963, ())
    )
    monkeypatch.setattr(r, "paper_pooled_forecast_baseline", lambda _: {})

    def forecast():
        return r.paper_forecast_payload(
            case.root,
            case.path.parent,
            case.day,
            case.now,
            r.verified_paper_schedules(case.root),
        )

    row = forecast()
    assert row["evening_assessment_digest"] == case.assessment["digest"]
    assert row["forward_calendar_receipt_digest"] == case.proof["digest"]
    assert row["entry_open_at"] == case.opening.isoformat()
    case.initial.unlink()
    case.schedule(
        case.now - timedelta(minutes=2),
        changed_open=case.opening + timedelta(minutes=20),
    )
    with pytest.raises(ValueError, match="pre-open confirmation"):
        forecast()
    case.path.unlink()
    case.forward_path.unlink()
    with pytest.raises(ValueError, match="missing evening assessment"):
        forecast()


def test_retry_block_sampling_draws_complete_blocks_and_trims_only_end():
    class StubGenerator:
        starts = iter((4, 0, 2))

        def randrange(self, stop):
            assert stop == 5
            return next(self.starts)

    starts, indexes = r.paired_block_indexes(StubGenerator(), 7, 3)
    assert starts == [4, 0, 2]
    assert indexes == [4, 5, 6, 0, 1, 2, 2]
    with pytest.raises(ValueError, match="invalid block length"):
        r.paired_block_indexes(StubGenerator(), 7, 8)


def test_retry_block_metrics_include_initial_cash_and_original_annualization():
    cagr, drawdown = r.compounded_sample_metrics([0.8, 1.5, 0.5], [0, 1, 2], 100, 730)
    assert drawdown == pytest.approx(50)
    assert cagr == pytest.approx(100 * (0.6 ** (365.25 / 730) - 1))
    assert r.percentile_bounds([0.0, 100.0]) == pytest.approx(
        {"p2_5": 2.5, "p97_5": 97.5}
    )


def test_retry_block_samples_are_paired_and_positive_drawdown_delta_is_worse():
    curves = {
        (25, "native"): [100, 100, 100, 100, 100],
        (25, "identical"): [100, 100, 100, 100, 100],
        (25, "loss"): [100, 50, 25, 12.5, 6.25],
    }
    first = r.paired_retry_block_intervals(curves, 365, lengths=(2, 3), samples=4)
    assert first == r.paired_retry_block_intervals(
        curves, 365, lengths=(2, 3), samples=4
    )
    for result in first:
        by_arm = {row["arm"]: row for row in result["paired_retry_minus_native"]}
        assert by_arm["identical"]["cagr_pp"] == {"p2_5": 0, "p97_5": 0}
        assert by_arm["identical"]["drawdown_pp_positive_is_worse"] == {
            "p2_5": 0,
            "p97_5": 0,
        }
        assert by_arm["loss"]["drawdown_pp_positive_is_worse"] == {
            "p2_5": 93.75,
            "p97_5": 93.75,
        }
    with pytest.raises(ValueError, match="unaligned"):
        r.paired_retry_block_intervals({**curves, (50, "native"): [100, 99]}, 365)


def test_retry_nav_csv_retains_float_precision_and_rejects_misalignment():
    first, second = date(2025, 1, 2), date(2025, 1, 3)
    curve = [1000000.0, 999999.0000000001, 1000000.4999999999]
    csv_text = r.retry_uncertainty_csv(
        [first, second], ["rally", "bear"], {(25, "native"): curve}
    )
    tokens = [row.split(",") for row in csv_text.splitlines()]
    assert tokens[0] == ["session", "prior_close_regime", "native_25bps"]
    assert tokens[1][:2] == [str(first), "rally"]
    assert r.paper_digest(
        [curve[0], *[float(row[2]) for row in tokens[1:]]]
    ) == r.paper_digest(curve)
    with pytest.raises(ValueError, match="duplicate dates"):
        r.retry_uncertainty_csv(
            [first, first], ["rally", "bear"], {(25, "native"): curve}
        )


def test_retry_uncertainty_ignores_only_diagnostic_digest_and_keeps_exact_nav_and_fills():
    accounts = [
        {
            "bps": bps,
            "arm": arm,
            "nav_sha256": "daily_nav",
            "fills_sha256": "fills",
            "opportunity_receipt_sha256": "legacy",
        }
        for bps in (25, 50)
        for arm in ("native", "cash_shortfall", "new_issuer_only")
    ]
    keys = {(r["bps"], r["arm"]) for r in accounts}
    frozen = {"results": accounts}
    replay = {
        "results": [{**row, "opportunity_receipt_sha256": "audit"} for row in accounts]
    }
    assert (
        len(r.verify_frozen_retry_uncertainty_accounts(replay, frozen, keys, {})) == 6
    )
    replay["results"][1]["nav_sha256"] = "another_daily_nav"
    with pytest.raises(ValueError, match="frozen NAV, fill or account record differs"):
        r.verify_frozen_retry_uncertainty_accounts(replay, frozen, keys, {})


def test_retry_uncertainty_verifies_legacy_opportunity_roundoff_without_rewriting():
    expected = [
        {
            "review": "2024-01-03",
            "sleeve": 0,
            "symbol": "A",
            "status": "filled",
            "fundable_room_inr": 2200.0,
            "filled_shares": 2,
        }
    ]
    actual = [{**expected[0], "fundable_room_inr": 2200.000000000001}]
    diagnostic = r.verify_retry_opportunity_roundoff(expected, actual)
    assert diagnostic["changed_monetary_rows"] == 1
    assert (
        0 < diagnostic["largest_absolute_inr_differences"]["fundable_room_inr"] < 1e-8
    )
    assert expected[0]["fundable_room_inr"] == 2200.0
    with pytest.raises(ValueError, match="legacy diagnostic opportunity changed"):
        r.verify_retry_opportunity_roundoff(
            expected, [{**actual[0], "filled_shares": 3}]
        )


def test_daily_rank_first_schedule_cycles_sleeves_on_exchange_sessions_only():
    days = [date(2025, 1, day) for day in (2, 3, 6, 7, 8, 9, 10, 13, 14)]
    assert list(r.daily_rank_first_schedule(days).values()) == [
        0,
        5,
        10,
        15,
        0,
        5,
        10,
        15,
        0,
    ]


def test_daily_rank_first_retention_uses_top20_then_top10_with_industry_limit():
    ranks = [f"S{i}" for i in range(1, 24)]
    sectors = {s: s for s in ranks}
    sectors.update(dict.fromkeys(("S1", "S2", "S16", "S19"), "Banks"))
    weights = dict.fromkeys(ranks[:10], 0.05)
    retained = r.daily_rank_first_retention(
        {"S16": 12, "S19": 4, "S20": 9, "S21": 50, "S15": 100},
        ranks,
        weights,
        sectors,
        {"S15"},
    )
    assert list(retained) == [
        "S16",
        "S19",
        "S20",
        "S3",
        "S4",
        "S5",
        "S6",
        "S7",
        "S8",
        "S9",
    ]
    assert set(retained.values()) == {0.05}


def test_daily_rank_first_buy_audit_enforces_prior_review_and_unique_order():
    dates = [date(2025, 1, 3), date(2025, 1, 6), date(2025, 1, 7)]
    series = SimpleNamespace(
        date_to_idx={dates[0]: 0}, bars=[SimpleNamespace(close=100)]
    )
    schedule = r.daily_rank_first_schedule(dates)
    plans = [
        {"review": dates[0], "sleeve": "0", "reserved": {"A": 2}},
        {"review": dates[2], "sleeve": "10", "reserved": {"A": 1}},
        {"review": dates[1], "sleeve": "5", "reserved": {}},
    ]
    accepted = (dates[1], "OPEN", "A", "BUY", 2, 103, 0.2, "0")
    audit = r.audit_daily_rank_first_reviews(
        dates, schedule, {"A": series}, plans, [accepted]
    )
    assert audit["review_sessions"] == 3
    assert audit["final_close_reservations"] == 1
    assert audit["unfilled_next_open_reservations"] == 0
    with pytest.raises(ValueError, match="differs from its prior-close plan"):
        r.audit_daily_rank_first_reviews(
            dates, schedule, {"A": series}, plans, [accepted, accepted]
        )
    with pytest.raises(ValueError, match="differs from its prior-close plan"):
        r.audit_daily_rank_first_reviews(
            dates, schedule, {"A": series}, plans, [(dates[2], *accepted[1:])]
        )


@pytest.mark.parametrize(
    ("names", "cash", "exposure", "price", "shares"),
    [
        ([], 250000, 100, 100, 0),
        (["A"], 0, 100, 100, 0),
        (["A"], 250000, 0, 100, 0),
        (["A"], 250000, 100, 25001, 0),
        (["A"], 250000, 100, 100, 250),
        (["A"], 250000, 50, 100, 125),
    ],
)
def test_daily_paper_does_not_force_buys_or_redistribute_vacant_slots(
    names, cash, exposure, price, shares
):
    result = r.paper_sleeve_preview(
        names, {"A": "Industry"}, {"A": price}, {}, cash, exposure
    )
    assert [(row["symbol"], row["shares"]) for row in result["additions"]] == (
        [("A", shares)] if shares else []
    )
    assert result["sale_proceeds_reserved_inr"] == 0
    expected = shares * price * 1.03 * (1 + 25 / 20000)
    assert result["cash_reserved_inr"] == pytest.approx(expected)
    assert result["cash_after_reservation_inr"] == pytest.approx(cash - expected)


def test_daily_issuer_screen_preserves_sells_and_quantities_without_backfill():
    day = date(2025, 1, 2)
    names = ("A_NEW", "ADD", "B_NEW", "C_FIRST", "C_SECOND", "UNFUNDED")
    plan = {
        "review": day,
        "sleeve": "0",
        "shortlist": names,
        "reserved": dict(zip(names[:5], (2, 1, 3, 1, 2), strict=True)),
        "requested": dict.fromkeys(names, 3),
    }
    issuer = {
        "A_NEW": "A",
        "A_HELD": "A",
        "ADD": "D",
        "B_NEW": "B",
        "B_PENDING": "B",
        "C_FIRST": "C",
        "C_SECOND": "C",
        "UNFUNDED": "U",
    }
    own = {
        "sleeve": 0,
        "book": {"ADD": 5},
        "pending": ({"EXIT": 2}, {n: (q, 103) for n, q in plan["reserved"].items()}),
        "equity": 10_000,
    }
    issuer["EXIT"] = "E"
    other = [
        {"sleeve": 5, "book": {"A_HELD": 3}, "pending": ({"A_HELD": 3}, {})},
        {"sleeve": 10, "book": {}, "pending": ({}, {"B_PENDING": (2, 100)})},
        {"sleeve": 15, "book": {}, "pending": ({}, {})},
    ]
    series = SimpleNamespace(date_to_idx={day: 0}, bars=[SimpleNamespace(close=100)])
    result = r.daily_issuer_review(
        [own, *other],
        day,
        0,
        plan,
        dict.fromkeys(names, 0.1),
        dict.fromkeys(names, series),
        lambda _day, name: issuer.get(name),
        True,
    )
    assert own["pending"] == ({"EXIT": 2}, {"ADD": (1, 103), "C_FIRST": (1, 103)})
    assert result["orders"]["ADD"]["local_add"]
    assert {item["symbol"]: item["occupancy"] for item in result["vetoes"]} == {
        "A_NEW": ["held", "pending_sale"],
        "B_NEW": ["pending_buy"],
        "C_SECOND": ["same_close_pending_buy"],
    }
    assert result["close_reasons"]["insufficient_cash_to_reserve"] == 1


def test_daily_issuer_open_audit_classifies_real_fills_and_failed_opens():
    close, opening = date(2025, 1, 2), date(2025, 1, 3)
    confirmed = (opening, "OPEN", "NEW", "BUY", 2, 102, 0.3, "0")
    add = (opening, "OPEN", "HELD", "BUY", 1, 100, 0.1, "0")

    def item(review, sleeve, orders):
        return {
            "review": str(review),
            "sleeve": sleeve,
            "held_issuers": ["H"],
            "unresolved_occupied": [],
            "orders": orders,
            "close_reasons": {},
            "vetoes": [],
            "shortlist_count": len(orders),
            "native_reserved_count": len(orders),
        }

    plans = [
        item(
            close,
            "0",
            {
                "NEW": {"issuer": "N", "quantity": 2, "limit": 103, "local_add": False},
                "HELD": {"issuer": "H", "quantity": 1, "limit": 103, "local_add": True},
                "GAP": {"issuer": "G", "quantity": 1, "limit": 103, "local_add": False},
            },
        ),
        item(opening, "5", {}),
    ]
    data = {
        "GAP": SimpleNamespace(
            date_to_idx={opening: 0}, bars=[SimpleNamespace(open=104)]
        )
    }
    audit = r.daily_issuer_open_audit(
        [close, opening], data, plans, [confirmed, add], {}, {}, {}, {}
    )
    assert audit["buy_fill_types"] == {
        "new_portfolio_issuer": 1,
        "existing_sleeve_add": 1,
    }
    assert audit["opening_dispositions"] == {"over_limit": 1}
    assert audit["no_plan_reviews"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        r.daily_issuer_open_audit(
            [close, opening], data, plans, [confirmed, confirmed], {}, {}, {}, {}
        )


def test_daily_issuer_limit_flows_through_rotating_four_sleeve_replay():
    days = [date(2025, 1, n) for n in (2, 3, 6, 7, 8, 9)]
    series = r.study.w.prepare_symbol_series(
        [r.study.w.DailyBar(day, 100, 100, 100, 100, 1000) for day in days]
    )
    panel = ({"A": series}, (days,), {"A": "industry"}, None, days)
    orders = {i: {"breadth": {"A": 0.1}} for i in range(len(days))}
    schedule = r.daily_rank_first_schedule(days)
    outcomes = {}
    for restricted in (False, True):
        fills, plans, decisions = [], [], []
        r.run_rotation(
            panel,
            orders,
            "breadth_buffer",
            25,
            fills,
            [],
            reserve_by_rank=True,
            whole_shares=True,
            selection_events=plans,
            review_schedule=schedule,
            daily_issuer_audit=(lambda _day, _name: "ISSUER", restricted, decisions),
        )
        audit = r.daily_issuer_open_audit(
            days, panel[0], decisions, fills, {}, {}, {}, {}
        )
        outcomes[restricted] = audit
    assert outcomes[False]["buy_fill_types"] == {
        "new_portfolio_issuer": 1,
        "existing_issuer_new_holding": 3,
    }
    assert outcomes[True]["buy_fill_types"] == {"new_portfolio_issuer": 1}
    assert outcomes[True]["no_plan_reviews_by_reason"]["issuer_already_occupied"] == 4
    assert len(outcomes[True]["review_ledger"]) == len(days)


def test_daily_two_close_preserves_native_adds_and_does_not_backfill():
    day = date(2025, 1, 6)
    plan = {
        "review": day,
        "sleeve": "0",
        "shortlist": ("ADD", "PERSIST", "NEW", "UNFUNDED"),
        "requested": {"ADD": 1, "PERSIST": 2, "NEW": 1, "UNFUNDED": 1},
        "reserved": {"ADD": 1, "PERSIST": 2, "NEW": 1},
    }
    own = {
        "sleeve": 0,
        "book": {"ADD": 5, "EXIT": 2},
        "equity": 10000,
        "pending": (
            {"EXIT": 2},
            {"ADD": (1, 103), "PERSIST": (2, 103), "NEW": (1, 103)},
        ),
    }
    others = [{"sleeve": 5, "book": {"PERSIST": 4}, "pending": ({}, {})}]
    data = dict.fromkeys(
        plan["shortlist"],
        SimpleNamespace(date_to_idx={day: 0}, bars=[SimpleNamespace(close=100)]),
    )
    decision = r.daily_issuer_review(
        [own, *others],
        day,
        0,
        plan,
        dict.fromkeys(data, 0.1),
        data,
        lambda _day, name: name,
        False,
        previous_top_ten={"PERSIST", "UNFUNDED"},
    )
    assert own["pending"] == ({"EXIT": 2}, {"ADD": (1, 103), "PERSIST": (2, 103)})
    assert decision["vetoes"] == [
        {
            "symbol": "NEW",
            "issuer": "NEW",
            "reason": "not_in_previous_top_ten",
            "occupancy": [],
            "quantity": 1,
        }
    ]
    assert decision["close_reasons"]["insufficient_cash_to_reserve"] == 1


def test_daily_two_close_uses_immediately_previous_trading_close_without_future_lists():
    days = [date(2025, 1, n) for n in (3, 6, 7, 8, 9, 10, 13)]
    series = r.study.w.prepare_symbol_series(
        [r.study.w.DailyBar(day, 100, 100, 100, 100, 1000) for day in days]
    )
    panel = ({"A": series, "B": series}, (days,), {"A": "a", "B": "b"}, None, days)
    orders = {
        i: {"breadth": {name: 0.1}}
        for i, name in enumerate(["A", "A", "A", "B", "A", "A", "B"])
    }
    fills, plans, decisions = [], [], []
    r.run_rotation(
        panel,
        orders,
        "breadth_buffer",
        25,
        fills,
        [],
        reserve_by_rank=True,
        whole_shares=True,
        selection_events=plans,
        review_schedule=r.daily_rank_first_schedule(days),
        daily_issuer_audit=(lambda _day, name: name, False, decisions, True),
    )
    assert not decisions[0][
        "orders"
    ]  # first observation cannot use Monday's appearance
    assert set(decisions[1]["orders"]) == {
        "A"
    }  # Friday and Monday are adjacent exchange closes
    assert set(decisions[2]["orders"]) == {
        "A"
    }  # A is already held elsewhere and still allowed
    assert not decisions[4][
        "orders"
    ]  # Wednesday's B prevents Thursday's A from qualifying
    audit = r.daily_issuer_open_audit(days, panel[0], decisions, fills, {}, {}, {}, {})
    assert audit["buy_fill_types"]["existing_issuer_new_holding"] == 1
    r.compact_daily_persistence_ledger(audit, orders, days)
    assert audit["by_month"]["2025-01"]["fresh_issuer_buy_dates"] == 1
    assert audit["by_month"]["2025-01"]["two_close_vetoes"] == 4


@pytest.fixture
def native_daily_paper(forward_handoff, monkeypatch):
    case = forward_handoff
    # Exercise the forward evidence validator with its actual fixture dates.
    # The real historical day remains ineligible for daily inception.
    monkeypatch.setattr(r, "PAPER_DAILY_FIRST_CLOSE", case.day)
    watch_path = case.forward_path.with_name(f"paper-rank-first-{case.day}.json")
    original_watch = case.watch["decision"]
    observed = datetime.fromisoformat(case.watch["recorded_at"])
    roster = "d" * 64
    case.watch = case.seal(
        watch_path,
        {
            **original_watch,
            "sources": {
                **original_watch["sources"],
                "member_source_sha256": roster,
                "breadth_pct": 55,
            },
            "policy_exposure": {"target_pct": 100},
        },
        observed,
    )
    case.seal(
        case.forward_path,
        {
            **case.proof,
            "watchlist_digest": case.watch["decision"]["digest"],
            "watchlist_receipt_digest": case.watch["receipt_digest"],
        },
        case.assessment_at - timedelta(seconds=1),
    )
    case.identities = {"A": "INE001A01036", "B": "INE002A01018"}
    case.quotes = [
        SimpleNamespace(
            symbol=name, isin=isin, series="EQ", volume=100, close=Decimal("100")
        )
        for name, isin in case.identities.items()
    ]
    monkeypatch.setattr(r, "paper_member_evidence", lambda *_: ({}, roster, "e" * 64))
    monkeypatch.setattr(
        r,
        "paper_followup_identities",
        lambda *_, with_industry=False: (
            {name: (isin, "Industry") for name, isin in case.identities.items()}
            if with_industry
            else case.identities
        ),
    )
    case.archive = {
        "state": "PRICE_VERIFIED",
        "archive": SimpleNamespace(rows=case.quotes, invalid_keys=set()),
    }
    monkeypatch.setattr(r, "paper_followup_archive", lambda *_: case.archive)
    monkeypatch.setattr(
        r,
        "paper_watch_selection",
        lambda *_: pytest.fail("daily paper must reuse the sealed ranking"),
    )

    class Clock(datetime):
        current = case.assessment_at

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    monkeypatch.setattr(r, "datetime", Clock)
    case.clock = Clock
    return case


def test_native_daily_seals_first_review_and_morning_never_reranks(native_daily_paper):
    case = native_daily_paper
    original = case.forward_path.read_bytes()
    with pytest.raises(ValueError, match="NO_VERIFIED_DAILY_INCEPTION"):
        r.paper_daily_evening(case.root, case.day)
    assert not r.paper_daily_directory(case.root).exists()
    evening = r.paper_daily_evening(case.root, case.day, initialize=True)
    assert evening["review_due"] and evening["review_phase"] == 0
    assert evening["sleeve_cash_inr"] == 250_000
    assert evening["conditional_reservation_inr"] == 0
    assert [row["reason"] for row in evening["signal_candidates"]] == [
        "ACTION_COVERAGE_UNVERIFIED",
        "ACTION_COVERAGE_UNVERIFIED",
    ]
    assert r.paper_daily_evening(case.root, case.day) == evening

    case.clock.current = case.now
    morning = r.paper_daily_morning(case.root, case.following, retain=True)
    assert morning["status"] == "CONFIRMED_NO_PAPER_ORDERS"
    assert morning["calendar_confirmation"]["status"] == "CONFIRMED_PREOPEN"
    assert morning["evening_digest"] == evening["digest"]
    assert morning["showing_sealed_ranking"] == ["A", "B"]
    assert morning["confirmed_paper_limits"] == []
    assert morning["observed_purchases"] == 0 and morning["forecast"] is None
    assert r.paper_daily_morning(case.root, case.following, retain=True) == morning
    assert case.forward_path.read_bytes() == original

    case.clock.current = case.opening
    with pytest.raises(ValueError, match="timely same-session"):
        r.paper_daily_morning(case.root, case.following)
    with pytest.raises(ValueError, match="prospective same-session"):
        r.paper_daily_evening(case.root, case.day, initialize=True)


def test_native_daily_confirmed_limits_must_be_sealed_and_have_no_action_veto(
    native_daily_paper, monkeypatch
):
    case = native_daily_paper
    # Synthetic authority seam. The retained row-only provider cannot clear actions.
    monkeypatch.setattr(r, "paper_forward_actions", lambda *_, **__: None)
    monkeypatch.setattr(
        r,
        "paper_followup_action_notices",
        lambda *_: (("known", ((case.following, "B", case.identities["B"]),)),),
    )
    evening = r.paper_daily_evening(case.root, case.day, initialize=True)
    a, b = evening["signal_candidates"]
    assert b["status"] == "BLOCKED" and b["paper_limit_preview"] is None
    assert a["paper_limit_preview"]["maximum_modeled_open_inr"] == pytest.approx(103)
    assert evening["conditional_reservation_inr"] < 250_000
    case.clock.current = case.now
    with pytest.raises(ValueError, match="cannot retain conditional paper limits"):
        r.paper_daily_morning(
            case.root, case.following, retain=True, no_orders_only=True
        )
    morning = r.paper_daily_morning(case.root, case.following, retain=True)
    assert morning["status"] == "CONFIRMED_CONDITIONAL_PAPER_LIMITS"
    assert morning["confirmed_paper_limits"] == [a["paper_limit_preview"]]
    assert morning["observed_purchases"] == 0

    monkeypatch.setattr(
        r,
        "paper_followup_action_notices",
        lambda *args: (
            (("late", ((case.following, "A", case.identities["A"]),)),)
            if args[-1] > case.assessment_at
            else (("known", ((case.following, "B", case.identities["B"]),)),)
        ),
    )
    amended = r.paper_daily_morning(case.root, case.following)
    assert amended["confirmed_paper_limits"] == []
    with pytest.raises(ValueError, match="later evidence conflicts"):
        r.paper_daily_morning(case.root, case.following, retain=True)

    case.identities["A"] = case.identities["B"]
    with pytest.raises(ValueError, match="identity differs"):
        r.paper_daily_morning(case.root, case.following)


def test_native_daily_ranked_and_price_verified_can_still_have_no_cash(
    native_daily_paper,
):
    case = native_daily_paper
    case.quotes[1].isin = "INE003A01024"
    rows, reserved = r.paper_daily_candidate_plan(
        case.watch["decision"],
        {name: (isin, "Industry") for name, isin in case.identities.items()},
        case.archive,
        0,
        dict.fromkeys(case.identities, "ACTION_COVERAGE_VERIFIED"),
    )
    assert reserved == 0
    assert rows[0]["signal"] == "QUALIFIED"
    assert rows[0]["reason"] == "INSUFFICIENT_CASH_OR_WHOLE_SHARE_BUDGET"
    assert rows[1]["reason"] == "IDENTITY_CHANGED"
    assert [row["paper_limit_preview"] for row in rows] == [None, None]


def test_native_daily_no_order_carry_needs_retained_confirmation_and_completed_prices(
    native_daily_paper,
):
    case = native_daily_paper
    r.paper_daily_evening(case.root, case.day, initialize=True)
    case.clock.current = case.now
    calendar = r.verified_paper_schedules(case.root)
    directory = r.paper_daily_directory(case.root)
    seed = r.read_paper_daily_row(directory / "inception.json", "inception", case.now)
    after_close = case.opening + timedelta(hours=8)
    with pytest.raises(ValueError, match="PAPER_STATE_CHECKPOINT_REQUIRED"):
        r.paper_daily_cash_state(
            case.root,
            directory,
            seed,
            case.following,
            calendar,
            after_close,
        )
    morning = r.paper_daily_morning(case.root, case.following, retain=True)
    with pytest.raises(ValueError, match="PAPER_STATE_CHECKPOINT_REQUIRED"):
        r.paper_daily_cash_state(
            case.root,
            directory,
            seed,
            case.following,
            calendar,
            case.now,
        )
    assert r.paper_daily_cash_state(
        case.root,
        directory,
        seed,
        case.following,
        calendar,
        after_close,
    ) == (
        1,
        5,
        [
            r.paper_record_envelope(
                directory / f"morning-{morning['for_session']}.json"
            )["receipt_digest"]
        ],
    )


def test_native_daily_unplanned_calendar_never_adds_morning_limits(
    native_daily_paper, monkeypatch
):
    case = native_daily_paper
    case.forward_path.unlink()
    monkeypatch.setattr(r, "paper_forward_actions", lambda *_, **__: None)
    evening = r.paper_daily_evening(case.root, case.day, initialize=True)
    assert "planned_next_open" not in evening
    assert {row["reason"] for row in evening["signal_candidates"]} == {
        "NEXT_SESSION_CALENDAR_UNVERIFIED"
    }
    case.clock.current = case.now
    morning = r.paper_daily_morning(case.root, case.following)
    assert morning["calendar_confirmation"] is None
    assert morning["sealed_signal_candidates"] == evening["signal_candidates"]
    assert morning["confirmed_paper_limits"] == []
    assert morning["status"] == "CONFIRMED_NO_PAPER_ORDERS"


def test_native_daily_cash_never_resets_after_unresolved_conditional_limits(
    native_daily_paper, monkeypatch
):
    case = native_daily_paper
    monkeypatch.setattr(r, "paper_forward_actions", lambda *_, **__: None)
    r.paper_daily_evening(case.root, case.day, initialize=True)
    case.clock.current = case.now
    r.paper_daily_morning(case.root, case.following, retain=True)
    calendar = r.verified_paper_schedules(case.root)
    directory = r.paper_daily_directory(case.root)
    seed = r.read_paper_daily_row(directory / "inception.json", "inception", case.now)
    with pytest.raises(ValueError, match="PAPER_STATE_CHECKPOINT_REQUIRED"):
        r.paper_daily_cash_state(
            case.root,
            directory,
            seed,
            case.following,
            calendar,
            case.opening + timedelta(hours=8),
        )


@pytest.mark.parametrize("changed", ["seed_envelope", "cash", "reserve", "quantity"])
def test_native_daily_morning_rejects_resealed_inconsistent_cash_or_preview(
    native_daily_paper,
    monkeypatch,
    changed,
):
    case = native_daily_paper
    monkeypatch.setattr(r, "paper_forward_actions", lambda *_, **__: None)
    evening = r.paper_daily_evening(case.root, case.day, initialize=True)
    directory = r.paper_daily_directory(case.root)
    target = directory / f"evening-{case.day}.json"
    if changed == "seed_envelope":
        seed_path = directory / "inception.json"
        seed = r.paper_record_envelope(seed_path)["decision"]
        case.seal(seed_path, seed, case.assessment_at + timedelta(microseconds=1))
        case.seal(target, evening, case.assessment_at + timedelta(microseconds=2))
    elif changed == "cash":
        evening["sleeve_cash_inr"] += 1
    elif changed == "reserve":
        evening["conditional_reservation_inr"] -= 1
    else:
        evening["signal_candidates"][0]["paper_limit_preview"]["shares"] += 1
    if changed != "seed_envelope":
        case.seal(target, evening, case.assessment_at)
    case.clock.current = case.now
    with pytest.raises(ValueError, match="ranking|cash custody|native planner"):
        r.paper_daily_morning(case.root, case.following)
    assert not (directory / f"morning-{case.following}.json").exists()


@pytest.mark.parametrize("changed", ["missing", "replaced"])
def test_native_daily_morning_rechecks_prior_no_order_receipt(
    native_daily_paper,
    changed,
):
    case = native_daily_paper
    r.paper_daily_evening(case.root, case.day, initialize=True)
    case.clock.current = case.now
    previous = r.paper_daily_morning(case.root, case.following, retain=True)
    directory = r.paper_daily_directory(case.root)
    second_close = case.opening + timedelta(hours=8)
    second_watch_day = case.following
    case.seal(
        case.forward_path.with_name(f"paper-rank-first-{second_watch_day}.json"),
        {**case.watch["decision"], "session": str(second_watch_day)},
        second_close,
    )
    case.clock.current = second_close + timedelta(minutes=1)
    second = r.paper_daily_evening(case.root, second_watch_day)
    assert second["review_phase"] == 5
    assert len(second["cash_carry_receipts"]) == 1

    third_day = case.following + timedelta(days=3)
    third_open = case.opening + timedelta(days=3)
    third_preopen = third_open - timedelta(minutes=5)
    calendar_body = canonical_schedule_bytes(
        ExpectedSessionSchedule(
            3,
            "nse-upstox-composed-calendar",
            f"composed-calendar@v1={'b' * 64}",
            third_preopen - timedelta(minutes=1),
            "Asia/Kolkata",
            second_watch_day,
            third_day,
            (
                ScheduleSession(
                    second_watch_day,
                    case.opening,
                    case.opening + timedelta(hours=6, minutes=15),
                    "REGULAR",
                ),
                ScheduleSession(
                    third_day,
                    third_open,
                    third_open + timedelta(hours=6, minutes=15),
                    "REGULAR",
                ),
            ),
            tuple(
                ScheduleClosure(second_watch_day + timedelta(days=offset), "WEEKEND")
                for offset in (1, 2)
            ),
        ),
    )
    calendar_dir = case.root / "calendar-schedules" / "sha256"
    (calendar_dir / f"{hashlib.sha256(calendar_body).hexdigest()}.json").write_bytes(
        calendar_body
    )
    case.clock.current = third_preopen
    morning = r.paper_daily_morning(case.root, third_day)
    assert morning["evening_digest"] == second["digest"]
    previous_path = directory / f"morning-{case.following}.json"
    if changed == "missing":
        previous_path.unlink()
    else:
        case.seal(
            previous_path,
            previous,
            datetime.fromisoformat(previous["recorded_at"]) + timedelta(microseconds=1),
        )
    with pytest.raises(
        ValueError, match="PAPER_STATE_CHECKPOINT_REQUIRED|cash custody"
    ):
        r.paper_daily_morning(case.root, third_day)


def test_daily_sideways_regime_uses_dated_eligible_names_and_aligned_past_only():
    calendar = [date(2020, 1, 1) + timedelta(days=i) for i in range(25)]
    names = {"LOW": 98, "HIGH": 102, "BEAR": 97, "RALLY": 103, "NOT_ELIGIBLE": 200}
    data = {}
    for name, final in names.items():
        bars = [
            SimpleNamespace(session=day, close=100 if i < 20 else final)
            for i, day in enumerate(calendar)
        ]
        data[name] = SimpleNamespace(
            bars=bars, date_to_idx={bar.session: i for i, bar in enumerate(bars)}
        )
    bars = [bar for bar in data["RALLY"].bars if bar.session != calendar[10]]
    data["GAPPED"] = SimpleNamespace(
        bars=bars, date_to_idx={bar.session: i for i, bar in enumerate(bars)}
    )
    days = calendar[19:]
    orders = {
        i: {"liquid": dict.fromkeys(picks), "breadth": {}}
        for i, picks in enumerate(
            (("LOW",), ("LOW", "GAPPED"), ("HIGH",), ("BEAR",), ("RALLY",), ())
        )
    }
    observed = r.daily_retention_decision_regimes(
        (data, (calendar,), {}, None, days), orders
    )
    assert list(observed.values()) == [
        ("unknown", 1, 0, None),
        ("sideways", 2, 1, -2.0),
        ("sideways", 1, 1, 2.0),
        ("bear", 1, 1, -3.0),
        ("rally", 1, 1, 3.0),
        ("unknown", 0, 0, None),
    ]
    assert r.daily_retention_decision_regimes(
        (data, (calendar[:-3],), {}, None, days[:3]),
        orders,
    ) == {day: observed[day] for day in days[:3]}


def test_daily_switch_audit_uses_previous_decision_and_excludes_partial_risk_legs():
    first, second, third = date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 7)
    days = (first, second, third)
    decisions = {
        first: ("sideways", 5, 4, 0),
        second: ("bear", 5, 5, -5),
        third: ("rally", 5, 5, 6),
    }
    plan = [
        {
            "review": first,
            "sleeve": "0",
            "shortlist": ("BUY1",),
            "held": {"SELL1", "PARTIAL", "VETOED"},
            "held_quantities": {"SELL1": 3, "PARTIAL": 5, "VETOED": 5},
        },
        {
            "review": second,
            "sleeve": "5",
            "shortlist": ("BUY2",),
            "held": set(),
            "held_quantities": {},
        },
        {
            "review": third,
            "sleeve": "10",
            "shortlist": (),
            "held": set(),
            "held_quantities": {},
        },
    ]
    fills = [
        (second, "OPEN", "BUY1", "BUY", 2, 100, 1, "0"),
        (second, "OPEN", "SELL1", "SELL", 3, 100, 1.5, "0"),
        (second, "OPEN", "PARTIAL", "SELL", 3, 100, 1.5, "0"),
        (second, "OPEN", "VETOED", "SELL", 5, 100, 2.5, "0"),
        (third, "OPEN", "BUY2", "BUY", 1, 100, 0.5, "5"),
    ]
    reasons = [
        (fill[0], *fill[2:6], reason)
        for fill, reason in zip(
            fills,
            (
                "sleeve_entry",
                "basket_removal",
                "basket_removal",
                "announced_exit",
                "sleeve_entry",
            ),
            strict=True,
        )
    ]
    result = r.daily_retention_switch_audit(days, decisions, plan, fills, reasons, {})
    assert result["sideways"]["paired_target_switch_slots"] == 1
    assert result["sideways"]["paired_filled_switch_slots"] == 1
    assert result["sideways"]["switch_leg_fees_inr"] == 2.5
    assert result["sideways"]["other_or_risk_fees_inr"] == 2.5
    assert result["sideways"]["review_add_trim_or_partial_fees_inr"] == 1.5
    assert result["sideways"]["fees_inr"] == 6.5
    assert result["bear"]["fees_inr"] == 0.5
    assert result["rally"]["fees_inr"] == 0
    with pytest.raises(ValueError, match="reason does not match"):
        r.daily_retention_switch_audit(days, decisions, plan, fills, reasons[::-1], {})


def test_paper_full_pool_uses_single_score_pass_and_keeps_industry_capped_shortlist(
    monkeypatch,
):
    days = tuple(date(2025, 1, 1) + timedelta(days=i) for i in range(241))
    members = {
        "ISINA": ("ALPHA", "Industry 1"),
        "ISINB": ("BETA", "Industry 1"),
        "ISINC": ("GAMMA", "Industry 1"),
        "ISIND": ("DELTA", "Industry 2"),
    }
    bars = {
        symbol: [
            w.DailyBar(
                day,
                100 + i * rate,
                104 + i * rate,
                96 + i * rate,
                100 + i * rate,
                5_000_000,
            )
            for i, day in enumerate(days)
        ]
        for (symbol, _), rate in zip(
            members.values(), (0.25, 0.20, 0.15, 0.10), strict=True
        )
    }
    raw = {name: w.prepare_symbol_series(values[-1:]) for name, values in bars.items()}
    expected, _ = r.paper_watch_selection(days[-1], members, raw, bars, days)
    original = r.rotation.targets
    calls = []

    def targets(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(r.rotation, "targets", targets)
    shortlist, coverage = r.paper_watch_selection(
        days[-1], members, raw, bars, days, include_ranked_pool=True
    )
    assert calls == [1]
    assert shortlist == expected and len(shortlist) == 3
    pool = coverage["ranked_pool"]
    assert [entry["rank"] for entry in pool] == [1, 2, 3, 4]
    assert {entry["symbol"] for entry in pool} == set(raw)
    assert all(
        (entry["symbol"], entry["industry"]) == members[entry["isin"]] for entry in pool
    )
    assert len(set(raw) - set(shortlist)) == 1


@pytest.fixture
def default_ranked_weekend(native_daily_paper, monkeypatch):
    case = native_daily_paper
    friday = case.following
    monday = friday + timedelta(days=3)
    monday_open = case.opening + timedelta(days=3)
    calendar_root = case.root / "calendar-schedules" / "sha256"
    body = canonical_schedule_bytes(
        ExpectedSessionSchedule(
            3,
            "nse-upstox-composed-calendar",
            f"composed-calendar@v1={'b' * 64}",
            monday_open - timedelta(minutes=10),
            "Asia/Kolkata",
            friday,
            monday,
            (
                ScheduleSession(
                    friday,
                    case.opening,
                    case.opening + timedelta(hours=6, minutes=15),
                    "REGULAR",
                ),
                ScheduleSession(
                    monday,
                    monday_open,
                    monday_open + timedelta(hours=6, minutes=15),
                    "REGULAR",
                ),
            ),
            tuple(
                ScheduleClosure(friday + timedelta(days=offset), "WEEKEND")
                for offset in (1, 2)
            ),
        )
    )
    (calendar_root / f"{hashlib.sha256(body).hexdigest()}.json").write_bytes(body)
    # Scope the fixture to the default report and reuse of its ranking. The
    # selector itself is exercised independently against the real feature path.
    members = {isin: (name, "Industry") for name, isin in case.identities.items()}
    monkeypatch.setattr(
        r,
        "paper_watch_inputs",
        lambda *_: (
            members,
            {},
            {},
            {
                "status_counts": {},
                "roster_sha256": "d" * 64,
                "warmup_sessions": ["2025-01-01"] * 241,
            },
            SimpleNamespace(sha256="a" * 64),
        ),
    )
    pool = [
        {
            "rank": rank,
            "symbol": name,
            "isin": isin,
            "industry": "Industry",
            "score": 3 - rank,
        }
        for rank, (name, isin) in enumerate(case.identities.items(), 1)
    ]
    calls = []

    def rank_once(*_, include_ranked_pool=False):
        assert include_ranked_pool
        calls.append(friday)
        return ["A", "B"], {"breadth_pct": 55, "ranked_pool": pool}

    monkeypatch.setattr(r, "paper_watch_selection", rank_once)
    monkeypatch.setattr(
        r,
        "retain_paper_forward_receipt",
        lambda *_: pytest.fail("unsupported weekend must not request a forward plan"),
    )
    case.clock.current = case.opening + timedelta(hours=8)
    return SimpleNamespace(
        case=case,
        friday=friday,
        monday=monday,
        monday_open=monday_open,
        calendar_path=calendar_root / f"{hashlib.sha256(body).hexdigest()}.json",
        pool=pool,
        calls=calls,
    )


@pytest.mark.parametrize("initialize", [False, True])
def test_default_ranked_paper_reuses_friday_receipt_and_never_plans_on_monday(
    default_ranked_weekend,
    initialize,
):
    fx = default_ranked_weekend
    case = fx.case
    root = case.root
    close = r.paper_daily_ranked_evening(
        root,
        fx.friday,
        initialize=initialize,
        with_forward=True,
    )
    assert close["profile"] == r.PAPER_DAILY_PROFILE
    assert close["ranked_pool"] == fx.pool
    assert close["shortlist"] == ["A", "B"]
    watch = r.paper_daily_ranked_directory(root) / f"paper-rank-first-{fx.friday}.json"
    original = watch.read_bytes()
    if initialize:
        plan = close["entry_assessment"]
        assert plan["review_due"] and plan["review_phase"] == 0
        assert plan["sleeve_cash_inr"] == 250_000
        assert plan["conditional_reservation_inr"] == 0
        assert "planned_next_open" not in plan
        assert close["forward_calendar_blocker"] == "FORWARD_CALENDAR_NOT_SUPPORTED"
    else:
        assert close["custody_blocker"] == "NO_VERIFIED_DAILY_INCEPTION"
        assert close["entry_assessment"] is None
        assert not (r.paper_daily_directory(root) / "inception.json").exists()

    # Repeating the evening report reuses the same, already-sealed ranking.
    repeated = r.paper_daily_ranked_evening(root, fx.friday)
    assert repeated["watchlist_receipt_digest"] == close["watchlist_receipt_digest"]
    assert fx.calls == [fx.friday]
    case.clock.current = fx.monday_open - timedelta(minutes=5)
    morning = r.paper_daily_morning(root, fx.monday, ranked_source=True)
    assert morning["ranking"]["ranked_pool"] == fx.pool
    assert morning["ranking"]["shortlist"] == close["shortlist"]
    assert (
        morning["ranking"]["watchlist_receipt_digest"]
        == close["watchlist_receipt_digest"]
    )
    assert morning["confirmed_paper_limits"] == []
    assert morning["observed_purchases"] == 0
    assert fx.calls == [fx.friday]
    assert watch.read_bytes() == original
    if not initialize:
        with pytest.raises(ValueError, match="no sealed daily evening custody"):
            r.paper_daily_morning(root, fx.monday, ranked_source=True, retain=True)
        assert not (
            r.paper_daily_directory(root) / f"morning-{fx.monday}.json"
        ).exists()


def test_default_ranked_paper_fails_closed_without_archive_calendar_or_matching_receipt(
    default_ranked_weekend,
):
    fx = default_ranked_weekend
    case = fx.case
    root = case.root
    close = r.paper_daily_ranked_evening(root, fx.friday, initialize=True)
    case.clock.current = fx.monday_open - timedelta(minutes=5)
    case.archive["state"] = "PRICE_UNAVAILABLE"
    with pytest.raises(ValueError, match="verified closing archive"):
        r.paper_daily_morning(root, fx.monday, ranked_source=True)
    case.archive["state"] = "PRICE_VERIFIED"
    watch = r.paper_daily_ranked_directory(root) / f"paper-rank-first-{fx.friday}.json"
    header = r.paper_record_envelope(watch)
    original = watch.read_bytes()
    changed = header["decision"]
    changed["ranked_pool"][0]["score"] += 1
    case.seal(watch, changed, datetime.fromisoformat(header["recorded_at"]))
    with pytest.raises(ValueError, match="receipt differs from the sealed"):
        r.paper_daily_morning(root, fx.monday, ranked_source=True)
    watch.write_bytes(original)
    assert (
        r.paper_daily_morning(root, fx.monday, ranked_source=True)["ranking"][
            "watchlist_digest"
        ]
        == close["watchlist_digest"]
    )
    fx.calendar_path.unlink()
    with pytest.raises(ValueError, match="trading-calendar evidence"):
        r.paper_daily_morning(root, fx.monday, ranked_source=True)
    assert fx.calls == [fx.friday]


def test_ranked_pool_verification_rejects_wrong_industry_and_reordered_scores():
    roster = {"A": ("IA", "Group"), "B": ("IB", "Group")}
    ranked = [
        {"rank": 1, "symbol": "A", "isin": "IA", "industry": "Group", "score": 2.0},
        {"rank": 2, "symbol": "B", "isin": "IB", "industry": "Group", "score": 1.0},
    ]
    watch = {"ranked_pool": ranked, "shortlist": ["A", "B"]}
    r.verify_paper_ranked_pool(watch, roster)
    ranked[0]["industry"] = "Different"
    with pytest.raises(ValueError, match="unbound"):
        r.verify_paper_ranked_pool(watch, roster)
    ranked[0]["industry"] = "Group"
    ranked[0]["score"] = 0.5
    with pytest.raises(ValueError, match="order or shortlist"):
        r.verify_paper_ranked_pool(watch, roster)


@pytest.mark.parametrize(
    ("median", "factor"),
    [(-2.0000001, 0.8), (-2.0, 1.0), (2.0, 1.0), (None, 1.0), (float("nan"), 1.0)],
)
def test_daily_downside_scales_only_strict_bear_without_replacing_slots(median, factor):
    weights = {"B": 0.05, "A": 0.05}
    output = r.daily_downside_weights(weights, median)
    assert list(output) == list(weights)
    assert output == pytest.approx(dict.fromkeys(weights, 0.05 * factor))
    assert weights == {"B": 0.05, "A": 0.05}
    assert r.daily_downside_weights({}, median) == {}


def test_daily_downside_audit_requires_exact_decision_dates_and_weight():
    bear, sideways, unknown = date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)
    decisions = {
        bear: ("bear", 5, 5, -2.1),
        sideways: ("sideways", 5, 5, -2.0),
        unknown: ("unknown", 0, 0, None),
    }
    r.verify_daily_downside_review_scaling({bear: (2, 0.10, 0.08)}, decisions)
    with pytest.raises(ValueError, match="dated bear"):
        r.verify_daily_downside_review_scaling({sideways: (2, 0.10, 0.08)}, decisions)
    with pytest.raises(ValueError, match="dated bear"):
        r.verify_daily_downside_review_scaling({bear: (2, 0.10, 0.10)}, decisions)


def test_daily_downside_episodes_share_reference_dates_but_reclaim_independently():
    days = [
        date(2018, 9, 7),
        date(2019, 1, 1),
        date(2020, 3, 23),
        date(2020, 9, 10),
        date(2024, 7, 11),
        date(2025, 4, 7),
        date(2026, 10, 1),
    ]
    control = [100, 110, 100, 75, 111, 120, 91, 122]
    candidate = [100, 112, 100, 90, 109, 126, 100, 124]
    activity = [
        {
            "exposure_pct": 80,
            "cash_pct": 20,
            "invested": 80,
            "holdings": 5,
            "new_entries": 0,
            "turnover": 2,
            "fees": 1,
        }
        for _ in days
    ]
    episodes = r.daily_downside_reference_episodes(days, control)
    assert episodes == {"2018–2020": (1, 3, 4), "2024–2026": (5, 6, 7)}
    result = r.daily_downside_episode_metrics(days, candidate, activity, episodes)
    first, second = result["2018–2020"], result["2024–2026"]
    assert first["reference_trough"] == "2020-03-23"
    assert first["matched_peak_to_trough_return_pct"] == pytest.approx(
        100 * (90 / 112 - 1)
    )
    assert first["matched_trough_to_end_return_pct"] == pytest.approx(
        100 * (109 / 90 - 1)
    )
    assert first["regained_reference_date_nav"] == "2024-07-11"
    assert first["decline_activity"]["sessions"] == 2
    assert first["recovery_activity"]["turnover_inr"] == 2
    assert first["worst_drawdown_in_matched_window"]["peak"] == "2018-09-07"
    assert second["reference_recovery"] == "2026-10-01"
    assert second["regained_reference_date_nav"] is None


def test_daily_rally_retention_uses_only_the_previous_verified_trading_shortlist():
    friday, monday, wednesday = (
        date(2026, 12, 18),
        date(2026, 12, 21),
        date(2026, 12, 23),
    )
    ranked = {friday: {"A": 0.1}, monday: {"B": 0.1}, wednesday: {"C": 0.1}}
    previous = r.daily_prior_native_shortlists((friday, monday, wednesday), ranked)
    assert previous == {monday: ("A",), wednesday: ("B",)}
    assert friday not in previous
    assert r.daily_prior_native_shortlists(
        (friday, monday, wednesday), {friday: {"A": 0.1}, wednesday: {"C": 0.1}}
    ) == {monday: ("A",)}


@pytest.mark.parametrize("median", [None, 2.0, -2.0, float("nan")])
def test_daily_rally_retention_leaves_threshold_and_unknown_reviews_unchanged(median):
    native = {"NEW": 0.1}
    assert (
        r.daily_rally_retention(
            {"A": 10},
            ["A", "NEW"],
            native,
            {"A": "Industry", "NEW": "Industry"},
            set(),
            ("A",),
            median,
        )
        == native
    )


def test_daily_rally_retention_checks_current_top_twenty_prior_rank_and_exits():
    native = {f"NEW{i}": 0.1 for i in range(10)}
    ranked = [
        "EXIT",
        "NO_PRIOR",
        "KEEP",
        *native,
        *[f"NONE{i}" for i in range(7)],
        "FELL",
    ]
    groups = {name: name for name in ranked}
    book = {"EXIT": 1, "NO_PRIOR": 1, "KEEP": 1, "FELL": 1}
    result = r.daily_rally_retention(
        book,
        ranked,
        native,
        groups,
        {"EXIT"},
        ("KEEP", "EXIT", "FELL"),
        2.000001,
    )
    assert list(result) == ["KEEP", *list(native)[:-1]]
    assert (
        r.daily_rally_retention(book, ranked, native, groups, set(), None, 3) == native
    )
    assert r.daily_rally_retention(book, ranked, {}, groups, set(), ("KEEP",), 3) == {}


def test_daily_switching_audit_separates_companies_and_adds_and_normalizes_each_open():
    friday, monday, tuesday = date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 7)
    days = [friday, monday, tuesday]
    fills = [
        (monday, "OPEN", "C", "BUY", 1, 100, 8, "0"),
        (monday, "OPEN", "B_ALIAS", "BUY", 1, 100, 8, "0"),
        (monday, "OPEN", "A", "BUY", 1, 100, 4, "0"),
        (tuesday, "OPEN", "D", "BUY", 1, 100, 9, "5"),
        (tuesday, "OPEN", "C", "BUY", 1, 100, 11, "5"),
    ]
    reasons = [
        (day, name, side, qty, price, label)
        for (day, _, name, side, qty, price, _, _), label in zip(
            fills,
            [
                "sleeve_entry",
                "sleeve_entry",
                "retained_add",
                "sleeve_entry",
                "sleeve_entry",
            ],
            strict=True,
        )
    ]
    plans = [
        {"review": friday, "sleeve": "0", "reserved": {"C": 1, "B_ALIAS": 1, "A": 1}},
        {"review": monday, "sleeve": "5", "reserved": {"C": 1, "D": 1}},
        {"review": tuesday, "sleeve": "10", "reserved": {}},
    ]
    marks = [
        {"fees": 0, "buy_fills": 0},
        {"fees": 20, "buy_fills": 3},
        {"fees": 20, "buy_fills": 2},
    ]
    decisions = {friday: ("rally",), monday: ("bear",), tuesday: ("sideways",)}
    audit = r.daily_switching_fee_activity(
        days,
        [1_000, 1_000, 2_000, 2_200],
        marks,
        plans,
        fills,
        reasons,
        [{"A", "B"}, {"A", "B", "C"}, {"C", "D"}],
        lambda _day, name: "B" if name == "B_ALIAS" else name,
        decisions,
    )
    total = audit["totals"]
    assert (
        total["new_portfolio_company"] == audit["distinct_new_portfolio_companies"] == 2
    )
    assert total["existing_company_new_allocation"] == 2
    assert total["existing_allocation_add"] == 1
    assert total["dates_with_buy_fills"] == total["dates_with_new_company_fill"] == 2
    assert total["fees_inr"] == 40
    assert total["mean_daily_fees_in_prior_nav_bps"] == 150
    assert (
        audit["by_decision_regime"]["rally"]["mean_daily_fees_in_prior_nav_bps"] == 200
    )
    assert (
        audit["by_decision_regime"]["bear"]["mean_daily_fees_in_prior_nav_bps"] == 100
    )
    assert audit["by_decision_regime"]["sideways"]["observed_next_open_dates"] == 0


def test_daily_chronology_retains_absolute_sleeve_phase_at_flat_start():
    days = [
        date(2020, 12, 30),
        date(2020, 12, 31),
        date(2021, 1, 1),
        date(2021, 1, 4),
        date(2021, 1, 5),
        date(2021, 1, 6),
    ]
    schedule = r.daily_chronology_schedule(days, days[2:])
    assert schedule == {days[2]: 10, days[3]: 15, days[4]: 0, days[5]: 5}
    with pytest.raises(ValueError, match="continuous suffix"):
        r.daily_chronology_schedule(days, [days[2], *days[4:]])


def test_daily_chronology_control_match_preserves_unresolved_exceptions():
    frozen = {
        "profile": "swing-growth-v3",
        "bps": 25,
        "cagr": 13.78,
        "accounting_valid_for_comparison": False,
        "unresolved_held_events": [["2022-06-06", "INE200M01013"]],
    }
    actual = {**frozen, "unresolved_held_events": [("2022-06-06", "INE200M01013")]}
    r.verify_daily_chronology_control(actual, frozen)
    with pytest.raises(
        ValueError, match="accounting_valid_for_comparison.*unresolved_held_events"
    ):
        r.verify_daily_chronology_control(
            {
                **actual,
                "accounting_valid_for_comparison": True,
                "unresolved_held_events": [],
            },
            frozen,
        )
    with pytest.raises(ValueError, match="fill"):
        r.verify_daily_chronology_control(
            {**actual, "nav_sha256": "n", "fills_sha256": "current"},
            frozen,
            {"nav_sha256": "n", "fills_sha256": "frozen"},
        )


def test_daily_chronology_reuses_existing_regime_rules_and_slot_sizes():
    weights = {f"NEW{i}": 0.05 for i in range(10)}
    ranking = ["HELD", "EXIT", *weights]
    industries = {symbol: symbol for symbol in ranking}
    book = {"HELD": 1, "EXIT": 1}
    sideways = r.daily_chronology_weights(
        ("sideways", 50, 50, -2.0), book, weights, ranking, industries, {"EXIT"}
    )
    assert list(sideways) == ["HELD", *list(weights)[:-1]]
    assert set(sideways.values()) == {0.05}
    bear = r.daily_chronology_weights(
        ("bear", 50, 50, -2.01), book, weights, ranking, industries, {"EXIT"}
    )
    assert list(bear) == list(weights)
    assert bear == pytest.approx(dict.fromkeys(weights, 0.04))
    for evidence in (("rally", 50, 50, 3.0), ("unknown", 0, 0, None)):
        assert (
            r.daily_chronology_weights(
                evidence, book, weights, ranking, industries, {"EXIT"}
            )
            == weights
        )


def test_simulation_forward_binding(forward_handoff):

    c = forward_handoff

    def bind(cutoff):
        return planner.forward_binding(
            c.forward_path.parent, c.day, c.watch["decision"], c.watch, cutoff
        )

    binding = bind(c.assessment_at)
    evening = {"forward": binding, "case": {"following": str(c.following)}}
    planner.check_open(binding, evening, c.opening)
    with pytest.raises(ValueError):
        bind(c.assessment_at - timedelta(seconds=2))
    with pytest.raises(ValueError):
        planner.check_open(binding, evening, c.opening + timedelta(minutes=1))
    with pytest.raises(ValueError):
        planner.check_open(binding, {**evening, "forward": None}, c.opening)


def test_capture_only_before_close_plan(forward_handoff, monkeypatch):
    c = forward_handoff
    folder = c.root / "pilot"
    folder.mkdir()
    calls = []
    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: ())
    monkeypatch.setattr(
        r,
        "paper_daily_source",
        lambda *a, **k: (folder, c.watch["decision"], c.watch, None, None),
    )
    monkeypatch.setattr(
        r, "retain_paper_forward_receipt", lambda *args: calls.append(args)
    )
    monkeypatch.setattr(r, "datetime", SimpleNamespace(now=lambda _: c.assessment_at))

    def capture():
        return simulation_ledger._capture_schedule(
            c.root, folder, c.day, c.assessment_at
        )

    assert capture() == c.assessment_at
    assert calls == [(c.root, folder, c.day, c.watch["decision"], c.watch)]
    (folder / f"unassessed-{c.day}.json").touch()
    capture()
    assert len(calls) == 1
