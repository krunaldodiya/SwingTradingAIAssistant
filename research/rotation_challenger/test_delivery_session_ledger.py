from datetime import timedelta
from types import SimpleNamespace as Row

import delivery_session_ledger as ledger
import pytest
from test_practical_gates import (  # noqa: F401
    default_ranked_weekend,
    forward_handoff,
    native_daily_paper,
)


@pytest.mark.parametrize("late", [False, True])
def test_retry_and_conflicting_archive(default_ranked_weekend, monkeypatch, late):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    directory = root / "simulation-test"
    directory.mkdir(mode=0o700)
    clock = fx.case.clock
    r = ledger.engine
    books = {
        str(i): {"book": {}, "cash": 10000, "deferred": {}, "restricted": {}}
        for i in ledger.PHASES
    }
    _, link = ledger.publish(
        directory, fx.friday, {"allocations": books, "cash_profile": 0}, clock.current
    )
    clock.current = fx.monday_open - timedelta(minutes=5)
    orders = {str(i): {"sells": {}, "buys": {}} for i in ledger.PHASES}
    orders["0"]["buys"]["A"] = [5, 100.0]
    plan = r.seal_paper_daily_row(
        "open-plan",
        fx.monday,
        clock.current,
        previous_receipt=link,
        previous_session=str(fx.friday),
        opening=fx.monday_open.isoformat(),
        cash_profile=0,
        orders=orders,
        events={
            k: {}
            for k in ("actions", "locks", "blocked", "announced", "transfers", "bonus")
        },
        ids={"A": "INE001A01010"},
        prior_value={"A": 1000000},
    )
    if late:
        clock.current = fx.monday_open
    r.retain_immutable_paper_record(
        directory / f"open-plan-{fx.monday}.json", plan, lambda p: None
    )
    clock.current = fx.monday_open + timedelta(hours=8)
    archive = Row(
        sha256="d" * 64,
        invalid_keys=set(),
        rows=[Row(symbol="A", isin="INE001A01010", open=95.0, volume=100, series="EQ")],
    )
    monkeypatch.setattr(
        r,
        "paper_followup_archive",
        lambda *a: {"state": "PRICE_VERIFIED", "archive": archive},
    )

    def run(prior=fx.friday):
        return ledger.advance(root, directory, prior, fx.monday)

    path = directory / f"simulation-{fx.monday}.json"
    if late:
        with pytest.raises(ValueError, match="late"):
            run()
        assert not path.exists()
        return
    with pytest.raises(ValueError, match="nonadjacent"):
        run(fx.friday - timedelta(days=1))
    result = run()
    assert result[0]["allocations"]["0"]["book"] == {"A": 5}
    first = path.read_bytes()
    clock.current += timedelta(minutes=1)
    assert run() == result
    archive.sha256 = "e" * 64
    with pytest.raises(ValueError, match="conflicting"):
        run()
    assert path.read_bytes() == first
