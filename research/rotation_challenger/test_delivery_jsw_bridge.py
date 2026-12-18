from types import SimpleNamespace

import delivery_jsw_bridge as trial
import pytest


def test_bridge_preserves_control_and_rejects_a_second_booking():
    old, new, split, change = trial.OLD, "JSWSTEEL", trial.EX, trial.CHANGE
    raw = {
        old: SimpleNamespace(date_to_idx={split: 0}),
        new: SimpleNamespace(date_to_idx={change: 0}),
    }
    actions = {split: {old: 10}}
    inputs = (actions, {change: {"X"}}, None, None, None, None, {change: {"A": "B"}})
    args = (None, (raw,), *([None] * 7), inputs, {old: trial.OLD, new: trial.NEW})
    shifted = trial.bridge(args)
    assert shifted[9][0] == actions
    assert shifted[9][1] == {split: {old, new}, change: {"X", old, new}}
    assert shifted[9][6] == {change: {"A": "B", old: new}}
    assert inputs[6] == {change: {"A": "B"}} and inputs[1] == {change: {"X"}}
    with pytest.raises(ValueError, match="duplicate transfer"):
        trial.bridge(shifted)
    actions[change] = {new: 10}
    with pytest.raises(ValueError, match="booked"):
        trial.bridge(args)
    actions.clear()
    assert trial.bridge(args)[9][0] == {split: {old: 10}}
    assert actions == {}
    raw[new].date_to_idx[split] = 0
    with pytest.raises(ValueError, match="identity dates"):
        trial.bridge(args)
