"""Pure-Python local-engine telemetry and timing helpers.

No stage value is invented: callers supply measurements and every unmeasured
stage remains ``None``.  RSS is read from ``resource.getrusage`` where
available and is never estimated.
"""

from __future__ import annotations

import math
import resource
import time
from collections.abc import Mapping, Sequence
from typing import Any

BENCHMARK_TELEMETRY_SCHEMA = "engine-benchmark-telemetry@v1"
STAGE_FIELDS: tuple[str, ...] = (
    "query_ms",
    "hash_ms",
    "features_ms",
    "rank_ms",
    "simulation_ms",
    "serialization_ms",
    "total_ms",
)
OPTIONAL_STAGE_FIELDS: tuple[str, ...] = STAGE_FIELDS[:-1]
BENCHMARK_PERCENTILES: tuple[str, ...] = ("p50", "p95")
_MAX_STAGE_MS = 86_400_000.0


def current_peak_rss_kb() -> int:
    """Return process peak RSS in KiB using resource.getrusage."""
    value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if value < 0:
        raise ValueError("invalid resource peak RSS")
    return value


def _validated_ms(value: object, *, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"invalid benchmark stage {name}")
    numeric = float(value)
    if not math.isfinite(numeric) or not 0.0 <= numeric <= _MAX_STAGE_MS:
        raise ValueError(f"invalid benchmark stage {name}")
    return numeric


def _normalize_stages(  # noqa: C901
    values: Mapping[str, Any] | None, *, peak_rss_kb: int | None
) -> dict[str, Any]:
    if values is not None and not isinstance(values, Mapping):
        raise ValueError("invalid benchmark stage block")
    mapping = dict(values or {})
    unknown = set(mapping) - set(STAGE_FIELDS) - {"peak_rss_kb"}
    if unknown:
        raise ValueError("unexpected benchmark stage")
    result: dict[str, Any] = {}
    for field in STAGE_FIELDS:
        result[field] = _validated_ms(mapping.get(field), name=field)
    any_present = any(result[field] is not None for field in STAGE_FIELDS)
    measured = any_present
    if "measured" in mapping:
        if type(mapping["measured"]) is not bool:
            raise ValueError("invalid benchmark measured flag")
        measured = mapping["measured"]
        if measured != any_present:
            raise ValueError("benchmark measured flag disagrees with timing slots")
    if peak_rss_kb is None:
        raw_rss = mapping.get("peak_rss_kb")
        if raw_rss is None:
            rss = None
        elif type(raw_rss) is int and raw_rss >= 0:
            rss = raw_rss
        else:
            raise ValueError("invalid benchmark peak RSS")
    else:
        if type(peak_rss_kb) is not int or peak_rss_kb < 0:
            raise ValueError("invalid benchmark peak RSS")
        rss = peak_rss_kb
    return {
        **result,
        "measured": bool(measured),
        "peak_rss_kb": rss,
    }


def make_benchmark_telemetry(
    *,
    cold: Mapping[str, Any] | None = None,
    warm: Mapping[str, Any] | None = None,
    cold_samples: Mapping[str, Sequence[float]] | None = None,
    warm_samples: Mapping[str, Sequence[float]] | None = None,
    cold_peak_rss_kb: int | None = None,
    warm_peak_rss_kb: int | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic cold/warm telemetry block with nullable stages."""
    if notes is not None and (type(notes) is not str or len(notes) > 500):
        raise ValueError("invalid benchmark notes")
    cold_block = _normalize_stages(cold, peak_rss_kb=cold_peak_rss_kb)
    warm_block = _normalize_stages(warm, peak_rss_kb=warm_peak_rss_kb)
    if cold_block["peak_rss_kb"] is None and warm_block["peak_rss_kb"] is None:
        cold_block["peak_rss_kb"] = current_peak_rss_kb()
    peak = max(
        [
            v
            for v in (cold_block["peak_rss_kb"], warm_block["peak_rss_kb"])
            if v is not None
        ],
        default=current_peak_rss_kb(),
    )
    # Top-level stage aliases mirror the cold run. They remain None when the
    # stage was not measured; no synthetic timing value is ever manufactured.
    top_stages = {field: cold_block[field] for field in STAGE_FIELDS}
    telemetry: dict[str, Any] = {
        "schema": BENCHMARK_TELEMETRY_SCHEMA,
        "clock": "time.perf_counter",
        "rss_source": "resource.getrusage(resource.RUSAGE_SELF).ru_maxrss_kib",
        "peak_rss_kb": peak,
        **top_stages,
        "stage_fields": list(STAGE_FIELDS),
        "cold": cold_block,
        "warm": warm_block,
        "notes": notes,
    }
    if cold_samples is not None or warm_samples is not None:
        telemetry["cold_percentiles"] = summarize_stage_samples(cold_samples)
        telemetry["warm_percentiles"] = summarize_stage_samples(warm_samples)
    return telemetry


def validate_benchmark_telemetry(value: object) -> dict[str, Any]:  # noqa: C901
    """Validate a benchmark/telemetry block; null stages remain explicit."""
    if not isinstance(value, dict):
        raise ValueError("invalid benchmark telemetry")
    if value.get("schema") != BENCHMARK_TELEMETRY_SCHEMA:
        raise ValueError("unsupported benchmark telemetry schema")
    allowed = {
        "schema",
        "clock",
        "rss_source",
        "peak_rss_kb",
        "stage_fields",
        "cold",
        "warm",
        "cold_percentiles",
        "warm_percentiles",
        "notes",
        "measured",
        *STAGE_FIELDS,
    }
    if any(key not in allowed for key in value):
        raise ValueError("unexpected benchmark telemetry field")

    def _parse_stage_block(block: object, *, label: str) -> dict[str, Any]:
        if not isinstance(block, dict):
            raise ValueError(f"invalid benchmark {label} block")
        allowed_block = {*STAGE_FIELDS, "measured", "peak_rss_kb"}
        if any(key not in allowed_block for key in block):
            raise ValueError(f"unexpected benchmark {label} field")
        parsed: dict[str, Any] = {}
        any_present = False
        for field in STAGE_FIELDS:
            if field not in block:
                raise ValueError(f"missing benchmark {label} stage {field}")
            stage_value = _validated_ms(block[field], name=f"{label}.{field}")
            parsed[field] = stage_value
            any_present = any_present or stage_value is not None
        if "measured" not in block or type(block["measured"]) is not bool:
            raise ValueError(f"invalid benchmark {label} measured flag")
        measured = block["measured"]
        if measured != any_present:
            raise ValueError(f"benchmark {label} measured flag disagrees with timings")
        rss = block.get("peak_rss_kb")
        if rss is not None and (type(rss) is not int or rss < 0):
            raise ValueError(f"invalid benchmark {label} peak RSS")
        parsed["measured"] = measured
        parsed["peak_rss_kb"] = rss
        return parsed

    if "cold" not in value or "warm" not in value:
        raise ValueError("benchmark telemetry requires both cold and warm blocks")
    cold = _parse_stage_block(value["cold"], label="cold")
    warm = _parse_stage_block(value["warm"], label="warm")
    if "cold_percentiles" in value:
        _validate_percentile_summary(value["cold_percentiles"], label="cold")
    if "warm_percentiles" in value:
        _validate_percentile_summary(value["warm_percentiles"], label="warm")
    if "clock" in value and value["clock"] != "time.perf_counter":
        raise ValueError("invalid benchmark clock")
    if "rss_source" in value and value["rss_source"] != (
        "resource.getrusage(resource.RUSAGE_SELF).ru_maxrss_kib"
    ):
        raise ValueError("invalid benchmark rss_source")
    if "stage_fields" in value and value["stage_fields"] != list(STAGE_FIELDS):
        raise ValueError("invalid benchmark stage_fields")
    top_measured = value.get("measured")
    if "measured" in value and (
        type(top_measured) is not bool or top_measured != cold["measured"]
    ):
        raise ValueError("invalid benchmark measured flag")
    # Top-level stage aliases must mirror the cold block when present.
    top_present = False
    for field in STAGE_FIELDS:
        if field in value:
            stage_value = _validated_ms(value[field], name=f"top.{field}")
            if stage_value is not None:
                top_present = True
    if top_present:
        for field in STAGE_FIELDS:
            top_value = value.get(field)
            cold_value = cold[field]
            if top_value is None and cold_value is None:
                continue
            if top_value is None or cold_value is None:
                raise ValueError("benchmark top-level stage differs from cold block")
            if abs(float(top_value) - float(cold_value)) > 1e-9:
                raise ValueError("benchmark top-level stage differs from cold block")
    peak_rss = value.get("peak_rss_kb")
    if peak_rss is not None and (type(peak_rss) is not int or peak_rss < 0):
        raise ValueError("invalid benchmark peak RSS")
    if peak_rss is None:
        peak_rss = cold.get("peak_rss_kb")
    if peak_rss is None:
        peak_rss = warm.get("peak_rss_kb")
    if peak_rss is None:
        raise ValueError("benchmark peak RSS required")
    notes = value.get("notes")
    if notes is not None and (type(notes) is not str or len(notes) > 500):
        raise ValueError("invalid benchmark notes")
    return dict(value)


def elapsed_ms(started: float) -> float:
    """Return non-negative elapsed perf_counter milliseconds."""
    value = (time.perf_counter() - started) * 1000.0
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("invalid elapsed timing")
    return value


def percentile_ms(samples: Sequence[float], percentile: float) -> float:
    """Pure-Python linear-interpolation percentile over measured samples."""
    if isinstance(samples, (str, bytes)) or not isinstance(samples, Sequence):
        raise ValueError("invalid benchmark samples")
    if not samples:
        raise ValueError("benchmark samples must not be empty")
    if (
        isinstance(percentile, bool)
        or not isinstance(percentile, (int, float))
        or not math.isfinite(float(percentile))
        or not 0.0 <= float(percentile) <= 100.0
    ):
        raise ValueError("invalid benchmark percentile")
    values: list[float] = []
    for sample in samples:
        parsed = _validated_ms(sample, name="sample")
        if parsed is None:
            raise ValueError("benchmark sample must be numeric")
        values.append(parsed)
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * float(percentile) / 100.0
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return ordered[lower]
    weight = rank - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def summarize_stage_samples(
    samples: Mapping[str, Sequence[float]] | None,
) -> dict[str, Any]:
    """Summarize cold/warm measured samples to p50/p95; missing stages stay null."""
    summary: dict[str, Any] = {
        percentile: dict.fromkeys(STAGE_FIELDS) for percentile in BENCHMARK_PERCENTILES
    }
    counts = dict.fromkeys(STAGE_FIELDS, 0)
    if samples is None:
        return {**summary, "sample_counts": counts}
    if not isinstance(samples, Mapping):
        raise ValueError("invalid benchmark sample mapping")
    if set(samples) - set(STAGE_FIELDS):
        raise ValueError("unexpected benchmark sample stage")
    for field in STAGE_FIELDS:
        raw_values = samples.get(field)
        if raw_values is None:
            continue
        if isinstance(raw_values, (str, bytes)) or not isinstance(raw_values, Sequence):
            raise ValueError("invalid benchmark stage samples")
        values = list(raw_values)
        if not values:
            continue
        for percentile, label in ((50.0, "p50"), (95.0, "p95")):
            summary[label][field] = percentile_ms(values, percentile)
        counts[field] = len(values)
    summary["sample_counts"] = counts
    return summary


def _validate_percentile_summary(value: object, *, label: str) -> None:  # noqa: C901
    if not isinstance(value, dict) or set(value) != {
        *BENCHMARK_PERCENTILES,
        "sample_counts",
    }:
        raise ValueError(f"invalid benchmark {label} percentiles")
    counts = value["sample_counts"]
    if not isinstance(counts, dict) or set(counts) != set(STAGE_FIELDS):
        raise ValueError(f"invalid benchmark {label} sample counts")
    for field in STAGE_FIELDS:
        count = counts[field]
        if type(count) is not int or count < 0:
            raise ValueError(f"invalid benchmark {label} sample count")
    for percentile in BENCHMARK_PERCENTILES:
        block = value[percentile]
        if not isinstance(block, dict) or set(block) != set(STAGE_FIELDS):
            raise ValueError(f"invalid benchmark {label} {percentile}")
        for field in STAGE_FIELDS:
            parsed = _validated_ms(block[field], name=f"{label}.{percentile}.{field}")
            if parsed is None and counts[field] > 0:
                raise ValueError(f"missing benchmark {label} {percentile} stage")
            if parsed is not None and counts[field] == 0:
                raise ValueError(f"unexpected benchmark {label} {percentile} value")
    for field in STAGE_FIELDS:
        p50 = value["p50"][field]
        p95 = value["p95"][field]
        if p50 is not None and p95 is not None and p50 > p95:
            raise ValueError(f"benchmark {label} p50 exceeds p95")
