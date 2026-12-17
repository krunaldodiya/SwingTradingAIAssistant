"""Check causal opening exposure, cutoff cohorts and matched account totals."""

from collections import deque
from datetime import date, timedelta
from types import SimpleNamespace

import delivery_capacity_drawdowns as prior
import delivery_capacity_exposure as study
import pytest


def synthetic_book():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(4)]

    def series(prices):
        return SimpleNamespace(
            date_to_idx={days[i]: j for j, i in enumerate(prices)},
            bars=[
                SimpleNamespace(close=close, open=opening)
                for opening, close in prices.values()
            ],
        )

    raw = {
        "A": series({0: (100, 110), 1: (90, 90)}),
        "B": series({1: (50, 50), 3: (40, 40)}),
        "C": series({2: (80, 80), 3: (140, 140)}),
    }
    panel = raw, (), {}, {}, days
    fills = [
        (days[0], "OPEN", "A", "BUY", 2, 100, 1, "0"),
        (days[0], "OPEN", "A", "BUY", 1, 100, 1, "5"),
        (days[1], "OPEN", "A", "SELL", 2, 90, 1, "0"),
        (days[1], "OPEN", "A", "BUY", 1, 90, 1, "10"),
        (days[1], "OPEN", "B", "BUY", 1, 50, 1, "10"),
        (days[1], "OPEN", "B", "BUY", 1, 50, 1, "15"),
    ]
    verified = {days[2]: {"B": 20}}

    def issuer(day, symbol):
        if symbol == "C" and day < days[2]:
            return None
        return {"A": "one", "B": "two", "C": "one"}[symbol]

    return (
        panel,
        [1000, 1028, 964, 924, 1124],
        fills,
        {days[2]: {"B": 2}},
        {days[2]: {"A": "C"}},
        verified,
        verified,
        issuer,
    )


def test_episode_exposure_reconciles_to_prior_vintages_and_tracks_buy_day():
    inputs = synthetic_book()
    (row,) = study.measure(*inputs, full=False)
    frozen = prior.reconcile_episodes(*inputs)
    study.verify_drawdowns([row], frozen)
    cohorts = row["by_purchase_cohort"]
    carried = cohorts["carried_at_peak"]
    fresh = cohorts["new_company"]
    add = cohorts["existing_company_add"]
    assert carried["exact_open_rupee_sessions"] == 270
    assert carried["proxy_open_rupee_sessions"] == 90
    assert carried["buy_day_capital_inr"] == 0
    assert carried["sell_notional_inr"] == 180
    assert fresh["proxy_open_rupee_sessions"] == 100
    assert fresh["buy_day_capital_inr"] == 100
    assert fresh["days_with_open_inventory"] == 1
    assert fresh["days_with_capital_at_risk"] == 2
    assert fresh["purchases"] == 2
    assert fresh["net_pnl_bps_per_rupee_session"] == -1100
    assert add["capital_rupee_sessions_with_buys"] == 180
    assert add["paid_fees_bps_per_rupee_session"] == pytest.approx(10_000 / 180)
    assert cohorts["identity_unresolved"]["net_pnl_bps_per_rupee_session"] is None

    row["by_purchase_cohort"]["existing_company_add"]["net_pnl_inr"] += 1
    with pytest.raises(ValueError, match="totals changed"):
        study.verify_drawdowns([row], frozen)


def test_full_exposure_keeps_purchase_cohort_and_reconciles_turnover():
    (row,) = study.measure(*synthetic_book(), full=True)
    study.verify_full(
        row,
        {
            "ending_nav_inr": 1124,
            "metrics": {"fees_inr": 6, "turnover_inr": 670},
            "capacity": {"buy_fills": 5},
        },
    )
    cohorts = row["by_purchase_cohort"]
    assert row["sessions"] == 4
    assert cohorts["carried_at_peak"]["capital_rupee_sessions_with_buys"] == 0
    assert cohorts["new_company"]["purchases"] == 4
    assert cohorts["new_company"]["buy_day_capital_inr"] == 400
    assert cohorts["existing_company_add"]["buy_day_capital_inr"] == 90


def test_missing_open_proxy_uses_previous_close_and_dated_split():
    day = date(2026, 1, 1)
    book = {("sleeve", "XYZ"): deque([("new_company", 4)])}
    raw = {"XYZ": SimpleNamespace(date_to_idx={})}
    values = study.opening_exposure(day, book, raw, {"XYZ": 100}, {"XYZ": 2})
    assert values["new_company"] == {"proxy_open_rupee_sessions": 200}
    with pytest.raises(KeyError, match="XYZ"):
        study.opening_exposure(day, book, raw, {}, {"XYZ": 2})
