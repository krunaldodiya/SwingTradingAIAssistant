from collections import defaultdict
from datetime import date

import delivery_pair_regimes as study
import pytest


def test_existing_breadth_threshold():
    assert study.labels("rally", 50) == ("rally", "broad", "rally/broad")
    assert study.labels("bear", 49.999) == ("bear", "thin", "bear/thin")
    assert study.labels("unknown", None)[1] == "missing"
    for value in (-1, 101, float("nan")):
        with pytest.raises(ValueError, match="breadth"):
            study.labels("sideways", value)


def test_classify_at_decision_close(monkeypatch):
    day = date(2020, 12, 30)
    exit_day = date(2021, 2, 1)
    conditions = {day: ("bear",), exit_day: ("rally",)}
    breadth = {day: 25, exit_day: 90}

    def replay(*args):
        groups = defaultdict(list)
        study.pairs.collect(groups, day, [day, exit_day], 0, 1)
        return {key for key in groups if key.startswith("market/")}

    monkeypatch.setattr(study, "BASE", replay)

    def run():
        return study.evaluate(
            None, ((None, (None, None, None, None, breadth)), None, None, conditions)
        )

    expected = {"market/2016-2025/" + tag for tag in ("bear", "thin", "bear/thin")}
    assert run() == expected
    del conditions[exit_day], breadth[exit_day]
    assert run() == expected
    assert study.pairs.collect is study.COLLECT
