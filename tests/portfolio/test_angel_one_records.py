import json
from decimal import Decimal

import pytest
from credentials_fixture import TEST_API, TEST_CLIENT, TEST_MPIN, TEST_TOTP

from swing_trading_ai_assistant.portfolio import angel_one
from swing_trading_ai_assistant.portfolio.angel_one import (
    BASE_URL,
    GTT_LIST_PATH,
    LOGIN_PATH,
    ORDERS_PATH,
    POSITIONS_PATH,
    TRADES_PATH,
    AngelOneClient,
    AngelOneCredentials,
)
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

_LOGIN = {"status": True, "data": {"jwtToken": "jwt-token"}}

_POSITIONS = {
    "status": True,
    "data": [
        {
            "tradingsymbol": "EXAMPLE1-EQ",
            "exchange": "NSE",
            "symboltoken": "1001",
            "producttype": "DELIVERY",
            "instrumenttype": "",
            "netqty": "10",
            "avgnetprice": "100.00",
            "ltp": "105.00",
            "pnl": "50.00",
            "unrealised": "50.00",
            "realised": "0",
            "multiplier": "1",
            "updateddate": "25-Nov-2026 10:00:00",
        }
    ],
}

_ORDERS = {
    "status": True,
    "data": [
        {
            "orderid": 201020000000080,
            "uniqueorderid": "order-uuid-1",
            "exchangeorderid": "1100000000048358",
            "tradingsymbol": "EXAMPLE1-EQ",
            "exchange": "NSE",
            "transactiontype": "BUY",
            "ordertype": "LIMIT",
            "producttype": "DELIVERY",
            "variety": "NORMAL",
            "orderstatus": "complete",
            "text": "",
            "quantity": "10",
            "filledshares": "10",
            "unfilledshares": "0",
            "price": "100.00",
            "triggerprice": "0",
            "averageprice": "100.50",
            "duration": "DAY",
            "updatetime": "25-Nov-2026 10:00:00",
        }
    ],
}

_TRADES = {
    "status": True,
    "data": [
        {
            "fillid": "50005750",
            "orderid": "201020000000095",
            "tradingsymbol": "EXAMPLE2-EQ",
            "exchange": "NSE",
            "transactiontype": "BUY",
            "producttype": "DELIVERY",
            "fillsize": "1",
            "fillprice": "175.00",
            "tradevalue": "175.00",
            "filltime": "13:27:53",
        }
    ],
}


def _gtt_row(rule_id: int, *, status: str | None = "NEW") -> dict[str, object]:
    return {
        "id": rule_id,
        "tradingsymbol": "EXAMPLE1",
        "exchange": "BSE",
        "symboltoken": "5001",
        "transactiontype": "SELL",
        "producttype": "DELIVERY",
        "gttType": "SINGLE",
        "qty": 5,
        "disclosedqty": 0,
        "price": 187.95,
        "triggerprice": 200.0,
        "stoplossprice": 0.0,
        "stoplosstriggerprice": 0.0,
        "status": status,
        "createddate": "2026-11-19T15:39:26.395+05:30",
        "updateddate": "2026-11-19T15:39:26.395+05:30",
        "expirydate": "2027-11-20T15:39:26.395+05:30",
    }


class FakeTransport:
    def __init__(
        self,
        *,
        positions=_POSITIONS,
        orders=_ORDERS,
        trades=_TRADES,
        gtt_pages: dict[int, dict[str, object]] | None = None,
    ) -> None:
        self.positions = positions
        self.orders = orders
        self.trades = trades
        self.gtt_pages = gtt_pages or {1: {"status": True, "data": [_gtt_row(1)]}}
        self.calls: list[tuple[str, str, bytes | None]] = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, body))
        if url.endswith(LOGIN_PATH):
            return 200, _LOGIN
        if url.endswith(POSITIONS_PATH):
            return 200, self.positions
        if url.endswith(ORDERS_PATH):
            return 200, self.orders
        if url.endswith(TRADES_PATH):
            return 200, self.trades
        if url.endswith(GTT_LIST_PATH):
            page = json.loads(body)["page"]
            return 200, self.gtt_pages[page]
        raise AssertionError(url)


class _ScriptedTransport(FakeTransport):
    def __init__(
        self,
        *,
        order_responses: list[object] | None = None,
        detail_responses: list[object] | None = None,
        gtt_pages: dict[int, dict[str, object]] | None = None,
        orders=_ORDERS,
    ) -> None:
        super().__init__(orders=orders, gtt_pages=gtt_pages)
        self._order_responses = list(order_responses or [])
        self._detail_responses = list(detail_responses or [])

    def __call__(self, method, url, headers, body):
        if url.endswith(ORDERS_PATH) and self._order_responses:
            self.calls.append((method, url, body))
            response = self._order_responses.pop(0)
            if isinstance(response, PortfolioError):
                raise response
            return response
        if url.endswith(angel_one.GTT_DETAIL_PATH) and self._detail_responses:
            self.calls.append((method, url, body))
            response = self._detail_responses.pop(0)
            if isinstance(response, PortfolioError):
                raise response
            return response
        return super().__call__(method, url, headers, body)


def _client(transport: FakeTransport, *, sleep=None) -> AngelOneClient:
    return AngelOneClient(
        AngelOneCredentials(
            api_key=TEST_API,
            client_code=TEST_CLIENT,
            pin=TEST_MPIN,
            totp_secret=TEST_TOTP,
        ),
        transport=transport,
        clock=lambda: 1_800_000_000,
        sleep=sleep,
        public_ip="203.0.113.10",
        environ={},
    )


def _logged_in(transport: FakeTransport) -> AngelOneClient:
    client = _client(transport)
    client.login()
    return client


def test_positions_parse_broker_pnl() -> None:
    client = _logged_in(FakeTransport())
    snapshot = client.positions()
    assert len(snapshot.rows) == 1
    row = snapshot.rows[0]
    assert row.symbol == "EXAMPLE1-EQ"
    assert row.exchange == "NSE"
    assert row.symbol_token == "1001"  # noqa: S105 - synthetic token
    assert row.quantity == 10
    assert row.average_price == 100
    assert row.last_price == 105
    assert row.pnl == 50
    assert row.pnl_pct == 5
    assert row.pnl_source == "BROKER"
    assert snapshot.limitations == ()


def test_positions_derive_pnl_from_ltp() -> None:
    payload = {
        "status": True,
        "data": [
            {
                "tradingsymbol": "EXAMPLE1-EQ",
                "exchange": "NSE",
                "producttype": "DELIVERY",
                "netqty": "10",
                "avgnetprice": "100.00",
                "ltp": "105.00",
            }
        ],
    }
    snapshot = _logged_in(FakeTransport(positions=payload)).positions()
    row = snapshot.rows[0]
    assert row.pnl == 50
    assert row.pnl_source == "DERIVED"
    assert "POSITION_PNL_DERIVED_FROM_LTP" in snapshot.limitations


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("netqty", "1e100000"),
        ("netqty", "1e1000000"),
        ("netqty", "1e-1000000000"),
        ("avgnetprice", "1e500000"),
        ("ltp", "1e-100000"),
    ],
)
def test_extreme_position_numerics_fail_closed(field: str, value: str) -> None:
    row = dict(_POSITIONS["data"][0], **{field: value})
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(positions={"status": True, "data": [row]})).positions()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_missing_data_is_malformed() -> None:
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(positions={"status": True})).positions()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_blank_optional_position_numerics_are_absent() -> None:
    row = dict(
        _POSITIONS["data"][0],
        pnl="",
        unrealised="",
        realised="",
        multiplier="",
    )
    snapshot = _logged_in(
        FakeTransport(positions={"status": True, "data": [row]})
    ).positions()
    data = snapshot.rows[0]
    assert data.pnl_source == "DERIVED"
    assert data.realised_pnl is None
    assert data.unrealised_pnl is None
    assert data.multiplier is None


def test_non_ascii_symbol_rejected_before_uppercase() -> None:
    row = dict(_POSITIONS["data"][0], tradingsymbol="ß")
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(positions={"status": True, "data": [row]})).positions()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_non_equity_without_ltp_still_flags_derivation_unsupported() -> None:
    row = dict(
        _POSITIONS["data"][0],
        instrumenttype="FUT",
        ltp=None,
        pnl=None,
        unrealised=None,
    )
    snapshot = _logged_in(
        FakeTransport(positions={"status": True, "data": [row]})
    ).positions()
    assert "POSITION_PNL_UNAVAILABLE" in snapshot.limitations
    assert "POSITION_PNL_DERIVATION_UNSUPPORTED" in snapshot.limitations
    assert "POSITION_LTP_UNAVAILABLE" in snapshot.limitations


def test_non_equity_position_pnl_is_not_derived() -> None:
    payload = {
        "status": True,
        "data": [
            {
                "tradingsymbol": "EXAMPLE1-FUT",
                "exchange": "NFO",
                "producttype": "CARRYFORWARD",
                "instrumenttype": "FUT",
                "netqty": "1",
                "avgnetprice": "100.00",
                "ltp": "105.00",
            }
        ],
    }
    snapshot = _logged_in(FakeTransport(positions=payload)).positions()
    assert snapshot.rows[0].pnl is None
    assert "POSITION_PNL_DERIVATION_UNSUPPORTED" in snapshot.limitations


def test_positions_without_ltp_or_pnl_are_explicit() -> None:
    payload = {
        "status": True,
        "data": [
            {
                "tradingsymbol": "EXAMPLE1-EQ",
                "exchange": "NSE",
                "producttype": "DELIVERY",
                "netqty": "10",
                "avgnetprice": "100.00",
            }
        ],
    }
    snapshot = _logged_in(FakeTransport(positions=payload)).positions()
    row = snapshot.rows[0]
    assert row.pnl is None
    assert row.pnl_source is None
    assert "POSITION_PNL_UNAVAILABLE" in snapshot.limitations
    assert "POSITION_LTP_UNAVAILABLE" in snapshot.limitations


def test_null_data_is_an_empty_section() -> None:
    empty = {"status": True, "data": None}
    transport = FakeTransport(positions=empty, orders=empty, trades=empty)
    client = _logged_in(transport)
    assert client.positions().rows == ()
    assert client.orders().rows == ()
    assert client.trades().rows == ()


def test_orders_parse_status_and_ids() -> None:
    snapshot = _logged_in(FakeTransport()).orders()
    row = snapshot.rows[0]
    assert row.order_id == "order-uuid-1"
    assert row.trade_order_id == "201020000000080"
    assert row.exchange_order_id == "1100000000048358"
    assert row.side == "BUY"
    assert row.status == "COMPLETE"
    assert row.trigger_price is None
    assert row.average_fill_price == 100.5
    assert row.reported_at == "25-Nov-2026 10:00:00"


def test_order_falls_back_to_orderid_and_keeps_exchange_id() -> None:
    row = dict(_ORDERS["data"][0])
    row.pop("uniqueorderid")
    snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [row]})
    ).orders()
    assert snapshot.rows[0].order_id == "201020000000080"
    assert snapshot.rows[0].exchange_order_id == "1100000000048358"


def test_float_order_id_rejected() -> None:
    row = dict(_ORDERS["data"][0], uniqueorderid=float("nan"))
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_order_status_message_allows_currency_but_not_controls() -> None:
    payload = {
        "status": True,
        "data": [dict(_ORDERS["data"][0], text="Rejected: ₹ shortfall")],
    }
    snapshot = _logged_in(FakeTransport(orders=payload)).orders()
    assert snapshot.rows[0].status_message == "Rejected: ₹ shortfall"
    unsafe = {
        "status": True,
        "data": [dict(_ORDERS["data"][0], text="bad\nmessage")],
    }
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders=unsafe)).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_trades_parse_and_compute_missing_value() -> None:
    payload = {
        "status": True,
        "data": [dict(_TRADES["data"][0], tradevalue=None)],
    }
    snapshot = _logged_in(FakeTransport(trades=payload)).trades()
    row = snapshot.rows[0]
    assert row.trade_id == "50005750"
    assert row.trade_value == 175
    assert "TRADE_VALUE_COMPUTED" in snapshot.limitations


def test_gtt_rules_parse_and_flag_missing_status() -> None:
    payload = {"status": True, "data": [_gtt_row(1, status=None)]}
    snapshot = _logged_in(FakeTransport(gtt_pages={1: payload})).gtt_rules()
    row = snapshot.rows[0]
    assert row.rule_id == "1"
    assert row.symbol == "EXAMPLE1"
    assert row.exchange == "BSE"
    assert row.gtt_type == "SINGLE"
    assert row.stoploss_price is None
    assert row.status is None
    assert "GTT_STATUS_UNAVAILABLE" in snapshot.limitations


def test_gtt_rules_paginate() -> None:
    first = [_gtt_row(index) for index in range(1, 51)]
    second = [_gtt_row(51)]
    transport = FakeTransport(
        gtt_pages={
            1: {"status": True, "data": first},
            2: {"status": True, "data": second},
        }
    )
    snapshot = _logged_in(transport).gtt_rules()
    assert len(snapshot.rows) == 51
    gtt_calls = [call for call in transport.calls if call[1].endswith(GTT_LIST_PATH)]
    assert len(gtt_calls) == 2
    assert json.loads(gtt_calls[0][2])["page"] == 1
    assert json.loads(gtt_calls[1][2])["page"] == 2


def test_gtt_page_bound_flags_truncation() -> None:
    page_rows = [_gtt_row(1_000 + index) for index in range(50)]
    pages = {
        page: {"status": True, "data": page_rows}
        for page in range(1, angel_one.MAX_GTT_PAGES + 1)
    }
    snapshot = _logged_in(FakeTransport(gtt_pages=pages)).gtt_rules()
    assert len(snapshot.rows) == 1_000
    assert "GTT_RESULTS_TRUNCATED" in snapshot.limitations


def test_malformed_records_fail_closed() -> None:
    position = {
        "status": True,
        "data": [
            {
                "tradingsymbol": "",
                "exchange": "NSE",
                "producttype": "DELIVERY",
                "netqty": "1",
                "avgnetprice": "1",
            }
        ],
    }
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(positions=position)).positions()
    assert error.value.code == "MALFORMED_RESPONSE"

    order = {
        "status": True,
        "data": [dict(_ORDERS["data"][0], quantity="-1")],
    }
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders=order)).orders()
    assert error.value.code == "MALFORMED_RESPONSE"

    trade = {
        "status": True,
        "data": [dict(_TRADES["data"][0], fillid="")],
    }
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(trades=trade)).trades()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_only_read_endpoints_are_allowlisted() -> None:
    read_paths = (
        LOGIN_PATH,
        angel_one.HOLDINGS_PATH,
        POSITIONS_PATH,
        ORDERS_PATH,
        TRADES_PATH,
        GTT_LIST_PATH,
    )
    for path in read_paths:
        assert f"{BASE_URL}{path}" in angel_one.ALLOWED_URLS
    forbidden = (
        "/rest/secure/angelbroking/order/v1/placeOrder",
        "/rest/secure/angelbroking/order/v1/modifyOrder",
        "/rest/secure/angelbroking/order/v1/cancelOrder",
        "/rest/secure/angelbroking/order/v1/convertPosition",
        "/rest/secure/angelbroking/gtt/v1/createRule",
        "/rest/secure/angelbroking/gtt/v1/modifyRule",
        "/rest/secure/angelbroking/gtt/v1/cancelRule",
    )
    for path in forbidden:
        url = f"{BASE_URL}{path}"
        assert url not in angel_one.ALLOWED_URLS
        with pytest.raises(PortfolioError) as error:
            angel_one._default_transport("POST", url, {}, b"{}")
        assert error.value.code == "PROVIDER_UNAVAILABLE"


@pytest.mark.parametrize(
    "case",
    [
        "matched",
        "no_id",
        "no_status",
        "other_id",
        "price_changed",
        "provider_error",
        "wrong_account",
    ],
)
def test_checked_gtt_details_require_identical_terms(case):
    class DetailTransport(FakeTransport):
        def __call__(self, method, url, headers, body):
            if url.endswith(angel_one.GTT_DETAIL_PATH):
                assert method == "POST" and json.loads(body) == {"id": "1"}
                row = _gtt_row(2 if case == "other_id" else 1)
                if case == "no_id":
                    del row["id"]
                if case == "no_status":
                    row["status"] = None
                if case == "wrong_account":
                    row["clientid"] = "OTHER"
                if case == "price_changed":
                    row["price"] = 123456
                return 200, {"status": case != "provider_error", "data": row}
            return super().__call__(method, url, headers, body)

    payload = {"status": True, "data": [_gtt_row(1, status=None)]}
    result = _logged_in(DetailTransport(gtt_pages={1: payload})).checked_gtt_rules()
    assert result.rows[0].status == ("NEW" if case == "matched" else None)
    assert ("GTT_STATUS_UNAVAILABLE" in result.limitations) == (case != "matched")


def test_no_rule_lookup_for_complete_or_duplicate_listing():
    rows = [_gtt_row(1), _gtt_row(1, status=None)]
    assert _logged_in(FakeTransport()).checked_gtt_rules().rows[0].status == "NEW"
    snapshot = _logged_in(
        FakeTransport(gtt_pages={1: {"status": True, "data": rows}})
    ).checked_gtt_rules()
    assert "GTT_STATUS_UNAVAILABLE" in snapshot.limitations


@pytest.mark.parametrize("value", ["OTHER", None, "", True, 123])
def test_gtt_wrong_account(value: object) -> None:
    row = _gtt_row(1)
    row.update(clientid=value, clientcode=TEST_CLIENT)
    client = _logged_in(FakeTransport(gtt_pages={1: {"status": True, "data": [row]}}))
    with pytest.raises(PortfolioError) as err:
        client.gtt_rules()
    assert err.value.code == "IDENTITY_MISMATCH"
    assert TEST_CLIENT not in str(err.value)


def test_gtt_returned_account_matches() -> None:
    row = _gtt_row(1)
    row.update(clientid=TEST_CLIENT)
    client = _logged_in(FakeTransport(gtt_pages={1: {"status": True, "data": [row]}}))
    assert len(client.gtt_rules().rows) == 1


_FNO_ORDER = {
    "orderid": "201020000000081",
    "uniqueorderid": "order-uuid-fno",
    "exchangeorderid": "1100000000048359",
    "parentorderid": "",
    "tradingsymbol": "MIDCPNIFTY24JAN12000CE",
    "exchange": "NFO",
    "symboltoken": "123456",
    "transactiontype": "SELL",
    "ordertype": "LIMIT",
    "producttype": "CARRYFORWARD",
    "variety": "NORMAL",
    "orderstatus": "open",
    "text": "",
    "quantity": "50",
    "filledshares": "0",
    "unfilledshares": "50",
    "price": "125.50",
    "triggerprice": "0",
    "averageprice": "0",
    "duration": "DAY",
    "updatetime": "29-Dec-2026 15:29:59",
    "exchtime": "29-Dec-2026 15:29:59",
}


def test_orders_parse_long_nfo_carryforward_row() -> None:
    snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [dict(_FNO_ORDER)]})
    ).orders()
    row = snapshot.rows[0]
    assert row.order_id == "order-uuid-fno"
    assert row.trade_order_id == "201020000000081"
    assert row.exchange_order_id == "1100000000048359"
    assert row.symbol == "MIDCPNIFTY24JAN12000CE"
    assert row.exchange == "NFO"
    assert row.symbol_token == "123456"  # noqa: S105 - synthetic token
    assert row.side == "SELL"
    assert row.product_type == "CARRYFORWARD"
    assert row.status == "OPEN"
    assert row.quantity == 50
    assert row.filled_quantity == 0
    assert row.pending_quantity == 50
    assert row.price == 125.5
    assert row.trigger_price is None
    assert row.average_fill_price is None
    assert row.reported_at == "29-Dec-2026 15:29:59"
    assert snapshot.limitations == ()


def test_orders_accept_optional_null_and_variant_fields() -> None:
    row = dict(
        _FNO_ORDER,
        exchangeorderid=None,
        parentorderid=None,
        symboltoken=123456,
        triggerprice=None,
        averageprice="",
        text=None,
        variety=None,
        duration=None,
        updatetime="",
        exchtime="29-Dec-2026 15:29:59",
        filledshares=None,
        unfilledshares="50",
        price=125.5,
        quantity=50,
    )
    snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [row]})
    ).orders()
    parsed = snapshot.rows[0]
    assert parsed.exchange_order_id is None
    assert parsed.parent_order_id is None
    assert parsed.symbol_token == "123456"  # noqa: S105 - synthetic token
    assert parsed.filled_quantity == 0
    assert parsed.pending_quantity == 50
    assert parsed.average_fill_price is None
    assert parsed.reported_at == "29-Dec-2026 15:29:59"
    assert parsed.price == 125.5


@pytest.mark.parametrize(
    "changes",
    [
        {"tradingsymbol": ""},
        {"tradingsymbol": "BAD SYMBOL"},
        {"exchange": "N"},
        {"producttype": ""},
        {"quantity": "-1"},
        {"filledshares": "bad"},
        {"unfilledshares": "-2"},
        {"filledshares": None, "unfilledshares": None},
        {"symboltoken": float("nan")},
        {"averageprice": "nan"},
        {"text": "bad\nmessage"},
    ],
)
def test_malformed_fno_order_rejected(changes) -> None:
    row = dict(_FNO_ORDER)
    row.update(changes)
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def _order_calls(transport: FakeTransport) -> list[tuple[str, str, bytes | None]]:
    return [call for call in transport.calls if call[1].endswith(ORDERS_PATH)]


def _detail_calls(transport: FakeTransport) -> list[tuple[str, str, bytes | None]]:
    return [
        call for call in transport.calls if call[1].endswith(angel_one.GTT_DETAIL_PATH)
    ]


def test_orders_retries_retryable_http_statuses_with_bounded_backoff() -> None:
    sleeps: list[float] = []
    transport = _ScriptedTransport(
        order_responses=[
            (503, {"status": False}),
            (429, {"status": False}),
            (200, _ORDERS),
        ]
    )
    client = _client(transport, sleep=sleeps.append)
    client.login()
    snapshot = client.orders()
    assert len(snapshot.rows) == 1
    assert len(_order_calls(transport)) == 3
    assert sleeps == [0.25, 0.5]


def test_orders_retries_rate_limit_message_and_provider_unavailable() -> None:
    sleeps: list[float] = []
    transport = _ScriptedTransport(
        order_responses=[
            (200, {"status": False, "message": "Too many requests"}),
            PortfolioError("PROVIDER_UNAVAILABLE", "synthetic transport outage"),
            (200, _ORDERS),
        ]
    )
    client = _client(transport, sleep=sleeps.append)
    client.login()
    assert len(client.orders().rows) == 1
    assert len(_order_calls(transport)) == 3
    assert sleeps == [0.25, 0.5]


def test_orders_stops_after_max_retries() -> None:
    sleeps: list[float] = []
    transport = _ScriptedTransport(
        order_responses=[(503, {"status": False}) for _ in range(5)]
    )
    client = _client(transport, sleep=sleeps.append)
    client.login()
    with pytest.raises(PortfolioError) as error:
        client.orders()
    assert error.value.code == "PROVIDER_UNAVAILABLE"
    assert len(_order_calls(transport)) == 3
    assert sleeps == [0.25, 0.5]


@pytest.mark.parametrize(
    ("response", "expected_code"),
    [
        ((401, {"status": False}), "AUTH_FAILED"),
        ((403, {"status": False}), "AUTH_FAILED"),
        ((400, {"status": False}), "PROVIDER_UNAVAILABLE"),
        (
            (200, {"status": False, "message": "validation failed"}),
            "PROVIDER_UNAVAILABLE",
        ),
        (
            PortfolioError("MALFORMED_RESPONSE", "synthetic invalid"),
            "MALFORMED_RESPONSE",
        ),
        (PortfolioError("AUTH_FAILED", "synthetic auth"), "AUTH_FAILED"),
    ],
)
def test_orders_never_retries_non_retryable_errors(response, expected_code) -> None:
    sleeps: list[float] = []
    transport = _ScriptedTransport(order_responses=[response, (200, _ORDERS)])
    client = _client(transport, sleep=sleeps.append)
    client.login()
    with pytest.raises(PortfolioError) as error:
        client.orders()
    assert error.value.code == expected_code
    assert len(_order_calls(transport)) == 1
    assert sleeps == []


def test_checked_gtt_detail_retries_transient_and_recovers() -> None:
    sleeps: list[float] = []
    transport = _ScriptedTransport(
        gtt_pages={1: {"status": True, "data": [_gtt_row(1, status=None)]}},
        detail_responses=[
            (503, {"status": False}),
            (200, {"status": True, "data": _gtt_row(1)}),
        ],
    )
    client = _client(transport, sleep=sleeps.append)
    client.login()
    snapshot = client.checked_gtt_rules()
    assert snapshot.rows[0].status == "NEW"
    assert "GTT_STATUS_UNAVAILABLE" not in snapshot.limitations
    assert len(_detail_calls(transport)) == 2
    assert sleeps == [0.25]


def test_checked_gtt_detail_never_retries_auth_failure() -> None:
    sleeps: list[float] = []
    transport = _ScriptedTransport(
        gtt_pages={1: {"status": True, "data": [_gtt_row(1, status=None)]}},
        detail_responses=[
            (401, {"status": False}),
            (200, {"status": True, "data": _gtt_row(1)}),
        ],
    )
    client = _client(transport, sleep=sleeps.append)
    client.login()
    snapshot = client.checked_gtt_rules()
    assert snapshot.rows[0].status is None
    assert "GTT_STATUS_UNAVAILABLE" in snapshot.limitations
    assert len(_detail_calls(transport)) == 1
    assert sleeps == []


_LIVE_NFO_UNKNOWN_TYPE_ORDER = {
    "orderid": "201020000000082",
    "uniqueorderid": "order-uuid-live-unknown",
    "exchangeorderid": "1100000000048360",
    "parentorderid": "",
    "tradingsymbol": "MIDCPNIFTY24JAN12000CE",
    "exchange": "NFO",
    "symboltoken": "123457",
    "transactiontype": "SELL",
    "ordertype": None,
    "producttype": "CARRYFORWARD",
    "variety": "NORMAL",
    "orderstatus": "",
    "status": "",
    "text": "",
    "quantity": "65",
    "filledshares": "0",
    "unfilledshares": "0",
    "price": "125.50",
    "triggerprice": "0",
    "averageprice": "0",
    "duration": "DAY",
    "updatetime": "29-Dec-2026 15:01:00",
    "exchtime": "29-Dec-2026 15:01:00",
}


def test_live_nfo_unknown_ordertype_and_blank_status_do_not_poison_book() -> None:
    payload = {
        "status": True,
        "data": [dict(_LIVE_NFO_UNKNOWN_TYPE_ORDER), dict(_FNO_ORDER)],
    }
    snapshot = _logged_in(FakeTransport(orders=payload)).orders()
    assert len(snapshot.rows) == 2
    live = snapshot.rows[0]
    assert live.order_id == "order-uuid-live-unknown"
    assert live.symbol == "MIDCPNIFTY24JAN12000CE"
    assert live.exchange == "NFO"
    assert live.product_type == "CARRYFORWARD"
    assert live.order_type == "UNKNOWN"
    assert live.status == "UNKNOWN"
    assert live.quantity == 65
    assert live.filled_quantity == 0
    assert live.pending_quantity == 0
    sibling = snapshot.rows[1]
    assert sibling.order_type == "LIMIT"
    assert sibling.status == "OPEN"
    assert sibling.quantity == 50
    assert snapshot.limitations == ()

    blank_type = dict(
        _LIVE_NFO_UNKNOWN_TYPE_ORDER,
        ordertype="",
        uniqueorderid="order-uuid-live-blank",
    )
    blank_snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [blank_type]})
    ).orders()
    assert blank_snapshot.rows[0].order_type == "UNKNOWN"
    assert blank_snapshot.rows[0].status == "UNKNOWN"


def test_non_string_order_type_and_status_rejected() -> None:
    for changes in ({"ordertype": 123}, {"orderstatus": 123}, {"status": 123}):
        row = dict(_FNO_ORDER)
        row.update(changes)
        with pytest.raises(PortfolioError) as error:
            _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
        assert error.value.code == "MALFORMED_RESPONSE"


@pytest.mark.parametrize(
    ("quantity", "filled", "unfilled", "status"),
    [
        ("50", "51", "0", "complete"),
        ("50", "10", "50", "open"),
        ("50", "0", "51", "open"),
        ("50", "1.5", "48.5", "complete"),
        ("50.5", "50", "0", "complete"),
        ("50", "51", "0", "cancelled"),
    ],
)
def test_order_quantity_invariants_rejected(quantity, filled, unfilled, status) -> None:
    row = dict(_FNO_ORDER)
    row.update(
        quantity=quantity,
        filledshares=filled,
        unfilledshares=unfilled,
        orderstatus=status,
    )
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


@pytest.mark.parametrize("status", ["cancelled", "rejected", "expired", "failed"])
def test_terminal_unfilled_status_does_not_infer_fill_from_zero_pending(
    status,
) -> None:
    row = dict(_FNO_ORDER)
    row.update(
        quantity="50",
        filledshares=None,
        unfilledshares="0",
        orderstatus=status,
    )
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


@pytest.mark.parametrize(
    ("quantity", "filled", "unfilled", "status", "expected_filled", "expected_pending"),
    [
        ("50", "0", "50", "open", 0, 50),
        ("50", "10", "40", "open", 10, 40),
        ("50", "50", "0", "complete", 50, 0),
        ("50", "50", "0", "traded", 50, 0),
        ("50", "0", "0", "cancelled", 0, 0),
        ("50", "10", "40", "cancelled", 10, 40),
        ("50", "0", "0", "rejected", 0, 0),
    ],
)
def test_valid_status_aware_order_quantities_accepted(
    quantity, filled, unfilled, status, expected_filled, expected_pending
) -> None:
    row = dict(_FNO_ORDER)
    row.update(
        quantity=quantity,
        filledshares=filled,
        unfilledshares=unfilled,
        orderstatus=status,
    )
    snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [row]})
    ).orders()
    parsed = snapshot.rows[0]
    assert parsed.quantity == int(quantity)
    assert parsed.filled_quantity == expected_filled
    assert parsed.pending_quantity == expected_pending


@pytest.mark.parametrize(
    ("filled", "unfilled", "status", "expected_filled", "expected_pending"),
    [
        (None, "50", "open", 0, 50),
        ("50", None, "open", 50, 0),
        (None, "0", "complete", 50, 0),
        ("50", None, "complete", 50, 0),
    ],
)
def test_missing_one_order_quantity_derived_strictly_by_status(
    filled, unfilled, status, expected_filled, expected_pending
) -> None:
    row = dict(_FNO_ORDER)
    row.update(
        quantity="50",
        filledshares=filled,
        unfilledshares=unfilled,
        orderstatus=status,
    )
    snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [row]})
    ).orders()
    parsed = snapshot.rows[0]
    assert parsed.filled_quantity == expected_filled
    assert parsed.pending_quantity == expected_pending


def _order_with(**changes: object) -> dict[str, object]:
    row = dict(_ORDERS["data"][0])
    row.update(changes)
    return row


@pytest.mark.parametrize(
    "changes",
    [
        {"orderstatus": "complete", "status": "cancelled"},
        {"orderstatus": "cancelled", "status": "complete"},
        {"ordertype": "LIMIT", "order_type": "MARKET"},
        {"ordertype": "MARKET", "order_type": "LIMIT"},
        {"filledshares": "10", "filled_quantity": "9"},
        {"filledshares": "9", "filled_quantity": "10"},
        {"unfilledshares": "0", "pending_quantity": "1"},
        {"unfilledshares": "1", "pending_quantity": "0"},
        {"price": "100.00", "price_paise": "9999"},
        {"price": "99.99", "price_paise": "10000"},
        {"price": "100.00", "limit_price": "99.99"},
        {"limit_price": "99.99", "price_paise": "10000"},
    ],
)
def test_conflicting_order_aliases_rejected(changes: dict[str, object]) -> None:
    row = _order_with(**changes)
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_equivalent_order_aliases_accepted() -> None:
    row = _order_with(
        status=" complete ",
        order_type=" limit ",
        filled_quantity="10.0",
        pending_quantity="0.0",
        price_paise="10000",
        limit_price="100.0",
        limit_price_paise="10000.0",
        trigger_price="0.0",
        trigger_price_paise="0",
        average_fill_price="100.5",
        average_fill_price_paise="10050",
    )
    snapshot = _logged_in(
        FakeTransport(orders={"status": True, "data": [row]})
    ).orders()
    parsed = snapshot.rows[0]
    assert parsed.status == "COMPLETE"
    assert parsed.order_type == "LIMIT"
    assert parsed.quantity == 10
    assert parsed.filled_quantity == 10
    assert parsed.pending_quantity == 0
    assert parsed.price == Decimal("100.00")
    assert parsed.trigger_price is None
    assert parsed.average_fill_price == Decimal("100.50")


def test_blank_order_alias_fallbacks_preserved() -> None:
    row = _order_with(
        status="",
        order_type=None,
        filled_quantity=None,
        pending_quantity="",
        price_paise=None,
        limit_price="",
    )
    parsed = (
        _logged_in(FakeTransport(orders={"status": True, "data": [row]}))
        .orders()
        .rows[0]
    )
    assert parsed.status == "COMPLETE"
    assert parsed.order_type == "LIMIT"
    assert parsed.filled_quantity == 10
    assert parsed.pending_quantity == 0
    assert parsed.price == Decimal("100.00")


def test_zero_total_order_quantity_rejected() -> None:
    row = _order_with(quantity="0", filledshares="0", unfilledshares="0")
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


@pytest.mark.parametrize("status", ["cancelled", "rejected", "expired", "failed"])
def test_terminal_order_missing_pending_quantity_rejected(status: str) -> None:
    row = dict(_FNO_ORDER)
    row.update(
        orderstatus=status,
        filledshares="0",
        unfilledshares=None,
    )
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_shared_quantity_resolver_positive_total_and_terminal_pending() -> None:
    assert angel_one.resolve_order_quantities(
        status="CANCELLED",
        quantity=Decimal("50"),
        filled_quantity=Decimal("0"),
        pending_quantity=Decimal("0"),
    ) == (Decimal(0), Decimal(0))
    for status in ("COMPLETE", "OPEN", "CANCELLED"):
        with pytest.raises(ValueError):
            angel_one.resolve_order_quantities(
                status=status,
                quantity=Decimal("0"),
                filled_quantity=Decimal("0"),
                pending_quantity=Decimal("0"),
            )
    for status in ("CANCELLED", "REJECTED", "EXPIRED", "FAILED", "UNKNOWN"):
        with pytest.raises(ValueError):
            angel_one.resolve_order_quantities(
                status=status,
                quantity=Decimal("50"),
                filled_quantity=Decimal("0"),
                pending_quantity=None,
            )


@pytest.mark.parametrize(
    "changes",
    [
        {"fillprice": "175.00", "price_paise": "17499"},
        {"fillprice": "175.00", "price": "174.00"},
        {"fillprice": "174.00", "price_paise": "17500"},
    ],
)
def test_conflicting_trade_price_aliases_rejected(
    changes: dict[str, object],
) -> None:
    row = dict(_TRADES["data"][0])
    row.update(changes)
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(trades={"status": True, "data": [row]})).trades()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_equivalent_trade_price_aliases_accepted() -> None:
    row = dict(_TRADES["data"][0])
    row.update(price_paise="17500", price="175.0")
    snapshot = _logged_in(
        FakeTransport(trades={"status": True, "data": [row]})
    ).trades()
    assert snapshot.rows[0].price == Decimal("175.00")


def test_order_status_message_alias_matches_text_equivalently() -> None:
    row = _order_with(text="", status_message="Order modified")
    parsed = (
        _logged_in(FakeTransport(orders={"status": True, "data": [row]}))
        .orders()
        .rows[0]
    )
    assert parsed.status_message == "Order modified"
    conflicting = _order_with(text="Order modified", status_message="Other text")
    with pytest.raises(PortfolioError) as error:
        _logged_in(
            FakeTransport(orders={"status": True, "data": [conflicting]})
        ).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_exact_paise_alias_equivalence_has_no_decimal_rounding() -> None:
    equivalent = _order_with(
        price="100.0000000000000000000000000000",
        price_paise="10000",
    )
    parsed = (
        _logged_in(FakeTransport(orders={"status": True, "data": [equivalent]}))
        .orders()
        .rows[0]
    )
    assert parsed.price == Decimal("100.00")
    for price in (
        "100.0000000000000000000000000001",
        "100.005",
    ):
        row = _order_with(price=price)
        with pytest.raises(PortfolioError) as error:
            _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
        assert error.value.code == "MALFORMED_RESPONSE"


@pytest.mark.parametrize(
    "changes",
    [
        {"parent_order_id": "parent-a", "parentorderid": "parent-b"},
        {"parent_order_id": "parent-b", "parentorderid": "parent-a"},
        {"reported_at": "2026-11-25T11:00:00+05:30"},
        {
            "reported_at": "2026-11-25T10:00:00+05:30",
            "updatetime": "26-Nov-2026 10:00:00",
        },
        {"symbol": "OTHER"},
        {"tradingsymbol": "OTHER-EQ", "symbol": "EXAMPLE1"},
        {"side": "SELL"},
        {"transactiontype": "SELL", "side": "BUY"},
        {"product_type": "INTRADAY"},
        {"producttype": "INTRADAY", "product_type": "DELIVERY"},
        {"symboltoken": "1001", "symbol_token": "1002"},
        {"symboltoken": "1002", "symbol_token": "1001"},
    ],
)
def test_conflicting_order_identity_aliases_rejected(
    changes: dict[str, object],
) -> None:
    row = _order_with(**changes)
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(orders={"status": True, "data": [row]})).orders()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_equivalent_order_identity_aliases_accepted() -> None:
    row = _order_with(
        parent_order_id="parent-syn-1",
        parentorderid="parent-syn-1",
        reported_at="2026-11-25T10:00:00+05:30",
        symbol="EXAMPLE1",
        side=" buy ",
        product_type="DELIVERY",
        symbol_token="1001",  # noqa: S106 - synthetic token
    )
    parsed = (
        _logged_in(FakeTransport(orders={"status": True, "data": [row]}))
        .orders()
        .rows[0]
    )
    assert parsed.parent_order_id == "parent-syn-1"
    assert parsed.reported_at == "25-Nov-2026 10:00:00"
    assert parsed.order_type == "LIMIT"


def test_order_null_or_blank_parent_alias_does_not_mask_raw_parent() -> None:
    for nullish in (None, ""):
        row = _order_with(parentorderid="parent-syn-1", parent_order_id=nullish)
        parsed = (
            _logged_in(FakeTransport(orders={"status": True, "data": [row]}))
            .orders()
            .rows[0]
        )
        assert parsed.parent_order_id == "parent-syn-1"


def test_order_distinct_exchange_timestamp_is_not_treated_as_update_alias() -> None:
    row = _order_with(
        updatetime="25-Nov-2026 10:00:00",
        exchtime="25-Nov-2026 09:59:00",
        reported_at="2026-11-25T10:00:00+05:30",
    )
    parsed = (
        _logged_in(FakeTransport(orders={"status": True, "data": [row]}))
        .orders()
        .rows[0]
    )
    assert parsed.reported_at == "25-Nov-2026 10:00:00"


@pytest.mark.parametrize(
    "changes",
    [
        {"quantity": "2"},
        {"quantity": "1", "fillsize": "2"},
        {"side": "SELL"},
        {"side": "BUY", "transactiontype": "SELL"},
        {"product_type": "INTRADAY"},
        {"product_type": "DELIVERY", "producttype": "INTRADAY"},
        {"symbol": "OTHER"},
        {"symbol": "EXAMPLE2", "tradingsymbol": "OTHER-EQ"},
        {"symboltoken": "tok-a", "symbol_token": "tok-b"},
        {"symboltoken": "tok-b", "symbol_token": "tok-a"},
        {"trade_id": "other", "fillid": "50005750"},
        {"trade_id": "50005750", "fillid": "other"},
        {"order_id": "other", "orderid": "201020000000095"},
        {"order_id": "201020000000095", "orderid": "other"},
        {"price_paise": "17499"},
        {"price_paise": "17500", "fillprice": "174.00"},
        {"tradevalue": "174.99"},
        {"trade_value_paise": "17499"},
        {"tradevalue": "175.00", "trade_value_paise": "17499"},
        {"trade_value_paise": "17500", "tradevalue": "174.99"},
        {"reported_at": "2026-11-25T13:27:54+05:30"},
        {"reported_at": "2026-11-25T13:27:53+05:30", "filltime": "13:27:54"},
        {"tradevalue": "175.005"},
        {"fillprice": "175.005"},
        {"quantity": "1.5"},
    ],
)
def test_conflicting_or_malformed_trade_aliases_rejected(
    changes: dict[str, object],
) -> None:
    row = dict(_TRADES["data"][0])
    row.update(changes)
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(trades={"status": True, "data": [row]})).trades()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_equivalent_trade_aliases_accepted() -> None:
    row = dict(_TRADES["data"][0])
    row.update(
        quantity="1.0",
        side=" buy ",
        product_type="DELIVERY",
        symbol="EXAMPLE2",
        symbol_token="tok-syn-1",  # noqa: S106 - synthetic token
        symboltoken="tok-syn-1",
        trade_id="50005750",
        order_id="201020000000095",
        price_paise="17500",
        price="175.0",
        trade_value_paise="17500",
        reported_at="2026-11-25T13:27:53+05:30",
    )
    parsed = (
        _logged_in(FakeTransport(trades={"status": True, "data": [row]}))
        .trades()
        .rows[0]
    )
    assert parsed.trade_id == "50005750"
    assert parsed.order_id == "201020000000095"
    assert parsed.symbol == "EXAMPLE2-EQ"
    assert parsed.symbol_token == "tok-syn-1"  # noqa: S105 - synthetic token
    assert parsed.side == "BUY"
    assert parsed.product_type == "DELIVERY"
    assert parsed.quantity == 1
    assert parsed.price == Decimal("175.00")
    assert parsed.trade_value == Decimal("175.00")
    assert parsed.reported_at == "2026-11-25T13:27:53+05:30"


def test_trade_gross_value_exact_decimal_validation() -> None:
    row = dict(_TRADES["data"][0], fillsize="3", fillprice="33.33", tradevalue="99.99")
    parsed = (
        _logged_in(FakeTransport(trades={"status": True, "data": [row]}))
        .trades()
        .rows[0]
    )
    assert parsed.trade_value == Decimal("99.99")
    bad = dict(row, tradevalue="100.00")
    with pytest.raises(PortfolioError) as error:
        _logged_in(FakeTransport(trades={"status": True, "data": [bad]})).trades()
    assert error.value.code == "MALFORMED_RESPONSE"


def test_fractional_weighted_averageprice_preserved_without_relaxing_paise_prices() -> (
    None
):
    row = _order_with(
        averageprice="100.125",
        average_fill_price="100.125",
        average_fill_price_paise="10012.5",
    )
    parsed = (
        _logged_in(FakeTransport(orders={"status": True, "data": [row]}))
        .orders()
        .rows[0]
    )
    assert parsed.average_fill_price == Decimal("100.125")
    for changes in (
        {"averageprice": "100.125", "average_fill_price_paise": "10012.4"},
        {"averageprice": "100.125", "average_fill_price": "100.126"},
    ):
        conflicting = _order_with(**changes)
        with pytest.raises(PortfolioError) as error:
            _logged_in(
                FakeTransport(orders={"status": True, "data": [conflicting]})
            ).orders()
        assert error.value.code == "MALFORMED_RESPONSE"
