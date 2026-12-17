import csv
import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from math import log
from types import SimpleNamespace
from unittest.mock import patch

import portfolio_research as research
import precommitted as core
import pytest
from breadth_buffer_study import buffered_plan
from legacy_asof_provider import LegacyAsOfProvider, nse
from portfolio_research import (
    audit_allocation_cash,
    causal_feature_panel,
    cupid_membership_sensitivity,
    duration_episode_audit,
    historical_industry_flags,
    indicated_dividends,
    marked_loss_attribution,
    match_retained_actions,
    terminal_unit_fills,
    tri_attribution,
    worst_drawdown_indexes,
)
from portfolio_utilization import reconstruct
from precommitted import (
    downside_floor,
    execute,
    fresh_breakout,
    plan,
    pullback_step,
    select_by_year,
    select_from_curves,
    simulate,
)
from precommitted_controls import replay
from regime_metrics import summarize
from return_quality import drawdown_episodes
from rotation import (
    choose,
    industry_sensitivity_map,
    peer_relative_rank,
    percentiles,
    targets,
)
from round_trips import aggregate
from signal_funnel import (
    advancing_sessions,
    audit_pullback,
    audit_rank_reviews,
    consistency_rank,
    cost_outcomes,
    cutoff_stock_volatility,
    five_session_mark,
    market_residual_returns,
    selection_factor_at,
    signed_traded_value_balance,
    switch_baskets,
    switch_horizon,
    switch_mark,
    volatility_screen_statistics,
)
from study import w


def test_precommits_cash_and_does_not_spend_simultaneous_sale():
    book = {"A": 10}
    sells, buys = plan(book, 0, {"B": 1.0}, {"A": 100, "B": 100}, 1000, 0.001)
    assert sells == {"A": 10}
    assert buys == {}
    cash, _ = execute(book, 0, sells, buys, {"A": 100, "B": 100}, 0.001)
    assert cash == pytest.approx(999)
    assert book == {}


def test_gap_above_limit_skips_order_and_reservation():
    sells, buys = plan({}, 1000, {"A": 1}, {"A": 100}, 1000, 0.001)
    assert buys["A"][0] == 9
    book = {}
    cash, turnover = execute(book, 1000, sells, buys, {"A": 104}, 0.001)
    assert (book, cash, turnover) == ({}, 1000, 0)
    cash, turnover = execute(book, 1000, sells, buys, {"A": 102}, 0.001)
    assert book == {"A": 9}
    assert cash == pytest.approx(81.082)


@pytest.mark.parametrize(
    ("first", "second", "ex_at", "blocked_at", "transfer_at", "expected", "stage"),
    [
        (100, 102, None, None, None, "filled", None),
        (104, 90, None, None, None, "above_buy_limit", "original"),
        (100, 104, None, None, None, "above_buy_limit", "delayed"),
        (None, 90, None, None, None, "eq_open_missing", "original"),
        (100, None, None, None, None, "eq_open_missing", "delayed"),
        (100, 90, 1, None, None, "action_custody_or_announced_exit", "original"),
        (100, 90, 2, None, None, "action_custody_or_announced_exit", "delayed"),
        (100, 90, None, 1, None, "entry_blocked", "original"),
        (100, 90, None, 2, None, "entry_blocked", "delayed"),
        (100, 90, None, None, 2, "action_custody_or_announced_exit", "delayed"),
    ],
)
def test_delayed_review_freezes_orders_and_screens_both_openings(
    first, second, ex_at, blocked_at, transfer_at, expected, stage
):
    start = date(2020, 1, 1)
    days = [start + timedelta(days=i) for i in range(3)]
    # The intervening close would size a different order. The original reservation stays fixed.
    series = w.prepare_symbol_series(
        [
            w.DailyBar(
                d, opening, max(opening, close), min(opening, close), close, 1000
            )
            for d, opening, close in zip(
                days, (100, first, second), (100, 60, 103), strict=True
            )
            if opening is not None
        ]
    )
    reservations, fills = [], []
    with patch.object(core, "plan", buffered_plan):
        simulate(
            ({"A": series}, (days, {}), {}, None, days),
            {0: {"breadth": {"A": 1}}},
            "breadth",
            0,
            25,
            {},
            capital=1000,
            whole_shares=True,
            reserve_by_rank=True,
            fills=fills,
            share_actions={days[ex_at]: {"A": 2}} if ex_at is not None else None,
            entry_blocked={days[blocked_at]: {"A"}} if blocked_at is not None else None,
            position_transfers={days[transfer_at]: {"A": "B"}}
            if transfer_at is not None
            else None,
            review_delay_audit=reservations,
        )
    assert reservations[0]["quantity"] == 9 and reservations[0]["limit"] == 103
    assert reservations[0]["status"] == expected
    assert reservations[0].get("stopped_at") == stage
    assert research.verify_delayed_review_fills(days, fills, reservations) == 0
    if expected == "filled":
        assert reservations[0]["original_open"] == first
        assert len(fills) == 1 and fills[0][:6] == (
            days[2],
            "OPEN",
            "A",
            "BUY",
            9,
            second,
        )
        with pytest.raises(ValueError, match="frozen review"):
            research.verify_delayed_review_fills(days, [*fills, *fills], reservations)
    else:
        assert fills == []


def test_delayed_trim_never_uses_anticipated_sale_proceeds_and_forced_exit_stays_native():
    first = date(2020, 1, 1)
    days = [first + timedelta(days=i) for i in range(7)]
    quotes = w.prepare_symbol_series(
        [w.DailyBar(d, 100, 100, 100, 100, 1000) for d in days]
    )
    reservations, fills = [], []
    with patch.object(core, "plan", buffered_plan):
        simulate(
            ({"A": quotes, "B": quotes}, (days, {}), {}, None, days),
            {0: {"breadth": {"A": 1}}, 4: {"breadth": {"B": 1}}},
            "breadth",
            0,
            25,
            {},
            capital=1000,
            rebalance_interval=4,
            whole_shares=True,
            reserve_by_rank=True,
            fills=fills,
            announced_exits={days[5]: {"A"}},
            review_delay_audit=reservations,
        )
    assert [(day, name, side) for day, _, name, side, *_ in fills] == [
        (days[2], "A", "BUY"),
        (days[5], "A", "SELL"),
    ]
    assert [(p["symbol"], p["side"], p["status"]) for p in reservations] == [
        ("A", "BUY", "filled"),
        ("A", "SELL", "action_custody_or_announced_exit"),
    ]
    assert research.verify_delayed_review_fills(days, fills, reservations) == 1


def test_delayed_chronology_uses_absolute_review_phases_after_flat_start():
    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(5)]
    series = w.prepare_symbol_series(
        [w.DailyBar(d, 100, 100, 100, 100, 1000) for d in days]
    )
    orders = {2: {"breadth": {"A": 1}}}
    fills, reservations = [], []
    with patch.object(core, "plan", buffered_plan):
        simulate(
            ({"A": series}, (days, {}), {}, None, days),
            orders,
            "breadth",
            5,
            25,
            {},
            capital=1_000,
            whole_shares=True,
            reserve_by_rank=True,
            fills=fills,
            review_schedule={days[2]: 5},
            review_delay_audit=reservations,
        )
    assert [
        (row["review"], row["sleeve"], row["quantity"]) for row in reservations
    ] == [(str(days[2]), "5", 9)]
    assert len(fills) == 1 and fills[0][0] == days[4]
    assert research.verify_delayed_review_fills(days, fills, reservations) == 0


def test_execution_regime_counts_use_prior_close_and_closed_episode_exit():
    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(6)]
    cross = (days, dict(zip(days, [3, 3, 2, -3, 3, -4], strict=True)), {}, {}, {})
    scored, nav = days[1:], [100, 101, 102, 100, 102, 103]
    closed = [
        {"exit": str(days[1]), "net_pnl": 10},
        {"exit": str(days[4]), "net_pnl": -10},
        {"exit": str(days[5]), "net_pnl": 2},
    ]
    breakdown = research.execution_regime_episodes(scored, nav, cross, closed)
    assert [
        (
            label,
            row["sessions"],
            row["contiguous_regime_runs"],
            row["closed_positions"],
            row["closed_wins"],
        )
        for label, row in breakdown.items()
    ] == [
        ("rally", 3, 2, 2, 2),
        ("sideways", 1, 1, 0, 0),
        ("bear", 1, 1, 1, 0),
    ]
    prefix = research.execution_regime_episodes(scored[:3], nav[:4], cross, closed)
    assert sum(row["closed_positions"] for row in prefix.values()) == 1


def test_execution_closeout_does_not_normalize_to_a_future_split_or_successor():
    first, close, split, transfer = (
        date(2025, 12, 30) + timedelta(days=i) for i in range(4)
    )
    days = [first, close]
    cross = (days, {}, {}, {}, {})
    series = w.prepare_symbol_series(
        [
            w.DailyBar(first, 100, 100, 100, 100, 1000),
            w.DailyBar(close, 104, 104, 104, 104, 1000),
        ]
    )
    window = ({"A": series}, cross, {}, None, days)
    fills = [(first, "OPEN", "A", "BUY", 5, 100, 0.625, "0")]
    curve = [1_000, 998.75, 499.375 + 520 * 0.99875]
    actions, transfers = {split: {"A": 2}}, {transfer: {"A": "B"}}
    with pytest.raises(ValueError, match="terminal NAV differs"):
        research.summarize(
            window, curve, fills, 25, cross, share_actions=actions, gap_marks={}
        )
    metrics, episodes = research.execution_closeout(
        window,
        curve,
        fills,
        25,
        cross,
        actions,
        transfers,
        {},
        {},
    )
    assert metrics["open_instruments"] == 1
    assert metrics["held_unpriced_sessions"] == 0
    assert metrics["annual_return_pct"]["2025"] == pytest.approx(
        100 * (curve[-1] / 1_000 - 1)
    )
    assert episodes == []


def test_selector_uses_prior_year_only(tmp_path):

    path = tmp_path / "daily.csv"
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["model", "bps", "session", "opening_equity", "closing_equity"])
        for year in (2020, 2021):
            for model, end in [
                ("fast", 120 if year == 2020 else 40),
                ("breadth", 110 if year == 2020 else 200),
            ]:
                for index in range(200):
                    writer.writerow(
                        [
                            model,
                            25,
                            f"{year}-01-01",
                            100,
                            100 + (end - 100) * (index + 1) / 200,
                        ]
                    )
    selected = select_by_year(path)
    assert selected[2021] == "fast"
    assert selected[2022] == "breadth"
    assert selected[2023] == "cash"


def test_regimes_use_previous_close():

    days = [date(2020, 1, n) for n in (1, 2, 3, 4)]
    cross = (days, {days[0]: 3, days[1]: 0, days[2]: -3}, {}, {}, {})
    result = summarize(days[1:], [100, 101, 102, 103], cross)
    assert result["rally"]["sessions"] == 1
    assert result["sideways"]["sessions"] == 1
    assert result["bear"]["sessions"] == 1


def test_precommitted_selector_ignores_future_curve():

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(366)]
    fast = [100 + i * 0.1 for i in range(367)]
    breadth = [100 + i * 0.05 for i in range(367)]
    assert select_from_curves(days, {"fast": fast, "breadth": breadth})[2021] == "fast"
    fast[-1] = 1
    assert (
        select_from_curves(days, {"fast": fast, "breadth": breadth})[2021] == "breadth"
    )


def test_split_books_units_and_cancels_old_orders_with_raw_prices():

    first = date(2020, 1, 1)
    days = [first + timedelta(days=i) for i in range(5)]
    bars = [
        w.DailyBar(day, price, price, price, price, 1000 * (2 if i >= 2 else 1))
        for i, (day, price) in enumerate(zip(days, (100, 100, 50, 50, 50), strict=True))
    ]
    series = w.prepare_symbol_series(bars)
    panel = ({"A": series}, (days, {}), {"A": "sector"}, SimpleNamespace(), days)
    actions = {days[2]: {"A": 2}}
    features = causal_feature_panel(panel, actions)[0]["A"]
    assert [bar.close for bar in features.bars] == [100] * 5
    assert [bar.volume for bar in features.bars] == [1000] * 5
    assert features.bars[:2] == series.bars[:2]
    orders = {i: {"breadth": {"A": 0.1} if i == 0 else {}} for i in range(5)}
    fills = []
    reasons, terminal = [], {}
    curve, *_ = simulate(
        panel,
        orders,
        "breadth",
        0,
        0,
        {},
        fills=fills,
        rebalance_interval=1,
        share_actions=actions,
        terminal_state=terminal,
        fill_reasons=reasons,
    )
    assert [(f[0], f[3], f[4], f[5]) for f in fills] == [
        (days[1], "BUY", 250, 100),
        (days[3], "SELL", 500, 50),
    ]
    assert curve == [250_000] * 6
    assert [row[-1] for row in reasons] == ["sleeve_entry", "basket_removal"]
    assert terminal["0"]["holdings"] == {}
    assert terminal["0"]["cash_inr"] == 250_000
    assert terminal["0"]["buy_plan"] == terminal["0"]["sell_plan"] == {}
    history = [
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
    daily = reconstruct(
        days,
        panel[0],
        panel[1],
        history,
        0,
        starting_equity=250_000,
        share_actions=actions,
    )
    assert [row["nav"] for row in daily] == curve[1:]
    trip = aggregate(
        terminal_unit_fills(fills, actions), {"A": 50}, 0, starting_equity=250_000
    )
    assert len(trip["round_trips"]) == 1
    assert trip["round_trips"][0]["net_pnl"] == 0


def test_notice_requires_matching_hash_and_consensus(tmp_path):

    first, event = date(2020, 6, 1), date(2020, 6, 2)
    isin = "INE002A01018"
    row = {
        "symbol": "A",
        "isin": isin,
        "series": "EQ",
        "subject": "Bonus 1:1",
        "exDate": "02-Jun-2020",
    }
    location = tmp_path / "corporate-actions" / "source=nse" / "year=2020"
    location.mkdir(parents=True)

    def retain(record):
        body = json.dumps([record]).encode()
        filename = location / f"{hashlib.sha256(body).hexdigest()}.json"
        filename.write_bytes(body)
        return filename

    retain(row)
    symbols = {"A": (isin, "industry", "EQ")}
    marks = {isin: {first: None, event: None}}
    assert match_retained_actions(tmp_path, symbols, marks, [first, event])[0] == {
        event: {"A": 2}
    }
    conflicting = retain({**row, "subject": "Bonus 1:2"})
    verified, unresolved, *_ = match_retained_actions(
        tmp_path, symbols, marks, [first, event]
    )
    assert not verified
    assert unresolved[event]["A"] == "other_entitlement"
    conflicting.write_text("[]")
    with pytest.raises(nse.DailyProviderError, match="CORPORATE_ACTION_INVALID"):
        LegacyAsOfProvider(storage_root=tmp_path).retained_action_notices(2020)


def test_control_split_rescales_stop_and_cancels_event_day_exit():

    first = date(2020, 1, 1)
    days = [first + timedelta(days=i) for i in range(13)]
    bars = [w.DailyBar(day, 100, 105, 95, 100, 1000) for day in days[:11]]
    bars[10] = w.DailyBar(days[10], 100, 104, 96, 100, 1000)
    bars += [
        w.DailyBar(days[11], 50, 75, 40, 50, 2000),
        w.DailyBar(days[12], 45, 45, 45, 45, 2000),
    ]
    series = w.prepare_symbol_series(bars)
    data = {"A": series}
    panel = (data, (days, {}), {"A": "sector"}, SimpleNamespace(), days)
    action = {days[11]: {"A": 2}}
    normalized = causal_feature_panel(panel, action)[0]
    profile = "swing-growth-v3"
    ranks = {d: {profile: ["A"] if d == days[9] else []} for d in days}
    # A 20-session range is unavailable in this shortened fixture.
    raw = SimpleNamespace(
        bars=series.bars, date_to_idx=series.date_to_idx, med_range20=[10] * 13
    )
    trend = SimpleNamespace(bars=normalized["A"].bars, med_range20=[10] * 11 + [20] * 2)
    fills = []
    curve, *_ = replay(
        {"A": raw},
        days,
        ranks,
        {"A": "sector"},
        profile,
        days[9],
        days[-1],
        0,
        fills=fills,
        share_actions=action,
        feature_data={"A": trend},
    )
    buy, sell = fills
    assert buy[:4] == (days[10], "OPEN", "A", "BUY")
    assert sell[:4] == (days[12], "OPEN", "A", "SELL")
    assert sell[4:6] == (2 * buy[4], 45)
    assert curve[2] == curve[3]


def test_indicated_dividends_require_single_rupee_amount_and_revision_agreement():

    ex_date = date(2024, 2, 1)
    isin = "INE002A01018"
    row = {
        "isin": isin,
        "series": "EQ",
        "subject": "Interim Dividend - Rs 5.50 Per Share",
        "exDate": "01-Feb-2024",
        "recDate": "01-Feb-2024",
    }
    symbols = {"A": (isin, "sector", "EQ")}
    hints = {ex_date: {"A": "dividend"}}
    provider = SimpleNamespace(
        retained_action_notices=lambda year: {"a": [row], "b": [dict(row)]}
    )
    assert indicated_dividends(provider, symbols, {"2024": ["a", "b"]}, hints) == {
        (ex_date, "A"): Decimal("5.50")
    }
    provider.retained_action_notices = lambda year: {
        "a": [row],
        "b": [dict(row, recDate="-")],
    }
    assert indicated_dividends(provider, symbols, {"2024": ["a", "b"]}, hints) == {}


def test_peak_exit_uses_completed_close_and_defer_fill_to_next_open():

    first = date(2024, 1, 1)
    days = [first + timedelta(days=i) for i in range(4)]
    opens = [100, 101, 100, 76]
    closes = [100, 110, 93, 105]
    series = SimpleNamespace(
        date_to_idx={d: i for i, d in enumerate(days)},
        bars=[
            SimpleNamespace(open=op, close=cl)
            for op, cl in zip(opens, closes, strict=True)
        ],
    )
    data = {"A": series}
    orders = {0: {"breadth": {"A": 0.1}}}
    fills = []
    simulate(
        (data, (days, {}), {}, None, days),
        orders,
        "breadth",
        0,
        0,
        {},
        fills=fills,
        peak_exit_features=data,
    )
    assert [(f[0], f[3], f[5]) for f in fills] == [
        (days[1], "BUY", 101),
        (days[3], "SELL", 76),
    ]


def test_industry_cap_counts_names_per_sleeve_and_preserves_rank():

    ranked = ["A", "B", "C", "D"]
    sectors = {"A": "one", "B": "one", "C": "two", "D": "three"}
    assert choose(ranked, sectors) == ranked
    assert choose(ranked, sectors, sector_cap=1) == ["A", "C", "D"]


def test_persistence_gate_rejects_a_recent_fade_even_with_positive_slow_momentum():

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(261)]
    rising = [50 + i / 5 for i in range(len(days))]
    fading = [*rising[:-1], 94]
    data = {
        symbol: w.prepare_symbol_series(
            [
                w.DailyBar(day, close, close + 1, close - 1, close, 5_000_000)
                for day, close in zip(days, closes, strict=True)
            ]
        )
        for symbol, closes in (("rising", rising), ("fading", fading))
    }
    panel = (
        data,
        w.compute_daily_cross_section(data),
        {"rising": "one", "fading": "two"},
        SimpleNamespace(snapshot_for=lambda day: None),
        days,
    )
    assert set(targets(panel, 260)["fast"]) == {"rising", "fading"}
    assert set(targets(panel, 260, persistence=True)["fast"]) == {"rising"}


def test_marked_attribution_reconciles_across_a_share_event_and_includes_peak_loss():

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(3)]
    series = SimpleNamespace(
        date_to_idx={d: i for i, d in enumerate(days)},
        bars=[SimpleNamespace(close=px) for px in (100, 50, 45)],
    )
    panel = ({"A": series}, None, {"A": "Financials"}, None, days)
    fills = [(days[0], "OPEN", "A", "BUY", 5, 100, 1, "sleeve")]
    curve = [1000, 999, 999, 949]
    attribution = marked_loss_attribution(panel, curve, fills, {days[1]: {"A": 2}}, 0)
    assert worst_drawdown_indexes(curve) == (0, 3)
    assert attribution["symbol_net_pnl_inr"] == {"A": -51}
    assert attribution["drawdown_industry_pnl_inr"] == {"Financials": -51}


def test_bonus_identity_override_requires_notice_agreement_and_locks_until_release(
    monkeypatch,
):

    first = date(2024, 1, 1)
    days = [first + timedelta(days=i) for i in range(4)]
    meta = ("ISSUER", str(days[1]), "OLD", "NEW", 3, str(days[3]), "official")
    monkeypatch.setattr(research, "BONUS_IDENTITY_EVIDENCE", (meta,))
    panel = (
        {"ISSUER": SimpleNamespace(date_to_idx={d: i for i, d in enumerate(days)})},
        None,
        None,
        None,
        days,
    )
    actions = {days[1]: {}}
    notices = {days[1]: {"ISSUER": "other_entitlement"}}
    evidence = [
        {
            "date": str(days[1]),
            "symbol": "ISSUER",
            "notices": [
                {
                    "isin": "OLD",
                    "category": "verified_share_candidate",
                    "multiplier": 3,
                    "hashes": ["sha"],
                }
            ],
        }
    ]
    locked, accepted = research.verified_bonus_exceptions(
        panel,
        {"ISSUER": ("NEW", "industry", "EQ")},
        actions,
        notices,
        {"2024": ["sha"]},
        evidence,
    )
    assert accepted[0]["tradable_from"] == str(days[3])
    assert actions[days[1]] == {"ISSUER": 3}
    assert dict(locked) == {days[1]: {"ISSUER"}, days[2]: {"ISSUER"}}
    assert notices[days[1]] == {}
    with pytest.raises(ValueError, match="no longer matches"):
        research.verified_bonus_exceptions(
            panel,
            {"ISSUER": ("NEW", "industry", "EQ")},
            actions,
            notices,
            {"2024": ["changed"]},
            evidence,
        )


def test_child_claim_keeps_fraction_unpriced_and_uses_only_observed_listed_marks(
    monkeypatch,
):

    first = date(2024, 1, 1)
    days = [first + timedelta(days=i) for i in range(4)]
    monkeypatch.setattr(
        research,
        "DEMERGER_EVIDENCE",
        (
            (
                "PARENT",
                "PID",
                str(days[1]),
                str(days[1]),
                (("CHILD", "CID", 3, 2, str(days[2])),),
                ("issuer",),
            ),
        ),
    )
    panel = ({"PARENT": None}, None, None, None, days)
    fills = [
        (days[0], "OPEN", "PARENT", "BUY", 3, 100, 0, "sleeve"),
        (days[1], "OPEN", "PARENT", "SELL", 3, 10, 0, "sleeve"),
    ]
    evidence = [
        {"date": str(days[1]), "symbol": "PARENT", "notices": [{"isin": "PID"}]}
    ]
    claims, marks, flags = research.verified_child_claims(
        panel,
        {"PARENT": ("PID", "industry", "EQ")},
        fills,
        {},
        {
            "CID": {
                days[1]: SimpleNamespace(close=999),
                days[2]: SimpleNamespace(close=40),
            }
        },
        evidence,
        0,
    )
    assert claims[0]["shares"] == 4
    assert claims[0]["fraction_numerator"] == 1
    assert claims[0]["first_mark"]["session"] == str(days[2])
    assert claims[0]["terminal_mark"] is None
    assert marks == [0, 0, 160, 0]
    assert flags == [True, False, True, False]


def test_cupid_cutoff_keeps_bars_but_removes_early_membership_and_breadth_input():

    days = [date(2026, 9, 1) + timedelta(days=i) for i in range(32)]
    data = {
        s: w.prepare_symbol_series(
            [
                w.DailyBar(d, px, px, px, px, 1000)
                for i, d in enumerate(days)
                for px in [100 + step * i]
            ]
        )
        for s, step in (("BASE", 1), ("CUPID", -1))
    }
    cross = w.compute_daily_cross_section(data)
    panel = (
        data,
        cross,
        {"BASE": "sector", "CUPID": "sector"},
        SimpleNamespace(snapshot_for=lambda day: None),
        days,
    )
    filtered = cupid_membership_sensitivity(panel)
    early = date(2026, 9, 29)
    late = date(2026, 9, 30)
    assert filtered[0] is data
    assert filtered[3].snapshot_for(early).members == {"BASE"}
    assert filtered[3].snapshot_for(late) is None
    assert (
        filtered[1][1][early]
        == w.compute_daily_cross_section({"BASE": data["BASE"]})[1][early]
    )
    assert filtered[1][1][late] == cross[1][late]


def test_consistency_distinguishes_a_single_jump_and_ignores_recent_and_future_closes():

    steady = [SimpleNamespace(close=100 + i) for i in range(101)]
    jump = [SimpleNamespace(close=100 if i < 50 else 180) for i in range(101)]
    assert advancing_sessions(steady, 90) == 60
    assert advancing_sessions(jump, 90) == 1
    for i in range(71, 101):
        steady[i].close = jump[i].close = 999 - i
    data = {
        "A": SimpleNamespace(bars=steady, date_to_idx={"d": 90}),
        "B": SimpleNamespace(bars=jump, date_to_idx={"d": 90}),
    }
    assert consistency_rank({"A": 0.5, "B": 0.6}, data, "d") == pytest.approx(
        {"A": 0.625, "B": 0.45}
    )


def test_five_session_signal_has_no_entry_on_action_day_and_requires_full_prices():

    days = list(range(7))
    bars = [SimpleNamespace(open=100 + i, close=110 + i) for i in days]
    series = SimpleNamespace(bars=bars, date_to_idx={i: i for i in days})
    panel = ({"A": series}, None, None, None, days)
    assert five_session_mark(panel, 2, "A", {}, {}, {}, {}) == ("pending", None)
    assert five_session_mark(panel, 0, "A", {}, {}, {}, {1: {"A": 2}}) == (
        "entry_action_cancels_order",
        None,
    )
    assert five_session_mark(panel, 0, "A", {1: {"A"}}, {}, {}, {}) == (
        "entry_blocked",
        None,
    )
    assert five_session_mark(panel, 0, "A", {}, {4: {"A"}}, {}, {}) == (
        "known_event_or_lock",
        None,
    )
    status, ratio = five_session_mark(panel, 0, "A", {}, {}, {}, {})
    assert status == "marked"
    assert ratio == 115 / 101
    by_cost = cost_outcomes([ratio])
    assert by_cost[25]["mean_net_pct"] > by_cost[100]["mean_net_pct"]
    del series.date_to_idx[3]
    assert five_session_mark(panel, 0, "A", {}, {}, {}, {}) == ("missing_bar", None)


def test_signal_audit_reconciles_omissions_and_deduplicates_persistent_setups():

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(16)]
    series = SimpleNamespace(
        bars=[SimpleNamespace(open=100, close=103) for _ in days],
        date_to_idx={day: i for i, day in enumerate(days)},
    )
    data = dict.fromkeys("ABC", series)
    panel = (data, None, dict.fromkeys(data, "Industry"), None, days)
    old = {i: {"breadth": {"A": 0.1, "B": 0.1}} for i in (0, 5, 10, 15)}
    new = {i: {"breadth": {"A": 0.1, "C": 0.1}} for i in old}
    ranks = {days[i]: ({"A": 1, "B": 2, "C": 3}, {"A": 1, "C": 2, "B": 3}) for i in old}
    result = audit_rank_reviews(
        panel,
        old,
        new,
        ranks,
        {},
        {},
        {},
        {},
        filled={"reference": {(days[1], "B")}, "consistency": set()},
        regimes=dict.fromkeys(days, "rally"),
    )
    assert result["changed_basket_reviews"] == 4
    assert len(result["changed_setup_events"]) == 2
    reference = next(
        row
        for row in result["census"]
        if row["dimension"] == "all" and row["cohort"] == "reference"
    )
    assert (
        reference["eligible_rows"]
        == reference["shortlist_rows"] + reference["industry_cap"]
        == 12
    )
    assert reference["fresh_rows"] == 2
    assert reference["longest_no_fresh_review_run"] == 3
    assert reference["without_next_open"] == 2
    assert reference["with_next_open_buy"] == 1


def test_pullback_requires_two_distinct_completed_closes_and_expires():

    assert pullback_step(100, 1, False, 99, None) == ("waiting", False)
    assert pullback_step(100, 2, False, 97, None) == ("waiting", True)
    assert pullback_step(100, 3, True, 99, None) == ("confirmed", True)
    assert pullback_step(100, 5, True, 99, None) == ("confirmed", True)
    assert pullback_step(100, 5, True, 98, None) == ("expired", True)
    assert pullback_step(100, 4, True, None, None) == ("missing_close", True)
    assert pullback_step(100, 4, True, 101, "share_action") == ("share_action", True)


def test_pullback_account_preserves_review_quantity_and_waits_for_next_open():

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(6)]
    bars = [
        SimpleNamespace(open=o, close=c)
        for o, c in ((100, 100), (101, 97), (97, 99), (102, 98), (98, 95), (95, 101))
    ]
    data = {
        "A": SimpleNamespace(bars=bars, date_to_idx={d: i for i, d in enumerate(days)})
    }
    panel = (data, None, None, None, days)
    orders = {0: {"breadth": {"A": 1}}}
    immediate, delayed, audit = [], [], []
    simulate(panel, orders, "breadth", 0, 25, {}, fills=immediate, capital=1000)
    simulate(
        panel,
        orders,
        "breadth",
        0,
        25,
        {},
        fills=delayed,
        capital=1000,
        pullback_events=audit,
    )
    assert [(row[0], row[4], row[5]) for row in immediate] == [(days[1], 9, 101)]
    assert [(row[0], row[4], row[5]) for row in delayed] == [(days[3], 9, 102)]
    assert [
        (row["review"], row["decision"], row["execution"], row["status"])
        for row in audit
    ] == [
        (str(days[0]), str(days[2]), str(days[3]), "filled"),
    ]

    canceled = []
    simulate(
        panel,
        orders,
        "breadth",
        0,
        25,
        {},
        capital=1000,
        pullback_events=canceled,
        announced_exits={days[3]: {"A"}},
    )
    assert [row["status"] for row in canceled] == ["announced_exit"]

    after_cutoff, prefix = [], []
    simulate(
        panel,
        orders,
        "breadth",
        0,
        25,
        {},
        fills=after_cutoff,
        capital=1000,
        pullback_events=[],
    )
    simulate(
        (*panel[:-1], days[:3]),
        orders,
        "breadth",
        0,
        25,
        {},
        fills=prefix,
        capital=1000,
        pullback_events=[],
    )
    assert prefix == [row for row in after_cutoff if row[0] <= days[2]] == []


def test_pullback_census_counts_nonfills_and_continuing_appearances():

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(16)]
    data = {
        "A": SimpleNamespace(
            date_to_idx=dict(zip(days, range(len(days)), strict=True)),
            bars=[
                SimpleNamespace(
                    open=102, close={1: 97, 2: 99, 5: 105, 7: 110, 10: 107}.get(i, 100)
                )
                for i in range(len(days))
            ],
        ),
        "B": SimpleNamespace(
            date_to_idx=dict(zip(days, range(len(days)), strict=True)),
            bars=[SimpleNamespace(open=101, close=100) for _ in days],
        ),
    }
    panel = (data, None, None, None, days)
    orders = {0: {"breadth": {"A": 0.1, "B": 0.1}}, 5: {"breadth": {"A": 0.1}}}
    result = audit_pullback(
        panel, panel, orders, {}, {}, {}, {}, dict.fromkeys(days, "sideways")
    )
    total = next(
        summary for summary in result["summary"] if summary["dimension"] == "all"
    )
    assert total["counts"] == {
        "shortlist_rows": 3,
        "continuing_rows": 1,
        "deduplicated_setups": 2,
        "immediate_filled": 2,
        "pullback_filled": 1,
        "pullback_expired": 1,
        "both_open_fills": 1,
    }
    costs = total["by_round_trip_bps"][25]
    assert costs["all_resolved_common_exit"]["count"] == 2
    assert costs["both_filled_common_exit"]["count"] == 1
    assert costs["both_filled_common_exit"]["pullback_minus_immediate_mean_pp"] == 0
    assert (
        costs["both_filled_five_session_hold"]["pullback_minus_immediate_mean_pp"] > 4
    )

    result = audit_pullback(
        panel,
        panel,
        {0: orders[0]},
        {days[3]: {"A": 2}},
        {},
        {},
        {},
        dict.fromkeys(days, "sideways"),
    )
    trial = next(r for r in result["opportunities"] if r["symbol"] == "A")
    assert trial["pullback"]["entry_status"] == "share_action"
    assert trial["pullback"]["entry"] is None


def test_confirmed_floor_exit_defers_through_a_lock_and_allows_normal_reentry():

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(42)]
    special = {21: 98, 22: 97, 23: 103, 24: 104}
    bars = [
        SimpleNamespace(session=d, open=special.get(i, 100), close=special.get(i, 100))
        for i, d in enumerate(days)
    ]
    series = SimpleNamespace(
        bars=bars, date_to_idx={day: i for i, day in enumerate(days)}
    )
    data = {"A": series}
    assert downside_floor(series, days, 21, None) == (100, False)
    assert downside_floor(series, days, 22, 100) == (100, True)
    assert downside_floor(series, days, 23, 100) == (None, False)

    fills, events = [], []
    simulate(
        (data, None, None, None, days),
        {i: {"breadth": {"A": 1}} for i in (0, 20, 40)},
        "breadth",
        0,
        25,
        {},
        fills=fills,
        capital=1000,
        downside_features=data,
        downside_events=events,
        locked_symbols={days[23]: {"A"}},
    )
    assert [(e["decision"], e["exit"], e["raw_open"]) for e in events] == [
        (str(days[22]), str(days[24]), 104),
    ]
    assert [(row[0], row[3]) for row in fills] == [
        (days[1], "BUY"),
        (days[24], "SELL"),
        (days[41], "BUY"),
    ]
    del series.date_to_idx[days[22]]
    assert downside_floor(series, days, 22, 100) == (None, False)


def test_drawdown_intervals_and_tri_log_components_reconcile():

    assert drawdown_episodes([100, 95, 90, 110, 104, 120, 111]) == [
        (0, 2, 3),
        (3, 4, 5),
        (5, 6, None),
    ]
    daily = [
        {"day": "2024-01-01", "nav": 100, "invested": 0, "cash": 100, "fees": 0},
        {"day": "2024-01-02", "nav": 100, "invested": 0, "cash": 100, "fees": 0},
        {"day": "2024-01-03", "nav": 99, "invested": 40, "cash": 59.05, "fees": 0.05},
    ]
    labels = {date(2024, 1, 2): "rally", date(2024, 1, 3): "bear"}
    audit = tri_attribution(daily, [100, 102, 101], labels, 25)
    assert audit["rally"]["cash_log_points"] == pytest.approx(-100 * log(1.02))
    assert audit["rally"]["invested_residual_log_points"] == pytest.approx(0)
    assert audit["all"]["active_log_points"] == pytest.approx(
        100 * (log(0.99) - log(1.01))
    )
    assert audit["bear"]["modeled_fill_cost_log_points"] < 0


def test_rank_cash_reservation_is_invariant_to_unequal_rank_ticker_renaming():

    for leader, follower in (("Z", "A"), ("AA", "ZZ")):
        scored = peer_relative_rank({leader: 0.20, follower: 0.10}, {})
        weight_order = sorted(scored, key=lambda symbol: (-scored[symbol], symbol))
        weights = dict.fromkeys(weight_order, 0.5)
        marks = {leader: 100, follower: 100, "OLD": 100}
        sells, buys = plan(
            {"OLD": 7}, 105, weights, marks, 1000, 0.00125, reserve_by_rank=True
        )
        assert sells == {"OLD": 7}
        assert buys == {leader: (1, 103)}
        _, alphabetical = plan({"OLD": 7}, 105, weights, marks, 1000, 0.00125)
        assert list(alphabetical) == [min(leader, follower)]
        _, cashless = plan(
            {"OLD": 7}, 0, weights, marks, 1000, 0.00125, reserve_by_rank=True
        )
        assert not cashless


def test_allocation_attribution_partitions_observed_cash_without_double_counting():

    day = date(2024, 1, 1)
    event = {
        "review": str(day),
        "opening": "2024-01-02",
        "nav_inr": 1000,
        "target_weight_sum": 0.4,
        "post_open_cash_inr": 725,
        "missed_buy_reserve_inr": {"over_limit": 50},
        "net_open_sales_inr": 200,
        "opening_price_improvement_inr": 10,
        "differing_review": True,
        "differing_order_quantities": 2,
        "cash_clipped_at_limit_inr": 15,
        "buy_demand_after_buffer_inr": 60,
        "demand_removed_by_rounding_inr": 3,
        "demand_removed_by_buffer_inr": 7,
        "missing_target_close_inr": 0,
    }
    result = audit_allocation_cash([event], {day: 42}, {day: "bear"})
    assert event["cash_split_inr"] == pytest.approx(
        {
            "breadth_reserve": 500,
            "empty_slots": 100,
            "missed_buy_reserve": 50,
            "same_open_sale_proceeds": 75,
            "buy_price_improvement": 0,
            "unassigned": 0,
        }
    )
    assert (
        result["all"]["rank_sensitive_reviews"]
        == result["bear"]["rank_sensitive_reviews"]
        == 1
    )


def test_fresh_breakout_uses_prior_highs_and_median_volume_only():

    bars = [SimpleNamespace(close=100, high=105, volume=100) for _ in range(22)]
    bars[20] = SimpleNamespace(close=106, high=108, volume=120)
    bars[21] = SimpleNamespace(close=600, high=900, volume=100_000)
    series = SimpleNamespace(bars=bars, date_to_idx={"decision": 20})
    assert fresh_breakout(series, "decision") == "confirmed"
    bars[20].volume = 119
    assert fresh_breakout(series, "decision") == "weak_breakout_volume"
    bars[20].close = 105
    assert fresh_breakout(series, "decision") == "no_fresh_high"


def test_sale_followup_waits_for_completed_sale_and_blocks_account_duplicates(
    monkeypatch,
):

    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(7)]
    data = {}
    for name, price in (("OLD", 120), ("A", 50), ("B", 50)):
        data[name] = SimpleNamespace(
            bars=[SimpleNamespace(open=price, close=price) for _ in days],
            date_to_idx={day: i for i, day in enumerate(days)},
        )
    panel = (
        data,
        (None, None, None, None, dict.fromkeys(days, 60)),
        dict.fromkeys(data, "group"),
        None,
        days,
    )
    monkeypatch.setattr(core.rotation, "still_breadth_eligible", lambda *_: True)
    monkeypatch.setattr(
        core,
        "fresh_breakout",
        lambda series, _day: "confirmed" if series is data["A"] else "no_fresh_high",
    )

    def run(mode, *, second_sleeve=None, locks=None, actions=None):
        orders = {0: {"breadth": {"OLD": 1}}, 4: {"breadth": {"A": 0.5, "B": 0.5}}}
        evidence = {"reviews": [], "opportunities": []}
        fills = []
        streams = [
            core.simulation_steps(
                panel,
                orders,
                "breadth",
                0,
                25,
                {},
                capital=1000,
                rebalance_interval=4,
                retry_followup=True,
                locked_symbols=locks,
                share_actions=actions,
                fills=fills,
            )
        ]
        if second_sleeve:
            streams.append(
                core.simulation_steps(
                    panel,
                    {
                        2: {"breadth": {second_sleeve: 1}},
                        6: {"breadth": {second_sleeve: 1}},
                    },
                    "breadth",
                    2,
                    25,
                    {},
                    capital=1000,
                    rebalance_interval=4,
                    retry_followup=True,
                    fills=fills,
                )
            )
        for i in range(len(days)):
            core.reserve_sale_followups(
                [next(stream) for stream in streams],
                data,
                panel,
                i,
                0.00125,
                mode,
                evidence,
                actions,
                locks,
                {},
                {},
            )
        for stream in streams:
            core.finish_simulation(stream)
        return {
            (row["symbol"], row["status"]) for row in evidence["opportunities"]
        }, fills

    only_fresh, fills = run("breakout")
    assert only_fresh == {("A", "filled"), ("B", "no_fresh_high")}
    assert [(day, symbol, side) for day, _, symbol, side, *_ in fills] == [
        (days[1], "OLD", "BUY"),
        (days[5], "OLD", "SELL"),
        (days[6], "A", "BUY"),
    ]
    assert run("mechanical")[0] == {("A", "filled"), ("B", "filled")}
    assert run("mechanical", second_sleeve="A")[0] == {
        ("A", "already_held_or_queued"),
        ("B", "filled"),
    }
    assert run("mechanical", locks={days[5]: {"OLD"}})[0] == {
        ("A", "no_completed_sales"),
        ("B", "no_completed_sales"),
    }
    assert run("breakout", actions={days[6]: {"A": 2}})[0] == {
        ("A", "share_action"),
        ("B", "no_fresh_high"),
    }


def test_missing_industry_loses_peer_bonus_and_uses_one_shared_cap():

    sectors = {
        "X": "Unclassified",
        "Y": "Unclassified",
        "Z": "Unclassified",
        "Q": " Unknown ",
        "P": "",
        "A": "Banks",
        "B": "Banks",
        "C": "Banks",
    }
    scores = {
        "X": 0.8,
        "Y": 0.9,
        "Z": 1,
        "Q": 0.85,
        "P": 0.95,
        "A": 0.1,
        "B": 0.15,
        "C": 0.2,
    }
    frozen = peer_relative_rank(scores, sectors)
    revised_map = industry_sensitivity_map(sectors, strict=False)
    strict_map = industry_sensitivity_map(sectors, strict=True)
    revised = peer_relative_rank(scores, revised_map)
    absolute = percentiles(scores)
    assert frozen["X"] != absolute["X"]
    for name in "XYZQP":
        assert revised[name] == absolute[name]
    candidate_order = ["Z", "P", "Y", "Q", "X", "A", "B", "C"]
    assert choose(candidate_order, revised_map) == ["Z", "P", "A", "B"]
    assert choose(candidate_order, strict_map) == ["A", "B"]


def test_industry_history_respects_exact_identity_release_cutoff_and_expiry():

    known = datetime.fromisoformat("2026-08-12T08:56:38+00:00")
    effective_from, effective_to = date(2026, 3, 31), date(2026, 9, 29)
    dated = {"RIGHT": [(known, effective_from, effective_to, "Banks")]}
    receipts = {"RIGHT": [(known, "Banks")]}
    assert historical_industry_flags(
        "RIGHT",
        "Banks",
        date(2026, 8, 12),
        9,
        15,
        receipts,
        dated,
    ) == dict.fromkeys(
        (
            "dated_label_rows",
            "dated_label_matches",
            "receipt_seen_rows",
            "receipt_label_matches",
        ),
        False,
    )
    assert all(
        historical_industry_flags(
            "RIGHT", "Banks", date(2026, 8, 12), 15, 30, receipts, dated
        ).values()
    )
    out = historical_industry_flags(
        "RIGHT", "Banks", date(2026, 9, 30), 15, 30, receipts, dated
    )
    assert not out["dated_label_rows"] and out["receipt_seen_rows"]
    assert not any(
        historical_industry_flags(
            "OTHER", "Banks", date(2026, 8, 12), 15, 30, receipts, dated
        ).values()
    )


def test_successor_transfer_cancels_pending_sell_and_preserves_position_episode():

    days = [date(2021, 3, 10) + timedelta(days=i) for i in range(6)]
    old, new = "OLD", "NEW"
    prices = {
        old: w.prepare_symbol_series(
            [
                w.DailyBar(day, price, price, price, price, 1000)
                for day, price in zip(days[:4], [100, 100, 110, 22], strict=True)
            ]
        ),
        new: w.prepare_symbol_series(
            [
                w.DailyBar(day, price, price, price, price, 1000)
                for day, price in zip(days[4:], [23, 24], strict=True)
            ]
        ),
    }
    cross = (days, {}, {}, {}, {})
    panel = (prices, cross, {}, None, days)
    orders = {
        i: {
            "breadth": {old: 0.5}
            if i == 0
            else {old: 0.2}
            if i == 1
            else {old: 0.22}
            if i == 2
            else {}
        }
        for i in range(len(days))
    }
    acts, transfers, locks = (
        {days[3]: {old: 5}},
        {days[4]: {old: new}},
        {days[3]: {old, new}, days[4]: {old, new}},
    )
    fills = []
    curve, *_ = simulate(
        panel,
        orders,
        "breadth",
        0,
        0,
        {},
        fills=fills,
        capital=1000,
        rebalance_interval=1,
        share_actions=acts,
        locked_symbols=locks,
        entry_blocked={day: {new} for day in days},
        position_transfers=transfers,
    )
    # Five initial units, three sold before the split, two remaining units split
    # into ten shares. The obsolete sale never fills on the transfer day.
    assert [(row[0], row[2], row[3], row[4]) for row in fills] == [
        (days[1], old, "BUY", 5),
        (days[2], old, "SELL", 3),
        (days[5], new, "SELL", 10),
    ]
    assert curve[4:6] == pytest.approx([1050, 1060])
    ledger = aggregate(
        terminal_unit_fills(fills, acts, transfers), {}, 0, starting_equity=1000
    )
    assert ledger["round_trips"] == [
        {
            "symbol": new,
            "entry": str(days[1]),
            "exit": str(days[5]),
            "net_pnl": 70,
        }
    ]
    fields = ("day", "phase", "symbol", "side", "quantity", "price", "fee", "sleeve")
    raw_fills = [
        dict(zip(fields, (str(row[0]), *row[1:]), strict=True)) for row in fills
    ]
    daily = reconstruct(
        days,
        prices,
        cross,
        raw_fills,
        0,
        starting_equity=1000,
        share_actions=acts,
        position_transfers=transfers,
    )
    assert [row["nav"] for row in daily] == pytest.approx(curve[1:])
    assert sum(row["new_entries"] for row in daily) == 1


def test_v3_successor_preserves_stop_and_ledger_without_trading_transition_bar():

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(36)]
    old, new, profile = "OLD", "NEW", "swing-growth-v3"
    data = {
        old: w.prepare_symbol_series(
            [
                w.DailyBar(day, 100, 102, 97 if i < 29 else 99, 100, 1000)
                for i, day in enumerate(days[:33])
            ]
            + [w.DailyBar(days[33], 20, 20.4, 19.6, 20, 5000)]
        ),
        new: w.prepare_symbol_series(
            [
                w.DailyBar(days[34], 20, 40, 8, 20.25, 5000),
                w.DailyBar(days[35], 18, 20, 17, 18.5, 5000),
            ]
        ),
    }
    cross = (days, {}, {}, {}, {})
    sectors = {old: "industry", new: "industry"}
    actions, transfers = {days[33]: {old: 5}}, {days[34]: {old: new}}
    locks = {day: {old, new} for day in days[33:35]}
    features = causal_feature_panel(
        (data, cross, sectors, None, days), actions, compute_cross=False
    )[0]
    ranks = {day: {profile: [old] if i == 30 else []} for i, day in enumerate(days)}
    fills = []
    curve, _, trade_ledger, _ = replay(
        data,
        days,
        ranks,
        sectors,
        profile,
        days[30],
        days[-1],
        25,
        fills=fills,
        share_actions=actions,
        locked_symbols=locks,
        feature_data=features,
        position_transfers=transfers,
        entry_blocked={day: {new} for day in days},
    )
    buy, sale = fills
    assert buy[:4] == (days[31], "OPEN", old, "BUY")
    assert sale[:6] == (days[35], "OPEN", new, "SELL", buy[4] * 5, 18)
    assert len(trade_ledger) == 1
    book = aggregate(terminal_unit_fills(fills, actions, transfers), {}, 25 / 20000)
    assert book["round_trips"][0]["entry"] == str(days[31])
    assert book["round_trips"][0]["net_pnl"] == pytest.approx(trade_ledger[0][4])
    fields = ("day", "phase", "symbol", "side", "quantity", "price", "fee", "sleeve")
    raw = [dict(zip(fields, (str(row[0]), *row[1:]), strict=True)) for row in fills]
    daily = reconstruct(
        days[30:],
        data,
        cross,
        raw,
        25,
        share_actions=actions,
        position_transfers=transfers,
    )
    assert [row["nav"] for row in daily] == pytest.approx(curve[1:])
    assert sum(row["new_entries"] for row in daily) == 1


def test_duration_audit_counts_continuous_instrument_episode_across_same_open_netting():

    days = [date(2021, 1, 4) + timedelta(days=i) for i in range(5)]
    fills = [
        (days[0], "OPEN", "A", "BUY", 10, 10, 0, "0"),
        (days[2], "OPEN", "A", "SELL", 10, 11, 0, "0"),
        (days[2], "OPEN", "A", "BUY", 10, 11, 0, "5"),
        (days[4], "OPEN", "A", "SELL", 10, 12, 0, "5"),
    ]
    result = duration_episode_audit(({}, None, None, None, days), fills, {}, {}, {}, 0)
    assert result["instrument_episodes"] == {
        "completed": 1,
        "median_sessions": 5,
        "p90_sessions": 5,
    }
    assert result["pooled_sleeve_episodes"] == {
        "completed": 2,
        "median_sessions": 3.0,
        "p90_sessions": 3,
    }
    assert result["same_open_fully_netted_groups"] == 1


def test_split_bonus_units_mark_in_nav_before_they_are_tradable():

    dates = [date(2016, 9, 6) + timedelta(days=i) for i in range(6)]
    old = w.prepare_symbol_series(
        [
            w.DailyBar(day, p, p, p, p, 1000)
            for day, p in zip(dates[:3], [100, 100, 10], strict=True)
        ]
    )
    new = w.prepare_symbol_series(
        [
            w.DailyBar(day, p, p, p, p, 1000)
            for day, p in zip(dates[3:], [10, 11, 12], strict=True)
        ]
    )
    panel = ({"OLD": old, "NEW": new}, (dates, {}), {}, None, dates)
    orders = {i: {"breadth": {"OLD": 0.5} if i == 0 else {}} for i in range(len(dates))}
    actions = {dates[2]: {"OLD": 10}}
    transfers = {dates[3]: {"OLD": "NEW"}}
    locks = {day: {"OLD", "NEW"} for day in dates[2:4]}
    restricted = {dates[2]: {"OLD": (dates[5], 5)}}
    fills = []
    curve, *_ = simulate(
        panel,
        orders,
        "breadth",
        0,
        0,
        {},
        fills=fills,
        capital=1000,
        rebalance_interval=1,
        share_actions=actions,
        locked_symbols=locks,
        position_transfers=transfers,
        bonus_trade_restrictions=restricted,
    )
    assert [(f[0], f[2], f[3], f[4]) for f in fills] == [
        (dates[1], "OLD", "BUY", 5),
        (dates[4], "NEW", "SELL", 25),
        (dates[5], "NEW", "SELL", 25),
    ]
    assert curve[3:] == pytest.approx([1000, 1000, 1050, 1075])
    ledger = aggregate(
        terminal_unit_fills(fills, actions, transfers), {}, 0, starting_equity=1000
    )
    assert ledger["nav"] == pytest.approx(curve[-1])
    assert ledger["round_trips"][0]["net_pnl"] == pytest.approx(75)


def test_selection_ledger_does_not_change_buffered_cash_reservations():

    start = date(2024, 1, 1)
    days = [start + timedelta(days=i) for i in range(3)]
    series = w.prepare_symbol_series(
        [w.DailyBar(day, 100, 102, 98, 100, 1000) for day in days]
    )
    panel = (dict.fromkeys(("B", "A"), series), (days, {}), {}, None, days)
    orders = {0: {"breadth": {"B": 0.9, "A": 0.9}}}
    ordinary, audited, events = [], [], []
    with patch("precommitted.plan", buffered_plan):
        result = simulate(
            panel,
            orders,
            "breadth",
            0,
            25,
            {},
            fills=ordinary,
            capital=1000,
            reserve_by_rank=True,
        )
        traced = simulate(
            panel,
            orders,
            "breadth",
            0,
            25,
            {},
            fills=audited,
            capital=1000,
            reserve_by_rank=True,
            selection_events=events,
        )
    assert result[0] == traced[0] and ordinary == audited
    assert events == [
        {
            "review": days[0],
            "sleeve": "0",
            "held": frozenset(),
            "shortlist": ("B", "A"),
            "requested": {"B": 9, "A": 9},
            "reserved": {"B": 9},
        }
    ]


def test_frozen_review_executes_on_restored_open_without_extra_review():

    days = [date(2020, 7, i) for i in (9, 10, 13, 14, 15)]
    series = w.prepare_symbol_series(
        [
            w.DailyBar(day, price, price, price, price, 1000)
            for day, price in zip(days, (100, 100, 102, 110, 111), strict=True)
        ]
    )
    panel = ({"A": series}, (days, {}), {}, None, days)
    orders = {1: {"breadth": {"A": 0.5}}, 3: {"breadth": {}}}
    schedule = {days[1]: 0, days[3]: 0}
    fills, reviews = [], []
    simulate(
        panel,
        orders,
        "breadth",
        0,
        0,
        {},
        capital=1000,
        fills=fills,
        review_schedule=schedule,
        selection_events=reviews,
    )
    assert [r["review"] for r in reviews] == [days[1], days[3]]
    assert [f[:6] for f in fills] == [
        (days[2], "OPEN", "A", "BUY", 5, 102),
        (days[4], "OPEN", "A", "SELL", 5, 111),
    ]


def test_switch_ex_date_open_does_not_receive_prior_entitlement():

    first, second, future = [date(2024, 1, day) for day in (2, 3, 4)]
    series = SimpleNamespace(
        date_to_idx={first: 0, second: 1, future: 2},
        bars=[
            SimpleNamespace(open=100, close=101),
            SimpleNamespace(open=50, close=55),
            SimpleNamespace(open=1, close=1),
        ],
    )
    actions = {first: {"A": 9}, second: {"A": 2}, future: {"A": 30}}
    dividends = {(first, "A"): 15, (second, "A"): 2, (future, "A"): 100}
    state, mark = switch_mark(series, "A", [first, second], 2, actions, {}, dividends)
    assert state == "observed"
    assert mark == pytest.approx((1.10, 0.04))
    assert switch_mark(
        series, "A", [first, second], 2, actions, {first: {"A"}}, dividends
    ) == (
        "action_or_forced_exit",
        None,
    )
    assert switch_mark(series, "A", [first], 2, actions, {}, dividends) == (
        "censored",
        None,
    )
    series.date_to_idx.pop(second)
    assert switch_mark(series, "A", [first, second], 2, actions, {}, dividends) == (
        "missing_price",
        None,
    )


def test_switch_uses_only_both_filled_baskets_in_same_sleeve():

    review, opening = date(2024, 1, 2), date(2024, 1, 3)
    reviews = [
        {
            "review": review,
            "sleeve": "0",
            "held": {"OLD", "FORCED"},
            "requested": {"NEW": 4, "GAP": 1, "CASH": 1},
            "reserved": {"NEW": 4, "GAP": 1},
        }
    ]
    legs = [
        ("OLD", "SELL", 4, 60, "0", "basket_removal"),
        ("FORCED", "SELL", 6, 50, "0", "announced_exit"),
        ("NEW", "BUY", 2, 100, "0", "sleeve_entry"),
        ("OTHER", "SELL", 7, 50, "5", "basket_removal"),
    ]
    fills = [
        (opening, "OPEN", name, side, q, price, q * price * 0.00125, sleeve)
        for name, side, q, price, sleeve, _ in legs
    ]
    reasons = [
        (opening, name, side, q, price, reason)
        for name, side, q, price, _, reason in legs
    ]
    ranks = {review: {"OLD": 0.5, "NEW": 1, "FORCED": 0.8, "OTHER": 0.7}}
    census, baskets = switch_baskets(
        reviews, [review, opening], ranks, fills, reasons, lambda _: set(ranks[review])
    )
    assert census["fresh_buy_reserved_unfilled"] == 1
    assert census["fresh_buy_without_reservation"] == 1
    assert census["basket_removal_outside_review"] == 1
    assert census["announced_exit"] == 1
    assert census["unmatched_eligible_exit_inr"] == 40
    assert baskets == [
        (review, opening, "0", 200, [("NEW", 200, 0.25)], [("OLD", 240, 0.3)])
    ]


def test_switch_charges_opening_exit_and_entry_plus_common_terminal_cost():

    day = date(2024, 1, 2)
    series = SimpleNamespace(
        date_to_idx={day: 0}, bars=[SimpleNamespace(open=100, close=110)]
    )
    sides = ([("IN", 100, 0.125)], [("OUT", 200, 0.25)])
    observed = switch_horizon(
        [day], 1, sides, {"IN": series, "OUT": series}, {}, {}, {}, 0.00125
    )
    assert observed["gross_pp"] == pytest.approx(0)
    assert observed["net_pp"] == pytest.approx(
        110 * (1 - 0.00125) * ((1 - 0.00125) / (1 + 0.00125) - 1)
    )
    missing = switch_horizon(
        [day], 1, sides, {"IN": series, "OUT": series}, {}, {day: {"OUT"}}, {}, 0.00125
    )
    assert missing == {
        "incoming_missing": {},
        "incumbent_missing": {"action_or_forced_exit": 1},
    }


def test_market_residual_fits_only_the_complete_prior_return_window():

    market = [0.01, -0.02, 0.04, 0.02, -0.05, 0.0, 0.03, -0.01, 0.05]
    stock = [0.01 + 2 * value for value in market]
    stock[3] += 0.04
    stock[4] = None
    residual = list(market_residual_returns(stock, market, window=3))
    assert residual[:3] == [None, None, None]
    assert residual[3] == pytest.approx(0.04)
    assert residual[4:8] == [None, None, None, None]
    assert residual[8] == pytest.approx(0)
    assert (
        list(market_residual_returns(stock[:4], market[:4], window=3)) == residual[:4]
    )


def test_market_residual_factor_uses_the_same_skip_and_return_horizons():

    index = 491
    stock_returns = [(-1) ** day * 0.01 for day in range(index + 1)]
    residual = [0.001] * len(stock_returns)
    residual[index - 19] = 2.0
    factors = selection_factor_at(0.2, stock_returns, residual, index)
    assert factors == pytest.approx((20, ((1.001**220 + 1.001**100) / 2 - 1)))
    residual[index - 239] = None
    assert selection_factor_at(0.2, stock_returns, residual, index) is None


def test_volatility_cutoff_excludes_latest_twenty_returns():

    closes = [100.0]
    for index in range(100):
        closes.append(closes[-1] * (1 + (-1) ** index * 0.01))
    day = "review"
    series = SimpleNamespace(
        date_to_idx={day: 100}, bars=[SimpleNamespace(close=x) for x in closes]
    )
    assert cutoff_stock_volatility(series, day) == pytest.approx(0.01)
    series.bars[81].close *= 10
    assert cutoff_stock_volatility(series, day) == pytest.approx(0.01)
    series.bars[80].close *= 10
    assert cutoff_stock_volatility(series, day) > 0.01


def test_volatility_screen_keeps_missing_count_and_common_winning_hits():

    shared = [str(i) for i in range(9)]
    row = {
        "review": "2019-01-07",
        "raw": shared + ["OLD"],
        "volatility": shared + ["NEW"],
        "outcomes": {
            **dict.fromkeys(shared, ("observed", 1.01)),
            "OLD": ("observed", 0.99),
            "NEW": ("observed", 1.29),
        },
    }
    missing = {
        **row,
        "review": "2019-01-14",
        "outcomes": {**row["outcomes"], "NEW": ("right_censored", None)},
    }
    result = volatility_screen_statistics([row, missing], 25)
    assert result["changed_pairs_observed"] == 1
    assert result["changed_pairs_missing"] == 1
    assert result["changed_clamped_mean_lift_pp"] == 20
    assert result["complete_baskets"] == 1
    assert result["complete_basket_hit_rate_pct"] == [100, 90]
    assert result["all_pair_hit_rate_pct"] == pytest.approx([100, 1800 / 19])
    assert result["missing_pair_break_even_mean_lift_pp"] == pytest.approx(
        -result["changed_mean_lift_pp"]
    )


def test_signed_traded_balance_uses_raw_value_with_adjusted_sign_and_fixed_lag():

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(101)]
    idx = {day: i for i, day in enumerate(days)}
    adjusted = SimpleNamespace(
        date_to_idx=idx, bars=[SimpleNamespace(close=100) for _ in days]
    )
    raw = SimpleNamespace(
        date_to_idx=idx, bars=[SimpleNamespace(close=10, volume=1) for _ in days]
    )
    adjusted.bars[21].close = 101
    raw.bars[21].volume = 10
    result = signed_traded_value_balance(adjusted, raw, days, 100)
    assert result == pytest.approx((100 - 10) / (100 + 59 * 10))
    for i in (0, 81, 100):
        adjusted.bars[i].close = 50000
        raw.bars[i].close = 50000
        raw.bars[i].volume = 50000
    assert signed_traded_value_balance(adjusted, raw, days, 100) == result


def test_equal_weight_uses_first_available_monthly_close_and_all_eligible_names():
    days = [date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6), date(2025, 2, 3)]
    priced = w.prepare_symbol_series(
        [w.DailyBar(day, 12, 12, 12, 12, 100) for day in days[1:]]
    )
    suspended = w.prepare_symbol_series(
        [w.DailyBar(day, 10, 10, 10, 10, 0) for day in days]
    )
    membership = SimpleNamespace(
        snapshot_for=lambda day: SimpleNamespace(
            members={"A", "B", "C", "MISSING"} if day != days[-1] else {"B"}
        )
    )
    panel = ({"A": priced, "B": priced, "C": suspended}, (days,), {}, membership, days)
    orders, reviews = research.monthly_equal_weight_orders(panel, {}, {}, {})
    assert orders == {1: {"breadth": {"A": 0.5, "B": 0.5}}, 3: {"breadth": {"B": 1}}}
    assert reviews[days[1]]["missing_panel_identity"] == 1
    assert reviews[days[1]]["missing_traded_eq_close"] == 1
    assert reviews[days[1]]["roster_size"] == 4


@pytest.mark.parametrize("march_open", [200, 207])
def test_equal_weight_keeps_sale_cash_out_of_same_open_and_respects_limits(march_open):
    days = [
        date(2025, 1, 2),
        date(2025, 1, 3),
        date(2025, 2, 3),
        date(2025, 2, 4),
        date(2025, 3, 3),
        date(2025, 3, 4),
    ]
    a = w.prepare_symbol_series(
        [w.DailyBar(day, 1000, 1000, 1000, 1000, 100) for day in days]
    )
    b = w.prepare_symbol_series(
        [
            w.DailyBar(day, price, price, price, price, 100)
            for day, price in zip(days, [200] * 5 + [march_open], strict=True)
        ]
    )
    membership = SimpleNamespace(
        snapshot_for=lambda day: SimpleNamespace(
            members={"A"} if day.month == 1 else {"B"},
        )
    )
    panel = ({"A": a, "B": b}, (days,), {}, membership, days)
    orders, reviews = research.monthly_equal_weight_orders(panel, {}, {}, {})
    nav, fills, reviews = research.equal_weight_account(
        panel, orders, reviews, 25, 1100, {}, {}, {}, {}, {}, {}, {}
    )
    assert nav[:2] == [1100, 1100]
    assert [(d, s, side, q) for d, _, s, side, q, *_ in fills[:2]] == [
        (days[1], "A", "BUY", 1),
        (days[3], "A", "SELL", 1),
    ]
    assert reviews[1]["reserved"] == {}
    assert reviews[2]["reserved"] == {"B": 5}
    if march_open == 200:
        assert fills[2][:6] == (days[-1], "OPEN", "B", "BUY", 5, 200)
    else:
        assert len(fills) == 2


@pytest.mark.parametrize(
    ("original_open", "retry_open", "blocked", "expected"),
    [
        (100, 100, False, "filled"),
        (100, 104, False, "over_limit"),
        (100, 100, True, "identity_action_or_pending_veto"),
        (104, 100, False, "filled"),
    ],
)
def test_native_cash_shortfall_retries_partially_funded_order_once(
    original_open, retry_open, blocked, expected
):
    days = [date(2025, 1, 2) + timedelta(days=i) for i in range(24)]
    a = w.prepare_symbol_series(
        [w.DailyBar(day, 100, 100, 100, 100, 1000) for day in days]
    )
    b = w.prepare_symbol_series(
        [
            w.DailyBar(day, opening, max(100, opening), 100, 100, 1000)
            for day, opening in zip(
                days, [100] * 21 + [original_open, retry_open, 100], strict=True
            )
        ]
    )
    panel = (
        {"A": a, "B": b, "C": a},
        (days,),
        {"A": "a", "B": "b", "C": "c"},
        None,
        days,
    )
    weights = {0: {"breadth": {"A": 0.6}}, 20: {"breadth": {"B": 0.6, "C": 0.2}}}
    blocked_days = {days[22]: {"B"}} if blocked else {}
    fills = []
    ledger = {"reviews": [], "opportunities": [], "retry_blocks": blocked_days}
    generator = core.simulation_steps(
        panel,
        weights,
        "breadth",
        0,
        25,
        {},
        capital=1000,
        fills=fills,
        retry_followup="cash_shortfall",
        retry_blocks=blocked_days,
    )
    for i in range(len(days)):
        core.reserve_cash_shortfall_retries(
            [next(generator)],
            panel[0],
            panel,
            i,
            25 / 20000,
            ledger,
            {},
            {},
            {},
            {},
        )
    core.finish_simulation(generator)
    b_retry = next(row for row in ledger["opportunities"] if row["symbol"] == "B")
    c_retry = next(row for row in ledger["opportunities"] if row["symbol"] == "C")
    assert (
        b_retry["requested"],
        b_retry["original_reservation"],
        b_retry["shares"],
    ) == (5, 3, 2)
    assert b_retry["limit"] == 103
    assert b_retry["status"] == expected
    assert c_retry["original_reservation"] == 0
    expected_fills = [(days[21], 3)] if original_open <= 103 else []
    if expected == "filled":
        expected_fills.append((days[22], 2))
    assert [
        (day, qty)
        for day, _, name, side, qty, *_ in fills
        if name == "B" and side == "BUY"
    ] == expected_fills
    research.verify_cash_shortfall_retries(days, fills, ledger, 25)
    if expected == "filled":
        retry_fill = next(row for row in fills if row[0] == days[22] and row[2] == "B")
        with pytest.raises(ValueError, match="unique actual fill"):
            research.verify_cash_shortfall_retries(
                days, [*fills, retry_fill], ledger, 25
            )


def test_cash_shortfall_not_funded_without_completed_sales():
    day = date(2025, 1, 3)
    state = {
        "review": {
            "review": "2025-01-02",
            "shortfalls": {"A": (3, 0, 103)},
            "held": frozenset(),
            "sale_proceeds": 0,
            "sells": {},
            "weights": {"A": 1},
            "shortlist_rows": 1,
        },
        "book": {},
        "pending": ({}, {}),
        "cash": 5000,
        "equity": 5000,
        "gross_mark": 0,
        "sleeve": 0,
    }
    ledger = {"reviews": [], "opportunities": [], "retry_blocks": {}}
    core.reserve_cash_shortfall_retries(
        [state],
        {},
        ({}, (), {"A": "industry"}, None, [day]),
        0,
        25 / 20000,
        ledger,
        {},
        {},
        {},
        {},
    )
    assert state["pending"] == ({}, {})
    assert ledger["opportunities"][0]["status"] == "no_completed_sales"


def test_cash_shortfall_retry_blocks_verified_transfer_and_pending_units():
    days = [date(2025, 1, 3) + timedelta(days=i) for i in range(4)]
    assert research.cash_shortfall_retry_blocks(
        days,
        {days[0]: {"P": 2}},
        {days[1]: {"OLD": "NEW"}},
        {days[0]: {"B": (days[2], 1)}},
        {days[3]: {"U"}},
    ) == {
        days[0]: {"P", "B"},
        days[1]: {"OLD", "NEW", "B"},
        days[2]: set(),
        days[3]: {"U"},
    }


def test_new_issuer_binding_is_causal_across_tickers_and_share_classes():
    first = date(2025, 1, 2)
    later = date(2025, 5, 1)
    data = {
        "OLD": SimpleNamespace(bars=[SimpleNamespace(session=first)]),
        "RENAMED": SimpleNamespace(bars=[SimpleNamespace(session=later)]),
        "DVR": SimpleNamespace(bars=[SimpleNamespace(session=later)]),
    }
    lookup = research.dated_retry_issuer_lookup(
        data,
        {"INE123A01018": "OLD", "INE123A01026": "RENAMED", "IN9123A01018": "DVR"},
    )
    assert lookup(first, "OLD") == "123A"
    assert lookup(first, "RENAMED") is None
    assert lookup(first, "DVR") is None
    assert {lookup(later, name) for name in data} == {"123A"}
    assert lookup(later, "UNKNOWN") is None


@pytest.mark.parametrize("unknown_position", [False, True])
def test_new_issuer_retry_checks_all_sleeves_and_keeps_pending_sales_occupied(
    unknown_position,
):
    day = date(2025, 1, 3)
    series = SimpleNamespace(date_to_idx={day: 0}, bars=[SimpleNamespace(volume=1000)])
    candidates = dict.fromkeys(
        ["HELD_CLASS", "QUEUED_CLASS", "FIRST", "SECOND"], (2, 0, 100)
    )
    issuers = {
        "HELD_CLASS": "A",
        "HELD_OTHER": "A",
        "QUEUED_CLASS": "B",
        "QUEUED_OTHER": "B",
        "FIRST": "C",
        "SECOND": "C",
    }
    review = {
        "review": "2025-01-02",
        "shortfalls": candidates,
        "held": frozenset(),
        "sale_proceeds": 500,
        "sells": {},
        "weights": dict.fromkeys(candidates, 0.2),
        "shortlist_rows": len(candidates),
    }
    requesting = {
        "review": review,
        "sleeve": 0,
        "book": {},
        "pending": ({}, {}),
        "events": {},
        "cash": 1000,
        "equity": 1000,
        "gross_mark": 0,
        "missing": False,
    }
    other = [
        {"review": None, "book": {"HELD_OTHER": 3}, "pending": ({"HELD_OTHER": 3}, {})},
        {"review": None, "book": {}, "pending": ({}, {"QUEUED_OTHER": (2, 100)})},
        {
            "review": None,
            "book": {"UNKNOWN": 1} if unknown_position else {},
            "pending": ({}, {}),
        },
    ]
    audit = {
        "reviews": [],
        "opportunities": [],
        "retry_blocks": {},
        "issuer_at_close": lambda _day, name: issuers.get(name),
    }
    panel = (
        dict.fromkeys(candidates, series),
        (),
        dict.fromkeys(candidates, "a"),
        None,
        [day, date(2025, 1, 6)],
    )
    core.reserve_cash_shortfall_retries(
        [requesting, *other], panel[0], panel, 0, 0.00125, audit, {}, {}, {}, {}
    )
    groups = {row["symbol"]: row for row in audit["opportunities"]}
    if unknown_position:
        assert requesting["pending"][1] == {}
        assert {row["status"] for row in groups.values()} == {
            "issuer_identity_unavailable"
        }
    else:
        assert requesting["pending"][1] == {"FIRST": (2, 100)}
        assert groups["HELD_CLASS"]["issuer_occupancy"] == ["held", "pending_sale"]
        assert groups["QUEUED_CLASS"]["issuer_occupancy"] == ["pending_buy"]
        assert groups["SECOND"]["issuer_occupancy"] == ["supplemental_pending_buy"]
        assert research.verify_retry_issuer_absence(audit) == {
            "held": 1,
            "pending_sale": 1,
            "pending_buy": 1,
            "supplemental_pending_buy": 1,
        }
        groups["SECOND"]["reserved_inr"] = 200.25
        with pytest.raises(ValueError, match="existing or unknown issuer"):
            research.verify_retry_issuer_absence(audit)
