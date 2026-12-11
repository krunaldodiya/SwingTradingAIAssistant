"""Plan 93: portfolio reconcile-paper going-forward audit (fake connector)."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from swing_trading_ai_assistant.portfolio import cli as cli_module
from swing_trading_ai_assistant.portfolio.records import (
    Section,
    TradeRecord,
    TradesSnapshot,
)


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()


def _trade(
    symbol: str,
    *,
    side: str = "BUY",
    qty: str = "10",
    price: str = "101.00",
    token: str | None = "111",  # noqa: S107 - synthetic symbol token
) -> TradeRecord:
    q = Decimal(qty)
    p = Decimal(price)
    return TradeRecord(
        trade_id="t1",
        order_id="o1",
        symbol=symbol,
        exchange="NSE",
        symbol_token=token,
        side=side,
        product_type="DELIVERY",
        quantity=q,
        price=p,
        trade_value=q * p,
        reported_at="10:15:00",
    )


class _FakeClient:
    broker = "ANGEL_ONE"
    capabilities = frozenset({Section.TRADES})
    authenticated_client_code = None

    def __init__(self, rows) -> None:
        self._rows = tuple(rows)
        self.logins = 0
        self.trades_calls = 0

    def login(self) -> None:
        self.logins += 1

    def trades(self) -> TradesSnapshot:
        self.trades_calls += 1
        return TradesSnapshot(
            rows=self._rows, limitations=(), retrieved_at="2026-12-11T10:00:00+00:00"
        )


def _run(monkeypatch, tmp_path, rows, planned):
    account = type("Account", (), {"account_id": "angel-main", "broker": "ANGEL_ONE"})()
    client = _FakeClient(rows)
    monkeypatch.setattr(
        cli_module, "_open_client", lambda root, account_id: (account, client)
    )
    planned_map = {
        (str(rec["symbol"]), str(rec["entry_session"]), "bharatstock"): rec
        for rec in planned
    }
    monkeypatch.setattr(cli_module, "_load_existing_events", lambda root: planned_map)
    code = cli_module.main(
        [
            "reconcile-paper",
            "--storage-root",
            str(tmp_path),
            "--account",
            "angel-main",
            "--output",
            "json",
        ]
    )
    return code, client


def test_reconcile_matches_vwap_and_lists_gaps(monkeypatch, tmp_path, capsys):
    today = _today()
    planned = [
        {
            "symbol": "AAA",
            "entry_session": today,
            "open_next_session_entry": "100",
            "entry_price_inr": "99",
        },
        {
            "symbol": "BBB",
            "entry_session": today,
            "open_next_session_entry": "50",
            "entry_price_inr": "50",
        },
        {
            "symbol": "OLD",
            "entry_session": "2020-01-01",
            "open_next_session_entry": "10",
            "entry_price_inr": "10",
        },
    ]
    rows = [
        _trade("AAA-EQ", qty="10", price="101.00"),
        _trade("AAA-EQ", qty="10", price="103.00"),
        _trade("AAA-EQ", side="SELL", qty="5", price="104.00"),
        _trade("CCC-EQ", qty="7", price="20.00", token="333"),  # noqa: S106 - synthetic token
    ]
    code, client = _run(monkeypatch, tmp_path, rows, planned)
    assert code == 0
    assert client.trades_calls == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "portfolio-reconcile-paper@v1"
    assert payload["entry_session"] == today
    assert len(payload["matched"]) == 1
    matched = payload["matched"][0]
    assert matched["symbol"] == "AAA"
    assert matched["fill_vwap_inr"] == 102.0
    assert matched["slippage_bps"] == 200.0
    assert matched["filled_qty"] == 20.0
    assert matched["planned_source"] == "OPEN_NEXT_SESSION"
    assert payload["missed_planned"] == ["BBB"]
    assert payload["unmatched_fills"] == ["CCC"]


def test_reconcile_planned_price_unavailable_label(monkeypatch, tmp_path, capsys):
    today = _today()
    planned = [
        {
            "symbol": "DDD",
            "entry_session": today,
            "open_next_session_entry": "",
            "entry_price_inr": "0",
        }
    ]
    rows = [_trade("DDD-EQ", qty="5", price="25.00", token="444")]  # noqa: S106 - synthetic token
    code, _client = _run(monkeypatch, tmp_path, rows, planned)
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["matched"][0]["slippage_bps"] is None
    assert "PLANNED_PRICE_UNAVAILABLE" in payload["matched"][0]["labels"]


def test_reconcile_trades_unsupported_exit1(monkeypatch, tmp_path):
    account = type("Account", (), {"account_id": "x", "broker": "ANGEL_ONE"})()
    client = _FakeClient([])
    client.capabilities = frozenset({Section.HOLDINGS})
    monkeypatch.setattr(
        cli_module, "_open_client", lambda root, account_id: (account, client)
    )
    code = cli_module.main(
        [
            "reconcile-paper",
            "--storage-root",
            str(tmp_path),
            "--account",
            "x",
            "--output",
            "json",
        ]
    )
    assert code == 1
