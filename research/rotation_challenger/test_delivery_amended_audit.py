from datetime import date, timedelta

import delivery_amended_audit as amended
import pytest


def test_signal_and_allocation_boundary():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(253)]
    schedule = amended.paper.engine.daily_rank_first_schedule(days)
    account = {
        "daily": [
            [str(d), 100.0 if i < 251 else 105.0, None, None, "sideways"]
            for i, d in enumerate(days)
        ],
        "capital": 100,
        "flags": {str(d): i >= 251 for i, d in enumerate(days)},
        "cases": [{"case": {"phase": schedule[d]}} for d in days[:-1]],
    }
    amended.verify_history(account)
    account["flags"][str(days[250])] = True
    with pytest.raises(ValueError, match="signal drift"):
        amended.verify_history(account)
    account["flags"][str(days[250])] = False
    account["cases"][-1]["case"]["phase"] = schedule[days[-1]]
    with pytest.raises(ValueError, match="changed allocation"):
        amended.verify_history(account)


def test_capture_pin(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    raw = amended.source.OUTPUT.read_bytes()
    path.write_bytes(raw + b" ")
    monkeypatch.setattr(amended.source, "OUTPUT", path)
    with pytest.raises(ValueError, match="changed audit source"):
        next(amended.load())
    path.write_bytes(raw)
    doc = amended.audit.verified_json(path, amended.PIN)
    assert [r["extra"] for r in doc["results"]] == [0, 25]
    assert [r["cases"] for r in doc["results"]] == [2960, 2960]
