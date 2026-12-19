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
