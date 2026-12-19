import json
from copy import deepcopy

import delivery_selective_order_audit as audit
import pytest
from test_delivery_selective_preview import fixture


def setup_case(extra):
    case, model = fixture(extra=extra)
    case["holdings"]["C"] = 10
    case["closes"]["C"] = 100
    case["symbols"]["C"] = ("INE003A01010", "other")
    case["action_states"]["C"] = audit.preview.CLEAR
    plan = model.evening(case)["plan"]
    return {
        "case": case,
        "stress": "0.00125" if extra else "0",
        "sales": [["C", 10]],
        "buys": [
            [r["symbol"], [r["shares"], r["maximum_modeled_open_inr"]]]
            for r in plan["additions"]
        ],
        "weights": [["A", 0.1], ["B", 0.1]],
    }, model


@pytest.mark.parametrize("extra", [0, 25])
def test_compare_overnight_and_sales(extra):
    row, model = setup_case(extra)
    result = audit.check(row, model, True)
    assert result["resized"] == result["sale_vetoes"] == result["buy_vetoes"] == 1
    assert result["buys"] == 2 and result["sales"] == 1


def test_reject_changed_planner_result():
    row, model = setup_case(0)
    for change in (
        {"sales": [["C", 9]]},
        {"buys": row["buys"][::-1]},
        {"weights": [["A", 0.05], ["B", 0.05]]},
        {"stress": "0.00125"},
    ):
        with pytest.raises(ValueError):
            audit.check({**row, **change}, model, True)
    with pytest.raises(ValueError, match="target"):
        audit.check(row, model, False)
    altered = deepcopy(row)
    altered["buys"][0][1][0] += 1
    with pytest.raises(ValueError, match="order"):
        audit.check(altered, model, True)


def test_confirmation_cash_bound():
    row, _ = setup_case(0)
    buys, sales = audit.expected(row)
    with pytest.raises(ValueError, match="cash"):
        audit.confirm(
            {
                "additions": buys,
                "reductions": [{"symbol": "C", "shares": 10}],
                "cash_reserved_inr": sum(x["maximum_reserved_inr"] for x in buys)
                + 0.01,
            },
            buys,
            sales,
        )


def test_no_reference_drift():
    account = {
        "status": "VERIFIED",
        "metrics": {},
        "nav_sha256": "n",
        "fills_sha256": "f",
        "annual_balances": {},
    }
    audit.capture.matched(account, account)
    with pytest.raises(ValueError, match="changed"):
        audit.capture.matched({**account, "fills_sha256": "other"}, account)


def test_capture_verifies_each_transition_and_terminal():
    days = ["2026-12-10", "2026-12-11", "2026-12-14"]
    daily = [[d] for d in days]
    flags = dict.fromkeys(days, False)
    cases = [
        {"case": {"session": a, "following": b}}
        for a, b in zip(days[:-1], days[1:], strict=True)
    ]
    stats = {"reviews": 3, "changed": 0}
    ref = {"selective_counts": stats.copy()}
    note = {"results": {"captured": 2, "terminal": 1}}
    verify = audit.capture.validate_capture
    verify(daily, flags, cases, stats, ref, note)
    with pytest.raises(ValueError, match="case count"):
        verify(daily, flags, cases[:-1], stats, ref, note)
    grouped = cases[::-1]
    verify(daily, flags, grouped, stats, ref, note)
    assert grouped == cases
    with pytest.raises(ValueError, match="plan calendar"):
        verify(daily, flags, [cases[0], cases[0]], stats, ref, note)
    with pytest.raises(ValueError, match="Daily calendar"):
        verify(daily[::-1], flags, cases, stats, ref, note)
    with pytest.raises(ValueError, match="missing plans"):
        verify(daily, flags, cases, stats, ref, {"results": {"captured": 3}})
    with pytest.raises(ValueError, match="selective counts"):
        verify(daily, flags, cases, {"reviews": 3}, ref, note)
    cases[0]["case"]["following"] = days[-1]
    with pytest.raises(ValueError, match="plan calendar"):
        verify(daily, flags, cases, stats, ref, note)


@pytest.mark.parametrize("symbol", ["A", "C"])
def test_veto_cannot_leave_a_recommendation_or_change_other_decisions(symbol):
    row, model = setup_case(0)
    case = row["case"]
    receipt = model.evening(case)
    states = case["action_states"].copy()
    original = model.project(receipt, case, states)
    del states[symbol]
    revised = model.project(receipt, case, states)
    buys, sales = audit.expected(row)
    sales.pop(symbol, None)
    buys = [r for r in buys if r["symbol"] != symbol]
    audit.confirm_veto(original, revised, symbol, buys, sales)
    for affected in (symbol, "B"):
        altered = deepcopy(revised)
        target = next(r for r in altered["decisions"] if r["symbol"] == affected)
        target["share_delta"] = 999
        with pytest.raises(ValueError, match="veto"):
            audit.confirm_veto(original, altered, symbol, buys, sales)


def test_correct_delta_with_wrong_action_or_duplicate_is_rejected():
    row, model = setup_case(0)
    case = row["case"]
    receipt = model.evening(case)
    result = model.project(receipt, case, case["action_states"])
    deltas = {s: q for s, (q, _) in row["buys"]}
    deltas["C"] = -10
    audit.verify_decisions(case, result, deltas)
    changed = deepcopy(result)
    changed["decisions"][0]["action"] = "ADD"
    with pytest.raises(ValueError, match="allocation decision"):
        audit.verify_decisions(case, changed, deltas)
    result["decisions"].append(result["decisions"][0])
    with pytest.raises(ValueError, match="coverage"):
        audit.verify_decisions(case, result, deltas)


def test_opening_cash_matches_summed_allocations_without_rounding_daily_values():
    daily = [["2015-01-01", 1_000_000.0]]
    expected = audit.preview.digest([sum([250_000.0] * 4), 1_000_000.0])
    assert audit.nav_digest(1_000_000, daily) == expected
    assert audit.nav_digest(1_000_000.0, daily) == expected
    for bad in ("1000000", 999_999.99, True):
        with pytest.raises(ValueError, match="capital"):
            audit.nav_digest(bad, daily)
    daily[0][1] += 0.001
    assert audit.nav_digest(1_000_000, daily) != expected


def test_manifest_substitution_rejected_before_reading_private_cases(
    tmp_path, monkeypatch
):
    manifest = audit.verified_json(audit.capture.OUTPUT, audit.MANIFEST)
    manifest["results"][0]["private"] = "0" * 64
    altered = tmp_path / "inventory.json"
    altered.write_text(json.dumps(manifest, indent=2) + "\n")
    monkeypatch.setattr(audit.capture, "OUTPUT", altered)
    monkeypatch.setattr(audit.capture, "PRIVATE", tmp_path / "absent")
    with pytest.raises(ValueError, match="changed audit source"):
        audit.calculate()


def test_checked_bytes_are_parsed_once(tmp_path, monkeypatch):
    path = tmp_path / "case.json"
    path.write_bytes(b'{"shares": 2}')
    digest = audit.checksum(path)
    reads = iter([path.read_bytes(), b'{"shares": 3}'])
    monkeypatch.setattr(type(path), "read_bytes", lambda _: next(reads))
    assert audit.verified_json(path, digest) == {"shares": 2}
    with pytest.raises(ValueError, match="changed audit source"):
        audit.verified_json(path, digest)
