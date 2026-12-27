from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "research" / "rotation_challenger"))

import forward_paper_shadow as fps  # noqa: E402


def _synthetic_bars(
    end_date: date,
    *,
    n: int = 120,
    start_price: float = 100.0,
    daily_step: float = 0.005,
    spread: float = 0.02,
) -> list[tuple[date, float, float, float]]:
    bars: list[tuple[date, float, float, float]] = []
    px = start_price
    start = end_date - timedelta(days=n - 1)
    for i in range(n):
        d = start + timedelta(days=i)
        px = px * (1.0 + daily_step)
        bars.append((d, px * (1.0 + spread), px * (1.0 - spread), px))
    return bars


def test_causality_ignores_future_bars() -> None:
    d = date(2026, 12, 24)
    base_bars = _synthetic_bars(d)
    with_future = [
        *base_bars,
        (d + timedelta(days=1), 9999.0, 9000.0, 9500.0),
        (d + timedelta(days=2), 19999.0, 15000.0, 18000.0),
    ]
    assert fps.compute_symbol_features(base_bars, d) == fps.compute_symbol_features(
        with_future, d
    )


def test_evaluate_session_applies_industry_cap_breadth_cap_and_weekly3d_cadence() -> (
    None
):
    d0 = date(2026, 12, 24)
    ranking = [f"SYM{i}" for i in range(1, 21)]
    industries = {f"SYM{i}": f"IND{i % 6}" for i in range(1, 21)}
    bars = {
        sym: _synthetic_bars(
            d0,
            start_price=100.0 + i,
            daily_step=0.006 if i % 2 == 0 else 0.002,
            spread=0.01 + 0.002 * (i % 5),
        )
        for i, sym in enumerate(ranking)
    }

    # Day 0 with breadth < 42% triggers CAP30 on both B42_CAP30 profiles
    e0 = fps.evaluate_session(
        decision_session=d0,
        session_index=0,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol=bars,
        breadth_pct=36.0,
    )
    assert e0["top20_scored"] == 20
    assert e0["profiles"]["BASELINE_R4"]["capped"] is False
    assert e0["profiles"]["BASELINE_R4"]["target_exposure"] == pytest.approx(1.0)
    assert e0["profiles"]["GATE_RANK_NOVOL_PLUS_RETAIN"]["capped"] is False
    assert e0["profiles"]["NOVOL15_CLENOW10_BREADTH42_CAP30"]["capped"] is True
    assert e0["profiles"]["NOVOL15_CLENOW10_BREADTH42_CAP30"][
        "target_exposure"
    ] == pytest.approx(0.30, abs=1e-5)
    assert e0["profiles"]["NOVOL15_CL10_WEEKLY3D_B42C30"]["rebalanced"] is True

    # Per-industry cap (max 2) respected across every profile
    for pdata in e0["profiles"].values():
        counts: dict[str, int] = {}
        for sym in pdata["symbols"]:
            ind = industries[sym]
            counts[ind] = counts.get(ind, 0) + 1
        assert all(c <= 2 for c in counts.values())

    # Day 1 with breadth >= 42%: daily B42_CAP30 lifts cap; WEEKLY3D holds prior targets
    d1 = d0 + timedelta(days=1)
    bars1 = {
        sym: [*seq, (d1, seq[-1][1] * 1.01, seq[-1][2] * 1.01, seq[-1][3] * 1.01)]
        for sym, seq in bars.items()
    }
    e1 = fps.evaluate_session(
        decision_session=d1,
        session_index=1,
        base_ranking=list(reversed(ranking)),
        industries=industries,
        bars_by_symbol=bars1,
        breadth_pct=55.0,
        prior_state_by_profile=e0["profiles"],
    )
    assert e1["profiles"]["NOVOL15_CLENOW10_BREADTH42_CAP30"]["capped"] is False
    assert e1["profiles"]["NOVOL15_CLENOW10_BREADTH42_CAP30"]["rebalanced"] is True
    assert e1["profiles"]["NOVOL15_CL10_WEEKLY3D_B42C30"]["rebalanced"] is False
    assert (
        e1["profiles"]["NOVOL15_CL10_WEEKLY3D_B42C30"]["symbols"]
        == e0["profiles"]["NOVOL15_CL10_WEEKLY3D_B42C30"]["symbols"]
    )
    assert e1["profiles"]["NOVOL15_CL10_WEEKLY3D_B42C30"]["turnover_vs_prior"] == 0.0


def test_apply_retain_top20_matches_frozen_single_replacement() -> None:
    ranking = [f"S{i}" for i in range(1, 25)]
    # Incumbent replaces lowest-ranked new pick even when new pick ranks higher
    selected_top10 = [f"S{i}" for i in range(1, 11)]
    retained = fps.apply_retain_top20(
        selected_top10, held_symbols=["S12", "S13"], ranking=ranking
    )
    assert "S12" in retained
    assert "S13" not in retained  # single replacement only
    assert "S10" not in retained
    assert len(retained) == 10

    # Also replaces a lower-ranked new pick (S19) with S12
    selected_gap = [f"S{i}" for i in range(1, 10)] + ["S19"]
    retained_gap = fps.apply_retain_top20(
        selected_gap, held_symbols=["S12"], ranking=ranking
    )
    assert "S12" in retained_gap
    assert "S19" not in retained_gap
    assert len(retained_gap) == 10


def test_rerank_top20_preserves_raw_bounded_novol_scales() -> None:
    # Under raw bounded scaling, X (weekly=1.0) clearly beats Y (weekly=0.0)
    # despite Y holding a +0.001 edge in both candle and extension:
    #   X raw avg = (1.0 + 0.500 + 0.500 + 0.5) / 4 = 0.6250
    #   Y raw avg = (0.0 + 0.501 + 0.501 + 0.5) / 4 = 0.3755
    # Percentile-ranking candle and extension individually would flip X < Y
    # (0.375 vs 0.625).
    feats = {
        "X": {
            "weekly": 1.0,
            "candle": 0.500,
            "extension": 0.500,
            "risk": -0.02,
            "clenow90": 0.0,
        },
        "Y": {
            "weekly": 0.0,
            "candle": 0.501,
            "extension": 0.501,
            "risk": -0.02,
            "clenow90": 0.0,
        },
    }
    reranked, novol_pct, _ = fps.rerank_top20(
        ["Y", "X"], feats, w_novol=0.25, w_clenow=0.0
    )
    assert novol_pct["X"] == 1.0
    assert novol_pct["Y"] == 0.0
    assert reranked == ["Y", "X"]  # 75/25 base blend keeps Y slightly ahead

    # Verify with equal base rank gap in 3-symbol cross-section: X leads Z
    feats3 = {
        **feats,
        "Z": {
            "weekly": 0.5,
            "candle": 0.502,
            "extension": 0.502,
            "risk": -0.02,
            "clenow90": 0.0,
        },
    }
    _, nv3, _ = fps.rerank_top20(["X", "Z", "Y"], feats3, w_novol=0.25, w_clenow=0.0)
    assert nv3["X"] == 1.0
    assert nv3["Z"] == 0.5
    assert nv3["Y"] == 0.0


def test_append_ledger_verifies_digests_and_rejects_backfills(tmp_path: Path) -> None:
    d1 = date(2026, 12, 23)
    d2 = date(2026, 12, 24)
    d3 = date(2026, 12, 26)
    ranking = ["A", "B", "C"]
    industries = {"A": "I1", "B": "I2", "C": "I3"}
    e1 = fps.evaluate_session(
        decision_session=d1,
        session_index=0,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=None,
    )
    e2 = fps.evaluate_session(
        decision_session=d2,
        session_index=1,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=None,
    )
    e3 = fps.evaluate_session(
        decision_session=d3,
        session_index=1,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=None,
    )
    ledger = tmp_path / "shadow.jsonl"
    assert fps.append_ledger_entry(ledger, e1) is True
    assert fps.append_ledger_entry(ledger, e1) is False
    assert len(fps.read_ledger(ledger)) == 1

    # Altered payload keeping original digest must fail closed
    spoofed = {**e1, "breadth_pct": 99.0}
    with pytest.raises(ValueError, match="corrupt forward-paper entry digest"):
        fps.append_ledger_entry(ledger, spoofed)

    # Record D3, then reject out-of-order backfill D2
    assert fps.append_ledger_entry(ledger, e3) is True
    with pytest.raises(ValueError, match="out-of-order forward-paper backfill"):
        fps.append_ledger_entry(ledger, e2)
    # Re-recording existing D3 still skips idempotently
    assert fps.append_ledger_entry(ledger, e3) is False

    # Corrupting stored ledger line keeping entry_sha256 must fail read_ledger
    bad_ledger = tmp_path / "bad.jsonl"
    bad_ledger.write_text(json.dumps(spoofed, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt forward-paper entry digest"):
        fps.read_ledger(bad_ledger)

    summary = fps.summarize_ledger(fps.read_ledger(ledger))
    assert summary["sessions_recorded"] == 2
    assert summary["promotion"] == "none"
    assert set(summary["profiles"]) == set(fps.PROFILE_ORDER)
