import delivery_shortlist_windows as study
import pytest


@pytest.mark.parametrize("cost,lead", [(0, 1.8831), (25, 1.1703)])
def test_windows(cost, lead):
    rows = study.windows(cost)
    assert len(rows) == 17
    assert rows["2016-2025"] == lead
    assert all(rows[f"{year}-{year}"] < -1 for year in range(2023, 2026))
    assert abs(rows["2021-2025"]) < 1
    assert all("2026" not in key for key in rows)


def test_bad_comparison():
    left = study.account("split_controls", 0, None)
    right = study.account("resilience_parts", 0, "shortlist")
    right["annual"]["2016"]["first"] = "2016-02-01"
    with pytest.raises(ValueError, match="different sessions"):
        study.compare(left, right)
    left["annual_balances"]["2015"]["ending_nav_inr"] += 10
    with pytest.raises(ValueError, match="year-end mismatch"):
        study.compare(left, right)
