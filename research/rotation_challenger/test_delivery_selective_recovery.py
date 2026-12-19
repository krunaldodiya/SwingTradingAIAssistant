import delivery_selective_recovery as m
import pytest


def test_peak_tie_and_unfinished():
    depths, episodes = m.drawdowns([100, 100, 90, 85, 100, 95, 80])
    assert depths == pytest.approx([0, 0, 10, 15, 0, 5, 20])
    assert episodes == [(1, 3, 4), (4, 6, None)]
    assert m.burden(depths)["at_least_10"] == 3
    assert m.burden(depths)["at_least_20"] == 1


def test_high_water_carried_but_window_resets():
    path = [100, 80, 90, 81]
    assert m.burden(m.drawdowns(path)[0][1:])["at_least_10"] == 3
    assert m.interval(path, 1, 3) == pytest.approx((1.25, 10))


def test_calendar_years_and_prior_close():
    days = ["2015-12-31", "2016-01-01", "2016-12-30", "2017-01-02", "2017-12-29"]
    base = [100, 90, 100, 95, 100]
    new = [100, 100, 101, 101, 101]
    result = m.compare_windows(days, base, new, 2)
    assert result["rolling"]["windows"] == 3
    assert result["annual"]["2016"]["delta_return_pp"] == pytest.approx(1)
    assert result["annual"]["2016"]["dd_reduction_pp"] == pytest.approx(10)
    assert result["annual"]["2017"]["delta_return_pp"] == 0


def test_no_future_recovery_or_invalid_nav():
    assert m.drawdowns([100, 70, 80])[1] == [(0, 1, None)]
    assert m.drawdowns([100, 70, 80, 101])[1] == [(0, 1, 3)]
    for v in [0, -1, float("nan"), float("inf")]:
        with pytest.raises(ValueError):
            m.drawdowns([100, v])


def test_closed_and_open_episode_coverage():
    days = [
        "2015-12-30",
        "2015-12-31",
        "2016-01-01",
        "2016-12-31",
        "2021-01-01",
        "2021-01-02",
    ]
    path = [100, 110, 88, 110, 104, 102]
    ref = {
        "peak": days[1],
        "trough": days[2],
        "recovery": days[3],
        "max_drawdown_pct": 20,
    }
    result = m.review(days, path, ref, 1, 3)
    assert result["depth"]["outside"]["sessions"] == 3
    assert result["depth"]["2016-2020"]["at_least_20"] == 1
    assert result["episodes"][1]["recovered"] is None
    assert result["episodes"][1]["observed_sessions"] == 2
    with pytest.raises(ValueError, match="mismatch"):
        m.review(days, path, {**ref, "peak": days[0]}, 1, 3)


def test_misaligned_calendars():
    with pytest.raises(ValueError):
        m.compare_windows(["2015", "2016", "2016"], [100, 120, 100], [100, 120, 100], 1)
    with pytest.raises(ValueError):
        m.compare_windows(["2015", "2016"], [100], [100, 120], 1)
