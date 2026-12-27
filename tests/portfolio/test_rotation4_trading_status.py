from __future__ import annotations

import contextlib
import gzip
import json
import sys
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

from swing_trading_ai_assistant.market_data.credentials import AccessToken  # noqa: E402
from swing_trading_ai_assistant.market_data.http import (  # noqa: E402
    HttpResponse,
    HttpResponseBodyTooLarge,
    HttpResponseHeaders,
    HttpTransportError,
    ProviderErrorCategory,
)

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=IST)
STATUS_TOKEN = AccessToken("synthetic-status-token")
MARKET_URL = "https://api.upstox.com/v2/market/status/NSE"
BOD_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
SUSPENDED_URL = (
    "https://assets.upstox.com/market-quote/instruments/exchange/"
    "suspended-instrument.json.gz"
)

_UNSET = object()
PROVIDER_UNAVAILABLE = "QUOTE_TRADING_STATUS_PROVIDER_UNAVAILABLE"
EXCHANGE_NOT_OPEN = "QUOTE_TRADING_STATUS_EXCHANGE_NOT_OPEN"
AVAILABILITY_EVIDENCE = "QUOTE_TRADING_STATUS_UPSTOX_AVAILABILITY_EVIDENCE"
STATUS_UNVERIFIED = "QUOTE_TRADING_STATUS_UNVERIFIED"
STATUS_SUSPENDED = "QUOTE_TRADING_STATUS_SUSPENDED"
LEGACY_STATUS_WARNING = "QUOTE_TRADING_STATUS_NOT_PROVIDED_BY_UPSTOX_FULL_QUOTE_V3"


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid test ISIN")


SYMBOLS = ["RELIANCE", "TCS", "INFY"]
SECURITIES = {
    symbol: readiness.Security(
        symbol=symbol,
        isin=_valid_isin(index + 1),
        industry="IT",
    )
    for index, symbol in enumerate(SYMBOLS)
}
HOLDING = SYMBOLS[0]


def _ms(value: datetime) -> int:
    delta = value.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86_400 + delta.seconds) * 1_000 + delta.microseconds // 1_000


def _response(
    url: str,
    body: bytes,
    *,
    status_code: int = 200,
    headers: tuple[tuple[str, str], ...] = (),
    response_url: str | None = None,
) -> HttpResponse:
    if response_url is None:
        return HttpResponse(
            status_code=status_code,
            body=body,
            headers=HttpResponseHeaders.from_items(headers),
        )
    return HttpResponse(
        status_code=status_code,
        body=body,
        headers=HttpResponseHeaders.from_items(headers),
        request_url=url,
        response_url=response_url,
    )


def _last_modified_headers(
    value: datetime | str | tuple[str, ...] = _UNSET,
) -> tuple[tuple[str, str], ...]:
    if value is _UNSET:
        value = NOW - timedelta(minutes=5)
    if isinstance(value, datetime):
        return (
            (
                "Last-Modified",
                format_datetime(value.astimezone(UTC), usegmt=True),
            ),
        )
    if isinstance(value, str):
        return (("Last-Modified", value),)
    return tuple(("Last-Modified", item) for item in value)


def _market_status_body(
    *,
    now: datetime = NOW,
    status: object = "NORMAL_OPEN",
    last_updated: object = _UNSET,
    cas: object = _UNSET,
    extra_data: dict[str, object] | None = None,
    exchange: object = "NSE",
) -> bytes:
    stamp = _ms(now) if last_updated is _UNSET else last_updated
    data: dict[str, object] = {
        "exchange": exchange,
        "last_updated": stamp,
        "status": status,
    }
    if extra_data:
        data.update(extra_data)
    if cas is not _UNSET:
        data["cas_eligible_status"] = cas
    return json.dumps({"status": "success", "data": data}).encode()


def _catalog_record(
    symbol: str,
    isin: str,
    *,
    trading_symbol: str = _UNSET,  # type: ignore[assignment]
    segment: str = "NSE_EQ",
    instrument_type: str = "EQ",
    instrument_key: str = _UNSET,  # type: ignore[assignment]
    record_isin: str = _UNSET,  # type: ignore[assignment]
) -> dict[str, str]:
    actual_symbol = symbol if trading_symbol is _UNSET else trading_symbol
    actual_key = f"NSE_EQ|{isin}" if instrument_key is _UNSET else instrument_key
    actual_isin = isin if record_isin is _UNSET else record_isin
    return {
        "instrument_key": actual_key,
        "exchange": "NSE",
        "segment": segment,
        "instrument_type": instrument_type,
        "trading_symbol": actual_symbol,
        "isin": actual_isin,
    }


def _gzip_bytes(payload: bytes) -> bytes:
    return gzip.compress(payload)


def _gzip_json(value: object) -> bytes:
    return _gzip_bytes(json.dumps(value).encode())


def _base_routes(*, now: datetime = NOW) -> dict[str, HttpResponse]:
    bod_records = [
        _catalog_record(symbol, SECURITIES[symbol].isin) for symbol in SYMBOLS
    ]
    suspended_records = [_catalog_record("UNRELATED", _valid_isin(99))]
    headers = _last_modified_headers(now - timedelta(minutes=5))
    return {
        MARKET_URL: _response(MARKET_URL, _market_status_body(now=now)),
        BOD_URL: _response(BOD_URL, _gzip_json(bod_records), headers=headers),
        SUSPENDED_URL: _response(
            SUSPENDED_URL, _gzip_json(suspended_records), headers=headers
        ),
    }


def _set_catalogs(
    routes: dict[str, HttpResponse],
    bod_records: list[dict[str, str]],
    suspended_records: list[dict[str, str]],
    *,
    now: datetime = NOW,
    bod_headers: tuple[tuple[str, str], ...] | None = None,
    suspended_headers: tuple[tuple[str, str], ...] | None = None,
) -> dict[str, HttpResponse]:
    headers = _last_modified_headers(now - timedelta(minutes=5))
    routes[BOD_URL] = _response(
        BOD_URL,
        _gzip_json(bod_records),
        headers=headers if bod_headers is None else bod_headers,
    )
    routes[SUSPENDED_URL] = _response(
        SUSPENDED_URL,
        _gzip_json(suspended_records),
        headers=headers if suspended_headers is None else suspended_headers,
    )
    return routes


def _patch_transport(
    monkeypatch, routes: dict[str, object]
) -> tuple[list[tuple[str, dict[str, str]]], list[dict[str, object]]]:
    calls: list[tuple[str, dict[str, str]]] = []
    instances: list[dict[str, object]] = []

    class FakeTransport:
        def __init__(self, **kwargs):
            instances.append(dict(kwargs))

        def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
            calls.append((url, dict(headers)))
            if url not in routes:
                raise AssertionError(f"unexpected request URL: {url}")
            outcome = routes[url]
            if callable(outcome):
                outcome = outcome(url, headers)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome  # type: ignore[return-value]

    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.http.UrllibHttpTransport",
        FakeTransport,
    )
    return calls, instances


def _run_statuses(
    monkeypatch,
    routes: dict[str, object],
    *,
    securities: object = SECURITIES,
    symbols: set[str] | None = None,
    token: object = STATUS_TOKEN,
    now: object = NOW,
) -> tuple[dict[str, str], set[str]]:
    _patch_transport(monkeypatch, routes)
    requested = set(SYMBOLS) if symbols is None else symbols
    return readiness._read_public_quote_trading_statuses(
        securities, requested, token, now=now
    )


def _market_failure_cases() -> list[tuple[str, object]]:
    valid = _market_status_body()
    valid_document = json.loads(valid)
    data = valid_document["data"]
    cas = {"status": "NORMAL_OPEN", "last_updated": _ms(NOW)}

    def document(value: object) -> bytes:
        return json.dumps(value).encode()

    missing_data_key = dict(data)
    missing_data_key.pop("exchange")
    extra_outer = dict(valid_document)
    extra_outer["extra"] = 1
    duplicate = (
        b'{"status":"success","status":"success","data":{"exchange":"NSE",'
        + f'"last_updated":{_ms(NOW)},"status":"NORMAL_OPEN"}}'.encode()
    )
    return [
        ("malformed json", _response(MARKET_URL, b"{not-json")),
        ("non utf8", _response(MARKET_URL, b"\xff\xfe")),
        ("duplicate outer key", _response(MARKET_URL, duplicate)),
        (
            "nan",
            _response(
                MARKET_URL,
                b'{"status":"success","data":{"exchange":"NSE",'
                b'"last_updated":NaN,"status":"NORMAL_OPEN"}}',
            ),
        ),
        (
            "non finite number",
            _response(
                MARKET_URL,
                b'{"status":"success","data":{"exchange":"NSE",'
                b'"last_updated":1e999,"status":"NORMAL_OPEN"}}',
            ),
        ),
        ("extra outer key", _response(MARKET_URL, document(extra_outer))),
        (
            "missing outer key",
            _response(MARKET_URL, document({"status": "success"})),
        ),
        (
            "wrong outer status",
            _response(
                MARKET_URL,
                document({"status": "error", "data": data}),
            ),
        ),
        (
            "data not object",
            _response(
                MARKET_URL,
                document({"status": "success", "data": []}),
            ),
        ),
        (
            "extra data key",
            _response(
                MARKET_URL,
                _market_status_body(extra_data={"extra": 1}),
            ),
        ),
        (
            "missing data key",
            _response(
                MARKET_URL,
                document({"status": "success", "data": missing_data_key}),
            ),
        ),
        (
            "wrong exchange",
            _response(MARKET_URL, _market_status_body(exchange="BSE")),
        ),
        (
            "non string data status",
            _response(MARKET_URL, _market_status_body(status=1)),
        ),
        (
            "empty data status",
            _response(MARKET_URL, _market_status_body(status="")),
        ),
        (
            "negative last updated",
            _response(MARKET_URL, _market_status_body(last_updated=-1)),
        ),
        (
            "bool last updated",
            _response(MARKET_URL, _market_status_body(last_updated=True)),
        ),
        (
            "float last updated",
            _response(MARKET_URL, _market_status_body(last_updated=1.5)),
        ),
        (
            "string last updated",
            _response(MARKET_URL, _market_status_body(last_updated="123")),
        ),
        (
            "overflow last updated",
            _response(MARKET_URL, _market_status_body(last_updated=10**30)),
        ),
        (
            "cas not object",
            _response(MARKET_URL, _market_status_body(cas=[])),
        ),
        (
            "cas extra key",
            _response(
                MARKET_URL,
                _market_status_body(cas={**cas, "extra": 1}),
            ),
        ),
        (
            "cas non string status",
            _response(
                MARKET_URL,
                _market_status_body(cas={"status": 1, "last_updated": _ms(NOW)}),
            ),
        ),
        (
            "cas bool last updated",
            _response(
                MARKET_URL,
                _market_status_body(
                    cas={"status": "NORMAL_OPEN", "last_updated": True}
                ),
            ),
        ),
        (
            "stale date",
            _response(
                MARKET_URL,
                _market_status_body(
                    last_updated=_ms(datetime(2026, 12, 23, 23, 59, tzinfo=IST))
                ),
            ),
        ),
        (
            "future date",
            _response(
                MARKET_URL,
                _market_status_body(
                    last_updated=_ms(NOW + timedelta(seconds=1, milliseconds=1))
                ),
            ),
        ),
        (
            "http 403",
            _response(MARKET_URL, valid, status_code=403),
        ),
        (
            "http 500",
            _response(MARKET_URL, valid, status_code=500),
        ),
        (
            "http 302",
            _response(MARKET_URL, valid, status_code=302),
        ),
        (
            "url mismatch",
            _response(
                MARKET_URL,
                valid,
                response_url="https://evil.example/redirected",
            ),
        ),
        (
            "transport error",
            HttpTransportError(ProviderErrorCategory.NETWORK),
        ),
        (
            "body too large",
            HttpResponseBodyTooLarge("secret body private-body"),
        ),
        (
            "unexpected exception",
            RuntimeError("secret-token private-body"),
        ),
        (
            "malformed response object",
            SimpleNamespace(status_code=200),
        ),
    ]


MARKET_FAILURE_CASES = _market_failure_cases()


def _public_failure_cases() -> list[tuple[str, str, object]]:
    valid_body = _gzip_json([_catalog_record("RELIANCE", SECURITIES["RELIANCE"].isin)])
    valid_headers = _last_modified_headers()
    recipes = [
        (
            "missing last modified",
            lambda url: _response(url, valid_body, headers=()),
        ),
        (
            "empty last modified",
            lambda url: _response(url, valid_body, headers=_last_modified_headers("")),
        ),
        (
            "duplicate last modified",
            lambda url: _response(
                url,
                valid_body,
                headers=_last_modified_headers(
                    (
                        format_datetime(
                            (NOW - timedelta(minutes=5)).astimezone(UTC),
                            usegmt=True,
                        ),
                        format_datetime(
                            (NOW - timedelta(minutes=4)).astimezone(UTC),
                            usegmt=True,
                        ),
                    )
                ),
            ),
        ),
        (
            "invalid last modified",
            lambda url: _response(
                url, valid_body, headers=_last_modified_headers("not-a-date")
            ),
        ),
        (
            "naive last modified",
            lambda url: _response(
                url,
                valid_body,
                headers=_last_modified_headers("Thu, 24 Dec 2026 04:25:00"),
            ),
        ),
        (
            "unknown offset last modified",
            lambda url: _response(
                url,
                valid_body,
                headers=_last_modified_headers("Thu, 24 Dec 2026 04:25:00 -0000"),
            ),
        ),
        (
            "stale last modified",
            lambda url: _response(
                url,
                valid_body,
                headers=_last_modified_headers(NOW - timedelta(hours=24, seconds=1)),
            ),
        ),
        (
            "future last modified",
            lambda url: _response(
                url,
                valid_body,
                headers=_last_modified_headers(NOW + timedelta(seconds=2)),
            ),
        ),
        (
            "bad gzip",
            lambda url: _response(url, b"not-gzip", headers=valid_headers),
        ),
        (
            "truncated gzip",
            lambda url: _response(
                url, valid_body[: len(valid_body) // 2], headers=valid_headers
            ),
        ),
        (
            "compressed oversized",
            lambda url: _response(url, b"x" * 4_000_001, headers=valid_headers),
        ),
        (
            "invalid catalog json",
            lambda url: _response(
                url, _gzip_bytes(b"{not-json"), headers=valid_headers
            ),
        ),
        (
            "catalog not list",
            lambda url: _response(
                url, _gzip_json({"not": "a-list"}), headers=valid_headers
            ),
        ),
        (
            "empty catalog",
            lambda url: _response(url, _gzip_json([]), headers=valid_headers),
        ),
        (
            "catalog without usable records",
            lambda url: _response(
                url, _gzip_json([123, "bad", None]), headers=valid_headers
            ),
        ),
        (
            "http 500",
            lambda url: _response(
                url, valid_body, status_code=500, headers=valid_headers
            ),
        ),
        (
            "http 302",
            lambda url: _response(
                url, valid_body, status_code=302, headers=valid_headers
            ),
        ),
        (
            "redirect url mismatch",
            lambda url: _response(
                url,
                valid_body,
                headers=valid_headers,
                response_url="https://evil.example/redirected",
            ),
        ),
        (
            "transport error",
            lambda url: HttpTransportError(ProviderErrorCategory.NETWORK),
        ),
        (
            "body too large",
            lambda url: HttpResponseBodyTooLarge("secret private-body"),
        ),
        (
            "malformed response object",
            lambda url: SimpleNamespace(status_code=200),
        ),
    ]
    return [
        (target, label, recipe(target))
        for target in (BOD_URL, SUSPENDED_URL)
        for label, recipe in recipes
    ]


PUBLIC_FAILURE_CASES = _public_failure_cases()


def test_phase_1_7b_constants_and_catalog_url_contract():
    assert readiness.UPSTOX_MARKET_STATUS_URL == MARKET_URL
    assert readiness.UPSTOX_SUSPENDED_INSTRUMENTS_URL == SUSPENDED_URL
    assert timedelta(hours=24) == readiness.QUOTE_STATUS_MAX_FILE_AGE
    assert readiness.QUOTE_STATUS_MAX_COMPRESSED_BYTES == 4_000_000
    assert readiness.QUOTE_STATUS_MAX_DECOMPRESSED_BYTES == 50_000_000
    from swing_trading_ai_assistant.market_data.instruments import (  # noqa: PLC0415
        UPSTOX_NSE_INSTRUMENTS_URL,
    )

    assert UPSTOX_NSE_INSTRUMENTS_URL == BOD_URL


def test_market_status_normal_open_and_public_catalogs_classify_active(monkeypatch):
    routes = _base_routes()
    routes[BOD_URL] = _response(
        BOD_URL,
        _gzip_json(
            [_catalog_record(symbol, SECURITIES[symbol].isin) for symbol in SYMBOLS]
        ),
        headers=_last_modified_headers(),
        response_url=BOD_URL,
    )
    calls, instances = _patch_transport(monkeypatch, routes)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "ACTIVE")
    assert warnings == {AVAILABILITY_EVIDENCE}
    assert [url for url, _headers in calls] == [
        MARKET_URL,
        BOD_URL,
        SUSPENDED_URL,
    ]
    assert calls[0][1] == {
        "Accept": "application/json",
        "Authorization": f"Bearer {STATUS_TOKEN.reveal()}",
    }
    assert calls[1][1] == {"Accept": "application/json"}
    assert calls[2][1] == {"Accept": "application/json"}
    assert instances == [{"max_body_bytes": 4_000_000}]
    for url, headers in calls[1:]:
        assert url in {BOD_URL, SUSPENDED_URL}
        assert all(name.lower() != "authorization" for name in headers)
    assert "synthetic-status-token" not in repr(statuses) + repr(warnings)


@pytest.mark.parametrize(
    "market_status",
    ["NORMAL_CLOSE", "PRE_OPEN", "CLOSED", "UNKNOWN"],
)
def test_market_status_valid_non_open_blocks_without_public_fetch(
    monkeypatch, market_status
):
    routes = _base_routes()
    routes[MARKET_URL] = _response(
        MARKET_URL, _market_status_body(status=market_status)
    )
    calls, _instances = _patch_transport(monkeypatch, routes)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "BLOCKED")
    assert warnings == {EXCHANGE_NOT_OPEN}
    assert [url for url, _headers in calls] == [MARKET_URL]


@pytest.mark.parametrize(
    ("label", "response"),
    MARKET_FAILURE_CASES,
    ids=[label for label, _response_value in MARKET_FAILURE_CASES],
)
def test_market_status_failures_are_provider_unavailable_without_leaks(
    monkeypatch, capsys, label, response
):
    routes = _base_routes()
    routes[MARKET_URL] = response
    calls, _instances = _patch_transport(monkeypatch, routes)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}
    assert [url for url, _headers in calls] == [MARKET_URL]
    combined = repr(statuses) + repr(warnings)
    assert "secret" not in combined
    assert "private-body" not in combined
    assert "synthetic-status-token" not in combined
    assert label
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_market_status_ist_date_future_boundary_and_valid_cas(monkeypatch):
    now = datetime(2026, 12, 24, 20, 0, tzinfo=UTC)
    routes = _base_routes(now=now)
    same_ist_date_previous_utc_date = datetime(2026, 12, 24, 19, 30, tzinfo=UTC)
    routes[MARKET_URL] = _response(
        MARKET_URL,
        _market_status_body(
            now=now,
            last_updated=_ms(same_ist_date_previous_utc_date),
            cas={
                "status": "NORMAL_OPEN",
                "last_updated": _ms(same_ist_date_previous_utc_date),
            },
        ),
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, now=now)
    assert statuses == dict.fromkeys(SYMBOLS, "ACTIVE")
    assert warnings == {AVAILABILITY_EVIDENCE}

    previous_ist_date_same_utc_date = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)
    routes[MARKET_URL] = _response(
        MARKET_URL,
        _market_status_body(now=now, last_updated=_ms(previous_ist_date_same_utc_date)),
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, now=now)
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}

    routes[MARKET_URL] = _response(
        MARKET_URL,
        _market_status_body(now=now, last_updated=_ms(now + timedelta(seconds=1))),
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, now=now)
    assert statuses == dict.fromkeys(SYMBOLS, "ACTIVE")
    assert warnings == {AVAILABILITY_EVIDENCE}

    routes[MARKET_URL] = _response(
        MARKET_URL,
        _market_status_body(
            now=now,
            last_updated=_ms(now + timedelta(seconds=1, milliseconds=1)),
        ),
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, now=now)
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}


@pytest.mark.parametrize(
    ("target_url", "label", "replacement"),
    PUBLIC_FAILURE_CASES,
    ids=[
        f"{'bod' if target == BOD_URL else 'suspended'}:{label}"
        for target, label, _replacement in PUBLIC_FAILURE_CASES
    ],
)
def test_public_catalog_failures_are_provider_unavailable(
    monkeypatch, target_url, label, replacement
):
    routes = _base_routes()
    routes[target_url] = replacement
    calls, _instances = _patch_transport(monkeypatch, routes)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}
    urls = [url for url, _headers in calls]
    assert urls[0] == MARKET_URL
    assert target_url in urls
    for url, headers in calls[1:]:
        assert url in {BOD_URL, SUSPENDED_URL}
        assert all(name.lower() != "authorization" for name in headers)
    combined = repr(statuses) + repr(warnings)
    assert "secret" not in combined
    assert "private-body" not in combined
    assert label


def test_last_modified_freshness_boundaries(monkeypatch):
    cases = [
        (NOW - timedelta(hours=24), True),
        (NOW - timedelta(hours=24, seconds=1), False),
        (NOW + timedelta(seconds=1), True),
        (NOW + timedelta(seconds=2), False),
    ]
    for modified, accepted in cases:
        routes = _base_routes()
        routes[BOD_URL] = _response(
            BOD_URL,
            _gzip_json(
                [_catalog_record(symbol, SECURITIES[symbol].isin) for symbol in SYMBOLS]
            ),
            headers=_last_modified_headers(modified),
        )
        statuses, warnings = _run_statuses(monkeypatch, routes)
        if accepted:
            assert statuses == dict.fromkeys(SYMBOLS, "ACTIVE")
            assert warnings == {AVAILABILITY_EVIDENCE}
        else:
            assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
            assert warnings == {PROVIDER_UNAVAILABLE}


def test_compressed_size_bound_exact_and_over(monkeypatch):
    record = _catalog_record(HOLDING, SECURITIES[HOLDING].isin)
    high_entropy = "".join(chr(33 + (index * 37) % 90) for index in range(4096))
    record["ignored"] = high_entropy
    bod_gzip = _gzip_json([record])
    suspended_gzip = _gzip_json([_catalog_record("UNRELATED", _valid_isin(99))])
    assert len(bod_gzip) > len(suspended_gzip) + 16
    routes = _base_routes()
    routes[BOD_URL] = _response(BOD_URL, bod_gzip, headers=_last_modified_headers())
    routes[SUSPENDED_URL] = _response(
        SUSPENDED_URL, suspended_gzip, headers=_last_modified_headers()
    )
    limit = len(bod_gzip)
    monkeypatch.setattr(readiness, "QUOTE_STATUS_MAX_COMPRESSED_BYTES", limit)
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "ACTIVE"}
    assert warnings == {AVAILABILITY_EVIDENCE}

    assert len(suspended_gzip) <= limit - 1
    monkeypatch.setattr(readiness, "QUOTE_STATUS_MAX_COMPRESSED_BYTES", limit - 1)
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "UNVERIFIED"}
    assert warnings == {PROVIDER_UNAVAILABLE}


def test_decompressed_size_bound_exact_and_over(monkeypatch):
    record = _catalog_record(HOLDING, SECURITIES[HOLDING].isin)
    record_bytes = json.dumps(record).encode()
    limit = 512
    assert len(record_bytes) + 2 <= limit
    padded = b"[" + record_bytes + b" " * (limit - len(record_bytes) - 2) + b"]"
    assert len(padded) == limit
    suspended_bytes = json.dumps(
        [_catalog_record("UNRELATED", _valid_isin(99))]
    ).encode()
    assert len(suspended_bytes) <= limit - 1
    routes = _base_routes()
    routes[BOD_URL] = _response(
        BOD_URL, _gzip_bytes(padded), headers=_last_modified_headers()
    )
    routes[SUSPENDED_URL] = _response(
        SUSPENDED_URL, _gzip_bytes(suspended_bytes), headers=_last_modified_headers()
    )
    monkeypatch.setattr(readiness, "QUOTE_STATUS_MAX_DECOMPRESSED_BYTES", limit)
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "ACTIVE"}
    assert warnings == {AVAILABILITY_EVIDENCE}

    monkeypatch.setattr(readiness, "QUOTE_STATUS_MAX_DECOMPRESSED_BYTES", limit - 1)
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "UNVERIFIED"}
    assert warnings == {PROVIDER_UNAVAILABLE}


def test_classification_active_suspended_unverified_exact_identity(monkeypatch):
    active = _catalog_record(HOLDING, SECURITIES[HOLDING].isin)
    suspended = _catalog_record("TCS", SECURITIES["TCS"].isin)
    unverified = _catalog_record("INFY", SECURITIES["INFY"].isin, segment="NSE_FO")
    bod_records = [
        active,
        _catalog_record("TCS", SECURITIES["TCS"].isin),
        unverified,
        _catalog_record("INFY", _valid_isin(42)),
    ]
    suspended_records = [
        suspended,
        _catalog_record(HOLDING, SECURITIES[HOLDING].isin, instrument_type="BE"),
        _catalog_record(HOLDING, SECURITIES[HOLDING].isin, segment="NSE_FO"),
        _catalog_record(HOLDING, SECURITIES[HOLDING].isin, trading_symbol="OTHER"),
        _catalog_record(
            HOLDING,
            SECURITIES[HOLDING].isin,
            instrument_key=f"NSE_EQ|{_valid_isin(42)}",
        ),
        _catalog_record(HOLDING, _valid_isin(42)),
    ]
    routes = _base_routes()
    _set_catalogs(routes, bod_records, suspended_records)
    statuses, warnings = _run_statuses(monkeypatch, routes)
    assert statuses == {
        HOLDING: "ACTIVE",
        "TCS": "SUSPENDED",
        "INFY": "UNVERIFIED",
    }
    assert warnings == {
        AVAILABILITY_EVIDENCE,
        STATUS_SUSPENDED,
        STATUS_UNVERIFIED,
    }


def test_suspended_only_exact_match_is_suspended(monkeypatch):
    routes = _base_routes()
    _set_catalogs(
        routes,
        [_catalog_record("UNRELATED", _valid_isin(99))],
        [_catalog_record(HOLDING, SECURITIES[HOLDING].isin)],
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "SUSPENDED"}
    assert warnings == {AVAILABILITY_EVIDENCE, STATUS_SUSPENDED}


@pytest.mark.parametrize(
    "overrides",
    [
        {"segment": "NSE_FO"},
        {"instrument_type": "BE"},
        {"record_isin": _valid_isin(42)},
        {"trading_symbol": "OTHER"},
        {"instrument_key": f"NSE_EQ|{_valid_isin(42)}"},
    ],
    ids=["segment", "instrument_type", "isin", "symbol", "instrument_key"],
)
def test_classification_ignores_wrong_bod_identity_variants(monkeypatch, overrides):
    record = _catalog_record(HOLDING, SECURITIES[HOLDING].isin, **overrides)
    routes = _base_routes()
    _set_catalogs(
        routes,
        [record],
        [_catalog_record("UNRELATED", _valid_isin(99))],
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "UNVERIFIED"}
    assert warnings == {AVAILABILITY_EVIDENCE, STATUS_UNVERIFIED}


def test_classification_ambiguous_missing_and_malformed_security(monkeypatch):
    duplicate = _catalog_record(HOLDING, SECURITIES[HOLDING].isin)
    routes = _base_routes()
    _set_catalogs(
        routes,
        [duplicate, duplicate],
        [_catalog_record("UNRELATED", _valid_isin(99))],
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "UNVERIFIED"}
    assert warnings == {AVAILABILITY_EVIDENCE, STATUS_UNVERIFIED}

    suspended_duplicate = _catalog_record(HOLDING, SECURITIES[HOLDING].isin)
    routes = _base_routes()
    _set_catalogs(
        routes,
        [duplicate],
        [suspended_duplicate, suspended_duplicate],
    )
    statuses, warnings = _run_statuses(monkeypatch, routes, symbols={HOLDING})
    assert statuses == {HOLDING: "UNVERIFIED"}
    assert warnings == {AVAILABILITY_EVIDENCE, STATUS_UNVERIFIED}

    routes = _base_routes()
    _set_catalogs(
        routes,
        [duplicate],
        [_catalog_record("UNRELATED", _valid_isin(99))],
    )
    statuses, warnings = _run_statuses(
        monkeypatch,
        routes,
        symbols={HOLDING, "MISSING"},
    )
    assert statuses == {HOLDING: "ACTIVE", "MISSING": "UNVERIFIED"}
    assert warnings == {AVAILABILITY_EVIDENCE, STATUS_UNVERIFIED}

    class BadMapping:
        def get(self, _key):
            raise RuntimeError("secret mapping error")

    malformed_values: list[object] = [
        None,
        BadMapping(),
        {},
        {HOLDING: None},
        {HOLDING: "not-a-security"},
        {HOLDING: replace(SECURITIES[HOLDING], exchange="BSE")},
        {HOLDING: replace(SECURITIES[HOLDING], series="BE")},
        {HOLDING: replace(SECURITIES[HOLDING], symbol="TCS")},
        {HOLDING: replace(SECURITIES[HOLDING], isin="BAD")},
        {HOLDING: replace(SECURITIES[HOLDING], isin="")},
    ]
    for securities in malformed_values:
        statuses, warnings = _run_statuses(
            monkeypatch,
            routes,
            securities=securities,
            symbols={HOLDING},
        )
        assert statuses == {HOLDING: "UNVERIFIED"}
        assert warnings == {AVAILABILITY_EVIDENCE, STATUS_UNVERIFIED}
        assert "secret" not in repr(warnings)


@pytest.mark.parametrize(
    "bad_now",
    [None, datetime(2026, 12, 24, 10, 0), "bad", date(2026, 12, 24)],
)
def test_invalid_now_is_provider_unavailable_without_requests(monkeypatch, bad_now):
    routes = _base_routes()
    calls, instances = _patch_transport(monkeypatch, routes)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, now=bad_now
    )
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}
    assert calls == []
    assert instances == []


@pytest.mark.parametrize(
    "bad_token",
    [
        "synthetic-secret-token",
        None,
        AccessToken("bad token"),
        AccessToken("bad\ntoken"),
    ],
)
def test_invalid_token_is_provider_unavailable_without_requests(monkeypatch, bad_token):
    routes = _base_routes()
    calls, instances = _patch_transport(monkeypatch, routes)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), bad_token, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}
    assert calls == []
    assert instances == []
    assert "synthetic-secret-token" not in repr(statuses) + repr(warnings)
    assert "bad token" not in repr(warnings)


def test_transport_constructor_failure_never_raises_or_leaks(monkeypatch, capsys):
    class RaisingTransport:
        def __init__(self, **_kwargs):
            raise RuntimeError("secret-token private-body")

    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.http.UrllibHttpTransport",
        RaisingTransport,
    )
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "UNVERIFIED")
    assert warnings == {PROVIDER_UNAVAILABLE}
    combined = repr(statuses) + repr(warnings)
    assert "secret-token" not in combined
    assert "private-body" not in combined
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_status_helper_performs_no_filesystem_writes(monkeypatch, tmp_path):
    _patch_transport(monkeypatch, _base_routes())
    monkeypatch.chdir(tmp_path)
    statuses, warnings = readiness._read_public_quote_trading_statuses(
        SECURITIES, set(SYMBOLS), STATUS_TOKEN, NOW
    )
    assert statuses == dict.fromkeys(SYMBOLS, "ACTIVE")
    assert warnings == {AVAILABILITY_EVIDENCE}
    assert list(tmp_path.iterdir()) == []


def _fake_quote_row(
    *,
    last_trade_ms: int,
    quote_time: datetime | None = None,
    retrieved_at: datetime | None = None,
):
    quote_time = (
        NOW.astimezone(UTC) - timedelta(minutes=1) if quote_time is None else quote_time
    )
    retrieved_at = (
        quote_time + timedelta(seconds=1) if retrieved_at is None else retrieved_at
    )
    return SimpleNamespace(
        best_bid=Decimal("99.90"),
        best_ask=Decimal("100.00"),
        last_price=Decimal("99.95"),
        lower_circuit_limit=Decimal("90.00"),
        upper_circuit_limit=Decimal("110.00"),
        quote_timestamp=quote_time,
        retrieved_at=retrieved_at,
        last_trade_time_millis=last_trade_ms,
    )


def _patch_quote_client(
    monkeypatch,
    rows_by_symbol: dict[str, object],
    *,
    calls: list[tuple[str, str]] | None = None,
    provider_token: object = STATUS_TOKEN,
) -> None:
    class FakeProvider:
        def get_access_token(self):
            return provider_token

    class FakeClient:
        def __init__(self, transport, *, clock):
            pass

        def fetch(self, isin, symbol, token):
            if calls is not None:
                calls.append((isin, symbol))
            result = rows_by_symbol[symbol]
            if isinstance(result, Exception):
                raise result
            return result

    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.credentials."
        "EnvironmentAccessTokenProvider",
        FakeProvider,
    )
    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.upstox_full_quote_v3."
        "UpstoxFullQuoteV3Client",
        FakeClient,
    )


def test_public_quote_reader_uses_status_helper_once_and_unions_warnings(
    monkeypatch,
):
    requested = set(SYMBOLS)
    rows = {
        symbol: _fake_quote_row(
            last_trade_ms=_ms(NOW.astimezone(UTC) - timedelta(minutes=1))
        )
        for symbol in SYMBOLS
    }
    client_calls: list[tuple[str, str]] = []
    _patch_quote_client(monkeypatch, rows, calls=client_calls)
    _patch_transport(monkeypatch, {})
    status_calls: list[tuple[object, ...]] = []

    def fake_statuses(securities, symbols, token, now):
        status_calls.append((securities, symbols, token, now))
        return (
            {HOLDING: "ACTIVE", "TCS": "SUSPENDED", "INFY": "BLOCKED"},
            {AVAILABILITY_EVIDENCE, STATUS_SUSPENDED},
        )

    monkeypatch.setattr(readiness, "_read_public_quote_trading_statuses", fake_statuses)
    quotes, error, warnings = readiness._read_public_open_quotes(
        SECURITIES, requested, now=NOW
    )
    assert error is None
    assert len(status_calls) == 1
    call_securities, call_symbols, call_token, call_now = status_calls[0]
    assert call_securities is SECURITIES
    assert call_symbols == requested
    assert call_token is STATUS_TOKEN
    assert call_now == NOW
    assert {symbol: quote.trading_status for symbol, quote in quotes.items()} == {
        HOLDING: "ACTIVE",
        "TCS": "SUSPENDED",
        "INFY": "BLOCKED",
    }
    assert warnings == {
        AVAILABILITY_EVIDENCE,
        STATUS_SUSPENDED,
        LEGACY_STATUS_WARNING,
    }
    assert client_calls == [
        (SECURITIES[symbol].isin, symbol) for symbol in sorted(requested)
    ]
    assert "synthetic-status-token" not in repr(warnings)


def test_public_quote_reader_without_now_preserves_unverified_and_legacy_warning(
    monkeypatch,
):
    requested = {HOLDING}
    rows = {
        HOLDING: _fake_quote_row(
            last_trade_ms=_ms(NOW.astimezone(UTC) - timedelta(minutes=1))
        )
    }
    _patch_quote_client(monkeypatch, rows)
    _patch_transport(monkeypatch, {})
    status_calls: list[tuple[object, datetime]] = []

    def fake_statuses(securities, symbols, token, now):
        status_calls.append((token, now))
        return (dict.fromkeys(symbols, "UNVERIFIED"), set())

    monkeypatch.setattr(readiness, "_read_public_quote_trading_statuses", fake_statuses)
    before = datetime.now(UTC)
    quotes, error, warnings = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING]}, requested
    )
    after = datetime.now(UTC)
    assert error is None
    assert quotes[HOLDING].trading_status == "UNVERIFIED"
    assert warnings == {LEGACY_STATUS_WARNING}
    assert len(status_calls) == 1
    call_token, call_now = status_calls[0]
    assert call_token is STATUS_TOKEN
    assert type(call_now) is datetime
    assert call_now.tzinfo is not None
    assert call_now.utcoffset() == timedelta(0)
    assert before - timedelta(seconds=1) <= call_now <= after + timedelta(seconds=1)


def test_public_quote_reader_missing_token_does_not_call_status_helper(
    monkeypatch,
):
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)

    def forbidden_status_helper(*_args, **_kwargs):
        raise AssertionError("status helper must not run without a token")

    monkeypatch.setattr(
        readiness,
        "_read_public_quote_trading_statuses",
        forbidden_status_helper,
    )
    quotes, error, warnings = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING]}, {HOLDING}
    )
    assert quotes == {}
    assert error == "QUOTE_PROVIDER_UNAVAILABLE"
    assert warnings == {"QUOTE_PROVIDER_UNAVAILABLE"}


def test_public_quote_reader_integrates_real_status_helper(monkeypatch):
    requested = {HOLDING, "TCS"}
    routes = _base_routes()
    _set_catalogs(
        routes,
        [
            _catalog_record(HOLDING, SECURITIES[HOLDING].isin),
            _catalog_record("TCS", SECURITIES["TCS"].isin),
        ],
        [_catalog_record("TCS", SECURITIES["TCS"].isin)],
    )
    calls, instances = _patch_transport(monkeypatch, routes)
    rows = {
        symbol: _fake_quote_row(
            last_trade_ms=_ms(NOW.astimezone(UTC) - timedelta(minutes=1))
        )
        for symbol in requested
    }
    _patch_quote_client(monkeypatch, rows)
    quotes, error, warnings = readiness._read_public_open_quotes(
        {symbol: SECURITIES[symbol] for symbol in requested},
        requested,
        now=NOW,
    )
    assert error is None
    assert quotes[HOLDING].trading_status == "ACTIVE"
    assert quotes["TCS"].trading_status == "SUSPENDED"
    assert warnings == {
        AVAILABILITY_EVIDENCE,
        STATUS_SUSPENDED,
        LEGACY_STATUS_WARNING,
    }
    assert [url for url, _headers in calls] == [
        MARKET_URL,
        BOD_URL,
        SUSPENDED_URL,
    ]
    assert any(instance.get("max_body_bytes") == 4_000_000 for instance in instances)
    assert calls[0][1]["Authorization"] == (f"Bearer {STATUS_TOKEN.reveal()}")
    for url, headers in calls[1:]:
        assert url in {BOD_URL, SUSPENDED_URL}
        assert all(name.lower() != "authorization" for name in headers)


def test_build_real_market_evidence_passes_read_clock_to_quote_reader(
    tmp_path, monkeypatch
):
    members = {SECURITIES[HOLDING].isin: (HOLDING, "IT")}
    schedules = (
        (
            datetime(2026, 12, 23, 2, 45, tzinfo=UTC),
            "schedule-digest",
            date(2026, 12, 22),
            date(2026, 12, 23),
            frozenset({date(2026, 12, 23)}),
        ),
    )
    info = {
        "market_state": "OPEN",
        "calendar_verified": True,
        "latest_completed_session": "2026-12-23",
        "current_session_open": datetime(2026, 12, 24, 9, 15, tzinfo=IST),
        "current_session_close": datetime(2026, 12, 24, 15, 30, tzinfo=IST),
        "exchange_sessions": ("2026-12-23", "2026-12-24"),
        "blockers": [],
        "warnings": [],
    }
    watch = {
        "session": "2026-12-23",
        "status": "WATCHLIST_ONLY",
        "ranked_pool": [
            {
                "rank": 1,
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "industry": "IT",
                "score": 1000.0,
            }
        ],
        "shortlist": [HOLDING],
        "sources": {"breadth_pct": 60.0, "bhavcopy_sha256": "b" * 64},
    }
    header = {"receipt_digest": "r" * 32}
    archive = SimpleNamespace(sha256="b" * 64)

    @contextlib.contextmanager
    def fake_inputs(_root, _day):
        yield (members, {}, {}, {}, archive)

    captured: dict[str, object] = {}

    def fake_quotes(securities, symbols, **kwargs):
        captured["securities"] = securities
        captured["symbols"] = symbols
        captured["kwargs"] = kwargs
        return {}, None, set()

    monkeypatch.setattr(readiness, "_validate_private_data_root", lambda root: root)
    monkeypatch.setattr(
        readiness.research, "verified_paper_schedules", lambda _root: schedules
    )
    monkeypatch.setattr(
        readiness, "_resolve_market_session", lambda *_args, **_kwargs: dict(info)
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_daily_source",
        lambda *_args, **_kwargs: (
            tmp_path,
            watch,
            header,
            datetime(2026, 12, 23, 17, 45, tzinfo=IST),
            {"state": "TRADING"},
        ),
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_member_evidence",
        lambda _root, _day: (members, "roster-receipt", "identity-receipt"),
    )
    monkeypatch.setattr(
        readiness.research, "verify_paper_ranked_pool", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(readiness.research, "replay_closing_inputs", fake_inputs)
    monkeypatch.setattr(
        readiness.shadow,
        "_rebuild",
        lambda _root, _day, _saved: (
            {"regime": ("sideways", 1, 1, 0.0)},
            members,
            {},
        ),
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_followup_quote",
        lambda _evidence, _symbol, _isin: (
            "PRICE_VERIFIED",
            SimpleNamespace(close=Decimal("100.00")),
        ),
    )
    monkeypatch.setattr(
        readiness.session_plan,
        "closing_values",
        lambda _inputs, _day, ids: dict.fromkeys(ids, 2_000_000.0),
    )
    monkeypatch.setattr(
        readiness, "_build_real_action_checks", lambda *_args, **_kwargs: {}
    )
    monkeypatch.setattr(
        readiness,
        "_retained_reference_histories",
        lambda *_args, **_kwargs: ({}, []),
    )
    monkeypatch.setattr(readiness, "_read_public_open_quotes", fake_quotes)
    evidence = readiness.build_real_market_evidence(tmp_path, now=NOW)
    assert evidence.request_time == NOW
    assert evidence.market_state == "OPEN"
    assert captured["symbols"] == {HOLDING}
    assert captured["kwargs"].get("now") == NOW
