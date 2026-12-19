import json
from datetime import date

import delivery_april_replay as replay
import pytest

DAYS = list(
    map(date.fromisoformat, ["2021-04-28", "2021-04-29", "2021-04-30", "2021-05-03"])
)
WINDOW = {"first": "2021-04-29", "last": "2021-04-30"}


def test_exclude_pre_effective_decision_and_count_final_next_open():
    ids = {"alias": "INE824B01021", "X": "INE539A01019", "new": "INE483S01020"}
    fills = [
        (DAYS[1], 0, "alias", "BUY"),
        (DAYS[2], 0, "alias", "SELL"),
        (DAYS[2], 0, "X", "BUY"),
        (DAYS[3], 0, "alias", "BUY"),
        (DAYS[3], 0, "new", "BUY"),
    ]
    assert replay.purchases(DAYS, fills, ids, **WINDOW) == {"TATASTLBSL": 1, "GHCL": 1}


def test_replay_rejects_changed_prior_or_later_shortlist():
    prior = [["A", "B"]] * 4
    current = prior.copy()
    current[1] = ["B", "A"]
    assert replay.differences(DAYS, prior, current, WINDOW) == [WINDOW["first"]]
    for index in (0, 3):
        altered = current.copy()
        altered[index] = ["C"]
        with pytest.raises(ValueError, match="outside"):
            replay.differences(DAYS, prior, altered, WINDOW)
    with pytest.raises(ValueError):
        replay.differences(DAYS, prior, current[:-1], WINDOW)


@pytest.mark.parametrize(
    ("field", "changed"),
    [("first", "2021-04-22"), ("last", "2021-06-02"), ("affected_sessions", 24)],
)
def test_preserving_notice_and_runner_cannot_change_window(tmp_path, field, changed):

    evidence = replay.verified_json(replay.april.OUTPUT, replay.EVIDENCE)
    evidence[field] = changed
    altered = tmp_path / "altered.json"
    altered.write_text(json.dumps(evidence, indent=2) + "\n")
    with pytest.raises(ValueError, match="changed replay evidence"):
        replay.verified_json(altered, replay.EVIDENCE)
