import json
from pathlib import Path
from types import SimpleNamespace

import delivery_peer_drawdown as study
from delivery_exposure_windows import windows


def test_prefix_and_peak_before_trough():
    prices = [100, 120, 90] + [110] * 58 + [10]
    s = SimpleNamespace(
        bars=[SimpleNamespace(session=i, close=p) for i, p in enumerate(prices)],
        date_to_idx={i: i for i in range(62)},
    )
    assert study.loss(s, list(range(61))) == 0.25
    assert study.loss(s, list(range(60))) is None
    s.bars[-1].close = 1000
    assert study.loss(s, list(range(61))) == 0.25
    s.bars[40].session = 39
    assert study.loss(s, list(range(61))) is None


def test_slot_identity_and_incomplete_peers():
    ranks = list("ABCDEFG")
    native = {"A": 0.05, "B": 0.05, "C": 0.05}
    industries = dict(
        zip(ranks, ["X", "Y", "X", "X", "Y", "Unknown", "Unknown"], strict=True)
    )
    scores = dict(zip(ranks, [0.2, 0.3, 0.1, 0.15, None, 0.02, 0.01], strict=True))
    assert list(study.select(ranks, native, industries, scores)) == ["D", "B", "C"]
    scores["D"] = 0.2
    assert study.select(ranks, native, industries, scores) == native
    scores["E"] = 0.1
    assert list(study.select(ranks, native, industries, scores)) == ["A", "E", "C"]


def test_unknown_and_lower_ranks_untouched():
    ranks = list(range(21))
    labels = dict.fromkeys(ranks, "Unknown")
    assert study.select(ranks, {0: 0.1}, labels, {0: 0.3, 1: 0.1}) == {0: 0.1}
    labels[0] = labels[20] = "X"
    assert study.select(ranks, {0: 0.1}, labels, {0: 0.3, 20: 0.1}) == {0: 0.1}


def test_multi_slot_priorities_and_known_labels():
    rank = list("ABCDEF")
    labels = dict.fromkeys(rank, "X")
    target = {"A": 0.1, "B": 0.1}
    scores = {"A": 0.3, "B": 0.25, "C": 0.1, "D": 0.08, "E": 0.2, "F": 0.4}
    assert list(study.select(rank, target, labels, scores)) == ["C", "D"]
    del scores["F"]
    assert study.select(rank, target, labels, scores) == target


def test_saved_trial_against_corrected_controls():
    receipt = json.loads(study.OUTPUT.read_bytes())
    ref = study.framework.split.OUTPUT
    assert receipt["runner"] == study.checksum(Path(study.__file__))
    assert receipt["source"] == study.checksum(ref)
    controls = [
        r["account"]
        for r in json.loads(ref.read_bytes())["results"]
        if r["account"]["cohort"] == "bear_hold"
    ]
    assert [c["extra_round_trip_bps"] for c in controls] == [0, 25]
    for control, record in zip(controls, receipt["results"], strict=True):
        trial = record["account"]
        assert trial["status"] == "VERIFIED"
        assert (
            record["counts"]["reviews"]
            == trial["metrics"]["sessions"]
            == control["metrics"]["sessions"]
        )
        for key in ("cohort", "extra_round_trip_bps", "cap_fraction"):
            assert trial[key] == control[key]
        assert trial["metrics"]["dd"] < -30
        assert all(
            trial["metrics"][k] < control["metrics"][k] - 1
            for k in ("dd", "cagr", "win_rate_pct")
        )
        assert all(
            t < b
            for t, b in zip(
                windows(trial)["rolling_five"],
                windows(control)["rolling_five"],
                strict=True,
            )
        )
