from datetime import date, timedelta

import delivery_selective_preview as study
import delivery_selective_signal_audit as audit
import pytest
from test_delivery_paper_preview import sealed_case


def fixture(n=252, extra=0):
    case = sealed_case()
    case.update(extra_bps=extra, median_pct=0, breadth_pct=40, target_pct=50)
    days = [
        str(date.fromisoformat(case["session"]) - timedelta(days=i))
        for i in reversed(range(n))
    ]
    rows = [[d, 100, 0, 0, "sideways"] for d in days]
    rows[-1][1] = 110
    ref = {
        "profile": study.daily.RETENTION,
        "extra": extra,
        "capital": 100,
        "daily": rows,
    }
    return case, study.Preview(ref, days)


@pytest.mark.parametrize("extra", [0, 25])
def test_selective_after_warmup_and_morning_veto(extra):
    case, model = fixture(extra=extra)
    original = study.daily.evening(case, profile=study.daily.RETENTION)
    receipt = model.evening(case)
    assert receipt["resized"] and receipt["targets"] == original["targets"]
    buys = receipt["plan"]["additions"]
    assert buys[0]["shares"] > original["plan"]["additions"][0]["shares"]
    states = case["action_states"].copy()
    del states["A"]
    result = model.project(receipt, case, states)
    assert result["additions"] == buys[1:]
    assert result["cash_reserved_inr"] == buys[1]["maximum_reserved_inr"]
    model.reference["daily"][10][1] += 0.01
    with pytest.raises(ValueError, match="mismatch"):
        model.project(receipt, case, states)


def test_selective_keeps_original_sizing_during_warmup_or_calm():
    for n in (1, 251, 252):
        case, model = fixture(n)
        if n == 252:
            model.reference["daily"][-1][1] = 100
        receipt = model.evening(case)
        assert not receipt["eligible"]
        assert (
            receipt["plan"]
            == study.daily.evening(case, profile=study.daily.RETENTION)["plan"]
        )


def test_selective_rejects_incomplete_or_mixed_history():
    case, model = fixture()
    for change in (
        {"extra": 25},
        {"profile": study.PROFILE},
        {"daily": model.reference["daily"][1:]},
        {"capital": 0},
    ):
        with pytest.raises(ValueError, match="reference"):
            study.Preview({**model.reference, **change}, model.calendar).evening(case)
    with pytest.raises(ValueError, match="regime"):
        model.evening({**case, "median_pct": 3})
    model.reference["daily"][-1][0] = case["following"]
    with pytest.raises(ValueError, match="reference"):
        model.evening(case)


def test_preserve_reductions_and_block_overnight_without_redistributing():
    case, model = fixture()
    case["symbols"]["C"] = ("INE003A01010", "other")
    case["holdings"]["C"] = 80
    case["closes"]["C"] = 200
    case["action_states"]["C"] = study.CLEAR
    receipt = model.evening(case)
    plan = receipt["plan"]
    assert plan["reductions"] == [{"symbol": "C", "shares": 80}]
    changed = case["action_states"].copy()
    del changed["C"]
    view = model.project(receipt, case, changed)
    assert view["reductions"] == [] and view["additions"] == plan["additions"]
    plan["additions"][0]["shares"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        model.project(receipt, case, changed)


def test_no_lookahead_and_roll_at_253():
    case, model = fixture(253)
    ref = model.reference
    ref["daily"][0][1] = 98
    prior = audit.window(ref, 252)
    current = audit.window(ref, 253)
    assert prior["capital"] == 100 and current["capital"] == 98
    assert prior["daily"][-1][0] != case["session"]
    before = study.digest(prior)
    ref["daily"][-1][1] = 400
    assert study.digest(audit.window(ref, 252)) == before
    with pytest.raises(ValueError, match="unknown session"):
        audit.window(ref, 254)


@pytest.mark.parametrize("median", [-3, 3])
def test_elevated_outside_sideways_uses_native_plan(median):
    case, model = fixture()
    case["median_pct"] = median
    model.reference["daily"][-1][4] = "bear" if median < 0 else "rally"
    assert (
        model.evening(case)["plan"]
        == study.daily.evening(case, profile=study.daily.RETENTION)["plan"]
    )
