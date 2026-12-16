import pytest

from return_quality import summarize


def test_recovery_and_unfinished_underwater():
    result = summarize([100, 80, 90, 100, 90])
    assert result["underwater_pct"] == 75
    assert result["longest_underwater_sessions"] == 2
    assert result["longest_completed_recovery_sessions"] == 3
    assert result["current_underwater_sessions"] == 1
    assert result["worst_252_session_return_pct"] is None
    with pytest.raises(ValueError):
        summarize([100, 0])
