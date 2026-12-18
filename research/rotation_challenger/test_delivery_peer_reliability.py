from datetime import date

import delivery_peer_reliability as study
import pytest


def fixture():
    days = [date(year, 1, 2) for year in range(2015, 2027)]
    curves = {
        (fee, arm): [100 + i for i in range(13)]
        for fee in (0, 25)
        for arm in ("peer", "native")
    }
    accounts = {
        key: {
            "nav_sha256": study.peer.study.research.paper_digest(curve),
            "metrics": {
                "annual_return_pct": {
                    str(d.year): 100 * (curve[i + 1] / curve[i] - 1)
                    for i, d in enumerate(days)
                }
            },
        }
        for key, curve in curves.items()
    }
    return (
        days,
        curves,
        accounts,
        {d: ("bear" if d.year == 2015 else "rally",) for d in days},
    )


def test_windows_carry_prior_nav_and_exclude_partial_year(monkeypatch):
    monkeypatch.setattr(
        study.peer.study.research,
        "paired_retry_block_intervals",
        lambda paths, _: paths[0, "peer"],
    )
    result = study.sensitivity(*fixture())
    periods = result["periods"]
    assert periods["benchmark"]["intervals"] == list(range(101, 112))
    assert periods["complete"]["intervals"] == list(range(100, 112))
    assert periods["full"]["intervals"] == list(range(100, 113))
    assert periods["benchmark"]["episodes"] == {"bear": 1, "rally": 1}


def test_mismatched_annual_receipt_rejected():
    days, curves, accounts, regimes = fixture()
    accounts[0, "peer"]["metrics"]["annual_return_pct"]["2018"] = 5
    with pytest.raises(ValueError, match="annual mismatch"):
        study.sensitivity(days, curves, accounts, regimes)
