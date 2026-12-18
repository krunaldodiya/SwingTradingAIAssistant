import hashlib
import json
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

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


def test_public_capture_persists_only_valid_same_day_evidence(tmp_path):
    day = date(2026, 1, 2)
    header = b"TradDt,BizDt,Src,Sgmt,FinInstrmId,FinInstrmTp,ISIN,TckrSymb\n"
    row = b"2026-01-02,2026-01-02,BSE,CM,100,STK,IN0000000001,B\n"
    members = {"IN0000000001": ("N", "Tech")}

    class Source:
        redirect = False
        data = header + row

        def get(self, url, headers):
            assert headers == {}
            assert (
                url
                == "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20260102_F_0000.CSV"
            )
            return SimpleNamespace(
                request_url=url,
                response_url="https://example.org" if self.redirect else url,
                status_code=200,
                body=self.data,
            )

    source = Source()

    def run(hour=15):
        return identity.capture(
            tmp_path,
            day,
            members,
            transport=source,
            clock=lambda: datetime(2026, 1, 2, hour, tzinfo=UTC),
        )

    source.redirect = True
    with pytest.raises(ValueError, match="response"):
        run()
    source.redirect = False
    with pytest.raises(ValueError, match="date"):
        run(19)
    assert not list(tmp_path.iterdir())
    lookup, receipt = run()
    assert lookup == {"100": ("B", "N")}
    assert receipt["sha256"] == hashlib.sha256(source.data).hexdigest()
    assert run() == (lookup, receipt)
    source.data = header + row.replace(b",B\n", b",C\n")
    with pytest.raises(ValueError, match="conflicting"):
        run()
    assert next(tmp_path.rglob("*.CSV")).read_bytes() == header + row
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 2
    directory = tmp_path / "agent-research" / "bse-identity"
    path = directory / f"{day}.json"
    path.touch(mode=0o600)
    future = max(datetime.now(UTC), datetime(2026, 1, 2, tzinfo=UTC)) + timedelta(
        days=2
    )
    path.write_bytes(json.dumps(receipt, sort_keys=True).encode())
    assert identity.retained(tmp_path, day, members, future) == (lookup, receipt)
    with pytest.raises(ValueError, match="late"):
        identity.retained(tmp_path, day, members, datetime(2025, 1, 1, tzinfo=UTC))
    with pytest.raises(ValueError, match="receipt"):
        identity.retained(tmp_path, day, {}, future)
    path.write_bytes(json.dumps(receipt | {"instruments": 10}, sort_keys=True).encode())
    with pytest.raises(ValueError, match="receipt"):
        identity.retained(tmp_path, day, members, future)
    path.write_bytes(json.dumps(receipt, sort_keys=True).encode())
    checksum = next(directory.glob("*.sha256"))
    checksum.write_bytes(b"0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        identity.retained(tmp_path, day, members, future)
    checksum.unlink()
    checksum.symlink_to(path)
    with pytest.raises(ValueError, match="unsafe"):
        identity.retained(tmp_path, day, members, future)
