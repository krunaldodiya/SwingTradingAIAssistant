from collections import Counter

import delivery_notice_supplement as study
import portfolio_research as engine
import pytest


@pytest.mark.parametrize("event", study.EVENTS)
def test_effective_boundary_and_alias(event):
    pub, ex, old, a, new, b, _ = event
    keys = {a: "outgoing", b: "incoming"}
    members = {"outgoing", "keep"}
    stats = Counter()
    for d in (pub, "2016-11-11" if old == "CAIRN" else "2018-09-27"):
        source = {"day": d, "activation": pub, "roster_day": pub}
        assert study.overlay(d, source, members, keys, lambda _: True, stats) == members
    source = {"day": ex, "activation": pub, "roster_day": pub}
    assert study.overlay(ex, source, members, keys, lambda _: True, stats) == {
        "incoming",
        "keep",
    }
    assert stats == {old + "_sessions": 1, old + "_removed": 1, new + "_added": 1}
    assert members == {"outgoing", "keep"}
    assert (
        study.overlay(
            ex, {**source, "roster_day": ex}, members, keys, lambda _: True, stats
        )
        == members
    )


def test_incomplete_or_future_evidence():
    pub, ex, _, a, _, b, _ = study.EVENTS[0]
    source = {"day": ex, "activation": pub, "roster_day": pub}
    stats = Counter()
    assert study.overlay(ex, None, {a}, {a: a}, lambda _: True, stats) == {a}
    assert not study.overlay(ex, source, {a}, {a: a, b: b}, lambda _: False, stats)
    assert stats["CROMPTON_unavailable"] == 1
    with pytest.raises(ValueError, match="future roster"):
        study.overlay(
            ex,
            {**source, "activation": "2016-12-05"},
            {a},
            {a: a},
            lambda _: True,
            stats,
        )


def test_archived_notices_bound_to_receipts(monkeypatch, tmp_path):
    monkeypatch.setattr(study, "COVER", tmp_path / "schedule.json")
    study.COVER.write_text("changed")
    study.COVER.with_name("universe_sources.json").write_text('{"archive_digests":{}}')

    with pytest.raises(ValueError, match="coverage changed"):
        study.verify(engine)
