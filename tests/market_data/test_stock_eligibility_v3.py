from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest
from test_current_stock_research import _NOW, _Clock
from test_setup_invalidation import _AnchoredPrices
from test_setup_screen import _service
from test_upstox_full_quote_v3 import _ISIN, _TOKEN, _payload

import swing_trading_ai_assistant.market_data.corporate_actions as corporate_actions_module
import swing_trading_ai_assistant.market_data.stock_eligibility_v3 as stock_eligibility_v3_module
from swing_trading_ai_assistant.market_data.bharatstock import (
    BharatStockClient,
    BharatStockDailyPrice,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from swing_trading_ai_assistant.market_data.corporate_actions import (
    UPSTOX_CORPORATE_ACTIONS_ADAPTER_RELEASE_V1,
    UPSTOX_CORPORATE_ACTIONS_SOURCE_V1,
    CorporateActionEventV1,
    CorporateActionKindV1,
    CorporateActionSnapshotV1,
)
from swing_trading_ai_assistant.market_data.credentials import AccessToken
from swing_trading_ai_assistant.market_data.http import HttpResponse
from swing_trading_ai_assistant.market_data.schedule_evidence import ScheduleSession
from swing_trading_ai_assistant.market_data.stock_eligibility_v3 import (
    _MAX_RESULT_BYTES,
    _canonical_bytes,
    _entry,
    _evaluate_stock_eligibility_from_admitted_record_v3,
    _finalize,
)
from swing_trading_ai_assistant.market_data.stock_observations import (
    record_stock_observation_v1,
)
from swing_trading_ai_assistant.market_data.upstox_full_quote_v3 import (
    UpstoxFullQuoteAuthenticationError,
    UpstoxFullQuoteAuthorizationError,
    UpstoxFullQuoteCorruptError,
    UpstoxFullQuoteProviderResponseError,
    UpstoxFullQuoteRateLimitedError,
    UpstoxFullQuoteUnavailableError,
    UpstoxFullQuoteV3,
    UpstoxFullQuoteV3Client,
)


class _Transport:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def get(self, _url: str, _headers: dict[str, str]) -> HttpResponse:
        return HttpResponse(200, self.payload)


class _SequencedTransport:
    def __init__(self, *responses: HttpResponse) -> None:
        self.responses = list(responses)
        self.urls: list[str] = []

    def get(self, url: str, _headers: dict[str, str]) -> HttpResponse:
        self.urls.append(url)
        return self.responses.pop(0)


class _Providers:
    def __init__(
        self,
        quote: UpstoxFullQuoteV3 | Exception,
        history: BharatStockHistory,
        actions: CorporateActionSnapshotV1,
    ) -> None:
        self.quote = quote
        self.history = history
        self.actions = actions
        self.calls: list[str] = []

    def get_quote(self, isin: str, symbol: str) -> UpstoxFullQuoteV3:
        self.calls.append(f"quote:{isin}:{symbol}")
        if isinstance(self.quote, Exception):
            raise self.quote
        return self.quote

    def get_history(self, _instrument: object, _end: date) -> BharatStockHistory:
        self.calls.append("history")
        return self.history

    def get_corporate_actions(self, isin: str) -> CorporateActionSnapshotV1:
        self.calls.append(f"actions:{isin}")
        return self.actions


def _structure_observation(
    root: Path,
    *,
    later: bool = False,
    close: int = 134,
    wick: int = 120,
):
    root.mkdir(mode=0o700, exist_ok=True)
    clock = _Clock()
    clock.value = _NOW + timedelta(days=int(later))
    return _service()(
        "RELIANCE",
        root,
        question="CURRENT_STRUCTURE",
        clock=clock,
        price_client=cast(
            BharatStockClient,
            _AnchoredPrices(clock.value, later=later, close=close, wick=wick),
        ),
    )


def _quote(
    session: date,
    *,
    timestamp: datetime | None = None,
    price: Decimal = Decimal("134"),
    lower_circuit_limit: Decimal | None = None,
    upper_circuit_limit: Decimal | None = None,
    best_bid: Decimal | None = None,
    best_ask: Decimal | None = None,
    quote_age: timedelta = timedelta(minutes=1),
) -> UpstoxFullQuoteV3:
    timestamp = (
        datetime.combine(session, datetime.min.time(), UTC)
        + timedelta(hours=9, minutes=59)
        if timestamp is None
        else timestamp
    )
    lower = (
        (Decimal("10") if price < Decimal("50") else Decimal("50"))
        if lower_circuit_limit is None
        else lower_circuit_limit
    )
    upper = (
        (Decimal("30") if price < Decimal("50") else Decimal("200"))
        if upper_circuit_limit is None
        else upper_circuit_limit
    )
    step = Decimal("0.05")
    bid = price - step if best_bid is None else best_bid
    ask = price + step if best_ask is None else best_ask
    depth = {
        "buy": [
            {
                "price": float(bid - step * index),
                "quantity": 5_000 - index,
                "orders": 1 + index,
            }
            for index in range(5)
        ],
        "sell": [
            {
                "price": float(ask + step * index),
                "quantity": 4_000 - index,
                "orders": 1 + index,
            }
            for index in range(5)
        ],
    }
    payload = _payload(
        timestamp=timestamp.astimezone().isoformat(),
        last_price=float(price),
        lower_circuit_limit=float(lower),
        upper_circuit_limit=float(upper),
        depth=depth,
    )
    for name, value in (
        ("last_price", price),
        ("lower_circuit_limit", lower),
        ("upper_circuit_limit", upper),
    ):
        rendered_float = f'"{name}":{float(value)}'.encode()
        rendered_decimal = f'"{name}":{format(value, "f")}'.encode()
        assert rendered_float in payload
        payload = payload.replace(rendered_float, rendered_decimal)
    client = UpstoxFullQuoteV3Client(
        _Transport(payload),
        clock=lambda: timestamp + quote_age,
    )
    return client.fetch(_ISIN, "RELIANCE", AccessToken(_TOKEN))


def _immediate_successor_session(root: Path, observation: object) -> ScheduleSession:
    context = stock_eligibility_v3_module._admit_observation(  # pyright: ignore[reportPrivateUsage]
        observation
    )
    assert context is not None
    schedule = stock_eligibility_v3_module._resolve_retained_schedule(  # pyright: ignore[reportPrivateUsage]
        root, context
    )
    assert schedule is not None
    successor = next(
        (
            session
            for session in schedule.sessions
            if session.trade_date > context.latest_completed_session
        ),
        None,
    )
    assert successor is not None
    return successor


def _history(
    observation: object,
    *,
    row_count: int = 252,
    volume: int = 200_000,
    end_override: date | None = None,
) -> BharatStockHistory:
    packet = observation.packet
    assert packet is not None
    mapping = packet.mapping_projection.members[0]
    source = packet.source("MARKET_STRUCTURE")
    assert source is not None
    end = source.admitted_sessions[-1] if end_override is None else end_override
    rows = tuple(
        BharatStockDailyPrice(
            end - timedelta(days=row_count - 1 - index),
            Decimal("100"),
            Decimal("101"),
            Decimal("99"),
            Decimal("100"),
            volume,
            None,
            None,
        )
        for index in range(row_count)
    )
    return BharatStockHistory(
        mapping.instrument,
        rows,
        _NOW,
        ("a" * 64, "b" * 64),
        2,
    )


def _actions(
    observation: object,
    *,
    events: tuple[CorporateActionEventV1, ...] = (),
    retrieved_at: datetime = _NOW,
) -> CorporateActionSnapshotV1:
    packet = observation.packet
    assert packet is not None
    mapping = packet.mapping_projection.members[0]
    return CorporateActionSnapshotV1(
        1,
        mapping.isin,
        UPSTOX_CORPORATE_ACTIONS_SOURCE_V1,
        UPSTOX_CORPORATE_ACTIONS_ADAPTER_RELEASE_V1,
        retrieved_at,
        events,
    )


def _dividend_at(session: date) -> CorporateActionEventV1:
    announced_at = datetime.combine(
        session - timedelta(days=1), datetime.min.time(), UTC
    )
    digest = corporate_actions_module._event_digest_fields(  # pyright: ignore[reportPrivateUsage]
        CorporateActionKindV1.DIVIDEND,
        announced_at,
        session,
        None,
        "1",
        None,
        None,
    )
    return CorporateActionEventV1(
        digest,
        CorporateActionKindV1.DIVIDEND,
        announced_at,
        session,
        None,
        "1",
        None,
        None,
    )


def test_v3_eligibility_automatically_passes_bounded_safety_gates(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    packet = observation.packet
    assert packet is not None
    source = packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["schema"] == "stock-eligibility@v3"
    assert result["status"] == "ELIGIBLE"
    assert result["symbol"] == "RELIANCE"
    assert providers.calls == [
        f"quote:{packet.mapping_projection.members[0].isin}:RELIANCE",
        "history",
        f"actions:{packet.mapping_projection.members[0].isin}",
    ]
    assert [entry["outcome"] for entry in result["explanation_ledger"]] == [
        "PASS",
        "PASS",
        "PASS",
        "PASS",
        "PASS",
        "PASS",
        "PASS",
        "PASS",
    ]
    assert result["verified_evidence"]["history_session_count"] == 252
    assert result["verified_evidence"]["median_turnover_inr"] == "20000000"
    assert len(result["result_identity_sha256"]) == 64


def test_v3_eligibility_accepts_fresh_quote_in_immediate_open_successor_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A market-hours capture ends yesterday; today's open quote must remain usable."""
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    successor = _immediate_successor_session(tmp_path, observation)
    assert successor.trade_date > source.admitted_sessions[-1]
    providers = _Providers(
        _quote(
            successor.trade_date,
            timestamp=successor.open_at + timedelta(minutes=45),
        ),
        _history(observation),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    result = stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
        tmp_path, handle
    )

    assert result["status"] == "ELIGIBLE"
    assert providers.calls == [
        "quote:INE002A01018:RELIANCE",
        "history",
        "actions:INE002A01018",
    ]


@pytest.mark.parametrize("boundary", ("before_open", "at_close"))
def test_v3_eligibility_accepts_quote_outside_immediate_open_successor_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    successor = _immediate_successor_session(tmp_path, observation)
    timestamp = (
        successor.open_at - timedelta(minutes=1)
        if boundary == "before_open"
        else successor.close_at
    )
    providers = _Providers(
        _quote(successor.trade_date, timestamp=timestamp),
        _history(observation),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    result = stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
        tmp_path, handle
    )

    assert result["status"] == "ELIGIBLE"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    integrity = ledger["CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY"]
    assert integrity["outcome"] == "PASS"
    assert providers.calls == [
        "quote:INE002A01018:RELIANCE",
        "history",
        "actions:INE002A01018",
    ]


def test_v3_eligibility_accepts_closed_market_quote_with_cleared_order_book(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    successor = _immediate_successor_session(tmp_path, observation)
    timestamp = successor.close_at + timedelta(minutes=10)
    cleared_depth = {
        "buy": [{"price": 0.0, "quantity": 0, "orders": 0}],
        "sell": [{"price": 0.0, "quantity": 0, "orders": 0}],
    }
    payload = _payload(
        timestamp=timestamp.astimezone().isoformat(),
        last_price=102.0,
        lower_circuit_limit=81.6,
        upper_circuit_limit=122.4,
        depth=cleared_depth,
        total_buy_quantity=0,
        total_sell_quantity=0,
    )
    quote = UpstoxFullQuoteV3Client(
        _Transport(payload),
        clock=lambda: timestamp + timedelta(minutes=1),
    ).fetch(_ISIN, "RELIANCE", AccessToken(_TOKEN))

    providers = _Providers(
        quote,
        _history(observation),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    result = stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
        tmp_path, handle
    )

    assert result["status"] == "ELIGIBLE"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    book = ledger["CURRENT_BOOK_LIQUIDITY"]
    assert book["outcome"] == "PASS"
    assert book["reason_code"] == "CURRENT_BOOK_CLOSED_MARKET_ALIGNED"


def test_v3_eligibility_stops_before_provider_when_retained_schedule_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    schedule_path = (
        tmp_path
        / "calendar-schedules"
        / "sha256"
        / f"{source.schedule_evidence_sha256}.json"
    )
    schedule_path.unlink()
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(observation),
        _actions(observation),
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "_LiveProviders",
        lambda *, clock: providers,
    )

    result = stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
        tmp_path, handle
    )

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    identity = ledger["CANONICAL_NSE_EQUITY_IDENTITY"]
    assert identity["outcome"] == "UNKNOWN"
    assert identity["reason_code"] == "CURRENT_STRUCTURE_SCHEDULE_EVIDENCE_UNAVAILABLE"
    assert ledger["CURRENT_UPSTOX_QUOTE_BINDING"]["outcome"] == "NOT_EVALUATED"
    assert providers.calls == []


def test_v3_eligibility_proves_low_price_ineligible_without_later_effects(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    packet = observation.packet
    assert packet is not None
    source = packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1], price=Decimal("19")),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "INELIGIBLE"
    assert providers.calls == [
        f"quote:{packet.mapping_projection.members[0].isin}:RELIANCE"
    ]
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["LOW_PRICE_AND_CIRCUIT_DISTANCE"]["outcome"] == "FAIL"
    assert ledger["PROVIDER_OBSERVABLE_HISTORY"]["outcome"] == "NOT_EVALUATED"


@pytest.mark.parametrize(
    ("failure", "reason_code"),
    (
        (
            UpstoxFullQuoteAuthenticationError("private provider detail"),
            "UPSTOX_QUOTE_AUTHENTICATION_FAILED",
        ),
        (
            UpstoxFullQuoteAuthorizationError("private provider detail"),
            "UPSTOX_QUOTE_AUTHORIZATION_FAILED",
        ),
        (
            UpstoxFullQuoteRateLimitedError("private provider detail"),
            "UPSTOX_QUOTE_RATE_LIMITED",
        ),
        (
            UpstoxFullQuoteProviderResponseError("private provider detail"),
            "UPSTOX_QUOTE_PROVIDER_RESPONSE_INVALID",
        ),
        (
            UpstoxFullQuoteCorruptError("private provider detail"),
            "UPSTOX_QUOTE_IDENTITY_OR_SCHEMA_INVALID",
        ),
        (
            UpstoxFullQuoteUnavailableError("private provider detail"),
            "UPSTOX_QUOTE_UNAVAILABLE",
        ),
        (RuntimeError("private provider detail"), "UPSTOX_QUOTE_UNAVAILABLE"),
    ),
)
def test_v3_eligibility_preserves_safe_quote_failure_classification(
    tmp_path: Path, failure: Exception, reason_code: str
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    providers = _Providers(
        failure,
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "UNKNOWN"
    assert providers.calls == [
        f"quote:{observation.packet.mapping_projection.members[0].isin}:RELIANCE"
    ]
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["CURRENT_UPSTOX_QUOTE_BINDING"]["outcome"] == "UNKNOWN"
    assert ledger["CURRENT_UPSTOX_QUOTE_BINDING"]["reason_code"] == reason_code
    assert "private provider detail" not in str(result)
    assert _TOKEN not in str(result)


@pytest.mark.parametrize(
    "malformed_decimal",
    (b"1e-999999999", b"1e" + b"9" * 500, b"1." + b"1" * 511),
)
def test_v3_public_sdk_closes_malformed_bharatstock_decimal_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, malformed_decimal: bytes
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    packet = observation.packet
    assert packet is not None
    mapping = packet.mapping_projection.members[0]
    source = packet.source("MARKET_STRUCTURE")
    assert source is not None
    end = source.admitted_sessions[-1]
    rows = [
        {
            "trade_date": (end - timedelta(days=index)).isoformat(),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 200_000,
            "adjusted_close": None,
            "adjustment_factor": None,
        }
        for index in range(252)
    ]
    history_body = json.dumps(
        {
            "data": rows,
            "pagination": {
                "page": 1,
                "page_size": 1000,
                "total_items": len(rows),
                "total_pages": 1,
            },
        },
        separators=(",", ":"),
    ).encode()
    for field, ordinary in (
        ("open", b"100.0"),
        ("high", b"101.0"),
        ("low", b"99.0"),
        ("close", b"100.0"),
    ):
        history_body = history_body.replace(
            f'"{field}":'.encode() + ordinary,
            f'"{field}":'.encode() + malformed_decimal,
            1,
        )
    transport = _SequencedTransport(
        HttpResponse(
            200,
            json.dumps(
                {
                    "isin": mapping.isin,
                    "exchange": mapping.exchange,
                    "symbol": mapping.effective_symbol,
                },
                separators=(",", ":"),
            ).encode(),
        ),
        HttpResponse(200, history_body),
    )
    history_client = BharatStockClient(api_key="synthetic-key", transport=transport)
    quote = _quote(end)

    class _StaticQuoteClient:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def fetch(
            self, _isin: str, _symbol: str, _token: AccessToken
        ) -> UpstoxFullQuoteV3:
            return quote

    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "synthetic-upstox-token")
    monkeypatch.setattr(
        stock_eligibility_v3_module, "UpstoxFullQuoteV3Client", _StaticQuoteClient
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module, "BharatStockClient", lambda: history_client
    )

    result = stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
        tmp_path, handle
    )

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["PROVIDER_OBSERVABLE_HISTORY"]["reason_code"] == (
        "BHARATSTOCK_HISTORY_UNAVAILABLE"
    )
    assert ledger["SUPPORTED_CORPORATE_ACTION_BLACKOUT"]["outcome"] == "NOT_EVALUATED"
    assert history_client.requests_used == 2
    assert len(transport.urls) == 2


def test_v3_public_sdk_closes_oversized_upstox_integer_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    oversized = b"9" * 70_000
    payload = _payload()
    payload = payload.replace(
        b'"total_buy_quantity":15000', b'"total_buy_quantity":' + oversized
    )
    payload = payload.replace(
        b'"total_sell_quantity":12000', b'"total_sell_quantity":' + oversized
    )

    class _OversizedQuoteClient:
        def __init__(
            self, _transport: object, *, clock: Callable[[], datetime]
        ) -> None:
            self._client = UpstoxFullQuoteV3Client(_Transport(payload), clock=clock)

        def fetch(
            self, isin: str, symbol: str, token: AccessToken
        ) -> UpstoxFullQuoteV3:
            return self._client.fetch(isin, symbol, token)

    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "synthetic-upstox-token")
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "UpstoxFullQuoteV3Client",
        _OversizedQuoteClient,
    )
    prior_limit = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(0)
        result = stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
            tmp_path, handle
        )
    finally:
        sys.set_int_max_str_digits(prior_limit)

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["CURRENT_UPSTOX_QUOTE_BINDING"]["reason_code"] == (
        "UPSTOX_QUOTE_IDENTITY_OR_SCHEMA_INVALID"
    )
    assert ledger["PROVIDER_OBSERVABLE_HISTORY"]["outcome"] == "NOT_EVALUATED"


def test_v3_eligibility_treats_tampered_provider_projection_as_unknown(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    quote = _quote(source.admitted_sessions[-1])
    object.__setattr__(quote, "quote_identity_sha256", "0" * 64)
    providers = _Providers(quote, _history(observation), _actions(observation))

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "UNKNOWN"
    assert providers.calls == ["quote:INE002A01018:RELIANCE"]
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["CURRENT_UPSTOX_QUOTE_BINDING"]["reason_code"] == (
        "UPSTOX_QUOTE_IDENTITY_OR_SCHEMA_INVALID"
    )


@pytest.mark.parametrize(
    ("volume", "expected_status", "expected_outcome", "expected_calls"),
    (
        (100_000, "ELIGIBLE", "PASS", 3),
        (99_999, "INELIGIBLE", "FAIL", 2),
    ),
)
def test_v3_eligibility_turnover_threshold_is_exact_and_stops_later_effects(
    tmp_path: Path,
    volume: int,
    expected_status: str,
    expected_outcome: str,
    expected_calls: int,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(observation, volume=volume),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["ROLLING_CASH_TURNOVER"]["outcome"] == expected_outcome
    assert ledger["ROLLING_CASH_TURNOVER"]["derived_measurements"] == {
        "history_session_count": 252,
        "turnover_window_sessions": 20,
        "median_turnover_inr": str(volume * 100),
        "minimum_median_turnover_inr": "10000000",
        "median_turnover_meets_minimum": expected_status == "ELIGIBLE",
    }
    assert len(providers.calls) == expected_calls
    assert ledger["SUPPORTED_CORPORATE_ACTION_BLACKOUT"]["outcome"] == (
        "PASS" if expected_status == "ELIGIBLE" else "NOT_EVALUATED"
    )


def test_v3_eligibility_rejects_misaligned_history_without_action_read(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(
            observation, end_override=source.admitted_sessions[-1] - timedelta(days=1)
        ),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["PROVIDER_OBSERVABLE_HISTORY"]["reason_code"] == (
        "BHARATSTOCK_HISTORY_INSUFFICIENT_OR_MISALIGNED"
    )
    assert ledger["SUPPORTED_CORPORATE_ACTION_BLACKOUT"]["outcome"] == "NOT_EVALUATED"
    assert providers.calls == ["quote:INE002A01018:RELIANCE", "history"]


def test_v3_eligibility_rejects_supported_action_inside_blackout_window(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(observation),
        _actions(observation, events=(_dividend_at(source.admitted_sessions[-1]),)),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "INELIGIBLE"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    action = ledger["SUPPORTED_CORPORATE_ACTION_BLACKOUT"]
    assert action["outcome"] == "FAIL"
    assert action["derived_measurements"]["blackout_event"]["kind"] == "DIVIDEND"


@pytest.mark.parametrize(
    ("row_count", "expected_status", "expected_outcome", "expected_calls"),
    (
        (252, "ELIGIBLE", "PASS", 3),
        (251, "UNKNOWN", "UNKNOWN", 2),
    ),
)
def test_v3_eligibility_enforces_exact_history_session_boundary(
    tmp_path: Path,
    row_count: int,
    expected_status: str,
    expected_outcome: str,
    expected_calls: int,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(observation, row_count=row_count),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["PROVIDER_OBSERVABLE_HISTORY"]["outcome"] == expected_outcome
    assert len(providers.calls) == expected_calls


@pytest.mark.parametrize(
    ("price", "expected_status", "expected_outcome"),
    (
        (Decimal("20"), "ELIGIBLE", "PASS"),
        (Decimal("19.99"), "INELIGIBLE", "FAIL"),
    ),
)
def test_v3_eligibility_enforces_exact_price_floor(
    tmp_path: Path,
    price: Decimal,
    expected_status: str,
    expected_outcome: str,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1], price=price),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["LOW_PRICE_AND_CIRCUIT_DISTANCE"]["outcome"] == expected_outcome
    assert len(providers.calls) == (3 if expected_status == "ELIGIBLE" else 1)


@pytest.mark.parametrize(
    ("lower", "upper", "expected_status", "expected_outcome"),
    (
        (Decimal("98"), Decimal("102"), "ELIGIBLE", "PASS"),
        (
            Decimal("98.00000000000000000000000000001"),
            Decimal("102"),
            "INELIGIBLE",
            "FAIL",
        ),
        (Decimal("98.01"), Decimal("102"), "INELIGIBLE", "FAIL"),
    ),
)
def test_v3_eligibility_enforces_exact_circuit_distance(
    tmp_path: Path,
    lower: Decimal,
    upper: Decimal,
    expected_status: str,
    expected_outcome: str,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(
            source.admitted_sessions[-1],
            price=Decimal("100"),
            lower_circuit_limit=lower,
            upper_circuit_limit=upper,
        ),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    entry = ledger["LOW_PRICE_AND_CIRCUIT_DISTANCE"]
    assert entry["outcome"] == expected_outcome
    if lower == Decimal("98.00000000000000000000000000001"):
        assert entry["reason_code"] == "LOWER_CIRCUIT_DISTANCE_BELOW_SAFETY_POLICY"
        assert (
            entry["derived_measurements"]["lower_circuit_distance_meets_minimum"]
            is False
        )
    assert len(providers.calls) == (3 if expected_status == "ELIGIBLE" else 1)


@pytest.mark.parametrize(
    ("upper", "expected_status", "expected_outcome", "expected_meets_minimum"),
    (
        (Decimal("102"), "ELIGIBLE", "PASS", True),
        (Decimal("101"), "INELIGIBLE", "FAIL", False),
    ),
)
def test_v3_eligibility_reports_upper_circuit_distance_truthfully(
    tmp_path: Path,
    upper: Decimal,
    expected_status: str,
    expected_outcome: str,
    expected_meets_minimum: bool,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(
            source.admitted_sessions[-1],
            price=Decimal("100"),
            lower_circuit_limit=Decimal("98"),
            upper_circuit_limit=upper,
        ),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    entry = ledger["LOW_PRICE_AND_CIRCUIT_DISTANCE"]
    assert entry["outcome"] == expected_outcome
    assert (
        entry["derived_measurements"]["upper_circuit_distance_meets_minimum"]
        is expected_meets_minimum
    )
    assert len(providers.calls) == (3 if expected_status == "ELIGIBLE" else 1)


@pytest.mark.parametrize(
    ("best_bid", "best_ask", "expected_status", "expected_outcome"),
    (
        (Decimal("99"), Decimal("101"), "ELIGIBLE", "PASS"),
        (Decimal("98.99"), Decimal("101.01"), "INELIGIBLE", "FAIL"),
    ),
)
def test_v3_eligibility_enforces_exact_relative_spread(
    tmp_path: Path,
    best_bid: Decimal,
    best_ask: Decimal,
    expected_status: str,
    expected_outcome: str,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(
            source.admitted_sessions[-1],
            price=Decimal("100"),
            best_bid=best_bid,
            best_ask=best_ask,
        ),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    entry = ledger["CURRENT_BOOK_LIQUIDITY"]
    assert entry["outcome"] == expected_outcome
    if expected_status == "INELIGIBLE":
        assert (
            entry["reason_code"] == "CURRENT_BOOK_RELATIVE_SPREAD_EXCEEDS_SAFETY_POLICY"
        )
        assert entry["derived_measurements"]["relative_spread_meets_maximum"] is False
    assert len(providers.calls) == (3 if expected_status == "ELIGIBLE" else 1)


@pytest.mark.parametrize(
    ("quote_age", "expected_status", "expected_outcome"),
    (
        (timedelta(minutes=15), "ELIGIBLE", "PASS"),
        (timedelta(minutes=15, seconds=1), "UNKNOWN", "UNKNOWN"),
        (timedelta(seconds=-0.349), "ELIGIBLE", "PASS"),
        (timedelta(minutes=-2), "ELIGIBLE", "PASS"),
        (timedelta(minutes=-2, seconds=-1), "UNKNOWN", "UNKNOWN"),
    ),
)
def test_v3_eligibility_enforces_exact_quote_freshness_boundary(
    tmp_path: Path,
    quote_age: timedelta,
    expected_status: str,
    expected_outcome: str,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(
            source.admitted_sessions[-1],
            timestamp=datetime.combine(
                source.admitted_sessions[-1], datetime.min.time(), UTC
            )
            + timedelta(hours=9),
            quote_age=quote_age,
        ),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY"]["outcome"] == (
        expected_outcome
    )
    assert len(providers.calls) == (3 if expected_status == "ELIGIBLE" else 1)


@pytest.mark.parametrize(
    ("days_after", "expected_status", "expected_outcome"),
    (
        (7, "INELIGIBLE", "FAIL"),
        (8, "ELIGIBLE", "PASS"),
    ),
)
def test_v3_eligibility_enforces_exact_corporate_action_blackout_boundary(
    tmp_path: Path,
    days_after: int,
    expected_status: str,
    expected_outcome: str,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    action_session = source.admitted_sessions[-1] + timedelta(days=days_after)
    providers = _Providers(
        _quote(source.admitted_sessions[-1]),
        _history(observation),
        _actions(
            observation,
            events=(_dividend_at(action_session),),
            retrieved_at=datetime.combine(
                action_session + timedelta(days=1), datetime.min.time(), UTC
            ),
        ),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == expected_status
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert ledger["SUPPORTED_CORPORATE_ACTION_BLACKOUT"]["outcome"] == (
        expected_outcome
    )


def test_v3_eligibility_output_limit_accepts_exact_bound_and_rejects_one_more() -> None:
    def finalize(explanation: str) -> dict[str, object]:
        return _finalize(
            status="UNKNOWN",
            symbol="RELIANCE",
            observation_identity_sha256="a" * 64,
            runtime="b" * 64,
            ledger=[
                _entry(
                    "CANONICAL_NSE_EQUITY_IDENTITY",
                    "UNKNOWN",
                    "TEST_BOUNDARY",
                    explanation,
                )
            ],
            verified_evidence=None,
        )

    baseline = finalize("")
    remaining = _MAX_RESULT_BYTES - len(_canonical_bytes(baseline))
    at_limit = finalize("x" * remaining)

    assert len(_canonical_bytes(at_limit)) == _MAX_RESULT_BYTES
    with pytest.raises(ValueError, match="result exceeds output limit"):
        finalize("x" * (remaining + 1))


def _retain_schedule(
    root: Path,
    start: date,
    end: date,
    sessions: tuple[date, ...],
) -> None:
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    session_dates = set(sessions)
    closures = [
        {
            "reason": "COMPOSED_WEEKEND_POLICY",
            "trade_date": date.fromordinal(ordinal).isoformat(),
        }
        for ordinal in range(start.toordinal(), end.toordinal() + 1)
        if date.fromordinal(ordinal) not in session_dates
    ]
    raw = json.dumps(
        {
            "as_of": "2026-10-23T00:00:00Z",
            "closures": closures,
            "covered_from": start.isoformat(),
            "covered_to": end.isoformat(),
            "schema_version": 3,
            "sessions": [{"trade_date": session.isoformat()} for session in sessions],
            "source": "nse-upstox-composed-calendar",
            "source_release": "composed-calendar@v1=" + "a" * 64,
            "timezone": "Asia/Kolkata",
        }
    ).encode()
    (directory / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)


def test_live_providers_use_the_nse_history_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = date(2026, 10, 23)
    start = end - timedelta(days=419)
    _retain_schedule(tmp_path, start, end, (end,))
    seen: dict[str, object] = {}
    calls: list[tuple[object, date, date]] = []

    def history(instrument: BharatStockInstrument) -> BharatStockHistory:
        row = BharatStockDailyPrice(
            end,
            Decimal("100"),
            Decimal("102"),
            Decimal("99"),
            Decimal("101"),
            1000,
            Decimal("101"),
            Decimal("1"),
        )
        return BharatStockHistory(
            instrument,
            (row,),
            datetime(2026, 10, 23, tzinfo=UTC),
            ("a" * 64, "b" * 64),
            2,
        )

    class FakeNseClient:
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)

        def history(
            self,
            instrument,  # noqa: ANN001
            start,  # noqa: ANN001
            end,  # noqa: ANN001
        ):
            calls.append((instrument, start, end))
            return history(instrument)

    monkeypatch.setattr(stock_eligibility_v3_module, "NseCaptureClient", FakeNseClient)
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        storage_root=tmp_path,
        provider="nse-bhavcopy",
    )
    instrument = BharatStockInstrument("INE002A01018", "NSE", "RELIANCE")
    result = providers.get_history(instrument, end)

    assert result.instrument == instrument
    assert seen["storage_root"] == tmp_path
    assert "sessions" not in seen
    assert callable(seen["request_gate"])
    assert calls[0][0] == instrument
    assert calls[0][2] == end


def test_live_providers_reject_nse_without_a_storage_root() -> None:
    with pytest.raises(ValueError, match="storage root required"):
        stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
            clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
            provider="nse-bhavcopy",
        )


def test_history_valid_accepts_multi_source_nse_history() -> None:
    instrument = BharatStockInstrument("INE002A01018", "NSE", "RELIANCE")
    end = date(2026, 12, 9)
    rows = tuple(
        BharatStockDailyPrice(
            date(2026, 11, 9) + timedelta(days=index),
            Decimal("100"),
            Decimal("101"),
            Decimal("99"),
            Decimal("100.5"),
            1000,
            None,
            None,
        )
        for index in range(31)
    )
    history = BharatStockHistory(
        instrument,
        rows,
        datetime(2026, 12, 10, tzinfo=UTC),
        tuple(f"{index:064x}" for index in range(1, 32)),
        31,
    )
    context = stock_eligibility_v3_module._AdmittedObservation(  # pyright: ignore[reportPrivateUsage]
        symbol="RELIANCE",
        isin="INE002A01018",
        instrument=instrument,
        latest_completed_session=end,
        mapping_identity_sha256="a" * 64,
        structure_source_identity_sha256="b" * 64,
        capture_revision_identity_sha256="c" * 64,
        schedule_evidence_sha256="d" * 64,
        schedule_source="nse-upstox-composed-calendar",
        schedule_source_release="composed-calendar@v1=" + "e" * 64,
        schedule_identity_sha256="f" * 64,
        provider="nse-bhavcopy",
    )

    assert (
        stock_eligibility_v3_module._history_valid(history, context)  # pyright: ignore[reportPrivateUsage]
        is history
    )


def test_live_providers_reject_a_missing_recent_nse_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = date(2026, 10, 23)
    start = end - timedelta(days=419)
    previous = end - timedelta(days=1)
    _retain_schedule(tmp_path, start, end, (previous, end))

    class FakeNseClient:
        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def history(self, instrument, start, end):  # noqa: ANN001
            del start, end
            row = BharatStockDailyPrice(
                previous,
                Decimal("100"),
                Decimal("102"),
                Decimal("99"),
                Decimal("101"),
                1000,
                Decimal("101"),
                Decimal("1"),
            )
            return BharatStockHistory(
                instrument,
                (row,),
                datetime(2026, 10, 23, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    monkeypatch.setattr(stock_eligibility_v3_module, "NseCaptureClient", FakeNseClient)
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        storage_root=tmp_path,
        provider="nse-bhavcopy",
    )
    with pytest.raises(BharatStockError) as error:
        providers.get_history(
            BharatStockInstrument("INE002A01018", "NSE", "RELIANCE"), end
        )
    assert error.value.category == "HISTORY_INCOMPLETE"
    assert error.value.member_local is False


def test_live_providers_allow_an_older_gap_outside_the_recent_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = date(2026, 10, 23)
    start = end - timedelta(days=419)
    previous = end - timedelta(days=1)
    older = end - timedelta(days=60)
    _retain_schedule(tmp_path, start, end, (older, previous, end))

    class FakeNseClient:
        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def history(self, instrument, start, end):  # noqa: ANN001
            del start
            rows = tuple(
                BharatStockDailyPrice(
                    session,
                    Decimal("100"),
                    Decimal("102"),
                    Decimal("99"),
                    Decimal("101"),
                    1000,
                    Decimal("101"),
                    Decimal("1"),
                )
                for session in (previous, end)
            )
            return BharatStockHistory(
                instrument,
                rows,
                datetime(2026, 10, 23, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    monkeypatch.setattr(stock_eligibility_v3_module, "NseCaptureClient", FakeNseClient)
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        storage_root=tmp_path,
        provider="nse-bhavcopy",
    )
    result = providers.get_history(
        BharatStockInstrument("INE002A01018", "NSE", "RELIANCE"), end
    )
    assert result.rows[-1].session == end


def test_live_providers_reject_an_unknown_provider() -> None:
    with pytest.raises(ValueError, match="unsupported provider"):
        stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
            clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
            provider="upstox",
        )


def test_live_providers_require_a_recent_schedule_for_nse_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = date(2026, 10, 23)

    class FakeNseClient:
        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def history(self, instrument, start, end):  # noqa: ANN001
            del start
            row = BharatStockDailyPrice(
                end,
                Decimal("100"),
                Decimal("102"),
                Decimal("99"),
                Decimal("101"),
                1000,
                Decimal("101"),
                Decimal("1"),
            )
            return BharatStockHistory(
                instrument,
                (row,),
                datetime(2026, 10, 23, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    monkeypatch.setattr(stock_eligibility_v3_module, "NseCaptureClient", FakeNseClient)
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        storage_root=tmp_path,
        provider="nse-bhavcopy",
    )
    with pytest.raises(BharatStockError) as error:
        providers.get_history(
            BharatStockInstrument("INE002A01018", "NSE", "RELIANCE"), end
        )
    assert error.value.category == "HISTORY_INCOMPLETE"


def test_live_providers_reuse_the_bharatstock_history_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = date(2026, 10, 23)
    instrument = BharatStockInstrument("INE002A01018", "NSE", "RELIANCE")
    calls: list[object] = []

    class FakeBharatClient:
        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def history(self, member, start, end):  # noqa: ANN001
            calls.append(member)
            row = BharatStockDailyPrice(
                end,
                Decimal("100"),
                Decimal("102"),
                Decimal("99"),
                Decimal("101"),
                1000,
                Decimal("101"),
                Decimal("1"),
            )
            return BharatStockHistory(
                member,
                (row,),
                datetime(2026, 10, 23, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    monkeypatch.setattr(
        stock_eligibility_v3_module, "BharatStockClient", FakeBharatClient
    )
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        provider="bharatstock",
    )

    first = providers.get_history(instrument, end)
    second = providers.get_history(instrument, end)

    assert first.rows[-1].session == end
    assert second.rows[-1].session == end
    assert calls == [instrument, instrument]


def test_live_providers_reuse_quote_and_action_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quote = object()
    actions = object()
    constructed: list[str] = []

    class FakeTokenProvider:
        def get_access_token(self) -> str:
            return "token"

    class FakeQuoteClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            constructed.append("quote")

        def fetch(self, isin: str, symbol: str, token: str) -> object:
            assert token
            return (quote, isin, symbol)

    class FakeActionsClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            constructed.append("actions")

        def fetch_strict_with_access_token(self, isin: str, token: str) -> object:
            assert token
            return (actions, isin)

    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "EnvironmentAccessTokenProvider",
        FakeTokenProvider,
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module, "UpstoxFullQuoteV3Client", FakeQuoteClient
    )
    monkeypatch.setattr(
        stock_eligibility_v3_module,
        "UpstoxCorporateActionsClientV1",
        FakeActionsClient,
    )
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        provider="bharatstock",
    )

    first_quote = providers.get_quote("INE002A01018", "RELIANCE")
    second_quote = providers.get_quote("INE002A01018", "RELIANCE")
    first_actions = providers.get_corporate_actions("INE002A01018")
    second_actions = providers.get_corporate_actions("INE002A01018")

    assert first_quote == second_quote == (quote, "INE002A01018", "RELIANCE")
    assert first_actions == second_actions == (actions, "INE002A01018")
    assert constructed == ["quote", "actions"]


def test_live_providers_reject_an_extra_recent_nse_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    end = date(2026, 10, 23)
    start = end - timedelta(days=419)
    previous = end - timedelta(days=1)
    extra = end - timedelta(days=2)
    _retain_schedule(tmp_path, start, end, (previous, end))

    class FakeNseClient:
        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def history(self, instrument, start, end):  # noqa: ANN001
            del start
            rows = tuple(
                BharatStockDailyPrice(
                    session,
                    Decimal("100"),
                    Decimal("102"),
                    Decimal("99"),
                    Decimal("101"),
                    1000,
                    Decimal("101"),
                    Decimal("1"),
                )
                for session in (extra, previous, end)
            )
            return BharatStockHistory(
                instrument,
                rows,
                datetime(2026, 10, 23, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    monkeypatch.setattr(stock_eligibility_v3_module, "NseCaptureClient", FakeNseClient)
    providers = stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
        clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
        storage_root=tmp_path,
        provider="nse-bhavcopy",
    )
    with pytest.raises(BharatStockError) as error:
        providers.get_history(
            BharatStockInstrument("INE002A01018", "NSE", "RELIANCE"), end
        )
    assert error.value.category == "HISTORY_INCOMPLETE"


def test_v3_eligibility_rejects_a_provider_mismatch(tmp_path: Path) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)

    with pytest.raises(ValueError, match="provider does not match"):
        stock_eligibility_v3_module.evaluate_stock_eligibility_from_record_v3(
            tmp_path, handle, provider="nse-bhavcopy"
        )


def test_live_providers_require_an_owner_private_nse_root(tmp_path: Path) -> None:
    untrusted = tmp_path / "untrusted"
    untrusted.mkdir()
    untrusted.chmod(0o777)

    with pytest.raises(ValueError, match="owner-private"):
        stock_eligibility_v3_module._LiveProviders(  # pyright: ignore[reportPrivateUsage]
            clock=lambda: datetime(2026, 10, 23, tzinfo=UTC),
            storage_root=untrusted,
            provider="nse-bhavcopy",
        )


def test_v3_eligibility_accepts_an_official_close_aligned_after_close_quote(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1], quote_age=timedelta(hours=2)),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "ELIGIBLE"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    entry = ledger["CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY"]
    assert entry["outcome"] == "PASS"
    assert entry["derived_measurements"]["quote_freshness_policy"] == (
        "OFFICIAL_CLOSE_ALIGNED"
    )


def test_v3_eligibility_rejects_a_quote_far_from_the_official_close(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    session = source.admitted_sessions[-1]
    close = datetime.combine(session, datetime.min.time(), UTC) + timedelta(hours=10)
    providers = _Providers(
        _quote(
            session,
            timestamp=close + timedelta(minutes=20),
            quote_age=timedelta(hours=2),
        ),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    entry = ledger["CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY"]
    assert entry["outcome"] == "UNKNOWN"
    assert entry["reason_code"] == "QUOTE_TIMESTAMP_OUTSIDE_FRESHNESS_WINDOW"
    assert entry["derived_measurements"]["quote_close_age_seconds"] == 1200


def test_v3_eligibility_rejects_a_future_dated_after_close_quote(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    session = source.admitted_sessions[-1]
    close = datetime.combine(session, datetime.min.time(), UTC) + timedelta(hours=10)
    providers = _Providers(
        _quote(
            session,
            timestamp=close + timedelta(minutes=10),
            quote_age=timedelta(minutes=-9),
        ),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert (
        ledger["CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY"]["reason_code"]
        == "QUOTE_TIMESTAMP_OUTSIDE_FRESHNESS_WINDOW"
    )


def test_v3_eligibility_rejects_an_arbitrarily_stale_after_close_quote(
    tmp_path: Path,
) -> None:
    observation = _structure_observation(tmp_path)
    handle = record_stock_observation_v1(tmp_path, observation)
    source = observation.packet.source("MARKET_STRUCTURE")
    assert source is not None
    providers = _Providers(
        _quote(source.admitted_sessions[-1], quote_age=timedelta(days=365)),
        _history(observation),
        _actions(observation),
    )

    result = _evaluate_stock_eligibility_from_admitted_record_v3(
        observation,
        handle,
        storage_root=tmp_path,
        providers=providers,
        clock=lambda: _NOW,
    )

    assert result["status"] == "UNKNOWN"
    ledger = {entry["rule_id"]: entry for entry in result["explanation_ledger"]}
    assert (
        ledger["CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY"]["reason_code"]
        == "QUOTE_TIMESTAMP_OUTSIDE_FRESHNESS_WINDOW"
    )


def test_history_reason_labels_follow_the_provider() -> None:
    module = stock_eligibility_v3_module
    assert (
        module._history_code("nse-bhavcopy", "UNAVAILABLE")  # pyright: ignore[reportPrivateUsage]
        == "NSE_BHAVCOPY_HISTORY_UNAVAILABLE"
    )
    assert (
        module._history_code("bharatstock", "UNAVAILABLE")  # pyright: ignore[reportPrivateUsage]
        == "BHARATSTOCK_HISTORY_UNAVAILABLE"
    )
    assert (
        "official NSE bhavcopy" in module._history_label("nse-bhavcopy")  # pyright: ignore[reportPrivateUsage]
    )
    assert (
        "BharatStock" in module._history_label("bharatstock")  # pyright: ignore[reportPrivateUsage]
    )
