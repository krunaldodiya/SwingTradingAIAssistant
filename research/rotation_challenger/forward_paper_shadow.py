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
import hashlib
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

import pyarrow.parquet as pq

SCHEMA_ENTRY = "forward-paper-shadow-entry@v1"
SCHEMA_SUMMARY = "forward-paper-shadow-summary@v1"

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


def apply_retain_top20(
    selected: Sequence[str],
    held_symbols: Sequence[str],
    ranking: Sequence[str],
) -> list[str]:
    """Match frozen ``_apply_retention`` in ``phase3_exit_retention.py``.

    Replaces the single lowest-ranked new target with the highest-ranked held
    incumbent currently ranked in positions 11–20 (even when the new target
    ranks higher than the incumbent).
    """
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
) -> dict[str, Any]:
    """Evaluate all 4 tracked profiles causally for one decision close."""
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
                selected = apply_retain_top20(selected, prev_symbols, ordered)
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
    entry["entry_sha256"] = _canonical_sha256(entry)
    return entry


def verify_entry_digest(entry: Mapping[str, Any]) -> str:
    """Recompute and verify ``entry_sha256`` against canonical payload bytes."""
    if not isinstance(entry, Mapping):
        raise ValueError("forward-paper entry must be a mapping")
    recorded = entry.get("entry_sha256")
    if not isinstance(recorded, str) or len(recorded) != 64:
        raise ValueError("forward-paper entry missing valid entry_sha256")
    payload = {k: v for k, v in entry.items() if k != "entry_sha256"}
    expected = _canonical_sha256(payload)
    if recorded != expected:
        raise ValueError(
            f"corrupt forward-paper entry digest for "
            f"{entry.get('decision_session')}: {recorded} != {expected}"
        )
    return expected


def read_ledger(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        row = json.loads(text)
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
        if key != "entry_sha256" and key not in _PROMOTION_METADATA_KEYS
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


def append_ledger_entry(path: Path, entry: Mapping[str, Any]) -> bool:
    """Append ``entry`` idempotently; returns True if written, False if duplicate.

    Verifies both stored and incoming canonical SHA-256 digests, preserves
    idempotent replay for unchanged pre-promotion v1 entries whose core payload
    matches, rejects conflicting re-records of an existing session, and rejects
    out-of-order backfills strictly earlier than the ledger's latest session.
    """
    digest = verify_entry_digest(entry)
    existing = read_ledger(path)
    session = str(entry["decision_session"])
    for row in existing:
        if row.get("decision_session") == session:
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
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return True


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


def _load_daily_scan_inputs(
    daily_scan_dir: Path,
    adjusted_daily_root: Path,
    decision_session: date,
) -> tuple[
    list[str],
    dict[str, str],
    dict[str, list[tuple[date, float, float, float]]],
    float | None,
]:
    iso = decision_session.isoformat()
    rf_path = daily_scan_dir / f"rank-first-evening-{iso}.json"
    if not rf_path.exists():
        raise FileNotFoundError(f"missing ranked pool: {rf_path}")
    rf = json.loads(rf_path.read_text(encoding="utf-8"))
    pool = list(rf.get("ranked_pool") or [])
    base_ranking = [str(r["symbol"]) for r in pool]
    industries = {str(r["symbol"]): str(r.get("industry") or "UNKNOWN") for r in pool}
    target_syms = set(base_ranking[:20])

    breadth_pct: float | None = None
    br_path = daily_scan_dir / f"breadth-{iso}.json"
    if br_path.exists():
        br = json.loads(br_path.read_text(encoding="utf-8"))
        latest = br.get("breadth_v2_latest") or {}
        raw_val = latest.get("pct_positive_60d")
        if raw_val is None:
            raw_val = latest.get("pct_positive_20d")
        if isinstance(raw_val, str) and raw_val.endswith("%"):
            breadth_pct = float(raw_val[:-1])
        elif isinstance(raw_val, (int, float)):
            breadth_pct = float(raw_val)

    bars_by_sym: dict[str, dict[date, tuple[float, float, float]]] = {}
    for p in sorted(adjusted_daily_root.rglob("data.parquet")):
        tbl = pq.read_table(p, columns=["symbol", "session", "high", "low", "close"])
        if tbl.num_rows == 0:
            continue
        for sym, sess, hi, lo, cl in zip(
            tbl.column("symbol").to_pylist(),
            tbl.column("session").to_pylist(),
            tbl.column("high").to_pylist(),
            tbl.column("low").to_pylist(),
            tbl.column("close").to_pylist(),
            strict=True,
        ):
            if (
                sym in target_syms
                and sess <= decision_session
                and cl is not None
                and float(cl) > 0
            ):
                bars_by_sym.setdefault(sym, {})[sess] = (
                    float(hi),
                    float(lo),
                    float(cl),
                )

    bars_out = {
        sym: [(s, *dmap[s]) for s in sorted(dmap)] for sym, dmap in bars_by_sym.items()
    }
    return base_ranking, industries, bars_out, breadth_pct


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

    sub.add_parser("summary", help="Print JSON summary of recorded ledger sessions")
    sub.add_parser(
        "metadata",
        help="Print owner-approved research-default profile metadata and parity notes",
    )

    args = parser.parse_args(argv)
    if args.command == "metadata":
        print(json.dumps(research_default_metadata(), indent=2))
        return 0
    if args.ledger is None:
        parser.error("--ledger is required for record and summary")
    if args.command == "summary":
        print(json.dumps(summarize_ledger(read_ledger(args.ledger)), indent=2))
        return 0

    session_date = date.fromisoformat(args.session)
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
    base_ranking, industries, bars_by_sym, breadth_pct = _load_daily_scan_inputs(
        args.daily_scan_dir, args.adjusted_daily_root, session_date
    )
    entry = evaluate_session(
        decision_session=session_date,
        session_index=session_index,
        base_ranking=base_ranking,
        industries=industries,
        bars_by_symbol=bars_by_sym,
        breadth_pct=breadth_pct,
        prior_state_by_profile=prior_state,
    )
    written = append_ledger_entry(args.ledger, entry)
    print(
        json.dumps(
            {
                "status": "RECORDED" if written else "DUPLICATE_SKIPPED",
                "decision_session": entry["decision_session"],
                "entry_sha256": entry["entry_sha256"],
                "top20_scored": entry["top20_scored"],
                "breadth_pct": entry["breadth_pct"],
                "primary_profile": PRIMARY_PROFILE,
                "primary_profile_alias": PRIMARY_PROFILE_ALIAS,
                "comparison_profile": COMPARISON_PROFILE,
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
