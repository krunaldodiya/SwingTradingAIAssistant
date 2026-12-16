from datetime import date, timedelta
from types import SimpleNamespace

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
