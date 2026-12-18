from types import SimpleNamespace as Row

import pytest
from broker_review import CLEAR, review


def example():
    roster = {s: (f"INE00{i}A01010", "industry") for i, s in enumerate("ABC", 1)}
    pool = [
        {
            "symbol": s,
            "isin": roster[s][0],
            "industry": "industry",
            "rank": i,
            "score": 4 - i,
        }
        for i, s in enumerate("AB", 1)
    ]
    day = "2026-12-18"
    saved = {
        "session": day,
        "next_session": "2026-12-21",
        "ranked_pool": pool,
        "shortlist": ["A", "B"],
        "digest": "a" * 64,
        "sources": {"breadth_pct": 60},
        "policy_exposure": {"target_pct": 100},
    }
    raw = {s: Row(bars=[Row(session=day, close=100.0)]) for s in roster}
    ledger = {
        "session": day,
        "phase": 0,
        "allocations": {
            str(i): {"cash": 25000, "pending": [], "book": {}} for i in (0, 5, 10, 15)
        },
    }
    ledger["allocations"]["0"]["book"] = {"C": 5}
    ledger["allocations"]["5"]["book"] = {"A": 2, "C": 1}
    owned = {
        s: Row(quantity=q, isin=roster[s][0], t1_quantity=0)
        for s, q in {"A": 2, "C": 6}.items()
    }
    return {
        "saved": saved,
        "diagnostic": {"pool_sealed": True, "regime": ("rally", 2, 2, 4)},
        "roster": roster,
        "raw": raw,
        "cash": 100000,
        "owned": owned,
        "flags": {},
        "blockers": [],
        "ledger": ledger,
        "states": dict.fromkeys(roster, CLEAR),
    }


def test_account_actions():
    data = example()
    receipt = review(**data)
    assert receipt["decisions"] is None
    brief = review(**data, prior=receipt)
    rows = brief["decisions"]
    assert {s: r["action"] for s, r in rows.items()} == {
        "A": "ADD",
        "B": "BUY",
        "C": "TRIM",
    }
    assert rows["C"]["delta"] == -5 and not brief["orders"]
    data["states"]["A"] = "NOTICE"
    data["states"]["C"] = "NOTICE"
    updated = review(**data, prior=receipt)["decisions"]
    assert updated["B"] == rows["B"]
    assert updated["A"]["delta"] is updated["C"]["delta"] is None


def test_account_integrity():
    data = example()
    receipt = review(**data)
    data["cash"] += 1
    with pytest.raises(ValueError, match="cash"):
        review(**data, prior=receipt)
    data["ledger"]["allocations"]["15"]["cash"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        review(**data, prior=receipt)
    data["owned"]["C"].quantity = 5
    with pytest.raises(ValueError, match="holdings"):
        review(**data)


def test_no_guess():
    data = example()
    data["ledger"] = None
    data["saved"]["next_session"] = None
    data["blockers"] = ["PAYOUT_USAGE_UNVERIFIED"]
    result = review(**data)
    assert result["decisions"] is None
    assert set(result["reasons"]) == {
        "PAYOUT_USAGE_UNVERIFIED",
        "NEXT_SESSION_UNVERIFIED",
        "ALLOCATION_LEDGER_MISSING",
    }


def test_incomplete_evening_cannot_be_upgraded():
    data = example()
    data["states"]["A"] = "UNKNOWN"
    assert review(**data)["status"] == "NOT_ASSESSED"
    data["states"]["A"] = CLEAR
    assert review(**data, prior={"status": "NOT_ASSESSED"})["decisions"] is None
    data["ledger"]["allocations"]["5"]["pending"] = ["sell"]
    with pytest.raises(ValueError, match="pending"):
        review(**data)
