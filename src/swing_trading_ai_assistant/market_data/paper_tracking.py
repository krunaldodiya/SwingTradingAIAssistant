"""Paper observation tracking registry and forward candidate monitoring."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, cast

import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

from .paper_tracking_runtime_identity_manifest import (
    PAPER_TRACKING_RUNTIME_SOURCE_SHA256_V1,
)
from .runtime_source_verifier import runtime_source_sha256

RECORD_SCHEMA: Final = "paper-trade-record@v1"
REPORT_SCHEMA: Final = "paper-tracking-report@v1"
_PARQUET: Any = cast(Any, _pyarrow_parquet)
_ROUND_TRIP_COST_RATE: Final = Decimal("0.0025")
_SOURCES: Final = (
    "src/swing_trading_ai_assistant/market_data/paper_tracking.py",
    "src/swing_trading_ai_assistant/market_data/runtime_source_verifier.py",
)


def _canonical_bytes(value: object) -> bytes:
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
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _instant(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _runtime_identity() -> str:
    manifest_sources = tuple(str(k) for k in PAPER_TRACKING_RUNTIME_SOURCE_SHA256_V1)
    if manifest_sources != _SOURCES:
        raise ValueError("paper tracking runtime inventory invalid")
    root = Path(__file__).parent.parent
    observed: dict[str, str] = {}
    for relative, expected in PAPER_TRACKING_RUNTIME_SOURCE_SHA256_V1.items():
        module = ".".join(Path(relative).with_suffix("").parts[1:])
        actual = runtime_source_sha256(module, root, str(relative))
        if actual != expected:
            raise ValueError("paper tracking runtime identity invalid")
        observed[str(relative)] = actual
    return _digest(observed)


def _parse_iso_date(raw: object) -> date | None:
    if not isinstance(raw, str) or len(raw) < 10:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _discovery_session_from_scan(scan_result: dict[str, object]) -> str | None:
    latest = _parse_iso_date(scan_result.get("latest_completed_session"))
    if latest is not None:
        return latest.isoformat()
    ts = _parse_iso_date(scan_result.get("scan_timestamp"))
    return ts.isoformat() if ts is not None else None


def _load_existing_events(
    registry_dir: Path,
) -> dict[tuple[str, str, str], dict[str, object]]:
    """Index records by symbol, event and price provider."""
    existing: dict[tuple[str, str, str], dict[str, object]] = {}
    for trade_file in sorted(registry_dir.glob("*.json")):
        if len(trade_file.stem) != 64:
            continue
        try:
            raw_record = json.loads(trade_file.read_text())
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(raw_record, dict):
            continue
        record = cast(dict[str, object], raw_record)
        sym = record.get("symbol")
        entry_s = record.get("entry_session")
        provider = record.get("price_provider")
        if isinstance(sym, str) and isinstance(entry_s, str) and sym and entry_s:
            existing.setdefault((sym, entry_s, str(provider or "bharatstock")), record)
    return existing


def _iter_scan_entries(
    scan_result: dict[str, object],
    discovery_session: str | None,
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    candidates = cast(list[dict[str, object]], scan_result.get("candidates", []))
    for c in candidates:
        if c.get("decision") != "RESEARCH_CANDIDATE":
            continue
        summary = cast(dict[str, object], c.get("candidate_summary", {}))
        entries.append(
            {
                "symbol": str(c.get("symbol", "")),
                "isin": str(c.get("isin", "")),
                "exchange": str(c.get("exchange", "NSE")),
                "entry_session": str(summary.get("event_session", "")),
                "entry_price_raw": str(summary.get("current_price_inr", "0")),
                "stop_price_raw": str(
                    summary.get("supporting_stop_reference_inr", "0")
                ),
                "setup_source": "RESEARCH_CANDIDATE",
                "setup_tier": "UNSPECIFIED",
                "regime_actionability": "UNSPECIFIED",
                "breakout_horizons": [],
            }
        )
    regime = scan_result.get("market_regime")
    raw_breadth = (
        cast(dict[str, object], regime).get("breadth_v2")
        if isinstance(regime, dict)
        else None
    )
    if not isinstance(raw_breadth, dict):
        return entries
    breadth_v2 = cast(dict[str, object], raw_breadth)
    decision_session = str(
        breadth_v2.get("decision_session") or discovery_session or ""
    )
    raw_watchlist = breadth_v2.get("leadership_watchlist")
    if not isinstance(raw_watchlist, list):
        return entries
    for raw_item in cast(list[object], raw_watchlist):
        if not isinstance(raw_item, dict):
            continue
        item = cast(dict[str, object], raw_item)
        horizons = item.get("breakout_horizons")
        entries.append(
            {
                "symbol": str(item.get("symbol", "")),
                "isin": str(item.get("isin", "")),
                "exchange": "NSE",
                "entry_session": decision_session,
                "entry_price_raw": str(item.get("current_price_inr", "0")),
                "stop_price_raw": str(item.get("atr_bounded_stop_inr", "0")),
                "setup_source": "LEADERSHIP_20D_BO",
                "setup_tier": str(item.get("setup_tier") or "UNSPECIFIED"),
                "regime_actionability": str(
                    item.get("regime_actionability") or "UNSPECIFIED"
                ),
                "breakout_horizons": (
                    [str(h) for h in cast(list[object], horizons)]
                    if isinstance(horizons, list)
                    else []
                ),
            }
        )
    return entries


def _register_entry(
    entry: dict[str, object],
    discovery_session: str | None,
    registry_dir: Path,
    existing_by_event: dict[tuple[str, str, str], dict[str, object]],
) -> dict[str, object] | None:
    symbol = str(entry["symbol"])
    isin = str(entry["isin"])
    exchange = str(entry["exchange"])
    entry_session = str(entry["entry_session"])
    price_provider = str(entry.get("price_provider") or "bharatstock")
    event_key = (symbol, entry_session, price_provider)
    if not symbol or not entry_session:
        return None
    if event_key in existing_by_event:
        return existing_by_event[event_key]

    entry_price = Decimal(str(entry["entry_price_raw"]))
    stop_price = Decimal(str(entry["stop_price_raw"]))
    risk = entry_price - stop_price
    if risk <= 0:
        return None

    trade_seed = (
        f"{symbol}:{entry_session}:{_decimal_text(entry_price)}:"
        f"{_decimal_text(stop_price)}"
    )
    if price_provider != "bharatstock":
        trade_seed += f":{price_provider}"
    trade_id = hashlib.sha256(trade_seed.encode("utf-8")).hexdigest()
    trade_file = registry_dir / f"{trade_id}.json"
    if trade_file.exists():
        try:
            existing = cast(dict[str, object], json.loads(trade_file.read_text()))
            existing_by_event[event_key] = existing
            return existing
        except (OSError, ValueError):
            pass

    record: dict[str, object] = {
        "schema": RECORD_SCHEMA,
        "trade_id": trade_id,
        "symbol": symbol,
        "isin": isin,
        "exchange": exchange,
        "price_provider": price_provider,
        "setup_source": str(entry["setup_source"]),
        "setup_tier": str(entry.get("setup_tier") or "UNSPECIFIED"),
        "regime_actionability": str(entry.get("regime_actionability") or "UNSPECIFIED"),
        "breakout_horizons": list(
            cast(list[object], entry.get("breakout_horizons") or [])
        ),
        "entry_session": entry_session,
        "discovery_session": discovery_session,
        "entry_price_inr": _decimal_text(entry_price),
        "stop_reference_inr": _decimal_text(stop_price),
        "risk_per_share_inr": _decimal_text(risk),
        "target_1r_inr": _decimal_text(entry_price + risk),
        "target_2r_inr": _decimal_text(entry_price + (risk * Decimal("2"))),
        "target_3r_inr": _decimal_text(entry_price + (risk * Decimal("3"))),
        "status": "ACTIVE",
        "exit_session": None,
        "exit_price_inr": None,
        "return_multiple_r": None,
        "net_return_multiple_r": None,
        "max_r_reached": "0.0",
        "sessions_held": 0,
    }
    record["record_identity_sha256"] = _digest(record)
    trade_file.write_bytes(_canonical_bytes(record))
    existing_by_event[event_key] = record
    return record


def log_candidates_from_scan(
    storage_root: Path,
    scan_result: dict[str, object],
    *,
    provider: str = "bharatstock",
) -> list[dict[str, object]]:
    """Register newly identified candidates into the paper-observations-v1 registry."""
    if not storage_root.is_absolute():
        raise ValueError("invalid storage root")

    registry_dir = storage_root / "paper-observations-v1"
    registry_dir.mkdir(mode=0o700, exist_ok=True)

    # A retained page is stored as an envelope holding the scan; accept either
    # shape so "--log-scan page.json" cannot silently log nothing.
    inner = scan_result.get("scan")
    if isinstance(inner, dict):
        scan_result = cast(dict[str, object], inner)
    if provider not in {"bharatstock", "nse-bhavcopy"}:
        raise ValueError("unsupported price provider")
    price_provider = provider
    discovery_session = _discovery_session_from_scan(scan_result)
    existing_by_event = _load_existing_events(registry_dir)
    logged: list[dict[str, object]] = []
    for entry in _iter_scan_entries(scan_result, discovery_session):
        entry["price_provider"] = price_provider
        record = _register_entry(
            entry, discovery_session, registry_dir, existing_by_event
        )
        if record is not None:
            logged.append(record)
    return logged


_MAX_SESSION_MOVE: Final = Decimal("0.25")
_HORIZON_SESSIONS: Final = 10
_HORIZON_40D_SESSIONS: Final = 40


def _load_retained_bars(
    storage_root: Path, isin: str, exchange: str, *, provider: str = "bharatstock"
) -> tuple[dict[date, dict[str, Any]], int]:
    """Read the bars the scan itself retained for this instrument.

    ``adjusted_daily`` is maintained by a separate pipeline and can lag the
    sessions being tracked, so forward evaluation must not depend on it. The
    retained per-session cache always ends at a session the scan observed.
    Returns the bars and the number of unreadable records rejected.
    """
    if provider != "bharatstock":
        return {}, 0
    base = (
        storage_root
        / "bharatstock-session-cache-v1"
        / f"isin={isin}"
        / f"exchange={exchange}"
    )
    bars: dict[date, dict[str, Any]] = {}
    rejected = 0
    if not isin or not base.is_dir():
        return bars, rejected
    for path in sorted(base.glob("session=*.json")):
        try:
            payload: object = json.loads(path.read_text())
        except (OSError, ValueError):
            rejected += 1
            continue
        row = cast(dict[str, object], payload) if isinstance(payload, dict) else {}
        try:
            session = date.fromisoformat(str(row["session"]))
            high = Decimal(str(row["high"]))
            low = Decimal(str(row["low"]))
            close = Decimal(str(row["close"]))
            open_raw = row.get("open")
            open_price = Decimal(str(open_raw)) if open_raw is not None else None
        except (KeyError, ArithmeticError, ValueError):
            rejected += 1
            continue
        if not all(value.is_finite() for value in (high, low, close)):
            rejected += 1
            continue
        if low <= 0 or close <= 0 or high < low or close > high or close < low:
            rejected += 1
            continue
        bar: dict[str, Any] = {"high": high, "low": low, "close": close}
        if open_price is not None and open_price.is_finite() and open_price > 0:
            bar["open"] = open_price
        bars[session] = bar
    return bars, rejected


def _drop_implausible_moves(
    bars: dict[date, dict[str, Any]],
) -> tuple[dict[date, dict[str, Any]], int]:
    """Discard bars whose session range is impossible for an NSE instrument.

    Indian circuit limits cap a session's move well below 25%. A bar outside that
    band is an adjusted/unadjusted splice or a mis-joined row, and reading it as
    price action produces absurd multiples (the failure this guard exists for).
    """
    kept: dict[date, dict[str, Any]] = {}
    dropped = 0
    previous_close: Decimal | None = None
    for session in sorted(bars):
        bar = bars[session]
        if previous_close is not None:
            upper = previous_close * (Decimal("1") + _MAX_SESSION_MOVE)
            lower = previous_close * (Decimal("1") - _MAX_SESSION_MOVE)
            if (
                bar["high"] > upper
                or bar["low"] < lower
                or bar["close"] > upper
                or bar["close"] < lower
            ):
                dropped += 1
                continue
        kept[session] = bar
        previous_close = bar["close"]
    return kept, dropped


def _cutoff_session_for_record(record: dict[str, object]) -> date:
    discovery = _parse_iso_date(record.get("discovery_session"))
    if discovery is not None:
        return discovery
    return date.fromisoformat(str(record.get("entry_session", "")))


def _horizon_return_r(
    entry_price: Decimal,
    stop_price: Decimal,
    risk: Decimal,
    target_price: Decimal,
    bars: dict[date, dict[str, Any]],
    sessions: Sequence[date],
) -> Decimal | None:
    """Return the path-aware R multiple realised within a forward horizon.

    Paper records carry a 2R target, so the result caps upside at 2R. It is
    explicitly 2R/40-session telemetry, not the 3.0R walk-forward variant;
    compare those runs separately instead of treating this field as 3R.
    """
    if not sessions or risk <= 0:
        return None
    for session in sessions:
        bar = bars[session]
        close: Decimal = bar["close"]
        high: Decimal = bar["high"]
        if close < stop_price:
            return (close - entry_price) / risk
        if target_price > 0 and high >= target_price:
            return (target_price - entry_price) / risk
    last_close: Decimal = bars[sessions[-1]]["close"]
    return (last_close - entry_price) / risk


def _evaluate_forward_trade(
    record: dict[str, object],
    bars: dict[date, dict[str, Any]],
) -> dict[str, object]:
    eval_after = _cutoff_session_for_record(record)
    entry_price = Decimal(str(record.get("entry_price_inr", "0")))
    stop_price = Decimal(str(record.get("stop_reference_inr", "0")))
    risk = Decimal(str(record.get("risk_per_share_inr", "0")))
    target_2r = Decimal(str(record.get("target_2r_inr", "0")))

    all_forward = sorted(s for s in bars if s > eval_after)
    forward_sessions = all_forward[:_HORIZON_SESSIONS]
    next_open = bars[all_forward[0]].get("open") if all_forward else None
    max_r = Decimal("0.0")
    sessions_held = 0
    status = "ACTIVE"
    exit_session = None
    exit_price = None
    return_r = None

    for held, s in enumerate(forward_sessions, 1):
        b = bars[s]
        high: Decimal = b["high"]
        close: Decimal = b["close"]
        sessions_held = held

        r_reached = (high - entry_price) / risk if risk > 0 else Decimal("0")
        if r_reached > max_r:
            max_r = r_reached

        if close < stop_price:
            status = "INVALIDATED"
            exit_session = s.isoformat()
            exit_price = close
            return_r = (close - entry_price) / risk if risk > 0 else Decimal("-1.0")
            break

        if high >= target_2r:
            status = "TARGET_REACHED"
            exit_session = s.isoformat()
            exit_price = target_2r
            return_r = Decimal("2.0")
            break

    if status == "ACTIVE" and len(forward_sessions) >= _HORIZON_SESSIONS:
        status = "WINDOW_EXPIRED"
        last_s = forward_sessions[-1]
        last_close: Decimal = bars[last_s]["close"]
        exit_session = last_s.isoformat()
        exit_price = last_close
        return_r = (last_close - entry_price) / risk if risk > 0 else Decimal("0")

    cost_r = (_ROUND_TRIP_COST_RATE * entry_price) / risk if risk > 0 else Decimal("0")
    net_r: Decimal | None = return_r - cost_r if return_r is not None else None

    open_next_session = (
        next_open if isinstance(next_open, Decimal) and next_open.is_finite() else None
    )
    open_gap_r: Decimal | None = None
    if open_next_session is not None and risk > 0:
        open_gap_r = (open_next_session - entry_price) / risk
    horizon_40d_r = (
        _horizon_return_r(
            entry_price,
            stop_price,
            risk,
            target_2r,
            bars,
            all_forward[:_HORIZON_40D_SESSIONS],
        )
        if len(all_forward) >= _HORIZON_40D_SESSIONS
        else None
    )
    horizon_40d = horizon_40d_r - cost_r if horizon_40d_r is not None else None

    updated = dict(record)
    updated.update(
        {
            "status": status,
            "sessions_held": sessions_held,
            "max_r_reached": f"{max_r:+.2f}R",
            "exit_session": exit_session,
            "exit_price_inr": _decimal_text(exit_price)
            if exit_price is not None
            else None,
            "return_multiple_r": f"{return_r:+.2f}R" if return_r is not None else None,
            "net_return_multiple_r": f"{net_r:+.2f}R" if net_r is not None else None,
            "open_next_session_entry": _decimal_text(open_next_session)
            if open_next_session is not None
            else None,
            "open_next_session_gap_r": f"{open_gap_r:+.2f}R"
            if open_gap_r is not None
            else None,
            "horizon_40d_r": f"{horizon_40d:+.2f}R"
            if horizon_40d is not None
            else None,
        }
    )
    updated["record_identity_sha256"] = _digest(updated)
    return updated


def _parse_adjustment_factor(raw: object) -> Decimal:
    if raw is None or isinstance(raw, bool):
        return Decimal("1")
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        return Decimal("1")
    return value if value.is_finite() and value > 0 else Decimal("1")


def _load_adjusted_bars_for_symbol(
    storage_root: Path, symbol: str, *, provider: str = "bharatstock"
) -> dict[date, dict[str, Any]]:
    adjusted_dir = storage_root / "adjusted_daily" / f"provider={provider}"
    bars: dict[date, dict[str, Any]] = {}
    if not symbol or not adjusted_dir.is_dir():
        return bars
    for pq_file in sorted(adjusted_dir.rglob("*.parquet")):
        try:
            table: Any = _PARQUET.read_table(pq_file)
            syms = table["symbol"].to_pylist()
            if symbol not in syms:
                continue
            sessions = table["session"].to_pylist()
            highs = table["high"].to_pylist()
            lows = table["low"].to_pylist()
            closes = table["close"].to_pylist()
            factors = (
                table["source_adjustment_factor"].to_pylist()
                if "source_adjustment_factor" in table.column_names
                else [None] * len(syms)
            )
        except (OSError, ValueError):
            continue
        for row_sym, sess, hi, lo, cl, raw_fac in zip(
            syms, sessions, highs, lows, closes, factors, strict=False
        ):
            if row_sym != symbol or not isinstance(sess, date):
                continue
            factor = _parse_adjustment_factor(raw_fac)
            bars[sess] = {
                "high": Decimal(str(hi)) * factor,
                "low": Decimal(str(lo)) * factor,
                "close": Decimal(str(cl)) * factor,
            }
    return bars


def update_paper_trades(
    storage_root: Path, *, provider: str = "bharatstock"
) -> list[dict[str, object]]:
    """Evaluate and update forward lifecycle status for all tracked paper trades."""
    if provider not in {"bharatstock", "nse-bhavcopy"}:
        raise ValueError("unsupported provider")
    registry_dir = storage_root / "paper-observations-v1"
    if not registry_dir.exists():
        return []

    updated_records: list[dict[str, object]] = []

    for trade_file in sorted(registry_dir.glob("*.json")):
        if len(trade_file.stem) != 64:
            continue
        try:
            record: dict[str, object] = cast(
                dict[str, object], json.loads(trade_file.read_text())
            )
        except (OSError, ValueError):
            continue

        if record.get("status") != "ACTIVE":
            updated_records.append(record)
            continue

        isin = str(record.get("isin") or "")
        exchange = str(record.get("exchange") or "NSE")
        record_provider = str(record.get("price_provider") or "bharatstock")
        if record_provider not in {"bharatstock", "nse-bhavcopy"}:
            updated_records.append(record)
            continue
        bars, unreadable = _load_retained_bars(
            storage_root, isin, exchange, provider=record_provider
        )
        if (not bars and not isin) or record_provider != "bharatstock":
            bars = _load_adjusted_bars_for_symbol(
                storage_root,
                str(record.get("symbol") or ""),
                provider=record_provider,
            )
        cutoff = _cutoff_session_for_record(record)
        scoped_bars = {s: b for s, b in bars.items() if s >= cutoff}
        scoped_bars, implausible = _drop_implausible_moves(scoped_bars)
        # Recorded before evaluation so the identity digest covers it.
        record["data_quality"] = {
            "unreadable_records": unreadable,
            "implausible_bars": implausible,
        }
        updated = _evaluate_forward_trade(record, scoped_bars)

        trade_file.write_bytes(_canonical_bytes(updated))
        updated_records.append(updated)

    return updated_records


_RESOLVED_STATUSES: Final = frozenset(
    {"INVALIDATED", "TARGET_REACHED", "WINDOW_EXPIRED"}
)


def _parse_r(raw: object) -> Decimal | None:
    text = str(raw or "").rstrip("R").strip()
    if not text or text == "None":
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _net_r_for_record(record: dict[str, object]) -> Decimal | None:
    explicit = _parse_r(record.get("net_return_multiple_r"))
    if explicit is not None:
        return explicit
    gross = _parse_r(record.get("return_multiple_r"))
    if gross is None:
        return None
    try:
        entry = Decimal(str(record.get("entry_price_inr", "0")))
        risk = Decimal(str(record.get("risk_per_share_inr", "0")))
    except InvalidOperation:
        return gross
    if entry > 0 and risk > 0:
        return gross - (_ROUND_TRIP_COST_RATE * entry) / risk
    return gross


def _summarize_r(
    records: list[dict[str, object]],
) -> tuple[str | None, str | None, str | None, str | None]:
    resolved = [t for t in records if t.get("status") in _RESOLVED_STATUSES]
    if not resolved:
        return None, None, None, None
    wins = 0
    total_gross = Decimal("0.0")
    total_net = Decimal("0.0")
    gross_wins = Decimal("0.0")
    gross_losses = Decimal("0.0")
    for t in resolved:
        gross = _parse_r(t.get("return_multiple_r"))
        if gross is not None:
            total_gross += gross
            if gross > 0:
                wins += 1
        net = _net_r_for_record(t)
        if net is not None:
            total_net += net
            if net > 0:
                gross_wins += net
            elif net < 0:
                gross_losses += abs(net)
    win_rate = f"{(wins / len(resolved) * 100):.1f}%"
    avg_r = f"{(total_gross / Decimal(len(resolved))):+.2f}R"
    net_avg_r = f"{(total_net / Decimal(len(resolved))):+.2f}R"
    pf = (
        f"{(gross_wins / gross_losses):.2f}"
        if gross_losses > 0
        else ("INF" if gross_wins > 0 else "0.00")
    )
    return win_rate, avg_r, net_avg_r, pf


def _dedupe_by_event(trades: list[dict[str, object]]) -> list[dict[str, object]]:
    by_event: dict[tuple[str, str], dict[str, object]] = {}
    ordered = sorted(
        trades,
        key=lambda t: (
            str(t.get("discovery_session") or t.get("entry_session") or ""),
            str(t.get("trade_id") or ""),
        ),
    )
    for t in ordered:
        key = (str(t.get("symbol", "")), str(t.get("entry_session", "")))
        by_event.setdefault(key, t)
    return list(by_event.values())


def _group_stats(
    trades: list[dict[str, object]], field: str
) -> dict[str, dict[str, object]]:
    groups: dict[str, list[dict[str, object]]] = {}
    for trade in trades:
        label = str(trade.get(field) or "UNSPECIFIED")
        groups.setdefault(label, []).append(trade)
    grouped: dict[str, dict[str, object]] = {}
    for label, subset in sorted(groups.items()):
        win, avg, net_avg, pf = _summarize_r(subset)
        grouped[label] = {
            "unique_events_count": len(subset),
            "resolved_count": sum(
                1 for item in subset if item.get("status") in _RESOLVED_STATUSES
            ),
            "win_rate_percent": win,
            "average_r_return": avg,
            "net_average_r_return": net_avg,
            "profit_factor": pf,
        }
    return grouped


def generate_tracking_report(
    storage_root: Path,
    clock: Callable[[], datetime] | None = None,
    *,
    provider: str = "bharatstock",
) -> dict[str, object]:
    """Generate aggregate performance report across all paper-tracked trades."""
    now = datetime.now(UTC) if clock is None else clock()
    all_trades = update_paper_trades(storage_root, provider=provider)
    trades = [
        trade
        for trade in all_trades
        if str(trade.get("price_provider") or "bharatstock") == provider
    ]

    total = len(trades)
    active = sum(1 for t in trades if t.get("status") == "ACTIVE")
    invalidated = sum(1 for t in trades if t.get("status") == "INVALIDATED")
    target_reached = sum(1 for t in trades if t.get("status") == "TARGET_REACHED")
    expired = sum(1 for t in trades if t.get("status") == "WINDOW_EXPIRED")

    win_rate, avg_r, _, _ = _summarize_r(trades)
    unique_trades = _dedupe_by_event(trades)
    u_win_rate, u_avg_r, u_net_avg_r, u_pf = _summarize_r(unique_trades)
    by_source: dict[str, dict[str, object]] = {}
    for source_name in ("RESEARCH_CANDIDATE", "LEADERSHIP_20D_BO"):
        subset = [
            t
            for t in unique_trades
            if str(t.get("setup_source") or "RESEARCH_CANDIDATE") == source_name
        ]
        if not subset:
            continue
        s_win, s_avg, s_net, s_pf = _summarize_r(subset)
        by_source[source_name] = {
            "unique_events_count": len(subset),
            "resolved_count": sum(
                1 for t in subset if t.get("status") in _RESOLVED_STATUSES
            ),
            "win_rate_percent": s_win,
            "average_r_return": s_avg,
            "net_average_r_return": s_net,
            "profit_factor": s_pf,
        }

    report: dict[str, object] = {
        "schema": REPORT_SCHEMA,
        "report_timestamp": _instant(now),
        "storage_root_sha256": _digest(str(storage_root)),
        "provider": provider,
        "total_tracked_trades": total,
        "active_trades_count": active,
        "invalidated_count": invalidated,
        "target_reached_count": target_reached,
        "expired_count": expired,
        "win_rate_percent": win_rate,
        "average_r_return": avg_r,
        "unique_events_count": len(unique_trades),
        "unique_active_count": sum(
            1 for t in unique_trades if t.get("status") == "ACTIVE"
        ),
        "unique_resolved_count": sum(
            1 for t in unique_trades if t.get("status") in _RESOLVED_STATUSES
        ),
        "unique_win_rate_percent": u_win_rate,
        "unique_average_r_return": u_avg_r,
        "unique_net_average_r_return": u_net_avg_r,
        "unique_profit_factor": u_pf,
        "by_source": by_source,
        "by_regime": _group_stats(unique_trades, "regime_actionability"),
        "by_setup_tier": _group_stats(unique_trades, "setup_tier"),
        "trades": trades,
        "runtime_code_identity_sha256": _runtime_identity(),
    }
    report["result_identity_sha256"] = _digest(report)
    return report


def format_tracking_table(report: dict[str, object]) -> str:
    """Format terminal ASCII tracking portfolio table."""
    total = report.get("total_tracked_trades", 0)
    active = report.get("active_trades_count", 0)
    target_reached = report.get("target_reached_count", 0)
    invalidated = report.get("invalidated_count", 0)
    expired = report.get("expired_count", 0)
    win_rate = report.get("win_rate_percent") or "N/A"
    avg_r = report.get("average_r_return") or "N/A"
    u_count = report.get("unique_events_count", total)
    u_win = report.get("unique_win_rate_percent") or "N/A"
    u_net = report.get("unique_net_average_r_return") or "N/A"
    u_pf = report.get("unique_profit_factor") or "N/A"
    ts = str(report.get("report_timestamp", ""))

    lines: list[str] = [
        "=" * 88,
        f"FORWARD PAPER OBSERVATION TRACKER (G11) — {ts}",
        "=" * 88,
        (
            f"Total: {total} (Unique Events: {u_count}) | Active: {active} | "
            f"Targets Reached: {target_reached} | Invalidated: {invalidated} | "
            f"Expired: {expired}"
        ),
        (
            f"Win Rate: {win_rate} | Avg Return: {avg_r} | "
            f"Unique Net (25bps): {u_win} win, {u_net} avg, PF {u_pf}"
        ),
        "-" * 88,
    ]

    trades = cast(list[dict[str, object]], report.get("trades", []))
    if not trades:
        lines.append("No paper trades currently registered in paper-observations-v1.")
        lines.append("-" * 88)
        return "\n".join(lines)

    lines.append(
        f"{'SYMBOL':<10} {'STATUS':<14} {'ENTRY DATE':<12} {'ENTRY':<10} {'STOP':<10} {'2R TARGET':<11} {'MAX R':<8} {'RETURN':<8} {'HELD':<6}"
    )
    lines.append("-" * 88)

    for t in trades:
        sym = str(t.get("symbol", ""))
        st = str(t.get("status", ""))
        entry_d = str(t.get("entry_session", ""))
        entry_p = f"INR {t.get('entry_price_inr', '')}"
        stop_p = f"INR {t.get('stop_reference_inr', '')}"
        tgt_2r = f"INR {t.get('target_2r_inr', '')}"
        max_r = str(t.get("max_r_reached", "0.0R"))
        ret_r = str(t.get("return_multiple_r") or "—")
        held = f"{t.get('sessions_held', 0)}d"

        lines.append(
            f"{sym:<10} {st:<14} {entry_d:<12} {entry_p:<10} {stop_p:<10} {tgt_2r:<11} {max_r:<8} {ret_r:<8} {held:<6}"
        )
    lines.append("-" * 88)

    return "\n".join(lines)
