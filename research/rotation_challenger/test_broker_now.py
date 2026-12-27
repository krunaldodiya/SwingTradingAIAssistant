from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import broker_now as now
import pytest
from test_broker_daily import scheduled  # noqa: F401
from test_practical_gates import (  # noqa: F401
    default_ranked_weekend,
    forward_handoff,
    native_daily_paper,
)

_read_actions = now.engine.paper_action_observations


@pytest.fixture
def request_case(scheduled, monkeypatch):  # noqa: F811
    monkeypatch.setattr(now.engine, "paper_action_observations", _read_actions)
    monkeypatch.setattr(now, "datetime", scheduled.case.clock)
    monkeypatch.setattr(now, "observations", lambda checks: {})
    return scheduled


def test_current_request_changes_with_clock(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(days=2)
    saturday = now.review(fx.root)
    assert saturday["ranking_close"] == str(fx.friday)
    assert saturday["market_state"] == "CALENDAR_UNKNOWN"
    assert saturday["unverified_dates"] == [str(fx.friday + timedelta(days=1))]
    assert saturday["modeled_purchases"] is None
    assert [r["symbol"] for r in saturday["candidates"]] == ["A", "B"]
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    assert now.review(fx.root, fx.source)["modeled_purchases"]
    fx.case.clock.current = fx.monday_open
    fx.limitations = ("GTT_STATUS_UNAVAILABLE",)
    current = now.review(fx.root, fx.source)
    assert current["market_state"] == "OPEN"
    assert "GTT_STATUS_UNAVAILABLE" in current["sizing_blockers"]
    assert current["modeled_purchases"] is None and current["orders"] == []
    assert len(fx.logins) == 3
    fx.case.clock.current += timedelta(hours=7)
    with pytest.raises((ValueError, FileNotFoundError)):
        now.review(fx.root)
    assert len(fx.logins) == 3


def test_changed_account_rejected(request_case, monkeypatch):
    fx = request_case
    fx.case.clock.current = fx.monday_open
    check = now.context.confirm_snapshot

    def changed(*args):
        fx.ceiling += 1
        check(*args)

    monkeypatch.setattr(now.context, "confirm_snapshot", changed)
    with pytest.raises(ValueError, match="cash changed"):
        now.review(fx.root)


def test_newer_unverified_scan_rejected(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(days=2)
    path = fx.evening.parent / f"scan-{fx.friday + timedelta(days=1)}.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="newer ranking"):
        now.review(fx.root)
    assert not fx.logins


def test_retired_legacy_evening_placeholder_is_ignored(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(days=2)
    legacy = (
        fx.evening.parent / f"rank-first-evening-{fx.friday + timedelta(days=1)}.json"
    )
    legacy.write_text('{"status":"BLOCKED","confirmed_paper_limits":[]}')
    result = now.review(fx.root)
    assert result["ranking_close"] == str(fx.friday)
    assert result["market_state"] == "CALENDAR_UNKNOWN"
    assert result["unverified_dates"] == [str(fx.friday + timedelta(days=1))]


def test_current_mark_binds_session_and_security(request_case):

    opening = request_case.monday_open
    end = opening + timedelta(minutes=20)
    check = {"symbol": "A", "isin": "INE001A01010"}
    quote = SimpleNamespace(
        instrument_key="NSE_EQ|" + check["isin"],
        symbol="A",
        quote_timestamp=end,
        retrieved_at=end,
        last_price=100,
        last_trade_time_millis=int(end.timestamp() * 1000),
        lower_circuit_limit=80,
        upper_circuit_limit=120,
    )
    assert now.mark(quote, check, opening, end, end)["price_inr"] == "100"
    assert now.mark(quote, check, opening, end, end + timedelta(minutes=16)) is None
    assert now.mark(quote, dict(check, symbol="B"), opening, end, end) is None
    quote.last_trade_time_millis -= 86400000
    assert now.mark(quote, check, opening, end, end) is None


def test_replaced_ranking_during_final_account_read(request_case, monkeypatch):
    fx = request_case
    fx.case.clock.current = fx.monday_open
    check = now.context.confirm_snapshot

    def replaced(*args):
        check(*args)
        fx.evening.write_text("{}")

    monkeypatch.setattr(now.context, "confirm_snapshot", replaced)
    with pytest.raises(ValueError, match="projection"):
        now.review(fx.root)
    assert len(fx.logins) == 1


@pytest.mark.parametrize("days", [0, 2])
def test_reconcile_current_account_even_with_other_blockers(request_case, days):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(days=days)
    fx.limitations = ("PAYOUT_USAGE_UNVERIFIED",)
    initial = now.review(fx.root)
    assert "ALLOCATION_LEDGER_MISSING" in initial["sizing_blockers"]
    assert initial["allocation_reconciliation"]["cash_ceiling_matches"] is None
    checked = now.review(fx.root, fx.source)
    assert checked["allocation_reconciliation"] == {
        "cash_ceiling_matches": True,
        "holdings_match": True,
        "differences": {},
    }
    assert "PAYOUT_USAGE_UNVERIFIED" in checked["sizing_blockers"]
    assert checked["modeled_purchases"] is None
    fx.source["cash_paise"]["5"] += 1
    fx.holdings.append(
        SimpleNamespace(
            symbol="A-EQ",
            isin=fx.members["A"],
            quantity=5,
            t1_quantity=1,
            last_price=100,
            current=500,
            pnl_pct=None,
        )
    )
    changed = now.review(fx.root, fx.source)
    assert {
        "CASH_CEILING_UNRECONCILED",
        "HOLDINGS_UNRECONCILED",
        "PAYOUT_USAGE_UNVERIFIED",
        "unsettled",
    } <= set(changed["sizing_blockers"])
    assert (
        changed["existing_positions"][0]["retained_action_check"]
        == changed["candidates"][0]["retained_action_check"]
    )
    assert changed["existing_positions"][0]["allocation_issues"] == [
        "ABSENT_FROM_LEDGER",
        "UNSETTLED",
    ]
    assert changed["orders"] == [] and changed["modeled_purchases"] is None


@pytest.mark.parametrize("key", ["account_id", "session"])
def test_wrong_account_or_close_before_login(request_case, key):
    fx = request_case
    fx.case.clock.current = fx.monday_open
    with pytest.raises(ValueError, match="unverified session"):
        now.review(fx.root, {**fx.source, key: "wrong"})
    assert not fx.logins


@pytest.mark.parametrize("minutes", [-5, 0])
def test_unsettled_only_is_named_and_not_counted_as_settled(request_case, minutes):
    fx = request_case
    fx.case.clock.current = fx.monday_open + timedelta(minutes=minutes)
    fx.holdings.append(
        SimpleNamespace(
            symbol="A-EQ",
            isin=fx.members["A"],
            quantity=0,
            t1_quantity=5,
            last_price=100,
            current=0,
            pnl_pct=None,
        )
    )
    result = now.review(fx.root, fx.source)
    assert result["allocation_reconciliation"] == {
        "cash_ceiling_matches": True,
        "holdings_match": False,
        "differences": {"A": ["UNSETTLED"]},
    }
    assert "HOLDINGS_UNRECONCILED" in result["sizing_blockers"]
    assert result["existing_positions"] == []
    assert [row["symbol"] for row in result["unsettled_only"]] == ["A"]
    assert result["modeled_purchases"] is None and result["orders"] == []


@pytest.fixture
def market(request_case, monkeypatch):
    fx = request_case
    fx.case.clock.current = fx.monday_open + timedelta(minutes=10)
    fx.ask = 100
    fx.quoted = {"A", "B"}

    def observations(checks):
        stamp = fx.case.clock.current
        return {
            r["symbol"]: SimpleNamespace(
                symbol=r["symbol"],
                instrument_key="NSE_EQ|" + r["isin"],
                quote_timestamp=stamp,
                retrieved_at=stamp,
                last_price=100,
                last_trade_time_millis=int(stamp.timestamp() * 1000),
                lower_circuit_limit=80,
                upper_circuit_limit=120,
                best_bid=99,
                best_ask=fx.ask,
            )
            for r in checks
            if r["symbol"] in fx.quoted
        }

    monkeypatch.setattr(now, "observations", observations)
    fx.check = lambda: now.review(fx.root, fx.source)["current_research_scenario"]
    return fx


def test_session_prices_respect_daily_limit_and_turnover(market):
    scenario = market.check()
    assert scenario["reasons"] == []
    assert {r["symbol"]: r["scenario_change"] for r in scenario["changes"]} == {
        "A": 5,
        "B": 5,
    }
    assert all(r["observed_fill"] is None for r in scenario["changes"])
    market.ask = 102
    assert all(r["scenario_change"] == 4 for r in market.check()["changes"])
    market.ask = 104
    assert market.check()["reasons"] == ["ABOVE_ORIGINAL_PRICE_LIMIT"]
    market.ask = 98
    assert market.check()["reasons"] == ["INCOHERENT_BID_ASK"]


def test_no_scenario_from_unfunded_or_missing_inputs(market):
    market.ceiling += 1
    assert "CASH_CEILING_UNRECONCILED" in market.check()["reasons"]
    market.ceiling -= 1
    market.quoted.remove("A")
    assert market.check()["reasons"] == ["MISSING_VERIFIED_CHANGE_QUOTE"]
    market.morning.unlink()
    assert market.check()["reasons"] == ["NO_CURRENT_SESSION_PAIR"]


def test_late_action_or_incomplete_coverage_blocks(market, monkeypatch):
    action = now.engine.paper_daily_action_states

    def notice(root, ids, target, cutoff):
        states = action(root, ids, target, cutoff)
        if cutoff >= market.monday_open:
            states["A"] = "KNOWN_ACTION_ON_NEXT_SESSION"
        return states

    monkeypatch.setattr(now.engine, "paper_daily_action_states", notice)
    assert market.check()["reasons"] == ["CURRENT_ACTION_UNVERIFIED"]


def test_price_expires_while_calculating(market, monkeypatch):
    calculate = now.scenario.calculate

    def delayed(*args):
        result = calculate(*args)
        market.case.clock.current += timedelta(minutes=16)
        return result

    monkeypatch.setattr(now.scenario, "calculate", delayed)
    with pytest.raises(ValueError, match="quote expired"):
        market.check()


def test_morning_removed_after_quotes(market, monkeypatch):
    observations = now.observations

    def changed(checks):
        market.morning.unlink()
        return observations(checks)

    monkeypatch.setattr(now, "observations", changed)
    with pytest.raises(ValueError, match="changed morning"):
        market.check()


@pytest.mark.parametrize("change", ["funds", "morning", "notice"])
def test_changes_during_calculation_with_fresh_quote(market, monkeypatch, change):
    calculate = now.scenario.calculate
    original = now.engine.paper_daily_action_states

    def replaced(*args):
        states = original(*args)
        if args[-1] >= market.monday_open:
            states["A"] = "KNOWN_ACTION_ON_NEXT_SESSION"
        return states

    def late(*args):
        result = calculate(*args)
        assert result["changes"]
        if change == "funds":
            market.ceiling -= 1
        elif change == "morning":
            market.morning.unlink()
        else:
            monkeypatch.setattr(now.engine, "paper_daily_action_states", replaced)
        return result

    monkeypatch.setattr(now.scenario, "calculate", late)
    with pytest.raises(ValueError, match="cash changed|changed morning"):
        market.check()


def _seed_holding(fx):
    isin = fx.members["A"]
    fx.holdings.append(
        SimpleNamespace(
            symbol="A-EQ",
            isin=isin,
            quantity=1000,
            t1_quantity=0,
            last_price=100,
            current=100000,
            pnl_pct=None,
        )
    )
    del fx.source["open_lots"]
    fx.source.update(
        initial_cash_paise=fx.source["cash_paise"].copy(),
        executions=[],
        opening_statement={
            "session": str(fx.friday),
            "account_id": "test",
            "pending": [],
            "settled_cash_paise": 10000000,
            "positions": [{"symbol": "A", "isin": isin, "settled_shares": 1000}],
            "assignments": [
                {"lot_id": "seed", "isin": isin, "allocation": "0", "shares": 1000}
            ],
        },
    )


def test_partial_sale_uses_bid_and_keeps_unfilled_inventory(market):
    fx = market
    _seed_holding(fx)
    fx.ask = 102
    rows = {r["symbol"]: r for r in fx.check()["changes"]}
    assert rows["A"]["assumed_price_inr"] == "99"
    assert rows["A"]["scenario_change"] == -5
    assert rows["A"]["shares_if_filled"] == 995
    assert rows["B"]["scenario_change"] == 4


def test_unpaired_display_expires_during_account_confirmation(market, monkeypatch):
    market.morning.unlink()
    confirm = now.context.confirm_snapshot

    def delayed(*args):
        confirm(*args)
        market.case.clock.current += timedelta(minutes=16)

    monkeypatch.setattr(now.context, "confirm_snapshot", delayed)
    result = now.review(market.root, market.source)
    assert result["verified_quote_count"] == 0
    assert all(r["quote_observation"] is None for r in result["candidates"])
    assert result["current_research_scenario"]["changes"] is None


def test_missing_plan_still_reports_dated_action_evidence(request_case, monkeypatch):
    fx = request_case
    fx.case.clock.current = fx.monday_open
    fx.morning.unlink()
    seen = []

    def notices(root, start, end, cutoff):
        seen.append((start, end, cutoff))
        return [("receipt", [(start, "OLD", fx.members["A"])])]

    monkeypatch.setattr(now.engine, "paper_followup_action_notices", notices)
    response = now.review(fx.root)
    a, b = [row["retained_action_check"] for row in response["candidates"]]
    assert (fx.monday, fx.monday, fx.case.clock.current) in seen
    assert a["nse_notice_observed"] and not b["nse_notice_observed"]
    assert a["effective_date"] == str(fx.monday)
    assert b["retained_upstox_state"] == "NO_VERIFIED_SNAPSHOT"
    assert not b["coverage_proven"]
    assert response["current_research_scenario"]["changes"] is None


def test_retained_actions_include_off_list_and_respect_cutoff(
    request_case, monkeypatch
):
    fx = request_case
    cutoff = fx.monday_open
    earlier = cutoff - timedelta(days=2)
    ids = {"A": "INE002A01018", "HELD": "INE001A01010"}
    members = {code: (s, "industry") for s, code in ids.items()}
    held = {"HELD": SimpleNamespace(isin=ids["HELD"])}
    checks = [{"symbol": "A", "isin": ids["A"]}]

    def snapshots(root, isin, stamp):
        assert stamp == cutoff
        events = [SimpleNamespace(effective_date=fx.monday, announced_at=earlier)]
        return [
            (earlier, "old", events if isin == ids["HELD"] else []),
            (stamp, "new", []),
        ]

    monkeypatch.setattr(now.engine, "paper_action_snapshots_at", snapshots)
    result = now.retained_actions(fx.root, checks, members, held, cutoff)
    assert result["HELD"]["retained_upstox_state"] == "EVENT_OBSERVED"
    assert result["A"]["retained_upstox_state"] == "NO_MATCH_IN_RETAINED_SNAPSHOTS"
    assert result["A"]["retained_upstox_at"] == cutoff.isoformat()
    assert not any(row["coverage_proven"] for row in result.values())
    held["HELD"].isin = ids["A"]
    changed = now.retained_actions(fx.root, checks, members, held, cutoff)
    assert changed["HELD"]["retained_upstox_state"] == "IDENTITY_UNVERIFIED"


def test_secondary_holding_keeps_nse_warning_without_upstox(request_case, monkeypatch):
    fx = request_case
    code = "IN9001A01020"
    monkeypatch.setattr(
        now.engine,
        "paper_followup_action_notices",
        lambda *_: [("notice", [(fx.monday, "OLD", code)])],
    )
    rows = now.retained_actions(
        fx.root,
        [],
        {code: ("HELD", "industry")},
        {"HELD": SimpleNamespace(isin=code)},
        fx.monday_open,
    )
    assert rows["HELD"]["retained_upstox_state"] == "UNSUPPORTED_IDENTIFIER"
    assert rows["HELD"]["nse_notice_observed"]
    assert not rows["HELD"]["coverage_proven"]


@pytest.mark.parametrize("minutes", [-5, 0])
def test_off_list_unsettled_only_is_separate(request_case, minutes):
    fx = request_case
    fx.case.clock.current = fx.monday_open + timedelta(minutes=minutes)
    fx.holdings.append(
        SimpleNamespace(
            symbol="OTHER-EQ",
            isin="IN9001A01020",
            quantity=0,
            t1_quantity=2,
            last_price=100,
            current=0,
            pnl_pct=None,
        )
    )
    result = now.review(fx.root)
    assert result["existing_positions"] == []
    assert [row["symbol"] for row in result["unsettled_only"]] == ["OTHER"]
    assert [row["symbol"] for row in result["candidates"]] == ["A", "B"]
    if minutes == 0:
        check = result["unsettled_only"][0]["retained_action_check"]
        assert check["retained_upstox_state"] == "IDENTITY_UNVERIFIED"
    assert result["modeled_purchases"] is None


def movement(fx, **changes):
    return {
        "account_id": fx.source["account_id"],
        "reference": "deposit-1",
        "settled_at": (fx.monday_open - timedelta(days=1)).isoformat(),
        "kind": "SETTLED_DEPOSIT",
        "amount_paise": 10000000,
        "allocations_paise": dict.fromkeys(fx.source["cash_paise"], 2500000),
        "balance_after_paise": 20000000,
        **changes,
    }


def test_post_close_movements_resize_from_unmodified_books(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    initial = fx.source["cash_paise"].copy()

    def sizes():
        result = now.review(fx.root, fx.source)
        assert result["quantity_assessment_complete"] and result["orders"] == []
        return [item["requested_shares"] for item in result["modeled_purchases"]]

    base = sizes()
    fx.ceiling += 100000
    assert now.review(fx.root, fx.source)["modeled_purchases"] is None
    fx.source["settled_cash_changes"] = [movement(fx)]
    larger = sizes()
    assert larger == sizes()
    fx.source["settled_cash_changes"].append(
        movement(
            fx,
            kind="SETTLED_WITHDRAWAL",
            reference="out-2",
            settled_at=(fx.monday_open - timedelta(hours=1)).isoformat(),
            amount_paise=15000000,
            allocations_paise=dict.fromkeys(initial, 3750000),
            balance_after_paise=5000000,
        )
    )
    fx.ceiling -= 150000
    smaller = sizes()
    assert all(a < b < c for a, b, c in zip(smaller, base, larger, strict=True))
    assert fx.source["cash_paise"] == initial
    fx.ceiling += Decimal("0.01")
    mismatch = now.review(fx.root, fx.source)
    assert "CASH_CEILING_UNRECONCILED" in mismatch["sizing_blockers"]
    assert mismatch["modeled_purchases"] is None
    assert mismatch["post_close_cash"] == {
        "source": "EXTERNALLY_SUPPLIED",
        "change_count": 2,
        "latest_settlement": (fx.monday_open - timedelta(hours=1))
        .astimezone(now.IST)
        .isoformat(),
    }


@pytest.mark.parametrize(
    "change",
    [
        {"account_id": "other"},
        {"reference": ""},
        {"amount_paise": True},
        {"amount_paise": 9999999},
        {"kind": "PENDING_DEPOSIT"},
        {"balance_after_paise": 20000001},
        {"settled_at": "2026-01-01T00:00:00"},
        {"allocations_paise": {"0": 10000000}},
        {"unexpected": True},
    ],
)
def test_invalid_settlement_stops_before_login(request_case, change):
    fx = request_case
    fx.case.clock.current = fx.monday_open
    fx.source["settled_cash_changes"] = [movement(fx, **change)]
    with pytest.raises(ValueError):
        now.review(fx.root, fx.source)
    assert not fx.logins


def test_open_session_requires_fresh_settled_total_and_keeps_broker_veto(market):
    fx = market
    fx.source["settled_cash_changes"] = [movement(fx)]
    assert "CASH_CEILING_UNRECONCILED" in fx.check()["reasons"]
    fx.ceiling += 100000
    assert fx.check()["changes"]
    fx.limitations = ("PAYOUT_USAGE_UNVERIFIED",)
    assert "PAYOUT_USAGE_UNVERIFIED" in fx.check()["reasons"]
    assert fx.check()["changes"] is None


def test_prior_duplicate_future_and_overdrawn_cash_entries_rejected(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open
    first = movement(fx)
    for entries in [
        [],
        [movement(fx, settled_at=(fx.monday_open - timedelta(days=3)).isoformat())],
        [movement(fx, settled_at=(fx.monday_open + timedelta(seconds=1)).isoformat())],
        [
            first,
            movement(
                fx, settled_at=fx.monday_open.isoformat(), balance_after_paise=30000000
            ),
        ],
        [first, movement(fx, reference="duplicate-time", balance_after_paise=30000000)],
        [
            movement(
                fx,
                kind="SETTLED_WITHDRAWAL",
                amount_paise=2500001,
                allocations_paise={"0": 2500001, "5": 0, "10": 0, "15": 0},
                balance_after_paise=7499999,
            )
        ],
    ]:
        fx.source["settled_cash_changes"] = entries
        with pytest.raises(ValueError):
            now.review(fx.root, fx.source)
    assert not fx.logins


def test_change_in_another_allocation_cannot_resize_current_plan(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    before = now.review(fx.root, fx.source)
    assert before["modeled_purchases"] and before["post_close_cash"] is None
    fx.source["settled_cash_changes"] = [
        movement(fx, allocations_paise={"0": 0, "5": 10000000, "10": 0, "15": 0})
    ]
    fx.ceiling += 100000
    after = now.review(fx.root, fx.source)
    assert after["modeled_purchases"] == before["modeled_purchases"]
    assert after["post_close_cash"]["change_count"] == 1


def test_weekend_cash_change_never_becomes_a_buy(request_case):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(days=2)
    fx.source["settled_cash_changes"] = [
        movement(fx, settled_at=fx.case.clock.current.isoformat())
    ]
    fx.ceiling += 100000
    after = now.review(fx.root, fx.source)
    assert after["allocation_reconciliation"]["cash_ceiling_matches"]
    assert after["post_close_cash"]["change_count"] == 1
    assert after["modeled_purchases"] is None
    assert after["current_research_scenario"]["changes"] is None
    assert after["orders"] == []


@pytest.fixture
def closed_review(request_case, monkeypatch):
    fx = request_case
    fx.morning.unlink()
    fx.case.clock.current = fx.monday_open - timedelta(days=2)
    calendar = now.engine.paper_followup_calendar

    def confirmed(root, rows, day, stamp):
        if day == fx.friday + timedelta(days=1):
            return {"state": "CLOSED"}
        return calendar(root, rows, day, stamp)

    monkeypatch.setattr(now.engine, "paper_followup_calendar", confirmed)
    monkeypatch.setattr(now, "observations", lambda *_: pytest.fail("closed quote"))
    fx.check = lambda: now.review(fx.root, fx.source)["current_research_scenario"]
    return fx


def test_same_close_and_closed_weekend_without_future_plan(closed_review):
    fx = closed_review
    original = fx.evening.read_bytes()
    weekend = fx.check()
    assert weekend["reasons"] == []
    assert [(r["symbol"], r["scenario_change"]) for r in weekend["changes"]] == [
        ("A", 5),
        ("B", 5),
    ]
    fx.case.clock.current = fx.monday_open - timedelta(days=3) + timedelta(hours=10)
    same = now.review(fx.root, fx.source)
    assert same["market_state"] == "AFTER_CLOSE"
    assert same["current_research_scenario"] == weekend
    assert same["orders"] == [] and same["modeled_purchases"] is None
    assert fx.evening.read_bytes() == original and not fx.morning.exists()


def test_close_account_and_coverage_gates(closed_review):
    fx = closed_review
    fx.clear = False
    assert fx.check()["unverified_actions"] == ["A", "B"]
    assert fx.check()["changes"] is None
    fx.clear = True
    fx.limitations = ("GTT_STATUS_UNAVAILABLE",)
    assert fx.check()["changes"] is None
    fx.limitations = ()
    fx.ceiling -= Decimal("0.01")
    assert fx.check()["changes"] is None
    assert now.review(fx.root)["current_research_scenario"]["changes"] is None


def test_changed_action_after_close_calculation(closed_review, monkeypatch):
    fx = closed_review
    previous = now.closing.calculate

    def late(*args):
        answer = previous(*args)
        assert answer["changes"]
        fx.clear = False
        return answer

    monkeypatch.setattr(now.closing, "calculate", late)
    with pytest.raises(ValueError, match="changed closing action"):
        fx.check()


def test_closed_inventory_partial_and_bad_price(closed_review):
    fx = closed_review
    _seed_holding(fx)
    answer = fx.check()
    assert not answer["reasons"]
    row = answer["changes"][0]
    assert row["requested_action"] == "TRIM"
    assert row["scenario_change"] == -5 and row["shares_if_filled"] == 995
    fx.holdings[0].last_price = 90
    assert "CHECK_IDENTITY_OR_PRICE" in fx.check()["reasons"]


def test_special_session_must_have_own_scan(closed_review, monkeypatch):
    fx = closed_review
    stamp = fx.case.clock.current
    monkeypatch.setattr(
        now.engine,
        "paper_followup_calendar",
        lambda *_: {"state": "TRADING", "close": stamp},
    )
    assert now.latest(fx.root, stamp) == (
        fx.friday + timedelta(days=1),
        "AFTER_CLOSE",
        (),
    )
    with pytest.raises((ValueError, FileNotFoundError)):
        fx.check()
    assert not fx.logins


def test_closed_refresh_resizes_after_settlement(closed_review):
    fx = closed_review
    before = fx.check()["changes"]
    fx.source["settled_cash_changes"] = [
        movement(fx, settled_at=fx.case.clock.current.isoformat())
    ]
    assert fx.check()["changes"] is None
    fx.ceiling *= 2
    after = fx.check()["changes"]
    assert after[0]["requested_change"] > before[0]["requested_change"]
    assert after[0]["scenario_change"] == before[0]["scenario_change"] == 5


def test_weekend_preserves_prior_event_with_cash_mismatch(closed_review, monkeypatch):
    fx = closed_review
    fx.ceiling -= Decimal("0.01")

    def coverage(root, ids, day, cutoff):
        states = dict.fromkeys(ids, now.closing.review.CLEAR)
        if day == fx.friday:
            states["A"] = "KNOWN_ACTION_ON_NEXT_SESSION"
            states["B"] = "ACTION_COVERAGE_UNVERIFIED"
        return states

    monkeypatch.setattr(now.engine, "paper_daily_action_states", coverage)
    result = fx.check()
    assert result["changes"] is None
    assert "CASH_CEILING_UNRECONCILED" in result["reasons"]
    assert result["action_warnings"] == [
        {"symbol": "A", "effective_date": str(fx.friday), "status": "KNOWN_EVENT"},
        {
            "symbol": "B",
            "effective_date": str(fx.friday),
            "status": "COVERAGE_UNVERIFIED",
        },
    ]
