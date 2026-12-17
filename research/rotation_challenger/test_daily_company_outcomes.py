from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from daily_company_outcomes import company_outcome_diagnostic, filled_company_outcome

DAYS = [date(2020, 1, 1) + timedelta(days=i) for i in range(22)]
FEE = 25 / 20_000


def priced_series(close=105, missing=None):
    bars = [
        SimpleNamespace(session=day, open=100, close=close)
        for day in DAYS
        if day != missing
    ]
    return SimpleNamespace(
        bars=bars, date_to_idx={bar.session: i for i, bar in enumerate(bars)}
    )


def purchase(name, position=1):
    return DAYS[position], "OPEN", name, "BUY", 2, 100, 200 * FEE, "0"


def test_filled_company_horizon_counts_post_entry_split_and_dividend_after_both_fees():
    status, mark = filled_company_outcome(
        purchase("A"),
        DAYS[1:21],
        priced_series(55),
        {DAYS[4]: {"A": 2}},
        {},
        {(DAYS[5], "A"): 3},
        FEE,
    )
    expected = 100 * ((110 * (1 - FEE) + 6) / (100 * (1 + FEE)) - 1)
    assert status == "observed"
    assert mark[0] == pytest.approx(expected)
    assert mark[2] == pytest.approx(mark[1] * expected / 100)


def test_filled_company_horizon_censors_and_excludes_unverified_entitlements_and_gaps():
    assert filled_company_outcome(
        purchase("A"),
        DAYS[1:20],
        priced_series(),
        {},
        {},
        {},
        FEE,
    ) == ("right_censored", None)
    assert filled_company_outcome(
        purchase("A"),
        DAYS[1:21],
        priced_series(),
        {},
        {DAYS[5]: {"A"}},
        {},
        FEE,
    ) == ("action_or_forced_exit", None)
    assert filled_company_outcome(
        purchase("A"),
        DAYS[1:21],
        priced_series(),
        {},
        {},
        {(DAYS[1], "A"): 1},
        FEE,
    ) == ("opening_action_entitlement", None)
    assert filled_company_outcome(
        purchase("A"),
        DAYS[1:21],
        priced_series(missing=DAYS[6]),
        {},
        {},
        {},
        FEE,
    ) == ("missing_price", None)


def test_company_cohorts_preserve_original_kind_maturity_and_observed_win_counts():
    observations = [
        (DAYS[0], purchase("A"), "new_portfolio_company", "IA"),
        (DAYS[0], purchase("B"), "new_portfolio_company", "IB"),
        (DAYS[0], purchase("C"), "existing_allocation_add", None),
        (DAYS[1], purchase("A", 2), "existing_company_new_allocation", "IA"),
        (DAYS[2], purchase("A", 3), "existing_allocation_add", "IA"),
    ]
    result = company_outcome_diagnostic(
        DAYS,
        observations,
        {"A": priced_series(), "B": priced_series(99)},
        {},
        {},
        {},
        25,
        dict.fromkeys(DAYS[:3], ("bear",)),
    )
    cohorts = result["cohorts"]
    assert len(cohorts) == 4 and sum(row["count"] for row in cohorts) == 5
    assert {
        "review_date": str(DAYS[0]),
        "maturity_date": str(DAYS[20]),
        "original_kind": "new_portfolio_company",
        "status": "observed",
        "count": 2,
        "observed_wins": 1,
    } in cohorts
    assert any(
        row["original_kind"] == "existing_allocation_add"
        and row["status"] == "unresolved_company"
        and row["maturity_date"] == str(DAYS[20])
        for row in cohorts
    )
    assert any(
        row["status"] == "right_censored"
        and row["maturity_date"] is None
        and row["observed_wins"] == 0
        for row in cohorts
    )
    assert result["by_kind"]["existing_company_combined"]["fills"] == 2
    assert result["by_kind"]["new_portfolio_company"]["issuers_observed"] == 2
