"""Descriptive structural level evidence projected from a retained analysis.

This module is a read-only projection. It does not calculate a new market fact,
change the scan/analysis policy, or emit a target, recommendation or order.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import cast

from .research_tier import verify_analysis_identity

SCHEMA = "research-levels@v1"
REPORT_SCHEMA = "research-levels-report@v1"
ANALYSIS_SCHEMA = "swing-analysis@v2"
MAX_LEVELS = 5
_MAX_DECIMAL = Decimal("1e18")
_MIN_DECIMAL = Decimal("1e-18")
_STATUSES = {"AVAILABLE", "PARTIAL", "UNAVAILABLE"}
_ALLOWED_KEYS = frozenset({"not_a_target"})
_FORBIDDEN_KEYS = frozenset(
    {
        "target",
        "target_price",
        "target_price_inr",
        "reward",
        "reward_multiple",
        "take_profit",
        "take_profit_price",
        "recommendation",
        "buy",
        "sell",
        "hold",
        "position_size",
        "order",
    }
)
_FORBIDDEN_PHRASES = (
    "target price",
    "price target",
    "profit target",
    "take profit",
    "reward multiple",
    "position size",
    "recommend buying",
    "recommend selling",
    "we recommend",
)

Json = dict[str, object]


def _canonical(value: object) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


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
        magnitude > _MAX_DECIMAL or magnitude < _MIN_DECIMAL
    ):
        return None
    return number


def _decimal_text(value: Decimal | None) -> str | None:
    return str(value.quantize(Decimal("0.01"))) if value is not None else None


def _candidate_price(
    candidates: Mapping[str, Mapping[str, object]], symbol: str
) -> Decimal | None:
    candidate = candidates.get(symbol)
    if candidate is None:
        return None
    summary = _mapping(candidate.get("candidate_summary"))
    price = _decimal(summary.get("current_price_inr"))
    return price if price is not None and price > 0 else None


def _level(
    cluster: Mapping[str, object],
    *,
    side: str,
    current: Decimal | None,
    atr: Decimal | None,
) -> Json | None:
    price = _decimal(cluster.get("price"))
    if price is None or price <= 0:
        return None
    distance: Decimal | None = None
    if current is not None:
        distance = price - current if side == "RESISTANCE" else current - price
        if distance <= 0:
            return None
    distance_atr: Decimal | None = None
    if distance is not None and atr is not None and atr > 0:
        distance_atr = (distance / atr).quantize(Decimal("0.01"))
    return {
        "price_inr": _decimal_text(price),
        "distance_inr": _decimal_text(distance),
        "distance_atr": _decimal_text(distance_atr),
        "kind": _text(cluster.get("kind")),
        "touches": cluster.get("touches")
        if type(cluster.get("touches")) is int
        else None,
        "last_session": _text(cluster.get("last_session")),
    }


def _levels_side(
    source: object,
    *,
    side: str,
    current: Decimal | None,
    atr: Decimal | None,
) -> list[Json]:
    result: list[Json] = []
    for item in _sequence(source):
        mapped = _level(_mapping(item), side=side, current=current, atr=atr)
        if mapped is not None:
            result.append(mapped)
        if len(result) >= MAX_LEVELS:
            break
    return result


def assert_publishable(value: object, *, path: str = "") -> None:
    """Reject target/advice keys or wording from generated level evidence."""
    if isinstance(value, Mapping):
        for key, item in cast(Mapping[object, object], value).items():
            name = str(key)
            if name not in _ALLOWED_KEYS and name.casefold() in _FORBIDDEN_KEYS:
                raise ValueError(f"forbidden level field at {path or '/'}{name}")
            assert_publishable(item, path=f"{path}/{name}")
        return
    if isinstance(value, list):
        for index, item in enumerate(cast(list[object], value)):
            assert_publishable(item, path=f"{path}/{index}")
        return
    if isinstance(value, str):
        lowered = value.casefold()
        for phrase in _FORBIDDEN_PHRASES:
            if phrase in lowered:
                raise ValueError(f"forbidden advice wording at {path or '/'}")


def _member_document(  # noqa: C901 - explicit projection of bounded facts
    member: Mapping[str, object],
    candidates: Mapping[str, Mapping[str, object]],
    analysis: Mapping[str, object],
) -> Json:
    symbol = _text(member.get("symbol"))
    if symbol is None:
        raise ValueError("analysis member is missing a symbol")
    levels = _mapping(member.get("levels"))
    current = _candidate_price(candidates, symbol)
    atr = _decimal(member.get("atr20"))
    if atr is not None and atr <= 0:
        atr = None
    resistance = _levels_side(
        levels.get("resistance"), side="RESISTANCE", current=current, atr=atr
    )
    support = _levels_side(
        levels.get("support"), side="SUPPORT", current=current, atr=atr
    )
    nearest_resistance = _level(
        _mapping(levels.get("nearest_resistance")),
        side="RESISTANCE",
        current=current,
        atr=atr,
    )
    nearest_support = _level(
        _mapping(levels.get("nearest_support")),
        side="SUPPORT",
        current=current,
        atr=atr,
    )
    if nearest_resistance is None and resistance:
        nearest_resistance = resistance[0]
    if nearest_support is None and support:
        nearest_support = support[0]

    limitations: list[str] = []
    if current is None:
        limitations.append("CURRENT_PRICE_UNAVAILABLE")
    if atr is None:
        limitations.append("ATR_UNAVAILABLE")
    if current is not None and not resistance:
        limitations.append("NO_RESISTANCE_ABOVE_CLOSE")
    if current is not None and not support:
        limitations.append("NO_SUPPORT_BELOW_CLOSE")
    if not resistance and not support:
        limitations.append("NO_ADMITTED_LEVELS")

    if current is None or (not resistance and not support):
        status = "UNAVAILABLE"
    elif atr is None or not resistance or not support:
        status = "PARTIAL"
    else:
        status = "AVAILABLE"
    if status not in _STATUSES:
        raise ValueError("invalid level status")

    document: Json = {
        "schema": SCHEMA,
        "symbol": symbol,
        "isin": _text(member.get("isin")),
        "exchange": _text(member.get("exchange")),
        "as_of_session": _text(member.get("latest_session")),
        "current_price_inr": _decimal_text(current),
        "atr20": _text(member.get("atr20")),
        "atr_percent": _text(member.get("atr_percent")),
        "broken_high_inr": _text(levels.get("broken_high")),
        "structural_stop_inr": _text(levels.get("structural_stop")),
        "structural_stop_source": _text(levels.get("structural_stop_source")),
        "risk_per_share_inr": _text(levels.get("risk_per_share")),
        "risk_atr": _text(levels.get("risk_atr")),
        "extension_atr": _text(levels.get("extension_atr")),
        "nearest_resistance": nearest_resistance,
        "nearest_support": nearest_support,
        "resistance_levels": resistance,
        "support_levels": support,
        "status": status,
        "limitations": limitations,
        "not_a_target": True,
        "analysis_identity_sha256": _text(member.get("analysis_identity_sha256")),
        "analysis_report_identity_sha256": _text(
            analysis.get("report_identity_sha256")
        ),
        "scan_result_identity_sha256": _text(
            analysis.get("scan_result_identity_sha256")
        ),
    }
    document["identity_sha256"] = _digest(document)
    return document


def build_research_levels_report(
    analysis: Mapping[str, object],
    scan: Mapping[str, object],
    *,
    analysis_document_sha256: str | None = None,
    scan_document_sha256: str | None = None,
    symbol: str | None = None,
) -> Json:
    """Project descriptive level evidence from one analysis/scan pair."""
    if analysis.get("schema") != ANALYSIS_SCHEMA:
        raise ValueError("unsupported analysis schema")
    if not verify_analysis_identity(analysis):
        raise ValueError("analysis identity is not verified")
    analysis_identity = _text(analysis.get("scan_result_identity_sha256"))
    scan_identity = _text(scan.get("result_identity_sha256"))
    if (
        analysis_identity is None
        or scan_identity is None
        or analysis_identity != scan_identity
    ):
        raise ValueError("scan and analysis identities do not match")

    candidates: dict[str, Mapping[str, object]] = {}
    for item in _sequence(scan.get("candidates")):
        candidate = _mapping(item)
        candidate_symbol = _text(candidate.get("symbol"))
        if candidate_symbol is not None:
            candidates[candidate_symbol.upper()] = candidate

    members: list[Json] = []
    for item in _sequence(analysis.get("members")):
        member = _mapping(item)
        member_symbol = _text(member.get("symbol"))
        if member_symbol is None:
            continue
        if symbol is not None and member_symbol.upper() != symbol.upper():
            continue
        members.append(_member_document(member, candidates, analysis))

    if symbol is not None and not members:
        raise ValueError("symbol not found")

    statuses = Counter(str(member.get("status")) for member in members)
    report: Json = {
        "schema": REPORT_SCHEMA,
        "source_schema": _text(analysis.get("schema")),
        "source_document_sha256": analysis_document_sha256,
        "source_scan_sha256": scan_document_sha256,
        "source_report_identity_sha256": _text(analysis.get("report_identity_sha256")),
        "source_scan_result_identity_sha256": analysis_identity,
        "source_identity_verified": verify_analysis_identity(analysis),
        "member_count": len(members),
        "status_counts": {
            status: statuses.get(status, 0)
            for status in ("AVAILABLE", "PARTIAL", "UNAVAILABLE")
        },
        "members": members,
        "publication_gate": "PASS",
    }
    assert_publishable(report)
    report["report_identity_sha256"] = _digest(report)
    return report


def render_research_levels_table(report: Mapping[str, object]) -> str:
    """Render a compact display table; JSON remains the canonical evidence."""
    lines = [
        "DESCRIPTIVE STRUCTURAL LEVELS — not targets, forecasts or advice.",
        "",
        "Symbol        Status      Price      ATR        Stop       Risk       Nearest R   R ATR   Nearest S   S ATR   Limitations",
        "------------  ----------  ---------  ---------  ---------  ---------  ----------  ------  ----------  ------  ------------------------------",
    ]
    for item in _sequence(report.get("members")):
        member = _mapping(item)
        resistance = _mapping(member.get("nearest_resistance"))
        support = _mapping(member.get("nearest_support"))
        limitations = ",".join(
            str(value) for value in _sequence(member.get("limitations"))
        )
        lines.append(
            f"{str(member.get('symbol') or '-'):12}  "
            f"{str(member.get('status') or '-'):10}  "
            f"{str(member.get('current_price_inr') or '-'):9}  "
            f"{str(member.get('atr20') or '-'):9}  "
            f"{str(member.get('structural_stop_inr') or '-'):9}  "
            f"{str(member.get('risk_per_share_inr') or '-'):9}  "
            f"{str(resistance.get('price_inr') or '-'):10}  "
            f"{str(resistance.get('distance_atr') or '-'):6}  "
            f"{str(support.get('price_inr') or '-'):10}  "
            f"{str(support.get('distance_atr') or '-'):6}  "
            f"{limitations or '-'}"
        )
    return "\n".join(lines)


__all__ = [
    "ANALYSIS_SCHEMA",
    "MAX_LEVELS",
    "REPORT_SCHEMA",
    "SCHEMA",
    "assert_publishable",
    "build_research_levels_report",
    "render_research_levels_table",
]
