from datetime import date, timedelta
from types import SimpleNamespace

import broker_handoff as handoff
import broker_review
import pytest


def fixture(monkeypatch):
    day = date(2026, 12, 18)
    days = [day - timedelta(days=i) for i in (2, 1, 0)]
    account = SimpleNamespace(account_id="example")
    r = handoff.context.research
    monkeypatch.setattr(r, "paper_daily_phase", lambda *args: (2, 10, days))
    source = {
        "account_id": "example",
        "session": str(day),
        "phase_zero": str(days[0]),
        "pending": [],
        "cash_paise": {"0": 101, "5": 200, "10": 300, "15": 400},
        "open_lots": [
            {
                "fill_id": "one",
                "session": str(days[1]),
                "symbol": "A",
                "isin": "ID",
                "allocation": "0",
                "shares": 2,
            }
        ],
    }
    return source, account, day, (), {"ID": ("A", "Industry")}


def test_reconcile_ledger(monkeypatch):
    args = fixture(monkeypatch)
    ledger = handoff.prepare(*args)
    assert ledger["phase"] == 10
    owned = {"A": SimpleNamespace(quantity=2, isin="ID", t1_quantity=0)}
    book = broker_review.reconcile_ledger(
        ledger, ledger["session"], owned, {"A": ("ID", "Industry")}, "10.01"
    )
    assert book["cash"] == "3.00"
    with pytest.raises(ValueError, match="cash"):
        broker_review.reconcile_ledger(
            ledger, ledger["session"], owned, {"A": ("ID", "Industry")}, "10.02"
        )


@pytest.mark.parametrize(
    "key,value",
    [
        ("allocation", "5"),
        ("shares", True),
        ("session", "2026-12-16"),
        ("isin", "OTHER"),
    ],
)
def test_bad_lot(monkeypatch, key, value):
    args = fixture(monkeypatch)
    args[0]["open_lots"][0][key] = value
    with pytest.raises(ValueError, match="lot"):
        handoff.prepare(*args)


def test_duplicates(monkeypatch):
    args = fixture(monkeypatch)
    args[0]["open_lots"] *= 2
    with pytest.raises(ValueError, match="lot"):
        handoff.prepare(*args)
    with pytest.raises(ValueError, match="duplicate"):
        handoff.unique([("a", 1), ("a", 2)])


@pytest.mark.parametrize("blocked", [True, False])
def test_session_carries_only_evening_review(monkeypatch, blocked):
    source, account, day, calendar, roster = fixture(monkeypatch)
    c = handoff.context
    monkeypatch.setattr(
        handoff,
        "datetime",
        SimpleNamespace(
            now=lambda tz: SimpleNamespace(
                astimezone=lambda zone: SimpleNamespace(date=lambda: day)
            )
        ),
    )
    monkeypatch.setattr(c, "list_accounts", lambda root: [account])
    monkeypatch.setattr(c.research, "verified_paper_schedules", lambda root: calendar)
    monkeypatch.setattr(
        c.research, "paper_member_evidence", lambda root, d: (roster, None, None)
    )
    prior = {"status": "NOT_ASSESSED" if blocked else "SHADOW_EVENING"}
    calls = []

    def read(root, d, **kwargs):
        assert d == day and kwargs["expected_account"] == account
        calls.append(kwargs)
        return {
            "portfolio_assessment": prior
            if len(calls) == 1
            else {"status": "SHADOW_MORNING"}
        }

    monkeypatch.setattr(c, "read", read)
    reports = []
    handoff.run(None, source, reports.append, lambda: True)
    assert len(calls) == len(reports) == (1 if blocked else 2)
    assert calls[0]["prior"] is None
    if not blocked:
        assert calls[1]["prior"] is prior
        assert calls[0]["ledger"] == calls[1]["ledger"]


def history(monkeypatch):
    args = fixture(monkeypatch)
    source = args[0]
    days = [date(2026, 12, n) for n in (10, 11, 14, 15, 16, 17, 18)]
    source["phase_zero"] = str(days[0])
    monkeypatch.setattr(
        handoff.context.research, "paper_daily_phase", lambda *_: (6, 10, days)
    )
    lot = source.pop("open_lots")[0]
    buy = {
        **lot,
        "session": str(days[1]),
        "shares": 5,
        "side": "BUY",
        "sold_lots": {},
        "net_paise": 500,
    }
    source["initial_cash_paise"] = {**source["cash_paise"], "0": 501, "5": 400}
    source["executions"] = [
        buy,
        {
            **buy,
            "session": str(days[2]),
            "fill_id": "two",
            "allocation": "5",
            "shares": 2,
            "net_paise": 200,
        },
        {
            **buy,
            "session": str(days[5]),
            "fill_id": "three",
            "side": "SELL",
            "shares": 1,
            "net_paise": 100,
            "sold_lots": {"one": 1},
        },
    ]
    return args


def test_history_partial_exit_and_cross_book_totals(monkeypatch):
    args = history(monkeypatch)
    ledger = handoff.prepare(*args)
    assert ledger["allocations"]["0"]["book"] == {"A": 4}
    assert ledger["allocations"]["5"]["book"] == {"A": 2}
    broker_review.reconcile_ledger(
        ledger,
        ledger["session"],
        {"A": SimpleNamespace(quantity=6, isin="ID", t1_quantity=0)},
        {"A": ("ID", "Industry")},
        "10.01",
    )
    sale = args[0]["executions"][-1]
    sale.update(shares=5, sold_lots={"one": 5}, net_paise=500)
    args[0]["cash_paise"]["0"] += 400
    ledger = handoff.prepare(*args)
    assert ledger["allocations"]["0"]["book"] == {}
    assert ledger["allocations"]["5"]["book"] == {"A": 2}


@pytest.mark.parametrize(
    "change",
    [
        {"sold_lots": {"two": 1}},
        {"sold_lots": {"one": 6}, "shares": 6},
        {"sold_lots": {"one": True}},
        {"sold_lots": {"one": 2}},
        {"sold_lots": {}},
        {"fill_id": "one"},
        {"net_paise": 101},
        {"allocation": "5"},
        {"session": "2026-12-11"},
        {"side": "TRANSFER"},
        {"net_paise": True},
    ],
)
def test_history_mismatch(monkeypatch, change):
    args = history(monkeypatch)
    args[0]["executions"][-1].update(change)
    with pytest.raises(ValueError):
        handoff.prepare(*args)


def test_no_reuse_of_unsettled_sale(monkeypatch):
    args = history(monkeypatch)
    events = args[0]["executions"]
    events.append(
        {
            **events[0],
            "fill_id": "four",
            "session": events[-1]["session"],
            "net_paise": 100,
        }
    )
    args[0]["cash_paise"]["0"] = 1
    with pytest.raises(ValueError, match="unfunded"):
        handoff.prepare(*args)
