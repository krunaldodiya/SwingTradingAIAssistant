from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "research" / "rotation_challenger"))

import forward_paper_shadow as fps  # noqa: E402
import polars_backtest_kernel as kernel  # noqa: E402

_EXPECTED_PROFILES = [
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_polars_available_and_metadata_contract() -> None:
    available = kernel.polars_available()
    assert type(available) is bool
    metadata = kernel.polars_engine_metadata()
    assert metadata["kernel_version"] == kernel.KERNEL_VERSION
    assert metadata["kernel_version"] == "polars-backtest-kernel@v2"
    assert metadata["ranking_contract_version"] == kernel.RANKING_CONTRACT_VERSION
    assert metadata["scoring_start_observations"] == kernel.SCORING_START_OBSERVATIONS
    assert metadata["scoring_start_day_index"] == kernel.SCORING_START_DAY_INDEX
    assert kernel.SCORING_START_OBSERVATIONS == 100
    assert kernel.SCORING_START_DAY_INDEX == 99
    assert kernel.RANKING_CONTRACT_VERSION == "polars-backtest-ranking@v2"
    assert metadata["cache_schema_version"] == kernel.CACHE_SCHEMA_VERSION
    assert metadata["polars_available"] is available
    assert metadata["optional_dependency"]["name"] == "polars"
    assert metadata["optional_dependency"]["installed"] is available
    assert metadata["supported_profiles"] == _EXPECTED_PROFILES
    assert list(kernel.SUPPORTED_PROFILES) == _EXPECTED_PROFILES
    assert all("v5" not in name.lower() for name in metadata["supported_profiles"])
    assert "NOVOL25_RETAIN" not in metadata["supported_profiles"]


def test_polars_import_blocked_raises_clean_unavailable_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setitem(sys.modules, "polars", None)
    assert kernel.polars_available() is False
    metadata = kernel.polars_engine_metadata()
    assert metadata["polars_available"] is False
    assert metadata["polars_version"] is None
    assert metadata["optional_dependency"]["installed"] is False
    assert metadata["supported_profiles"] == _EXPECTED_PROFILES
    with pytest.raises(kernel.PolarsUnavailableError):
        kernel.build_ohlcv_parquet_cache(
            tmp_path / "missing-source", cache_root=tmp_path / "cache"
        )
    with pytest.raises(kernel.PolarsUnavailableError):
        kernel.load_ohlcv_parquet_cache(tmp_path / "cache", input_digest="a" * 64)
    with pytest.raises(kernel.PolarsUnavailableError):
        kernel.compute_base_ranking_frame(None, {})  # type: ignore[arg-type]
    with pytest.raises(kernel.PolarsUnavailableError):
        kernel.top_n_rankings(None)  # type: ignore[arg-type]


def test_cache_key_digest_deterministic_and_invalidation() -> None:
    digest = "a" * 64
    common: dict[str, Any] = {
        "input_digest": digest,
        "from_session": date(2026, 1, 2),
        "to_session": "2026-01-31",
        "symbols": ["SYM_B", "SYM_A"],
    }
    first = kernel.ohlcv_cache_digest(**common)
    assert first == kernel.ohlcv_cache_digest(**common)
    reordered = kernel.ohlcv_cache_digest(**{**common, "symbols": ["SYM_A", "SYM_B"]})
    assert reordered == first
    assert kernel.ohlcv_cache_digest(**{**common, "input_digest": "b" * 64}) != first
    assert (
        kernel.ohlcv_cache_digest(**{**common, "from_session": date(2026, 1, 3)})
        != first
    )
    assert kernel.ohlcv_cache_digest(**{**common, "to_session": "2026-02-01"}) != first
    assert kernel.ohlcv_cache_digest(**{**common, "symbols": ["SYM_A"]}) != first
    assert kernel.ohlcv_cache_digest(input_digest=digest) != first
    with pytest.raises(kernel.OhlcvKernelError):
        kernel.ohlcv_cache_digest(input_digest="not-a-digest")
    with pytest.raises(kernel.OhlcvKernelError):
        kernel.ohlcv_cache_digest(
            input_digest=digest,
            from_session=date(2026, 2, 1),
            to_session=date(2026, 1, 1),
        )
    with pytest.raises(kernel.OhlcvKernelError):
        kernel.ohlcv_cache_digest(input_digest=digest, symbols=[])
    with pytest.raises(kernel.OhlcvKernelError):
        kernel.ohlcv_cache_digest(input_digest=digest, symbols="SYM_A")


def test_source_input_digest_detects_file_changes(tmp_path: Path) -> None:
    root = tmp_path / "adjusted_daily"
    first_file = root / "provider=a" / "req=1" / "data.parquet"
    second_file = root / "provider=b" / "req=2" / "data.parquet"
    first_file.parent.mkdir(parents=True)
    second_file.parent.mkdir(parents=True)
    first_file.write_bytes(b"first-parquet-bytes")
    second_file.write_bytes(b"second-parquet-bytes")
    original = kernel.ohlcv_source_input_digest(root)
    assert original == kernel.ohlcv_source_input_digest(root)
    assert len(original) == 64
    first_file.write_bytes(b"changed-parquet-bytes")
    changed = kernel.ohlcv_source_input_digest(root)
    assert changed != original
    assert kernel.ohlcv_source_input_digest(first_file) != original
    with pytest.raises(kernel.OhlcvCacheError):
        kernel.ohlcv_source_input_digest(tmp_path / "absent")


def _synthetic_sessions(n: int = 130) -> list[date]:
    start = date(2025, 1, 1)
    return [start + timedelta(days=index) for index in range(n)]


def _synthetic_ohlcv(pl: Any, symbols: list[str], sessions: list[date]) -> Any:
    rows: list[tuple[Any, ...]] = []
    for symbol_index, symbol in enumerate(symbols):
        base = 100.0 + 2.5 * symbol_index
        for day_index, session in enumerate(sessions):
            drift = 0.0018 * (symbol_index % 7 + 1) * day_index
            wave = 0.015 * math.sin((day_index + 1.5 * symbol_index) / 6.0)
            close = base * math.exp(drift / 10.0 + wave)
            open_price = close * (1.0 - 0.003 * math.cos(day_index / 4.0))
            high = max(open_price, close) * (
                1.0 + 0.008 + 0.001 * ((day_index + symbol_index) % 3)
            )
            low = min(open_price, close) * (
                1.0 - 0.007 - 0.001 * ((day_index + 2 * symbol_index) % 3)
            )
            volume = float(1000 + ((day_index * 37 + symbol_index * 53) % 5000))
            rows.append((symbol, session, open_price, high, low, close, volume))
    return pl.DataFrame(
        rows,
        schema={
            "symbol": pl.String,
            "session": pl.Date,
            "open": pl.Float64,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
        },
        orient="row",
    )


def _base_rankings(symbols: list[str], sessions: list[date]) -> dict[date, list[str]]:
    return {
        session: symbols[index % len(symbols) :] + symbols[: index % len(symbols)]
        for index, session in enumerate(sessions)
    }


def _mid_percentiles(values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(values.items(), key=lambda item: item[1])
    count = len(ordered)
    if count == 0:
        return {}
    if count == 1:
        return {ordered[0][0]: 0.5}
    result: dict[str, float] = {}
    start = 0
    while start < count:
        end = start
        while end + 1 < count and ordered[end + 1][1] == ordered[start][1]:
            end += 1
        pct = ((start + end) / 2.0) / (count - 1)
        for position in range(start, end + 1):
            result[ordered[position][0]] = pct
        start = end + 1
    return result


def _reference_clenow(closes: list[float]) -> float | None:
    if len(closes) < 90 or any(not math.isfinite(c) or c <= 0 for c in closes):
        return None
    values = closes[-90:]
    ys = [math.log(c) for c in values]
    n = len(ys)
    mean_x = (n - 1) / 2.0
    mean_y = sum(ys) / n
    sxx = sum((i - mean_x) ** 2 for i in range(n))
    syy = sum((y - mean_y) ** 2 for y in ys)
    sxy = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(ys))
    if sxx <= 0 or syy <= 0:
        return None
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy)
    return (math.exp(max(-5.0, min(5.0, slope * 252.0))) - 1.0) * r2


def _reference_features(
    bars_by_symbol: dict[str, list[tuple[date, float, float, float, float, float]]],
    days: list[date],
    day_index: int,
    symbol: str,
) -> dict[str, float] | None:
    # Independent reference derives the cutoff from the required 100-session
    # window ending on the decision close (zero-based index 99), not from a
    # copied kernel constant.
    required_observations = 100
    if day_index + 1 < required_observations:
        return None
    series = bars_by_symbol.get(symbol)
    if series is None:
        return None
    window = series[day_index - required_observations + 1 : day_index + 1]
    if len(window) != required_observations or window[-1][0] != days[day_index]:
        return None
    if window[-40][0] != days[day_index - 39]:
        return None
    if any(
        not all(math.isfinite(value) for value in (open_p, high, low, close, volume))
        or close <= 0
        or high < low
        or volume < 0
        for _session, open_p, high, low, close, volume in window
    ):
        return None
    closes = [row[4] for row in window]
    highs = [row[2] for row in window]
    lows = [row[3] for row in window]
    last_close = closes[-1]
    sma100 = sum(closes) / 100.0
    ret20 = last_close / closes[-21] - 1.0
    weekly = (
        1.0
        if last_close > sma100 and ret20 > 0
        else 0.5
        if last_close > sma100
        else 0.0
    )
    clvs = [
        (close - low) / (high - low)
        for _session, _open_p, high, low, close, _volume in window[-5:]
        if high > low
    ]
    if not clvs:
        return None
    candle = sum(clvs) / len(clvs)
    ranges20 = [highs[index] - lows[index] for index in range(79, 99)]
    med_range20 = statistics.median(ranges20)
    mean_range20 = sum(ranges20) / 20.0
    if med_range20 <= 0:
        return None
    prior_high20 = max(highs[79:99])
    ext_range = (last_close - prior_high20) / med_range20
    extension = max(0.0, min(1.0, 1.0 - max(0.0, ext_range) / 2.0))
    avg_range_pct = mean_range20 / last_close
    clenow = _reference_clenow(closes)
    if clenow is None:
        return None
    return {
        "weekly": weekly,
        "candle": candle,
        "clv5": candle,
        "extension": extension,
        "risk_neg_vol": -avg_range_pct,
        "avg_range_pct": avg_range_pct,
        "sma100": sma100,
        "ret20": ret20,
        "med_range20": med_range20,
        "prior_high20": prior_high20,
        "ext_range": ext_range,
        "clenow90": clenow,
    }


def _reference_top_rankings(
    rankings: dict[date, list[str]],
    sessions: list[date],
    bars_by_symbol: dict[str, list[tuple[date, float, float, float, float, float]]],
    *,
    profile: str,
    top_n: int,
) -> dict[date, list[str]]:
    weights = {
        "BASELINE_R4": (1.0, 0.0, 0.0),
        "GATE_RANK_NOVOL_PLUS_RETAIN": (0.75, 0.25, 0.0),
        "NOVOL15_CLENOW10_BREADTH42_CAP30": (0.75, 0.15, 0.10),
        "NOVOL15_CL10_WEEKLY3D_B42C30": (0.75, 0.15, 0.10),
    }[profile]
    output: dict[date, list[str]] = {}
    for day_index, session in enumerate(sessions):
        base = rankings[session]
        if profile == "BASELINE_R4":
            output[session] = list(base[:top_n])
            continue
        top20 = list(base[:20])
        rest = list(base[20:])
        feature_map: dict[str, dict[str, float]] = {}
        for symbol in top20:
            feature = _reference_features(bars_by_symbol, sessions, day_index, symbol)
            if feature is not None:
                feature_map[symbol] = feature
        risk_pct = _mid_percentiles(
            {symbol: feature["risk_neg_vol"] for symbol, feature in feature_map.items()}
        )
        top_feature_map = feature_map
        q_pct = _mid_percentiles(
            {
                symbol: (
                    feature["weekly"]
                    + feature["candle"]
                    + feature["extension"]
                    + risk_pct[symbol]
                )
                / 4.0
                for symbol, feature in top_feature_map.items()
            }
        )
        clenow_pct = (
            _mid_percentiles(
                {
                    symbol: feature["clenow90"]
                    for symbol, feature in top_feature_map.items()
                }
            )
            if weights[2] > 0
            else {}
        )
        count = len(top20)
        if count > 1:
            scores: dict[str, float] = {}
            for position, symbol in enumerate(top20):
                base_pct = 1.0 - position / (count - 1)
                q_filled = q_pct.get(symbol, 0.5)
                clenow_filled = clenow_pct.get(symbol, 0.5)
                scores[symbol] = (
                    weights[0] * base_pct
                    + weights[1] * q_filled
                    + weights[2] * clenow_filled
                )
            ordered = sorted(
                top20,
                key=lambda symbol: (-scores[symbol], top20.index(symbol)),
            )
            output[session] = (ordered + rest)[:top_n]
        else:
            output[session] = (top20 + rest)[:top_n]
    return output


def _small_bars(pl: Any) -> Any:
    symbols = ["SYM01", "SYM02", "SYM03", "SYM04"]
    sessions = [date(2026, 1, 1) + timedelta(days=index) for index in range(6)]
    rows = []
    for sym_idx, symbol in enumerate(symbols):
        for day_idx, session in enumerate(sessions):
            close = 100.0 + sym_idx * 10.0 + day_idx
            rows.append(
                (
                    symbol,
                    session,
                    close - 0.5,
                    close + 2.0,
                    close - 2.0,
                    close,
                    float(1000 + sym_idx * 100 + day_idx),
                )
            )
    frame = pl.DataFrame(
        rows,
        schema={
            "symbol": pl.String,
            "session": pl.Date,
            "open": pl.Float64,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
        },
        orient="row",
    )
    return frame.reverse()


def test_cache_build_load_atomic_no_clobber_and_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pl = pytest.importorskip("polars")
    assert kernel.polars_available() is True
    assert kernel.polars_engine_metadata()["polars_version"] == pl.__version__
    cache_root = tmp_path / "cache"
    bars = _small_bars(pl)
    sessions = sorted(bars["session"].unique().to_list())
    from_session = sessions[1]
    to_session = sessions[4]
    symbols = ["SYM01", "SYM03"]
    expected = (
        bars.filter(
            (pl.col("session") >= from_session)
            & (pl.col("session") <= to_session)
            & pl.col("symbol").is_in(symbols)
        )
        .select(list(kernel.OHLCV_COLUMNS))
        .sort(["symbol", "session"])
    )

    real_link = os.link
    link_calls: list[tuple[Path, Path]] = []

    def counting_link(source: object, destination: object) -> None:
        link_calls.append((Path(str(source)), Path(str(destination))))
        real_link(source, destination)

    monkeypatch.setattr(kernel.os, "link", counting_link)
    first = kernel.build_ohlcv_parquet_cache(
        bars,
        cache_root=cache_root,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    assert first.reused_existing is False
    assert first.cache_key == kernel.ohlcv_cache_digest(
        input_digest=first.input_digest,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    assert first.cache_path.is_file()
    assert first.manifest_path.is_file()
    assert len(link_calls) == 2
    manifest = json.loads(first.manifest_path.read_text())
    assert manifest["schema"] == kernel.CACHE_SCHEMA
    assert manifest["cache_key"] == first.cache_key
    assert manifest["input_digest"] == first.input_digest
    assert manifest["from_session"] == from_session.isoformat()
    assert manifest["to_session"] == to_session.isoformat()
    assert manifest["symbols"] == symbols
    assert manifest["columns"] == list(kernel.OHLCV_COLUMNS)
    assert manifest["row_count"] == expected.height
    assert manifest["parquet_sha256"] == _sha(first.cache_path)
    assert manifest["parquet_bytes"] == first.cache_path.stat().st_size
    assert first.manifest_path.stat().st_mode & 0o077 == 0
    assert first.cache_path.parent.stat().st_mode & 0o077 == 0
    assert not list(cache_root.rglob(".ohlcv-*.tmp"))

    loaded = kernel.load_ohlcv_parquet_cache(
        cache_root,
        input_digest=first.input_digest,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    assert loaded.frame.equals(expected)
    assert loaded.frame.columns == list(kernel.OHLCV_COLUMNS)
    assert loaded.cache_key == first.cache_key
    assert loaded.manifest == manifest
    before_cache = (
        first.cache_path.stat().st_ino,
        first.cache_path.read_bytes(),
        first.cache_path.stat().st_mtime_ns,
    )
    before_manifest = (
        first.manifest_path.stat().st_ino,
        first.manifest_path.read_bytes(),
        first.manifest_path.stat().st_mtime_ns,
    )

    second = kernel.build_ohlcv_parquet_cache(
        bars,
        cache_root=cache_root,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    assert second.reused_existing is True
    assert second.cache_key == first.cache_key
    assert len(link_calls) == 2
    assert (
        first.cache_path.stat().st_ino,
        first.cache_path.read_bytes(),
        first.cache_path.stat().st_mtime_ns,
    ) == before_cache
    assert (
        first.manifest_path.stat().st_ino,
        first.manifest_path.read_bytes(),
        first.manifest_path.stat().st_mtime_ns,
    ) == before_manifest
    assert not list(cache_root.rglob(".ohlcv-*.tmp"))

    changed_bars = bars.with_columns(
        pl.when((pl.col("symbol") == "SYM01") & (pl.col("session") == sessions[2]))
        .then(pl.col("close") + 5.0)
        .otherwise(pl.col("close"))
        .alias("close")
    )
    changed = kernel.build_ohlcv_parquet_cache(
        changed_bars,
        cache_root=cache_root,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    assert changed.cache_key != first.cache_key
    assert changed.input_digest != first.input_digest
    assert changed.cache_path != first.cache_path
    assert first.cache_path.read_bytes() == before_cache[1]
    assert first.manifest_path.read_bytes() == before_manifest[1]
    assert len(link_calls) == 4
    old_loaded = kernel.load_ohlcv_parquet_cache(
        cache_root,
        input_digest=first.input_digest,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    assert old_loaded.frame.equals(expected)
    new_loaded = kernel.load_ohlcv_parquet_cache(
        cache_root,
        input_digest=changed.input_digest,
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    changed_expected_close = new_loaded.frame.filter(
        (pl.col("symbol") == "SYM01") & (pl.col("session") == sessions[2])
    )["close"].to_list()
    assert changed_expected_close == [
        expected.filter(
            (pl.col("symbol") == "SYM01") & (pl.col("session") == sessions[2])
        )["close"].item()
        + 5.0
    ]

    with pytest.raises(kernel.CacheNotFoundError):
        kernel.load_ohlcv_parquet_cache(
            cache_root,
            input_digest=first.input_digest,
            from_session=sessions[2],
            to_session=sessions[3],
            symbols=symbols,
        )
    with pytest.raises(kernel.CacheKeyMismatchError):
        kernel.load_ohlcv_parquet_cache(
            cache_root,
            cache_key=first.cache_key,
            input_digest=changed.input_digest,
            from_session=from_session,
            to_session=to_session,
            symbols=symbols,
        )

    detached = kernel.build_ohlcv_parquet_cache(
        bars,
        cache_root=tmp_path / "tamper-cache",
        from_session=from_session,
        to_session=to_session,
        symbols=symbols,
    )
    original_parquet = detached.cache_path.read_bytes()
    detached.cache_path.write_bytes(b"tampered")
    with pytest.raises(kernel.CacheIntegrityError):
        kernel.load_ohlcv_parquet_cache(
            tmp_path / "tamper-cache",
            input_digest=detached.input_digest,
            from_session=from_session,
            to_session=to_session,
            symbols=symbols,
        )
    detached.cache_path.write_bytes(original_parquet)
    manifest_bytes = detached.manifest_path.read_bytes()
    detached.manifest_path.write_bytes(b'{"schema":"broken"}')
    with pytest.raises(kernel.CacheIntegrityError):
        kernel.load_ohlcv_parquet_cache(
            tmp_path / "tamper-cache",
            input_digest=detached.input_digest,
            from_session=from_session,
            to_session=to_session,
            symbols=symbols,
        )
    detached.manifest_path.write_bytes(manifest_bytes)


def test_path_source_cache_schema_validation_and_reload(tmp_path: Path) -> None:
    pl = pytest.importorskip("polars")
    bars = _small_bars(pl).sort(["symbol", "session"])
    source_root = tmp_path / "adjusted_daily"
    parquet_path = source_root / "provider=test" / "symbol=SYM01" / "data.parquet"
    parquet_path.parent.mkdir(parents=True)
    bars.write_parquet(parquet_path)
    built = kernel.build_ohlcv_parquet_cache(
        source_root,
        cache_root=tmp_path / "cache",
        from_session=date(2026, 1, 2),
        to_session=date(2026, 1, 5),
    )
    assert built.input_digest == kernel.ohlcv_source_input_digest(source_root)
    loaded = kernel.load_ohlcv_parquet_cache(
        tmp_path / "cache",
        input_digest=built.input_digest,
        from_session=date(2026, 1, 2),
        to_session=date(2026, 1, 5),
    )
    assert loaded.frame.height == 16
    assert loaded.frame["session"].min() == date(2026, 1, 2)
    assert loaded.frame["session"].max() == date(2026, 1, 5)

    changed_frame = bars.with_columns((pl.col("close") + 1.0).alias("close"))
    changed_frame.write_parquet(parquet_path)
    changed = kernel.build_ohlcv_parquet_cache(
        source_root,
        cache_root=tmp_path / "cache",
        from_session=date(2026, 1, 2),
        to_session=date(2026, 1, 5),
    )
    assert changed.input_digest != built.input_digest
    assert changed.cache_key != built.cache_key
    assert kernel.load_ohlcv_parquet_cache(
        tmp_path / "cache",
        input_digest=built.input_digest,
        from_session=date(2026, 1, 2),
        to_session=date(2026, 1, 5),
    ).frame.equals(
        bars.filter(
            (pl.col("session") >= date(2026, 1, 2))
            & (pl.col("session") <= date(2026, 1, 5))
        ).sort(["symbol", "session"])
    )

    with pytest.raises(kernel.OhlcvSchemaError):
        kernel.build_ohlcv_parquet_cache(
            bars.drop("volume"), cache_root=tmp_path / "bad-schema"
        )
    with pytest.raises(kernel.OhlcvSchemaError):
        kernel.build_ohlcv_parquet_cache(
            bars.with_columns(pl.lit(1).cast(pl.Int64).alias("symbol")),
            cache_root=tmp_path / "bad-symbol-type",
        )
    deduped = kernel.build_ohlcv_parquet_cache(
        pl.concat([bars, bars.head(1)]),
        cache_root=tmp_path / "duplicate-keys",
    )
    assert deduped.cache_path.is_file()
    conflicting = bars.with_columns(
        pl.when(pl.int_range(pl.len()) == 0)
        .then(pl.col("close") + 1.0)
        .otherwise(pl.col("close"))
        .alias("close")
    )
    with pytest.raises(kernel.OhlcvSchemaError):
        kernel.build_ohlcv_parquet_cache(
            pl.concat([bars, conflicting.head(1)]),
            cache_root=tmp_path / "conflicting-duplicate-keys",
        )
    with pytest.raises(kernel.OhlcvSchemaError):
        kernel.build_ohlcv_parquet_cache(
            bars,
            cache_root=tmp_path / "empty-range",
            from_session=date(2030, 1, 1),
        )


def test_synthetic_ohlcv_causality_prior_rows_unchanged() -> None:
    pl = pytest.importorskip("polars")
    symbols = [f"SYM{index:02d}" for index in range(24)]
    sessions = _synthetic_sessions(126)
    bars = _synthetic_ohlcv(pl, symbols, sessions)
    rankings = _base_rankings(symbols, sessions)
    base_frame = kernel.compute_base_ranking_frame(
        bars, rankings, session_calendar=sessions
    )
    base_top = kernel.top_n_rankings(
        base_frame, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20
    )
    cutoff = sessions[-1]
    future_sessions = [cutoff + timedelta(days=offset) for offset in range(1, 5)]
    future_rows: list[tuple[Any, ...]] = []
    for symbol_index, symbol in enumerate(symbols):
        for offset, session in enumerate(future_sessions):
            close = 9999.0 + symbol_index + offset
            future_rows.append(
                (symbol, session, close, close * 1.2, close * 0.8, close, 9.0)
            )
    future_bars = pl.DataFrame(
        future_rows,
        schema={
            "symbol": pl.String,
            "session": pl.Date,
            "open": pl.Float64,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
        },
        orient="row",
    )
    extended_bars = pl.concat([bars, future_bars], how="vertical")
    extended_sessions = [*sessions, *future_sessions]
    extended_rankings = {
        **rankings,
        **{session: list(reversed(symbols)) for session in future_sessions},
    }
    extended_frame = kernel.compute_base_ranking_frame(
        extended_bars,
        extended_rankings,
        session_calendar=extended_sessions,
    )
    prefix = base_frame
    extended_prefix = extended_frame.filter(pl.col("session") <= cutoff)
    assert extended_prefix.equals(prefix)
    assert extended_frame.height > base_frame.height
    extended_top = kernel.top_n_rankings(
        extended_frame, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20
    )
    assert extended_top.filter(pl.col("session") <= cutoff).equals(base_top)


def test_exact_python_reference_feature_and_top20_parity() -> None:
    pl = pytest.importorskip("polars")
    symbols = [f"SYM{index:02d}" for index in range(24)]
    sessions = _synthetic_sessions(130)
    bars = _synthetic_ohlcv(pl, symbols, sessions)
    rankings = _base_rankings(symbols, sessions)
    frame = kernel.compute_base_ranking_frame(bars, rankings, session_calendar=sessions)
    rows = bars.sort(["symbol", "session"]).iter_rows()
    bars_by_symbol: dict[str, list[tuple[date, float, float, float, float, float]]] = {}
    for symbol, session, open_p, high, low, close, volume in rows:
        bars_by_symbol.setdefault(symbol, []).append(
            (session, open_p, high, low, close, volume)
        )
    valid_mismatch = 0
    max_diff = 0.0
    compared = 0
    reference_by_key: dict[tuple[int, str], dict[str, float] | None] = {}
    for row in frame.iter_rows(named=True):
        day_idx = int(row["day_idx"])
        symbol = str(row["symbol"])
        reference = _reference_features(bars_by_symbol, sessions, day_idx, symbol)
        reference_by_key[(day_idx, symbol)] = reference
        if bool(row["valid"]) != (reference is not None):
            valid_mismatch += 1
            continue
        if reference is None:
            continue
        compared += 1
        for column in kernel.FEATURE_COLUMNS:
            difference = abs(float(row[column]) - float(reference[column]))
            max_diff = max(max_diff, difference)
    assert valid_mismatch == 0
    assert compared == 24 * (130 - 99)
    for row in frame.filter(pl.col("valid")).iter_rows(named=True):
        reference = reference_by_key[(int(row["day_idx"]), str(row["symbol"]))]
        assert reference is not None
        for column in kernel.FEATURE_COLUMNS:
            assert abs(float(row[column]) - float(reference[column])) <= 1e-9
    assert max_diff <= 1e-9
    assert set(frame["valid"].to_list()) == {True, False}
    for profile in _EXPECTED_PROFILES:
        actual = kernel.top_n_rankings(frame, profile=profile, top_n=20)
        expected = _reference_top_rankings(
            rankings,
            sessions,
            bars_by_symbol,
            profile=profile,
            top_n=20,
        )
        for day_idx, session in enumerate(sessions):
            day_rows = (
                actual.filter(pl.col("day_idx") == day_idx)
                .sort("rank_pos")["symbol"]
                .to_list()
            )
            assert day_rows == expected[session], (profile, session)


def test_flat_close_window_excludes_undefined_clenow_from_valid_rows() -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(120)
    rows: list[dict[str, object]] = []
    for index, session in enumerate(sessions):
        # Constant close with non-zero high-low range yields zero Clenow variance.
        rows.append(
            {
                "symbol": "FLAT",
                "session": session,
                "open": 100.0,
                "high": 102.0,
                "low": 98.0,
                "close": 100.0,
                "volume": 1000.0,
            }
        )
        px = 100.0 + index * 0.5
        rows.append(
            {
                "symbol": "TREND",
                "session": session,
                "open": px,
                "high": px * 1.01,
                "low": px * 0.99,
                "close": px,
                "volume": 1000.0,
            }
        )
    bars = pl.DataFrame(rows)
    rankings = _base_rankings(["FLAT", "TREND"], sessions)
    frame = kernel.compute_base_ranking_frame(bars, rankings, session_calendar=sessions)
    flat_valid = frame.filter((pl.col("symbol") == "FLAT") & pl.col("valid"))
    trend_valid = frame.filter((pl.col("symbol") == "TREND") & pl.col("valid"))
    assert flat_valid.height == 0
    assert trend_valid.height == 21


def test_cache_load_recomputes_key_from_manifest_identity_fields(
    tmp_path: Path,
) -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(5)
    bars = _synthetic_ohlcv(pl, ["AAA"], sessions)
    built = kernel.build_ohlcv_parquet_cache(
        bars,
        cache_root=tmp_path / "cache",
    )
    manifest = json.loads(built.manifest_path.read_text(encoding="utf-8"))
    manifest["input_digest"] = "2" * 64
    built.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(kernel.CacheKeyMismatchError):
        kernel.load_ohlcv_parquet_cache(
            tmp_path / "cache",
            cache_key=built.cache_key,
        )


def test_cache_build_recovers_from_interrupted_orphan_payload(tmp_path: Path) -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(5)
    bars = _synthetic_ohlcv(pl, ["AAA"], sessions)
    built = kernel.build_ohlcv_parquet_cache(
        bars,
        cache_root=tmp_path / "cache",
    )
    # Simulate crash between payload link and manifest link.
    built.manifest_path.unlink()
    rebuilt = kernel.build_ohlcv_parquet_cache(
        bars,
        cache_root=tmp_path / "cache",
        compression="uncompressed",
    )
    assert rebuilt.reused_existing is False
    loaded = kernel.load_ohlcv_parquet_cache(
        tmp_path / "cache",
        cache_key=rebuilt.cache_key,
        input_digest=built.input_digest,
    )
    assert loaded.manifest["compression"] == "uncompressed"
    assert loaded.frame.height == bars.height


def test_cache_build_rejects_source_mutation_during_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pl = pytest.importorskip("polars")
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    sessions = _synthetic_sessions(5)
    part1 = source_dir / "part1.parquet"
    part2 = source_dir / "part2.parquet"
    _synthetic_ohlcv(pl, ["AAA"], sessions).write_parquet(part1)
    extra = _synthetic_ohlcv(pl, ["BBB"], sessions)

    original_scan = pl.scan_parquet

    def _mutating_scan(*args: object, **kwargs: object) -> object:
        extra.write_parquet(part2)
        return original_scan(*args, **kwargs)

    monkeypatch.setattr(pl, "scan_parquet", _mutating_scan)
    cache_root = tmp_path / "cache"
    with pytest.raises(kernel.CacheIntegrityError, match="changed during cache build"):
        kernel.build_ohlcv_parquet_cache(source_dir, cache_root=cache_root)
    assert not list(cache_root.rglob("*.parquet"))


def test_top20_risk_percentiles_ignore_ranks_21_plus_and_use_neutral_fallback() -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(120)
    top20 = [f"T{i:02d}" for i in range(20)]
    tail = [f"X{i:02d}" for i in range(5)]
    # Mix one missing-history stock at rank 0 with scored peers and extreme tail rows.
    symbols_a = top20 + tail
    bars_a = _synthetic_ohlcv(pl, symbols_a[1:], sessions)
    rankings_a = {session: list(symbols_a) for session in sessions}
    frame_a = kernel.compute_base_ranking_frame(
        bars_a, rankings_a, session_calendar=sessions
    )
    # Give ranks 21+ wildly different volatility; top-20 order must stay identical.
    bars_b = pl.concat(
        [
            bars_a.filter(~pl.col("symbol").is_in(tail)),
            bars_a.filter(pl.col("symbol").is_in(tail)).with_columns(
                (pl.col("high") * 1.5).alias("high"),
                (pl.col("low") * 0.5).alias("low"),
            ),
        ]
    )
    frame_b = kernel.compute_base_ranking_frame(
        bars_b, rankings_a, session_calendar=sessions
    )
    last_day = len(sessions) - 1
    out_a = (
        kernel.top_n_rankings(frame_a, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20)
        .filter(pl.col("day_idx") == last_day)
        .sort("rank_pos")["symbol"]
        .to_list()
    )
    out_b = (
        kernel.top_n_rankings(frame_b, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20)
        .filter(pl.col("day_idx") == last_day)
        .sort("rank_pos")["symbol"]
        .to_list()
    )
    assert out_a == out_b
    # Missing-history T00 at rank 0 gets neutral 0.5 (not base_pct=1.0), matching
    # forward_paper_shadow.rerank_top20() exactly.
    last_feats = {
        row["symbol"]: {
            "weekly": float(row["weekly"]),
            "candle": float(row["candle"]),
            "extension": float(row["extension"]),
            "risk": float(row["risk_neg_vol"]),
            "clenow90": float(row["clenow90"]),
        }
        for row in frame_a.filter(
            (pl.col("day_idx") == last_day) & pl.col("valid")
        ).iter_rows(named=True)
    }
    expected, _, _ = fps.rerank_top20(symbols_a, last_feats, w_novol=0.25, w_clenow=0.0)
    assert out_a == expected[:20]


def test_authoritative_calendar_required_with_prehistory_and_empty_ranking_days() -> (
    None
):
    pl = pytest.importorskip("polars")
    symbols = [f"SYM{index:02d}" for index in range(24)]
    sessions = _synthetic_sessions(126)
    bars = _synthetic_ohlcv(pl, symbols, sessions)
    final_only = {sessions[-1]: list(symbols)}

    with pytest.raises(
        kernel.MissingSessionCalendarError,
        match="authoritative session_calendar",
    ):
        kernel.compute_base_ranking_frame(bars, final_only)

    # Full calendar includes 125 empty-ranking prehistory sessions and recovers
    # all 24 valid rows on the only ranking date instead of dropping them to 0.
    frame = kernel.compute_base_ranking_frame(
        bars, final_only, session_calendar=sessions
    )
    assert frame.filter(pl.col("valid")).height == 24
    assert frame["day_idx"].unique().to_list() == [125]
    assert frame["session"].unique().to_list() == [sessions[-1]]


def test_calendar_missing_ohlcv_or_ranking_session_fails_closed() -> None:
    pl = pytest.importorskip("polars")
    symbols = ["SYM01", "SYM02"]
    sessions = _synthetic_sessions(110)
    bars = _synthetic_ohlcv(pl, symbols, sessions)
    rankings = {sessions[-1]: list(symbols)}

    with pytest.raises(
        kernel.IncompleteSessionCalendarError,
        match="OHLCV session missing from authoritative session_calendar",
    ):
        kernel.compute_base_ranking_frame(
            bars,
            {sessions[-2]: list(symbols)},
            session_calendar=sessions[:-1],
        )

    # A ranking session absent from the supplied calendar must fail closed too.
    ranking_outside_calendar = {(sessions[-1] + timedelta(days=1)): list(symbols)}
    with pytest.raises(
        kernel.IncompleteSessionCalendarError,
        match="ranking session missing from authoritative session_calendar",
    ):
        kernel.compute_base_ranking_frame(
            bars, ranking_outside_calendar, session_calendar=sessions
        )

    with pytest.raises(kernel.OhlcvCalendarError, match="contains duplicates"):
        kernel.compute_base_ranking_frame(
            bars,
            rankings,
            session_calendar=[*sessions, sessions[0]],
        )


def test_missing_features_are_distinct_from_missing_calendar() -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(120)
    bars = _synthetic_ohlcv(pl, ["SYM01", "SYM02"], sessions)
    bars_missing = bars.filter(pl.col("symbol") != "SYM01")
    rankings = {sessions[-1]: ["SYM01", "SYM02"]}
    frame = kernel.compute_base_ranking_frame(
        bars_missing, rankings, session_calendar=sessions
    )
    by_symbol = {
        str(row["symbol"]): row
        for row in frame.filter(pl.col("day_idx") == len(sessions) - 1).iter_rows(
            named=True
        )
    }
    assert by_symbol["SYM01"]["valid"] is False
    assert by_symbol["SYM01"]["weekly"] is None
    assert by_symbol["SYM02"]["valid"] is True
    assert by_symbol["SYM02"]["weekly"] is not None


def test_99_100_101_observations_start_scoring_at_100th_observation() -> None:
    pl = pytest.importorskip("polars")
    assert kernel.SCORING_START_OBSERVATIONS == 100
    assert kernel.SCORING_START_DAY_INDEX == 99
    for count, expected_valid in ((99, 0), (100, 1), (101, 2)):
        sessions = _synthetic_sessions(count)
        bars = _synthetic_ohlcv(pl, ["SYM01"], sessions)
        rankings = {session: ["SYM01"] for session in sessions}
        frame = kernel.compute_base_ranking_frame(
            bars, rankings, session_calendar=sessions
        )
        assert frame.filter(pl.col("valid")).height == expected_valid
        last_day_valid = frame.filter(pl.col("day_idx") == count - 1)["valid"].item()
        shadow_bars = [
            (
                row["session"],
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
            )
            for row in bars.sort("session").iter_rows(named=True)
        ]
        shadow_feature = fps.compute_symbol_features(shadow_bars, sessions[-1])
        assert last_day_valid is (shadow_feature is not None)
        assert last_day_valid is (count >= 100)


def test_39_40_day_lookback_boundary_matches_python_reference() -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(101)
    bars = _synthetic_ohlcv(pl, ["SYM01"], sessions)
    rankings = {sessions[-1]: ["SYM01"]}
    # Drop the bar 40 sessions before T: 100 bars remain and the aligned
    # 40-session boundary ending at T is still intact.
    drop_t_minus_40 = bars.filter(pl.col("session") != sessions[60])
    frame_ok = kernel.compute_base_ranking_frame(
        drop_t_minus_40, rankings, session_calendar=sessions
    )
    assert frame_ok.filter(pl.col("valid")).height == 1
    # Drop the bar 39 sessions before T: the 40-session boundary is broken.
    drop_t_minus_39 = bars.filter(pl.col("session") != sessions[61])
    frame_bad = kernel.compute_base_ranking_frame(
        drop_t_minus_39, rankings, session_calendar=sessions
    )
    assert frame_bad.filter(pl.col("valid")).height == 0


def test_late_corrections_leave_prior_rows_unchanged() -> None:
    pl = pytest.importorskip("polars")
    symbols = [f"SYM{index:02d}" for index in range(4)]
    sessions = _synthetic_sessions(130)
    bars = _synthetic_ohlcv(pl, symbols, sessions)
    rankings = _base_rankings(symbols, sessions)
    before = kernel.compute_base_ranking_frame(
        bars, rankings, session_calendar=sessions
    )
    correction_session = sessions[120]
    corrected = pl.concat(
        [
            bars.filter(
                ~(
                    (pl.col("symbol") == "SYM01")
                    & (pl.col("session") == correction_session)
                )
            ),
            bars.filter(
                (pl.col("symbol") == "SYM01")
                & (pl.col("session") == correction_session)
            ).with_columns(
                (pl.col("close") * 1.10).alias("close"),
                (pl.col("high") * 1.10).alias("high"),
                (pl.col("low") * 1.10).alias("low"),
                (pl.col("open") * 1.10).alias("open"),
            ),
        ],
        how="vertical",
    )
    after = kernel.compute_base_ranking_frame(
        corrected, rankings, session_calendar=sessions
    )
    prefix_before = before.filter(pl.col("session") < correction_session)
    prefix_after = after.filter(pl.col("session") < correction_session)
    assert prefix_after.equals(prefix_before)
    changed_rows = after.filter(
        (pl.col("symbol") == "SYM01")
        & (pl.col("session") == correction_session)
        & pl.col("valid")
    )
    assert changed_rows.height == 1


def test_near_tie_ordering_is_deterministic_by_original_rank() -> None:
    pl = pytest.importorskip("polars")
    sessions = _synthetic_sessions(120)
    base = _synthetic_ohlcv(pl, ["SYM01"], sessions)
    bars = pl.concat(
        [
            base,
            base.with_columns(pl.lit("SYM02").alias("symbol")),
        ],
        how="vertical",
    )
    forward = {session: ["SYM01", "SYM02"] for session in sessions}
    reverse = {session: ["SYM02", "SYM01"] for session in sessions}
    last_day = len(sessions) - 1
    for ranking, expected in (
        (forward, ["SYM01", "SYM02"]),
        (reverse, ["SYM02", "SYM01"]),
    ):
        frame = kernel.compute_base_ranking_frame(
            bars, ranking, session_calendar=sessions
        )
        output = kernel.top_n_rankings(
            frame, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20
        ).filter(pl.col("day_idx") == last_day)
        assert output["symbol"].to_list() == expected
        # Tied gate features receive equal 0.5 midrank percentile; only the
        # base-rank term differentiates the near-tie ordering.
        assert output["score"].to_list() == pytest.approx([0.875, 0.125])


def test_slice_invariance_final_date_alone_matches_wider_range() -> None:
    pl = pytest.importorskip("polars")
    symbols = [f"SYM{index:02d}" for index in range(24)]
    sessions = _synthetic_sessions(126)
    bars = _synthetic_ohlcv(pl, symbols, sessions)
    full_rankings = _base_rankings(symbols, sessions)
    final_only = {sessions[-1]: full_rankings[sessions[-1]]}
    full_frame = kernel.compute_base_ranking_frame(
        bars, full_rankings, session_calendar=sessions
    )
    final_frame = kernel.compute_base_ranking_frame(
        bars, final_only, session_calendar=sessions
    )
    last_day = len(sessions) - 1
    assert final_frame.equals(full_frame.filter(pl.col("day_idx") == last_day))
    full_top = kernel.top_n_rankings(
        full_frame, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20
    ).filter(pl.col("day_idx") == last_day)
    final_top = kernel.top_n_rankings(
        final_frame, profile="GATE_RANK_NOVOL_PLUS_RETAIN", top_n=20
    ).filter(pl.col("day_idx") == last_day)
    assert final_top.equals(full_top)
    assert full_top["symbol"].to_list() == final_top["symbol"].to_list()
