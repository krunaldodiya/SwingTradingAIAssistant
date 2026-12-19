import delivery_year_hurdle as h
import pytest


def test_exact_hurdle_and_concentration():
    rows = []
    for year in range(2015, 2026):
        gain = 75000 if year < 2023 else 100000
        rows.append(
            {
                "year": year,
                "annual": {
                    "start": 1e6,
                    "end": 1e6 + gain,
                    "gain": gain,
                    "return": gain / 10000,
                },
            }
        )
    result = h.independent(rows)
    assert result["years_ahead"] == [2023, 2024, 2025]
    assert result["median_return_pct"] == 7.5
    assert result["remaining8_gain_inr"] == 600000
    with pytest.raises(ValueError):
        h.independent(rows[:-1])
    rows[-1]["annual"]["start"] = 1100000
    with pytest.raises(ValueError):
        h.independent(rows)


def test_matching_calendar_rate():
    a = {
        "annual": {"2015": {"first": "2015-01-01"}, "2026": {"last": "2026-12-14"}},
        "metrics": {"cagr": 7.5, "dd": 0},
        "ending_nav_inr": 1e6 * 1.075 ** (4366 / 365.25),
    }
    assert h.continuous(a)["fixed_end_inr"] == pytest.approx(a["ending_nav_inr"])
    a["annual"]["2026"]["last"] = "2026-12-31"
    with pytest.raises(ValueError):
        h.continuous(a)
