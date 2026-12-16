from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from swing_trading_ai_assistant.historical_evaluation import (
    outcome_evidence_adapter as adapter,
)


def test_price_adapter_requires_complete_admitted_revision(monkeypatch, tmp_path):
    decision = date(2026, 1, 1)
    window = tuple(decision + timedelta(days=i) for i in range(1, 6))
    close = datetime(2026, 1, 6, 10, tzinfo=UTC)
    source = SimpleNamespace(identity="a" * 64)
    monkeypatch.setattr(
        adapter.grade, "_read_revision_bars", lambda *a, **k: {"ABC": source}
    )
    bars = [
        SimpleNamespace(session=d, open=Decimal("100"), close=Decimal("102"))
        for d in window
    ]
    member = SimpleNamespace(
        member=SimpleNamespace(symbol="ABC", isin="INE000A01000"),
        history=SimpleNamespace(rows=bars),
    )
    revision = SimpleNamespace(members=[member], observed_at=close + timedelta(hours=1))
    monkeypatch.setattr(
        adapter, "read_bharatstock_capture_revision_v2", lambda *a, **k: revision
    )
    result = adapter.inspect_prices(tmp_path, ("ABC",), decision, window, close)["ABC"]
    assert result["raw_entry_open"] == "100"
    assert result["raw_terminal_close"] == "102"
    assert "UNVERIFIED" in result["state"]
    bars.pop()
    assert (
        adapter.inspect_prices(tmp_path, ("ABC",), decision, window, close)["ABC"][
            "state"
        ]
        == "UNAVAILABLE_PRICE_OR_IDENTITY_EVIDENCE"
    )
    bars.append(
        SimpleNamespace(session=window[-1], open=Decimal("100"), close=Decimal("102"))
    )
    revision.observed_at = close - timedelta(seconds=1)
    assert (
        adapter.inspect_prices(tmp_path, ("ABC",), decision, window, close)["ABC"][
            "state"
        ]
        == "UNAVAILABLE_PRICE_OR_IDENTITY_EVIDENCE"
    )


def test_action_snapshot_absence_never_proves_complete_coverage(tmp_path):
    import hashlib

    from swing_trading_ai_assistant.market_data.corporate_actions import (
        CorporateActionSnapshotV1,
    )

    isin = "INE002A01018"
    decision = date(2026, 1, 1)
    end = date(2026, 1, 6)
    close = datetime(2026, 1, 6, 10, tzinfo=UTC)
    snapshot = CorporateActionSnapshotV1(
        1,
        isin,
        "upstox-fundamentals-v2",
        "corporate-actions-v1",
        close + timedelta(hours=1),
        (),
    )
    raw = snapshot.canonical_json_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    folder = (
        tmp_path / "corporate_action_snapshots" / f"isin={isin}" / f"sha256={digest}"
    )
    folder.mkdir(parents=True)
    file = folder / "snapshot.json"
    file.write_bytes(raw)
    assert (
        adapter.inspect_actions(tmp_path, isin, decision, end, close)["state"]
        == "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN"
    )
    assert (
        adapter.inspect_actions(
            tmp_path, isin, decision, end, close + timedelta(days=1)
        )["state"]
        == "UNAVAILABLE_STALE_ACTION_SNAPSHOT"
    )
    file.write_bytes(b"corrupt")
    assert (
        adapter.inspect_actions(tmp_path, isin, decision, end, close)["state"]
        == "UNAVAILABLE_ACTION_SNAPSHOT"
    )
