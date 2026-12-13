"""Additive PROVISIONAL_RESEARCH tier over an existing swing analysis.

This module never changes the strict `swing-analysis-policy@v1` outcome. It
reads only facts already present in a `swing-analysis@v2` member and adds a
separate research-watch classification for the owner.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import cast

SCHEMA = "swing-analysis-research-tier@v1"
SCHEMA_V2 = "swing-analysis-research-tier@v2"
REPORT_SCHEMA = "swing-analysis-research-tier-report@v1"
MODE = "PROVISIONAL_RESEARCH"

TIER_RESEARCH_QUALIFIED = "RESEARCH_QUALIFIED"
TIER_RESEARCH_WATCH = "RESEARCH_WATCH"
TIER_NOT_QUALIFIED = "NOT_QUALIFIED"
TIER_INSUFFICIENT = "INSUFFICIENT"

_RISK_MAX_RANGE = Decimal("3.50")
_EFFECTIVE_RISK_MAX_RANGE = Decimal("3.00")
_VOLUME_STRONG = Decimal("1.50")
_VOLUME_MODERATE = Decimal("1.00")
_VOLUME_BALANCED_LOW = Decimal("0.80")
_VOLUME_CLIMAX_HIGH = Decimal("3.50")
_VOLUME_MAX_RATIO = Decimal("100")
_CANDLE_STRONG = Decimal("60")
_CANDLE_MODERATE = Decimal("40")
_CLV_STRONG = Decimal("0.60")
_CLV_MODERATE = Decimal("0.45")
_HEADROOM_STRONG = Decimal("1.50")
_HEADROOM_MODERATE = Decimal("1.00")
_UNFAVORABLE_REGIMES_V2 = frozenset(
    {"EXTENDED_FROTHY", "DETERIORATING", "BEAR_WASHOUT"}
)
_MAX_ABS_DECIMAL = Decimal("1e18")
_MIN_ABS_DECIMAL = Decimal("1e-18")

_CRITICAL_POLICY_GATES = (
    ("RANGE20_AVAILABLE", "range20 present"),
    ("EXTENSION_WITHIN_2_RANGE", "<=2.00 range20"),
    ("RISK_POSITIVE", "close above structural stop"),
)
_LEGACY_POLICY_GATE_ALIASES = {
    "RANGE20_AVAILABLE": "ATR_AVAILABLE",
    "EXTENSION_WITHIN_2_RANGE": "EXTENSION_WITHIN_2_ATR",
}
_STRUCTURAL_POLICY_GATES = (
    ("RETEST_CONFIRMED", "state != BELOW_LEVEL"),
    ("DEMAND_ZONE_VALID", "zone available and close >= zone low"),
)

# Canonical strict policy gate order, used only to display the already-computed
# `swing-analysis-policy@v1` facts. It never re-evaluates or changes the policy.
POLICY_GATE_IDS = (
    "RANGE20_AVAILABLE",
    "VOLUME_EXPANSION",
    "CANDLE_BODY_QUALITY",
    "RETEST_CONFIRMED",
    "WEEKLY_TREND_UP",
    "DEMAND_ZONE_VALID",
    "EXTENSION_WITHIN_2_RANGE",
    "RISK_POSITIVE",
)

_GATE_STATUS_DISPLAY = {
    "PASS": "PASS",
    "FAIL": "FAIL",
    "PENDING": "PEND",
    "UNAVAILABLE": "UNAV",
}

Json = dict[str, object]


def _mapping(value: object) -> Json:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, object], value).items()}


def _sequence(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    magnitude = number.copy_abs()
    if not magnitude.is_zero() and (
        magnitude > _MAX_ABS_DECIMAL or magnitude < _MIN_ABS_DECIMAL
    ):
        return None
    return number


def _first_decimal(mapping: Mapping[str, object], *keys: str) -> Decimal | None:
    """Return the first finite non-None Decimal found across candidate keys."""
    for key in keys:
        value = _decimal(mapping.get(key))
        if value is not None:
            return value
    return None


def _lookup_gate(gates: Mapping[str, Json], gate_id: str) -> Json | None:
    gate = gates.get(gate_id)
    if gate is not None:
        return gate
    legacy_id = _LEGACY_POLICY_GATE_ALIASES.get(gate_id)
    return gates.get(legacy_id) if legacy_id is not None else None


def _weekly_above_mid(weekly: Mapping[str, object]) -> bool:
    raw = weekly.get("above_prior_four_week_mid")
    if isinstance(raw, bool):
        return raw
    return weekly.get("above_twenty_week_average") is True


def _gate_map(member: Mapping[str, object]) -> dict[str, Json]:
    policy = _mapping(member.get("policy"))
    return {
        str(gate.get("id")): gate
        for gate in (_mapping(item) for item in _sequence(policy.get("gates")))
        if _text(gate.get("id")) is not None
    }


def _policy_gate_rows(member: Mapping[str, object]) -> list[Json]:
    """Project the existing strict policy gates without re-evaluating them."""
    gates = _gate_map(member)
    rows: list[Json] = []
    for gate_id in POLICY_GATE_IDS:
        gate = _lookup_gate(gates, gate_id)
        rows.append(
            {
                "id": gate_id,
                "status": _text(gate.get("status")) if gate else "UNAVAILABLE",
                "observed": gate.get("observed") if gate else None,
                "requirement": _text(gate.get("requirement")) if gate else None,
            }
        )
    return rows


def _hard_gate(
    gate_id: str,
    status: str,
    observed: object,
    requirement: str,
    kind: str,
) -> Json:
    return {
        "id": gate_id,
        "kind": kind,
        "status": status,
        "observed": observed,
        "requirement": requirement,
    }


def _hard_gates(member: Mapping[str, object]) -> list[Json]:
    gates = _gate_map(member)
    levels = _mapping(member.get("levels"))
    result: list[Json] = []
    for kind, definitions in (
        ("CRITICAL", _CRITICAL_POLICY_GATES),
        ("STRUCTURAL", _STRUCTURAL_POLICY_GATES),
    ):
        for gate_id, requirement in definitions:
            gate = _lookup_gate(gates, gate_id)
            status = _text(gate.get("status")) if gate else "UNAVAILABLE"
            observed = gate.get("observed") if gate else None
            result.append(
                _hard_gate(
                    gate_id,
                    status
                    if status in {"PASS", "FAIL", "PENDING", "UNAVAILABLE"}
                    else "UNAVAILABLE",
                    observed,
                    requirement,
                    kind,
                )
            )
    risk_range = _first_decimal(levels, "risk_range_units", "risk_atr")
    if risk_range is None:
        risk_status = "UNAVAILABLE"
        risk_observed: object = None
    elif risk_range <= _RISK_MAX_RANGE:
        risk_status = "PASS"
        risk_observed = str(risk_range.quantize(Decimal("0.01")))
    else:
        risk_status = "FAIL"
        risk_observed = str(risk_range.quantize(Decimal("0.01")))
    result.append(
        _hard_gate(
            "RISK_WITHIN_3_5_RANGE",
            risk_status,
            risk_observed,
            "<=3.50 range20",
            "CRITICAL",
        )
    )
    return result


def _soft_gate(
    gate_id: str, strength: str, observed: object, requirement: str, flags: list[str]
) -> Json:
    flags.append(f"{gate_id}_{strength}")
    return {
        "id": gate_id,
        "strength": strength,
        "observed": observed,
        "requirement": requirement,
    }


def _volume_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    volume = _mapping(member.get("volume"))
    event_volume = _decimal(volume.get("event_volume"))
    prior_median = _decimal(volume.get("prior_median"))
    if (
        event_volume is None
        or prior_median is None
        or event_volume <= 0
        or prior_median <= 0
    ):
        return _soft_gate(
            "VOLUME_EXPANSION",
            "UNAVAILABLE",
            None,
            ">=1.50 prior-median ratio strong, >=1.00 moderate",
            flags,
        )
    ratio = event_volume / prior_median
    if ratio <= 0 or ratio > _VOLUME_MAX_RATIO:
        return _soft_gate(
            "VOLUME_EXPANSION",
            "UNAVAILABLE",
            str(ratio),
            ">=1.50 prior-median ratio strong, >=1.00 moderate",
            flags,
        )
    ratio = ratio.quantize(Decimal("0.01"))
    if ratio >= _VOLUME_STRONG:
        strength = "STRONG"
    elif ratio >= _VOLUME_MODERATE:
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "VOLUME_EXPANSION",
        strength,
        str(ratio),
        ">=1.50 prior-median ratio strong, >=1.00 moderate",
        flags,
    )


def _weekly_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    weekly = _mapping(member.get("weekly"))
    trend = _text(weekly.get("trend"))
    above = _weekly_above_mid(weekly)
    if trend is None:
        strength = "UNAVAILABLE"
    elif trend == "UPTREND":
        strength = "STRONG"
    elif trend == "RANGE_OR_TRANSITION" and above:
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "WEEKLY_TREND_UP",
        strength,
        trend,
        "UPTREND strong; RANGE above prior 4-week midpoint moderate",
        flags,
    )


def _candle_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    gate = _gate_map(member).get("CANDLE_BODY_QUALITY")
    observed = _mapping(gate.get("observed")) if gate else {}
    direction = _text(observed.get("direction"))
    body = _decimal(observed.get("body_percent"))
    if (
        direction not in {"BULLISH", "BEARISH"}
        or body is None
        or body < 0
        or body > 100
    ):
        return _soft_gate(
            "CANDLE_BODY_QUALITY",
            "UNAVAILABLE",
            None,
            "bullish >=60% strong, 40-60% moderate",
            flags,
        )
    if direction == "BULLISH" and body >= _CANDLE_STRONG:
        strength = "STRONG"
    elif direction == "BULLISH" and body >= _CANDLE_MODERATE:
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "CANDLE_BODY_QUALITY",
        strength,
        {"direction": direction, "body_percent": str(body)},
        "bullish >=60% strong, 40-60% moderate",
        flags,
    )


def evaluate_research_tier(member: Mapping[str, object]) -> Json:
    """Return the additive research-tier object for one analysis member."""
    flags: list[str] = []
    hard = _hard_gates(member)
    soft = [
        _volume_soft(member, flags),
        _weekly_soft(member, flags),
        _candle_soft(member, flags),
    ]
    critical = [gate for gate in hard if gate["kind"] == "CRITICAL"]
    structural = [gate for gate in hard if gate["kind"] == "STRUCTURAL"]
    critical_failed = [str(gate["id"]) for gate in critical if gate["status"] == "FAIL"]
    critical_unavailable = [
        str(gate["id"])
        for gate in critical
        if gate["status"] in {"PENDING", "UNAVAILABLE"}
    ]
    structural_failed = [
        str(gate["id"]) for gate in structural if gate["status"] == "FAIL"
    ]
    structural_soft = [
        (str(gate["id"]), str(gate["status"]))
        for gate in structural
        if gate["status"] in {"PENDING", "UNAVAILABLE"}
    ]
    weak_soft = [
        str(gate["id"]) for gate in soft if gate["strength"] in {"WEAK", "UNAVAILABLE"}
    ]
    flags.extend(f"{gate_id}_FAIL" for gate_id in critical_failed)
    flags.extend(f"{gate_id}_UNAVAILABLE" for gate_id in critical_unavailable)
    flags.extend(f"{gate_id}_FAIL" for gate_id in structural_failed)
    flags.extend(f"{gate_id}_{status}" for gate_id, status in structural_soft)
    all_strong = all(gate["strength"] == "STRONG" for gate in soft)
    if critical_unavailable:
        tier = TIER_INSUFFICIENT
    elif critical_failed or structural_failed:
        tier = TIER_NOT_QUALIFIED
    elif all_strong:
        tier = TIER_RESEARCH_QUALIFIED
    elif len(weak_soft) <= 1:
        tier = TIER_RESEARCH_WATCH
    else:
        tier = TIER_NOT_QUALIFIED
    return {
        "schema": SCHEMA,
        "mode": MODE,
        "tier": tier,
        "hard_gates": hard,
        "soft_gates": soft,
        "weak_soft_gates": weak_soft,
        "flags": flags,
    }


def analysis_identity_sha256(document: Mapping[str, object]) -> str:
    payload = {
        str(key): value
        for key, value in document.items()
        if key != "report_identity_sha256"
    }
    return hashlib.sha256(
        json.dumps(
            payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def verify_analysis_identity(document: Mapping[str, object]) -> bool:
    claimed = _text(document.get("report_identity_sha256"))
    return claimed is not None and claimed == analysis_identity_sha256(document)


def summarize_research_tiers(members: Sequence[Mapping[str, object]]) -> Json:
    counts = {
        TIER_RESEARCH_QUALIFIED: 0,
        TIER_RESEARCH_WATCH: 0,
        TIER_NOT_QUALIFIED: 0,
        TIER_INSUFFICIENT: 0,
    }
    for member in members:
        tier = _text(evaluate_research_tier(member).get("tier"))
        counts[tier if tier in counts else TIER_INSUFFICIENT] += 1
    return {
        "schema": SCHEMA,
        "mode": MODE,
        "tier_counts": counts,
    }


def _hard_gates_v2(member: Mapping[str, object]) -> list[Json]:
    gates = _gate_map(member)
    levels = _mapping(member.get("levels"))
    result: list[Json] = []
    for kind, definitions in (
        ("CRITICAL", _CRITICAL_POLICY_GATES),
        ("STRUCTURAL", _STRUCTURAL_POLICY_GATES),
    ):
        for gate_id, requirement in definitions:
            gate = _lookup_gate(gates, gate_id)
            status = _text(gate.get("status")) if gate else "UNAVAILABLE"
            observed = gate.get("observed") if gate else None
            result.append(
                _hard_gate(
                    gate_id,
                    status
                    if status in {"PASS", "FAIL", "PENDING", "UNAVAILABLE"}
                    else "UNAVAILABLE",
                    observed,
                    requirement,
                    kind,
                )
            )
    eff_risk = _first_decimal(
        levels,
        "effective_risk_range",
        "risk_range_units",
        "effective_risk_atr",
        "risk_atr",
    )
    if eff_risk is None:
        r_status = "UNAVAILABLE"
        r_obs: object = None
    elif eff_risk <= _EFFECTIVE_RISK_MAX_RANGE:
        r_status = "PASS"
        r_obs = str(eff_risk.quantize(Decimal("0.01")))
    else:
        r_status = "FAIL"
        r_obs = str(eff_risk.quantize(Decimal("0.01")))
    result.append(
        _hard_gate(
            "EFFECTIVE_RISK_WITHIN_3_0_RANGE",
            r_status,
            r_obs,
            "<=3.00 range20 (range-bounded)",
            "CRITICAL",
        )
    )
    return result


def _weekly_alignment_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    weekly = _mapping(member.get("weekly"))
    alignment = _text(weekly.get("alignment"))
    trend = _text(weekly.get("trend"))
    above = _weekly_above_mid(weekly)
    if alignment is None and trend is None:
        strength = "UNAVAILABLE"
    elif alignment == "ALIGNED_UP" or trend == "UPTREND":
        strength = "STRONG"
    elif above:
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "WEEKLY_ALIGNMENT",
        strength,
        alignment or trend,
        "ALIGNED_UP (weekly HH/HL uptrend) strong; above 4-week midpoint moderate",
        flags,
    )


def _candle_quality_soft_v2(member: Mapping[str, object], flags: list[str]) -> Json:
    event_candle = _mapping(member.get("event_candle"))
    clv = _decimal(event_candle.get("close_location_value"))
    direction = _text(event_candle.get("direction"))
    body = _decimal(event_candle.get("body_percent"))
    if direction is None:
        gate = _gate_map(member).get("CANDLE_BODY_QUALITY")
        observed = _mapping(gate.get("observed")) if gate else {}
        direction = _text(observed.get("direction"))
        body = _decimal(observed.get("body_percent"))
    if direction not in {"BULLISH", "BEARISH"} or (clv is None and body is None):
        return _soft_gate(
            "CANDLE_QUALITY",
            "UNAVAILABLE",
            None,
            "bullish CLV >=0.60 or body >=60% strong",
            flags,
        )
    if direction == "BULLISH" and (
        (clv is not None and clv >= _CLV_STRONG)
        or (body is not None and body >= _CANDLE_STRONG)
    ):
        strength = "STRONG"
    elif direction == "BULLISH" and (
        (clv is not None and clv >= _CLV_MODERATE)
        or (body is not None and body >= _CANDLE_MODERATE)
    ):
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "CANDLE_QUALITY",
        strength,
        {
            "direction": direction,
            "clv": str(clv) if clv is not None else None,
            "body_percent": str(body) if body is not None else None,
        },
        "bullish CLV >=0.60 or body >=60% strong",
        flags,
    )


def _volume_balance_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    volume = _mapping(member.get("volume"))
    event_volume = _decimal(volume.get("event_volume"))
    prior_median = _decimal(volume.get("prior_median"))
    if (
        event_volume is None
        or prior_median is None
        or event_volume <= 0
        or prior_median <= 0
    ):
        return _soft_gate(
            "VOLUME_BALANCE",
            "UNAVAILABLE",
            None,
            "1.00-3.50x prior-median strong; 0.80-1.00x or >3.50x moderate",
            flags,
        )
    ratio = event_volume / prior_median
    if ratio <= 0 or ratio > _VOLUME_MAX_RATIO:
        return _soft_gate(
            "VOLUME_BALANCE",
            "UNAVAILABLE",
            str(ratio),
            "1.00-3.50x prior-median strong; 0.80-1.00x or >3.50x moderate",
            flags,
        )
    ratio = ratio.quantize(Decimal("0.01"))
    if _VOLUME_MODERATE <= ratio <= _VOLUME_CLIMAX_HIGH:
        strength = "STRONG"
    elif ratio > _VOLUME_CLIMAX_HIGH:
        strength = "MODERATE"
        flags.append("VOLUME_CLIMAX_HIGH")
    elif ratio >= _VOLUME_BALANCED_LOW:
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "VOLUME_BALANCE",
        strength,
        str(ratio),
        "1.00-3.50x prior-median strong; 0.80-1.00x or >3.50x moderate",
        flags,
    )


def _leadership_rs_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    rs = _mapping(member.get("relative_strength"))
    ex20 = _decimal(rs.get("excess_return_20d"))
    ex60 = _decimal(rs.get("excess_return_60d"))
    if ex20 is None and ex60 is None:
        return _soft_gate(
            "LEADERSHIP_RS",
            "UNAVAILABLE",
            None,
            "excess_20d > 0 and excess_60d > 0 strong",
            flags,
        )
    pos20 = ex20 is not None and ex20 > 0
    pos60 = ex60 is not None and ex60 > 0
    if pos20 and (pos60 or ex60 is None):
        strength = "STRONG"
    elif pos20 or pos60:
        strength = "MODERATE"
    else:
        strength = "WEAK"
    return _soft_gate(
        "LEADERSHIP_RS",
        strength,
        {
            "excess_return_20d": str(ex20) if ex20 is not None else None,
            "excess_return_60d": str(ex60) if ex60 is not None else None,
        },
        "excess_20d > 0 and excess_60d > 0 strong",
        flags,
    )


def _resistance_headroom_soft(member: Mapping[str, object], flags: list[str]) -> Json:
    levels = _mapping(member.get("levels"))
    rtr = _decimal(levels.get("reward_to_resistance"))
    if "nearest_resistance" in levels and levels.get("nearest_resistance") is None:
        return _soft_gate(
            "RESISTANCE_HEADROOM",
            "STRONG",
            "NO_OVERHEAD_RESISTANCE",
            "reward_to_resistance >=1.50x strong, >=1.00x moderate",
            flags,
        )
    if rtr is None:
        return _soft_gate(
            "RESISTANCE_HEADROOM",
            "UNAVAILABLE",
            None,
            "reward_to_resistance >=1.50x strong, >=1.00x moderate",
            flags,
        )
    rtr_q = rtr.quantize(Decimal("0.01"))
    if rtr_q >= _HEADROOM_STRONG:
        strength = "STRONG"
    elif rtr_q >= _HEADROOM_MODERATE:
        strength = "MODERATE"
    else:
        strength = "WEAK"
        flags.append("OVERHEAD_WALL_NEAR")
    return _soft_gate(
        "RESISTANCE_HEADROOM",
        strength,
        str(rtr_q),
        "reward_to_resistance >=1.50x strong, >=1.00x moderate",
        flags,
    )


def evaluate_research_tier_v2(member: Mapping[str, object]) -> Json:
    """Return the calibrated additive research-tier v2 object for one member."""
    flags: list[str] = []
    hard = _hard_gates_v2(member)
    soft = [
        _weekly_alignment_soft(member, flags),
        _candle_quality_soft_v2(member, flags),
        _volume_balance_soft(member, flags),
        _leadership_rs_soft(member, flags),
        _resistance_headroom_soft(member, flags),
    ]
    critical = [g for g in hard if g["kind"] == "CRITICAL"]
    structural = [g for g in hard if g["kind"] == "STRUCTURAL"]
    crit_failed = [str(g["id"]) for g in critical if g["status"] == "FAIL"]
    crit_unav = [
        str(g["id"]) for g in critical if g["status"] in {"PENDING", "UNAVAILABLE"}
    ]
    struct_failed = [str(g["id"]) for g in structural if g["status"] == "FAIL"]
    flags.extend(
        f"{g['id']}_{g['status']}"
        for g in structural
        if g["status"] in {"PENDING", "UNAVAILABLE"}
    )
    flags.extend(f"{gid}_FAIL" for gid in crit_failed)
    flags.extend(f"{gid}_UNAVAILABLE" for gid in crit_unav)
    flags.extend(f"{gid}_FAIL" for gid in struct_failed)

    weak_soft = [str(g["id"]) for g in soft if g["strength"] in {"WEAK", "UNAVAILABLE"}]
    breadth = _mapping(member.get("breadth_context"))
    regime_v2 = _text(breadth.get("regime_v2"))
    if regime_v2 is not None:
        flags.append(f"BREADTH_{regime_v2}")

    rs_strength = next(
        (str(g["strength"]) for g in soft if g["id"] == "LEADERSHIP_RS"),
        "UNAVAILABLE",
    )
    all_strong = all(g["strength"] == "STRONG" for g in soft)
    unfavorable_breadth = regime_v2 in _UNFAVORABLE_REGIMES_V2

    if crit_unav:
        tier = TIER_INSUFFICIENT
    elif crit_failed or struct_failed:
        tier = TIER_NOT_QUALIFIED
    elif all_strong and not unfavorable_breadth:
        tier = TIER_RESEARCH_QUALIFIED
    elif len(weak_soft) <= 1 or (len(weak_soft) == 0 and unfavorable_breadth):
        if unfavorable_breadth and rs_strength == "WEAK":
            tier = TIER_NOT_QUALIFIED
        else:
            tier = TIER_RESEARCH_WATCH
    else:
        tier = TIER_NOT_QUALIFIED

    return {
        "schema": SCHEMA_V2,
        "mode": MODE,
        "tier": tier,
        "breadth_regime_v2": regime_v2,
        "hard_gates": hard,
        "soft_gates": soft,
        "weak_soft_gates": weak_soft,
        "flags": flags,
    }


def summarize_research_tiers_v2(members: Sequence[Mapping[str, object]]) -> Json:
    counts = {
        TIER_RESEARCH_QUALIFIED: 0,
        TIER_RESEARCH_WATCH: 0,
        TIER_NOT_QUALIFIED: 0,
        TIER_INSUFFICIENT: 0,
    }
    for member in members:
        tier = _text(evaluate_research_tier_v2(member).get("tier"))
        counts[tier if tier in counts else TIER_INSUFFICIENT] += 1
    return {
        "schema": SCHEMA_V2,
        "mode": MODE,
        "tier_counts": counts,
    }


def build_research_tier_report(
    analysis: Mapping[str, object],
    *,
    source_document_sha256: str | None = None,
    tier_version: str = "v1",
) -> Json:
    if tier_version not in {"v1", "v2"}:
        raise ValueError("tier_version must be v1 or v2")
    evaluator = (
        evaluate_research_tier_v2 if tier_version == "v2" else evaluate_research_tier
    )
    members: list[Json] = []
    for member in (_mapping(item) for item in _sequence(analysis.get("members"))):
        tier = evaluator(member)
        members.append(
            {
                "symbol": _text(member.get("symbol")),
                "tier": tier["tier"],
                "tier_schema": tier["schema"],
                "policy_outcome": _text(_mapping(member.get("policy")).get("outcome")),
                "policy_gates": _policy_gate_rows(member),
                "hard_gates": tier["hard_gates"],
                "soft_gates": tier["soft_gates"],
                "weak_soft_gates": tier["weak_soft_gates"],
                "flags": tier["flags"],
            }
        )
    counts = Counter(str(member.get("tier")) for member in members)
    return {
        "schema": REPORT_SCHEMA,
        "mode": MODE,
        "source_schema": _text(analysis.get("schema")),
        "source_document_sha256": source_document_sha256,
        "source_report_identity_sha256": _text(analysis.get("report_identity_sha256")),
        "source_identity_verified": verify_analysis_identity(analysis),
        "tier_counts": {
            TIER_RESEARCH_QUALIFIED: counts.get(TIER_RESEARCH_QUALIFIED, 0),
            TIER_RESEARCH_WATCH: counts.get(TIER_RESEARCH_WATCH, 0),
            TIER_NOT_QUALIFIED: counts.get(TIER_NOT_QUALIFIED, 0),
            TIER_INSUFFICIENT: counts.get(TIER_INSUFFICIENT, 0),
        },
        "members": members,
    }


def render_research_tier_table(report: Mapping[str, object]) -> str:
    lines = [
        "PROVISIONAL_RESEARCH - not strict QUALIFIED, trade eligibility or advice.",
        "",
        "Symbol        Tier                Volume      Weekly       Candle       Flags",
        "------------  ------------------  ----------  -----------  -----------  ------------------------------",
    ]
    members = [_mapping(item) for item in _sequence(report.get("members"))]
    for member in members:
        soft = {
            str(gate.get("id")): gate
            for gate in (_mapping(item) for item in _sequence(member.get("soft_gates")))
        }
        flags = ", ".join(str(flag) for flag in _sequence(member.get("flags")))
        vol_s = _mapping(
            soft.get("VOLUME_EXPANSION") or soft.get("VOLUME_BALANCE")
        ).get("strength")
        wk_s = _mapping(
            soft.get("WEEKLY_TREND_UP") or soft.get("WEEKLY_ALIGNMENT")
        ).get("strength")
        cnd_s = _mapping(
            soft.get("CANDLE_BODY_QUALITY") or soft.get("CANDLE_QUALITY")
        ).get("strength")
        lines.append(
            f"{str(member.get('symbol')):12}  {str(member.get('tier')):18}  "
            f"{str(vol_s or '-'):10}  "
            f"{str(wk_s or '-'):11}  "
            f"{str(cnd_s or '-'):11}  "
            f"{flags}"
        )
    lines.extend(
        [
            "",
            "Strict policy gates (swing-analysis-policy@v1 facts; displayed, not re-evaluated):",
            "Symbol        Outcome         RNG   VOL   CANDLE RETEST WEEKLY DEMAND EXT   RISK",
            "------------  --------------  ----  ----  ------ ------ ------ ------ ----  ----",
        ]
    )
    for member in members:
        gates = {
            str(gate.get("id")): str(gate.get("status") or "")
            for gate in (
                _mapping(item) for item in _sequence(member.get("policy_gates"))
            )
        }
        cells = [
            _GATE_STATUS_DISPLAY.get(gates.get(gate_id, ""), "-")
            for gate_id in POLICY_GATE_IDS
        ]
        lines.append(
            f"{str(member.get('symbol')):12}  "
            f"{str(member.get('policy_outcome') or '-'):14}  "
            + "  ".join(f"{cell:6}" for cell in cells)
        )
    return "\n".join(lines)


__all__ = [
    "MODE",
    "POLICY_GATE_IDS",
    "REPORT_SCHEMA",
    "SCHEMA",
    "SCHEMA_V2",
    "TIER_INSUFFICIENT",
    "TIER_NOT_QUALIFIED",
    "TIER_RESEARCH_QUALIFIED",
    "TIER_RESEARCH_WATCH",
    "analysis_identity_sha256",
    "build_research_tier_report",
    "evaluate_research_tier",
    "evaluate_research_tier_v2",
    "render_research_tier_table",
    "summarize_research_tiers",
    "summarize_research_tiers_v2",
    "verify_analysis_identity",
]
