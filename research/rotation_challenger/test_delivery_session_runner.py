import json
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import delivery_session_runner as runner
import pytest


def test_missing_origin_never_bootstraps(tmp_path):
    with pytest.raises(ValueError, match="environment"):
        runner.report(tmp_path, date(2026, 12, 18), morning=False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("stage", ["morning", "evening"])
def test_private_projection_retry(tmp_path, stage):
    script = (
        Path(__file__).resolve().parents[2] / "scripts/daily_delivery_simulation.sh"
    )
    output = tmp_path / "daily-scan"
    output.mkdir()
    python = tmp_path / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("""#!/bin/sh
printf '{"status":"TEST_ONLY"}'
""")
    python.chmod(0o700)

    def run(mode):
        return subprocess.run(  # noqa: S603 - repository script and isolated test fixture
            [
                "/bin/bash",
                str(script),
                str(tmp_path),
                "2026-12-18",
                stage,
                mode,
                str(tmp_path),
            ],
            check=False,
        ).returncode

    report = output / f"rank-first-simulation-{stage}-2026-12-18.json"
    assert run("project") == 0
    assert report.stat().st_mode & 0o077 == 0
    assert json.loads(report.read_bytes())["status"] == "TEST_ONLY"
    assert run("invalidate") == 0
    assert json.loads(report.read_bytes())["status"] == "BLOCKED"
    assert run("project") == 0
    python.write_text("#!/bin/sh\necho partial\nexit 1\n")
    assert run("project") != 0
    assert json.loads(report.read_bytes())["purchase_count"] is None
    assert list(output.iterdir()) == [report]


def test_blocked_targets_remain_distinct_from_rejected_and_unfunded():
    clear = runner.ledger.planner.CLEAR
    close = {
        "case": {
            "shortlist": list("ABCDE"),
            "action_states": {
                **dict.fromkeys("BCDE", clear),
                "A": "ACTION_COVERAGE_UNVERIFIED",
            },
        },
        "receipt": {
            "targets": list("ABCD"),
            "plan": {
                "additions": [
                    {"symbol": "B", "shares": 3},
                    {"symbol": "C", "shares": 7},
                ]
            },
        },
    }
    morning = {
        "orders": {"0": {"buys": {"C": [7, 120]}}},
        "action_states": {
            **dict.fromkeys("ACDE", clear),
            "B": "KNOWN_ACTION_ON_NEXT_SESSION",
        },
    }
    assert runner._selection(close)["blocked_target_count"] == 1
    result = runner._selection(close, morning)
    assert result["blocked_target_count"] == 2
    assert [r["status"] for r in result["selection"]] == [
        "EVENING_CLEARANCE_BLOCKED",
        "MORNING_CLEARANCE_BLOCKED",
        "SIMULATED_PURCHASE",
        "NO_ADDITION_RESERVED",
        "OUTSIDE_ALLOCATION_TARGETS",
    ]
    assert [r["simulated_shares"] for r in result["selection"]] == [
        None,
        None,
        7,
        None,
        None,
    ]
    morning["orders"]["0"]["buys"]["A"] = [1, 120]
    with pytest.raises(ValueError, match="reservation"):
        runner._selection(close, morning)


def test_prospective_veto_isolated_and_timed(tmp_path, monkeypatch):
    engine = runner.ledger.engine
    day = date(2026, 1, 2)
    target = date(2026, 1, 5)
    stamp = datetime(2026, 1, 2, 12, tzinfo=UTC)
    raw = b'[{"symbol":"OLD","isin":"INE000A01000","exDate":"05-Jan-2026"}]'
    retain = runner.bounded_actions.retain
    with pytest.raises(ValueError):
        retain(tmp_path, target, target, raw, stamp, None)
    retain(tmp_path, target, target, b"[]", stamp, None, prospective=True)
    ids = {"NEW": "INE000A01000", "OTHER": "INE000A01001"}
    assert engine.paper_followup_action_notices(tmp_path, target, target, stamp) == []
    retain(tmp_path, target, target, raw, stamp, None, prospective=True)
    assert not (tmp_path / "strategy-action-evidence").exists()
    assert (
        engine.paper_followup_action_notices(
            tmp_path, target, target, stamp - timedelta(seconds=1)
        )
        == []
    )
    assert engine.paper_daily_action_states(tmp_path, ids, target, stamp) == {
        "NEW": "KNOWN_ACTION_ON_NEXT_SESSION",
        "OTHER": "ACTION_COVERAGE_UNVERIFIED",
    }
    with pytest.raises(ValueError):
        retain(
            tmp_path,
            day,
            target + timedelta(days=2),
            raw,
            stamp,
            None,
            prospective=True,
        )

    def unavailable(root, start, end, *, prospective):
        assert prospective and start == day + timedelta(days=1) and end == target
        raise TimeoutError

    monkeypatch.setattr(runner.bounded_actions, "capture", unavailable)
    assert runner._capture_notices(tmp_path, day, False) == {
        "state": "UNAVAILABLE",
        "coverage_proven": False,
    }


@pytest.mark.parametrize("morning", [True, False])
def test_across_symbols_same_issuer_requires_reconciliation(morning):
    ids = {"A": "INE001A01010", "B": "IN9001A01020", "C": "INE003A01010"}
    prior = {
        "allocations": {
            str(i): {"book": {}, "cash": 1000, "restricted": {}, "deferred": {}}
            for i in (0, 5, 10, 15)
        }
    }
    prior["allocations"]["0"]["book"] = {"A": 10}
    prior["allocations"]["15"]["book"] = {"C": 2}
    orders = {str(i): {"buys": {}, "sells": {}} for i in (0, 5, 10, 15)}
    orders["0"] = {"sells": {"A": 10}, "buys": {"B": [2, 103], "C": [1, 103]}}
    plan = {
        "reductions": [{"symbol": "A", "shares": 10}],
        "additions": [
            {"symbol": s, "shares": q, "maximum_modeled_open_inr": p}
            for s, (q, p) in orders["0"]["buys"].items()
        ],
    }
    close = {
        "case": {
            "phase": 0,
            "symbols": {s: [k, "Industry"] for s, k in ids.items()},
            "closes": dict.fromkeys(ids, 100),
        },
        "receipt": {"plan": plan},
    }
    projected = runner.company_projection(prior, close, orders if morning else None)
    for name in ("A", "B"):
        assert projected["companies"][name]["action"] == "RECONCILE"
        assert projected["companies"][name]["delta"] is None
        assert projected["exposure_at_close"][name] is None
    assert projected["companies"]["C"]["action"] == "ADD"
    assert projected["exposure_at_close"]["C"]["starting_equity_inr"] == 5200
    assert projected["issuer_conflicts"] == [["A", "B"]]
    del orders["0"]["buys"]["B"]
    revised = runner.company_projection(prior, close, orders)
    assert revised["companies"]["A"]["action"] == "EXIT"
    assert not revised["issuer_conflicts"]
    del close["case"]["symbols"]["A"]
    with pytest.raises(ValueError, match="issuer"):
        runner.company_projection(prior, close, orders)


def test_secondary_security_nse_veto_without_upstox(tmp_path, monkeypatch):
    engine = runner.ledger.engine
    target = date(2026, 1, 5)
    stamp = datetime(2026, 1, 2, 12, tzinfo=UTC)
    ids = {"A": "IN9001A01020", "B": "IN9002A01020"}
    monkeypatch.setattr(engine, "paper_forward_actions", lambda *a, **kw: None)
    monkeypatch.setattr(
        engine,
        "paper_followup_action_notices",
        lambda *_: [("notice", [(target, "OLD", ids["A"])])],
    )
    assert engine.paper_daily_action_states(tmp_path, ids, target, stamp) == {
        "A": "KNOWN_ACTION_ON_NEXT_SESSION",
        "B": "ACTION_COVERAGE_UNVERIFIED",
    }
