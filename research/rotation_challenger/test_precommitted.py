import pytest
from precommitted import execute, plan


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


def test_selector_uses_prior_year_only(tmp_path):
    import csv

    from precommitted import select_by_year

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
    from datetime import date

    from regime_metrics import summarize

    days = [date(2020, 1, n) for n in (1, 2, 3, 4)]
    cross = (days, {days[0]: 3, days[1]: 0, days[2]: -3}, {}, {}, {})
    result = summarize(days[1:], [100, 101, 102, 103], cross)
    assert result["rally"]["sessions"] == 1
    assert result["sideways"]["sessions"] == 1
    assert result["bear"]["sessions"] == 1


def test_precommitted_selector_ignores_future_curve():
    from datetime import date, timedelta

    from precommitted import select_from_curves

    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(366)]
    fast = [100 + i * 0.1 for i in range(367)]
    breadth = [100 + i * 0.05 for i in range(367)]
    assert select_from_curves(days, {"fast": fast, "breadth": breadth})[2021] == "fast"
    fast[-1] = 1
    assert (
        select_from_curves(days, {"fast": fast, "breadth": breadth})[2021] == "breadth"
    )


def test_split_books_units_and_cancels_old_orders_with_raw_prices():
    from datetime import date, timedelta
    from types import SimpleNamespace

    from portfolio_research import causal_feature_panel, terminal_unit_fills
    from portfolio_utilization import reconstruct
    from precommitted import simulate
    from round_trips import aggregate
    from study import w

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
    )
    assert [(f[0], f[3], f[4], f[5]) for f in fills] == [
        (days[1], "BUY", 250, 100),
        (days[3], "SELL", 500, 50),
    ]
    assert curve == [250_000] * 6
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
    import hashlib
    import json
    from datetime import date

    from legacy_asof_provider import LegacyAsOfProvider, nse
    from portfolio_research import match_retained_actions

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
    from datetime import date, timedelta
    from types import SimpleNamespace

    from portfolio_research import causal_feature_panel
    from precommitted_controls import replay
    from study import w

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
    from datetime import date
    from decimal import Decimal
    from types import SimpleNamespace

    from portfolio_research import indicated_dividends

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
    from datetime import date, timedelta
    from types import SimpleNamespace

    from precommitted import simulate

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
    from rotation import choose

    ranked = ["A", "B", "C", "D"]
    sectors = {"A": "one", "B": "one", "C": "two", "D": "three"}
    assert choose(ranked, sectors) == ranked
    assert choose(ranked, sectors, sector_cap=1) == ["A", "C", "D"]


def test_persistence_gate_rejects_a_recent_fade_even_with_positive_slow_momentum():
    from datetime import date, timedelta
    from types import SimpleNamespace

    from rotation import targets
    from study import w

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
    from datetime import date, timedelta
    from types import SimpleNamespace

    from portfolio_research import marked_loss_attribution, worst_drawdown_indexes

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
    from datetime import date, timedelta
    from types import SimpleNamespace

    import portfolio_research as research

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
    from datetime import date, timedelta
    from types import SimpleNamespace

    import portfolio_research as research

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
    from datetime import date, timedelta
    from types import SimpleNamespace

    from portfolio_research import cupid_membership_sensitivity
    from study import w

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
