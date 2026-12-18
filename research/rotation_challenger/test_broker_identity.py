import hashlib
from dataclasses import dataclass, replace
from datetime import date

import broker_identity as identity
import pytest


@dataclass(frozen=True)
class Record:
    symbol: str = "B"
    exchange: str = "BSE"
    symbol_token: str | None = str(100)
    order_id: str = "trade"
    trade_order_id: str = "trade"
    product_type: str = "DELIVERY"
    side: str = "BUY"
    quantity: int = 2
    filled_quantity: int = 2


def test_alias_chain():
    lookup = {"100": ("B", "N")}
    order = Record()
    trade = replace(order, symbol_token=None)
    assert identity.resolve(trade, lookup, [order]).symbol == "N-EQ"
    assert identity.resolve(order, lookup).symbol == "N-EQ"
    for orders in (
        [],
        [order, order],
        [replace(order, side="SELL")],
        [replace(order, trade_order_id="X")],
        [replace(order, filled_quantity=1)],
    ):
        assert identity.resolve(trade, lookup, orders) is trade
    assert (
        identity.resolve(
            replace(trade, symbol_token=str(200)), lookup, [order]
        ).exchange
        == "BSE"
    )
    assert identity.resolve(replace(order, symbol="C"), lookup).exchange == "BSE"


def test_pinned_day_and_id(monkeypatch):
    day = date(2026, 1, 2)
    header = b"TradDt,BizDt,Src,Sgmt,FinInstrmId,FinInstrmTp,ISIN,TckrSymb\n"
    row = b"2026-01-02,2026-01-02,BSE,CM,100,STK,IN0000000001,B\n"
    members = {"IN0000000001": ("N", "sector")}
    monkeypatch.setitem(
        identity.PINS, str(day), hashlib.sha256(header + row).hexdigest()
    )
    assert identity.parse(header + row, day, members) == {"100": ("B", "N")}
    assert identity.parse(header + row, day, {}) == {"100": None}
    with pytest.raises(ValueError):
        identity.parse(header, day, members)
    for data in (header + row + row, header + row.replace(b"01-02", b"01-03")):
        monkeypatch.setitem(identity.PINS, str(day), hashlib.sha256(data).hexdigest())
        with pytest.raises(ValueError):
            identity.parse(data, day, members)
