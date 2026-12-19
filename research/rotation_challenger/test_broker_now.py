from datetime import timedelta
from types import SimpleNamespace

import broker_now as now
import pytest
from test_broker_daily import scheduled  # noqa: F401
from test_practical_gates import (  # noqa: F401
    default_ranked_weekend,
    forward_handoff,
    native_daily_paper,
)


@pytest.fixture
def request_case(scheduled, monkeypatch):  # noqa: F811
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


@pytest.mark.parametrize("prefix", ["rank-first-evening", "scan"])
def test_newer_unverified_scan_rejected(request_case, prefix):
    fx = request_case
    fx.case.clock.current = fx.monday_open - timedelta(days=2)
    path = fx.evening.parent / f"{prefix}-{fx.friday + timedelta(days=1)}.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="newer ranking"):
        now.review(fx.root)
    assert not fx.logins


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
