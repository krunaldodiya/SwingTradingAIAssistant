from datetime import date, timedelta

import pytest
from link_daily_outcomes import link

from swing_trading_ai_assistant.historical_evaluation.strategy_report import seal


def test_decision_link_is_pending_until_fifth_session_and_validates_digest():
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(6)]
    snapshot = {"session": str(sessions[0]), "research_watch": ["ABC"]}
    snapshot["digest"] = seal(snapshot)
    bars = {"ABC": dict.fromkeys(sessions[1:], (100, 105))}
    assert link(snapshot, sessions, bars, sessions[4])[0]["status"] == "PENDING"
    outcome = link(snapshot, sessions, bars, sessions[5])[0]
    assert outcome["return_pct"] == pytest.approx(5)
    assert outcome["probability"] is None
    snapshot["research_watch"] = ["DEF"]
    with pytest.raises(ValueError):
        link(snapshot, sessions, bars, sessions[5])
