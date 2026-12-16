from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from practical_gates import compare, return_band
from precommitted import simulate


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
    from portfolio_research import (
        membership_intervals,
        membership_notices,
        membership_panel,
    )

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
    from portfolio_research import membership_aliases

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
    from portfolio_research import (
        historical_identity_sessions,
        sparse_membership_schedule,
    )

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
    import pytest
    from portfolio_research import check_annual_entries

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
    from precommitted import LiquidityBudget, prior_traded_value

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
    from precommitted import LiquidityBudget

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
    from portfolio_research import capacity_fill_audit
    from precommitted import LiquidityBudget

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
    from fractions import Fraction

    from precommitted import LiquidityBudget, plan

    days = [date(2024, 1, 1) + timedelta(days=n) for n in range(5)]
    data = {"A": SimpleNamespace(
        date_to_idx={d: n for n, d in enumerate(days)},
        bars=[SimpleNamespace(open=100 if i < 2 else 67, close=100 if i < 2 else 67)
              for i in range(len(days))],
    )}
    fills, terminal = [], {}
    budget = LiquidityBudget(lambda _symbol, _day: 100_000, 0.01)
    curve, *_ = simulate(
        (data, None, None, None, days), {0: {"breadth": {"A": 1}}}, "breadth", 0, 25, {},
        fills=fills, whole_shares=True, capital=320, liquidity=budget, terminal_state=terminal,
        share_actions={days[2]: {"A": Fraction(3, 2)}}, announced_exits={days[3]: {"A"}},
    )
    assert [(row[3], row[4]) for row in fills] == [("BUY", 3), ("SELL", 4)]
    assert terminal["0"]["holdings"] == {"A": Fraction(1, 2)}
    assert curve[-1] == pytest.approx(320 - 300 * 1.00125 + 4.5 * 67 * 0.99875)
    _, buys = plan(
        {"A": Fraction(3, 2)}, 1000, {"A": 1}, {"A": 100}, 400, 0, reserve_by_rank=True, whole_shares=True,
    )
    assert buys["A"][0] == 2


def test_archive_reader_uses_only_reference_score_dates(tmp_path, monkeypatch):
    import json

    import portfolio_research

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
    from portfolio_research import parse_monthly_membership_pdf

    date_header = "    Constituents of CNX 500\n     January 30, 2015\n\n"
    rows = [f"CODE{i}    Issuer Ltd.    INDUSTRY    100.00    1000    0.20" for i in range(499)]
    wrapped = "          A long issuer name    INDUSTRY   21.00   50   0.20\nLASTCO\n          Ltd."
    publication, names, weight = parse_monthly_membership_pdf(
        date_header + "\n\n".join([*rows, wrapped]), 2015, 1,
    )
    assert publication == date(2015, 1, 30)
    assert len(names) == 500 and "LASTCO" in names
    assert weight == pytest.approx(100)
    with pytest.raises(ValueError, match="does not look complete"):
        parse_monthly_membership_pdf(date_header + "\n\n".join(rows[:450]), 2015, 1)
    with pytest.raises(ValueError, match="requested period"):
        parse_monthly_membership_pdf(date_header + "\n\n".join([*rows, wrapped]), 2015, 2)


def test_later_opposite_notice_cannot_extend_proven_membership_past_cutoff():
    from portfolio_research import exact_notice_members, membership_intervals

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
    assert not any(member and first <= review < end for _, first, end, member, _ in prefix)
    assert any(member and first <= review < end and basis == "between_opposite_notices"
               for _, first, end, member, basis in hindsight)
    assert exact_notice_members({**earlier, **later}, observed, review, None) == {}
    assert exact_notice_members(earlier, observed, start, None) == {"SAME-ISIN": "add"}
    assert exact_notice_members({**earlier, **later}, observed, start, None) == {"SAME-ISIN": "add"}


def test_pdf_coordinate_verification_checks_symbols_and_weights_separately():
    from portfolio_research import verify_pdf_membership_columns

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
    from portfolio_research import published_nifty500_notices

    path = tmp_path / "notices.csv"
    url = "https://www.niftyindices.com/Press_Release/example.pdf"
    earlier = "index,symbol,published,effective,state_change,source\n" + f"nifty500,A,2018-12-20,2019-01-10,add,{url}\n"
    path.write_text(earlier)
    reviews = [date(2019, 5, 20), date(2019, 6, 25)]
    original = list(published_nifty500_notices(path, reviews, {}))
    path.write_text(earlier + f"nifty500,A,2019-06-25,2019-07-25,remove,{url}\n")
    later = list(published_nifty500_notices(path, [*reviews, date(2019, 6, 26)], {}))
    assert later[:2] == original
    assert "A" not in later[0][2]
    assert later[-1][2] == {"A": True}


def test_lagged_roster_changes_require_effective_day_and_stable_identity():
    from portfolio_research import apply_roster_transitions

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
    assert apply_roster_transitions({"A"}, first, no_session, events, identity, days) == ({"A"}, 1)
    assert apply_roster_transitions({"A"}, first, next_session, events, identity, days) == ({"B"}, 0)


def test_archive_csv_replay_rejects_payload_substitution_and_capture_time_drift():
    from datetime import UTC, datetime

    from portfolio_research import verify_archived_constituent_payload

    body = b""
    digest = "3I42H3S6NNFQ2MSVX7XZKYAYSCX5QBYJ"
    captured = datetime(2024, 2, 7, 23, 39, 33, tzinfo=UTC)
    with pytest.raises(ValueError, match="CDX digest"):
        verify_archived_constituent_payload(b"substituted response", digest, captured, "bad")
    with pytest.raises(ValueError, match="replay time"):
        verify_archived_constituent_payload(body, digest, captured, "Thu, 08 Feb 2024 01:00:00 GMT")


def test_snapshot_panel_reports_gapped_identity_without_using_old_marks():
    import portfolio_research
    from study import w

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
    from portfolio_utilization import reconstruct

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
    assert arms is not None and all(set(scores) == set(facts) for scores in arms.values())
    assert max(arms["matched_momentum"], key=arms["matched_momentum"].get) == "A9"
    assert max(arms["quality"], key=arms["quality"].get) == "A0"


def test_single_year_quality_keeps_missing_names_at_baseline_momentum():
    from portfolio_research import single_year_quality_rank  # noqa: PLC0415
    from rotation import percentiles  # noqa: PLC0415

    momentum = {f"A{i}": float(i) for i in range(20)}
    roe = {f"A{i}": float(10 - i) for i in range(10)}
    assert single_year_quality_rank(momentum, {name: roe[name] for name in sorted(roe)[:9]}) is None
    ranked = single_year_quality_rank(momentum, roe)
    baseline = percentiles(momentum)
    assert ranked.keys() == baseline.keys()
    assert all(ranked[name] == baseline[name] for name in baseline.keys() - roe.keys())
    assert ranked["A0"] - baseline["A0"] == 0.1
    assert abs(ranked["A9"] - baseline["A9"] + 0.1) < 1e-12


def test_market_volatility_uses_twenty_observed_returns_and_no_future_close():
    from math import sqrt
    from statistics import stdev

    from portfolio_research import market_volatility_schedule

    days = [date(2020, 1, 1) + timedelta(days=2 * i) for i in range(24)]
    quotes = {day: 100 if i % 2 else 101 for i, day in enumerate(days)}
    schedule = market_volatility_schedule(days, quotes)
    expected = sqrt(252) * stdev(quotes[b] / quotes[a] - 1 for a, b in zip(days[:20], days[1:21], strict=True))
    assert all(schedule[day] is None for day in days[:20])
    assert schedule[days[20]] == pytest.approx(expected)
    new_quotes = {**quotes, days[-1]: 1}
    assert list(market_volatility_schedule(days, new_quotes).values())[:-1] == list(schedule.values())[:-1]
    del new_quotes[days[5]]
    with pytest.raises(ValueError, match="real positive"):
        market_volatility_schedule(days, new_quotes)


def test_market_volatility_cap_preserves_rank_and_existing_breadth_budget():
    from portfolio_research import cap_market_volatility_weights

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
    from portfolio_research import volatility_execution_windows

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(22)]
    schedule = {day: 0.10 for day in days}
    schedule[days[0]] = None
    schedule[days[1]] = schedule[days[6]] = 0.30
    risk, rebounds = volatility_execution_windows(days, schedule)
    assert risk[days[1]] == "warmup"
    assert risk[days[2]] == risk[days[7]] == "elevated"
    assert risk[days[3]] == risk[days[8]] == "ordinary"
    assert rebounds == set(days[3:18])


@pytest.mark.parametrize("bad_factor", [False, True])
def test_irctc_successor_requires_one_old_unit_split_and_official_eq_prints(monkeypatch, tmp_path, bad_factor):
    from types import SimpleNamespace

    import portfolio_research as research

    prior, split, transition = (date(2021, 10, day) for day in (27, 28, 29))
    old, new = "INE335Y01012", "INE335Y01020"
    records = {
        prior: (old, "4130.15"), split: (old, "913.5"), transition: (new, "845.7"),
    }
    receipts = {
        day: SimpleNamespace(
            rows=[SimpleNamespace(symbol="IRCTC", isin=isin, close=close, series="EQ", volume=100)],
            sha256=str(day), invalid_keys=set(),
        )
        for day, (isin, close) in records.items()
    }
    monkeypatch.setattr(research.NseBhavcopyProvider, "_read_cached_session", lambda _, day: receipts[day])
    panel = ({
        old: SimpleNamespace(date_to_idx={prior: 0, split: 1}),
        new: SimpleNamespace(date_to_idx={transition: 0}),
    },)
    actions = {split: {old: 5, **({new: 5} if bad_factor else {})}}
    keys = {isin: isin for isin in (old, new)}
    if bad_factor:
        with pytest.raises(ValueError, match="single already-booked"):
            research.irctc_successor_evidence(tmp_path, keys, panel, actions, {})
        return
    transfers, locks, evidence = research.irctc_successor_evidence(tmp_path, keys, panel, actions, {})
    assert transfers == {transition: {old: new}}
    assert locks == {split: {old, new}, transition: {old, new}}
    assert evidence["split_factor"] == 5
    assert actions == {split: {old: 5}}


def test_high_proximity_window_is_exact_and_ends_at_slow_momentum_cutoff():
    from types import SimpleNamespace

    from portfolio_research import lagged_high_proximity

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(310)]
    review = 299
    bars = [SimpleNamespace(session=day, close=100) for day in days]
    bars[27].close = 6000  # One observation before the 252-session window.
    bars[28].close = 120
    bars[279].close = 90
    bars[280].close = 999  # First observation after the common skip date.
    series = SimpleNamespace(bars=bars, date_to_idx={b.session: i for i, b in enumerate(bars)})
    assert lagged_high_proximity(series, days, review) == pytest.approx(0.75)
    assert lagged_high_proximity(series, days, 270) is None
    missing = [b for b in bars if b.session != days[140]]
    partial = SimpleNamespace(bars=missing, date_to_idx={b.session: i for i, b in enumerate(missing)})
    assert lagged_high_proximity(partial, days, review) is None


def test_high_proximity_rank_keeps_eligible_set_and_neutral_missing_component():
    from portfolio_research import rank_with_high_proximity

    existing = {"A": 0.9, "B": 0.8, "C": 0.2}
    scores = rank_with_high_proximity(existing, {"A": 0.8, "B": None, "C": 1.0, "UNRANKED": 1.0})
    assert scores == {"A": 0.75, "B": 0.50, "C": 0.25}


def test_core_probability_excludes_same_day_maturity_and_later_rows():
    from portfolio_research import calibration_forecasts

    earlier = [
        (i, [{"regime": "bear", "quintile": 4, "gross": 1.1 if i < 5 else 0.9} for _ in range(10)])
        for i in range(10)
    ]
    a = {"regime": "bear", "quintile": 4, "gross": 1.2}
    b = {"regime": "sideways", "quintile": 0, "gross": 0.2}
    data = [*earlier, (29, [a]), (30, [a, b])]
    first = list(calibration_forecasts(data, 25))
    changed = list(calibration_forecasts([*earlier, (29, [{**a, "gross": 0.9}]), (30, [{**a, "gross": 0.1}, b])], 25))
    assert first[-3][1] is None and first[-3][2] is None
    assert first[-2][1] == first[-2][2] == changed[-2][1] == changed[-2][2]
    assert first[-2][1][0] == pytest.approx(0.5)
    assert first[-2][1][1] == pytest.approx(100 * ((1 - 25 / 20000) / (1 + 25 / 20000) - 1))
    assert first[-2][4] is False
    assert first[-1][1] == first[-1][2] and first[-1][4] is True


def test_twenty_session_outcome_requires_entry_limit_and_action_free_complete_path():
    from types import SimpleNamespace

    from portfolio_research import price_outcome_mark_20

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(22)]
    bars = [SimpleNamespace(open=100, close=100 if i != 20 else 110) for i in range(len(days))]
    series = SimpleNamespace(bars=bars, date_to_idx={day: i for i, day in enumerate(days)})
    panel = ({"A": series}, None, None, None, days)
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {}, set()) == ("observed", 1.1)
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {days[20]: {"A"}}, set()) == ("action_or_exit_uncertain", None)
    assert price_outcome_mark_20(panel, 2, "A", {}, {}, {}, {}, set()) == ("right_censored", None)
    bars[1].open = 104
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {}, set()) == ("next_open_above_limit", None)
    bars[1].open = 100
    del series.date_to_idx[days[19]]
    assert price_outcome_mark_20(panel, 0, "A", {}, {}, {}, {}, set()) == ("incomplete_price_path", None)


def test_recovered_membership_eligibility_is_prefix_invariant_and_resets_on_quote_gap():
    from portfolio_research import recovered_roster_eligibility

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
    from portfolio_research import unresolved_positions_during_replay

    start = date(2024, 1, 1)
    days = [start + timedelta(days=i) for i in range(3)]
    fills = [
        (days[0], "OPEN", "A", "BUY", 1, 100, 0, "0"),
        (days[1], "OPEN", "A", "SELL", 1, 100, 0, "0"),
        (days[2], "OPEN", "B", "BUY", 1, 100, 0, "0"),
    ]
    uncertain = {days[1]: {"A"}, days[2]: {"A", "B"}}
    assert unresolved_positions_during_replay(days, fills, {}, uncertain) == [
        (str(days[1]), "A"), (str(days[2]), "B"),
    ]


def test_equal_medium_momentum_blend_uses_existing_candidates_and_same_skip():
    from types import SimpleNamespace

    from portfolio_research import blended_medium_momentum

    calendar = [date(2021, 1, 1) + timedelta(days=i) for i in range(110)]
    start, cutoff, review = 20, 80, 100
    series = {}
    for name, prior, later in (("A", 100, 110), ("B", 100, 145)):
        bars = [SimpleNamespace(session=day, close=1000 if index > cutoff else 100) for index, day in enumerate(calendar)]
        bars[start].close = prior
        bars[cutoff].close = later
        series[name] = SimpleNamespace(bars=bars, date_to_idx={bar.session: i for i, bar in enumerate(bars)})
    series["UNRANKED"] = series["A"]
    assert blended_medium_momentum({"A": 0.6, "B": 0.3}, series, calendar, calendar[review]) == {"A": 0.5, "B": 0.5}
    series["A"].bars[cutoff + 1].close = 1
    series["B"].bars[review].close = 1
    assert blended_medium_momentum({"A": 0.6, "B": 0.3}, series, calendar, calendar[review]) == {"A": 0.5, "B": 0.5}


def test_selection_pairs_keep_first_near_miss_even_when_its_outcome_is_unscored():
    from portfolio_research import expanded_selection_attribution, selection_stage

    day = date(2021, 1, 4)
    days = [day, day + timedelta(days=1)]
    ranked = {day: ("A", "B", "C", "D")}
    review = {"review": day, "sleeve": "0", "held": set(), "shortlist": ("A", "B"),
              "requested": {"A": 5, "B": 4}, "reserved": {"A": 3}}
    fills = [(days[1], "OPEN", "A", "BUY", 3, 100, 0, "0")]
    outcomes = {
        (0, "A"): ("observed", 1.1), (0, "B"): ("observed", 1.2),
        (0, "C"): ("incomplete_price_path", None), (0, "D"): ("observed", 4.0),
    }
    cross = (days, {day: 0}, {}, {}, {})
    assert selection_stage("B", review, {"A"}) == "cash_denied"
    report = expanded_selection_attribution(days, ranked, [review], fills, 25, outcomes, cross, dict.fromkeys(ranked[day], "industry"))
    assert len(report["paired_review_events"]) == 1
    assert report["paired_review_events"][0]["near_miss"] == "C"
    assert report["paired_review_events"][0]["near_miss_constraint"] == "industry_cap"
    assert report["paired_review_events"][0]["near_miss_net_pct"] is None
    row = next(x for x in report["stage_outcomes"] if x["dimension"] == "all" and x["stage"] == "entered_partially_reserved")
    assert row["count"] == 1


@pytest.mark.parametrize("switch_trial", [False, True])
def test_expanded_research_dispatch_keeps_custody_and_selected_study_enabled(monkeypatch, switch_trial):
    import portfolio_research as research

    repaired = ("repaired-roster",)
    monkeypatch.setattr(
        research, "membership_integrity_schedules",
        lambda *args: ({"lagged_rosters": (repaired, {"excluded"})}, [], {}),
    )
    captured = []
    monkeypatch.setattr(research, "recovered_quote_baseline", lambda *args, **kwargs: captured.append((args, kwargs)))
    research.membership_integrity_accounts(
        None, None, ([],), None, None, None, None, None, None, None, None, None,
        None, None, None, None, None, None,
        recovered_quotes_trial=True, custody_repair_trial=True, selection_trial=True, switch_trial=switch_trial,
    )
    assert len(captured) == 1
    args, kwargs = captured[0]
    assert args[5] == repaired
    assert kwargs == {
        "custody_repair": True, "selection_trial": True, "breadth_recovery_trial": False,
        "calendar_receipt": None, "paper_output": None, "verified_forward": None, "chronological_policy": None,
        "switch_trial": switch_trial, "residual_trial": False,
    }
    research.membership_integrity_accounts(
        None, None, ([],), None, None, None, None, None, None, None, None,
        None, None, None, None, None, None,
        None, recovered_quotes_trial=True, custody_repair_trial=True, breadth_recovery_trial=True,
    )
    assert captured[1][1] == {
        "custody_repair": True, "selection_trial": False, "breadth_recovery_trial": True,
        "calendar_receipt": None, "paper_output": None, "verified_forward": None, "chronological_policy": None,
        "switch_trial": False, "residual_trial": False,
    }


def test_calendar_restoration_preserves_old_review_dates_and_assigns_new_phase():
    from datetime import date, timedelta

    from portfolio_research import calendar_review_schedules

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(26)]
    restored = days[10]
    result = calendar_review_schedules(days, restored)
    assert result["frozen_review_dates"] == {days[i]: phase for i, phase in [(0, 0), (5, 5), (11, 10), (16, 15), (21, 0)]}
    assert result["session_count_reviews"] == {days[i]: i % 20 for i in range(0, len(days), 5)}


def test_paper_preview_binds_actual_sleeve_plan_without_order_details(tmp_path):
    from datetime import date

    from portfolio_research import paper_morning, paper_replay_decision, retain_paper_replay

    day, following = date(2026, 12, 14), date(2026, 12, 15)
    states = {
        str(phase): {
            "cash_inr": 240000.0, "close_nav_inr": 250000.0, "holdings": {"OLD": 1}, "unpriced": [],
            "buy_plan": {"NEW": (1, 100.0)} if phase == 0 else {},
            "sell_plan": {"OLD": 1} if phase == 0 else {}, "rebalance_at_close": phase == 0,
        } for phase in (0, 5, 10, 15)
    }
    row = paper_replay_decision(day, following, {"NEW": 0.1}, states, 1_000_000.0, {"archive_sha256": "a" * 64})
    assert row["profile"] == "nifty500-industry-buffered-breadth-rank-first"
    assert row["status"] == "REPLAY_ONLY"
    assert row["shortlist"] == ["NEW"]
    assert row["review"]["new_names"] == ["NEW"] and row["review"]["reduce_names"] == ["OLD"]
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
    from datetime import date

    from portfolio_research import paper_replay_decision

    with pytest.raises(ValueError, match="state"):
        paper_replay_decision(date(2026, 12, 14), date(2026, 12, 15), {"NEW": 0.1}, {}, 1_000_000.0, {})


def test_paper_forward_replay_preserves_prefix_and_carries_pending_plan(monkeypatch, tmp_path):
    import json
    from datetime import date, timedelta

    import portfolio_research as research
    from study import w

    warm, end = date(2026, 12, 1), date(2026, 12, 21)
    days = [warm + timedelta(days=i) for i in range(22)]
    session = days[-1]
    source = {"candidate_session": "2020-07-13", "candidate_bhavcopy_sha256": "a" * 64,
              "pinned_sources_sha256": "b" * 64}
    monkeypatch.setattr(research.study, "START", warm)
    monkeypatch.setattr(research.study, "END", end)
    monkeypatch.setattr(research.study, "HERE", tmp_path)
    monkeypatch.setattr(
        research.rotation, "targets",
        lambda _features, i, **kwargs: {"breadth": {"A": 0.5} if i == 20 else {}},
    )
    cross = (days, {}, {}, {}, {})
    array = [w.DailyBar(day, 100, 103, 100, 102 if day == session else 100, 1000) for day in days]
    before = ({"A": w.prepare_symbol_series(array[:-1])}, cross, {"A": "industry"}, None, days[:-1])
    after = ({"A": w.prepare_symbol_series(array)}, cross, {"A": "industry"}, None, days)
    weights = {i: {"breadth": {"A": 0.5} if i == 20 else {}} for i in range(0, 21, 5)}
    curve, fills = research.matrix_account(before, before, {}, weights, "breadth_buffer", 25, 1_000_000,
                                          {}, {}, gap_marks={}, reserve_by_rank=True)
    summary, _ = research.summarize(before, curve, fills, 25, cross, gap_marks={})
    control = {"arm": "session_count_reviews", "bps": 25, "ending_nav_inr": curve[-1],
               "accounting_valid_for_comparison": True, **summary}
    (tmp_path / "nifty500_expanded_calendar_restoration.json").write_text(json.dumps({
        "window": [str(warm), str(end)], "archive_audit_receipt": source, "results": [control],
    }))
    research.expanded_paper_replay(before, before, {}, {}, {}, {}, {}, {}, cross, {}, {}, {},
                                  source, tmp_path, session, {}, {"ISIN": "A"})
    seed = research.paper_morning(tmp_path, end, session)["decision"]
    assert seed["review"]["new_names"] == ["A"]
    assert seed["closing_nav_inr"] == 1_000_000

    monkeypatch.setattr(research.study, "END", session)
    following = session + timedelta(days=1)
    forwarded = {session: {"members": {"ISIN": ("A", "industry")}, "archive_sha256": "c" * 64}}
    research.expanded_paper_replay(after, after, {}, {}, {}, {}, {}, {}, cross, {}, {}, {},
                                  source, tmp_path, following, forwarded, {"ISIN": "A"})
    decision = research.paper_morning(tmp_path, session, following)["decision"]
    assert decision["review"] is None and decision["shortlist"] == []
    assert decision["closing_nav_inr"] > seed["closing_nav_inr"]
    assert decision["sources"]["fill_ledger_sha256"] != seed["sources"]["fill_ledger_sha256"]
    assert decision["sources"]["forward_sessions"] == {str(session): {"archive_sha256": "c" * 64}}
    (tmp_path / f"paper-rank-first-{end}.json").unlink()
    with pytest.raises(ValueError, match="checkpoint missing"):
        research.expanded_paper_replay(after, after, {}, {}, {}, {}, {}, {}, cross, {}, {}, {},
                                      source, tmp_path, following, forwarded, {"ISIN": "A"})


def test_paper_forward_sources_require_matching_eq_identity_and_action_window(monkeypatch, tmp_path):
    from datetime import date
    from types import SimpleNamespace

    import portfolio_research as research

    baseline, day = date(2026, 12, 14), date(2026, 12, 15)
    rows = [SimpleNamespace(isin="INE002A01018", symbol="RELIANCE", series="EQ", volume=10)]
    archive = SimpleNamespace(rows=rows, sha256="a" * 64, invalid_keys=set())
    monkeypatch.setattr(research, "paper_extension_sessions", lambda *args: [day])
    monkeypatch.setattr(research, "paper_member_evidence", lambda *args: (
        {"INE002A01018": ("RELIANCE", "Energy")}, "b" * 64, "c" * 64,
    ))
    monkeypatch.setattr(research.NseBhavcopyProvider, "_read_cached_session", lambda *args: archive)
    with pytest.raises(ValueError, match="action coverage is unavailable"):
        research.forward_paper_sources(tmp_path, baseline, day)
    monkeypatch.setattr(research, "paper_forward_actions", lambda *args: ("d" * 64, []))
    sources = research.forward_paper_sources(tmp_path, baseline, day)
    assert sources[day]["bhavcopy_sha256"] == "a" * 64 and sources[day]["action_sha256"] == "d" * 64
    archive.rows[0].series = "BE"
    with pytest.raises(ValueError, match="closing prices"):
        research.forward_paper_sources(tmp_path, baseline, day)


def test_paper_calendar_stops_at_an_unknown_interior_session(monkeypatch, tmp_path):
    from datetime import date

    import portfolio_research as research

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
    import base64
    import hashlib
    import json
    from datetime import UTC, date, datetime

    from portfolio_research import paper_forward_actions
    from swing_trading_ai_assistant.historical_evaluation.bounded_actions import request_url

    day = date(2020, 7, 13)
    directory = tmp_path / "strategy-action-evidence"
    directory.mkdir()
    body = b"[]"
    manifest = {
        "schema": "nse-bounded-action-response@v1",
        "request_url": request_url(day, day), "from": str(day), "through": str(day),
        "response_sha256": hashlib.sha256(body).hexdigest(), "response_bytes": len(body),
        "row_count": 0, "retrieved_at": "2020-07-13T11:30:00+00:00",
        "completeness": "UNVERIFIED_NO_PAGINATION_OR_COVERAGE_ASSERTION",
    }

    def capture():
        raw = json.dumps({"manifest": manifest, "response_base64": base64.b64encode(body).decode()}).encode()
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
    from datetime import date, timedelta
    from types import SimpleNamespace

    import portfolio_research as research
    from study import w

    days = [date(2025, 12, 31) + timedelta(days=i) for i in range(241)]
    members = {"ISINA": ("ALPHA", "Industry 1"), "ISINB": ("BETA", "Industry 2")}
    bars = {
        symbol: [w.DailyBar(day, 100 + i * rate, 104 + i * rate, 96 + i * rate, 100 + i * rate, 5_000_000)
                 for i, day in enumerate(days)]
        for symbol, rate in (("ALPHA", 0.25), ("BETA", 0.13))
    }
    raw = {key: w.prepare_symbol_series(values[-1:]) for key, values in bars.items()}
    prepared = {key: w.prepare_symbol_series(values) for key, values in bars.items()}
    cross = w.compute_daily_cross_section(prepared)
    panel = prepared, cross, dict(members.values()), SimpleNamespace(snapshot_for=lambda _day: None), (days[-1],)
    expected = list(research.rotation.targets(panel, 0, raw_series=raw, peer_relative=True)["breadth"])
    shortlist, coverage = research.paper_watch_selection(days[-1], members, raw, bars, days)
    assert shortlist == expected and shortlist
    inception = research.retain_paper_inception(tmp_path, days[-1], coverage)
    assert not inception["holdings"] and sum(inception["sleeve_cash_inr"].values()) == 1_000_000
    assert inception["close_session"] == str(days[-1])
    row = research.paper_watch_decision(days[-1], None, shortlist, coverage, inception["digest"])
    research.retain_paper_replay(tmp_path, row)
    assert research.paper_morning(tmp_path, days[-1], days[-1] + timedelta(days=1))["decision"] == row
    assert row["status"] == "WATCHLIST_ONLY" and row["review"] is None
    with pytest.raises(ValueError, match="conflicting"):
        research.retain_paper_inception(tmp_path, days[-1] + timedelta(days=1), coverage)
    with pytest.raises(ValueError, match="stale or future"):
        research.paper_watch_selection(days[-1], members, raw, {"ALPHA": bars["ALPHA"][:-1], "BETA": bars["BETA"]}, days)


def test_paper_warmup_plan_keeps_short_or_interrupted_raw_history_out_of_repair():
    from datetime import date, timedelta

    from portfolio_research import paper_warmup_row

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(8)]
    names = ("complete", "recoverable", "short", "gap")
    results = [
        paper_warmup_row("ID", name, days, days[3:], raw, set(adjusted))
        for name, raw, adjusted in zip(names, (days, days, days[4:], days[:4] + days[5:]),
                                       (days, days[5:], days[4:], days[5:]), strict=True)
    ]
    assert [r["status"] for r in results] == [
        "aligned", "recoverable_from_verified_raw", "short_observed_history", "raw_history_gap",
    ]
    assert results[1]["adjusted_missing_sessions"] == list(map(str, days[3:5]))


def test_paper_risk_exception_requires_large_drawdown_gain_and_bounded_sacrifices():
    from portfolio_research import paper_risk_tradeoff

    def evidence(gain, loss):
        return [
            {"bps": bps, "arm": arm, "sessions": 2961, "accounting_valid_for_comparison": True,
             "cagr": 15.0 if arm == "reference" else 15 - loss, "win_rate_pct": 53.0,
             "dd": -25.0 if arm == "reference" else -25 + gain}
            for bps in (25, 50) for arm in ("reference", "breadth_recovery")
        ]

    assert all(result["qualifies"] for result in paper_risk_tradeoff(evidence(4, 1.05)).values())
    assert not any(result["qualifies"] for result in paper_risk_tradeoff(evidence(3.99, 1.05)).values())
    assert not any(result["qualifies"] for result in paper_risk_tradeoff(evidence(5, 1.51)).values())
    damaged = evidence(5, 1)
    damaged[-1]["accounting_valid_for_comparison"] = False
    assert paper_risk_tradeoff(damaged) is None


def test_paper_policy_reports_target_without_inventing_a_lagged_breadth(tmp_path):
    from datetime import date

    from portfolio_research import PAPER_PROFILE, PAPER_RISK_PROFILE, paper_watch_decision, paper_watch_exposure, retain_paper_replay

    lag = date(2026, 11, 16)
    assert paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 40, str(lag))["target_pct"] == 50
    assert paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 55, str(lag))["target_pct"] == 100
    retain_paper_replay(tmp_path, paper_watch_decision(lag, None, [], {"breadth_pct": 35}))
    assert paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 40, str(lag))["target_pct"] == 75
    assert paper_watch_exposure(tmp_path, PAPER_RISK_PROFILE, 25, str(lag))["target_pct"] == 25
    plain = paper_watch_exposure(tmp_path, PAPER_PROFILE, 40, str(lag))
    assert plain["target_pct"] == 50 and plain["status"] == "POLICY_TARGET_ONLY"


def test_fixed_chronology_flags_missing_pre_window_and_partial_terminal_year():
    from datetime import date, timedelta

    from portfolio_research import fixed_chronological_folds

    start, end = date(2014, 3, 1), date(2026, 12, 14)
    dates = [start + timedelta(days=i) for i in range((end-start).days + 1)
             if (start + timedelta(days=i)).weekday() < 5]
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
    assert not any(f["genuinely_unseen"] or f["point_in_time_admitted_for_promotion"] for f in folds)


def test_isolated_morning_reads_verified_schedule_beyond_first_200(tmp_path):
    import hashlib
    import json
    from datetime import date

    from portfolio_research import paper_calendar_pair

    base = tmp_path / "calendar-schedules" / "sha256"
    base.mkdir(parents=True)
    prior, target = date(2020, 12, 16), date(2020, 12, 17)

    def encoded(session, revision):
        payload = {
            "schema_version": 1, "source": "nse-upstox-composed-calendar",
            "source_release": f"composed-calendar@v1={revision:064x}", "timezone": "Asia/Kolkata",
            "covered_from": str(session), "covered_to": str(session), "as_of": "2020-12-17T02:00:00Z",
            "sessions": [{"trade_date": str(session)}], "closures": [],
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
    digest, raw = next((value for revision in range(1024) if (value := encoded(target, revision))[0] > boundary))
    (base / f"{digest}.json").write_bytes(raw)
    assert paper_calendar_pair(tmp_path, target, morning=True) == (prior, target)


def test_breadth_recovery_uses_only_exact_review_and_lag_closes():
    from datetime import date, timedelta

    from portfolio_research import breadth_recovery_weights, breadth_review_schedule

    calendar = [date(2024, 1, 1) + timedelta(days=i) for i in range(46)]
    values = {calendar[i]: v for i, v in {0: 30, 1: 45, 2: 45, 3: 20, 20: 45, 21: 40, 22: 45, 23: 50, 24: 40}.items()}
    orders = list(range(20, 26))
    schedule = breadth_review_schedule(calendar, orders, calendar, values)
    assert [schedule[calendar[i]][0] for i in orders] == [
        "rising", "falling", "flat", "at_or_above_50", "unavailable", "unavailable",
    ]
    assert schedule == breadth_review_schedule(calendar[:26], orders, calendar[:26], values)
    assert schedule[calendar[21]][1] == calendar[1]
    weights = {"Z": 0.05, "A": 0.05}
    for i, expected in zip(orders, [0.075, 0.025, 0.05, 0.05, 0.05, 0.05], strict=True):
        result = breadth_recovery_weights(weights, *schedule[calendar[i]][2:])
        assert list(result) == list(weights)
        assert all(abs(w - expected) < 1e-9 for w in result.values())


def test_breadth_recovery_attribution_starts_after_review_close_and_censors_latest():
    from datetime import date, timedelta

    from portfolio_research import breadth_recovery_attribution

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(22)]
    schedule = {days[i]: ("rising", None, 42, 30) for i in (0, 2)}
    base = [10, *([100] * 22)]
    candidate = [10, *([100] * 20), 110, 999]
    daily = [{"exposure_pct": float(i)} for i in range(22)]
    first, last = breadth_recovery_attribution(days, schedule, base, candidate, daily, daily, (days, {}))
    assert first["opening"] == str(days[1])
    assert abs(first["candidate_next20_return_pct"] - 10) < 1e-9
    assert first["reference_next20_exposure_pct"] == 10.5
    assert last["candidate_next20_return_pct"] is None


def test_residual_index_alias_is_preperiod_only_and_validates_request_hash():
    import hashlib
    import json

    from portfolio_research import official_nifty500_price_responses

    body = json.dumps({"data": [{"EOD_INDEX_NAME": "S&P CNX 500", "EOD_TIMESTAMP": "02-JAN-2012",
                                "EOD_CLOSE_INDEX_VAL": 3800.0}]})
    r = {"url": "https://www.nseindia.com/api/historicalOr/indicesHistory?indexType=NIFTY+500&from=01-01-2012&to=31-03-2012",
         "start": "2012-01-01", "end": "2012-03-31", "row_count": 1, "raw_response": body,
         "sha256": hashlib.sha256(body.encode()).hexdigest()}
    assert official_nifty500_price_responses([r], warmup=True) == {date(2012, 1, 2): 3800.0}
    with pytest.raises(ValueError, match="different benchmark"):
        official_nifty500_price_responses([r])
    with pytest.raises(ValueError, match="provenance"):
        official_nifty500_price_responses([{**r, "sha256": "0" * 64}], warmup=True)
    with pytest.raises(ValueError, match="reported coverage"):
        official_nifty500_price_responses([{**r, "row_count": 2}], warmup=True)


def test_residual_raw_returns_track_action_units_and_reset_on_missing_day():
    from portfolio_research import residual_stock_returns

    dates = [date(2013, 1, day) for day in (2, 3, 4, 7, 8)]
    bars = {d: SimpleNamespace(close=c, volume=100) for d, c in zip(dates, (100, 50, 55, 50, 55), strict=True)}
    returns = list(residual_stock_returns(dates, bars, {dates[1]: 2}, {dates[2]}))
    assert returns[:4] == [None, 0.0, None, None]
    assert returns[-1] == pytest.approx(0.1)


def test_residual_comparison_preserves_full_raw_pool_and_matches_covered_names():
    from portfolio_research import residual_shortlists

    raw = {"A": 0.9, "B": 0.7, "C": 0.4}
    sectors = {"A": "Bank", "B": "Bank", "C": "Bank"}
    alternative = {"B": 0.9, "C": 0.1}
    full = residual_shortlists(raw, alternative, alternative, sectors, strict=False)
    strict = residual_shortlists(raw, alternative, alternative, sectors, strict=True)
    assert full["raw"] == ["A", "B"]
    assert strict["raw"] == ["B", "C"]
    assert all(set(picks) == {"B", "C"} for picks in strict.values())


def test_paper_breadth_includes_short_or_gapped_names_but_entry_requires_241_exact_sessions():
    import portfolio_research as research
    from study import w

    days = [date(2025, 1, 1) + timedelta(days=2 * i) for i in range(241)]
    day = days[-1]
    names = {"UP": 0.25, "DOWN": -0.14, "SHORT": -0.12, "GAP": 0.10}
    prices = {
        name: [w.DailyBar(d, v, v + 4, v - 4, v, 5_000_000)
               for i, d in enumerate(days) for v in [150 + i * rate]]
        for name, rate in names.items()
    }
    prices["SHORT"] = prices["SHORT"][-60:]
    prices["GAP"].pop(90)
    for count, breadth, exposure in ((3, 100 / 3, 0.5), (4, 50, 1.0)):
        members = {f"ID{n}": (name, f"Industry {n}") for n, name in enumerate(tuple(prices)[:count])}
        sectors = dict(members.values())
        bars = {name: prices[name] for name in sectors}
        raw = {name: w.prepare_symbol_series(rows[-1:]) for name, rows in bars.items()}
        shortlist, paper = research.paper_watch_selection(day, members, raw, bars, days)
        historical = research.membership_cross_section((
            {name: w.prepare_symbol_series(rows) for name, rows in bars.items()},
            (tuple(days),), sectors, SimpleNamespace(snapshot_for=lambda _: SimpleNamespace(members=set(sectors))), (day,),
        ))
        target = research.rotation.targets(historical, 0, raw_series=raw, peer_relative=True)["breadth"]
        assert paper["breadth_pct"] == pytest.approx(breadth)
        assert historical[1][4][day] == pytest.approx(breadth)
        assert shortlist == list(target) == ["UP"]
        assert target["UP"] * 10 == pytest.approx(exposure)
    off_date = days[90] + timedelta(days=1)
    correct = prices["GAP"][89]
    prices["GAP"].insert(90, w.DailyBar(off_date, correct.open, correct.high, correct.low, correct.close, correct.volume))
    with pytest.raises(ValueError, match="off-calendar"):
        research.paper_watch_selection(day, members, raw, prices, days)
    replacement = prices["GAP"].pop(90)
    assert replacement.session == off_date
    terminal = prices["GAP"][-1]
    prices["GAP"][-1] = w.DailyBar(day, terminal.open, terminal.high, terminal.low, terminal.close, terminal.volume + 1)
    with pytest.raises(ValueError, match="closing volume"):
        research.paper_watch_selection(day, members, raw, prices, days)
