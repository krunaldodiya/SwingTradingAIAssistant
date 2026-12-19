import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as Row

import delivery_sale_retry as retry
import pytest
from delivery_sale_retry import opportunities, reserve, snapshot, verify_fills


def calculate(proceeds=5000, veto=(), cash=10000, current=0.1, industry=0, issuer=0):
    state = {
        "missing": False,
        "book": {},
        "pending": ({}, {}),
        "cash": cash,
        "equity": 10000,
    }
    risk = (
        Counter(g=industry),
        Counter(A=issuer),
        defaultdict(set),
        40000,
        {"A": "g"},
        lambda x: x,
    )
    return reserve(
        state,
        {"A": 0.1},
        {"A": current},
        {"A": (8, 101.0, 100.0)},
        proceeds,
        risk,
        set(veto),
        Decimal(0),
        Counter(),
    )


def test_only_funded_shortfall_at_lower_limit():
    assert calculate() == {"A": (8, 101)}
    assert calculate(proceeds=400) == {"A": (3, 101)}
    assert calculate(current=0.05) == {"A": (4, 101)}
    assert calculate(proceeds=0) == {}
    assert calculate(cash=9000) == {}
    assert calculate(veto=["A"]) == {}
    assert calculate(industry=10000) == {}
    assert calculate(issuer=4000) == {}


def test_enforce_next_open_limit_and_notices():
    fills = [(3, "OPEN", "A", "BUY", 2, 100, 0, "0")]
    args = fills, [1, 2, 3], {1: 0, 2: 5}
    assert verify_fills(*args, {(3, "A", "0"): (2, 101)}, {}) == 1
    for q, p, events in [(1, 101, {}), (2, 99, {}), (2, 101, {3: {"A"}})]:
        with pytest.raises(ValueError):
            verify_fills(*args, {(3, "A", "0"): (q, p)}, events)


def test_recheck_uses_last_two_closes_and_only_unreserved_shares():
    data = Row(
        date_to_idx={1: 0, 2: 1, 3: 2}, bars=[Row(close=x) for x in (100, 99, 105)]
    )
    event = {"requested": {"X": 9}, "reserved": {"X": 4}}
    history = {"X": data}
    fixed = ({}, {}, {}, {}, {})
    expected = {"X": (5, 103, 99)}
    assert opportunities(history, 2, 1, event, fixed) == expected
    data.bars[-1].close = 1
    assert opportunities(history, 2, 1, event, fixed) == expected
    for day in (1, 2):
        blocked = ({}, {}, {day: {"X"}}, {}, {})
        assert not opportunities(history, 2, 1, event, blocked)
    event["reserved"]["X"] = 9
    assert not opportunities(history, 2, 1, event, fixed)


def test_pending_sales_do_not_free_issuer_room_and_buys_consume_it():
    states = [
        {"book": {"A": 10}, "pending": ({"A": 10}, {}), "cash": 0, "equity": 1000},
        {"book": {}, "pending": ({}, {"B": (2, 100)}), "cash": 2000, "equity": 2000},
    ]
    data = Row(date_to_idx={1: 0}, bars=[Row(close=100)])
    args = states, {"A": data}, 1, [{}] * 10, {"A": "g", "B": "g"}
    groups, companies, members, *_ = snapshot(*args, lambda _: "one")
    assert groups["g"] == companies["one"] == 1200
    assert members["g"] == {"one"}
    assert snapshot(*args, lambda _: None) is None
    states[0]["equity"] += 1
    with pytest.raises(ValueError, match="valuation"):
        snapshot(*args, lambda _: "one")


def test_report_ties_to_matched_accounts():
    doc = json.loads(retry.OUTPUT.read_bytes())
    assert doc["runner"] == retry.checksum(Path(retry.__file__))
    assert doc["source"] == retry.checksum(retry.windows.CONTROL)
    refs = {
        r["extra_round_trip_bps"]: r
        for r in json.loads(retry.windows.CONTROL.read_bytes())["results"]
        if r["cohort"] == "bear_hold" and r["cap_fraction"]
    }
    for item in doc["results"]:
        reference = refs.pop(item["extra"])
        actual = item["trial"]
        assert actual["status"] == "VERIFIED"
        assert retry.windows.windows(actual) == item["periods"]
        measures = retry.target.compare_metrics(reference["metrics"], actual["metrics"])
        assert all(item[k] == v for k, v in measures.items())
        counts = item["counts"]
        assert counts["reviews"] == item["use"]["sessions"] == 2961
        assert 0 < counts["fills"] <= counts["reservations"]
        assert 0 < counts["retry_dates"] <= counts["sale_dates"] <= counts["reviews"]
        assert item["use"]["mean"] == pytest.approx(
            actual["metrics"]["mean_exposure_pct"]
        )
        assert item["use"]["in_band"] < counts["reviews"]
    assert not refs
