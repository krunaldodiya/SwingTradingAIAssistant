import json

import delivery_notice_scorecard as report
import pytest


@pytest.fixture
def account():
    return json.loads(
        (report.HERE / "delivery_sideways_exposure_v1.json").read_bytes()
    )["results"][0]["trial"]


def test_calendar_window(account):
    actual = report.score(account)
    assert actual[5] == pytest.approx(15.17886375849)
    assert actual[8] == pytest.approx(10.01058332495)
    assert actual[9] == 4
    account["annual"]["2026"]["last"] = "2026-12-31"
    with pytest.raises(ValueError):
        report.score(account)


@pytest.mark.parametrize(
    "field", ["ending_cash_inr", "marked_holdings_inr", "ending_nav_inr"]
)
def test_unreconciled_year(account, field):
    account["annual_balances"]["2018"][field] += 0.02
    with pytest.raises(ValueError, match="annual balance"):
        report.score(account)


@pytest.mark.parametrize("key", ["win_rate_pct", "cagr", "dd", "sessions"])
def test_metric_drift(account, key):
    account["metrics"][key] += 1
    with pytest.raises(ValueError, match="performance"):
        report.score(account)


def test_selective_default_and_explicit_daily_have_same_measurements(capsys):
    report.main([])
    default = capsys.readouterr().out.splitlines()
    report.main(["--profile", "daily"])
    control = capsys.readouterr().out.splitlines()
    assert "Primary profile selective" in default[0]
    assert "Primary profile daily" in control[0]
    assert len(default[2:-1]) == 12
    assert sorted(default[2:-1]) == sorted(control[2:-1])
    for i, cost in ((2, 0), (8, 25)):
        assert default[i].startswith(f"{cost} | selective | 3 notices |")
        assert control[i].startswith(f"{cost} | daily | 3 notices |")
    assert "14.83% | 46.69% | 26.19%" in default[2]
    assert all(line.endswith("FAIL") for line in default[2:-1])


def test_reject_unknown_profile_and_changed_results(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="unknown research"):
        report.validate("other")
    altered = tmp_path / "changed.json"
    altered.write_text("{}")
    monkeypatch.setattr(report, "SOURCE", altered)
    with pytest.raises(ValueError, match="different research"):
        report.validate()


def test_legacy_report_and_amendment_integrity(tmp_path, monkeypatch, capsys):
    path = tmp_path / "changed.json"
    path.write_bytes(report.AMENDED.read_bytes() + b" ")
    monkeypatch.setattr(report, "AMENDED", path)
    with pytest.raises(ValueError, match="different research"):
        report.main([])
    assert not capsys.readouterr().out
    report.main(["--legacy"])
    rows = capsys.readouterr().out.splitlines()[2:-1]
    assert len(rows) == 8
    assert "revised | 14.76% | 46.76%" in rows[0]
