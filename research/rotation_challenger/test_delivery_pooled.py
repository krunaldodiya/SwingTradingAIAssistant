from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import delivery_pooled as pool
import pytest
from delivery_paper_preview import preview

CLOSE = date(2026, 12, 18)
OPEN = date(2026, 12, 21)


def universe(n):
    return [
        pool.Candidate(
            str(i),
            f"id{i}",
            f"issuer{i}",
            f"industry{i}",
            f"sector{i // 2}",
            D("100"),
            D(".05"),
            D("100000000"),
        )
        for i in range(n)
    ]


def plan(rows, **kw):
    return pool.reserve(CLOSE, rows, capital=D(1000000), **kw)


def execute(batch, price="100", **kw):
    return pool.open_batch(
        batch, OPEN, {x.symbol: D(price) for x in batch.candidates}, **kw
    )


@pytest.mark.parametrize("stress", [0, 25])
def test_first_batch(stress):
    rows = universe(10)
    full = plan(rows, stress=stress)
    control = plan(rows, stress=stress, rotate=True)
    assert len(full.buys) == len(control.buys) == 10
    assert full.reserved <= full.capital
    assert control.reserved <= D(250000)
    a, b = execute(full), execute(control)
    assert 95 <= a.invested_pct <= 100 and 23 < b.invested_pct <= 25
    assert len(a.book) == 10 and a.cash >= 0 and a.fees > 0
    assert a.cash + a.fees + sum(a.book.values()) * 100 == full.capital
    assert execute(full, "104").invested_pct == 0
    assert execute(full, "103").cash >= 0
    assert execute(full).book == a.book


@pytest.mark.parametrize("count", [0, 1, 2, 4, 10, 11, 20])
def test_short_and_overflow(count):
    batch = plan(universe(count))
    assert len(batch.buys) == min(count, 10)
    assert len(batch.reasons) == count
    assert all(batch.reasons[str(i)] == "OUTSIDE_LIMIT" for i in range(10, count))
    if count < 10:
        assert execute(batch).invested_pct < 95


@pytest.mark.parametrize("width", [15, 20])
def test_wider(width):
    batch = plan(universe(20), width=width)
    assert len(batch.buys) == width and execute(batch).invested_pct >= 95


def test_restrictions_and_no_redistribution():
    rows = universe(10)
    rows[1] = replace(rows[1], issuer=rows[0].issuer)
    rows[3] = replace(rows[3], industry="industry0")
    rows[4] = replace(rows[4], industry="industry0")
    rows[5] = replace(rows[5], sector="sector1")
    rows[6] = replace(rows[6], turnover=D("100000"))
    batch = plan(rows)
    assert batch.reasons["1"] == "ISSUER_OVERLAP"
    assert batch.reasons["4"] == "INDUSTRY_CAP"
    assert batch.buys["5"][0] <= 500
    fills = execute(batch, veto={"0"})
    assert "0" not in fills.book and fills.book["6"] == 5
    assert fills.book["2"] == execute(batch).book["2"]
    assert execute(plan(universe(10), exposure=D("0.5"))).invested_pct < 51


def test_missing_quote_and_invalid_inputs():
    batch = plan(universe(10))
    assert pool.open_batch(batch, OPEN, {}).cash == batch.capital
    with pytest.raises(ValueError):
        pool.open_batch(batch, CLOSE, {})
    with pytest.raises(ValueError):
        plan(universe(1) * 2)
    with pytest.raises(ValueError):
        plan([replace(universe(1)[0], turnover=D("-1"))])


def test_fractional_limit_matches_exactly():
    rows = [replace(universe(1)[0], close=D("99"), turnover=D("81560"))]
    batch = plan(rows)
    assert batch.buys["0"][1] == D("102.00")
    assert execute(batch, "102.00").book["0"] == 3
    rows = [replace(rows[0], close=D("100.12"), turnover=D("82520"))]
    batch = plan(rows)
    assert batch.buys["0"][1] == D("103.15")
    assert execute(batch, "103.15").book["0"] == 4
    assert not execute(batch, "103.20").book


def test_zero_capacity_and_missing_marks():
    rows = universe(2)
    rows[0] = replace(rows[0], turnover=D(0))
    r = pool.open_batch(plan(rows), OPEN, {"0": D(100)})
    assert r.cash == D(1000000)
    assert r.outcomes == {"0": "TURNOVER_LIMIT", "1": "MISSING_OPEN"}


def test_sector_cap_and_impossible_issuer_target_explained():
    rows = [replace(r, sector="shared") for r in universe(3)]
    batch = plan(rows)
    assert batch.reasons["2"] == "SECTOR_CAP"
    assert batch.buys["2"][0] == 487
    assert all(qty * limit <= D(100000) for qty, limit in batch.buys.values())
    pricey = [replace(universe(1)[0], close=D("99000"))]  # 3% limit exceeds 10% cap
    batch = plan(pricey)
    assert batch.buys == {} and batch.reasons == {"0": "ISSUER_CAP"}


def test_order_and_ties_follow_upstream_rank_exactly():
    rows = list(reversed(universe(10)))  # identical prices: a pure rank tie
    batch = plan(rows)
    assert list(batch.buys) == [r.symbol for r in rows]
    assert list(batch.reasons) == [r.symbol for r in rows]


def test_zero_exposure_and_higher_price_never_buys_more():
    batch = plan(universe(3), exposure=D(0))
    assert batch.buys == {}
    assert set(batch.reasons.values()) == {"NO_WHOLE_SHARE_TARGET"}
    low = plan([replace(universe(1)[0], close=D("100"))])
    high = plan([replace(universe(1)[0], close=D("120"))])
    assert 0 < high.buys["0"][0] < low.buys["0"][0]


def test_price_limit_and_partial_turnover_do_not_redistribute():
    batch = plan(universe(10))
    base = execute(batch)
    prices = {x.symbol: D("100") for x in batch.candidates}
    prices["0"] = D("104")  # above the 103.00 reserved limit
    result = pool.open_batch(batch, OPEN, prices)
    assert result.outcomes["0"] == "PRICE_LIMIT" and "0" not in result.book
    assert dict(result.book) == {k: v for k, v in base.book.items() if k != "0"}
    rows = universe(2)
    rows[0] = replace(rows[0], turnover=D("10000000"))  # 0.5% budget = 500 shares
    partial = execute(plan(rows))
    assert partial.book["0"] == 500 and partial.outcomes["0"] == "TURNOVER_LIMIT"


def test_invalid_session_types_rejected():
    with pytest.raises(ValueError):
        pool.reserve("2026-12-18", universe(1), capital=D(1000000))
    batch = plan(universe(1))
    with pytest.raises(ValueError):
        pool.open_batch(batch, "2026-12-21", {})
    with pytest.raises(ValueError):
        pool.open_batch(batch, OPEN, {}, veto=5)


def test_quarter_budget_matches_sealed_preview():
    rows = universe(10)
    control = plan(rows, rotate=True)
    sealed = preview(
        [r.symbol for r in rows],
        {r.symbol: r.industry for r in rows},
        {r.symbol: 100.0 for r in rows},
        {},
        250000,
        100,
        extra_bps=0,
    )
    assert {r["symbol"]: r["shares"] for r in sealed["additions"]} == {
        k: v[0] for k, v in control.buys.items()
    }
    assert [r["maximum_modeled_open_inr"] for r in sealed["additions"]] == [
        float(v[1]) for v in control.buys.values()
    ]
    assert sealed["cash_reserved_inr"] == pytest.approx(float(control.reserved))


def test_tick_rounding_difference_from_preview_is_deliberate():
    rows = [replace(universe(1)[0], close=D("100.12"))]
    batch = plan(rows, rotate=True)
    assert batch.buys["0"][1] == D("103.15")  # 3% limit rounded up to the tick
    sealed = preview(
        ["0"], {"0": "industry0"}, {"0": 100.12}, {}, 250000, 100, extra_bps=0
    )
    assert sealed["additions"][0]["maximum_modeled_open_inr"] == pytest.approx(103.1236)
    with pytest.raises(ValueError):
        pool.open_batch(batch, OPEN, {"0": D("100")}, veto="0")
