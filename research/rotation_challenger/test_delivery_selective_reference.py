from datetime import UTC, date, datetime
from types import SimpleNamespace

import delivery_selective_preview as preview
import delivery_selective_reference as ref
import pytest


def test_value_overlap_and_duplicate_identity():
    row = ref.ledger._initial_body({"digest": "r"}, {"receipt_digest": "h"}, 0)
    row["held_ids"] = {"A": "id"}
    for p in ("0", "5"):
        row["allocations"][p]["book"]["A"] = 2
    quote = SimpleNamespace(symbol="A", isin="id", close=100, series="EQ", volume=200)
    archive = {
        "state": "PRICE_VERIFIED",
        "archive": SimpleNamespace(rows=[quote], invalid_keys=set()),
    }
    assert ref.value(row, archive) == 1_000_400
    quote.volume = 0
    with pytest.raises(ValueError, match="reference close"):
        ref.value(row, archive)
    row["held_ids"]["B"] = "id"
    with pytest.raises(ValueError, match="ambiguous"):
        ref.value(row, archive)


@pytest.mark.parametrize("count", [251, 252, 253, 254])
def test_rolling_return_window(count):
    nav = [100.0 + (i % 4) * (i + 1) for i in range(count)]
    rows = [[str(1000 + i), v, 0, 0, "sideways"] for i, v in enumerate(nav)]
    expected = preview.model.vol.classifications(rows, 100)[-1]
    actual = ref.volatility(nav[-253] if count > 252 else 100, nav[-252:])
    assert actual == expected
    if count > 252:
        with pytest.raises(ValueError):
            ref.volatility(100, nav)


def test_replay_checks_link_before_using_older_balance(monkeypatch, tmp_path):
    d = tmp_path / ref.runner.DIRECTORY
    d.mkdir(mode=0o700)
    a, b = date(2026, 12, 17), date(2026, 12, 18)
    seed = ref.ledger._initial_body({"digest": "w"}, {"receipt_digest": "head"}, 0)
    initial = {**seed, "origin_receipt": "origin"}
    last = {**seed, "previous_receipt": "first"}
    monkeypatch.setattr(ref.ledger, "_origin", lambda *_: (a, seed, "origin"))
    monkeypatch.setattr(ref.ledger, "account", lambda *_: (last, "second"))
    monkeypatch.setattr(
        ref.ledger,
        "receipt",
        lambda _d, day, *_: (last, "second") if day == b else (initial, "first"),
    )
    monkeypatch.setattr(ref.engine, "verified_paper_schedules", lambda *_: [])
    monkeypatch.setattr(ref.engine, "paper_daily_phase", lambda *_: (0, 5, [a, b]))
    monkeypatch.setattr(
        ref.engine,
        "paper_daily_source",
        lambda *args, **kwargs: (
            None,
            {"digest": "w", "sources": {"bhavcopy_sha256": "archive"}},
            {"receipt_digest": "head"},
            None,
            {"close": None},
        ),
    )
    monkeypatch.setattr(ref.ledger.planner.membership, "require", lambda *_: None)
    monkeypatch.setattr(
        ref.engine, "paper_followup_archive", lambda *_: {"state": "PRICE_VERIFIED"}
    )
    cutoff = datetime.now(UTC)
    assert ref.history(tmp_path, b, cutoff, 0)["volatility"] is None
    with pytest.raises(ValueError, match="unbound"):
        ref.history(tmp_path, b, cutoff, 25)
    last["previous_receipt"] = "another"
    with pytest.raises(ValueError, match="unbound"):
        ref.history(tmp_path, b, cutoff, 0)
