from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as Row

import broker_daily as daily
import pytest
from test_broker_participation import retained_bars
from test_delivery_watchlist_audit import write
from test_practical_gates import (  # noqa: F401
    default_ranked_weekend,
    forward_handoff,
    native_daily_paper,
)


@pytest.fixture
def scheduled(default_ranked_weekend, monkeypatch):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    c, r = daily.context, daily.engine
    monkeypatch.setattr(c, "datetime", fx.case.clock)
    monkeypatch.setattr(daily, "datetime", fx.case.clock)
    fx.root = root
    fx.clear = True

    def states(root, ids, following, cutoff):
        return dict.fromkeys(
            ids,
            c.broker_review.CLEAR
            if fx.clear or cutoff.astimezone(daily.handoff.IST).date() == fx.friday
            else "ACTION_COVERAGE_UNVERIFIED",
        )

    monkeypatch.setattr(r, "paper_daily_action_states", states)
    evening = r.paper_daily_ranked_evening(root, fx.friday)
    fx.evening = root / "daily-scan" / f"rank-first-evening-{fx.friday}.json"
    write(fx.evening, evening, fx.case.clock.current)
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    fx.morning = fx.evening.parent / f"rank-first-morning-{fx.monday}.json"
    fx.refresh = lambda: write(
        fx.morning,
        r.paper_daily_morning(root, fx.monday, ranked_source=True),
        fx.case.clock.current,
    )
    fx.refresh()
    account = Row(account_id="test", identity_fingerprint="test-fingerprint")
    fx.limitations = ()
    fx.logins = []
    fx.ceiling = Decimal(100000)
    fx.holdings = []
    fx.members = fx.case.identities

    class Client:
        def funds_evidence(self):
            return Row(ceiling=fx.ceiling, limitations=fx.limitations)

        def holdings(self):
            return Row(rows=fx.holdings, limitations=())

        def empty(self):
            return Row(rows=[], limitations=())

        positions = orders = trades = checked_gtt_rules = empty

    monkeypatch.setattr(c, "AngelOneClient", Client)
    monkeypatch.setattr(c, "list_accounts", lambda *_: [account])

    def login(*args):
        fx.logins.append(True)
        return account, Client()

    monkeypatch.setattr(c, "_open_client", login)
    monkeypatch.setattr(c.broker_identity, "retained", lambda *_: ({}, None))
    members = {isin: (s, "Industry") for s, isin in fx.case.identities.items()}
    monkeypatch.setattr(
        r, "paper_member_evidence", lambda *_: (members, "d" * 64, None)
    )
    raw = {
        s: Row(bars=[Row(close=100.0, session=fx.friday)]) for s in fx.case.identities
    }

    def retained(store, day, historical, replay_calendar=None):
        assert replay_calendar is None
        assert store == root and day == fx.friday and historical is True
        return retained_bars(fx.friday, members, raw)

    monkeypatch.setattr(r, "_load_watch_inputs", retained)
    monkeypatch.setattr(
        c.shadow,
        "_rebuild",
        lambda *_: ({"pool_sealed": True, "regime": ("rally", 2, 2, 4)}, members, raw),
    )
    fx.source = {
        "account_id": "test",
        "session": str(fx.friday),
        "phase_zero": str(fx.friday),
        "pending": [],
        "open_lots": [],
        "cash_paise": dict.fromkeys(["0", "5", "10", "15"], 2500000),
    }
    return fx


def test_pair_to_account(scheduled):
    fx = scheduled
    original = fx.evening.read_bytes(), fx.morning.read_bytes()
    for source in (None, fx.source):
        report = daily.review(fx.root, source)
        assert report["orders"] == []
        assert [r["symbol"] for r in report["candidates"]] == ["A", "B"]
        if source is None:
            assert report["modeled_purchases"] is None
            assert "ALLOCATION_LEDGER_MISSING" in report["sizing_blockers"]
            assert all(r["modeled_delta"] is None for r in report["candidates"])
            assert all(
                r["participation_scenario"] is None for r in report["candidates"]
            )
        else:
            for row in report["candidates"]:
                assert row["modeled_delta"] > 4
                assert row["participation_scenario"]["scenario_delta"] == 4
                assert row["participation_scenario"]["observed_fill"] is None
    assert original == (fx.evening.read_bytes(), fx.morning.read_bytes())


@pytest.mark.parametrize(
    "reason", ["PAYOUT_USAGE_UNVERIFIED", "GTT_STATUS_UNAVAILABLE"]
)
def test_private_flags_block_quantities(scheduled, reason):
    fx = scheduled
    fx.limitations = (reason,)
    report = daily.review(fx.root, fx.source)
    assert report["modeled_purchases"] is None
    assert reason in report["sizing_blockers"]
    assert not report["quantity_assessment_complete"]
    assert all(r["modeled_delta"] is None for r in report["candidates"])


def test_changed_clearance_and_unresolved_coverage(scheduled):
    fx = scheduled
    fx.clear = False
    with pytest.raises(ValueError):
        daily.review(fx.root, fx.source)
    assert not fx.logins
    fx.refresh()
    report = daily.review(fx.root, fx.source)
    assert report["modeled_purchases"] is None
    assert not report["quantity_assessment_complete"]
    assert all(
        r["modeled_delta"] is None and r["assessment"] == "BLOCKED"
        for r in report["candidates"]
    )


@pytest.mark.parametrize(
    "change", ["receipt", "expiry", "price", "isin", "retry", "quantity"]
)
def test_change_during_review(scheduled, monkeypatch, change):
    fx = scheduled
    original = daily.context.read

    def read(*args, **kwargs):
        report = original(*args, **kwargs)
        if change == "receipt":
            report["ranking_receipt"] = "0" * 64
        elif change == "expiry":
            fx.case.clock.current = fx.monday_open
        elif change == "retry":
            write(fx.morning, {"status": "BLOCKED"}, fx.case.clock.current)
        elif change == "quantity":
            report["company_review"][0]["modeled_delta"] = 1
        elif change == "price":
            report["candidate_marks"]["A"] = (fx.case.identities["A"], "100.01")
        else:
            report["candidate_marks"]["A"] = (fx.case.identities["B"], "100")
        return report

    monkeypatch.setattr(daily.context, "read", read)
    with pytest.raises(ValueError):
        daily.review(fx.root)


def test_missing_projection_never_logs_in(scheduled):
    fx = scheduled
    fx.morning.unlink()
    with pytest.raises(ValueError):
        daily.review(fx.root)
    assert not fx.logins


def test_existing_holding_without_ledger(scheduled):
    fx = scheduled
    fx.holdings.append(
        Row(
            symbol="A-EQ",
            isin=fx.case.identities["A"],
            quantity=5,
            t1_quantity=0,
            last_price=100,
            current=500,
            pnl_pct=None,
        )
    )
    report = daily.review(fx.root)
    first, second = report["candidates"]
    assert (
        report["existing_positions"][0]["action_evidence"] == first["action_evidence"]
    )
    assert first["exposure_check"]["relationship"] == "EXISTING_HOLDING"
    assert first["held_shares"] == "5" and first["modeled_delta"] is None
    assert second["exposure_check"]["known_industry_holdings"] == ["A"]


def test_cli_rejects_nonterminal_output(monkeypatch):
    monkeypatch.setattr(daily.sys, "argv", ["broker_daily.py"])
    monkeypatch.setattr(daily.sys.stdout, "isatty", lambda: False)
    monkeypatch.setattr(
        daily, "review", lambda *_: pytest.fail("unexpected broker read")
    )
    with pytest.raises(ValueError, match="private interactive"):
        daily.main()


@pytest.mark.parametrize("delta", [-5, -2])
def test_late_veto_outside_shortlist(scheduled, monkeypatch, delta):
    fx = scheduled
    original = daily.context.read
    pairs = daily.pair
    count = 0

    def with_holding(*args, **kwargs):
        report = original(*args, **kwargs)
        report["company_review"].append(
            {
                "symbol": "C",
                "shortlisted": False,
                "assessment": "EXIT" if delta == -5 else "TRIM",
                "held_shares": "5",
                "reasons": ["test"],
                "exposure_at_close": {"if_filled_shares": 5 + delta},
                "modeled_delta": delta,
                "action_evidence": daily.context.broker_review.CLEAR,
            }
        )
        report["reviewed_ids"]["C"] = "INE003A01010"
        return report

    def late_notice(*args):
        nonlocal count
        result = pairs(*args)
        count += 1
        if count == 2:
            previous = daily.engine.paper_daily_action_states

            def changed(root, ids, target, now):
                assert ids["C"] == "INE003A01010"
                return {
                    **previous(root, ids, target, now),
                    "C": "KNOWN_ACTION_ON_NEXT_SESSION",
                }

            monkeypatch.setattr(daily.engine, "paper_daily_action_states", changed)
        return result

    monkeypatch.setattr(daily.context, "read", with_holding)
    monkeypatch.setattr(daily, "pair", late_notice)
    with pytest.raises(ValueError, match="changed company action evidence"):
        daily.review(fx.root, fx.source)


def test_documented_inception_marks_existing_position_as_addition(scheduled):
    fx = scheduled
    isin = fx.members["A"]
    fx.holdings.append(
        Row(
            symbol="A-EQ",
            isin=isin,
            quantity=5,
            t1_quantity=0,
            last_price=100,
            current=500,
            pnl_pct=None,
        )
    )
    source = fx.source
    del source["open_lots"]
    source.update(
        initial_cash_paise=source["cash_paise"].copy(),
        executions=[],
        opening_statement={
            "session": str(fx.friday),
            "account_id": "test",
            "pending": [],
            "settled_cash_paise": 10000000,
            "positions": [{"symbol": "A", "isin": isin, "settled_shares": 5}],
            "assignments": [
                {"lot_id": "seed", "isin": isin, "allocation": "5", "shares": 5}
            ],
        },
    )
    report = daily.review(fx.root, source)
    assert report["orders"] == []
    a, b = report["candidates"]
    assert a["assessment"] == "ADD" and b["assessment"] == "BUY"
    assert a["held_shares"] == "5" and a["modeled_delta"] > 0
    (position,) = report["existing_positions"]
    assert position["shares_if_fully_filled"] == 5 + a["modeled_delta"]
    fx.holdings[0].quantity = 4
    assert [r["assessment"] for r in report["modeled_purchases"]] == ["ADD", "BUY"]
    blocked = daily.review(fx.root, source)
    assert "HOLDINGS_UNRECONCILED" in blocked["sizing_blockers"]
    (position,) = blocked["existing_positions"]
    assert position["shares_if_fully_filled"] is None
    assert position["assessment"] == "NOT_ASSESSED"
    assert blocked["modeled_purchases"] is None
    assert all(r["modeled_delta"] is None for r in blocked["candidates"])


def test_repeat_requests_use_current_account_and_active_cash(scheduled):
    fx = scheduled

    def shares():
        report = daily.review(fx.root, fx.source)
        assert report["orders"] == [] and report["quantity_assessment_complete"]
        rows = report["modeled_purchases"]
        assert [r["symbol"] for r in rows] == ["A", "B"]
        assert all(r["volume_scenario_shares"] == 4 for r in rows)
        return [r["requested_shares"] for r in rows]

    initial = shares()
    fx.ceiling = Decimal(200000)
    stale = daily.review(fx.root, fx.source)
    assert "CASH_CEILING_UNRECONCILED" in stale["sizing_blockers"]
    assert stale["modeled_purchases"] is None
    assert [r["symbol"] for r in stale["candidates"]] == ["A", "B"]
    assert all(r["modeled_delta"] is None for r in stale["candidates"])
    cash = fx.source["cash_paise"]
    cash["5"] += 10000000
    assert shares() == initial
    cash.update(dict.fromkeys(cash, 5000000))
    larger = shares()
    fx.ceiling = Decimal(50000)
    cash.update(dict.fromkeys(cash, 1250000))
    smaller = shares()
    assert all(a < b < c for a, b, c in zip(smaller, initial, larger, strict=True))
    assert len(fx.logins) == 5


@pytest.mark.parametrize(
    "action,delta", [("ADD", 3), ("TRIM", -2), ("EXIT", -5), ("UNCHANGED", 0)]
)
def test_off_list_position_in_summary(scheduled, monkeypatch, action, delta):
    original = daily.context.read

    def with_retained(*args, **kwargs):
        report = original(*args, **kwargs)
        report["company_review"].append(
            {
                "symbol": "C",
                "held_shares": "5",
                "assessment": action,
                "modeled_delta": delta,
                "action_evidence": daily.context.broker_review.CLEAR,
                "participation_scenario": {"scenario_delta": delta},
                "exposure_at_close": {"if_filled_shares": 5 + delta},
                "maximum_modeled_open_inr": 103 if delta > 0 else None,
                "reasons": ["test"],
            }
        )
        report["reviewed_ids"]["C"] = "INE003A01010"
        return report

    monkeypatch.setattr(daily.context, "read", with_retained)
    result = daily.review(scheduled.root, scheduled.source)
    (position,) = result["existing_positions"]
    assert position["symbol"] == "C" and position["assessment"] == action
    assert position["shares_if_fully_filled"] == 5 + delta
    buys = result["modeled_purchases"]
    assert [r["symbol"] for r in buys] == (["A", "B", "C"] if delta > 0 else ["A", "B"])
