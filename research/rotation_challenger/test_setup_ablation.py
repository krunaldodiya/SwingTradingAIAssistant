from datetime import date, timedelta
from types import SimpleNamespace

import setup_ablation


def test_setup_obeys_profile_regime_and_deterministic_rank(monkeypatch):
    days = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(120))
    day = days[-1]
    series = SimpleNamespace(
        date_to_idx={day: 119}, bars=[SimpleNamespace(session=d) for d in days]
    )
    data = {"A": series, "B": series}
    cross = (days, {day: 1}, {day: 1}, {day: 60}, {day: 60})
    monkeypatch.setattr(setup_ablation.w, "regime_for_bar", lambda *a, **k: ("x", True))
    monkeypatch.setattr(setup_ablation.w, "strategy_triggered", lambda *a: True)
    monkeypatch.setattr(setup_ablation.w, "tight_measures", lambda *a: (1, None))
    monkeypatch.setattr(setup_ablation.w, "signal_rs_score", lambda *a: 1)
    assert setup_ablation.breakout_ranking(
        data, cross, 119, {"B", "A"}, "swing-growth-v3"
    ) == ["A", "B"]
    monkeypatch.setattr(
        setup_ablation.w, "regime_for_bar", lambda *a, **k: ("x", False)
    )
    assert (
        setup_ablation.breakout_ranking(data, cross, 119, {"A"}, "swing-growth-v3")
        == []
    )
