"""Authenticate daily BSE instrument IDs against an independently retained roster."""

import csv
import hashlib
import io
import re
from dataclasses import replace

PINS = {
    "2026-12-18": "2476d9ee17de7ab47fcc23c3dc07fe17beaa636b7616c34b66a95b62cd72c377"
}


def parse(raw, day, members):
    if hashlib.sha256(raw).hexdigest() != PINS.get(str(day)):
        raise ValueError("unverified exchange file")
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    lookup = {}
    for row in rows:
        key = row["FinInstrmId"]
        if (
            row["TradDt"] != str(day)
            or row["BizDt"] != str(day)
            or row["Src"] != "BSE"
            or row["Sgmt"] != "CM"
            or key in lookup
            or not key.isdigit()
        ):
            raise ValueError("ambiguous exchange data")
        isin = row["ISIN"]
        mapped = None
        if (
            row["FinInstrmTp"] == "STK"
            and re.fullmatch("IN[A-Z0-9]{10}", isin)
            and isin in members
        ):
            mapped = (row["TckrSymb"], members[isin][0])
        lookup[key] = mapped
    return lookup


def load(root, day, members):
    path = (
        root
        / "agent-research"
        / "bse-identity"
        / f"BhavCopy_BSE_CM_0_0_0_{day:%Y%m%d}_F_0000.CSV"
    )
    if str(day) not in PINS or not path.is_file():
        return {}
    if path.is_symlink() or path.stat().st_size > 8000000:
        raise ValueError("invalid exchange file")
    return parse(path.read_bytes(), day, members)


def linked_token(trade, orders):
    matched = [o for o in orders if o.trade_order_id == trade.order_id]
    if len(matched) != 1:
        return None
    order = matched[0]
    if (
        any(
            getattr(order, k) != getattr(trade, k)
            for k in ("symbol", "exchange", "product_type", "side")
        )
        or trade.quantity > order.filled_quantity
    ):
        return None
    return order.symbol_token


def resolve(row, lookup, orders=None):
    if row.exchange != "BSE":
        return row
    token = row.symbol_token
    if orders is not None:
        linked = linked_token(row, orders)
        if not linked or (token and token != linked):
            return row
        token = linked
    pair = lookup.get(token)
    if pair is None or pair[0] != row.symbol:
        return row
    return replace(row, symbol=pair[1] + "-EQ", exchange="NSE", symbol_token=None)
