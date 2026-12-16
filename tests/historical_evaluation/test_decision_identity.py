import base64
import hashlib
import json
from datetime import date

from swing_trading_ai_assistant.historical_evaluation.decision_identity import bind
from swing_trading_ai_assistant.market_data.corporate_actions import _valid_isin


def fixture(tmp_path):
    isins = [
        next(
            f"INE{i:08}{digit}"
            for digit in range(10)
            if _valid_isin(f"INE{i:08}{digit}")
        )
        for i in range(200)
    ]
    data = "Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(
        f"Name,Industry,S{i:03},EQ,{isins[i]}\n" for i in range(200)
    )
    raw = data.encode()
    digest = hashlib.sha256(raw).hexdigest()
    url = "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv"
    retrieved = "2026-12-16T05:00:00+00:00"
    snap = {
        "nifty200_source_csv_base64": base64.b64encode(raw).decode(),
        "nifty200_source_sha256": digest,
        "nifty200_source_url": url,
        "retrieved_at": retrieved,
    }
    path = tmp_path / "universe_snapshots" / "nifty-universe-v3.json"
    path.parent.mkdir()
    path.write_text(json.dumps(snap))
    scan = {
        "scan_timestamp": "2026-12-16T11:00:00+00:00",
        "universe_evidence": {
            "nifty200_source_sha256": digest,
            "nifty200_source_url": url,
            "retrieved_at": retrieved,
        },
        "evaluated_symbols": [f"S{i:03}" for i in range(200)],
    }
    return path, scan


def test_same_session_identity_binding_and_mismatch(tmp_path):
    path, scan = fixture(tmp_path)
    result = bind(tmp_path, scan, date(2026, 12, 16))
    assert result["status"] == "VERIFIED_SAME_SESSION_SOURCE"
    assert _valid_isin(result["symbols"]["S000"])
    assert (
        hashlib.sha256(base64.b64decode(result["source_csv_base64"])).hexdigest()
        == result["source_sha256"]
    )
    scan["evaluated_symbols"].pop()
    assert (
        bind(tmp_path, scan, date(2026, 12, 16))["status"]
        == "UNAVAILABLE_IDENTITY_EVIDENCE"
    )
    path.write_text("{}")
    assert (
        bind(tmp_path, scan, date(2026, 12, 16))["status"]
        == "UNAVAILABLE_IDENTITY_EVIDENCE"
    )


def test_old_snapshot_is_explicitly_unavailable(tmp_path):
    _, scan = fixture(tmp_path)
    scan["scan_timestamp"] = "2026-12-17T11:00:00+00:00"
    assert (
        bind(tmp_path, scan, date(2026, 12, 17))["status"]
        == "UNAVAILABLE_STALE_UNIVERSE_SOURCE"
    )


def test_same_session_refresh_binds_old_scan_and_refuses_membership_drift(
    tmp_path, monkeypatch
):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    import pytest

    from swing_trading_ai_assistant.historical_evaluation import fresh_universe

    path, scan = fixture(tmp_path)
    old = json.loads(path.read_text())
    source = base64.b64decode(old["nifty200_source_csv_base64"])
    monkeypatch.setattr(
        fresh_universe,
        "read_historic_nifty_universe",
        lambda _: SimpleNamespace(nifty200_source_csv=source),
    )
    stamp = datetime(2026, 12, 17, 5, tzinfo=UTC)
    identity = fresh_universe.capture(tmp_path, date(2026, 12, 17), source, stamp)
    assert (
        fresh_universe.capture(tmp_path, date(2026, 12, 17), source, stamp) == identity
    )
    scan["scan_timestamp"] = "2026-12-17T11:00:00+00:00"
    result = bind(tmp_path, scan, date(2026, 12, 17))
    assert result["status"] == "VERIFIED_SAME_SESSION_SOURCE"
    assert result["same_session_record_sha256"] == identity
    altered = source.replace(b"S000,EQ", b"NEW0,EQ")
    with pytest.raises(ValueError, match="differ"):
        fresh_universe.capture(tmp_path, date(2026, 12, 17), altered, stamp)
    with pytest.raises(ValueError, match="requested session"):
        fresh_universe.capture(tmp_path, date(2026, 12, 16), source, stamp)


def test_tampered_refresh_record_cannot_bind(tmp_path, monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from swing_trading_ai_assistant.historical_evaluation import fresh_universe

    path, scan = fixture(tmp_path)
    source = base64.b64decode(
        json.loads(path.read_text())["nifty200_source_csv_base64"]
    )
    monkeypatch.setattr(
        fresh_universe,
        "read_historic_nifty_universe",
        lambda _: SimpleNamespace(nifty200_source_csv=source),
    )
    identity = fresh_universe.capture(
        tmp_path, date(2026, 12, 17), source, datetime(2026, 12, 17, 5, tzinfo=UTC)
    )
    target = (
        tmp_path / "universe_snapshots" / "same-session-nifty200" / f"{identity}.json"
    )
    target.write_text("{}")
    scan["scan_timestamp"] = "2026-12-17T11:00:00+00:00"
    assert (
        bind(tmp_path, scan, date(2026, 12, 17))["status"]
        == "UNAVAILABLE_STALE_UNIVERSE_SOURCE"
    )


def test_nifty500_current_501_rows_and_stale_scan_identity(tmp_path):
    from datetime import UTC, datetime, timedelta

    import pytest

    from swing_trading_ai_assistant.historical_evaluation import fresh_universe
    from swing_trading_ai_assistant.market_data.signal_decisions_scan_v3 import (
        _resolve_target_symbols,
    )

    retrieved = datetime.now(UTC) - timedelta(seconds=1)
    day = retrieved.astimezone(fresh_universe.IST).date()
    header = "Company Name,Industry,Symbol,Series,ISIN Code\n"
    source = [header]
    for index in range(501):
        isin = next(
            f"INE{index:08}{digit}"
            for digit in range(10)
            if _valid_isin(f"INE{index:08}{digit}")
        )
        series = "EQ" if index < 498 else "BE" if index == 498 else "RR"
        source.append(f"Example,Industry,S{index:03},{series},{isin}\n")
    source[-1] = "Placeholder,Industry,DUMMYHEG,EQ,DUM545A01024\n"
    raw = "".join(source).encode()
    fresh_universe.capture_nifty500(tmp_path, day, raw, retrieved)
    symbols, scope, eq, evidence = _resolve_target_symbols(tmp_path, None, "NIFTY_500")
    assert len(symbols) == 501
    assert len(eq) == 498 and "S499" not in eq and "DUMMYHEG" not in eq
    scan = dict(
        universe_type=scope,
        evaluated_symbols=list(symbols),
        universe_evidence=evidence,
        scan_timestamp=datetime.now(UTC).isoformat(),
    )
    assert bind(tmp_path, scan, day)["status"] == "VERIFIED_SAME_SESSION_SOURCE"
    scan["evaluated_symbols"].pop()
    assert bind(tmp_path, scan, day)["status"] == "UNAVAILABLE_IDENTITY_EVIDENCE"
    with pytest.raises(ValueError, match="stale"):
        fresh_universe.read_nifty500(tmp_path, day=day - timedelta(days=1))
    with pytest.raises(ValueError, match="duplicate ISIN"):
        fresh_universe.nifty500_rows(
            raw.replace(
                source[-3].split(",")[-1].encode(), source[-2].split(",")[-1].encode()
            )
        )
