from datetime import UTC, datetime

import pytest

from swing_trading_ai_assistant.historical_evaluation.probability_measurement import (
    evaluate,
)


def test_calibration_and_immature_outcomes():
    rows = [
        {
            "id": "a",
            "forecast_at": "2024-01-01T00:00:00+00:00",
            "outcome_at": "2024-01-03T00:00:00+00:00",
            "probability": 0.8,
            "outcome": 1,
        },
        {
            "id": "b",
            "forecast_at": "2024-01-01T00:00:00+00:00",
            "outcome_at": "2024-01-04T00:00:00+00:00",
            "probability": 0.2,
            "outcome": 1,
        },
    ]
    result = evaluate(rows, datetime(2024, 1, 3, tzinfo=UTC))
    assert result["scored"] == 1
    assert result["immature"] == 1
    assert result["brier"] == pytest.approx(0.04)
    assert result["bins"][4]["observed_rate"] == 1


def test_rejects_leakage_and_duplicate_ids():
    row = {
        "id": "a",
        "forecast_at": "2024-01-03T00:00:00+00:00",
        "outcome_at": "2024-01-03T00:00:00+00:00",
        "probability": 0.5,
        "outcome": 0,
    }
    with pytest.raises(ValueError):
        evaluate([row], datetime(2024, 2, 1, tzinfo=UTC))
    row["outcome_at"] = "2024-01-04T00:00:00+00:00"
    with pytest.raises(ValueError):
        evaluate([row, row], datetime(2024, 2, 1, tzinfo=UTC))
