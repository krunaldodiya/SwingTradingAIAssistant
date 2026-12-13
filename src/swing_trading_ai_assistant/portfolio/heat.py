"""Broker-neutral live portfolio heat and GTT stop audit (Plan 91 / PRD Slice 1).

Read-only: consumes ``BrokerConnector`` snapshots (holdings + GTT rules) and
retained artifacts only. No broker-specific code lives here; sector/event/
freshness inputs are injected by the CLI so this module stays pure and
unit-testable. All classifications fail closed with explicit labels.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Final, cast

from ..historical_evaluation.portfolio_report import DEFAULT_MAX_SLOTS
from ..historical_evaluation.portfolio_risk import DEFAULT_MAX_HEAT_PCT
from .records import GttRecord, GttSnapshot, HoldingRow, HoldingsSnapshot

HEAT_SCHEMA: Final = "portfolio-heat@v1"
BASE_LIMITATIONS: Final = ("BROKER_READ_ONLY", "POINT_IN_TIME_SNAPSHOT")
# Fixture-verified active GTT statuses (see portfolio record tests' GTT fixture
# default "NEW"). Extend ONLY with fixture evidence per broker adapter;
# anything else unknown fails closed to UNPROTECTED_UNKNOWN_GTT.
ACTIVE_GTT_STATUSES: Final = frozenset({"NEW"})
TERMINAL_GTT_STATUSES: Final = frozenset(
    {"CANCELLED", "CANCELED", "TRIGGERED", "EXPIRED"}
)
MAX_HEAT_PCT: Final = Decimal(str(DEFAULT_MAX_HEAT_PCT))
_MAX_ARTIFACT_BYTES: Final = 4 * 1024 * 1024
_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")


def _money(value: Decimal) -> float:
    return float(value.quantize(_Q2))


def _pct4(value: Decimal) -> float:
    return float(value.quantize(_Q4))


def _num(value: Decimal) -> float:
    return float(value)


def _norm_symbol(symbol: str) -> str:
    text = symbol.strip().upper()
    return text[:-3] if text.endswith("-EQ") else text


def _matches(holding: HoldingRow, rule: GttRecord) -> bool:
    exchange_ok = (
        not holding.exchange
        or not rule.exchange
        or holding.exchange.strip().upper() == rule.exchange.strip().upper()
    )
    if holding.symbol_token and rule.symbol_token:
        return exchange_ok and str(holding.symbol_token) == str(rule.symbol_token)
    return exchange_ok and _norm_symbol(holding.symbol) == _norm_symbol(rule.symbol)


def _freshness_state(freshness: Mapping[str, object]) -> dict[str, object]:
    raw = str(freshness.get("state") or "UNAVAILABLE").strip().upper()
    if raw == "FRESH":
        state = "FRESH"
    elif raw == "STALE":
        state = "STALE_MARKET_EVIDENCE"
    else:
        # UNKNOWN / UNAVAILABLE / anything else: no evidence of freshness or
        # staleness — say UNAVAILABLE rather than mislabelling as stale.
        state = "UNAVAILABLE"
    return {
        "state": state,
        "latest_retained_session": freshness.get("store_last_session")
        or freshness.get("latest_retained_session"),
        "expected_session": freshness.get("expected_session"),
    }


def latest_freshness(storage_root: Path) -> dict[str, object]:
    """Latest retained benchmark-freshness artifact, or explicit UNAVAILABLE."""
    directory = storage_root / "daily-scan"
    candidates = sorted(directory.glob("benchmark-freshness-*.json"))
    if not candidates:
        return {"state": "UNAVAILABLE"}
    try:
        payload = json.loads(candidates[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"state": "UNAVAILABLE"}
    if not isinstance(payload, dict):
        return {"state": "UNAVAILABLE"}
    data = cast(dict[str, object], payload)
    return {
        "state": data.get("state"),
        "store_last_session": data.get("store_last_session"),
        "expected_session": data.get("expected_session"),
    }


def _rule_outcome(
    rule: GttRecord, last: Decimal
) -> tuple[str, Decimal | None, Decimal]:
    """Classify one matched SELL rule: (kind, trigger, qty).

    Kinds: OPERATIVE, TARGET, NONPROTECTIVE, UNKNOWN, TERMINAL.
    """
    status = (rule.status or "").strip().upper()
    if status in TERMINAL_GTT_STATUSES:
        return "TERMINAL", None, Decimal("0")
    if status not in ACTIVE_GTT_STATUSES:
        return "UNKNOWN", None, Decimal("0")
    gtt_type = (rule.gtt_type or "").strip().upper()
    qty = max(Decimal("0"), rule.quantity)
    if gtt_type == "OCO":
        trigger = rule.stoploss_trigger_price
        if trigger is not None and Decimal("0") < trigger < last:
            return "OPERATIVE", trigger, qty
        if trigger is not None and trigger >= last:
            return "TARGET", trigger, qty
        return "NONPROTECTIVE", None, qty
    if gtt_type in {"SINGLE", "GENERIC"}:
        trigger = rule.trigger_price
        if Decimal("0") < trigger < last:
            return "OPERATIVE", trigger, qty
        if trigger >= last:
            return "TARGET", trigger, qty
        return "NONPROTECTIVE", trigger, qty
    return "UNKNOWN", None, qty


def _coverage_labels(
    *,
    held: Decimal,
    covered: Decimal,
    unknown: bool,
    target_only: bool,
    non_protective: bool,
    has_operative: bool,
) -> tuple[str, str]:
    if held <= 0 or covered >= held:
        coverage = "PROTECTED"
    elif covered > 0:
        coverage = "PARTIALLY_PROTECTED_GTT"
    elif unknown:
        coverage = "UNPROTECTED_UNKNOWN_GTT"
    else:
        coverage = "UNPROTECTED_NO_GTT"
    if unknown and covered < held:
        classification = "UNKNOWN"
    elif has_operative and covered > 0:
        classification = "PROTECTIVE"
    elif target_only:
        classification = "TARGET_LIMIT_ONLY"
    elif non_protective:
        classification = "NON_PROTECTIVE"
    else:
        classification = "NONE"
    return coverage, classification


def _allocate_stop_tranches(
    held: Decimal, operative: list[tuple[str, Decimal, Decimal]]
) -> tuple[tuple[tuple[Decimal, Decimal], ...], Decimal, Decimal | None]:
    operative.sort(key=lambda item: (-item[1], item[0]))
    tranches: list[tuple[Decimal, Decimal]] = []
    remaining = held
    for _, trigger, qty in operative:
        if remaining <= 0:
            break
        alloc = min(remaining, qty)
        if alloc > 0:
            tranches.append((trigger, alloc))
            remaining -= alloc
    covered = sum((qty for _, qty in tranches), Decimal("0"))
    if len(tranches) == 1:
        stop: Decimal | None = tranches[0][0]
    elif covered > 0:
        stop = sum((trigger * qty for trigger, qty in tranches), Decimal("0")) / covered
    else:
        stop = None
    return tuple(tranches), covered, stop


def _classify(holding: HoldingRow, rules: list[GttRecord]) -> dict[str, object]:
    """Coverage classification for one holding against matched SELL rules."""
    held = holding.quantity + holding.t1_quantity
    last = holding.last_price
    operative: list[tuple[str, Decimal, Decimal]] = []  # (rule_id, trigger, qty)
    unknown = False
    target_only = False
    non_protective = False
    for rule in rules:
        kind, trigger, qty = _rule_outcome(rule, last)
        if kind == "OPERATIVE" and trigger is not None:
            operative.append((str(rule.rule_id), trigger, qty))
        elif kind == "TARGET":
            target_only = True
        elif kind == "NONPROTECTIVE":
            non_protective = True
        elif kind == "UNKNOWN":
            unknown = True
    tranches, covered, stop = _allocate_stop_tranches(held, operative)
    coverage, classification = _coverage_labels(
        held=held,
        covered=covered,
        unknown=unknown,
        target_only=target_only,
        non_protective=non_protective,
        has_operative=bool(operative),
    )
    return {
        "held_qty": held,
        "covered_qty": covered,
        "uncovered_qty": max(Decimal("0"), held - covered),
        "stop": stop,
        "tranches": tranches,
        "coverage_status": coverage,
        "gtt_classification": classification,
    }


def build_heat_payload(
    holdings: HoldingsSnapshot,
    gtt: GttSnapshot,
    *,
    sector_map: Mapping[str, str],
    event_isins: frozenset[str],
    event_symbols: frozenset[str],
    freshness: Mapping[str, object],
    cash_inr: Decimal | None = None,
    account_equity_inr: Decimal | None = None,
    event_context_available: bool = True,
    retrieved_at: str,
) -> dict[str, object]:
    """Build the broker-neutral heat payload from one login's snapshots."""
    normalised_events = {_norm_symbol(s) for s in event_symbols}
    rows: list[dict[str, object]] = []
    sector_counts: Counter[str] = Counter()
    sector_sums: dict[str, Decimal] = {}
    holdings_value_calc = Decimal("0")
    protected_heat = Decimal("0")
    unprotected_notional = Decimal("0")
    limitations: list[str] = list(BASE_LIMITATIONS)

    ordered = sorted(
        holdings.rows,
        key=lambda r: (-(r.quantity + r.t1_quantity) * r.last_price, r.symbol),
    )
    sell_rules = [r for r in gtt.rows if (r.side or "").strip().upper() == "SELL"]
    for holding in ordered:
        matched = [r for r in sell_rules if _matches(holding, r)]
        info = _classify(holding, matched)
        held = cast(Decimal, info["held_qty"])
        covered = cast(Decimal, info["covered_qty"])
        uncovered = cast(Decimal, info["uncovered_qty"])
        stop = cast("Decimal | None", info["stop"])
        current_value = held * holding.last_price
        holdings_value_calc += current_value
        industry = sector_map.get(holding.symbol) or sector_map.get(
            _norm_symbol(holding.symbol)
        )
        industry_status = "AVAILABLE" if industry else "INDUSTRY_UNAVAILABLE"
        sector_key = industry or "INDUSTRY_UNAVAILABLE"
        sector_counts[sector_key] += 1
        sector_sums[sector_key] = (
            sector_sums.get(sector_key, Decimal("0")) + current_value
        )
        tranches = cast("tuple[tuple[Decimal, Decimal], ...]", info["tranches"])
        open_risk = sum(
            (
                max(Decimal("0"), (holding.last_price - t_stop) * t_qty)
                for t_stop, t_qty in tranches
            ),
            Decimal("0"),
        )
        entry_risk = sum(
            (
                max(Decimal("0"), (holding.average_price - t_stop) * t_qty)
                for t_stop, t_qty in tranches
            ),
            Decimal("0"),
        )
        uncovered_notional = uncovered * holding.last_price
        protected_heat += open_risk
        unprotected_notional += uncovered_notional
        alert = bool(
            (holding.isin and holding.isin in event_isins)
            or holding.symbol.strip().upper() in event_symbols
            or _norm_symbol(holding.symbol) in normalised_events
        )
        rows.append(
            {
                "symbol": holding.symbol,
                "exchange": holding.exchange,
                "symbol_token": holding.symbol_token,
                "isin": holding.isin,
                "quantity": _num(holding.quantity),
                "t1_quantity": _num(holding.t1_quantity),
                "held_quantity": _num(held),
                "average_price": _money(holding.average_price),
                "last_price": _money(holding.last_price),
                "current_value_inr": _money(current_value),
                "industry": industry,
                "industry_status": industry_status,
                "coverage_status": info["coverage_status"],
                "gtt_classification": info["gtt_classification"],
                "protective_stop_inr": _money(stop) if stop is not None else None,
                "covered_qty": _num(covered),
                "uncovered_qty": _num(uncovered),
                "open_risk_inr": _money(open_risk),
                "entry_risk_inr": _money(entry_risk),
                "unprotected_notional_inr": _money(uncovered_notional),
                "event_notice_alert": alert,
            }
        )

    holdings_value = holdings_value_calc
    if account_equity_inr is not None:
        basis_value = account_equity_inr
        basis_label = "TOTAL_EQUITY"
        cash_state = "AVAILABLE"
        remaining_cash: Decimal | None = max(
            Decimal("0"), account_equity_inr - holdings_value
        )
    elif cash_inr is not None:
        basis_value = holdings_value + cash_inr
        basis_label = "TOTAL_EQUITY"
        cash_state = "AVAILABLE"
        remaining_cash = cash_inr
    else:
        basis_value = holdings_value
        basis_label = "HOLDINGS_VALUE_BASIS"
        cash_state = "CASH_UNAVAILABLE"
        remaining_cash = None
        limitations.append("CASH_UNAVAILABLE")
    if any(r["industry_status"] == "INDUSTRY_UNAVAILABLE" for r in rows):
        limitations.append("INDUSTRY_UNAVAILABLE")
    if any(r["coverage_status"] == "UNPROTECTED_UNKNOWN_GTT" for r in rows):
        limitations.append("GTT_STATUS_UNKNOWN")
    if (
        any(r["gtt_classification"] == "UNKNOWN" for r in rows)
        and "GTT_STATUS_UNKNOWN" not in limitations
    ):
        limitations.append("GTT_STATUS_UNKNOWN")
    if not event_context_available:
        limitations.append("EVENT_CONTEXT_UNAVAILABLE")

    def _shock(name: str, impact: Decimal) -> dict[str, object]:
        pct = (
            (impact / basis_value * Decimal("100")) if basis_value > 0 else Decimal("0")
        )
        return {
            "scenario": name,
            "impact_inr": _money(impact),
            "impact_pct_of_basis": _pct4(pct),
        }

    worst = max(sector_sums.values(), default=Decimal("0"))
    # worst single holding value:
    worst_holding = max(
        (Decimal(str(r["current_value_inr"])) for r in rows), default=Decimal("0")
    )
    _ = worst
    shocks = [
        _shock("WORST_HOLDING_MINUS_10PCT", worst_holding * Decimal("0.10")),
        _shock(
            "SECTOR_CLUSTER_MINUS_10PCT",
            max(sector_sums.values(), default=Decimal("0")) * Decimal("0.10"),
        ),
        _shock("UNPROTECTED_GAP_MINUS_15PCT", unprotected_notional * Decimal("0.15")),
    ]
    protected_pct = (
        protected_heat / basis_value * Decimal("100")
        if basis_value > 0
        else Decimal("0")
    )
    summary = {
        "holdings": len(rows),
        "holdings_value_inr": _money(holdings_value),
        "cash_state": cash_state,
        "account_equity_inr": _money(basis_value)
        if basis_label == "TOTAL_EQUITY"
        else None,
        "equity_basis": basis_label,
        "protected_heat_inr": _money(protected_heat),
        "protected_heat_pct": _pct4(protected_pct),
        "unprotected_notional_inr": _money(unprotected_notional),
        "remaining_heat_budget_inr": (
            None
            if cash_state == "CASH_UNAVAILABLE"
            else _money(
                max(
                    Decimal("0"),
                    basis_value * MAX_HEAT_PCT / Decimal("100") - protected_heat,
                )
            )
        ),
        "remaining_deployable_cash_inr": (
            _money(remaining_cash) if remaining_cash is not None else None
        ),
        "remaining_slots": max(0, DEFAULT_MAX_SLOTS - len(rows)),
        "event_alert_count": sum(1 for r in rows if r["event_notice_alert"]),
    }
    return {
        "schema": HEAT_SCHEMA,
        "schema_version": 1,
        "retrieved_at": retrieved_at,
        "summary": summary,
        "holdings": rows,
        "sector_counts": dict(sorted(sector_counts.items())),
        "shocks": shocks,
        "freshness": _freshness_state(freshness),
        "limitations": limitations,
    }


def compute_candidate_sizing(
    *,
    entry_inr: Decimal,
    stop_inr: Decimal,
    risk_budget_inr: Decimal,
    remaining_cash_inr: Decimal | None,
    adv20_turnover_inr: Decimal | None,
    adv20_participation_pct: Decimal = Decimal("1.0"),
    risk_basis_inr: Decimal | None = None,
) -> dict[str, object]:
    """Pure sizing arithmetic: min(risk, cash, ADV20) caps with explicit labels."""
    labels: list[str] = []
    risk_per_share = entry_inr - stop_inr
    base: dict[str, object] = {
        "entry_inr": _money(entry_inr),
        "stop_inr": _money(stop_inr),
        "risk_per_share_inr": _money(risk_per_share),
        "shares": 0,
        "deployed_inr": 0.0,
        "risk_inr": 0.0,
        "risk_pct": None,
        "cap_binding": "NONE",
        "labels": labels,
    }
    if risk_per_share <= 0:
        labels.append("STOP_NOT_BELOW_ENTRY")
        return base
    if entry_inr <= 0:
        labels.append("INVALID_ENTRY")
        return base
    caps: list[tuple[str, int]] = []
    risk_shares = int(risk_budget_inr // risk_per_share) if risk_budget_inr > 0 else 0
    caps.append(("RISK", max(0, risk_shares)))
    if remaining_cash_inr is None:
        labels.append("CASH_UNAVAILABLE")
    else:
        caps.append(("CASH", max(0, int(remaining_cash_inr // entry_inr))))
    if adv20_turnover_inr is None:
        labels.append("LIQUIDITY_UNAVAILABLE")
    else:
        adv_cap_inr = adv20_turnover_inr * adv20_participation_pct / Decimal("100")
        caps.append(("ADV20", max(0, int(adv_cap_inr // entry_inr))))
    binding, shares = min(caps, key=lambda item: item[1])
    deployed = Decimal(shares) * entry_inr
    risk_inr = Decimal(shares) * risk_per_share
    base.update(
        {
            "shares": shares,
            "deployed_inr": _money(deployed),
            "risk_inr": _money(risk_inr),
            "risk_pct": (
                _pct4(risk_inr / risk_basis_inr * Decimal("100"))
                if risk_basis_inr is not None and risk_basis_inr > 0
                else None
            ),
            "cap_binding": binding,
        }
    )
    return base


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant: {value}")


def _all_finite(payload: object) -> bool:
    stack: list[object] = [payload]
    while stack:
        item = stack.pop()
        if isinstance(item, float) and not math.isfinite(item):
            return False
        if isinstance(item, dict):
            stack.extend(cast(dict[str, object], item).values())
        elif isinstance(item, list):
            stack.extend(cast(list[object], item))
    return True


def load_heat_artifact(path: Path) -> tuple[dict[str, object] | None, str | None]:
    """Load a pre-captured heat artifact. Never raises; returns (payload, warning)."""
    try:
        if path.stat().st_size > _MAX_ARTIFACT_BYTES:
            return None, "HEAT_ARTIFACT_TOO_LARGE"
        payload = json.loads(
            path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant
        )
    except OSError:
        return None, "HEAT_ARTIFACT_UNAVAILABLE"
    except (ValueError, RecursionError):
        return None, "HEAT_ARTIFACT_INVALID"
    if not isinstance(payload, dict):
        return None, "HEAT_ARTIFACT_INVALID"
    data = cast(dict[str, object], payload)
    summary = data.get("summary")
    holdings_raw = data.get("holdings")
    holdings = (
        cast(list[object], holdings_raw) if isinstance(holdings_raw, list) else None
    )
    summary_map = (
        cast(dict[str, object], summary) if isinstance(summary, dict) else None
    )
    holdings_value = (
        summary_map.get("holdings_value_inr") if summary_map is not None else None
    )
    if data.get("schema") != HEAT_SCHEMA or summary_map is None or holdings is None:
        return None, "HEAT_ARTIFACT_INVALID"
    if not all(isinstance(row, dict) for row in holdings):
        return None, "HEAT_ARTIFACT_INVALID"
    if not isinstance(holdings_value, (int, float)) or isinstance(holdings_value, bool):
        return None, "HEAT_ARTIFACT_INVALID"
    if not _all_finite(data):
        return None, "HEAT_ARTIFACT_INVALID"
    return data, None


__all__ = [
    "ACTIVE_GTT_STATUSES",
    "HEAT_SCHEMA",
    "build_heat_payload",
    "compute_candidate_sizing",
    "latest_freshness",
    "load_heat_artifact",
]
