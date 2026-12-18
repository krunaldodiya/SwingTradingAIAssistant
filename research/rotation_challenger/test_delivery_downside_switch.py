from collections import Counter
from types import SimpleNamespace

import delivery_downside_switch as trial
import pytest


@pytest.mark.parametrize(
    ("old", "new", "choice"),
    [(None, 2, "N"), (1, None, "N"), (1, 2, "H"), (2, 2, "N"), (2, 1, "N")],
)
def test_require_strictly_smaller_losses_in_matching_industry(old, new, choice):
    counts = Counter()
    revised = trial.choose(
        {"H": 3, "X": 4},
        ["N", "Y", "H", "X"],
        {"N": 0.1, "Y": 0.05},
        {"N": "Banks", "H": "Banks"},
        set(),
        {"H": old, "N": new}.get,
        counts,
    )
    assert list(revised.items()) == [(choice, 0.1), ("Y", 0.05)]
    assert counts["possible"] == 1 and counts["kept"] == (choice == "H")
    assert counts["incomplete"] == (old is None or new is None)


def test_no_replacement_for_veto_or_outside_top_twenty():
    for ranking, veto in [
        (["H"], {"H"}),
        (["H"], {"N"}),
        (["other"] * 20 + ["H"], set()),
    ]:
        assert trial.choose(
            {"H": 1},
            ranking,
            {"N": 0.05},
            {"H": "Banks", "N": "Banks"},
            veto,
            None,
            Counter(),
        ) == {"N": 0.05}


def test_downside_excludes_future_and_incomplete_history():
    prices = [100, 90, 99] + [99] * 58 + [1]
    series = SimpleNamespace(
        date_to_idx={i: i for i in range(62)},
        bars=[SimpleNamespace(session=i, close=p) for i, p in enumerate(prices)],
    )
    window = list(range(61))
    assert trial.downside(series, window) == pytest.approx(0.01 / 60)
    series.bars[-1].close = 10000
    assert trial.downside(series, window) == pytest.approx(0.01 / 60)
    assert trial.downside(series, window[:-1]) is None
    series.bars[12].session = 77
    assert trial.downside(series, window) is None


@pytest.mark.parametrize("matches", [True, False])
def test_controls_finish_before_experiment(tmp_path, monkeypatch, matches):
    split = trial.split
    origin = split.OUTPUT
    expected = origin.read_bytes()
    monkeypatch.setattr(trial, "OUTPUT", tmp_path / "new.json")
    monkeypatch.setattr(trial.Path, "home", lambda: tmp_path)
    (tmp_path / ".cache/swing-trading-ai-assistant/tmp").mkdir(parents=True)
    orders = {0: {"breadth": {"A": 0.1}}}
    engine = SimpleNamespace(
        rank_first_order_provenance=lambda *a, **k: (orders, {0: ["A"]})
    )
    monkeypatch.setattr(split, "prepare", lambda *_: ({}, orders))
    calls = []

    def baseline(_):
        calls.append("start")
        split.prepare((engine, ({}, [1])), [])
        split.OUTPUT.write_bytes(expected if matches else b"{}")
        calls.append("finished")

    def run(*args):
        assert origin == split.OUTPUT
        calls.append(args[-2:])
        return {}

    monkeypatch.setattr(split, "main", baseline)
    monkeypatch.setattr(trial, "experiment", run)
    if matches:
        trial.main(tmp_path)
        assert calls == [
            "start",
            "finished",
            (0, False),
            (0, True),
            (25, False),
            (25, True),
        ]
    else:
        with pytest.raises(ValueError, match="reference mismatch"):
            trial.main(tmp_path)
        assert calls == ["start", "finished"]
        assert not trial.OUTPUT.exists()
