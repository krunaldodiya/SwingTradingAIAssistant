"""Authenticate daily BSE instrument IDs against an independently retained roster."""

import csv
import hashlib
import io
import os
import re
from dataclasses import replace
from datetime import UTC, datetime
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from swing_trading_ai_assistant.market_data.http import UrllibHttpTransport

PINS = {
    "2026-12-18": "2476d9ee17de7ab47fcc23c3dc07fe17beaa636b7616c34b66a95b62cd72c377"
}


def parse(raw, day, members):
    if hashlib.sha256(raw).hexdigest() != PINS.get(str(day)):
        raise ValueError("unverified exchange file")
    return _rows(raw, day, members)


def _rows(raw, day, members):
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames):
        raise ValueError("ambiguous columns")
    lookup = {}
    for row in rows:
        key = row["FinInstrmId"]
        if (
            None in row
            or None in row.values()
            or row["TradDt"] != str(day)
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
    if not lookup:
        raise ValueError("empty exchange file")
    return lookup


def _publish(directory, name, data):
    target = directory / name
    with NamedTemporaryFile(dir=directory) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, target)
        except FileExistsError:
            if (
                target.is_symlink()
                or not target.is_file()
                or target.stat().st_size != len(data)
                or target.read_bytes() != data
            ):
                raise ValueError("conflicting exchange evidence") from None


def capture(root, day, members, *, transport=None, clock=lambda: datetime.now(UTC)):
    """Fetch only the session-wide public file. Retain immutable evidence without broker identifiers."""
    filename = f"BhavCopy_BSE_CM_0_0_0_{day:%Y%m%d}_F_0000.CSV"
    url = "https://www.bseindia.com/download/BhavCopy/Equity/" + filename
    client = transport or UrllibHttpTransport(
        max_body_bytes=8000000, timeout_seconds=15
    )
    response = client.get(url, {})
    received = clock()
    if (
        received.utcoffset() is None
        or received.astimezone(ZoneInfo("Asia/Kolkata")).date() != day
    ):
        raise ValueError("wrong acquisition date")
    if (
        response.status_code != 200
        or response.request_url != url
        or response.response_url != url
    ):
        raise ValueError("unverified exchange response")
    raw = response.body
    digest = hashlib.sha256(raw).hexdigest()
    lookup = parse(raw, day, members) if str(day) in PINS else _rows(raw, day, members)
    if not any(lookup.values()):
        raise ValueError("no roster overlap")
    directory = root
    for component in ("agent-research", "bse-identity"):
        directory = directory / component
        if directory.is_symlink():
            raise ValueError("unsafe evidence directory")
        directory.mkdir(mode=0o700, exist_ok=True)
    _publish(directory, filename, raw)
    receipt = {
        "url": url,
        "session": str(day),
        "sha256": digest,
        "received_at": received.isoformat(),
        "instruments": len(lookup),
    }
    _publish(directory, filename + ".sha256", digest.encode())
    return lookup, receipt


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
