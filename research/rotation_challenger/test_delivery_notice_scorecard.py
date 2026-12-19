import json

import delivery_notice_scorecard as report
import pytest


@pytest.fixture
def account():
    return json.loads(
        (report.HERE / "delivery_sideways_exposure_v1.json").read_bytes()
    )["results"][0]["trial"]


def test_calendar_window(account):
    actual = report.score(account)
    assert actual[5] == pytest.approx(15.17886375849)
    assert actual[8] == pytest.approx(10.01058332495)
    assert actual[9] == 4
    account["annual"]["2026"]["last"] = "2026-12-31"
    with pytest.raises(ValueError):
        report.score(account)


@pytest.mark.parametrize(
    "field", ["ending_cash_inr", "marked_holdings_inr", "ending_nav_inr"]
)
def test_unreconciled_year(account, field):
    account["annual_balances"]["2018"][field] += 0.02
    with pytest.raises(ValueError, match="annual balance"):
        report.score(account)


@pytest.mark.parametrize("key", ["win_rate_pct", "cagr", "dd", "sessions"])
def test_metric_drift(account, key):
    account["metrics"][key] += 1
    with pytest.raises(ValueError, match="performance"):
        report.score(account)
