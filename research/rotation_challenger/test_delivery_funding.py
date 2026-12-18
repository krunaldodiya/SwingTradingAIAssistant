import json
from decimal import Decimal
from math import fsum

import delivery_funding as funding
import pytest
from delivery_funding import (
    advance,
    classify,
    compare_budget,
    full_cost,
    funding_check,
    headroom,
    measure,
)


def test_classify_across_allocations():
    held = {"issuer": {"0", "5"}}
    assert classify("issuer", held, "0") == "same"
    assert classify("issuer", held, "10") == "other"
    assert classify("different", held, "0") == "new"
    held[None] = {"0"}
    assert classify("different", held, "0") == "unknown"
    assert classify(None, held, "0") == "unknown"


def test_rank_order_and_price_buffer():
    requests = [("A", 1, 103, 100, 1), ("B", 1, 103, 100, 0)]
    assert list(compare_budget(requests, 208, Decimal(0))) == [
        ("A", 1, 1, 1, 100),
        ("B", 1, 0, 1, 100),
    ]
    with pytest.raises(ValueError, match="reservation"):
        list(compare_budget(requests, 300, Decimal(0)))


def test_custody_and_sale():
    balances = {"0": 200}
    book = {}

    def issuer(day, name):
        return "shared"

    advance(
        1, book, {}, {}, [(1, "OPEN", "A", "BUY", 1, 100, 1, "0")], issuer, balances
    )
    advance(2, book, {2: {"A": 2}}, {2: {"A": "B"}}, [], issuer, balances)
    assert list(book["0", "B"])[0][1] == 2
    advance(
        3, book, {}, {}, [(3, "OPEN", "B", "SELL", 2, 55, 1, "0")], issuer, balances
    )
    assert not book
    assert balances == {"0": 208}


def test_next_day_holdings_do_not_classify_prior_orders():
    days = [1, 2, 3]
    records = {
        d: ("bear", v, 0, 0, 0, False, d != 3) for d, v in enumerate([200, 200, 99], 1)
    }
    plans = {1: [("A", 2, 103, 100, 1)], 2: [("A", 2, 103, 100, 1)], 3: []}
    fills = [(2, "OPEN", "A", "BUY", 1, 100, 1, "0")]
    args = (
        days,
        {1: 0, 2: 5, 3: 0},
        records,
        fills,
        plans,
        [{}] * 7,
        lambda d, s: s,
        400,
        Decimal(0),
    )
    result = measure(*args)
    assert result["days"]["new_short_days"] == 1
    assert result["by_request"]["all/other"]["partial"] == 1
    assert result["by_request"]["all/new"]["partial"] == 1
    records[3] = records[1]
    with pytest.raises(ValueError, match="cash mismatch"):
        measure(*args)


def test_headroom_respects_last_and_current_targets():
    balances = {"0": 100, "5": 60, "10": 60, "15": 100}
    positions = {("5", "A"): [("held", 2)], ("10", "A"): [("held", 2)]}
    # 5 retains half, 10 now retains 30%, unreviewed 15 contributes nothing.
    spare, nav = headroom(balances, positions, {"A": 20}, "0", {"5": 0.5, "10": 1}, 0.7)
    assert spare == pytest.approx(40)
    assert nav == 100
    assert headroom(balances, positions, {"A": 20}, "0", {"5": 1, "10": 1}, 0.3)[0] == 0


def test_required_budget_accounts_for_fees_and_limit():
    plan = [("A", 1, 103, 100, 0)]
    assert full_cost(plan, Decimal(0)) > 103
    assert full_cost(plan, Decimal(".00125")) > full_cost(plan, Decimal(0))

    def run(equity):
        return funding_check(
            1,
            "0",
            {1: plan},
            {1: ("rally", 100, equity, 1, 0, False, True)},
            [{}] * 10,
            {},
            {"0": 100, "5": 4},
            {"5": 1},
            {},
            Decimal(0),
        )

    assert run(100)["covered_after_targets"] == 0
    assert run(100)["covered_inr"] == 4
    with pytest.raises(ValueError, match="NAV"):
        run(101)


def test_saved_funding_reconciles_requests_and_cash():
    report = json.loads(funding.OUTPUT.read_bytes())
    assert report["runner"] == funding.checksum(funding.Path(funding.__file__))
    assert report["source"] == funding.checksum(funding.cash.OUTPUT)
    baseline = {
        (r["cohort"], r["extra"]): r["groups"]
        for r in json.loads(funding.cash.OUTPUT.read_bytes())["accounts"]
    }
    for a in report["accounts"]:
        ref = baseline.pop((a["cohort"], a["extra"]))
        d = a["days"]
        assert (
            d["covered_after_targets"]
            <= d["with_spare"]
            <= d["short_days"]
            == ref["all"]["underfunded"]
        )
        assert 0 <= d["covered_inr"] <= d["deficit_inr"]
        groups = a["by_request"]
        for key, row in groups.items():
            assert row["zero"] + row["partial"] == row["short"] <= row["requests"]
            if key.startswith("all/"):
                for field, value in row.items():
                    assert fsum(
                        groups.get(regime + key[3:], {}).get(field, 0)
                        for regime in ("bear", "sideways", "rally")
                    ) == pytest.approx(value, rel=1e-10)
    assert not baseline
