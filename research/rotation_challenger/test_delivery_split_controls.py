import json
from datetime import date
from types import SimpleNamespace

import delivery_split_controls as controls
import pytest


def example():
    case = next(
        r
        for r in json.loads(controls.AUDIT.read_bytes())["cases"]
        if r["eq_ticker"] == "JSWSTEEL"
    )
    old, ex, new = case["quotes"]

    def series(rows):
        return SimpleNamespace(
            date_to_idx={
                date.fromisoformat(q["session"]): i for i, q in enumerate(rows)
            },
            bars=[SimpleNamespace(close=float(q["close"])) for q in rows],
        )

    raw = {"old": series([old, ex]), "new": series([new])}
    ids = {"old": old["isin"], "new": new["isin"]}
    return (raw,), tuple({} for _ in range(10)), ids, [case]


def test_preserve_reference_and_reject_reapplication():
    panel, inputs, ids, cases = example()
    result, changes, records = controls.adjust(panel, inputs, ids, cases)
    ex = date(2017, 1, 4)
    after = date(2017, 1, 5)
    assert result[0] == {ex: {"old": 10}}
    assert result[1] == {ex: {"old", "new"}, after: {"old", "new"}}
    assert result[6] == {after: {"old": "new"}}
    assert changes == {"old": ex}
    assert records["JSWSTEEL"]["status"] == "bridged"
    assert not any(inputs)
    with pytest.raises(ValueError, match="duplicate"):
        controls.adjust(panel, result, ids, cases)
    panel[0]["new"].bars[0].close += 1
    with pytest.raises(ValueError, match="price differs"):
        controls.adjust(panel, inputs, ids, cases)


def test_missing_or_disputed_successor_never_transferred():
    panel, inputs, ids, cases = example()
    result, _, records = controls.adjust(panel, inputs, {"old": ids["old"]}, cases)
    assert (
        not result[6] and records["JSWSTEEL"]["status"] == "feature_only_no_successor"
    )
    cases[0]["status"] = "identity_review"
    result, changes, _ = controls.adjust(panel, inputs, ids, cases)
    assert not changes and result == inputs


def test_holdings_include_prior_adjustments_and_separate_boundary():
    _, _, ids, cases = example()
    fills = [
        (date(2016, 11, 1), "OPEN", "old", "BUY", 5, 1, 0, "0"),
        (date(2017, 1, 3), "OPEN", "old", "SELL", 7, 1, 0, "0"),
        (date(2017, 1, 4), "OPEN", "old", "SELL", 3, 1, 0, "0"),
    ]
    result = controls.activity(fills, ids, cases, {date(2016, 12, 1): {"old": 2}}, {})
    assert result["JSWSTEEL"] == {
        "prior_units": 3,
        "orders_before": 2,
        "boundary_fills": 1,
    }


def test_parallel_decisions_never_append_to_saved_review_counts():
    pending = []
    changed = []

    def native(enabled, log):
        def review(day):
            if enabled:
                log.append(day)

        return review

    factory = controls.paired_reviews(native, pending)
    saved = factory(True, changed)
    with pytest.raises(ValueError, match="review sequence"):
        factory(True, changed)
    trial = pending.pop()
    saved("A")
    trial("A")
    trial("B")
    assert changed == ["A"]
