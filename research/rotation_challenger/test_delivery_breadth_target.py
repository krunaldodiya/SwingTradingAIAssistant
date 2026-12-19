import json
from pathlib import Path

import delivery_breadth_target as candidate
import pytest
from delivery_breadth_target import restore_breadth
from portfolio_research import daily_downside_weights


@pytest.mark.parametrize("median", [-2.01, -2.0, 1, None])
@pytest.mark.parametrize("weight", [0.05, 0.1])
def test_only_weak_market_scaling_removed(median, weight):
    native = {"B": weight, "A": weight}
    scaled = daily_downside_weights(native, median)
    assert list(restore_breadth(scaled).items()) == list(native.items())


def test_unknown_policy_cannot_receive_full_weights():
    assert restore_breadth({}) == {}
    for case in ({"a": 0.07}, {"a": 0.05, "b": 0.1}, dict.fromkeys(range(11), 0.05)):
        with pytest.raises(ValueError, match="regime"):
            restore_breadth(case)


def test_sizing_evidence_reproduces_comparisons(monkeypatch):
    doc = json.loads(candidate.OUTPUT.read_bytes())
    assert doc["sizing_source"] == candidate.base.audit.checksum(
        Path(candidate.__file__)
    )
    assert doc["period_source"] == candidate.base.audit.checksum(
        Path(candidate.windows.__file__)
    )
    monkeypatch.setattr(candidate.base, "OUTPUT", candidate.OUTPUT)
    assert doc["windows"] == candidate.windows.paired()
    for row in doc["results"]:
        assert row["counts"]["changed"] == 735
        assert not row["conditional_screen"]
        assert not row["primary_dd_pass"]
        assert row["trial_use"]["mean"] > row["baseline_use"]["mean"]
