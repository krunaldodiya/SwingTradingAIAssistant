import delivery_winner_audit as audit
import pytest


def test_reconstruct_four_parts_and_cross_check_basis():
    rows = [
        {
            "date": str(i),
            "book": [],
            "orders": [],
            "actions": {},
            "transfers": {},
            "nav": 1000000,
        }
        for i in range(5)
    ]
    rows[1]["orders"] = [["0", "A", "I", 2, 50, 1]]
    for r in rows[1:]:
        r["book"] = [["0", "A", "I", 2, 51]]
        r["nav"] += 1
    result = audit.check(rows)
    assert (
        result["reviews"] == 5
        and result["positions"] == 1
        and result["profitable"] == 1
    )
    rows[-1]["nav"] += 0.1
    with pytest.raises(ValueError, match="balance"):
        audit.check(rows)


def test_combined_screen():
    assert audit.qualifies(
        {"cagr": 14, "win_rate_pct": 48, "dd": -27},
        {"cagr": 15, "win_rate_pct": 49, "dd": -25},
    )
    for k, v in [("cagr", 14.9999), ("win_rate_pct", 48.9999), ("dd", -25.0001)]:
        assert not audit.qualifies(
            {"cagr": 14, "win_rate_pct": 48, "dd": -27},
            {"cagr": 15, "win_rate_pct": 49, "dd": -25, k: v},
        )


def test_receipts_bind_each_fill_and_every_daily_balance():
    digest = audit.trial.framework.split.study.research.paper_digest
    rows = [
        {"date": "first", "nav": 999995.0, "orders": [["5", "A", "X", 1, 100, 2]]},
        {"date": "last", "nav": 999997.0, "orders": [["0", "B", "Y", 3, 200, 3]]},
    ]
    control = {
        "nav_sha256": digest([1000000.0, 999995.0, 999997.0]),
        "fills_sha256": digest(
            [
                ["last", "OPEN", "B", "BUY", 3, 200, 3, "0"],
                ["first", "OPEN", "A", "BUY", 1, 100, 2, "5"],
            ]
        ),
    }
    audit.verify_control(control, rows)
    rows[0]["orders"][0][-1] += 0.01
    with pytest.raises(ValueError, match="control"):
        audit.verify_control(control, rows)
    rows[0]["orders"][0][-1] = 2
    rows[0]["nav"] -= 1
    with pytest.raises(ValueError, match="control"):
        audit.verify_control(control, rows)
