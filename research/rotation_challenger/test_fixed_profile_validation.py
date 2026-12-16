from datetime import date

import pytest

from fixed_profile_validation import score_folds
from swing_trading_ai_assistant.historical_evaluation import (
    shared_strategy,
    walkforward_eval,
)


def test_fixed_profile_is_active_profile():
    assert (
        shared_strategy.PROFILE
        == walkforward_eval.SCHEDULED_PROFILE
        == "swing-growth-v3"
    )
    assert (
        shared_strategy.RULES
        is walkforward_eval.WALKFORWARD_PROFILES[shared_strategy.PROFILE]
    )


def test_folds_preserve_prior_equity_and_validate_length():
    days = [date(2021, 12, 30), date(2021, 12, 31), date(2022, 1, 3)]
    result = score_folds(days, [100, 80, 90, 99])
    assert result[0]["dd"] == pytest.approx(-20)
    assert result[1]["cagr"] == pytest.approx(100 * ((99 / 90) ** 365.25 - 1))
    with pytest.raises(ValueError):
        score_folds(days, [100])
