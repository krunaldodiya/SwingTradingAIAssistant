import delivery_peer_panel as panel
import pytest


def test_strict_ranking_and_label_timing():
    keys = list("ABCD")
    assert panel.universe(keys, ["A", "C"], ["A", "B"]) == keys
    with pytest.raises(ValueError):
        panel.universe(keys, ["A", "C"], ["A", "D", "B"])
    with pytest.raises(ValueError):
        panel.universe(keys, ["A", "C"], ["A", "X"])
    assert panel.forward([1, 2, 3], 0, "A", None, None, None) == {
        "exit": None,
        "outcomes": {},
    }
