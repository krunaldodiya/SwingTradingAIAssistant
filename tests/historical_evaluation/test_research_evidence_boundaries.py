"""Exercise historical evidence interfaces without network or credentials."""

import hashlib
import io
import json
import sys
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock

import pytest

from swing_trading_ai_assistant.historical_evaluation import bounded_actions as actions
from swing_trading_ai_assistant.historical_evaluation import fresh_universe as universe
from swing_trading_ai_assistant.historical_evaluation import (
    probability_measurement as probability,
)

DAY = date(2024, 1, 2)
STAMP = datetime(2024, 1, 3, tzinfo=UTC)


def response(monkeypatch, url, data, status=200):
    stream = io.BytesIO(data)
    stream.geturl = lambda: url
    stream.status = status
    stream.headers = {"Date": "Wed, 03 Jan 2024 00:00:00 GMT"}
    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: stream)


def test_capture_rejects_redirect_and_ambiguous_dates(tmp_path, monkeypatch):
    url = actions.request_url(DAY, DAY)
    for endpoint, status in [(url, 503), (url + "/elsewhere", 200)]:
        response(monkeypatch, endpoint, b"[]", status)
        with pytest.raises(ValueError, match="unexpected"):
            actions.capture(tmp_path, DAY, DAY)
    response(monkeypatch, url, b'[{"symbol":"ABC","exDate":"02-01-2024"}]')
    result = actions.capture(tmp_path, DAY, DAY)
    assert result["rows"][0]["symbol"] == "ABC"
    assert result["manifest"]["row_count"] == 1
    for body in (
        b"",
        b"{}",
        b"[1]",
        b"[{}]",
        b'[{"symbol":"ABC","exDate":"01/02/24"}]',
    ):
        with pytest.raises(ValueError):
            actions.retain(tmp_path, DAY, DAY, body, STAMP, None)


def test_reject_action_window_time_and_conflict(tmp_path):
    for end in (DAY - timedelta(days=1), DAY + timedelta(days=32)):
        with pytest.raises(ValueError, match="window"):
            actions.request_url(DAY, end)
    with pytest.raises(ValueError, match="timestamp"):
        actions.retain(tmp_path, DAY, DAY, b"[]", STAMP - timedelta(days=2), None)
    evidence = actions.retain(tmp_path, DAY, DAY, b"[]", STAMP, None)
    path = tmp_path / "strategy-action-evidence" / (evidence["identity"] + ".json")
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="conflicting"):
        actions.retain(tmp_path, DAY, DAY, b"[]", STAMP, None)
    assert path.read_bytes() == b"changed"


def test_same_session_capture_rejects_substitution(tmp_path):
    rows = "Symbol,ISIN Code,Series,Industry\n" + "".join(
        f"DUMMY{i},DUM{i:09d},EQ,Unknown\n" for i in range(500)
    )
    raw = rows.encode()
    with pytest.raises(ValueError, match="session"):
        universe.capture_nifty500(tmp_path, DAY, raw, STAMP)
    identity = universe.capture_nifty500(tmp_path, STAMP.date(), raw, STAMP)
    assert universe.capture_nifty500(tmp_path, STAMP.date(), raw, STAMP) == identity
    members, _, path = universe.read_nifty500(tmp_path, day=STAMP.date())
    assert not any(map(universe.is_supported_eq, members.values()))
    record = next((path.parent / "same-session-nifty500").glob("*.json"))
    record.write_bytes(b"{}")
    with pytest.raises(ValueError, match="identity"):
        universe.read_nifty500(tmp_path)
    with pytest.raises(ValueError, match="conflicting"):
        universe.capture_nifty500(tmp_path, STAMP.date(), raw, STAMP)
    for reader in (universe.nifty500_rows, universe.pairs):
        with pytest.raises(ValueError):
            reader(b"Symbol,ISIN Code,Series,Industry\nABC,BAD,EQ,IT\n")


def test_universe_cli_limits_and_default(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        sys, "argv", ["capture", "--storage-root", str(tmp_path), "--session", str(DAY)]
    )
    save = Mock(return_value="verified")
    monkeypatch.setattr(universe, "capture_nifty500", save)
    for url, data in (
        (universe.URL, b"other"),
        (universe.NIFTY500_URL, b"x" * 1_000_001),
    ):
        response(monkeypatch, url, data)
        with pytest.raises(ValueError):
            universe.main()
    save.assert_not_called()
    response(monkeypatch, universe.NIFTY500_URL, b"csv")
    universe.main()
    assert save.call_args.args[:3] == (tmp_path, DAY, b"csv")
    assert capsys.readouterr().out.strip() == "verified"


def test_calibration_cli_binds_input_and_cutoff(tmp_path, monkeypatch, capsys):
    path = tmp_path / "forecasts.json"
    row = {
        "id": "A",
        "forecast_at": "2024-01-01T12:00:00Z",
        "outcome_at": STAMP.isoformat(),
        "probability": 0.8,
        "outcome": 1,
    }
    raw = json.dumps(
        [row, {**row, "id": "B", "outcome_at": "2024-01-04T00:00:00Z"}]
    ).encode()
    path.write_bytes(raw)
    monkeypatch.setattr(sys, "argv", ["score", str(path), "--as-of", STAMP.isoformat()])
    probability.main()
    result = json.loads(capsys.readouterr().out)
    assert result["input_sha256"] == hashlib.sha256(raw).hexdigest()
    assert result["scored"] == result["immature"] == 1
    assert result["brier"] == pytest.approx(0.04)
    for bad in (
        {"outcome": True},
        {"probability": float("inf")},
        {"forecast_at": "2024-01-01"},
    ):
        with pytest.raises(ValueError):
            probability.evaluate([{**row, **bad}], STAMP)
    with pytest.raises(ValueError):
        probability.evaluate([row], STAMP.replace(tzinfo=None))
