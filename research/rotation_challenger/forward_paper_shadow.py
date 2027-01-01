"""Read-only out-of-sample forward-paper shadow tracker (schema v1).

Compares owner-approved primary research default
``GATE_RANK_NOVOL_PLUS_RETAIN`` (alias ``NOVOL25_RETAIN``) side by side with
frozen ``BASELINE_R4`` and our other verified research champions using strictly
causal daily OHLCV bars and an append-only, digest-verified JSONL ledger:

1. ``GATE_RANK_NOVOL_PLUS_RETAIN`` — primary research default: daily top-20
   ``75%`` base + ``25%`` 4-factor ``NOVOL`` (weekly, CLV, extension, risk) +
   ``RETAIN_TOP20``. Uncapped exposure; breadth is displayed only.
2. ``BASELINE_R4`` — frozen formal comparison control (top-10, 2/industry cap).
3. ``NOVOL15_CLENOW10_BREADTH42_CAP30`` — daily top-20 ``75%`` base + ``15%``
   ``NOVOL`` + ``10%`` Clenow 90d log-slope*R^2 + ``RETAIN_TOP20`` +
   ``breadth < 42% -> 30%`` max equity exposure cap.
4. ``NOVOL15_CL10_WEEKLY3D_B42C30`` — 3-session rebalance cadence variant of
   ``NOVOL15_CLENOW10_BREADTH42_CAP30``.

Read-only research tooling only: never places orders, modifies broker/GTT
state, changes live/production defaults, or installs scheduled timers.  The
owner-approved research-default disclosure is explicit: research only, no
automatic execution, and historical 25 bps max drawdown ``26.07%`` remains
``+1.07 pp`` above the strict ``25%`` ceiling.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import stat
import statistics
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Final

import pyarrow.parquet as pq

SCHEMA_ENTRY = "forward-paper-shadow-entry@v1"
SCHEMA_SUMMARY = "forward-paper-shadow-summary@v1"
SCHEMA_INPUT_IDENTITY = "forward-paper-shadow-input-identity@v1"

RETENTION_CAP_POLICY_PRE = "RETAIN_TOP20_PRE_INDUSTRY_CAP@v1"
RETENTION_CAP_POLICY_POST = "RETAIN_TOP20_POST_INDUSTRY_CAP@v1"
DEFAULT_RETENTION_CAP_POLICY = RETENTION_CAP_POLICY_PRE
RETENTION_CAP_POLICY_VERSIONS: Final[dict[str, str]] = {
    RETENTION_CAP_POLICY_PRE: (
        "historical default: apply the 2-per-industry cap before "
        "RETAIN_TOP20 replacement; a retained incumbent may exceed the cap"
    ),
    RETENTION_CAP_POLICY_POST: (
        "new arm: enforce the hard 2-per-industry cap after "
        "RETAIN_TOP20 replacement while preserving selection size where possible"
    ),
}
_IST = timezone(timedelta(hours=5, minutes=30))
_PARQUET_COLUMNS = ("symbol", "session", "high", "low", "close")
_PARQUET_REQUIRED_METADATA_V1 = (
    "schema_version",
    "provider",
    "request_identity_sha256",
    "adjustment_basis",
    "corporate_action_sha256",
    "retrieved_at",
    "from_session",
    "to_session",
    "row_count",
    "isin",
    "symbol",
)
_PARQUET_REQUIRED_METADATA_V5 = (
    "schema_version",
    "provider",
    "provider_version",
    "request_identity_sha256",
    "configuration_identity_sha256",
    "schema_identity_sha256",
    "contract_version",
    "price_basis",
    "volume_basis",
    "retrieved_at",
    "start",
    "end",
    "instrument_keys",
)
_PARQUET_METADATA_KEYS = frozenset(
    (*_PARQUET_REQUIRED_METADATA_V1, *_PARQUET_REQUIRED_METADATA_V5)
)

PRIMARY_PROFILE: Final = "GATE_RANK_NOVOL_PLUS_RETAIN"
PRIMARY_PROFILE_ALIAS: Final = "NOVOL25_RETAIN"
DEFAULT_RESEARCH_PROFILE = PRIMARY_PROFILE
RESEARCH_DEFAULT_PROFILE = PRIMARY_PROFILE
COMPARISON_PROFILE: Final = "BASELINE_R4"
PROMOTION_RESEARCH_DEFAULT: Final = "owner_approved_research_default_2026_12_29"

_PROMOTION_METADATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "breadth_policy",
        "breadth_parity",
        "primary_profile",
        "primary_profile_alias",
        "default_research_profile",
        "comparison_profile",
        "profile_order",
        "research_only",
        "promotion",
        "historical_max_dd_25bps_pct",
        "historical_max_dd_25bps_excess_pp",
        "historical_max_dd_ceiling_pct",
        "no_auto_execution",
        "research_default",
    }
)

RESEARCH_DEFAULT_METADATA: Final[dict[str, Any]] = {
    "research_only": True,
    "promotion": PROMOTION_RESEARCH_DEFAULT,
    "historical_max_dd_25bps_pct": 26.07,
    "historical_max_dd_25bps_excess_pp": 1.07,
    "historical_max_dd_ceiling_pct": 25.0,
    "no_auto_execution": True,
}
BREADTH_PARITY_METADATA: Final[dict[str, str]] = {
    "status": "EXACT_DISCREPANCY_DOCUMENTED",
    "cli_field": "breadth_v2_latest.pct_positive_60d",
    "cli_definition": (
        "percentage of valid scanned symbols with close(T) > close(T-60) "
        "(positive 60-session return), rounded to 0.1 pp"
    ),
    "backtest_field": "context.features[1][4]",
    "backtest_definition": (
        "percentage of symbols with close(T) > SMA50(T) over 50 sessions "
        "including T, unrounded 0-100 float"
    ),
    "default_profile_exposure_cap": "NONE_DISPLAY_ONLY",
    "note": (
        "CLI pct_positive_60d and backtest context.features[1][4] are not "
        "identical metrics; uncapped NOVOL25_RETAIN displays breadth only and "
        "never caps exposure from it."
    ),
}

PROFILE_ORDER: tuple[str, ...] = (
    PRIMARY_PROFILE,
    COMPARISON_PROFILE,
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
)


@dataclass(frozen=True)
class ProfileSpec:
    name: str
    w_novol: float
    w_clenow: float
    retain_top20: bool
    breadth_threshold_pct: float | None
    cap_exposure: float
    rebalance_every: int


PROFILE_SPECS: dict[str, ProfileSpec] = {
    "BASELINE_R4": ProfileSpec("BASELINE_R4", 0.00, 0.00, False, None, 1.0, 1),
    "GATE_RANK_NOVOL_PLUS_RETAIN": ProfileSpec(
        "GATE_RANK_NOVOL_PLUS_RETAIN", 0.25, 0.00, True, None, 1.0, 1
    ),
    "NOVOL15_CLENOW10_BREADTH42_CAP30": ProfileSpec(
        "NOVOL15_CLENOW10_BREADTH42_CAP30", 0.15, 0.10, True, 42.0, 0.30, 1
    ),
    "NOVOL15_CL10_WEEKLY3D_B42C30": ProfileSpec(
        "NOVOL15_CL10_WEEKLY3D_B42C30", 0.15, 0.10, True, 42.0, 0.30, 3
    ),
}


def research_default_metadata() -> dict[str, Any]:
    """Return a copy of the owner-approved research-default disclosure."""
    return {
        **RESEARCH_DEFAULT_METADATA,
        "primary_profile": PRIMARY_PROFILE,
        "primary_profile_alias": PRIMARY_PROFILE_ALIAS,
        "default_research_profile": DEFAULT_RESEARCH_PROFILE,
        "comparison_profile": COMPARISON_PROFILE,
        "profile_order": list(PROFILE_ORDER),
        "default_profile_exposure_cap": "NONE_DISPLAY_ONLY",
        "breadth_parity": dict(BREADTH_PARITY_METADATA),
    }


def retention_cap_policy_metadata() -> dict[str, Any]:
    """Return explicit versioned retention/industry-cap policy definitions."""
    return {
        "default_policy": DEFAULT_RETENTION_CAP_POLICY,
        "policies": dict(RETENTION_CAP_POLICY_VERSIONS),
    }


def mid_percentiles(values: Mapping[str, float]) -> dict[str, float]:
    """Cross-sectional percentile in ``[0, 1]`` with midranks for ties."""
    items = sorted(values.items(), key=lambda kv: kv[1])
    n = len(items)
    if n == 0:
        return {}
    if n == 1:
        return {items[0][0]: 0.5}
    out: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        pct = ((i + j) / 2.0) / (n - 1)
        for k in range(i, j + 1):
            out[items[k][0]] = pct
        i = j + 1
    return out


def clenow_score(closes: Sequence[float]) -> float | None:
    """Annualized exponential regression slope * R^2 over trailing closes."""
    n = len(closes)
    if n < 20 or any(not math.isfinite(c) or c <= 0 for c in closes):
        return None
    ys = [math.log(c) for c in closes]
    mx = (n - 1) / 2.0
    my = sum(ys) / n
    sxx = sum((i - mx) ** 2 for i in range(n))
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((i - mx) * (y - my) for i, y in enumerate(ys))
    if sxx <= 0 or syy <= 0:
        return None
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy)
    return (math.exp(max(-5.0, min(5.0, slope * 252.0))) - 1.0) * r2


def compute_symbol_features(
    bars: Sequence[tuple[date, float, float, float]],
    decision_date: date,
) -> dict[str, float] | None:
    """Compute causal ``NOVOL`` + Clenow features from ``(session, high, low, close)``.

    Strictly filters out any bar with ``session > decision_date`` so future
    data can never leak into a historical/forward decision.
    """
    causal = sorted(
        (b for b in bars if b[0] <= decision_date and b[3] > 0),
        key=lambda b: b[0],
    )
    if len(causal) < 100:
        return None
    window = causal[-100:]
    if window[-1][0] != decision_date:
        return None
    highs = [b[1] for b in window]
    lows = [b[2] for b in window]
    closes = [b[3] for b in window]
    if not all(math.isfinite(v) for seq in (highs, lows, closes) for v in seq) or any(
        h < lo for h, lo in zip(highs, lows, strict=True)
    ):
        return None

    last_close = closes[-1]
    sma100 = sum(closes) / 100.0
    ret20 = last_close / closes[-21] - 1.0
    if last_close > sma100 and ret20 > 0:
        weekly = 1.0
    elif last_close > sma100:
        weekly = 0.5
    else:
        weekly = 0.0

    clvs = [(c - lo) / (h - lo) for _d, h, lo, c in window[-5:] if h > lo]
    if not clvs:
        return None
    candle = sum(clvs) / len(clvs)

    ranges20 = [highs[k] - lows[k] for k in range(-21, -1)]
    med_range20 = statistics.median(ranges20)
    mean_range20 = sum(ranges20) / 20.0
    if med_range20 <= 0 or mean_range20 <= 0:
        return None
    prior_high20 = max(highs[-21:-1])
    ext_range = (last_close - prior_high20) / med_range20
    extension = max(0.0, min(1.0, 1.0 - max(0.0, ext_range) / 2.0))
    risk = -(mean_range20 / last_close)

    cl90 = clenow_score(closes[-90:])
    if cl90 is None:
        return None
    return {
        "weekly": weekly,
        "candle": candle,
        "extension": extension,
        "risk": risk,
        "clenow90": cl90,
        "close": last_close,
    }


def rerank_top20(
    base_ranking: Sequence[str],
    features_by_symbol: Mapping[str, Mapping[str, float]],
    *,
    w_novol: float,
    w_clenow: float,
) -> tuple[list[str], dict[str, float], dict[str, float]]:
    """Re-rank only ``base_ranking[:20]``; leave ranks 21+ untouched.

    Frozen raw-bounded NOVOL parity: ``weekly``, ``candle`` and ``extension``
    stay on their raw ``[0, 1]`` scales, ``risk`` is cross-sectionally
    mid-rank percentiled, their average is mid-rank percentiled once within the
    scored top-20, and the base/gate blend uses ``0.75/0.25``.  Percentiling
    all four components individually is a different strategy and is not used.
    """
    base_list = list(base_ranking)
    if w_novol == 0.0 and w_clenow == 0.0:
        return base_list, {}, {}
    top20 = base_list[:20]
    rest = base_list[20:]
    m = len(top20)
    if m == 0:
        return [], {}, {}

    scored_feats = {s: features_by_symbol[s] for s in top20 if s in features_by_symbol}
    novol_pct: dict[str, float] = {}
    clenow_pct: dict[str, float] = {}
    if scored_feats:
        rp = mid_percentiles({s: f["risk"] for s, f in scored_feats.items()})
        novol_pct = mid_percentiles(
            {
                s: (f["weekly"] + f["candle"] + f["extension"] + rp[s]) / 4.0
                for s, f in scored_feats.items()
            }
        )
        clenow_pct = mid_percentiles(
            {s: f["clenow90"] for s, f in scored_feats.items()}
        )

    w_base = 1.0 - w_novol - w_clenow
    top20_idx = {sym: pos for pos, sym in enumerate(top20)}
    scores: dict[str, float] = {}
    for pos, sym in enumerate(top20):
        bp = 1.0 - (pos / (m - 1)) if m > 1 else 0.5
        scores[sym] = (
            w_base * bp
            + w_novol * novol_pct.get(sym, 0.5)
            + w_clenow * clenow_pct.get(sym, 0.5)
        )
    reranked = sorted(top20, key=lambda s: (-scores[s], top20_idx[s])) + rest
    return reranked, novol_pct, clenow_pct


def select_top10_with_industry_cap(
    ordered_symbols: Sequence[str],
    industries: Mapping[str, str],
    *,
    max_names: int = 10,
    max_per_industry: int = 2,
) -> list[str]:
    """Select up to ``max_names`` respecting the per-industry cap."""
    picked: list[str] = []
    counts: dict[str, int] = {}
    for sym in ordered_symbols:
        ind = industries.get(sym) or "UNKNOWN"
        if counts.get(ind, 0) >= max_per_industry:
            continue
        picked.append(sym)
        counts[ind] = counts.get(ind, 0) + 1
        if len(picked) >= max_names:
            break
    return picked


def _enforce_industry_cap_preserving_size(
    selected: Sequence[str],
    ranking: Sequence[str],
    industries: Mapping[str, str],
    *,
    max_per_industry: int = 2,
) -> list[str]:
    """Filter to the hard industry cap, then backfill up to original size."""
    pos = {s: i for i, s in enumerate(ranking)}
    target_size = len(selected)
    ordered = sorted(dict.fromkeys(selected), key=lambda s: pos.get(s, 9999))
    picked: list[str] = []
    counts: dict[str, int] = {}

    def _add(symbol: str) -> None:
        ind = industries.get(symbol) or "UNKNOWN"
        if counts.get(ind, 0) >= max_per_industry:
            return
        picked.append(symbol)
        counts[ind] = counts.get(ind, 0) + 1

    for symbol in ordered:
        _add(symbol)
    if len(picked) < target_size:
        picked_set = set(picked)
        for symbol in ranking:
            if len(picked) >= target_size:
                break
            if symbol not in picked_set:
                _add(symbol)
                picked_set = set(picked)
    return sorted(picked, key=lambda s: pos.get(s, 9999))


def apply_retain_top20(
    selected: Sequence[str],
    held_symbols: Sequence[str],
    ranking: Sequence[str],
    *,
    industries: Mapping[str, str] | None = None,
    cap_policy: str = DEFAULT_RETENTION_CAP_POLICY,
) -> list[str]:
    """Match frozen ``_apply_retention`` with an explicit cap policy version.

    ``RETAIN_TOP20_PRE_INDUSTRY_CAP@v1`` (default) preserves the historical
    behavior: the 2-per-industry cap is applied before retention, so a retained
    incumbent can produce three names in one industry.  The
    ``RETAIN_TOP20_POST_INDUSTRY_CAP@v1`` arm enforces the hard cap after
    retention while keeping the original selection size when possible.
    """
    if cap_policy not in RETENTION_CAP_POLICY_VERSIONS:
        raise ValueError(f"unsupported retention cap policy: {cap_policy}")
    if cap_policy == RETENTION_CAP_POLICY_POST and industries is None:
        raise ValueError("post-retention cap policy requires industries")
    if not selected or not held_symbols:
        return list(selected)
    held_set = set(held_symbols)
    out = list(selected)
    out_set = set(out)
    pos = {s: i for i, s in enumerate(ranking)}
    candidates = [s for s in ranking[10:20] if s in held_set and s not in out_set]
    if not candidates:
        return out
    incumbent = candidates[0]
    new_targets = [s for s in out if s not in held_set]
    if not new_targets or any(s not in pos for s in new_targets):
        return out
    drop = max(new_targets, key=lambda s: pos[s])
    out.remove(drop)
    out.append(incumbent)
    if cap_policy == RETENTION_CAP_POLICY_POST:
        if industries is None:
            raise ValueError("post-retention cap policy requires industries")
        out = _enforce_industry_cap_preserving_size(out, ranking, industries)
    return sorted(out, key=lambda s: pos.get(s, 9999))


def apply_breadth_cap(
    target_weights: Mapping[str, float],
    breadth_pct: float | None,
    *,
    breadth_threshold_pct: float | None,
    cap_exposure: float,
) -> tuple[dict[str, float], bool]:
    """Scale target weights down to ``cap_exposure`` when ``breadth_pct < threshold``."""
    out = dict(target_weights)
    if (
        not out
        or breadth_threshold_pct is None
        or breadth_pct is None
        or not math.isfinite(breadth_pct)
    ):
        return out, False
    if breadth_pct < breadth_threshold_pct:
        total = sum(out.values())
        if total > cap_exposure + 1e-12:
            scale = cap_exposure / total
            return {k: v * scale for k, v in out.items()}, True
    return out, False


def _canonical_sha256(payload: Mapping[str, Any]) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def evaluate_session(
    *,
    decision_session: date,
    session_index: int,
    base_ranking: Sequence[str],
    industries: Mapping[str, str],
    bars_by_symbol: Mapping[str, Sequence[tuple[date, float, float, float]]],
    breadth_pct: float | None,
    prior_state_by_profile: Mapping[str, Mapping[str, Any]] | None = None,
    retention_cap_policy: str = DEFAULT_RETENTION_CAP_POLICY,
    input_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate all 4 tracked profiles causally for one decision close."""
    if retention_cap_policy not in RETENTION_CAP_POLICY_VERSIONS:
        raise ValueError(f"unsupported retention cap policy: {retention_cap_policy}")
    prior = prior_state_by_profile or {}
    top20 = list(base_ranking[:20])
    feats: dict[str, dict[str, float]] = {}
    for sym in top20:
        f = compute_symbol_features(bars_by_symbol.get(sym, ()), decision_session)
        if f is not None:
            feats[sym] = f

    profiles_out: dict[str, dict[str, Any]] = {}
    for name in PROFILE_ORDER:
        spec = PROFILE_SPECS[name]
        prev = prior.get(name, {})
        prev_symbols = list(prev.get("symbols") or ())
        prev_weights = dict(prev.get("target_weights") or {})
        hold_cadence = (
            spec.rebalance_every > 1
            and session_index > 0
            and (session_index % spec.rebalance_every) != 0
            and bool(prev_weights)
        )
        if hold_cadence:
            weights = {k: round(float(v), 6) for k, v in prev_weights.items()}
            selected = list(prev_symbols)
            capped = bool(prev.get("capped", False))
            rebalanced = False
        else:
            ordered, _nv_p, _cl_p = rerank_top20(
                base_ranking,
                feats,
                w_novol=spec.w_novol,
                w_clenow=spec.w_clenow,
            )
            selected = select_top10_with_industry_cap(ordered, industries)
            if spec.retain_top20:
                selected = apply_retain_top20(
                    selected,
                    prev_symbols,
                    ordered,
                    industries=industries,
                    cap_policy=retention_cap_policy,
                )
            eq_w = (1.0 / len(selected)) if selected else 0.0
            raw_weights = dict.fromkeys(selected, eq_w)
            scaled, capped = apply_breadth_cap(
                raw_weights,
                breadth_pct,
                breadth_threshold_pct=spec.breadth_threshold_pct,
                cap_exposure=spec.cap_exposure,
            )
            weights = {k: round(v, 6) for k, v in scaled.items()}
            rebalanced = True

        total_exp = round(sum(weights.values()), 6)
        role = (
            "PRIMARY_DEFAULT_RESEARCH"
            if name == PRIMARY_PROFILE
            else "COMPARISON_BASELINE"
            if name == COMPARISON_PROFILE
            else "SECONDARY_RESEARCH"
        )
        profiles_out[name] = {
            "role": role,
            "symbols": selected,
            "target_weights": weights,
            "target_exposure": total_exp,
            "idle_cash_fraction": round(max(0.0, 1.0 - total_exp), 6),
            "capped": capped,
            "rebalanced": rebalanced,
            "turnover_vs_prior": round(
                0.5
                * sum(
                    abs(weights.get(s, 0.0) - float(prev_weights.get(s, 0.0)))
                    for s in set(weights) | set(prev_weights)
                ),
                6,
            )
            if prev_weights
            else None,
        }

    entry: dict[str, Any] = {
        "schema": SCHEMA_ENTRY,
        "decision_session": decision_session.isoformat(),
        "session_index": session_index,
        "breadth_pct": round(breadth_pct, 4) if breadth_pct is not None else None,
        "breadth_policy": "DISPLAY_ONLY_NO_EXPOSURE_CAP",
        "breadth_parity": dict(BREADTH_PARITY_METADATA),
        "top20_scored": len(feats),
        "top20_total": len(top20),
        "primary_profile": PRIMARY_PROFILE,
        "primary_profile_alias": PRIMARY_PROFILE_ALIAS,
        "default_research_profile": DEFAULT_RESEARCH_PROFILE,
        "comparison_profile": COMPARISON_PROFILE,
        "profile_order": list(PROFILE_ORDER),
        **RESEARCH_DEFAULT_METADATA,
        "research_default": research_default_metadata(),
        "profiles": profiles_out,
    }
    if retention_cap_policy != DEFAULT_RETENTION_CAP_POLICY:
        entry["retention_cap_policy"] = retention_cap_policy
    if input_identity is not None:
        identity_payload = dict(input_identity)
        entry["input_identity"] = identity_payload
        entry["input_identity_sha256"] = _canonical_sha256(identity_payload)
    entry["entry_sha256"] = _canonical_sha256(_entry_digest_payload(entry))
    return entry


_ENTRY_DIGEST_EXCLUDED_KEYS: Final[frozenset[str]] = frozenset(
    {"entry_sha256", "input_identity", "input_identity_sha256"}
)


def _entry_digest_payload(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Return the legacy-compatible core payload covered by ``entry_sha256``.

    Additive input provenance is stored in the ledger entry but excluded from
    the historical entry digest so replayed control hashes remain identical to
    the frozen Python reference.
    """
    return {
        key: value
        for key, value in entry.items()
        if key not in _ENTRY_DIGEST_EXCLUDED_KEYS
    }


def verify_entry_digest(entry: Mapping[str, Any]) -> str:
    """Recompute and verify ``entry_sha256`` against canonical payload bytes."""
    if not isinstance(entry, Mapping):
        raise ValueError("forward-paper entry must be a mapping")
    recorded = entry.get("entry_sha256")
    if not isinstance(recorded, str) or len(recorded) != 64:
        raise ValueError("forward-paper entry missing valid entry_sha256")
    expected = _canonical_sha256(_entry_digest_payload(entry))
    if recorded != expected:
        raise ValueError(
            f"corrupt forward-paper entry digest for "
            f"{entry.get('decision_session')}: {recorded} != {expected}"
        )
    has_identity = "input_identity" in entry
    has_identity_sha = "input_identity_sha256" in entry
    if has_identity or has_identity_sha:
        session = entry.get("decision_session")
        if not (has_identity and has_identity_sha):
            raise ValueError(f"incomplete forward-paper input identity for {session}")
        identity = entry["input_identity"]
        identity_sha = entry["input_identity_sha256"]
        if not isinstance(identity, Mapping):
            raise ValueError(f"invalid forward-paper input identity for {session}")
        if (
            not isinstance(identity_sha, str)
            or len(identity_sha) != 64
            or any(ch not in "0123456789abcdef" for ch in identity_sha)
        ):
            raise ValueError(
                f"invalid forward-paper input identity digest for {session}"
            )
        expected_identity_sha = _canonical_sha256(identity)
        if identity_sha != expected_identity_sha:
            raise ValueError(
                f"corrupt forward-paper input identity for {session}: "
                f"{identity_sha} != {expected_identity_sha}"
            )
    return expected


def _assert_ledger_path_safe(path: Path) -> None:
    if not path.is_absolute():
        raise ValueError("shadow ledger path must be absolute")
    current = Path(path.anchor)
    for part in path.parent.parts[1:]:
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("shadow ledger parent must be a real directory")
    for target in (path, path.with_name(f"{path.name}.lock")):
        try:
            info = os.lstat(target)
        except FileNotFoundError:
            continue
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
        ):
            raise ValueError("shadow ledger or lock is not a regular owner file")


def _open_regular_nofollow(path: Path, flags: int, mode: int = 0o600) -> int:
    try:
        descriptor = os.open(path, flags | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    except OSError as error:
        raise ValueError("shadow ledger path is unsafe or unreadable") from error
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise ValueError("shadow ledger file must be a regular owner file")
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def read_ledger(path: Path) -> list[dict[str, Any]]:
    _assert_ledger_path_safe(path)
    if not os.path.lexists(path):
        return []
    descriptor = _open_regular_nofollow(path, os.O_RDONLY)
    with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
        text = handle.read()
    entries: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        row = json.loads(line)
        verify_entry_digest(row)
        entries.append(row)
    return entries


def _is_pre_promotion_entry(row: Mapping[str, Any]) -> bool:
    if row.get("promotion", "none") != "none":
        return False
    return not any(key in row for key in (_PROMOTION_METADATA_KEYS - {"promotion"}))


def _core_entry_payload(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Return canonical entry payload without additive promotion metadata."""
    core = {
        key: value
        for key, value in entry.items()
        if key not in _ENTRY_DIGEST_EXCLUDED_KEYS
        and key not in _PROMOTION_METADATA_KEYS
    }
    raw_profiles = entry.get("profiles")
    if isinstance(raw_profiles, Mapping):
        core["profiles"] = {
            name: (
                {k: v for k, v in pdata.items() if k != "role"}
                if isinstance(pdata, Mapping)
                else pdata
            )
            for name, pdata in raw_profiles.items()
        }
    return core


@contextmanager
def _ledger_exclusive_lock(path: Path) -> Iterator[None]:
    """Hold an exclusive advisory lock on a sibling lock file for one ledger write."""
    _assert_ledger_path_safe(path)
    current = Path(path.anchor)
    for part in path.parent.parts[1:]:
        next_path = current / part
        with suppress(FileExistsError):
            os.mkdir(next_path, mode=0o700)
        info = os.lstat(next_path)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("shadow ledger parent must be a real directory")
        current = next_path
    lock_path = path.with_name(f"{path.name}.lock")
    _assert_ledger_path_safe(path)
    descriptor = _open_regular_nofollow(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _append_ledger_entry_locked(path: Path, entry: Mapping[str, Any]) -> bool:
    digest = verify_entry_digest(entry)
    existing = read_ledger(path)
    session = str(entry["decision_session"])
    incoming_identity_sha = entry.get("input_identity_sha256")
    for row in existing:
        if row.get("decision_session") == session:
            existing_identity_sha = row.get("input_identity_sha256")
            if (
                isinstance(existing_identity_sha, str)
                and isinstance(incoming_identity_sha, str)
                and existing_identity_sha != incoming_identity_sha
            ):
                raise ValueError(
                    f"conflicting forward-paper input identity for {session}: "
                    f"{existing_identity_sha} != {incoming_identity_sha}"
                )
            if row.get("entry_sha256") != digest:
                if _is_pre_promotion_entry(row) and (
                    _core_entry_payload(row) == _core_entry_payload(entry)
                ):
                    return False
                raise ValueError(
                    f"conflicting forward-paper entry for {session}: "
                    f"{row.get('entry_sha256')} != {digest}"
                )
            return False
    if existing:
        latest = max(str(row.get("decision_session", "")) for row in existing)
        if session < latest:
            raise ValueError(
                f"out-of-order forward-paper backfill rejected: "
                f"{session} < latest recorded {latest}"
            )
    _assert_ledger_path_safe(path)
    descriptor = _open_regular_nofollow(
        path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600
    )
    with os.fdopen(descriptor, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return True


def append_ledger_entry(path: Path, entry: Mapping[str, Any]) -> bool:
    """Append ``entry`` idempotently; returns True if written, False if duplicate.

    Verifies both stored and incoming canonical SHA-256 digests, preserves
    idempotent replay for unchanged pre-promotion v1 entries whose core payload
    matches, rejects conflicting re-records of an existing session, and rejects
    out-of-order backfills strictly earlier than the ledger's latest session.
    The complete read/check/append transaction holds an exclusive sibling-file
    lock so concurrent writers cannot corrupt or duplicate appended records.
    """
    verify_entry_digest(entry)
    with _ledger_exclusive_lock(path):
        return _append_ledger_entry_locked(path, entry)


def summarize_ledger(
    entries: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Summarize accrued out-of-sample forward-paper shadow sessions."""
    by_profile: dict[str, dict[str, Any]] = {}
    for name in PROFILE_ORDER:
        capped_days = 0
        rebalanced_days = 0
        exp_vals: list[float] = []
        cash_vals: list[float] = []
        turn_vals: list[float] = []
        for entry in entries:
            p = (entry.get("profiles") or {}).get(name) or {}
            if p.get("capped"):
                capped_days += 1
            if p.get("rebalanced"):
                rebalanced_days += 1
            if isinstance(p.get("target_exposure"), (int, float)):
                exp_vals.append(float(p["target_exposure"]))
            if isinstance(p.get("idle_cash_fraction"), (int, float)):
                cash_vals.append(float(p["idle_cash_fraction"]))
            if isinstance(p.get("turnover_vs_prior"), (int, float)):
                turn_vals.append(float(p["turnover_vs_prior"]))
        by_profile[name] = {
            "sessions": len(entries),
            "rebalanced_days": rebalanced_days,
            "capped_days": capped_days,
            "mean_target_exposure_pct": round(100.0 * sum(exp_vals) / len(exp_vals), 2)
            if exp_vals
            else None,
            "mean_idle_cash_pct": round(100.0 * sum(cash_vals) / len(cash_vals), 2)
            if cash_vals
            else None,
            "mean_one_way_turnover_pct": round(
                100.0 * sum(turn_vals) / len(turn_vals), 2
            )
            if turn_vals
            else None,
        }
    return {
        "schema": SCHEMA_SUMMARY,
        "sessions_recorded": len(entries),
        "first_session": entries[0]["decision_session"] if entries else None,
        "last_session": entries[-1]["decision_session"] if entries else None,
        "primary_profile": PRIMARY_PROFILE,
        "primary_profile_alias": PRIMARY_PROFILE_ALIAS,
        "default_research_profile": DEFAULT_RESEARCH_PROFILE,
        "comparison_profile": COMPARISON_PROFILE,
        "profile_order": list(PROFILE_ORDER),
        **RESEARCH_DEFAULT_METADATA,
        "research_default": research_default_metadata(),
        "breadth_parity": dict(BREADTH_PARITY_METADATA),
        "profiles": by_profile,
    }


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _canonical_digest(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    ).encode("utf-8")
    return _sha256_bytes(encoded)


def _parse_aware_metadata_datetime(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"invalid adjusted daily metadata {field}") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"invalid adjusted daily metadata {field}")
    return parsed


def _parquet_footer_metadata(path: Path) -> tuple[dict[str, str], int, bool]:
    try:
        parquet_file = pq.ParquetFile(path)
    except Exception:
        raise ValueError(f"adjusted daily parquet unreadable: {path.name}") from None
    raw_metadata = parquet_file.metadata.metadata or {}
    wanted = {key.encode("ascii"): key for key in _PARQUET_METADATA_KEYS}
    metadata: dict[str, str] = {}
    for key, value in raw_metadata.items():
        key_text = wanted.get(key) if isinstance(key, bytes) else None
        if key_text is None:
            continue
        metadata[key_text] = (
            value.decode("utf-8", errors="ignore")
            if isinstance(value, bytes)
            else str(value)
        )
    if "schema_version" not in metadata:
        raise ValueError("adjusted daily metadata missing fields: schema_version")
    session_is_string = False
    try:
        field = parquet_file.schema_arrow.field("session")
        session_is_string = "string" in str(field.type).lower()
    except Exception:
        session_is_string = False
    return metadata, parquet_file.metadata.num_rows, session_is_string


def _provider_key(value: str) -> str:
    return value.strip().casefold().replace("_", "-")


def _instrument_key_matches(
    key: str,
    target_symbols: set[str],
    target_isins: Mapping[str, str],
) -> bool:
    parts = key.split(":")
    if len(parts) != 3 or any(not part.strip() for part in parts):
        raise ValueError("invalid adjusted daily instrument key")
    isin, _exchange, symbol = (part.strip() for part in parts)
    expected_isin = target_isins.get(symbol)
    if expected_isin is not None:
        return isin == expected_isin
    if symbol in target_symbols:
        return True
    return bool(expected_isin is None and isin in set(target_isins.values()))


def _load_ranked_pool_input(  # noqa: C901 - closed ranked pool validation
    rf_path: Path, decision_session: date
) -> tuple[list[str], dict[str, str], dict[str, Any], dict[str, str]]:
    iso = decision_session.isoformat()
    raw_bytes = rf_path.read_bytes()
    try:
        document = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("invalid ranked pool JSON") from None
    if not isinstance(document, Mapping):
        raise ValueError("ranked pool JSON must be an object")
    for session_key in ("session", "decision_session"):
        embedded = document.get(session_key)
        if embedded is not None and str(embedded) != iso:
            raise ValueError(f"ranked pool {session_key} mismatch: {embedded} != {iso}")
    raw_pool = document.get("ranked_pool")
    if not isinstance(raw_pool, list) or not raw_pool:
        raise ValueError("ranked pool missing or empty")
    rows: list[dict[str, Any]] = []
    symbols: list[str] = []
    seen: set[str] = set()
    for raw_row in raw_pool:
        if not isinstance(raw_row, Mapping):
            raise ValueError("ranked pool row must be an object")
        raw_symbol = raw_row.get("symbol")
        if not isinstance(raw_symbol, str) or not raw_symbol.strip():
            raise ValueError("ranked pool row missing symbol")
        symbol = raw_symbol.strip()
        if symbol in seen:
            raise ValueError(f"duplicate ranked pool symbol: {symbol}")
        seen.add(symbol)
        symbols.append(symbol)
        rows.append(dict(raw_row))
    industries = {
        str(row["symbol"]).strip(): str(row.get("industry") or "UNKNOWN")
        for row in rows
    }
    target_isins: dict[str, str] = {}
    for row in rows[:20]:
        symbol = str(row["symbol"]).strip()
        raw_isin = row.get("isin")
        if isinstance(raw_isin, str) and raw_isin.strip():
            target_isins[symbol] = raw_isin.strip()
    identity = {
        "file": rf_path.name,
        "session": iso,
        "raw_sha256": _sha256_bytes(raw_bytes),
        "ranked_pool_sha256": _canonical_digest(rows),
        "revision_id": _sha256_bytes(raw_bytes),
    }
    return symbols, industries, identity, target_isins


def _paper_digest(value: Mapping[str, Any]) -> str:
    """Match the canonical sealed-watchlist digest serialization."""
    body = json.dumps(value, sort_keys=True, allow_nan=False).encode("utf-8")
    return _sha256_bytes(body)


def _canonical_pool_rows(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw_pool = document.get("ranked_pool")
    if not isinstance(raw_pool, list) or not raw_pool:
        raise ValueError("canonical ranked pool missing or empty")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for expected_rank, raw_row in enumerate(raw_pool, 1):
        if not isinstance(raw_row, Mapping):
            raise ValueError("canonical ranked pool row must be an object")
        symbol = raw_row.get("symbol")
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("canonical ranked pool row missing symbol")
        symbol = symbol.strip()
        if symbol in seen:
            raise ValueError(f"duplicate canonical ranked pool symbol: {symbol}")
        seen.add(symbol)
        if raw_row.get("rank") != expected_rank:
            raise ValueError("canonical ranked pool rank is not sequential")
        score = raw_row.get("score")
        if type(score) not in {int, float} or not math.isfinite(float(score)):
            raise ValueError("canonical ranked pool score is invalid")
        rows.append(dict(raw_row))
    return rows


def _load_canonical_ranked_pool_input(  # noqa: C901 - closed canonical checks
    canonical_path: Path, decision_session: date
) -> tuple[list[str], dict[str, str], dict[str, Any], dict[str, str]]:
    if canonical_path.is_symlink() or not canonical_path.is_file():
        raise ValueError("canonical ranked watchlist unavailable or unsafe")
    if canonical_path.stat().st_size > 512_000:
        raise ValueError("canonical ranked watchlist too large")
    raw_bytes = canonical_path.read_bytes()
    try:
        envelope = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("invalid canonical ranked watchlist JSON") from None
    if not isinstance(envelope, Mapping):
        raise ValueError("canonical ranked watchlist must be an object")
    decision = envelope.get("decision")
    recorded_at = envelope.get("recorded_at")
    receipt_digest = envelope.get("receipt_digest")
    if (
        not isinstance(decision, Mapping)
        or not isinstance(recorded_at, str)
        or not isinstance(receipt_digest, str)
    ):
        raise ValueError("canonical ranked watchlist envelope is invalid")
    expected_receipt = _paper_digest({"recorded_at": recorded_at, "decision": decision})
    if receipt_digest != expected_receipt:
        raise ValueError("canonical ranked watchlist receipt digest mismatch")
    decision_raw = dict(decision)
    digest = decision_raw.pop("digest", None)
    if not isinstance(digest, str) or digest != _paper_digest(decision_raw):
        raise ValueError("canonical ranked watchlist digest mismatch")
    iso = decision_session.isoformat()
    if (
        decision.get("schema") != "isolated-swing-paper-close@v1"
        or decision.get("profile") != "nifty500-industry-buffered-breadth-rank-first"
        or decision.get("status") != "WATCHLIST_ONLY"
        or decision.get("universe") != "NIFTY_500"
        or decision.get("session") != iso
    ):
        raise ValueError("canonical ranked watchlist identity mismatch")
    rows = _canonical_pool_rows(decision)
    symbols = [str(row["symbol"]).strip() for row in rows]
    industries = {
        str(row["symbol"]).strip(): str(row.get("industry") or "UNKNOWN")
        for row in rows
    }
    target_isins: dict[str, str] = {}
    for row in rows[:20]:
        symbol = str(row["symbol"]).strip()
        raw_isin = row.get("isin")
        if isinstance(raw_isin, str) and raw_isin.strip():
            target_isins[symbol] = raw_isin.strip()
    identity = {
        "file": canonical_path.name,
        "source": "canonical_sealed_ranked_watchlist",
        "session": iso,
        "raw_sha256": _sha256_bytes(raw_bytes),
        "ranked_pool_sha256": _canonical_digest(rows),
        "revision_id": _sha256_bytes(raw_bytes),
        "receipt_digest": receipt_digest,
    }
    return symbols, industries, identity, target_isins


def _load_breadth_input(  # noqa: C901 - explicit session/identity validation
    br_path: Path, decision_session: date
) -> tuple[float | None, dict[str, Any] | None]:
    if not br_path.exists():
        return None, None
    iso = decision_session.isoformat()
    raw_bytes = br_path.read_bytes()
    try:
        document = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("invalid breadth JSON") from None
    if not isinstance(document, Mapping):
        raise ValueError("breadth JSON must be an object")
    schema = document.get("schema")
    if schema is not None and schema != "market-breadth-trend@v1":
        raise ValueError(f"unsupported breadth schema: {schema}")
    window = document.get("window")
    window_last = window.get("last") if isinstance(window, Mapping) else None
    latest_raw = document.get("breadth_v2_latest")
    latest = latest_raw if isinstance(latest_raw, Mapping) else {}
    latest_session = latest.get("session")
    observed_sessions = [
        str(value) for value in (window_last, latest_session) if value is not None
    ]
    raw_val = latest.get("pct_positive_60d")
    if raw_val is None:
        raw_val = latest.get("pct_positive_20d")
    has_breadth_value = raw_val is not None or bool(document.get("sessions"))
    if not observed_sessions:
        if not has_breadth_value:
            # An empty breadth report with no observations is an explicit
            # unavailable datapoint, not stale breadth evidence.
            return None, None
        raise ValueError("breadth file not bound to decision session")
    if any(session != iso for session in observed_sessions):
        raise ValueError(
            "stale breadth file: "
            + ", ".join(sorted(set(observed_sessions)))
            + f" != {iso}"
        )
    breadth_pct: float | None = None
    if isinstance(raw_val, str) and raw_val.strip().endswith("%"):
        breadth_pct = float(raw_val.strip()[:-1])
    elif isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        breadth_pct = float(raw_val)
    if breadth_pct is not None and (
        not math.isfinite(breadth_pct) or not 0.0 <= breadth_pct <= 100.0
    ):
        raise ValueError("invalid breadth percentage")
    identity = {
        "file": br_path.name,
        "session": iso,
        "schema": schema,
        "raw_sha256": _sha256_bytes(raw_bytes),
        "breadth_v2_sha256": _canonical_digest(latest),
        "revision_id": _sha256_bytes(raw_bytes),
    }
    return breadth_pct, identity


def _coerce_bar_session(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if len(text) >= 10:
            try:
                return date.fromisoformat(text[:10])
            except ValueError:
                pass
    raise ValueError("invalid adjusted daily session value")


def _adjusted_daily_file_paths(adjusted_daily_root: Path) -> list[Path]:
    patterns = (
        "provider=*/req=*/data.parquet",
        "provider=*/request=*/data.parquet",
    )
    matched: set[Path] = set()
    for pattern in patterns:
        matched.update(adjusted_daily_root.glob(pattern))
    all_data = set(adjusted_daily_root.rglob("data.parquet"))
    unexpected = sorted(
        path.relative_to(adjusted_daily_root).as_posix() for path in all_data - matched
    )
    if unexpected:
        raise ValueError(
            "unexpected adjusted daily parquet layout: " + ", ".join(unexpected[:5])
        )
    return sorted(
        matched, key=lambda path: path.relative_to(adjusted_daily_root).as_posix()
    )


def _load_adjusted_daily_bars(  # noqa: C901 - bounded metadata and scan checks
    adjusted_daily_root: Path,
    target_symbols: set[str],
    decision_session: date,
    target_isins: Mapping[str, str] | None = None,
) -> tuple[
    dict[str, list[tuple[date, float, float, float]]],
    dict[str, Any],
]:
    if not adjusted_daily_root.exists():
        return {}, {
            "status": "NO_FILES",
            "file_count": 0,
            "bar_count": 0,
            "files_sha256": _canonical_digest([]),
            "bars_sha256": _canonical_digest([]),
            "revision_id": _canonical_digest([]),
            "files": [],
        }
    target_isin_map = dict(target_isins or {})
    files = _adjusted_daily_file_paths(adjusted_daily_root)
    selected_files: list[dict[str, Any]] = []
    bars_by_sym: dict[str, dict[date, tuple[float, float, float]]] = {}
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"invalid adjusted daily parquet path: {path.name}")
        relative_path = path.relative_to(adjusted_daily_root).as_posix()
        metadata, footer_rows, session_is_string = _parquet_footer_metadata(path)
        schema_version = metadata["schema_version"]
        if schema_version == "1":
            required_metadata = _PARQUET_REQUIRED_METADATA_V1
            schema_label = "1"
        elif schema_version == "5":
            required_metadata = _PARQUET_REQUIRED_METADATA_V5
            schema_label = "5"
        else:
            raise ValueError(f"unsupported adjusted daily schema: {relative_path}")
        missing = [key for key in required_metadata if key not in metadata]
        if missing:
            raise ValueError(
                "adjusted daily metadata missing fields: " + ", ".join(missing)
            )
        provider_directory = path.parent.parent.name
        if not provider_directory.startswith("provider="):
            raise ValueError(f"adjusted daily provider mismatch: {relative_path}")
        if _provider_key(provider_directory.removeprefix("provider=")) != _provider_key(
            metadata["provider"]
        ):
            raise ValueError(f"adjusted daily provider mismatch: {relative_path}")
        request_directory = path.parent.name
        if request_directory.startswith("request="):
            request_prefix = "request="
        elif request_directory.startswith("req="):
            request_prefix = "req="
        else:
            raise ValueError(f"invalid adjusted daily request layout: {relative_path}")
        if metadata["request_identity_sha256"] != request_directory.removeprefix(
            request_prefix
        ):
            raise ValueError(
                f"adjusted daily request identity mismatch: {relative_path}"
            )
        try:
            if schema_label == "1":
                row_count = int(metadata["row_count"])
                start_date = date.fromisoformat(metadata["from_session"])
                end_date = date.fromisoformat(metadata["to_session"])
                raw_keys: object = []
            else:
                row_count = 1
                start_date = date.fromisoformat(metadata["start"])
                end_date = date.fromisoformat(metadata["end"])
                raw_keys = json.loads(metadata["instrument_keys"])
        except (TypeError, ValueError, json.JSONDecodeError):
            raise ValueError(
                f"invalid adjusted daily metadata: {relative_path}"
            ) from None
        if schema_label == "1":
            if row_count <= 0 or row_count != footer_rows:
                raise ValueError(f"adjusted daily row count mismatch: {relative_path}")
            if not metadata["symbol"].strip() or not metadata["isin"].strip():
                raise ValueError(f"invalid adjusted daily identity: {relative_path}")
            if not metadata["adjustment_basis"].strip():
                raise ValueError(f"invalid adjusted daily basis: {relative_path}")
            instrument_keys: list[str] = []
        else:
            if footer_rows <= 0:
                raise ValueError(f"adjusted daily row count mismatch: {relative_path}")
            for field_name in (
                "provider_version",
                "configuration_identity_sha256",
                "schema_identity_sha256",
                "contract_version",
                "price_basis",
                "volume_basis",
            ):
                if not metadata[field_name].strip():
                    raise ValueError(
                        f"invalid adjusted daily metadata {field_name}: {relative_path}"
                    )
            if (
                not isinstance(raw_keys, list)
                or not raw_keys
                or any(
                    not isinstance(item, str) or not item.strip() for item in raw_keys
                )
            ):
                raise ValueError(
                    f"invalid adjusted daily instrument_keys: {relative_path}"
                )
            instrument_keys = [item.strip() for item in raw_keys]
        retrieved_at = _parse_aware_metadata_datetime(
            metadata["retrieved_at"], "retrieved_at"
        )
        # Skip strictly future-only partitions before applying overlapping
        # future-revision rejection: they cannot contribute rows at/before the
        # decision session.
        if start_date > decision_session:
            continue
        if end_date > decision_session:
            raise ValueError(
                f"future revision {relative_path}: end "
                f"{end_date.isoformat()} exceeds {decision_session.isoformat()}"
            )
        if retrieved_at.astimezone(_IST).date() > decision_session:
            raise ValueError(
                f"future revision {relative_path}: retrieved_at "
                f"{retrieved_at.isoformat()} is after {decision_session.isoformat()}"
            )
        if schema_label == "1":
            symbol = metadata["symbol"].strip()
            if symbol not in target_symbols:
                continue
            matched_keys: list[str] = []
        else:
            matched_keys = [
                key
                for key in instrument_keys
                if _instrument_key_matches(key, target_symbols, target_isin_map)
            ]
            if not matched_keys:
                continue
        try:
            session_filter_value: object = (
                decision_session.isoformat() if session_is_string else decision_session
            )
            table = pq.read_table(
                path,
                columns=list(_PARQUET_COLUMNS),
                filters=[
                    ("symbol", "in", sorted(target_symbols)),
                    ("session", "<=", session_filter_value),
                ],
            )
        except Exception:
            raise ValueError(
                f"adjusted daily parquet unreadable: {relative_path}"
            ) from None
        manifest_entry: dict[str, Any] = {
            "path": relative_path,
            "schema_version": schema_label,
            "provider": metadata["provider"],
            "request_identity_sha256": metadata["request_identity_sha256"],
            "retrieved_at": retrieved_at.astimezone(_IST).isoformat(),
            "from_session": start_date.isoformat(),
            "to_session": end_date.isoformat(),
        }
        if schema_label == "1":
            manifest_entry["symbol"] = metadata["symbol"].strip()
            manifest_entry["isin"] = metadata["isin"].strip()
        else:
            manifest_entry["instrument_count"] = len(instrument_keys)
            manifest_entry["instrument_keys_sha256"] = _canonical_digest(
                instrument_keys
            )
            manifest_entry["matched_instrument_count"] = len(matched_keys)
        selected_files.append(manifest_entry)
        if table.num_rows == 0:
            continue
        for sym, raw_session, hi, lo, cl in zip(
            table.column("symbol").to_pylist(),
            table.column("session").to_pylist(),
            table.column("high").to_pylist(),
            table.column("low").to_pylist(),
            table.column("close").to_pylist(),
            strict=True,
        ):
            sym_text = str(sym)
            if sym_text not in target_symbols:
                continue
            try:
                sess = _coerce_bar_session(raw_session)
            except ValueError:
                raise ValueError(
                    f"invalid adjusted daily session value: {relative_path}"
                ) from None
            if sess > decision_session:
                continue
            if hi is None or lo is None or cl is None:
                continue
            low_f, high_f, close_f = float(lo), float(hi), float(cl)
            if (
                not all(math.isfinite(v) for v in (low_f, high_f, close_f))
                or close_f <= 0
            ):
                continue
            value = (high_f, low_f, close_f)
            existing = bars_by_sym.setdefault(sym_text, {}).get(sess)
            if existing is not None and existing != value:
                raise ValueError(
                    f"conflicting duplicate adjusted bar for {sym_text} on "
                    f"{sess.isoformat()}"
                )
            bars_by_sym[sym_text][sess] = value
    bars_out = {
        sym: [(s, *dmap[s]) for s in sorted(dmap)] for sym, dmap in bars_by_sym.items()
    }
    files_manifest = sorted(selected_files, key=lambda row: row["path"])
    bars_manifest = [
        [
            sym,
            [[row[0].isoformat(), row[1], row[2], row[3]] for row in rows],
        ]
        for sym, rows in sorted(bars_out.items())
    ]
    files_sha = _canonical_digest(files_manifest)
    bars_sha = _canonical_digest(bars_manifest)
    revision_id = _canonical_digest(
        {"files_sha256": files_sha, "bars_sha256": bars_sha}
    )
    adjusted_identity = {
        "status": "PRESENT" if files_manifest else "NO_FILES",
        "file_count": len(files_manifest),
        "bar_count": sum(len(rows) for rows in bars_out.values()),
        "files_sha256": files_sha,
        "bars_sha256": bars_sha,
        "revision_id": revision_id,
        "files": files_manifest,
    }
    return bars_out, adjusted_identity


def _load_daily_scan_inputs(
    daily_scan_dir: Path,
    adjusted_daily_root: Path,
    decision_session: date,
    *,
    canonical_ranked_watchlist: Path | None = None,
) -> tuple[
    list[str],
    dict[str, str],
    dict[str, list[tuple[date, float, float, float]]],
    float | None,
    dict[str, Any],
]:
    iso = decision_session.isoformat()
    if canonical_ranked_watchlist is not None:
        base_ranking, industries, ranked_identity, target_isins = (
            _load_canonical_ranked_pool_input(
                canonical_ranked_watchlist, decision_session
            )
        )
    else:
        rf_path = daily_scan_dir / f"rank-first-evening-{iso}.json"
        if not rf_path.exists():
            raise FileNotFoundError(f"missing ranked pool: {rf_path}")
        base_ranking, industries, ranked_identity, target_isins = (
            _load_ranked_pool_input(rf_path, decision_session)
        )
    target_syms = set(base_ranking[:20])
    br_path = daily_scan_dir / f"breadth-{iso}.json"
    breadth_pct, breadth_identity = _load_breadth_input(br_path, decision_session)
    bars_out, adjusted_identity = _load_adjusted_daily_bars(
        adjusted_daily_root, target_syms, decision_session, target_isins
    )
    input_identity = {
        "schema": SCHEMA_INPUT_IDENTITY,
        "decision_session": iso,
        "ranked_pool": ranked_identity,
        "breadth": breadth_identity,
        "adjusted_daily": adjusted_identity,
    }
    return base_ranking, industries, bars_out, breadth_pct, input_identity


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only forward-paper shadow tracker"
    )
    parser.add_argument("--ledger", type=Path, help="Append-only JSONL ledger path")
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="Record one retained daily session read-only")
    rec.add_argument("--session", required=True, help="ISO decision session YYYY-MM-DD")
    rec.add_argument("--daily-scan-dir", type=Path, required=True)
    rec.add_argument("--adjusted-daily-root", type=Path, required=True)
    rec.add_argument(
        "--ranked-watchlist",
        type=Path,
        default=None,
        help="canonical sealed ranked watchlist JSON (required for scheduled runs)",
    )
    rec.add_argument(
        "--retention-cap-policy",
        choices=tuple(RETENTION_CAP_POLICY_VERSIONS),
        default=DEFAULT_RETENTION_CAP_POLICY,
    )

    sub.add_parser("summary", help="Print JSON summary of recorded ledger sessions")
    sub.add_parser(
        "metadata",
        help="Print owner-approved research-default profile metadata and parity notes",
    )

    args = parser.parse_args(argv)
    if args.command == "metadata":
        print(
            json.dumps(
                {
                    **research_default_metadata(),
                    **retention_cap_policy_metadata(),
                },
                indent=2,
            )
        )
        return 0
    if args.ledger is None:
        parser.error("--ledger is required for record and summary")
    if args.command == "summary":
        print(json.dumps(summarize_ledger(read_ledger(args.ledger)), indent=2))
        return 0

    session_date = date.fromisoformat(args.session)
    base_ranking, industries, bars_by_sym, breadth_pct, input_identity = (
        _load_daily_scan_inputs(
            args.daily_scan_dir,
            args.adjusted_daily_root,
            session_date,
            canonical_ranked_watchlist=args.ranked_watchlist,
        )
    )
    with _ledger_exclusive_lock(args.ledger):
        existing = read_ledger(args.ledger)
        existing_sessions = {str(row.get("decision_session", "")) for row in existing}
        if existing and args.session not in existing_sessions:
            latest = max(existing_sessions)
            if args.session < latest:
                raise ValueError(
                    f"out-of-order forward-paper backfill rejected: "
                    f"{args.session} < latest recorded {latest}"
                )
        prior_entries = sorted(
            (
                row
                for row in existing
                if str(row.get("decision_session", "")) < args.session
            ),
            key=lambda row: str(row.get("decision_session", "")),
        )
        prior_state = prior_entries[-1]["profiles"] if prior_entries else None
        session_index = len(prior_entries)
        entry = evaluate_session(
            decision_session=session_date,
            session_index=session_index,
            base_ranking=base_ranking,
            industries=industries,
            bars_by_symbol=bars_by_sym,
            breadth_pct=breadth_pct,
            prior_state_by_profile=prior_state,
            retention_cap_policy=args.retention_cap_policy,
            input_identity=input_identity,
        )
        written = _append_ledger_entry_locked(args.ledger, entry)
    print(
        json.dumps(
            {
                "schema": "research-default-profile@v1",
                "status": "RECORDED" if written else "DUPLICATE_SKIPPED",
                "decision_session": entry["decision_session"],
                "entry_sha256": entry["entry_sha256"],
                "input_identity_sha256": entry.get("input_identity_sha256"),
                "top20_scored": entry["top20_scored"],
                "breadth_pct": entry["breadth_pct"],
                "primary_profile": PRIMARY_PROFILE,
                "primary_profile_alias": PRIMARY_PROFILE_ALIAS,
                "default_research_profile": DEFAULT_RESEARCH_PROFILE,
                "default_research_profile_alias": PRIMARY_PROFILE_ALIAS,
                "comparison_profile": COMPARISON_PROFILE,
                "profile_order": list(PROFILE_ORDER),
                "breadth_policy": "DISPLAY_ONLY_NO_EXPOSURE_CAP",
                "breadth_parity": dict(BREADTH_PARITY_METADATA),
                "profiles": {
                    PRIMARY_PROFILE: entry["profiles"][PRIMARY_PROFILE],
                    COMPARISON_PROFILE: entry["profiles"][COMPARISON_PROFILE],
                },
                **RESEARCH_DEFAULT_METADATA,
                "research_default": research_default_metadata(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
