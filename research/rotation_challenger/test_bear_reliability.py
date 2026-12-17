import bear_reliability as audit
import pytest


def test_compare_omits_same_complete_year_in_both_arms():
    base = {2019: 10, 2020: 50, 2021: -10}
    candidate = {2019: 11, 2020: 60, 2021: -9}
    report = audit.compare_years(base, candidate)
    assert report["best_candidate_year"] == 2020
    assert report["without_best"]["candidate_pct"] == pytest.approx(
        100 * ((1.11 * 0.91) ** 0.5 - 1)
    )
    assert report["without_best"]["baseline_pct"] == pytest.approx(
        100 * ((1.10 * 0.90) ** 0.5 - 1)
    )
    with pytest.raises(ValueError):
        audit.compare_years(base, {2019: 11, 2021: -9})


def test_reject_changed_account_path():
    with pytest.raises(ValueError, match="digest"):
        audit.verify_curve([1, 2], {"nav_sha256": "changed"}, 1)
