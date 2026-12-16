import json
from dataclasses import replace

import pytest
from test_outcomes import evidence, request

from swing_trading_ai_assistant.historical_evaluation import strategy_report
from swing_trading_ai_assistant.historical_evaluation.verified_outcome_journal import (
    retain_outcome,
)


def retained():
    decision = {"session": "2026-07-01", "research_watch": ["RELIANCE"]}
    decision["digest"] = strategy_report.seal(decision)
    return {
        "schema": "strategy-research-decision@v1",
        "probability": None,
        "decision": decision,
        "observed_at": "2026-07-01T12:00:00+00:00",
    }


def test_observed_correction_and_ambiguous_evidence_are_append_only(tmp_path):
    original = retain_outcome(tmp_path, retained(), request(), evidence())
    assert retain_outcome(tmp_path, retained(), request(), evidence()) == original
    corrected = retain_outcome(
        tmp_path, retained(), request(), evidence(exit_text="101")
    )
    ambiguous = retain_outcome(
        tmp_path,
        retained(),
        request(),
        replace(evidence(), raw_corporate_action_in_window=True),
    )
    assert len({original, corrected, ambiguous}) == 3
    states = {
        json.loads(p.read_text())["observation"]["state"]
        for p in tmp_path.glob("*.json")
    }
    assert states == {"OBSERVED", "AMBIGUOUS"}


def test_late_or_unbound_decision_is_rejected(tmp_path):
    late = retained() | {"observed_at": "2026-07-02T10:00:00+00:00"}
    with pytest.raises(ValueError, match="before entry"):
        retain_outcome(tmp_path, late, request(), evidence())
    wrong = retained()
    wrong["decision"]["research_watch"] = ["OTHER"]
    wrong["decision"]["digest"] = strategy_report.seal(
        {k: v for k, v in wrong["decision"].items() if k != "digest"}
    )
    with pytest.raises(ValueError, match="not bound"):
        retain_outcome(tmp_path, wrong, request(), evidence())
