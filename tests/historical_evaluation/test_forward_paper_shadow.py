from __future__ import annotations

import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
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
    assert e0["primary_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert e0["primary_profile_alias"] == "NOVOL25_RETAIN"
    assert e0["comparison_profile"] == "BASELINE_R4"
    assert e0["profile_order"][:2] == [
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "BASELINE_R4",
    ]
    assert list(e0["profiles"])[:2] == [
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "BASELINE_R4",
    ]
    assert e0["profiles"]["GATE_RANK_NOVOL_PLUS_RETAIN"]["role"] == (
        "PRIMARY_DEFAULT_RESEARCH"
    )
    assert e0["profiles"]["BASELINE_R4"]["role"] == "COMPARISON_BASELINE"
    assert e0["research_only"] is True
    assert e0["promotion"] == "owner_approved_research_default_2026_12_29"
    assert e0["historical_max_dd_25bps_pct"] == 26.07
    assert e0["historical_max_dd_25bps_excess_pp"] == 1.07
    assert e0["no_auto_execution"] is True
    assert e0["breadth_policy"] == "DISPLAY_ONLY_NO_EXPOSURE_CAP"
    assert e0["breadth_parity"]["status"] == "EXACT_DISCREPANCY_DOCUMENTED"
    assert e0["research_default"]["promotion"] == (
        "owner_approved_research_default_2026_12_29"
    )
    assert e0["profiles"]["GATE_RANK_NOVOL_PLUS_RETAIN"]["capped"] is False
    assert e0["profiles"]["GATE_RANK_NOVOL_PLUS_RETAIN"]["target_exposure"] == (
        pytest.approx(1.0)
    )
    assert e0["profiles"]["BASELINE_R4"]["capped"] is False
    assert e0["profiles"]["BASELINE_R4"]["target_exposure"] == pytest.approx(1.0)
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

    # Explicit parity check against an independent raw-bounded calculation and
    # proof that the all-percentile variant would produce different gate scores.
    all_pct = {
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
    wp = fps.mid_percentiles({k: v["weekly"] for k, v in all_pct.items()})
    cp = fps.mid_percentiles({k: v["candle"] for k, v in all_pct.items()})
    ep = fps.mid_percentiles({k: v["extension"] for k, v in all_pct.items()})
    rp = fps.mid_percentiles({k: v["risk"] for k, v in all_pct.items()})
    all_percentile_gate = fps.mid_percentiles(
        {k: (wp[k] + cp[k] + ep[k] + rp[k]) / 4.0 for k in all_pct}
    )
    _, raw_gate, _ = fps.rerank_top20(["Y", "X"], all_pct, w_novol=0.25, w_clenow=0.0)
    assert raw_gate == {"X": 1.0, "Y": 0.0}
    assert all_percentile_gate == {"Y": 1.0, "X": 0.0}
    assert raw_gate != all_percentile_gate

    # Missing history uses the frozen neutral 0.5 fallback, not the base rank.
    _, missing_gate, _ = fps.rerank_top20(
        ["MISSING", "X"], {"X": all_pct["X"]}, w_novol=0.25, w_clenow=0.0
    )
    assert "MISSING" not in missing_gate
    assert fps.rerank_top20(
        ["MISSING", "X"], {"X": all_pct["X"]}, w_novol=0.25, w_clenow=0.0
    )[0] == ["MISSING", "X"]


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
    assert summary["promotion"] == "owner_approved_research_default_2026_12_29"
    assert summary["research_only"] is True
    assert summary["no_auto_execution"] is True
    assert summary["historical_max_dd_25bps_pct"] == 26.07
    assert summary["historical_max_dd_25bps_excess_pp"] == 1.07
    assert summary["primary_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert summary["comparison_profile"] == "BASELINE_R4"
    assert list(summary["profiles"])[:2] == [
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "BASELINE_R4",
    ]
    assert set(summary["profiles"]) == set(fps.PROFILE_ORDER)
    assert summary["research_default"]["breadth_parity"]["status"] == (
        "EXACT_DISCREPANCY_DOCUMENTED"
    )


def test_metadata_output_discloses_research_default_and_breadth_discrepancy(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert fps.main(["metadata"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["primary_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert payload["primary_profile_alias"] == "NOVOL25_RETAIN"
    assert payload["comparison_profile"] == "BASELINE_R4"
    assert payload["research_only"] is True
    assert payload["promotion"] == "owner_approved_research_default_2026_12_29"
    assert payload["historical_max_dd_25bps_pct"] == 26.07
    assert payload["historical_max_dd_25bps_excess_pp"] == 1.07
    assert payload["no_auto_execution"] is True
    assert payload["default_profile_exposure_cap"] == "NONE_DISPLAY_ONLY"
    assert payload["breadth_parity"]["status"] == "EXACT_DISCREPANCY_DOCUMENTED"


def test_append_ledger_preserves_idempotent_replay_for_pre_promotion_entry(
    tmp_path: Path,
) -> None:
    d0 = date(2026, 12, 24)
    ranking = ["A", "B", "C"]
    industries = {"A": "I1", "B": "I2", "C": "I3"}
    current = fps.evaluate_session(
        decision_session=d0,
        session_index=0,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=50.0,
    )
    # Build an authentic pre-promotion v1 entry (promotion: "none", no #644 metadata).
    legacy = fps._core_entry_payload(current)  # noqa: SLF001 - verify migration replay
    legacy["promotion"] = "none"
    legacy["entry_sha256"] = fps._canonical_sha256(legacy)  # noqa: SLF001
    ledger = tmp_path / "legacy.jsonl"
    ledger.write_text(json.dumps(legacy, sort_keys=True) + "\n", encoding="utf-8")
    before = ledger.read_text(encoding="utf-8")

    # Re-recording unchanged inputs must be a clean idempotent no-op.
    assert fps.append_ledger_entry(ledger, current) is False
    assert ledger.read_text(encoding="utf-8") == before

    # Pre-promotion entry with an unexpected promotion tag must fail closed.
    wrong_promo = dict(legacy)
    wrong_promo.pop("entry_sha256")
    wrong_promo["promotion"] = "unexpected_tag"
    wrong_promo["entry_sha256"] = fps._canonical_sha256(wrong_promo)  # noqa: SLF001
    wrong_ledger = tmp_path / "wrong-promo.jsonl"
    wrong_ledger.write_text(
        json.dumps(wrong_promo, sort_keys=True) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="conflicting forward-paper entry"):
        fps.append_ledger_entry(wrong_ledger, current)

    # Any actual core field drift must still fail closed.
    drifted = fps.evaluate_session(
        decision_session=d0,
        session_index=0,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=60.0,
    )
    with pytest.raises(ValueError, match="conflicting forward-paper entry"):
        fps.append_ledger_entry(ledger, drifted)

    # A post-promotion ledger entry with altered metadata must also fail closed.
    post_ledger = tmp_path / "post.jsonl"
    assert fps.append_ledger_entry(post_ledger, current) is True
    altered_meta = {k: v for k, v in current.items() if k != "entry_sha256"}
    altered_meta["promotion"] = "other_promotion_tag"
    altered_meta["entry_sha256"] = fps._canonical_sha256(altered_meta)  # noqa: SLF001
    with pytest.raises(ValueError, match="conflicting forward-paper entry"):
        fps.append_ledger_entry(post_ledger, altered_meta)


_IST = timezone(timedelta(hours=5, minutes=30))


def _write_daily_parquet(
    root: Path,
    *,
    symbol: str,
    rows: list[dict[str, object]],
    provider: str = "nse-bhavcopy",
    request_id: str | None = None,
    retrieved_at: datetime | None = None,
    metadata_overrides: dict[str, str] | None = None,
) -> Path:
    if not rows:
        raise ValueError("rows required")
    sessions = [row["session"] for row in rows]
    if request_id is None:
        payload = json.dumps(
            {
                "symbol": symbol,
                "rows": [
                    [
                        str(row.get("session")),
                        row.get("high"),
                        row.get("low"),
                        row.get("close"),
                    ]
                    for row in rows
                ],
                "provider": provider,
            },
            sort_keys=True,
        ).encode()
        request_id = hashlib.sha256(payload).hexdigest()
    path = root / f"provider={provider}" / f"req={request_id}" / "data.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(
        [
            {
                "symbol": symbol,
                "session": row["session"],
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
            }
            for row in rows
        ]
    )
    retrieved = retrieved_at or datetime.combine(
        max(sessions), datetime.min.time(), tzinfo=_IST
    )
    metadata = {
        b"schema_version": b"1",
        b"provider": provider.encode(),
        b"request_identity_sha256": request_id.encode(),
        b"adjustment_basis": b"SPLIT_AND_BONUS_ADJUSTED",
        b"corporate_action_sha256": b"",
        b"retrieved_at": retrieved.astimezone(UTC).isoformat().encode(),
        b"from_session": min(sessions).isoformat().encode(),
        b"to_session": max(sessions).isoformat().encode(),
        b"row_count": str(len(rows)).encode(),
        b"isin": b"INE0001A01010",
        b"symbol": symbol.encode(),
    }
    for key, value in (metadata_overrides or {}).items():
        metadata[key.encode()] = value.encode()
    pq.write_table(table.replace_schema_metadata(metadata), path)
    return path


def _write_daily_parquet_v5(
    root: Path,
    *,
    rows: list[dict[str, object]],
    instrument_keys: list[str],
    provider: str = "NSE_BHAVCOPY",
    provider_directory: str = "nse-bhavcopy",
    request_id: str | None = None,
    start: date | None = None,
    end: date | None = None,
    retrieved_at: datetime | None = None,
    metadata_overrides: dict[str, str] | None = None,
    session_as_string: bool = False,
) -> Path:
    if not rows:
        raise ValueError("rows required")
    sessions = [row["session"] for row in rows]
    if start is None:
        start = min(sessions)
    if end is None:
        end = max(sessions)
    if request_id is None:
        payload = json.dumps(
            {
                "provider": provider,
                "instrument_keys": instrument_keys,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "rows": [
                    [
                        str(row.get("symbol")),
                        str(row.get("session")),
                        row.get("high"),
                        row.get("low"),
                        row.get("close"),
                    ]
                    for row in rows
                ],
            },
            sort_keys=True,
        ).encode()
        request_id = hashlib.sha256(payload).hexdigest()
    path = (
        root
        / f"provider={provider_directory}"
        / f"request={request_id}"
        / "data.parquet"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    table_rows = []
    for row in rows:
        session_value: object = row["session"]
        if session_as_string:
            session_value = session_value.isoformat()
        table_rows.append(
            {
                "symbol": str(row["symbol"]),
                "session": session_value,
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
            }
        )
    table = pa.Table.from_pylist(table_rows)
    retrieved = retrieved_at or datetime.combine(end, datetime.min.time(), tzinfo=_IST)
    metadata = {
        b"schema_version": b"5",
        b"provider": provider.encode(),
        b"provider_version": b"nse-bhavcopy-cm@v1",
        b"request_identity_sha256": request_id.encode(),
        b"configuration_identity_sha256": b"a" * 64,
        b"schema_identity_sha256": b"b" * 64,
        b"contract_version": b"equity-data-downloader@v5",
        b"price_basis": b"NSE_BHAVCOPY_SOURCE_REPORTED_OHLC",
        b"volume_basis": b"NSE_BHAVCOPY_SOURCE_REPORTED_VOLUME",
        b"retrieved_at": retrieved.astimezone(UTC).isoformat().encode(),
        b"start": start.isoformat().encode(),
        b"end": end.isoformat().encode(),
        b"instrument_keys": json.dumps(instrument_keys).encode(),
    }
    for key, value in (metadata_overrides or {}).items():
        metadata[key.encode()] = value.encode()
    pq.write_table(table.replace_schema_metadata(metadata), path)
    return path


def _bar_rows(sessions: list[date], *, base: float = 100.0) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    price = base
    for session in sessions:
        price *= 1.005
        rows.append(
            {
                "session": session,
                "high": price * 1.02,
                "low": price * 0.98,
                "close": price,
            }
        )
    return rows


def _write_scan_json(
    daily_scan_dir: Path,
    session: date,
    *,
    symbols: tuple[str, ...] = ("AAA", "BBB"),
    isins: dict[str, str] | None = None,
    breadth_session: date | None = None,
    ranked_extra: dict[str, object] | None = None,
    breadth_extra: dict[str, object] | None = None,
) -> None:
    daily_scan_dir.mkdir(parents=True, exist_ok=True)
    iso = session.isoformat()
    ranked: dict[str, object] = {
        "session": iso,
        "ranked_pool": [
            (
                {
                    "symbol": symbol,
                    "industry": f"IND{index % 2}",
                    "isin": isins[symbol],
                }
                if isins and symbol in isins
                else {"symbol": symbol, "industry": f"IND{index % 2}"}
            )
            for index, symbol in enumerate(symbols)
        ],
    }
    ranked.update(ranked_extra or {})
    (daily_scan_dir / f"rank-first-evening-{iso}.json").write_text(
        json.dumps(ranked), encoding="utf-8"
    )
    b_session = (breadth_session or session).isoformat()
    breadth: dict[str, object] = {
        "schema": "market-breadth-trend@v1",
        "window": {"first": b_session, "last": b_session},
        "breadth_v2_latest": {
            "session": b_session,
            "pct_positive_60d": "55.0%",
            "pct_positive_20d": "52.0%",
        },
    }
    breadth.update(breadth_extra or {})
    (daily_scan_dir / f"breadth-{iso}.json").write_text(
        json.dumps(breadth), encoding="utf-8"
    )


def test_retention_cap_policy_pre_vs_post_three_in_one_industry_and_edges() -> None:
    ranking = [
        "I1",
        "I2",
        "N1",
        "N2",
        "N3",
        "N4",
        "N5",
        "N6",
        "N7",
        "N8",
        "H",
        "R1",
        "R2",
    ]
    industries = {name: f"IND_{name}" for name in ranking}
    industries["I1"] = "IND"
    industries["I2"] = "IND"
    industries["H"] = "IND"
    selected = fps.select_top10_with_industry_cap(ranking, industries)
    assert selected == ["I1", "I2", "N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"]
    pre = fps.apply_retain_top20(
        selected,
        ["H"],
        ranking,
        industries=industries,
        cap_policy=fps.RETENTION_CAP_POLICY_PRE,
    )
    post = fps.apply_retain_top20(
        selected,
        ["H"],
        ranking,
        industries=industries,
        cap_policy=fps.RETENTION_CAP_POLICY_POST,
    )
    assert pre.count("I1") + pre.count("I2") + pre.count("H") == 3
    assert sum(1 for name in pre if industries[name] == "IND") == 3
    assert sum(1 for name in post if industries[name] == "IND") == 2
    assert len(pre) == len(post) == 10
    assert "H" in pre and "H" not in post

    # Failed fill / no actual holding: no incumbent is retained by either arm.
    for cap_policy in (
        fps.RETENTION_CAP_POLICY_PRE,
        fps.RETENTION_CAP_POLICY_POST,
    ):
        failed_fill = fps.apply_retain_top20(
            selected,
            [],
            ranking,
            industries=industries,
            cap_policy=cap_policy,
        )
        assert failed_fill == selected
        assert sum(1 for name in failed_fill if industries[name] == "IND") == 2

    # Reduced shortlist: both policies are no-op and never invent holdings.
    shorter = ["I1", "I2", "N1"]
    assert (
        fps.apply_retain_top20(
            shorter,
            ["H"],
            shorter,
            industries=industries,
            cap_policy=fps.RETENTION_CAP_POLICY_PRE,
        )
        == shorter
    )
    assert (
        fps.apply_retain_top20(
            shorter,
            ["H"],
            shorter,
            industries=industries,
            cap_policy=fps.RETENTION_CAP_POLICY_POST,
        )
        == shorter
    )
    with pytest.raises(ValueError, match="unsupported retention cap policy"):
        fps.apply_retain_top20(
            selected, ["H"], ranking, industries=industries, cap_policy="UNKNOWN"
        )
    with pytest.raises(ValueError, match="requires industries"):
        fps.apply_retain_top20(
            selected, ["H"], ranking, cap_policy=fps.RETENTION_CAP_POLICY_POST
        )


def test_evaluate_session_retention_policies_and_active_sleeve_isolation() -> None:
    session = date(2026, 12, 24)
    ranking = [
        "I1",
        "I2",
        "N1",
        "N2",
        "N3",
        "N4",
        "N5",
        "N6",
        "N7",
        "N8",
        "H",
        "R1",
        "R2",
    ]
    industries = {name: f"IND_{name}" for name in ranking}
    industries.update({"I1": "IND", "I2": "IND", "H": "IND"})
    prior_primary = {
        fps.PRIMARY_PROFILE: {
            "symbols": ["H"],
            "target_weights": {"H": 0.1},
        }
    }
    pre = fps.evaluate_session(
        decision_session=session,
        session_index=1,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=55.0,
        prior_state_by_profile=prior_primary,
    )
    post = fps.evaluate_session(
        decision_session=session,
        session_index=1,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=55.0,
        prior_state_by_profile=prior_primary,
        retention_cap_policy=fps.RETENTION_CAP_POLICY_POST,
    )
    assert "retention_cap_policy" not in pre
    assert post["retention_cap_policy"] == fps.RETENTION_CAP_POLICY_POST
    assert pre["profiles"][fps.PRIMARY_PROFILE]["symbols"].count("H") == 1
    assert (
        sum(
            1
            for name in pre["profiles"][fps.PRIMARY_PROFILE]["symbols"]
            if industries[name] == "IND"
        )
        == 3
    )
    assert (
        sum(
            1
            for name in post["profiles"][fps.PRIMARY_PROFILE]["symbols"]
            if industries[name] == "IND"
        )
        == 2
    )
    assert "H" not in post["profiles"][fps.PRIMARY_PROFILE]["symbols"]

    # A different active sleeve's prior targets do not leak into the primary sleeve.
    other_sleeve_prior = {
        "NOVOL15_CLENOW10_BREADTH42_CAP30": {
            "symbols": ["R1"],
            "target_weights": {"R1": 0.1},
        }
    }
    isolated = fps.evaluate_session(
        decision_session=session,
        session_index=1,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=55.0,
        prior_state_by_profile=other_sleeve_prior,
        retention_cap_policy=fps.RETENTION_CAP_POLICY_POST,
    )
    assert "R1" not in isolated["profiles"][fps.PRIMARY_PROFILE]["symbols"]
    assert "R1" in isolated["profiles"]["NOVOL15_CLENOW10_BREADTH42_CAP30"]["symbols"]


def test_loader_binds_inputs_filters_files_and_refuses_conflicts(
    tmp_path: Path,
) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    adjusted = tmp_path / "adjusted_daily"
    _write_scan_json(scan_dir, session)
    sessions = [session - timedelta(days=offset) for offset in (2, 1, 0)]
    _write_daily_parquet(adjusted, symbol="AAA", rows=_bar_rows(sessions))
    _write_daily_parquet(adjusted, symbol="BBB", rows=_bar_rows(sessions))
    _write_daily_parquet(adjusted, symbol="ZZZ", rows=_bar_rows(sessions))

    calls: list[dict[str, object]] = []
    original_read = fps.pq.read_table

    def _recording_read(*args: object, **kwargs: object) -> object:
        calls.append({"args": args, "kwargs": kwargs})
        return original_read(*args, **kwargs)

    original = fps.pq.read_table
    fps.pq.read_table = _recording_read
    try:
        ranking, industries, bars, breadth, identity = fps._load_daily_scan_inputs(
            scan_dir, adjusted, session
        )
    finally:
        fps.pq.read_table = original
    assert ranking == ["AAA", "BBB"]
    assert industries == {"AAA": "IND0", "BBB": "IND1"}
    assert set(bars) == {"AAA", "BBB"}
    assert breadth == 55.0
    assert identity["schema"] == fps.SCHEMA_INPUT_IDENTITY
    assert identity["decision_session"] == session.isoformat()
    assert identity["ranked_pool"]["session"] == session.isoformat()
    assert identity["breadth"]["session"] == session.isoformat()
    assert identity["adjusted_daily"]["file_count"] == 2
    assert len(identity["adjusted_daily"]["revision_id"]) == 64
    assert calls and all(
        call["kwargs"]["columns"] == ["symbol", "session", "high", "low", "close"]
        for call in calls
    )
    assert all("ZZZ" not in str(call["args"][0]) for call in calls)

    again = fps._load_daily_scan_inputs(scan_dir, adjusted, session)[4]
    assert again == identity

    # Adding a new earlier non-conflicting revision changes immutable identity.
    earlier = [session - timedelta(days=3)]
    _write_daily_parquet(adjusted, symbol="AAA", rows=_bar_rows(earlier, base=90.0))
    changed = fps._load_daily_scan_inputs(scan_dir, adjusted, session)[4]
    assert (
        changed["adjusted_daily"]["revision_id"]
        != identity["adjusted_daily"]["revision_id"]
    )

    # Conflicting duplicate (symbol, session) across revisions fails closed.
    _write_daily_parquet(
        adjusted,
        symbol="BBB",
        rows=[{**row, "close": row["close"] + 1.0} for row in _bar_rows(sessions)],
        request_id="c" * 64,
    )
    with pytest.raises(ValueError, match="conflicting duplicate adjusted bar"):
        fps._load_daily_scan_inputs(scan_dir, adjusted, session)

    # Identical duplicate rows are deterministic and accepted.
    clean_root = tmp_path / "identical_daily"
    _write_daily_parquet(clean_root, symbol="AAA", rows=_bar_rows(sessions))
    _write_daily_parquet(
        clean_root, symbol="AAA", rows=_bar_rows(sessions), request_id="d" * 64
    )
    _write_daily_parquet(clean_root, symbol="BBB", rows=_bar_rows(sessions))
    identical = fps._load_daily_scan_inputs(scan_dir, clean_root, session)[4]
    assert identical["adjusted_daily"]["file_count"] == 3


def test_loader_refuses_future_revisions_stale_breadth_and_session_mismatch(
    tmp_path: Path,
) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    _write_scan_json(scan_dir, session)
    sessions = [session - timedelta(days=1), session]

    # Future retrieval timestamp after the decision session.
    future_root = tmp_path / "future_retrieval"
    _write_daily_parquet(
        future_root,
        symbol="AAA",
        rows=_bar_rows(sessions),
        retrieved_at=datetime(2026, 12, 25, 0, 1, tzinfo=_IST),
    )
    with pytest.raises(ValueError, match="future revision"):
        fps._load_daily_scan_inputs(scan_dir, future_root, session)

    # File range includes a future session.
    future_range = tmp_path / "future_range"
    _write_daily_parquet(
        future_range,
        symbol="AAA",
        rows=_bar_rows([*sessions, session + timedelta(days=1)]),
        retrieved_at=datetime(2026, 12, 24, 16, 0, tzinfo=_IST),
    )
    with pytest.raises(ValueError, match="future revision"):
        fps._load_daily_scan_inputs(scan_dir, future_range, session)

    # Stale breadth with another session fails closed.
    stale_dir = tmp_path / "stale_scan"
    _write_scan_json(stale_dir, session, breadth_session=session - timedelta(days=1))
    empty_root = tmp_path / "empty_daily"
    empty_root.mkdir()
    with pytest.raises(ValueError, match="stale breadth"):
        fps._load_daily_scan_inputs(stale_dir, empty_root, session)

    # Breadth with no session binding is refused.
    unbound_dir = tmp_path / "unbound_scan"
    _write_scan_json(
        unbound_dir,
        session,
        breadth_extra={
            "window": {},
            "breadth_v2_latest": {"pct_positive_60d": "55.0%"},
        },
    )
    with pytest.raises(ValueError, match="not bound"):
        fps._load_daily_scan_inputs(unbound_dir, empty_root, session)

    # Ranked pool embedded session mismatch is refused.
    mismatch_dir = tmp_path / "mismatch_scan"
    _write_scan_json(
        mismatch_dir,
        session,
        ranked_extra={"session": (session + timedelta(days=1)).isoformat()},
    )
    with pytest.raises(ValueError, match="ranked pool .*mismatch"):
        fps._load_daily_scan_inputs(mismatch_dir, empty_root, session)


def test_record_cli_embeds_input_identity_without_private_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    adjusted = tmp_path / "adjusted_daily"
    _write_scan_json(scan_dir, session)
    sessions = [session - timedelta(days=offset) for offset in range(110, -1, -1)]
    _write_daily_parquet(adjusted, symbol="AAA", rows=_bar_rows(sessions))
    _write_daily_parquet(adjusted, symbol="BBB", rows=_bar_rows(sessions, base=90.0))
    ledger = tmp_path / "shadow.jsonl"
    args = [
        "--ledger",
        str(ledger),
        "record",
        "--session",
        session.isoformat(),
        "--daily-scan-dir",
        str(scan_dir),
        "--adjusted-daily-root",
        str(adjusted),
    ]
    assert fps.main(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "RECORDED"
    entries = fps.read_ledger(ledger)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["input_identity"]["schema"] == fps.SCHEMA_INPUT_IDENTITY
    assert entry["input_identity"]["adjusted_daily"]["file_count"] == 2
    serialized = json.dumps(entry["input_identity"], sort_keys=True)
    assert str(tmp_path) not in serialized
    assert entry["entry_sha256"] == fps.verify_entry_digest(entry)
    # Identical rerun is idempotent and does not append a second line.
    assert fps.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "DUPLICATE_SKIPPED"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_append_ledger_concurrent_identical_and_conflicting_runs(
    tmp_path: Path,
) -> None:
    session = date(2026, 12, 24)
    ranking = ["A", "B", "C"]
    industries = {"A": "I1", "B": "I2", "C": "I3"}
    base_entry = fps.evaluate_session(
        decision_session=session,
        session_index=0,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=50.0,
    )
    conflict_entry = fps.evaluate_session(
        decision_session=session,
        session_index=0,
        base_ranking=ranking,
        industries=industries,
        bars_by_symbol={},
        breadth_pct=60.0,
    )

    def _run_concurrent(ledger: Path, entries: list[dict[str, object]]) -> list[object]:
        barrier = threading.Barrier(len(entries))
        results: list[object] = [None] * len(entries)

        def _worker(index: int, entry: dict[str, object]) -> None:
            barrier.wait()
            try:
                results[index] = fps.append_ledger_entry(ledger, entry)
            except Exception as exc:  # noqa: BLE001 - captured for assertion
                results[index] = exc

        with ThreadPoolExecutor(max_workers=len(entries)) as pool:
            futures = [
                pool.submit(_worker, index, entry)
                for index, entry in enumerate(entries)
            ]
            for future in futures:
                future.result()
        return results

    identical_ledger = tmp_path / "identical.jsonl"
    identical_results = _run_concurrent(identical_ledger, [base_entry, base_entry])
    assert sorted(bool(result) for result in identical_results) == [False, True]
    assert len(identical_ledger.read_text(encoding="utf-8").splitlines()) == 1
    assert (tmp_path / "identical.jsonl.lock").exists()

    conflict_ledger = tmp_path / "conflict.jsonl"
    conflict_results = _run_concurrent(conflict_ledger, [base_entry, conflict_entry])
    successes = [result for result in conflict_results if result is True]
    errors = [result for result in conflict_results if isinstance(result, ValueError)]
    assert len(successes) == 1 and len(errors) == 1
    assert "conflicting forward-paper entry" in str(errors[0])
    lines = conflict_ledger.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert fps.verify_entry_digest(json.loads(lines[0]))


def test_loader_reads_v5_request_partition_by_isin_and_filters_before_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    adjusted = tmp_path / "adjusted_daily"
    isins = {
        "AAA": "INEAAA01010",
        "BBB": "INEBBB01010",
    }
    _write_scan_json(scan_dir, session, symbols=("AAA", "BBB"), isins=isins)
    sessions = [session - timedelta(days=offset) for offset in (2, 1, 0)]
    matched = _write_daily_parquet_v5(
        adjusted,
        rows=[
            {
                "symbol": "AAA",
                "session": session,
                "high": 102.0,
                "low": 98.0,
                "close": 100.0,
            },
            {
                "symbol": "BBB",
                "session": session,
                "high": 92.0,
                "low": 88.0,
                "close": 90.0,
            },
        ],
        instrument_keys=[
            "INEAAA01010:NSE:AAA",
            "INEBBB01010:NSE:BBB",
            "INEZZZ99999:NSE:ZZZ",
        ],
        start=sessions[0],
        end=session,
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
    )
    _write_daily_parquet_v5(
        adjusted,
        rows=[
            {
                "symbol": "ZZZ",
                "session": session,
                "high": 52.0,
                "low": 48.0,
                "close": 50.0,
            },
        ],
        instrument_keys=["INEZZZ99999:NSE:ZZZ"],
        start=session,
        end=session,
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
    )
    calls: list[tuple[Path, dict[str, object]]] = []
    original_read = fps.pq.read_table

    def _recording_read(path: object, **kwargs: object) -> object:
        calls.append((Path(str(path)), dict(kwargs)))
        return original_read(path, **kwargs)

    monkeypatch.setattr(fps.pq, "read_table", _recording_read)
    ranking, industries, bars, breadth, identity = fps._load_daily_scan_inputs(
        scan_dir, adjusted, session
    )
    assert ranking == ["AAA", "BBB"]
    assert set(bars) == {"AAA", "BBB"}
    assert breadth == 55.0
    assert len(calls) == 1
    read_path, read_kwargs = calls[0]
    assert read_path == matched
    assert read_kwargs["columns"] == ["symbol", "session", "high", "low", "close"]
    filters = read_kwargs["filters"]
    assert isinstance(filters, list)
    assert ("symbol", "in", ["AAA", "BBB"]) in filters
    assert ("session", "<=", session) in filters
    identity_files = identity["adjusted_daily"]["files"]
    assert len(identity_files) == 1
    assert identity_files[0]["schema_version"] == "5"
    assert identity_files[0]["instrument_count"] == 3
    assert identity_files[0]["matched_instrument_count"] == 2
    assert str(tmp_path) not in json.dumps(identity, sort_keys=True)

    # Backward compatibility: pools without isin still match the key's
    # third segment against target symbols.
    fallback_dir = tmp_path / "fallback-scan"
    _write_scan_json(fallback_dir, session, symbols=("AAA",))
    fallback_ranking, _, fallback_bars, _, _ = fps._load_daily_scan_inputs(
        fallback_dir, adjusted, session
    )
    assert fallback_ranking == ["AAA"]
    assert set(fallback_bars) == {"AAA"}


def test_loader_skips_future_only_v5_partitions_and_rejects_overlaps(
    tmp_path: Path,
) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    _write_scan_json(scan_dir, session, symbols=("AAA",))
    adjusted = tmp_path / "adjusted_daily"
    usable = _write_daily_parquet_v5(
        adjusted,
        rows=[
            {
                "symbol": "AAA",
                "session": session,
                "high": 102.0,
                "low": 98.0,
                "close": 100.0,
            }
        ],
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=session,
        end=session,
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
    )
    # Strictly future-only partition: start > decision_session must be
    # skipped before evaluating end/retrieved_at future-revision checks.
    _write_daily_parquet_v5(
        adjusted,
        rows=[
            {
                "symbol": "AAA",
                "session": session + timedelta(days=1),
                "high": 103.0,
                "low": 99.0,
                "close": 101.0,
            }
        ],
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=session + timedelta(days=1),
        end=session + timedelta(days=3),
        retrieved_at=datetime.combine(
            session + timedelta(days=4), datetime.min.time(), tzinfo=_IST
        ),
    )
    calls: list[Path] = []
    original_read = fps.pq.read_table

    def _recording_read(path: object, **kwargs: object) -> object:
        calls.append(Path(str(path)))
        return original_read(path, **kwargs)

    fps.pq.read_table = _recording_read
    try:
        _, _, bars, _, identity = fps._load_daily_scan_inputs(
            scan_dir, adjusted, session
        )
    finally:
        fps.pq.read_table = original_read
    assert set(bars) == {"AAA"}
    assert calls == [usable]
    assert identity["adjusted_daily"]["file_count"] == 1

    # Overlapping future retrieval timestamp must fail closed.
    overlap_retrieved = tmp_path / "overlap-retrieved"
    _write_daily_parquet_v5(
        overlap_retrieved,
        rows=[
            {
                "symbol": "AAA",
                "session": session,
                "high": 102.0,
                "low": 98.0,
                "close": 100.0,
            }
        ],
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=session,
        end=session,
        retrieved_at=datetime.combine(
            session + timedelta(days=1), datetime.min.time(), tzinfo=_IST
        ),
    )
    with pytest.raises(ValueError, match="future revision"):
        fps._load_daily_scan_inputs(scan_dir, overlap_retrieved, session)

    # Overlapping partition extending past the decision session fails closed.
    overlap_end = tmp_path / "overlap-end"
    _write_daily_parquet_v5(
        overlap_end,
        rows=[
            {
                "symbol": "AAA",
                "session": session,
                "high": 102.0,
                "low": 98.0,
                "close": 100.0,
            }
        ],
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=session,
        end=session + timedelta(days=1),
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
    )
    with pytest.raises(ValueError, match="future revision"):
        fps._load_daily_scan_inputs(scan_dir, overlap_end, session)


def test_loader_v5_v1_conflicting_and_identical_duplicates(tmp_path: Path) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    _write_scan_json(scan_dir, session, symbols=("AAA",), isins={"AAA": "INEAAA01010"})
    sessions = [session - timedelta(days=1), session]
    rows = _bar_rows(sessions)
    v1_rows = [
        {
            "symbol": "AAA",
            "session": row["session"],
            "high": row["high"],
            "low": row["low"],
            "close": row["close"],
        }
        for row in rows
    ]
    v5_rows = [{"symbol": "AAA", **row} for row in rows]

    identical_root = tmp_path / "identical-cross-schema"
    _write_daily_parquet(identical_root, symbol="AAA", rows=v1_rows)
    _write_daily_parquet_v5(
        identical_root,
        rows=v5_rows,
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=sessions[0],
        end=session,
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
    )
    _, _, bars, _, identity = fps._load_daily_scan_inputs(
        scan_dir, identical_root, session
    )
    assert set(bars) == {"AAA"}
    assert identity["adjusted_daily"]["file_count"] == 2
    assert {
        entry["schema_version"] for entry in identity["adjusted_daily"]["files"]
    } == {
        "1",
        "5",
    }

    conflict_root = tmp_path / "conflict-cross-schema"
    _write_daily_parquet(conflict_root, symbol="AAA", rows=v1_rows)
    conflicting_v5_rows = [
        {
            **row,
            "close": float(row["close"]) + 1.0,
        }
        for row in v5_rows
    ]
    _write_daily_parquet_v5(
        conflict_root,
        rows=conflicting_v5_rows,
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=sessions[0],
        end=session,
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
    )
    with pytest.raises(ValueError, match="conflicting duplicate adjusted bar"):
        fps._load_daily_scan_inputs(scan_dir, conflict_root, session)


def test_loader_v5_supports_string_session_column(tmp_path: Path) -> None:
    session = date(2026, 12, 24)
    scan_dir = tmp_path / "daily-scan"
    _write_scan_json(scan_dir, session, symbols=("AAA",), isins={"AAA": "INEAAA01010"})
    adjusted = tmp_path / "adjusted_daily"
    _write_daily_parquet_v5(
        adjusted,
        rows=[
            {
                "symbol": "AAA",
                "session": session,
                "high": 102.0,
                "low": 98.0,
                "close": 100.0,
            }
        ],
        instrument_keys=["INEAAA01010:NSE:AAA"],
        start=session,
        end=session,
        retrieved_at=datetime.combine(session, datetime.min.time(), tzinfo=_IST),
        session_as_string=True,
    )
    _, _, bars, _, _ = fps._load_daily_scan_inputs(scan_dir, adjusted, session)
    assert set(bars) == {"AAA"}
    assert [row[0] for row in bars["AAA"]] == [session]


def test_verify_entry_digest_rejects_tampered_or_missing_input_identity() -> None:
    session = date(2026, 12, 24)
    entry = fps.evaluate_session(
        decision_session=session,
        session_index=0,
        base_ranking=["A", "B"],
        industries={"A": "I1", "B": "I2"},
        bars_by_symbol={},
        breadth_pct=50.0,
        input_identity={
            "schema": fps.SCHEMA_INPUT_IDENTITY,
            "decision_session": session.isoformat(),
            "revision_id": "a" * 64,
        },
    )
    assert "input_identity_sha256" in entry
    assert fps.verify_entry_digest(entry)

    tampered = json.loads(json.dumps(entry))
    tampered["input_identity"]["revision_id"] = "b" * 64
    with pytest.raises(ValueError, match="corrupt forward-paper input identity"):
        fps.verify_entry_digest(tampered)

    missing_sha = json.loads(json.dumps(entry))
    missing_sha.pop("input_identity_sha256")
    with pytest.raises(ValueError, match="incomplete forward-paper input identity"):
        fps.verify_entry_digest(missing_sha)

    missing_identity = json.loads(json.dumps(entry))
    missing_identity.pop("input_identity")
    with pytest.raises(ValueError, match="incomplete forward-paper input identity"):
        fps.verify_entry_digest(missing_identity)

    invalid_sha = json.loads(json.dumps(entry))
    invalid_sha["input_identity_sha256"] = "not-a-digest"
    with pytest.raises(ValueError, match="invalid forward-paper input identity digest"):
        fps.verify_entry_digest(invalid_sha)


def test_append_ledger_rejects_conflicting_input_identity_same_entry_digest(
    tmp_path: Path,
) -> None:
    session = date(2026, 12, 24)
    common = {
        "decision_session": session,
        "session_index": 0,
        "base_ranking": ["A", "B"],
        "industries": {"A": "I1", "B": "I2"},
        "bars_by_symbol": {},
        "breadth_pct": 50.0,
    }
    first = fps.evaluate_session(
        **common,
        input_identity={
            "schema": fps.SCHEMA_INPUT_IDENTITY,
            "decision_session": session.isoformat(),
            "revision_id": "a" * 64,
        },
    )
    second = fps.evaluate_session(
        **common,
        input_identity={
            "schema": fps.SCHEMA_INPUT_IDENTITY,
            "decision_session": session.isoformat(),
            "revision_id": "b" * 64,
        },
    )
    assert first["entry_sha256"] == second["entry_sha256"]
    assert first["input_identity_sha256"] != second["input_identity_sha256"]
    ledger = tmp_path / "input-identity-conflict.jsonl"
    assert fps.append_ledger_entry(ledger, first) is True
    with pytest.raises(ValueError, match="conflicting forward-paper input identity"):
        fps.append_ledger_entry(ledger, second)
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
    assert fps.append_ledger_entry(ledger, first) is False
