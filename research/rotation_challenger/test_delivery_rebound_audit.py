import json
from copy import deepcopy

import delivery_rebound_audit as audit
import pytest


def account():
    return json.loads(audit.study.peer.OUTPUT.read_bytes())["results"][0]["account"]


def test_recompute_balances_and_dates():
    a = account()
    assert len(audit.verify(a, 0)["rolling_five"]) == 6
    for obj, key in [
        ("annual_balances", "ending_nav_inr"),
        ("annual", "period_return_pct"),
    ]:
        changed = deepcopy(a)
        changed[obj]["2015"][key] += 1
        with pytest.raises(ValueError):
            audit.verify(changed, 0)
    with pytest.raises(ValueError):
        audit.verify(a, 25)


def test_different_period_and_partial_risk_gain():
    a = account()
    trial = deepcopy(a)
    trial["annual"]["2021"]["first"] = "2021-01-25"
    with pytest.raises(ValueError):
        audit.compare(a, trial, 0)
    assert audit.gates(1, 1, 1, 25) == {"risk_gain": True, "joint": True}
    assert audit.gates(0, 0, 1, 25) == {"risk_gain": True, "joint": False}
    assert not audit.gates(1, 1, 1, 25.00001)["joint"]
    assert not audit.gates(0.99999, 1, 0, 24)["joint"]
