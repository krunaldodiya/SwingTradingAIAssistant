import json

import pytest
from daily_calibration import audit_saved_accounts, estimate_scores, score_fills
from daily_delivery_fee_evidence import DIRECTORY_NAME


def cohort(i, wins=6):
    return {
        "review_date": f"2021-01-{i:02}",
        "maturity_date": f"2021-02-{i:02}",
        "original_kind": "new_portfolio_company",
        "status": "observed",
        "count": 10,
        "observed_wins": wins,
    }


def test_daily_matured_strictly_before_close():
    rows = [cohort(i) for i in range(1, 11)]
    target = dict(cohort(25, 10), review_date="2021-02-11")
    assert not list(estimate_scores([*rows, dict(target, review_date="2021-02-10")]))
    rows.extend(
        [
            dict(
                cohort(11, 0),
                original_kind="existing_allocation_add",
                maturity_date="2021-02-09",
            ),
            cohort(12, 0),
            target,
        ]
    )
    scores = score_fills(reversed(rows))["scores"]["all"]
    assert scores["scored"] == 10
    assert scores["fixed_loss"] == 0.25
    assert scores["conditional_loss"] == pytest.approx(0.16)
    assert scores["pooled_expected"] == pytest.approx(60 / 110)
    rows[-2]["observed_wins"] = 10
    assert scores == score_fills(rows)["scores"]["all"]


def test_daily_censored_and_invalid():
    row = cohort(1, 0)
    censored = dict(row, status="right_censored", maturity_date=None)
    assert score_fills([censored]) == {
        "unavailable": {"right_censored": 10},
        "observed": 0,
        "scores": {},
    }
    for values in (
        [row, row],
        [dict(row, maturity_date=row["review_date"])],
        [dict(censored, observed_wins=1)],
        [cohort(1, 11)],
    ):
        with pytest.raises(ValueError):
            score_fills(values)


def test_private_fee_audit_rejects_unsafe_or_unmatched_evidence(tmp_path):
    source = tmp_path / "source.json"
    directory = tmp_path / "reports" / DIRECTORY_NAME
    directory.mkdir(parents=True)
    controls = []
    for bps in (25, 50):
        ledger = directory / f"fills-{bps}bps.csv"
        paid = bps / 2
        ledger.write_text(
            "date,side,security_id,allocation,shares,traded_value_inr,original_fee_inr\n"
            f"2026-01-01,BUY,security,5,100,10000,{paid}\n"
        )
        ledger.chmod(0o600)
        controls.append(
            {
                "bps": bps,
                "metrics": {"fees_inr": paid},
                "filled_20_session_company_outcomes": {
                    "cohorts": [dict(cohort(1, 0), count=1)]
                },
            }
        )
    source.write_text(json.dumps({"results": controls}))
    assert len(audit_saved_accounts(source, tmp_path)["results"]) == 2
    ledger.chmod(0o644)
    with pytest.raises(ValueError, match="unsafe"):
        audit_saved_accounts(source, tmp_path)
    ledger.chmod(0o600)
    controls[0]["metrics"]["fees_inr"] = 100
    source.write_text(json.dumps({"results": controls}))
    with pytest.raises(ValueError, match="populations"):
        audit_saved_accounts(source, tmp_path)
    source.write_text(json.dumps({"results": controls[:1]}))
    with pytest.raises(ValueError, match="distinct"):
        audit_saved_accounts(source, tmp_path)
