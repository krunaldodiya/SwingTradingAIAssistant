from breadth_buffer_study import buffered_plan, retain_near_cutoff


def test_buffer_never_retains_removed_security():
    sells, buys = buffered_plan({"A": 1}, 0, {}, {"A": 100}, 10000, 0.001)
    assert sells == {"A": 1}
    assert buys == {}


def test_buffer_ignores_small_change_for_retained_name():
    sells, buys = buffered_plan({"A": 10}, 10000, {"A": 0.11}, {"A": 100}, 10000, 0.001)
    assert sells == {}
    assert buys == {}


def test_near_cutoff_preference_keeps_eligible_incumbent_and_industry_cap():
    ranking = [f"A{i}" for i in range(13)]
    sectors = {name: name for name in ranking}
    selected = retain_near_cutoff(ranking, {"A11", "INELIGIBLE"}, sectors)
    assert "A11" in selected and "A9" not in selected
    assert "INELIGIBLE" not in selected
    sectors.update(A0="one", A1="one", A11="one")
    capped = retain_near_cutoff(ranking, {"A11"}, sectors)
    assert "A11" not in capped
    assert len(capped) == 10
