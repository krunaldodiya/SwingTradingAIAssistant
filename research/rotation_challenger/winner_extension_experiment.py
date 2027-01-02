#!/usr/bin/env python3
"""Pre-registered WIN-EXT-01 conditional winner extension experiment.

Research-only, read-only additive module for Issue #638 Milestone C. It wraps
the frozen ``NOVOL25_RETAIN`` review with the pre-registered winner-extension
rule frozen in
``docs/prd/2027-01-02-milestone-c-winner-extension-preregistration-prd.md`` and
replays the frozen Rotation-4 engine without changing any frozen file, default,
broker, order or scheduled behavior. The module never writes into a data root,
contains no private paths and makes no network calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Final

ROOT = Path(__file__).resolve().parents[2]
for _path in (ROOT, ROOT / "src", ROOT / "research" / "rotation_challenger"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import delivery_costs  # noqa: E402
import phase3_exit_retention as exit_retention  # noqa: E402
import portfolio_research as research  # noqa: E402
import reference_parity_runner as parity_runner  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import selective_pooled as pooled  # noqa: E402

SCHEMA: Final = "winner-extension-experiment@v1"
EXPERIMENT_ID: Final = "WIN-EXT-01"
RULE_VERSION: Final = "winner-extension-rule@v1"
ARTIFACT_DATE: Final = "2027-01-02"
PRD_COMMIT: Final = "0a76451ebabac5200da6c44e92abd0aa2ac627b9"
BASELINE_REVISION: Final = "35954ad33f27872d164c31bbe388198ad8409e00"
ISSUE_NUMBER: Final = 638
PRD_PATH: Final = (
    "docs/prd/2027-01-02-milestone-c-winner-extension-preregistration-prd.md"
)

WINDOW_START: Final = date(2015, 1, 1)
WINDOW_END: Final = date(2026, 12, 14)
EXPECTED_SESSIONS: Final = 2961
CAPITAL_INR: Final = 1_000_000.0
COST_LEVELS: Final = (25, 50)
CONTROL_PROFILE: Final = parity_runner.PROFILE_NOVOL
CONTROL_HASHES: Final = parity_runner.DEFAULT_EXPECTED_CONTROLS[CONTROL_PROFILE]

PEAK_GAIN_THRESHOLD: Final = 0.25
TREND_WINDOW: Final = 100
MAX_TARGET_WEIGHT: Final = 0.10
MAX_TARGET_NAMES: Final = 10
HALF_SPLIT: Final = date(2021, 1, 1)
EXTENSION_REGIMES: Final = frozenset({"sideways", "rally"})
SPLIT_RANGES: Final[dict[str, tuple[date, date]]] = {
    "2015_2020": (date(2015, 1, 1), date(2020, 12, 31)),
    "2021_2026": (date(2021, 1, 1), date(2026, 12, 14)),
}
SAMPLE_FLOOR: Final[dict[str, int]] = {
    "changed_review_days": 100,
    "changed_days_2015_2020": 30,
    "changed_days_2021_2026": 30,
    "distinct_retained_issuers": 20,
}
GATE_ORDER: Final = (
    "G0_CONTROL_PARITY",
    "G1_SAMPLE_FLOOR",
    "G2_NO_LEVERAGE_INVARIANTS",
    "G3_DRAWDOWN_CEILING",
    "G4_MATERIAL_IMPROVEMENT",
    "G5_NO_MATERIAL_REGRESSION",
    "G6_SPLITS",
    "G7_EXPECTANCY_AND_TAIL",
    "G8_TURNOVER_FEE_STRESS",
    "G9_CAUSALITY_PROVENANCE",
)
EVENT_HORIZONS: Final = (20, 60)

RULE_SPEC: Final[dict[str, Any]] = {
    "experiment_id": EXPERIMENT_ID,
    "version": RULE_VERSION,
    "decision_clock": "decision close t; earliest execution next open via frozen engine",
    "scope": (
        "held symbols absent from unchanged NOVOL25_RETAIN target B; one-for-one "
        "replacement of lowest-ranked new target at same weight"
    ),
    "regimes_extension": sorted(EXTENSION_REGIMES),
    "regimes_unchanged": ["bear", "unknown", "missing", "malformed", "other"],
    "episode_anchor": (
        "adjusted open on first BUY fill session after tracked position zero; "
        "reset on zero position or either side of transfers; sleeve from fills"
    ),
    "peak_gain_rule": "MFE = max(adjusted_close[entry_day..t]) / anchor - 1",
    "peak_gain_threshold": PEAK_GAIN_THRESHOLD,
    "open_return_rule": "u = adjusted_close[t] / anchor - 1 > 0 strictly",
    "trend_window_sessions": TREND_WINDOW,
    "trend_rule": "adjusted_close[t] > mean(adjusted_close[t-99..t]) strictly",
    "history_fail_closed": (
        "aligned valid adjusted close/high from entry through t and 100 aligned "
        "valid closes for SMA100; no unresolved corporate-action uncertainty day"
    ),
    "tie_break": ["highest_mfe", "earlier_entry_day", "lexicographic_symbol"],
    "max_extensions_per_review": 1,
    "displaced_target": (
        "lowest-ranked new target = largest rank index in frozen "
        "_novol25_rankings(context)"
    ),
    "weight_rule": (
        "retained symbol receives displaced new target weight; all other weights, "
        "symbols and order unchanged; retained appended"
    ),
    "sparse_slot_insertion": False,
    "within_review_target_sum": "equals control B within 1e-12; no exposure increase",
    "industry_cap_rule": (
        "result truthy-sector count <= max(2, count in control B) for every label"
    ),
    "mandatory_events_fail_closed": [
        "actions",
        "locks",
        "blocked",
        "announced",
        "transfers",
    ],
    "missing_data_fallback": "return control B unchanged for symbol/day; no imputation",
    "forbidden": [
        "leverage",
        "shorting",
        "derivatives",
        "new_symbols",
        "network",
        "lookahead",
    ],
}
RULE_SPEC_SHA256: Final = hashlib.sha256(
    json.dumps(
        RULE_SPEC, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
).hexdigest()

SOURCE_FILES: Final = (
    "winner_extension_experiment.py",
    "reference_parity_runner.py",
    "rotation_allocations.py",
    "phase3_exit_retention.py",
    "selective_pooled.py",
    "delivery_costs.py",
    "portfolio_research.py",
    "precommitted.py",
    "breadth_buffer_study.py",
)


def canonical_json(payload: Any) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    )


def canonical_digest(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprints() -> dict[str, str]:
    here = Path(__file__).resolve().parent
    output: dict[str, str] = {}
    for name in SOURCE_FILES:
        path = here / name
        if not path.is_file():
            raise FileNotFoundError(f"missing required source file: {name}")
        output[name] = sha256_file(path)
    return output


def sanitize_message(message: str, data_root: Path | None) -> str:
    text = str(message)
    if data_root is not None:
        for value in {str(data_root), str(Path(data_root).resolve())}:
            if value and value not in {"/", "."}:
                text = text.replace(value, "<DATA_ROOT>")
    return text.replace(str(Path.home()), "<HOME>")[:500]


def _uncertain_evidence(context: Any) -> Mapping[Any, Any]:
    if getattr(context, "panel_kind", "symmetric") != "corrected":
        return {}
    corrected = getattr(context, "corrected_ctx", None)
    if not isinstance(corrected, Mapping):
        raise ValueError("corrected context missing captured inputs")
    inputs = corrected.get("inputs")
    if not isinstance(inputs, tuple) or len(inputs) != 10:
        raise ValueError("corrected context inputs malformed")
    uncertain = inputs[8]
    if uncertain is None:
        return {}
    if not isinstance(uncertain, Mapping):
        raise ValueError("corrected context uncertain evidence malformed")
    return uncertain


def _uncertain_contains(uncertain: Mapping[Any, Any], day: date, symbol: str) -> bool:
    value = uncertain.get(day)
    if value is None:
        return False
    if isinstance(value, str):
        return value == symbol
    if not isinstance(value, (set, frozenset, list, tuple)):
        raise ValueError("malformed uncertainty day evidence")
    return symbol in value


def _series_for(context: Any, symbol: str) -> Any | None:
    features = getattr(context, "features", None)
    if not isinstance(features, (tuple, list)) or not features:
        return None
    series_map = features[0]
    if not isinstance(series_map, Mapping):
        return None
    return series_map.get(symbol)


def _bar_open_for_day(series: Any, day: date) -> float | None:
    date_to_idx = getattr(series, "date_to_idx", None)
    bars = getattr(series, "bars", None)
    if not isinstance(date_to_idx, Mapping) or not isinstance(bars, (list, tuple)):
        return None
    position = date_to_idx.get(day)
    if (
        not isinstance(position, int)
        or isinstance(position, bool)
        or position < 0
        or position >= len(bars)
    ):
        return None
    bar = bars[position]
    if getattr(bar, "session", None) != day:
        return None
    try:
        value = float(bar.open)
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return value


def _bar_close_high(bar: Any) -> tuple[float, float] | None:
    try:
        close = float(bar.close)
        high = float(bar.high)
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(close) or not math.isfinite(high) or close <= 0 or high <= 0:
        return None
    return close, high


def _bar_close(bar: Any) -> float | None:
    try:
        close = float(bar.close)
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(close) or close <= 0:
        return None
    return close


class EpisodeTracker:
    """Causal per-(sleeve, symbol) episode tracker from sequential fills."""

    def __init__(self, sleeves: Sequence[str]) -> None:
        self.sleeves = tuple(str(sleeve) for sleeve in sleeves)
        self.states: dict[tuple[str, str], dict[str, Any]] = {}
        self.sleeve_runtime: dict[str, dict[str, Any]] = {}
        self.processed_fills: Counter[str] = Counter()
        self.processed_transfer_days: Counter[str] = Counter()

    @staticmethod
    def _blank() -> dict[str, Any]:
        return {
            "status": None,
            "entry_day": None,
            "anchor": None,
            "position": 0,
        }

    def state_for(self, sleeve: str, symbol: str) -> dict[str, Any] | None:
        return self.states.get((str(sleeve), symbol))

    def _runtime(self, sleeve: str) -> dict[str, Any]:
        runtime = self.sleeve_runtime.get(sleeve)
        if runtime is None:
            runtime = {
                "fill_scan_pos": 0,
                "transfer_days": None,
                "transfer_cursor": 0,
                "transfer_container_malformed": False,
                "malformed_transfer_seen": False,
            }
            self.sleeve_runtime[sleeve] = runtime
        return runtime

    @staticmethod
    def _initialize_transfer_schedule(runtime: dict[str, Any], context: Any) -> None:
        transfers = getattr(context, "transfers", None)
        if transfers is None:
            runtime["transfer_days"] = []
            runtime["transfer_container_malformed"] = False
            return
        if not isinstance(transfers, Mapping):
            runtime["transfer_days"] = []
            runtime["transfer_container_malformed"] = True
            return
        days: list[date] = []
        malformed_key = False
        for key in transfers:
            if type(key) is not date:
                malformed_key = True
                continue
            days.append(key)
        days.sort()
        runtime["transfer_days"] = days
        runtime["transfer_container_malformed"] = malformed_key

    def consume_until(  # noqa: C901 - explicit per-sleeve sequential fill clock
        self,
        fills: Sequence[tuple[Any, ...]],
        day: date,
        context: Any,
        index: Mapping[date, int],
        *,
        sleeve: str,
    ) -> bool:
        """Consume one sleeve's fills and all transfer days through ``day``.

        The frozen engine executes sleeves sequentially and appends each
        sleeve's fills to one shared list. This method therefore scans only
        rows for ``sleeve`` starting at that sleeve's own cursor, ignores other
        sleeves' rows, and merges the sleeve's fills with all chronological
        transfer days <= ``day`` (fills before same-day close transfers).
        Returns True when malformed transfer evidence requires fail-closed.
        """
        sleeve_key = str(sleeve)
        runtime = self._runtime(sleeve_key)
        if runtime["transfer_days"] is None:
            self._initialize_transfer_schedule(runtime, context)
        fills_by_day: dict[date, list[Any]] = {}
        pos = int(runtime["fill_scan_pos"])
        while pos < len(fills):
            row = fills[pos]
            if not isinstance(row, (tuple, list)) or len(row) < 8:
                raise ValueError("malformed fill row")
            fill_day = row[0]
            if not isinstance(fill_day, date):
                raise ValueError("malformed fill session")
            row_sleeve = str(row[7])
            if row_sleeve != sleeve_key:
                pos += 1
                continue
            if fill_day > day:
                break
            fills_by_day.setdefault(fill_day, []).append(row)
            pos += 1
        runtime["fill_scan_pos"] = pos
        transfer_entries: dict[date, set[str] | None] = {}
        transfers = getattr(context, "transfers", None)
        days_list = runtime["transfer_days"]
        cursor = int(runtime["transfer_cursor"])
        while cursor < len(days_list) and days_list[cursor] <= day:
            transfer_day = days_list[cursor]
            parsed = (
                _parse_symbol_value(transfers.get(transfer_day))
                if isinstance(transfers, Mapping)
                else None
            )
            transfer_entries[transfer_day] = parsed
            cursor += 1
        runtime["transfer_cursor"] = cursor
        event_days = sorted(set(fills_by_day) | set(transfer_entries))
        for event_day in event_days:
            for row in fills_by_day.get(event_day, ()):
                self._process_fill(row, context, index)
                self.processed_fills[sleeve_key] += 1
            if event_day in transfer_entries:
                parsed = transfer_entries[event_day]
                if parsed is None:
                    runtime["malformed_transfer_seen"] = True
                else:
                    self.apply_transfers(parsed, sleeves=(sleeve_key,))
                    self.processed_transfer_days[sleeve_key] += 1
        return bool(
            runtime["transfer_container_malformed"]
            or runtime["malformed_transfer_seen"]
        )

    def _process_fill(  # noqa: C901 - explicit causal episode transition
        self,
        row: tuple[Any, ...] | list[Any],
        context: Any,
        index: Mapping[date, int],
    ) -> None:
        fill_day = row[0]
        symbol = str(row[2])
        side = str(row[3])
        try:
            quantity = int(row[4])
        except (TypeError, ValueError) as exc:
            raise ValueError("malformed fill quantity") from exc
        if quantity <= 0:
            raise ValueError("non-positive fill quantity")
        sleeve = str(row[7])
        key = (sleeve, symbol)
        state = self.states.get(key)
        if state is None:
            state = self._blank()
            self.states[key] = state
        if side == "BUY":
            if state["status"] is None and state["position"] <= 0:
                state["entry_day"] = fill_day
                anchor = None
                if fill_day in index:
                    series = _series_for(context, symbol)
                    if series is not None:
                        anchor = _bar_open_for_day(series, fill_day)
                if anchor is None:
                    state["status"] = "invalid"
                    state["anchor"] = None
                else:
                    state["status"] = "valid"
                    state["anchor"] = anchor
            state["position"] = int(state["position"]) + quantity
            return
        if side == "SELL":
            if state["status"] == "transfer_blocked":
                state["position"] = max(0, int(state["position"]) - quantity)
                return
            state["position"] = int(state["position"]) - quantity
            if state["position"] <= 0:
                self.states[key] = self._blank()
            return
        raise ValueError("malformed fill side")

    def apply_transfers(
        self, symbols: set[str], *, sleeves: Sequence[str] | None = None
    ) -> None:
        if not symbols:
            return
        targets = self.sleeves if sleeves is None else tuple(str(s) for s in sleeves)
        for sleeve in targets:
            for symbol in symbols:
                self.states[(sleeve, symbol)] = {
                    "status": "transfer_blocked",
                    "entry_day": None,
                    "anchor": None,
                    "position": 0,
                }

    def reset_sleeve_against_book(self, sleeve: str, book: Mapping[str, Any]) -> None:
        sleeve_key = str(sleeve)
        for key in list(self.states):
            if key[0] != sleeve_key:
                continue
            held = book.get(key[1], 0)
            if not isinstance(held, (int, float)) or isinstance(held, bool):
                held = 0
            if held <= 0:
                self.states[key] = self._blank()


def new_rule_stats() -> dict[str, Any]:
    return {
        "reviews": 0,
        "changed_review_days": 0,
        "changed_days": [],
        "changed_days_by_year": {},
        "changed_days_2015_2020": 0,
        "changed_days_2021_2026": 0,
        "retained_symbol_days": 0,
        "retained_events": 0,
        "retained_symbols": set(),
        "retained_issuers": set(),
        "displaced_symbol_days": 0,
        "displaced_events": 0,
        "displaced_symbols": set(),
        "deferred_full_exit_events": 0,
        "retained_weight_sum": 0.0,
        "held_dropped_symbol_days": 0,
        "qualified_symbol_days": 0,
        "selected_extension_days": 0,
        "multi_qualified_days": 0,
        "skipped_bear": 0,
        "skipped_unknown_regime": 0,
        "skipped_other_regime": 0,
        "skipped_event_symbol": 0,
        "skipped_event_malformed": 0,
        "skipped_sector_malformed": 0,
        "skipped_malformed_context": 0,
        "skipped_unknown_day": 0,
        "anchor_unavailable": 0,
        "episode_history_unavailable": 0,
        "sma100_unavailable": 0,
        "mfe_failed": 0,
        "open_return_failed": 0,
        "sma_trend_failed": 0,
        "no_new_target": 0,
        "missing_rank": 0,
        "industry_cap_blocked": 0,
        "invalid_control_weight": 0,
        "transform_invariant_checks": 0,
        "weight_sum_checks": 0,
        "transform_violations": [],
        "weight_violations": [],
        "symbol_count_violations": [],
        "weight_sum_violations": [],
        "consumed_fills_by_sleeve": {},
        "processed_transfer_days_by_sleeve": {},
        "events": [],
    }


def summarize_rule_stats(stats: Mapping[str, Any]) -> dict[str, Any]:
    changed_days = list(stats.get("changed_days", ()))
    by_year = {
        str(year): int(count)
        for year, count in sorted(stats.get("changed_days_by_year", {}).items())
    }

    def set_or_int(key: str) -> int:
        value = stats.get(key, 0)
        if isinstance(value, (set, frozenset, list, tuple)):
            return len(value)
        return int(value or 0)

    return {
        "reviews": int(stats.get("reviews", 0)),
        "changed_review_days": int(stats.get("changed_review_days", 0)),
        "changed_days_2015_2020": int(stats.get("changed_days_2015_2020", 0)),
        "changed_days_2021_2026": int(stats.get("changed_days_2021_2026", 0)),
        "changed_days_by_year": by_year,
        "changed_days_sha256": canonical_digest(sorted(changed_days)),
        "retained_symbol_days": int(stats.get("retained_symbol_days", 0)),
        "retained_events": int(stats.get("retained_events", 0)),
        "distinct_retained_symbols": set_or_int("retained_symbols"),
        "distinct_retained_issuers": set_or_int("retained_issuers"),
        "displaced_symbol_days": int(stats.get("displaced_symbol_days", 0)),
        "displaced_events": int(stats.get("displaced_events", 0)),
        "distinct_displaced_symbols": set_or_int("displaced_symbols"),
        "deferred_full_exit_events": int(stats.get("deferred_full_exit_events", 0)),
        "retained_weight_sum": float(stats.get("retained_weight_sum", 0.0)),
        "held_dropped_symbol_days": int(stats.get("held_dropped_symbol_days", 0)),
        "qualified_symbol_days": int(stats.get("qualified_symbol_days", 0)),
        "selected_extension_days": int(stats.get("selected_extension_days", 0)),
        "multi_qualified_days": int(stats.get("multi_qualified_days", 0)),
        "skipped_bear": int(stats.get("skipped_bear", 0)),
        "skipped_unknown_regime": int(stats.get("skipped_unknown_regime", 0)),
        "skipped_other_regime": int(stats.get("skipped_other_regime", 0)),
        "skipped_event_symbol": int(stats.get("skipped_event_symbol", 0)),
        "skipped_event_malformed": int(stats.get("skipped_event_malformed", 0)),
        "skipped_sector_malformed": int(stats.get("skipped_sector_malformed", 0)),
        "skipped_malformed_context": int(stats.get("skipped_malformed_context", 0)),
        "skipped_unknown_day": int(stats.get("skipped_unknown_day", 0)),
        "anchor_unavailable": int(stats.get("anchor_unavailable", 0)),
        "episode_history_unavailable": int(stats.get("episode_history_unavailable", 0)),
        "sma100_unavailable": int(stats.get("sma100_unavailable", 0)),
        "mfe_failed": int(stats.get("mfe_failed", 0)),
        "open_return_failed": int(stats.get("open_return_failed", 0)),
        "sma_trend_failed": int(stats.get("sma_trend_failed", 0)),
        "no_new_target": int(stats.get("no_new_target", 0)),
        "missing_rank": int(stats.get("missing_rank", 0)),
        "industry_cap_blocked": int(stats.get("industry_cap_blocked", 0)),
        "invalid_control_weight": int(stats.get("invalid_control_weight", 0)),
        "transform_invariant_checks": int(stats.get("transform_invariant_checks", 0)),
        "weight_sum_checks": int(stats.get("weight_sum_checks", 0)),
        "transform_violations": len(stats.get("transform_violations", ())),
        "weight_violations": len(stats.get("weight_violations", ())),
        "symbol_count_violations": len(stats.get("symbol_count_violations", ())),
        "weight_sum_violations": len(stats.get("weight_sum_violations", ())),
        "consumed_fills_by_sleeve": {
            str(sleeve): int(count)
            for sleeve, count in sorted(
                stats.get("consumed_fills_by_sleeve", {}).items()
            )
        },
        "processed_transfer_days_by_sleeve": {
            str(sleeve): int(count)
            for sleeve, count in sorted(
                stats.get("processed_transfer_days_by_sleeve", {}).items()
            )
        },
    }


def _parse_symbol_value(  # noqa: C901 - explicit fail-closed container parser
    value: Any, *, allow_numeric_mapping_values: bool = False
) -> set[str] | None:
    if value is None:
        return set()
    if isinstance(value, str):
        return {value}
    if isinstance(value, Mapping):
        out: set[str] = set()
        for key, item in value.items():
            if not isinstance(key, str):
                return None
            out.add(key)
            if isinstance(item, str):
                out.add(item)
            elif item is None:
                continue
            elif isinstance(item, (set, frozenset, list, tuple)) and all(
                isinstance(x, str) for x in item
            ):
                out.update(item)
            elif allow_numeric_mapping_values and isinstance(item, (int, float, bool)):
                continue
            else:
                return None
        return out
    if isinstance(value, (set, frozenset, list, tuple)) and all(
        isinstance(x, str) for x in value
    ):
        return set(value)
    return None


def _parse_events(context: Any, day: date) -> tuple[set[str] | None, set[str], bool]:
    symbols: set[str] = set()
    transfer_symbols: set[str] = set()
    for attr in ("actions", "locks", "blocked", "announced"):
        container = getattr(context, attr, None)
        if container is None:
            continue
        if not isinstance(container, Mapping):
            return None, set(), True
        parsed = _parse_symbol_value(
            container.get(day), allow_numeric_mapping_values=(attr == "actions")
        )
        if parsed is None:
            return None, set(), True
        symbols.update(parsed)
    transfers = getattr(context, "transfers", None)
    if transfers is not None:
        if not isinstance(transfers, Mapping):
            return None, set(), True
        parsed = _parse_symbol_value(transfers.get(day))
        if parsed is None:
            return None, set(), True
        transfer_symbols = set(parsed)
        symbols.update(parsed)
    return symbols, transfer_symbols, False


def _regime_label(context: Any, day: date) -> str | None:
    regimes = getattr(context, "regimes", None)
    if not isinstance(regimes, Mapping):
        return None
    entry = regimes.get(day)
    if isinstance(entry, (tuple, list)) and entry and isinstance(entry[0], str):
        return entry[0]
    return None


def _evaluate_episode(  # noqa: C901 - explicit fail-closed episode contract
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    entry_day: date,
    anchor: float,
    day: date,
    uncertain: Mapping[Any, Any],
) -> tuple[dict[str, float] | None, str | None]:
    days = getattr(context, "days", None)
    if not isinstance(days, (list, tuple)) or not days:
        return None, "episode_history_unavailable"
    idx = index.get(day)
    entry_idx = index.get(entry_day)
    if idx is None or entry_idx is None or entry_idx > idx:
        return None, "episode_history_unavailable"
    series = _series_for(context, symbol)
    if series is None:
        return None, "episode_history_unavailable"
    date_to_idx = getattr(series, "date_to_idx", None)
    bars = getattr(series, "bars", None)
    if not isinstance(date_to_idx, Mapping) or not isinstance(bars, (list, tuple)):
        return None, "episode_history_unavailable"
    start_pos = date_to_idx.get(entry_day)
    end_pos = date_to_idx.get(day)
    if (
        not isinstance(start_pos, int)
        or isinstance(start_pos, bool)
        or not isinstance(end_pos, int)
        or isinstance(end_pos, bool)
        or start_pos < 0
        or end_pos < start_pos
        or end_pos >= len(bars)
    ):
        return None, "episode_history_unavailable"
    span_days = list(days[entry_idx : idx + 1])
    if end_pos - start_pos != len(span_days) - 1:
        return None, "episode_history_unavailable"
    max_close = -math.inf
    close_t: float | None = None
    for offset, expected_day in enumerate(span_days):
        if _uncertain_contains(uncertain, expected_day, symbol):
            return None, "episode_history_unavailable"
        bar = bars[start_pos + offset]
        if getattr(bar, "session", None) != expected_day:
            return None, "episode_history_unavailable"
        parsed = _bar_close_high(bar)
        if parsed is None:
            return None, "episode_history_unavailable"
        close, _high = parsed
        if close > max_close:
            max_close = close
        if offset == len(span_days) - 1:
            close_t = close
    if close_t is None:
        return None, "episode_history_unavailable"
    if idx < TREND_WINDOW - 1:
        return None, "sma100_unavailable"
    sma_days = list(days[idx - TREND_WINDOW + 1 : idx + 1])
    sma_start_pos = end_pos - TREND_WINDOW + 1
    if len(sma_days) != TREND_WINDOW or sma_start_pos < 0:
        return None, "sma100_unavailable"
    total = 0.0
    for offset, expected_day in enumerate(sma_days):
        if _uncertain_contains(uncertain, expected_day, symbol):
            return None, "sma100_unavailable"
        bar = bars[sma_start_pos + offset]
        if getattr(bar, "session", None) != expected_day:
            return None, "sma100_unavailable"
        close = _bar_close(bar)
        if close is None:
            return None, "sma100_unavailable"
        total += close
    sma100 = total / float(TREND_WINDOW)
    mfe = max_close / anchor - 1.0
    open_return = close_t / anchor - 1.0
    return {
        "mfe": mfe,
        "u": open_return,
        "close": close_t,
        "sma100": sma100,
    }, None


def _sector_label(sectors: Mapping[str, Any], symbol: str) -> str | None:
    value = sectors.get(symbol)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("malformed sector label")
    return value if value else None


def _sector_counts(
    symbols: Sequence[str], sectors: Mapping[str, Any]
) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for symbol in symbols:
        label = _sector_label(sectors, symbol)
        if label is not None:
            counts[label] += 1
    return dict(counts)


def _record_changed_day(stats: dict[str, Any], day: date) -> None:
    stats["changed_review_days"] = int(stats.get("changed_review_days", 0)) + 1
    changed_days = stats.setdefault("changed_days", [])
    if isinstance(changed_days, list):
        changed_days.append(day.isoformat() if isinstance(day, date) else str(day))
    by_year = stats.setdefault("changed_days_by_year", {})
    if isinstance(by_year, dict) and isinstance(day, date):
        key = str(day.year)
        by_year[key] = int(by_year.get(key, 0)) + 1
    if isinstance(day, date):
        half = "2015_2020" if day < HALF_SPLIT else "2021_2026"
        key = f"changed_days_{half}"
        stats[key] = int(stats.get(key, 0)) + 1


def _issuer_id(context: Any, symbol: str) -> str:
    security_ids = getattr(context, "security_ids", None)
    if isinstance(security_ids, Mapping):
        value = security_ids.get(symbol)
        if isinstance(value, str) and value:
            return value
    return symbol


def apply_winner_extension(  # noqa: C901 - explicit frozen decision rule
    base_result: Mapping[str, float],
    book: Mapping[str, int],
    day: date,
    context: Any,
    index: Mapping[date, int],
    rankings: Mapping[int, list[str]],
    schedule: Mapping[date, Any],
    tracker: EpisodeTracker,
    fills: Sequence[tuple[Any, ...]],
    stats: dict[str, Any],
) -> dict[str, float]:
    """Apply the pre-registered winner-extension rule to one control target map."""
    stats["reviews"] = int(stats.get("reviews", 0)) + 1
    base = dict(base_result)
    for symbol, weight in base.items():
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("invalid control target symbol")
        if not isinstance(weight, (int, float)) or not math.isfinite(float(weight)):
            raise ValueError("invalid control target weight")
        if float(weight) <= 0:
            raise ValueError("invalid control target weight")
    sleeve_value = schedule.get(day) if isinstance(schedule, Mapping) else None
    if sleeve_value is None:
        stats["skipped_unknown_day"] = int(stats.get("skipped_unknown_day", 0)) + 1
        return base
    sleeve = str(sleeve_value)
    transfer_malformed = tracker.consume_until(
        fills, day, context, index, sleeve=sleeve
    )
    tracker.reset_sleeve_against_book(sleeve, book)
    label = _regime_label(context, day)
    if label == "bear":
        stats["skipped_bear"] = int(stats.get("skipped_bear", 0)) + 1
        return base
    if label not in EXTENSION_REGIMES:
        key = (
            "skipped_unknown_regime"
            if label in {None, "unknown"}
            else "skipped_other_regime"
        )
        stats[key] = int(stats.get(key, 0)) + 1
        return base
    event_symbols, _transfer_symbols, event_malformed = _parse_events(context, day)
    if event_malformed or transfer_malformed or event_symbols is None:
        stats["skipped_event_malformed"] = (
            int(stats.get("skipped_event_malformed", 0)) + 1
        )
        return base
    sectors = getattr(context, "sectors", None)
    if not isinstance(sectors, Mapping):
        stats["skipped_sector_malformed"] = (
            int(stats.get("skipped_sector_malformed", 0)) + 1
        )
        return base
    try:
        sector_counts = _sector_counts(list(base), sectors)
    except ValueError:
        stats["skipped_sector_malformed"] = (
            int(stats.get("skipped_sector_malformed", 0)) + 1
        )
        return base
    try:
        uncertain = _uncertain_evidence(context)
    except ValueError:
        stats["skipped_malformed_context"] = (
            int(stats.get("skipped_malformed_context", 0)) + 1
        )
        return base
    qualified: list[dict[str, Any]] = []
    for symbol in sorted(book):
        if symbol in base:
            continue
        held = book.get(symbol, 0)
        if not isinstance(held, (int, float)) or isinstance(held, bool) or held <= 0:
            continue
        stats["held_dropped_symbol_days"] = (
            int(stats.get("held_dropped_symbol_days", 0)) + 1
        )
        if symbol in event_symbols:
            stats["skipped_event_symbol"] = (
                int(stats.get("skipped_event_symbol", 0)) + 1
            )
            continue
        state = tracker.state_for(sleeve, symbol)
        if state is None or state.get("status") != "valid":
            stats["anchor_unavailable"] = int(stats.get("anchor_unavailable", 0)) + 1
            continue
        entry_day = state.get("entry_day")
        anchor = state.get("anchor")
        if (
            not isinstance(entry_day, date)
            or not isinstance(anchor, (int, float))
            or isinstance(anchor, bool)
            or not math.isfinite(float(anchor))
            or float(anchor) <= 0
        ):
            stats["anchor_unavailable"] = int(stats.get("anchor_unavailable", 0)) + 1
            continue
        try:
            evaluation, reason = _evaluate_episode(
                context,
                index,
                symbol,
                entry_day,
                float(anchor),
                day,
                uncertain,
            )
        except ValueError:
            stats["skipped_malformed_context"] = (
                int(stats.get("skipped_malformed_context", 0)) + 1
            )
            return base
        if evaluation is None:
            key = reason or "episode_history_unavailable"
            stats[key] = int(stats.get(key, 0)) + 1
            continue
        if evaluation["mfe"] < PEAK_GAIN_THRESHOLD:
            stats["mfe_failed"] = int(stats.get("mfe_failed", 0)) + 1
            continue
        if not evaluation["u"] > 0.0:
            stats["open_return_failed"] = int(stats.get("open_return_failed", 0)) + 1
            continue
        if not evaluation["close"] > evaluation["sma100"]:
            stats["sma_trend_failed"] = int(stats.get("sma_trend_failed", 0)) + 1
            continue
        qualified.append(
            {
                "symbol": symbol,
                "mfe": evaluation["mfe"],
                "u": evaluation["u"],
                "entry_day": entry_day,
                "anchor": float(anchor),
            }
        )
    if not qualified:
        return base
    stats["qualified_symbol_days"] = int(stats.get("qualified_symbol_days", 0)) + len(
        qualified
    )
    if len(qualified) > 1:
        stats["multi_qualified_days"] = int(stats.get("multi_qualified_days", 0)) + 1
    chosen = min(
        qualified, key=lambda item: (-item["mfe"], item["entry_day"], item["symbol"])
    )
    retained = str(chosen["symbol"])
    new_targets = [symbol for symbol in base if book.get(symbol, 0) <= 0]
    if not new_targets:
        stats["no_new_target"] = int(stats.get("no_new_target", 0)) + 1
        return base
    day_idx = index.get(day)
    rank_list = rankings.get(day_idx) if day_idx is not None else None
    if not isinstance(rank_list, (list, tuple)) or not all(
        isinstance(symbol, str) for symbol in rank_list
    ):
        stats["missing_rank"] = int(stats.get("missing_rank", 0)) + 1
        return base
    rank_position: dict[str, int] = {}
    for position, symbol in enumerate(rank_list):
        if symbol in rank_position:
            stats["missing_rank"] = int(stats.get("missing_rank", 0)) + 1
            return base
        rank_position[symbol] = position
    if any(symbol not in rank_position for symbol in new_targets):
        stats["missing_rank"] = int(stats.get("missing_rank", 0)) + 1
        return base
    displaced = max(new_targets, key=lambda symbol: rank_position[symbol])
    try:
        retained_sector = _sector_label(sectors, retained)
        displaced_sector = _sector_label(sectors, displaced)
    except ValueError:
        stats["skipped_sector_malformed"] = (
            int(stats.get("skipped_sector_malformed", 0)) + 1
        )
        return base
    if (
        retained_sector is not None
        and retained_sector != displaced_sector
        and sector_counts.get(retained_sector, 0) >= 2
    ):
        stats["industry_cap_blocked"] = int(stats.get("industry_cap_blocked", 0)) + 1
        return base
    weight = float(base[displaced])
    max_base_weight = max(float(value) for value in base.values())
    if (
        not math.isfinite(weight)
        or weight <= 0
        or weight > max_base_weight + 1e-12
        or weight > MAX_TARGET_WEIGHT + 1e-12
    ):
        stats["invalid_control_weight"] = (
            int(stats.get("invalid_control_weight", 0)) + 1
        )
        return base
    result = dict(base)
    result.pop(displaced)
    result[retained] = weight
    stats["selected_extension_days"] = int(stats.get("selected_extension_days", 0)) + 1
    stats["retained_symbol_days"] = int(stats.get("retained_symbol_days", 0)) + 1
    stats["retained_events"] = int(stats.get("retained_events", 0)) + 1
    stats["displaced_symbol_days"] = int(stats.get("displaced_symbol_days", 0)) + 1
    stats["displaced_events"] = int(stats.get("displaced_events", 0)) + 1
    stats["deferred_full_exit_events"] = (
        int(stats.get("deferred_full_exit_events", 0)) + 1
    )
    stats["retained_weight_sum"] = float(stats.get("retained_weight_sum", 0.0)) + (
        weight
    )
    retained_symbols = stats.setdefault("retained_symbols", set())
    if isinstance(retained_symbols, set):
        retained_symbols.add(retained)
    retained_issuers = stats.setdefault("retained_issuers", set())
    if isinstance(retained_issuers, set):
        retained_issuers.add(_issuer_id(context, retained))
    displaced_symbols = stats.setdefault("displaced_symbols", set())
    if isinstance(displaced_symbols, set):
        displaced_symbols.add(displaced)
    _record_changed_day(stats, day)
    events = stats.setdefault("events", [])
    if isinstance(events, list):
        events.append(
            {
                "day": day,
                "sleeve": sleeve,
                "retained": retained,
                "displaced": displaced,
                "weight": weight,
                "mfe": float(chosen["mfe"]),
                "entry_day": chosen["entry_day"],
            }
        )
    return result


def _validate_transform_result(  # noqa: C901 - explicit invariant audit
    base: Mapping[str, float],
    result: Mapping[str, float],
    day: date,
    stats: dict[str, Any],
) -> None:
    stats["transform_invariant_checks"] = (
        int(stats.get("transform_invariant_checks", 0)) + 1
    )
    stats["weight_sum_checks"] = int(stats.get("weight_sum_checks", 0)) + 1
    violations: list[str] = []
    weight_violations: list[str] = []
    symbol_count_violations: list[str] = []
    weight_sum_violations: list[str] = []
    day_text = day.isoformat() if isinstance(day, date) else str(day)
    if len(result) > MAX_TARGET_NAMES:
        symbol_count_violations.append(day_text)
    if len(result) != len(base):
        symbol_count_violations.append(day_text)
    for weight in result.values():
        if (
            not isinstance(weight, (int, float))
            or not math.isfinite(float(weight))
            or float(weight) <= 0
            or float(weight) > MAX_TARGET_WEIGHT + 1e-12
        ):
            weight_violations.append(day_text)
            break
    if base:
        base_max = max(float(value) for value in base.values())
        if result and max(float(value) for value in result.values()) > base_max + 1e-12:
            weight_violations.append(day_text)
    base_sum = math.fsum(float(value) for value in base.values())
    result_sum = math.fsum(float(value) for value in result.values())
    if abs(result_sum - base_sum) > 1e-12:
        weight_sum_violations.append(day_text)
    if list(result.items()) != list(base.items()):
        base_keys = list(base)
        result_keys = list(result)
        removed = [symbol for symbol in base_keys if symbol not in result]
        added = [symbol for symbol in result_keys if symbol not in base]
        if len(removed) != 1 or len(added) != 1:
            violations.append(day_text)
        else:
            displaced, retained = removed[0], added[0]
            expected_keys = [symbol for symbol in base_keys if symbol != displaced]
            expected_keys.append(retained)
            if result_keys != expected_keys:
                violations.append(day_text)
            if abs(float(result[retained]) - float(base[displaced])) > 1e-12:
                weight_violations.append(day_text)
            for symbol in base_keys:
                if symbol == displaced:
                    continue
                if symbol not in result or float(result[symbol]) != float(base[symbol]):
                    violations.append(day_text)
    for key, values in (
        ("transform_violations", violations),
        ("weight_violations", weight_violations),
        ("symbol_count_violations", symbol_count_violations),
        ("weight_sum_violations", weight_sum_violations),
    ):
        if values:
            existing = stats.setdefault(key, [])
            if isinstance(existing, list):
                existing.extend(values)


def build_rule_review(
    base_review: Callable[[date, dict[str, int], dict[str, float]], Any],
    context: Any,
    index: Mapping[date, int],
    rankings: Mapping[int, list[str]],
    schedule: Mapping[date, Any],
    fills: Sequence[tuple[Any, ...]],
    tracker: EpisodeTracker,
    stats: dict[str, Any],
) -> Callable[[date, dict[str, int], dict[str, float]], dict[str, float]]:
    """Wrap the frozen review with the pre-registered winner-extension rule."""

    def review(
        day: date, book: dict[str, int], weights: dict[str, float]
    ) -> dict[str, float]:
        base_result = dict(base_review(day, book, weights) or {})
        result = apply_winner_extension(
            base_result,
            book,
            day,
            context,
            index,
            rankings,
            schedule,
            tracker,
            fills,
            stats,
        )
        _validate_transform_result(base_result, result, day, stats)
        return result

    review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
    review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
    review.transform_stats = stats  # type: ignore[attr-defined]
    return review


class _RankView:
    """Expose frozen context attributes while replacing rankings."""

    def __init__(self, context: Any, rankings: Mapping[int, list[str]]) -> None:
        self._context = context
        self._rankings = rankings

    def __getattr__(self, name: str) -> Any:
        return getattr(self._context, name)

    @property
    def rankings(self) -> Mapping[int, list[str]]:
        return self._rankings


def run_novol25_replay_with_transform(  # noqa: C901 - mirrors frozen replay loop
    context: Any,
    rankings: Mapping[int, list[str]],
    *,
    flags: Mapping[date, bool],
    cost_bps: int,
    enable_rule: bool,
) -> tuple[Any, dict[str, Any] | None]:
    """Replay NOVOL25_RETAIN exactly, optionally wrapping its review rule."""
    days = list(context.days)
    extra = allocation.EXTRA_BY_COST[cost_bps]
    spec = allocation.variant_spec(4)
    (
        panel_run,
        features,
        _orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = allocation._selected_context_data(context, days)
    idx_map = exit_retention.day_index(context)
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []
    stats = new_rule_stats() if enable_rule else None
    tracker: EpisodeTracker | None = None

    with allocation.phase_context(spec.phases) as phases:
        schedule = research.daily_rank_first_schedule(days)
        base_review = pooled.make_selective_review(
            context.regimes,
            rankings,
            context.indices,
            context.sectors,
            flags,
            announced=context.announced if context.panel_kind == "corrected" else None,
        )
        retain_fn = exit_retention.build_review_transform(
            base_review,
            _RankView(context, rankings),
            idx_map,
            "RETAIN_TOP20_REPLACEMENT",
        )
        rule_review = None
        if stats is not None:
            tracker = EpisodeTracker(tuple(str(phase) for phase in spec.phases))
            rule_review = build_rule_review(
                retain_fn,
                context,
                idx_map,
                rankings,
                schedule,
                fills,
                tracker,
                stats,
            )

        def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
            if rule_review is None:
                result = dict(retain_fn(day, book, weights) or {})
            else:
                result = rule_review(day, book, weights)
            if len(review_log) < 20000:
                review_log.append(
                    {
                        "day": day,
                        "book": dict(book),
                        "input_weights": dict(weights),
                        "target_weights": dict(result),
                        "target_exposure": float(sum(result.values())),
                    }
                )
            return result

        review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
        review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
        execution: Any = delivery_costs.DeliveryExecution(
            fills, context.security_ids, extra_bps=extra
        )
        capacity: Any = allocation.corrected.capacity
        budget = capacity.AuditedBudget(context.prior_reference)
        guard = capacity.VerifiedMarks(context.marks or {}, context.verified or {})
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            context.orders,
            "breadth_buffer",
            0,
            allocation.CAPITAL,
            actions,
            locks,
            entry_blocked=blocked,
            announced_exits=announced,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            terminal_state=terminal,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            selection_events=events,
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=execution,
            gap_marks=guard,
            delivery_capacity_v2=True,
        )
    replay = allocation.ReplayResult(
        allocations=4,
        variant="Rotation-4",
        cost_bps=cost_bps,
        extra_round_trip_bps=extra,
        gross=False,
        year=None,
        days=days,
        curve=list(curve),
        fills=list(fills),
        review=base_review,
        selection_events=events,
        terminal=terminal,
        budget=budget,
        elapsed_s=0.0,
        phases=phases,
        review_record=dict(getattr(base_review, "record", {})),
        review_counts=dict(getattr(base_review, "counts", {})),
        guard=guard,
        execution=execution,
        review_targets=review_log,
    )
    if stats is not None and tracker is not None:
        stats["consumed_fills_by_sleeve"] = {
            sleeve: int(tracker.processed_fills.get(sleeve, 0))
            for sleeve in tracker.sleeves
        }
        stats["processed_transfer_days_by_sleeve"] = {
            sleeve: int(tracker.processed_transfer_days.get(sleeve, 0))
            for sleeve in tracker.sleeves
        }
    return replay, stats


def replay_hashes(replay: Any) -> dict[str, str]:
    return {
        "nav_sha256": research.paper_digest(list(replay.curve)),
        "fills_sha256": research.paper_digest(
            [[str(day), *row] for day, *row in replay.fills]
        ),
        "decisions_sha256": parity_runner.decision_digest(
            getattr(replay, "review_targets", ())
        ),
    }


def verify_control_hashes(context: Any, replay: Any, cost_bps: int) -> dict[str, Any]:
    expected = CONTROL_HASHES[str(cost_bps)]
    observed = replay_hashes(replay)
    checks = {
        "nav_sha256": observed["nav_sha256"] == expected["nav_sha256"],
        "fills_sha256": observed["fills_sha256"] == expected["fills_sha256"],
    }
    return {
        "cost_bps": cost_bps,
        "expected": {
            "nav_sha256": expected["nav_sha256"],
            "fills_sha256": expected["fills_sha256"],
        },
        "observed": observed,
        "checks": checks,
        "passed": bool(all(checks.values())),
        "window": {
            "start": str(replay.days[0]) if replay.days else None,
            "end": str(replay.days[-1]) if replay.days else None,
            "sessions": len(replay.days),
        },
        "context_sha256": getattr(context, "context_sha256", None),
        "context_data_sha256": getattr(context, "data_sha256", None),
        "fill_count": len(replay.fills),
        "decision_count": len(getattr(replay, "review_targets", ())),
    }


def _tail_metrics(
    curve: Sequence[float], days: Sequence[date], trips: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    if len(curve) != len(days) + 1 or not days:
        raise ValueError("curve/day alignment mismatch")
    returns = [curve[i + 1] / curve[i] - 1.0 for i in range(len(days))]
    ordered = sorted(returns)
    cvar = (
        100.0 * statistics.fmean(ordered[: max(1, math.ceil(0.05 * len(ordered)))])
        if len(ordered) >= 20
        else None
    )
    pnls = [float(trip["net_pnl"]) for trip in trips]
    return {
        "worst_day_return_pct": 100.0 * min(returns) if returns else None,
        "cvar_95_daily_pct": cvar,
        "largest_losing_trade_inr": min(pnls) if pnls else None,
        "largest_winning_trade_inr": max(pnls) if pnls else None,
        "positive_day_count": sum(value > 0 for value in returns),
        "negative_day_count": sum(value < 0 for value in returns),
    }


def extract_metrics(context: Any, replay: Any, cost_bps: int) -> dict[str, Any]:
    """Compute the pre-registered metric set for one replay and cost arm."""
    metrics = allocation.compact_account_metrics(context, replay, cost_bps=cost_bps)
    performance = metrics["performance"]
    daily = metrics["daily_rows"]
    trips = allocation.closed_trips(context, replay)
    tail = _tail_metrics(replay.curve, replay.days, trips)
    exposures = [float(row["exposure_pct"]) for row in daily]
    cash_values = [float(row.get("cash", 0.0)) for row in daily]
    monthly = performance.get("monthly_returns", [])
    worst_month = (
        min(float(row["net_return_pct"]) for row in monthly) if monthly else None
    )
    splits: dict[str, Any] = {}
    for name, (start, end) in SPLIT_RANGES.items():
        summary = allocation._period_summary(
            replay.days,
            daily,
            replay.curve,
            trips,
            metrics["costs"],
            start,
            end,
        )
        splits[name] = summary
    ex_2021 = performance.get("performance_excluding_2021", {})
    splits["ex_2021"] = {
        "start": str(replay.days[0]),
        "end": str(replay.days[-1]),
        "sessions": len(replay.days) - sum(day.year == 2021 for day in replay.days),
        "net_cagr_pct": ex_2021.get("annualized_cagr_pct"),
        "method": ex_2021.get("method"),
    }
    return {
        "cost_bps": cost_bps,
        "ending_equity_inr": float(metrics["ending_equity_inr"]),
        "net_cagr_pct": float(metrics["net_cagr_pct"]),
        "total_return_pct": float(performance["cumulative_return_pct"]),
        "win_rate_pct": (
            None if metrics["win_rate_pct"] is None else float(metrics["win_rate_pct"])
        ),
        "closed_trades": int(performance["closed_round_trips"]),
        "winning_trades": int(performance["closed_wins"]),
        "losing_trades": int(performance["closed_losses"]),
        "profit_factor": (
            None
            if performance["profit_factor"] is None
            else float(performance["profit_factor"])
        ),
        "expectancy_per_trade_inr": (
            None
            if performance["expectancy_per_trade_inr"] is None
            else float(performance["expectancy_per_trade_inr"])
        ),
        "average_winning_trade_inr": performance["average_winning_trade_inr"],
        "average_losing_trade_inr": performance["average_losing_trade_inr"],
        "largest_losing_trade_inr": tail["largest_losing_trade_inr"],
        "largest_winning_trade_inr": tail["largest_winning_trade_inr"],
        "max_drawdown_pct": float(metrics["max_drawdown_pct"]),
        "drawdown_peak": performance["drawdown_peak"],
        "drawdown_trough": performance["drawdown_trough"],
        "drawdown_recovery": performance["drawdown_recovery"],
        "drawdown_peak_to_trough_sessions": performance[
            "drawdown_peak_to_trough_sessions"
        ],
        "drawdown_peak_to_recovery_sessions": performance[
            "drawdown_peak_to_recovery_sessions"
        ],
        "drawdown_trough_to_recovery_sessions": performance[
            "drawdown_trough_to_recovery_sessions"
        ],
        "sharpe_ratio": performance["sharpe_ratio_rf0"],
        "sortino_ratio": performance["sortino_ratio_rf0"],
        "calmar_ratio": performance["calmar_ratio"],
        "annualized_volatility_pct": performance["annualized_volatility_pct"],
        "turnover_inr": float(metrics["turnover_inr"]),
        "fees_inr": float(metrics["fees_inr"]),
        "fill_count": int(metrics["fill_count"]),
        "mean_exposure_pct": statistics.fmean(exposures),
        "median_exposure_pct": statistics.median(exposures),
        "minimum_exposure_pct": min(exposures),
        "maximum_exposure_pct": max(exposures),
        "mean_idle_cash_pct": statistics.fmean(
            100.0 * cash_values[i] / replay.curve[i + 1]
            for i in range(len(cash_values))
        ),
        "time_in_market_pct": 100.0
        * sum(value > 0 for value in exposures)
        / len(exposures),
        "minimum_cash_inr": min(cash_values),
        "maximum_invested_pct": max(exposures),
        "worst_day_return_pct": tail["worst_day_return_pct"],
        "cvar_95_daily_pct": tail["cvar_95_daily_pct"],
        "worst_month_return_pct": worst_month,
        "positive_years": int(performance["positive_years"]),
        "negative_years": int(performance["negative_years"]),
        "annual_return_pct": dict(performance["annual_return_pct"]),
        "nav_sha256": metrics["nav_sha256"],
        "fills_sha256": metrics["fills_sha256"],
        "reconciliation": dict(metrics["reconciliation"]),
        "splits": splits,
    }


def _scaled_summary(
    control: Mapping[str, Any],
    arm: Mapping[str, Any],
) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    for key in (
        "net_cagr_pct",
        "win_rate_pct",
        "max_drawdown_pct",
        "ending_equity_inr",
        "fees_inr",
        "turnover_inr",
        "mean_exposure_pct",
        "median_exposure_pct",
        "expectancy_per_trade_inr",
        "profit_factor",
        "sharpe_ratio",
        "sortino_ratio",
        "calmar_ratio",
        "fill_count",
        "closed_trades",
        "largest_losing_trade_inr",
        "largest_winning_trade_inr",
        "worst_day_return_pct",
        "cvar_95_daily_pct",
    ):
        base = control.get(key)
        value = arm.get(key)
        if isinstance(base, (int, float)) and isinstance(value, (int, float)):
            delta[key] = float(value) - float(base)
        else:
            delta[key] = None
    delta["net_cagr_delta_pp"] = delta.get("net_cagr_pct")
    delta["win_rate_delta_pp"] = delta.get("win_rate_pct")
    control_dd = control.get("max_drawdown_pct")
    arm_dd = arm.get("max_drawdown_pct")
    delta["drawdown_improvement_pp"] = (
        float(control_dd) - float(arm_dd)
        if isinstance(control_dd, (int, float)) and isinstance(arm_dd, (int, float))
        else None
    )
    return {"delta": delta}


def _build_splits(
    control_metrics: Mapping[str, Any], arm_metrics: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    control_splits = control_metrics.get("splits", {})
    arm_splits = arm_metrics.get("splits", {})
    deltas: dict[str, Any] = {}
    for name in ("2015_2020", "2021_2026", "ex_2021"):
        c_row = control_splits.get(name) or {}
        a_row = arm_splits.get(name) or {}
        c_cagr = c_row.get("net_cagr_pct")
        a_cagr = a_row.get("net_cagr_pct")
        deltas[name] = {
            "control_net_cagr_pct": c_cagr,
            "arm_net_cagr_pct": a_cagr,
            "net_cagr_delta_pp": (
                float(a_cagr) - float(c_cagr)
                if isinstance(c_cagr, (int, float)) and isinstance(a_cagr, (int, float))
                else None
            ),
        }
    return deltas, {"control": control_splits, "arm": arm_splits, "deltas": deltas}


def changed_fill_accounting(
    control_replay: Any,
    arm_replay: Any,
    retained_symbols: set[str] | frozenset[str] | None = None,
    displaced_symbols: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:  # noqa: C901 - explicit changed-path accounting
    control_fills = list(control_replay.fills)
    arm_fills = list(arm_replay.fills)

    def norm(row: tuple[Any, ...]) -> tuple[Any, ...]:
        day = str(row[0])
        return (
            day,
            row[1],
            row[2],
            row[3],
            int(row[4]),
            float(row[5]),
            float(row[6]),
            str(row[7]),
        )

    control_rows = [norm(row) for row in control_fills]
    arm_rows = [norm(row) for row in arm_fills]
    control_counter = Counter(control_rows)
    arm_counter = Counter(arm_rows)
    extra = arm_counter - control_counter
    missing = control_counter - arm_counter
    extra_count = sum(extra.values())
    missing_count = sum(missing.values())
    changed_days: set[str] = set()
    modified_keys = 0
    control_by_key: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    arm_by_key: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    for row in control_rows:
        control_by_key[(row[0], row[1], row[2], row[3], row[7])] = row
    for row in arm_rows:
        arm_by_key[(row[0], row[1], row[2], row[3], row[7])] = row
    for key in sorted(set(control_by_key) & set(arm_by_key)):
        if control_by_key[key] != arm_by_key[key]:
            modified_keys += 1
            changed_days.add(key[0])
    for rows in (extra, missing):
        for row in rows:
            changed_days.add(row[0])

    def side_totals(rows: list[tuple[Any, ...]]) -> dict[str, float]:
        return {
            "buy_notional_inr": sum(r[4] * r[5] for r in rows if r[3] == "BUY"),
            "sell_notional_inr": sum(r[4] * r[5] for r in rows if r[3] == "SELL"),
            "fees_inr": sum(r[6] for r in rows),
            "buy_fills": float(sum(r[3] == "BUY" for r in rows)),
            "sell_fills": float(sum(r[3] == "SELL" for r in rows)),
        }

    c_tot = side_totals(control_rows)
    a_tot = side_totals(arm_rows)
    retained = set(retained_symbols or ())
    displaced = set(displaced_symbols or ())
    retained_control_rows = [r for r in control_rows if r[2] in retained]
    retained_arm_rows = [r for r in arm_rows if r[2] in retained]
    displaced_control_rows = [r for r in control_rows if r[2] in displaced]
    displaced_arm_rows = [r for r in arm_rows if r[2] in displaced]
    rc_tot = side_totals(retained_control_rows)
    ra_tot = side_totals(retained_arm_rows)
    dc_tot = side_totals(displaced_control_rows)
    da_tot = side_totals(displaced_arm_rows)
    return {
        "control_fill_count": len(control_rows),
        "arm_fill_count": len(arm_rows),
        "extra_fills_in_arm": extra_count,
        "missing_fills_in_arm": missing_count,
        "changed_fill_events_symmetric_difference": extra_count + missing_count,
        "modified_fill_keys": modified_keys,
        "changed_fill_days": len(changed_days),
        "incremental_buy_notional_inr": a_tot["buy_notional_inr"]
        - c_tot["buy_notional_inr"],
        "incremental_sell_notional_inr": a_tot["sell_notional_inr"]
        - c_tot["sell_notional_inr"],
        "incremental_fees_inr": a_tot["fees_inr"] - c_tot["fees_inr"],
        "arm_buy_fills": int(a_tot["buy_fills"]),
        "arm_sell_fills": int(a_tot["sell_fills"]),
        "control_buy_fills": int(c_tot["buy_fills"]),
        "control_sell_fills": int(c_tot["sell_fills"]),
        "retained_symbol_control_fills": len(retained_control_rows),
        "retained_symbol_arm_fills": len(retained_arm_rows),
        "retained_symbol_control_sell_notional_inr": rc_tot["sell_notional_inr"],
        "retained_symbol_arm_sell_notional_inr": ra_tot["sell_notional_inr"],
        "displaced_symbol_control_buy_notional_inr": dc_tot["buy_notional_inr"],
        "displaced_symbol_arm_buy_notional_inr": da_tot["buy_notional_inr"],
    }


def exposure_matched_diagnostic(
    control_curve: Sequence[float],
    control_days: Sequence[date],
    *,
    control_mean_exposure_pct: float,
    arm_mean_exposure_pct: float,
    control_cagr_pct: float,
    arm_cagr_pct: float,
) -> dict[str, Any]:
    """Deterministic exposure-scaled control diagnostic (not tradeable)."""
    if not control_days or len(control_curve) != len(control_days) + 1:
        raise ValueError("curve/day alignment mismatch")
    if not math.isfinite(control_mean_exposure_pct) or control_mean_exposure_pct <= 0:
        return {"status": "UNAVAILABLE", "reason": "NON_POSITIVE_CONTROL_EXPOSURE"}
    if not math.isfinite(arm_mean_exposure_pct) or arm_mean_exposure_pct <= 0:
        return {"status": "UNAVAILABLE", "reason": "NON_POSITIVE_ARM_EXPOSURE"}
    scale = arm_mean_exposure_pct / control_mean_exposure_pct
    scaled = [float(control_curve[0])]
    for i in range(len(control_days)):
        daily_return = control_curve[i + 1] / control_curve[i] - 1.0
        factor = 1.0 + scale * daily_return
        if not math.isfinite(factor) or factor <= 0:
            return {"status": "UNAVAILABLE", "reason": "NON_POSITIVE_SCALED_PATH"}
        scaled.append(scaled[-1] * factor)
    scaled_cagr = allocation.cagr_pct(scaled, list(control_days))
    scaled_dd = allocation.max_drawdown_pct(scaled)
    return {
        "status": "DIAGNOSTIC_ONLY",
        "formula": "r_scaled_t = (mean_exposure_arm_pct / mean_exposure_control_pct) * r_control_t; cash earns 0",
        "exposure_scale_k": scale,
        "control_mean_exposure_pct": float(control_mean_exposure_pct),
        "arm_mean_exposure_pct": float(arm_mean_exposure_pct),
        "control_cagr_pct": float(control_cagr_pct),
        "arm_cagr_pct": float(arm_cagr_pct),
        "scaled_control_cagr_pct": float(scaled_cagr),
        "scaled_control_max_drawdown_pct": float(scaled_dd),
        "arm_minus_scaled_cagr_pp": float(arm_cagr_pct) - float(scaled_cagr),
        "arm_minus_control_cagr_pp": float(arm_cagr_pct) - float(control_cagr_pct),
    }


def _forward_adjusted_return(
    context: Any,
    symbol: str,
    entry_idx: int,
    exit_idx: int,
    days: Sequence[date],
    uncertain: Mapping[Any, Any],
) -> float | None:
    series = _series_for(context, symbol)
    if series is None:
        return None
    date_to_idx = getattr(series, "date_to_idx", None)
    bars = getattr(series, "bars", None)
    if not isinstance(date_to_idx, Mapping) or not isinstance(bars, (list, tuple)):
        return None
    entry_pos = date_to_idx.get(days[entry_idx])
    exit_pos = date_to_idx.get(days[exit_idx])
    if (
        not isinstance(entry_pos, int)
        or isinstance(entry_pos, bool)
        or not isinstance(exit_pos, int)
        or isinstance(exit_pos, bool)
        or entry_pos < 0
        or exit_pos < 0
        or entry_pos >= len(bars)
        or exit_pos >= len(bars)
    ):
        return None
    for offset, day_idx in enumerate(range(entry_idx, exit_idx + 1)):
        day_value = days[day_idx]
        if _uncertain_contains(uncertain, day_value, symbol):
            return None
        bar = bars[entry_pos + offset]
        if getattr(bar, "session", None) != day_value:
            return None
    entry_bar = bars[entry_pos]
    exit_bar = bars[exit_pos]
    try:
        entry_open = float(entry_bar.open)
        exit_close = float(exit_bar.close)
    except (AttributeError, TypeError, ValueError):
        return None
    if (
        not math.isfinite(entry_open)
        or not math.isfinite(exit_close)
        or entry_open <= 0
        or exit_close <= 0
    ):
        return None
    if exit_pos - entry_pos != exit_idx - entry_idx:
        return None
    return exit_close / entry_open - 1.0


def matched_exit_event_study(  # noqa: C901 - explicit secondary diagnostic
    events: Sequence[Mapping[str, Any]],
    context: Any,
    index: Mapping[date, int],
) -> dict[str, Any]:
    """Cheap causal equal-evening retained-minus-displaced return diagnostic."""
    days = getattr(context, "days", None)
    if not isinstance(days, (list, tuple)) or not days:
        return {"status": "UNAVAILABLE", "reason": "MISSING_SESSION_GRID"}
    try:
        uncertain = _uncertain_evidence(context)
    except ValueError:
        return {"status": "UNAVAILABLE", "reason": "MALFORMED_CONTEXT"}
    horizons: dict[str, Any] = {}
    for horizon in EVENT_HORIZONS:
        valid_events: list[tuple[date, float, float, float]] = []
        skipped = 0
        for event in events:
            decision_day = event.get("day")
            retained = event.get("retained")
            displaced = event.get("displaced")
            if (
                not isinstance(decision_day, date)
                or not isinstance(retained, str)
                or not isinstance(displaced, str)
            ):
                skipped += 1
                continue
            decision_idx = index.get(decision_day)
            if decision_idx is None:
                skipped += 1
                continue
            entry_idx = decision_idx + 1
            exit_idx = entry_idx + horizon - 1
            if entry_idx < 0 or exit_idx >= len(days):
                skipped += 1
                continue
            retained_return = _forward_adjusted_return(
                context, retained, entry_idx, exit_idx, days, uncertain
            )
            displaced_return = _forward_adjusted_return(
                context, displaced, entry_idx, exit_idx, days, uncertain
            )
            if retained_return is None or displaced_return is None:
                skipped += 1
                continue
            spread = retained_return - displaced_return
            valid_events.append(
                (decision_day, retained_return, displaced_return, spread)
            )
        halves: dict[str, Any] = {}
        for half_name, predicate in (
            ("2015_2020", lambda d: d < HALF_SPLIT),
            ("2021_2026", lambda d: d >= HALF_SPLIT),
        ):
            subset = [row for row in valid_events if predicate(row[0])]
            halves[half_name] = {
                "valid_events": len(subset),
                "mean_retained_minus_displaced_pp": (
                    100.0 * statistics.fmean(row[3] for row in subset)
                    if subset
                    else None
                ),
            }
        horizons[str(horizon)] = {
            "events_total": len(events),
            "valid_events": len(valid_events),
            "skipped_events": skipped,
            "mean_retained_pct": (
                100.0 * statistics.fmean(row[1] for row in valid_events)
                if valid_events
                else None
            ),
            "mean_displaced_pct": (
                100.0 * statistics.fmean(row[2] for row in valid_events)
                if valid_events
                else None
            ),
            "mean_retained_minus_displaced_pp": (
                100.0 * statistics.fmean(row[3] for row in valid_events)
                if valid_events
                else None
            ),
            "halves": halves,
        }
    return {
        "status": "DIAGNOSTIC_ONLY",
        "definition": (
            "equal-evening adjusted return from next session open to close of "
            "H-th session counted from entry session; not a gate"
        ),
        "horizons": horizons,
    }


def check_invariants(  # noqa: C901 - explicit replay invariant audit
    control_replay: Any,
    arm_replay: Any,
    arm_metrics: Mapping[str, Any],
    stats: Mapping[str, Any],
) -> dict[str, Any]:
    violations: list[str] = []
    control_rows = list(getattr(control_replay, "review_targets", ()))
    arm_rows = list(getattr(arm_replay, "review_targets", ()))
    if len(control_rows) != len(arm_rows):
        violations.append("review_target_row_count_changed")
    max_weight = 0.0
    max_names = 0
    downstream_symbol_set_differences = 0
    for c_row, a_row in zip(control_rows, arm_rows, strict=False):
        if c_row.get("day") != a_row.get("day"):
            violations.append("review_day_alignment_changed")
            break
        c_weights = c_row.get("target_weights", {})
        a_weights = a_row.get("target_weights", {})
        if set(c_weights) != set(a_weights):
            downstream_symbol_set_differences += 1
        if len(a_weights) > MAX_TARGET_NAMES:
            violations.append("target_name_limit_exceeded")
            break
        max_names = max(max_names, len(a_weights))
        for weight in a_weights.values():
            if not isinstance(weight, (int, float)) or not math.isfinite(float(weight)):
                violations.append("non_finite_target_weight")
                break
            if float(weight) <= 0 or float(weight) > MAX_TARGET_WEIGHT + 1e-12:
                violations.append("target_weight_out_of_bounds")
            max_weight = max(max_weight, float(weight))
    if int(stats.get("transform_invariant_checks", 0)) != len(arm_rows):
        violations.append("transform_invariant_check_count_mismatch")
    if int(stats.get("weight_sum_checks", 0)) != len(arm_rows):
        violations.append("weight_sum_check_count_mismatch")
    for key, code in (
        ("transform_violations", "transform_invariant_violation"),
        ("weight_violations", "transform_weight_violation"),
        ("symbol_count_violations", "transform_symbol_count_violation"),
        ("weight_sum_violations", "transform_weight_sum_violation"),
    ):
        if stats.get(key):
            violations.append(code)
    for key, limit in (
        ("maximum_invested_pct", 100.0 + 1e-9),
        ("maximum_exposure_pct", 100.0 + 1e-9),
    ):
        value = arm_metrics.get(key)
        if isinstance(value, (int, float)) and value > limit:
            violations.append("invested_exposure_above_100")
    if (
        isinstance(arm_metrics.get("minimum_cash_inr"), (int, float))
        and arm_metrics["minimum_cash_inr"] < -0.01
    ):
        violations.append("negative_cash")
    if int(stats.get("retained_events", 0)) > 0 and not stats.get("retained_symbols"):
        violations.append("retained_symbol_counter_missing")
    if int(stats.get("retained_events", 0)) > 0 and not stats.get("events"):
        violations.append("retained_event_log_missing")
    violations.extend(
        f"missing_{field}"
        for field in ("budget", "terminal", "execution")
        if getattr(arm_replay, field, None) is None
    )
    return {
        "passed": not violations,
        "violations": sorted(set(violations)),
        "max_target_weight": max_weight,
        "max_target_names": max_names,
        "downstream_target_symbol_set_differences": downstream_symbol_set_differences,
        "transform_invariant_checks": int(stats.get("transform_invariant_checks", 0)),
        "weight_sum_checks": int(stats.get("weight_sum_checks", 0)),
        "maximum_invested_pct": arm_metrics.get("maximum_invested_pct"),
        "minimum_cash_inr": arm_metrics.get("minimum_cash_inr"),
        "review_rows_checked": min(len(control_rows), len(arm_rows)),
    }


def evaluate_gates(  # noqa: C901 - explicit frozen gate contract
    *,
    parity_ok: bool,
    causality_ok: bool,
    invariants_by_cost: Mapping[str, Mapping[str, Any]],
    activity_by_cost: Mapping[str, Mapping[str, Any]],
    control_by_cost: Mapping[str, Mapping[str, Any]],
    arm_by_cost: Mapping[str, Mapping[str, Any]],
    split_deltas_by_cost: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    costs = ("25", "50")
    floor_ok = True
    floor_detail: dict[str, Any] = {}
    for cost in costs:
        stats = activity_by_cost.get(cost, {})
        checks = {
            key: int(stats.get(key, 0)) >= minimum
            for key, minimum in SAMPLE_FLOOR.items()
        }
        floor_detail[cost] = checks
        floor_ok = floor_ok and all(checks.values())
    invariants_ok = all(
        bool(invariants_by_cost.get(cost, {}).get("passed")) for cost in costs
    ) and all(cost in invariants_by_cost for cost in costs)
    dd_ok = True
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        arm_dd = arm.get("max_drawdown_pct")
        control_dd = control.get("max_drawdown_pct")
        ok = (
            isinstance(arm_dd, (int, float))
            and isinstance(control_dd, (int, float))
            and arm_dd <= 25.0
            and arm_dd <= control_dd
        )
        dd_ok = dd_ok and bool(ok)
    deltas: dict[str, dict[str, float | None]] = {}
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        cagr_delta = (
            float(arm["net_cagr_pct"]) - float(control["net_cagr_pct"])
            if isinstance(arm.get("net_cagr_pct"), (int, float))
            and isinstance(control.get("net_cagr_pct"), (int, float))
            else None
        )
        win_delta = (
            float(arm["win_rate_pct"]) - float(control["win_rate_pct"])
            if isinstance(arm.get("win_rate_pct"), (int, float))
            and isinstance(control.get("win_rate_pct"), (int, float))
            else None
        )
        deltas[cost] = {
            "net_cagr_delta_pp": cagr_delta,
            "win_rate_delta_pp": win_delta,
        }
    cagr_material = all(
        deltas[cost]["net_cagr_delta_pp"] is not None
        and deltas[cost]["net_cagr_delta_pp"] >= 1.00
        for cost in costs
    )
    win_material = all(
        deltas[cost]["win_rate_delta_pp"] is not None
        and deltas[cost]["win_rate_delta_pp"] >= 1.00
        for cost in costs
    )
    material_ok = bool(cagr_material or win_material)
    regression_ok = all(
        deltas[cost]["net_cagr_delta_pp"] is not None
        and deltas[cost]["net_cagr_delta_pp"] >= -1.00
        and deltas[cost]["win_rate_delta_pp"] is not None
        and deltas[cost]["win_rate_delta_pp"] >= -1.00
        for cost in costs
    )
    split_ok = True
    split_detail: dict[str, Any] = {}
    for cost in costs:
        deltas_for_cost = split_deltas_by_cost.get(cost, {})
        for split_name in ("2015_2020", "2021_2026", "ex_2021"):
            item = deltas_for_cost.get(split_name, {})
            delta = item.get("net_cagr_delta_pp")
            arm_cagr = item.get("arm_net_cagr_pct")
            ok = (
                isinstance(delta, (int, float))
                and delta >= 0.0
                and isinstance(arm_cagr, (int, float))
                and arm_cagr > 0.0
            )
            split_detail[f"{cost}:{split_name}"] = bool(ok)
            split_ok = split_ok and bool(ok)
    tail_ok = True
    tail_detail: dict[str, Any] = {}
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        expectancy = arm.get("expectancy_per_trade_inr")
        worst_day = arm.get("worst_day_return_pct")
        control_worst_day = control.get("worst_day_return_pct")
        cvar = arm.get("cvar_95_daily_pct")
        control_cvar = control.get("cvar_95_daily_pct")
        largest_loss = arm.get("largest_losing_trade_inr")
        control_largest_loss = control.get("largest_losing_trade_inr")
        checks = {
            "positive_expectancy": isinstance(expectancy, (int, float))
            and expectancy > 0.0,
            "worst_day_not_worse_0p5pp": isinstance(worst_day, (int, float))
            and isinstance(control_worst_day, (int, float))
            and worst_day >= control_worst_day - 0.50,
            "cvar95_not_worse_0p5pp": isinstance(cvar, (int, float))
            and isinstance(control_cvar, (int, float))
            and cvar >= control_cvar - 0.50,
            "largest_loss_within_1p1x": isinstance(largest_loss, (int, float))
            and isinstance(control_largest_loss, (int, float))
            and abs(largest_loss) <= 1.10 * abs(control_largest_loss),
        }
        tail_detail[cost] = checks
        tail_ok = tail_ok and all(checks.values())
    turnover_ok = True
    turnover_detail: dict[str, Any] = {}
    for cost in costs:
        control = control_by_cost[cost]
        arm = arm_by_cost[cost]
        fees_ok = (
            isinstance(arm.get("fees_inr"), (int, float))
            and isinstance(control.get("fees_inr"), (int, float))
            and arm["fees_inr"] <= 1.10 * control["fees_inr"]
        )
        turnover_ok_cost = (
            isinstance(arm.get("turnover_inr"), (int, float))
            and isinstance(control.get("turnover_inr"), (int, float))
            and arm["turnover_inr"] <= 1.25 * control["turnover_inr"]
        )
        reconciliation = arm.get("reconciliation") or {}
        recon_ok = bool(
            reconciliation.get("monthly_matches_ending_equity")
            and reconciliation.get("annual_matches_ending_equity")
        )
        checks = {
            "fees_within_1p1x": fees_ok,
            "turnover_within_1p25x": turnover_ok_cost,
            "reconciliation_ok": recon_ok,
        }
        turnover_detail[cost] = checks
        turnover_ok = turnover_ok and all(checks.values())
    gates = {
        "G0_CONTROL_PARITY": bool(parity_ok),
        "G1_SAMPLE_FLOOR": bool(floor_ok),
        "G2_NO_LEVERAGE_INVARIANTS": bool(invariants_ok),
        "G3_DRAWDOWN_CEILING": bool(dd_ok),
        "G4_MATERIAL_IMPROVEMENT": bool(material_ok),
        "G5_NO_MATERIAL_REGRESSION": bool(regression_ok),
        "G6_SPLITS": bool(split_ok),
        "G7_EXPECTANCY_AND_TAIL": bool(tail_ok),
        "G8_TURNOVER_FEE_STRESS": bool(turnover_ok),
        "G9_CAUSALITY_PROVENANCE": bool(causality_ok),
    }
    failed = [gate for gate in GATE_ORDER if not gates[gate]]
    blockers = (
        "G0_CONTROL_PARITY",
        "G1_SAMPLE_FLOOR",
        "G2_NO_LEVERAGE_INVARIANTS",
        "G9_CAUSALITY_PROVENANCE",
    )
    if any(not gates[gate] for gate in blockers):
        outcome = "INSUFFICIENT_EVIDENCE"
    elif all(gates[gate] for gate in GATE_ORDER[3:9]):
        outcome = "BEATS_CANDIDATE"
    else:
        outcome = "REJECTED"
    return {
        "gate_booleans": gates,
        "failed_gates": failed,
        "outcome": outcome,
        "details": {
            "sample_floor": {"required": dict(SAMPLE_FLOOR), "per_cost": floor_detail},
            "deltas": deltas,
            "splits": split_detail,
            "expectancy_tail": tail_detail,
            "turnover_fees": turnover_detail,
            "materiality": {
                "cagr_material_both_costs": bool(cagr_material),
                "win_material_both_costs": bool(win_material),
            },
        },
    }


def _synthetic_causal_probe() -> dict[str, Any]:
    """Self-check that future bars/fills/regimes cannot change a decision at t."""
    from types import SimpleNamespace  # noqa: PLC0415

    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(150)]
    schedule = {day: ("0", "5", "10", "15")[i % 4] for i, day in enumerate(days)}
    rankings = {i: ["A", "B", "C"] for i in range(len(days))}
    target_day = days[120]
    entry_day = days[100]
    sectors = {"A": "S1", "B": "S2", "C": "S3"}

    def build_context(future_shock: float) -> Any:
        bars = []
        for i, day in enumerate(days):
            if i < 100:
                close = 90.0
            elif i == 100:
                close = 125.0
            else:
                close = 125.0
            if i >= 121:
                close = close * (1.0 + future_shock)
            bars.append(
                SimpleNamespace(
                    session=day,
                    open=100.0 if i == 100 else close,
                    high=max(close, 100.0 if i == 100 else close),
                    low=min(close, 100.0),
                    close=close,
                    volume=1_000_000.0,
                )
            )
        series_map = {
            "A": SimpleNamespace(
                bars=bars,
                date_to_idx={day: i for i, day in enumerate(days)},
            ),
            "B": SimpleNamespace(
                bars=[
                    SimpleNamespace(
                        session=day,
                        open=50.0,
                        high=55.0,
                        low=45.0,
                        close=50.0,
                        volume=1_000_000.0,
                    )
                    for day in days
                ],
                date_to_idx={day: i for i, day in enumerate(days)},
            ),
        }
        regimes = dict.fromkeys(days, ("rally", 10, 10, 1.0))
        return SimpleNamespace(
            panel_kind="symmetric",
            days=days,
            features=(series_map,),
            regimes=regimes,
            actions={},
            locks={},
            blocked={},
            announced={},
            transfers={},
            sectors=sectors,
            security_ids={"A": "INE000000001", "B": "INE000000002"},
            corrected_ctx=None,
        )

    def decide(context: Any) -> dict[str, Any]:
        index = {day: i for i, day in enumerate(context.days)}
        stats = new_rule_stats()
        tracker = EpisodeTracker(("0", "5", "10", "15"))
        fills = [(entry_day, "OPEN", "A", "BUY", 100, 100.0, 0.0, "0")]
        result = apply_winner_extension(
            {"B": 0.10},
            {"A": 100},
            target_day,
            context,
            index,
            rankings,
            schedule,
            tracker,
            fills,
            stats,
        )
        return {"result": result, "stats": summarize_rule_stats(stats)}

    baseline = build_context(0.0)
    perturbed = build_context(-0.37)
    first = decide(baseline)
    second = decide(perturbed)
    future_days = days[:121]
    prefix_context = build_context(0.0)
    prefix_context.days = future_days
    prefix_context.regimes = dict.fromkeys(future_days, ("rally", 10, 10, 1.0))
    prefix_context.features[0]["A"].bars = prefix_context.features[0]["A"].bars[:121]
    prefix_context.features[0]["A"].date_to_idx = {
        day: i for i, day in enumerate(future_days)
    }
    prefix = decide(prefix_context)
    return {
        "prefix_invariance": first == prefix,
        "future_perturbation_invariance": first == second,
        "decision": first["result"],
    }


def _sentinel_snapshot(data_root: Path) -> dict[str, Any]:
    path = data_root / "ledger.json"
    if not path.exists():
        return {"ledger_present": False, "ledger_sha256": None, "mtime_ns": None}
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:  # opaque bytes only; never parsed or printed
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return {
        "ledger_present": True,
        "ledger_sha256": digest.hexdigest(),
        "mtime_ns": stat.st_mtime_ns,
    }


def run_experiment(  # noqa: C901 - explicit experiment orchestration
    data_root: Path,
    *,
    progress: bool = False,
) -> dict[str, Any]:
    """Run the frozen pre-registered experiment read-only and return payload."""
    root = Path(data_root)
    if not root.is_dir():
        raise FileNotFoundError("data root directory unavailable")
    sentinel_before = _sentinel_snapshot(root)
    started = time.perf_counter()
    if progress:
        print("WIN-EXT-01: building corrected context (read-only)", file=sys.stderr)
    context = allocation.corrected_context(root)
    days = list(context.days)
    window_ok = (
        bool(days)
        and days[0] == WINDOW_START
        and days[-1] == WINDOW_END
        and len(days) == EXPECTED_SESSIONS
    )
    if not window_ok:
        raise ValueError("context window differs from frozen pre-registration")
    for cost_bps in COST_LEVELS:
        if progress:
            print(
                f"WIN-EXT-01: computing daily reference {cost_bps} bps",
                file=sys.stderr,
            )
        metrics, flags, diagnostics, ref_curve = allocation.compute_daily_reference(
            context, cost_bps
        )
        context.daily_reference_metrics[cost_bps] = metrics
        context.trigger_flags[cost_bps] = flags
        context.trigger_diagnostics[cost_bps] = diagnostics
        context.daily_reference_curves[cost_bps] = ref_curve
    rankings = parity_runner._novol25_rankings(context)
    if progress:
        print("WIN-EXT-01: running exact control parity replays", file=sys.stderr)
    control_replays: dict[int, Any] = {}
    control_parity: dict[str, Any] = {}
    parity_ok = True
    for cost_bps in COST_LEVELS:
        flags = context.trigger_flags[cost_bps]
        replay, _ = run_novol25_replay_with_transform(
            context,
            rankings,
            flags=flags,
            cost_bps=cost_bps,
            enable_rule=False,
        )
        parity = verify_control_hashes(context, replay, cost_bps)
        control_parity[str(cost_bps)] = parity
        control_replays[cost_bps] = replay
        parity_ok = parity_ok and bool(parity["passed"])
        if progress:
            print(
                f"WIN-EXT-01: control {cost_bps} bps parity={parity['passed']}",
                file=sys.stderr,
            )
        if not parity["passed"]:
            break
    base_payload: dict[str, Any] = {
        "schema": SCHEMA,
        "experiment_id": EXPERIMENT_ID,
        "generated_date": ARTIFACT_DATE,
        "issue": ISSUE_NUMBER,
        "milestone": "C",
        "status": "TESTING",
        "outcome": "INSUFFICIENT_EVIDENCE",
        "research_only": True,
        "promotion": "none; exploratory in-sample research only",
        "baseline_revision": BASELINE_REVISION,
        "prd_commit": PRD_COMMIT,
        "prd_file": PRD_PATH,
        "panel": "corrected_nifty500",
        "window": {
            "start": WINDOW_START.isoformat(),
            "end": WINDOW_END.isoformat(),
            "sessions": EXPECTED_SESSIONS,
        },
        "capital_inr": CAPITAL_INR,
        "cost_levels_bps": list(COST_LEVELS),
        "control_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "control_alias": "NOVOL25_RETAIN",
        "rule": {
            "id": EXPERIMENT_ID,
            "version": RULE_VERSION,
            "spec": RULE_SPEC,
            "spec_sha256": RULE_SPEC_SHA256,
        },
        "control_parity": {
            "per_cost": control_parity,
            "passed": parity_ok,
            "context_sha256": getattr(context, "context_sha256", None),
            "context_data_sha256": getattr(context, "data_sha256", None),
        },
        "source_fingerprints": source_fingerprints(),
        "data_root_label": "<DATA_ROOT>",
        "multiplicity": {
            "new_arms_this_preregistration": 1,
            "secondary_sensitivity_arms": 0,
            "prior_track3_winner_holding_arms": ["WIN-HOLD-01", "WIN-PYR-01"],
            "cumulative_track3_attempts_including_this": 3,
            "grid_searches": 0,
            "p_values_claimed": False,
            "note": (
                "single pre-registered arm, thresholds fixed a priori; no "
                "multiple-testing correction can turn an in-sample result into "
                "promotion"
            ),
        },
        "caveats": [
            "exploratory in-sample reconstructed 2015-2026 corrected Nifty 500 panel; partial 2026 through December 14",
            "incomplete point-in-time membership and static October 2026 industry labels; partial retained corporate-action/lock evidence",
            "no walk-forward/out-of-sample or forward-paper validation; no cash-yield overlay (idle cash earns 0%)",
            "no leverage, derivatives, shorting or new symbols; actual invested exposure stays <=100% and cash >=0",
            "one-for-one target swap at same weight keeps target count and target sum equal to control; no sparse-slot insertion",
            "entry-anchored episode tracking uses fills through decision close t open and aligned adjusted bars through t only",
        ],
        "status_flags": {
            "trade_recommendation": False,
            "default_change": False,
            "shadow_tracker_change": False,
            "promotion_authorized": False,
        },
    }
    if not parity_ok:
        sentinel_after = _sentinel_snapshot(root)
        base_payload["failed_gates"] = ["G0_CONTROL_PARITY"]
        base_payload["status"] = "INSUFFICIENT_EVIDENCE"
        base_payload["read_only"] = {
            "sentinel_present": bool(sentinel_before.get("ledger_present")),
            "sentinel_unchanged": bool(
                sentinel_before == sentinel_after
                if sentinel_before.get("ledger_present")
                else True
            ),
            "wrote_to_data_root": False,
        }
        return _finalize_payload(base_payload)
    results: dict[str, Any] = {}
    activity_by_cost: dict[str, Any] = {}
    invariants_by_cost: dict[str, Any] = {}
    splits_by_cost: dict[str, Any] = {}
    control_metrics_by_cost: dict[str, Mapping[str, Any]] = {}
    arm_metrics_by_cost: dict[str, Mapping[str, Any]] = {}
    index = {day: i for i, day in enumerate(days)}
    for cost_bps in COST_LEVELS:
        if progress:
            print(f"WIN-EXT-01: running arm at {cost_bps} bps", file=sys.stderr)
        flags = context.trigger_flags[cost_bps]
        arm_replay, stats = run_novol25_replay_with_transform(
            context,
            rankings,
            flags=flags,
            cost_bps=cost_bps,
            enable_rule=True,
        )
        if stats is None:
            raise ValueError("winner-extension rule statistics missing")
        control_replay = control_replays[cost_bps]
        if progress:
            print(f"WIN-EXT-01: computing metrics at {cost_bps} bps", file=sys.stderr)
        control_metrics = extract_metrics(context, control_replay, cost_bps)
        arm_metrics = extract_metrics(context, arm_replay, cost_bps)
        control_metrics_by_cost[str(cost_bps)] = control_metrics
        arm_metrics_by_cost[str(cost_bps)] = arm_metrics
        summary = _scaled_summary(control_metrics, arm_metrics)
        changed = changed_fill_accounting(
            control_replay,
            arm_replay,
            retained_symbols=stats["retained_symbols"],
            displaced_symbols=stats["displaced_symbols"],
        )
        exposure_diag = exposure_matched_diagnostic(
            control_replay.curve,
            control_replay.days,
            control_mean_exposure_pct=float(control_metrics["mean_exposure_pct"]),
            arm_mean_exposure_pct=float(arm_metrics["mean_exposure_pct"]),
            control_cagr_pct=float(control_metrics["net_cagr_pct"]),
            arm_cagr_pct=float(arm_metrics["net_cagr_pct"]),
        )
        event_study = matched_exit_event_study(stats["events"], context, index)
        stats_summary = summarize_rule_stats(stats)
        invariants = check_invariants(control_replay, arm_replay, arm_metrics, stats)
        invariants_by_cost[str(cost_bps)] = invariants
        splits_delta, splits_full = _build_splits(control_metrics, arm_metrics)
        splits_by_cost[str(cost_bps)] = splits_delta
        activity_by_cost[str(cost_bps)] = {
            **stats_summary,
            **changed,
        }
        results[str(cost_bps)] = {
            "control": control_metrics,
            "arm": arm_metrics,
            "delta": summary["delta"],
            "splits": splits_full,
            "exposure_matched_diagnostic": exposure_diag,
            "matched_exit_event_study": event_study,
            "changed_path": changed,
            "rule_stats": stats_summary,
            "invariants": invariants,
        }
    causal_probe = _synthetic_causal_probe()
    sentinel_after = _sentinel_snapshot(root)
    sentinel_unchanged = (
        sentinel_before == sentinel_after
        if sentinel_before.get("ledger_present")
        else True
    )
    read_only = {
        "sentinel_present": bool(sentinel_before.get("ledger_present")),
        "sentinel_unchanged": bool(sentinel_unchanged),
        "sentinel_before_sha256_present": bool(sentinel_before.get("ledger_sha256")),
        "wrote_to_data_root": False,
    }
    causality_ok = bool(
        causal_probe["prefix_invariance"]
        and causal_probe["future_perturbation_invariance"]
        and sentinel_unchanged
        and parity_ok
    )
    gates = evaluate_gates(
        parity_ok=parity_ok,
        causality_ok=causality_ok,
        invariants_by_cost=invariants_by_cost,
        activity_by_cost=activity_by_cost,
        control_by_cost=control_metrics_by_cost,
        arm_by_cost=arm_metrics_by_cost,
        split_deltas_by_cost=splits_by_cost,
    )
    outcome = gates["outcome"]
    status = {
        "BEATS_CANDIDATE": "TESTED_CANDIDATE",
        "REJECTED": "TESTED_REJECTED",
        "INSUFFICIENT_EVIDENCE": "INSUFFICIENT_EVIDENCE",
    }[outcome]
    base_payload.update(
        {
            "status": status,
            "outcome": outcome,
            "results": results,
            "gate_booleans": gates["gate_booleans"],
            "failed_gates": gates["failed_gates"],
            "gate_details": gates["details"],
            "invariants_by_cost": invariants_by_cost,
            "causality_probe": causal_probe,
            "read_only": read_only,
        }
    )
    if progress:
        elapsed = time.perf_counter() - started
        print(
            f"WIN-EXT-01: completed outcome={outcome} elapsed_s={elapsed:.2f}",
            file=sys.stderr,
        )
    return _finalize_payload(base_payload)


def _finalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    clean = dict(payload)
    clean.pop("payload_sha256", None)
    clean["payload_sha256"] = canonical_digest(clean)
    return clean


def render_report(payload: Mapping[str, Any]) -> str:  # noqa: C901 - explicit report contract
    """Render a deterministic sanitized human-readable report from the payload."""
    lines = [
        f"# {payload.get('experiment_id', EXPERIMENT_ID)} — conditional winner extension (Issue #{payload.get('issue', ISSUE_NUMBER)})",
        "",
        f"**Status: `{payload.get('status', 'INSUFFICIENT_EVIDENCE')}` ({payload.get('outcome', 'INSUFFICIENT_EVIDENCE')}); `promotion: none`; research-only exploratory in-sample evidence.**",
        "",
        f"- Date: {payload.get('generated_date', ARTIFACT_DATE)} IST",
        f"- Baseline revision: `{payload.get('baseline_revision', BASELINE_REVISION)}`",
        f"- Pre-registration commit: `{payload.get('prd_commit', PRD_COMMIT)}` (`{payload.get('prd_file', PRD_PATH)}`)",
    ]
    window = payload.get("window", {})
    lines.extend(
        [
            f"- Panel/window: {payload.get('panel', 'corrected_nifty500')}, {window.get('start')}..{window.get('end')}, {window.get('sessions')} sessions, ₹{payload.get('capital_inr', CAPITAL_INR):,.0f}",
            f"- Control: `{payload.get('control_profile', 'GATE_RANK_NOVOL_PLUS_RETAIN')}` / `{payload.get('control_alias', 'NOVOL25_RETAIN')}`",
            f"- Arm: `{payload.get('rule', {}).get('id', EXPERIMENT_ID)}` ({payload.get('rule', {}).get('spec', {}).get('version', RULE_VERSION)}, rule spec SHA-256 `{payload.get('rule', {}).get('spec_sha256', RULE_SPEC_SHA256)}`)",
            f"- Payload SHA-256: `{payload.get('payload_sha256', '')}`",
            "",
            "## Plain-English summary",
            "",
            (
                "This experiment gave a held stock that the unchanged control review "
                "wanted to sell one more chance: if the position was a mature trend "
                "winner (peak adjusted close gain since entry at least +25%, current "
                "adjusted close still above the entry price, and close above its "
                "100-session average) in a sideways or rally market, the rule kept it "
                "and skipped buying the lowest-ranked new target instead, at the same "
                "weight. The control, all other weights, target count, target sum, "
                "cash, limits and costs were unchanged. The rule never adds cash, "
                "leverage or symbols and never overrides mandatory exits."
            ),
            "",
            (
                f"Pre-registered outcome: **{payload.get('outcome', 'INSUFFICIENT_EVIDENCE')}** — failed gates: "
                + (
                    ", ".join(f"`{gate}`" for gate in payload.get("failed_gates", []))
                    or "none"
                )
                + "."
            ),
            "",
            "## Exact frozen rule",
            "",
            "- After the unchanged `NOVOL25_RETAIN` review at decision close `t`, consider only symbols already held in the reviewed sleeve (`book[s] > 0`) that are absent from the control target `B` (control is dropping them); symbols control keeps are untouched.",
            "- Only regimes `sideways` and `rally` apply; `bear`, `unknown`, missing or other regime returns `B` unchanged.",
            "- Mandatory-event symbols (`actions`, `locks`, `blocked`, `announced`, either side of `transfers`) on `t` are ineligible; malformed event containers fail the day closed.",
            "- Entry anchor `A_s` is the adjusted open on the first `BUY` fill of an uninterrupted ownership episode after tracked quantity was zero; episodes reset on zero position or either side of transfers; missing/misaligned/non-finite/non-positive anchor, adjusted close/high, or unresolved corporate-action uncertainty day fails closed.",
            "- Require entry-anchored peak adjusted close gain `MFE = max(close[entry_day..t]) / A_s - 1 >= +0.25` exact, positive open return `u = close_t / A_s - 1 > 0` strictly, and `close_t > SMA100(t-99..t)` strictly over 100 aligned valid closes.",
            "- At most one extension per review: highest `MFE`, ties by earlier entry session then lexicographic symbol. Displace the lowest-ranked new target (largest rank index in frozen `_novol25_rankings`), append the retained symbol at the displaced target's exact weight, and leave all other weights/symbols/order unchanged. No sparse-slot insertion; no new target means no extension; missing rank fails closed; the 2-per-industry cap (result count <= max(2, control count)) must be preserved.",
            "- Target count and target weight sum equal control on every review; max weight <= control <= 0.10 sleeve; no leverage; mandatory exits/risk controls/liquidity/cash limits/delivery fees and next-open execution remain frozen engine behavior.",
            "",
            "## Control parity",
            "",
            f"- Passed: **{payload.get('control_parity', {}).get('passed', False)}**",
            f"- Context SHA-256: `{payload.get('control_parity', {}).get('context_sha256')}`",
            f"- Context data SHA-256: `{payload.get('control_parity', {}).get('context_data_sha256')}`",
            "",
            "| Cost | NAV expected | NAV observed | Fills expected | Fills observed | Pass |",
            "|---|---|---|---|---|---|",
        ]
    )
    for cost in ("25", "50"):
        parity = payload.get("control_parity", {}).get("per_cost", {}).get(cost)
        if not parity:
            continue
        lines.append(
            "| "
            + " | ".join(
                [
                    cost,
                    f"`{parity['expected']['nav_sha256']}`",
                    f"`{parity['observed']['nav_sha256']}`",
                    f"`{parity['expected']['fills_sha256']}`",
                    f"`{parity['observed']['fills_sha256']}`",
                    "yes" if parity["passed"] else "no",
                ]
            )
            + " |"
        )
    if payload.get("results"):
        lines.extend(
            [
                "",
                "## Results (`control` vs `WIN-EXT-01` arm)",
                "",
                "| Metric | 25 bps control | 25 bps arm | 25 delta | 50 bps control | 50 bps arm | 50 delta |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        metric_rows = (
            ("net_cagr_pct", "Net CAGR %"),
            ("win_rate_pct", "Win rate %"),
            ("max_drawdown_pct", "Max DD %"),
            ("total_return_pct", "Total return %"),
            ("expectancy_per_trade_inr", "Expectancy ₹"),
            ("profit_factor", "Profit factor"),
            ("sharpe_ratio", "Sharpe (rf=0)"),
            ("sortino_ratio", "Sortino (rf=0)"),
            ("calmar_ratio", "Calmar"),
            ("fees_inr", "Fees ₹"),
            ("turnover_inr", "Turnover ₹"),
            ("fill_count", "Fills"),
            ("closed_trades", "Closed trades"),
            ("mean_exposure_pct", "Mean exposure %"),
            ("median_exposure_pct", "Median exposure %"),
            ("maximum_exposure_pct", "Max exposure %"),
            ("worst_day_return_pct", "Worst day %"),
            ("cvar_95_daily_pct", "CVaR-95 daily %"),
            ("largest_losing_trade_inr", "Largest losing trade ₹"),
            ("largest_winning_trade_inr", "Largest winning trade ₹"),
            ("drawdown_peak_to_recovery_sessions", "Recovery sessions"),
        )
        for key, label in metric_rows:
            c25 = payload["results"]["25"]["control"].get(key)
            a25 = payload["results"]["25"]["arm"].get(key)
            d25 = payload["results"]["25"]["delta"].get(key)
            c50 = payload["results"]["50"]["control"].get(key)
            a50 = payload["results"]["50"]["arm"].get(key)
            d50 = payload["results"]["50"]["delta"].get(key)
            lines.append(
                f"| {label} | {_fmt(c25)} | {_fmt(a25)} | {_fmt(d25)} | "
                f"{_fmt(c50)} | {_fmt(a50)} | {_fmt(d50)} |"
            )
        lines.extend(
            [
                "",
                "### Split net CAGR % (arm minus control pp)",
                "",
                "| Split | 25 bps control | 25 bps arm | 25 delta pp | 50 bps control | 50 bps arm | 50 delta pp |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for split in ("2015_2020", "2021_2026", "ex_2021"):
            c25 = payload["results"]["25"]["splits"]["control"].get(split, {})
            a25 = payload["results"]["25"]["splits"]["arm"].get(split, {})
            c50 = payload["results"]["50"]["splits"]["control"].get(split, {})
            a50 = payload["results"]["50"]["splits"]["arm"].get(split, {})
            lines.append(
                "| "
                + " | ".join(
                    [
                        split,
                        _fmt(c25.get("net_cagr_pct")),
                        _fmt(a25.get("net_cagr_pct")),
                        _fmt(_delta(a25, c25)),
                        _fmt(c50.get("net_cagr_pct")),
                        _fmt(a50.get("net_cagr_pct")),
                        _fmt(_delta(a50, c50)),
                    ]
                )
                + " |"
            )
        lines.extend(
            [
                "",
                "### Exposure-matched scaled control diagnostic (not tradeable)",
                "",
                "| Cost | Scale k | Control CAGR % | Scaled control CAGR % | Arm CAGR % | Arm minus scaled pp | Arm minus control pp |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cost in ("25", "50"):
            diag = payload["results"][cost]["exposure_matched_diagnostic"]
            if diag.get("status") == "DIAGNOSTIC_ONLY":
                lines.append(
                    f"| {cost} | {diag['exposure_scale_k']:.6f} | {diag['control_cagr_pct']:.4f} | "
                    f"{diag['scaled_control_cagr_pct']:.4f} | {diag['arm_cagr_pct']:.4f} | "
                    f"{diag['arm_minus_scaled_cagr_pp']:+.4f} | {diag['arm_minus_control_cagr_pp']:+.4f} |"
                )
            else:
                lines.append(f"| {cost} | n/a | n/a | n/a | n/a | n/a | n/a |")
        lines.extend(
            [
                "",
                "### Matched exit-event secondary diagnostic (not a gate)",
                "",
                "| Cost | Horizon | Valid/total events | Skipped | Mean retained % | Mean displaced % | Mean retained-minus-displaced pp |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cost in ("25", "50"):
            study = payload["results"][cost].get("matched_exit_event_study", {})
            if study.get("status") != "DIAGNOSTIC_ONLY":
                lines.append(f"| {cost} | n/a | n/a | n/a | n/a | n/a | n/a |")
                continue
            for horizon in ("20", "60"):
                row = study["horizons"][horizon]
                lines.append(
                    "| "
                    + " | ".join(
                        [
                            cost,
                            horizon,
                            f"{row['valid_events']}/{row['events_total']}",
                            str(row["skipped_events"]),
                            _fmt(row["mean_retained_pct"]),
                            _fmt(row["mean_displaced_pct"]),
                            _fmt(row["mean_retained_minus_displaced_pp"]),
                        ]
                    )
                    + " |"
                )
        lines.extend(
            [
                "",
                "### Changed-path accounting",
                "",
                "| Cost | Changed review days | Retained events | Distinct retained issuers | Extra/ missing fills | Modified fill keys | Changed fill days | Incremental buy ₹ | Incremental sell ₹ | Incremental fees ₹ |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cost in ("25", "50"):
            stats = payload["results"][cost]["rule_stats"]
            changed = payload["results"][cost]["changed_path"]
            lines.append(
                "| "
                + " | ".join(
                    [
                        cost,
                        str(stats["changed_review_days"]),
                        str(stats["retained_events"]),
                        str(stats["distinct_retained_issuers"]),
                        f"{changed['extra_fills_in_arm']}/{changed['missing_fills_in_arm']}",
                        str(changed["modified_fill_keys"]),
                        str(changed["changed_fill_days"]),
                        f"{changed['incremental_buy_notional_inr']:,.2f}",
                        f"{changed['incremental_sell_notional_inr']:,.2f}",
                        f"{changed['incremental_fees_inr']:,.2f}",
                    ]
                )
                + " |"
            )
        lines.extend(
            [
                "",
                "Rule counters (25 bps): "
                + json.dumps(payload["results"]["25"]["rule_stats"], sort_keys=True),
                "",
                "Rule counters (50 bps): "
                + json.dumps(payload["results"]["50"]["rule_stats"], sort_keys=True),
                "",
                "## Pre-registered gates",
                "",
                "| Gate | Pass |",
                "|---|---|",
            ]
        )
        for gate in GATE_ORDER:
            passed = payload.get("gate_booleans", {}).get(gate, False)
            lines.append(f"| `{gate}` | {'yes' if passed else 'no'} |")
        lines.extend(
            [
                "",
                f"Failed gates: {', '.join(payload.get('failed_gates', [])) or 'none'}.",
                "",
                "## Invariants, causality and read-only evidence",
                "",
                f"- Invariants by cost: `{json.dumps(payload.get('invariants_by_cost', {}), sort_keys=True)}`",
                f"- Causality probe: `{json.dumps(payload.get('causality_probe', {}), sort_keys=True)}`",
                f"- Read-only: `{json.dumps(payload.get('read_only', {}), sort_keys=True)}`",
                "",
                "## Honesty, multiplicity and caveats",
                "",
                f"- Multiplicity: `{json.dumps(payload.get('multiplicity', {}), sort_keys=True)}`",
            ]
        )
        lines.extend(f"- {caveat}" for caveat in payload.get("caveats", []))
        lines.extend(
            [
                "",
                "No promotion, default, scheduled-paper, shadow-tracker, broker, order, GTT or live change is authorized by this result. Any future promotion requires fresh out-of-sample/walk-forward or forward-paper validation, independent functional/domain and security/privacy/provenance reviews, and explicit owner approval.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "Run stopped before arm evaluation (control parity failed or evidence unavailable).",
                "",
                f"Failed gates: {', '.join(payload.get('failed_gates', [])) or 'none'}.",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:,.4f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def _delta(arm: Mapping[str, Any], control: Mapping[str, Any]) -> float | None:
    a = arm.get("net_cagr_pct")
    c = control.get("net_cagr_pct")
    if isinstance(a, (int, float)) and isinstance(c, (int, float)):
        return float(a) - float(c)
    return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path.home() / "SwingTradingAIAssistantData",
        help="read-only retained data root (never written)",
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--progress", action="store_true")
    args = parser.parse_args(argv)
    data_root = Path(args.data_root)
    for target in (args.output, args.report):
        if target is not None:
            try:
                if target.resolve().is_relative_to(data_root.resolve()):
                    parser.error("output/report must not be written inside data root")
            except OSError:
                pass
    try:
        payload = run_experiment(data_root, progress=args.progress)
    except Exception as exc:  # noqa: BLE001 - sanitized fail-closed CLI reporting
        message = sanitize_message(f"{type(exc).__name__}: {exc}", data_root)
        error_payload = {
            "schema": SCHEMA,
            "experiment_id": EXPERIMENT_ID,
            "generated_date": ARTIFACT_DATE,
            "status": "INSUFFICIENT_EVIDENCE",
            "outcome": "INSUFFICIENT_EVIDENCE",
            "error": message,
            "failed_gates": ["G0_CONTROL_PARITY"],
            "promotion": "none",
        }
        error_payload = _finalize_payload(error_payload)
        print(canonical_json(error_payload))
        return 2
    encoded = (
        json.dumps(
            payload, sort_keys=True, indent=2, allow_nan=False, ensure_ascii=True
        )
        + "\n"
    )
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(render_report(payload), encoding="utf-8")
    print(canonical_json(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
