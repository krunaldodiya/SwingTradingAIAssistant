"""Authenticate daily BSE instrument IDs against an independently retained roster."""

import csv
import hashlib
import io
import json
import os
import re
import stat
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


def _read(path, limit, cutoff):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o022
        or not 0 < info.st_size <= limit
        or info.st_mtime > cutoff.timestamp()
    ):
        raise ValueError("unsafe or late BSE evidence")
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as file:
        raw = file.read(limit + 1)
        after = os.fstat(file.fileno())
    if (
        info[0:7] != after[0:7]
        or info.st_ctime_ns != after.st_ctime_ns
        or len(raw) != info.st_size
        or path.lstat().st_ino != info.st_ino
    ):
        raise ValueError("BSE evidence changed")
    return raw


def retained(root, day, members, cutoff):
    """Revalidate all three public objects without downloading yesterday's file."""
    directory = root / "agent-research" / "bse-identity"
    if (
        cutoff.utcoffset() is None
        or directory.parent.is_symlink()
        or directory.is_symlink()
    ):
        raise ValueError("invalid evidence root or cutoff")
    name = f"BhavCopy_BSE_CM_0_0_0_{day:%Y%m%d}_F_0000.CSV"
    payload = _read(directory / f"{day}.json", 4096, cutoff)
    receipt = json.loads(payload)
    received = datetime.fromisoformat(receipt["received_at"])
    if (
        received.utcoffset() is None
        or received > cutoff
        or received.astimezone(ZoneInfo("Asia/Kolkata")).date() != day
    ):
        raise ValueError("invalid BSE receipt time")
    raw = _read(directory / name, 8000000, cutoff)
    digest = hashlib.sha256(raw).hexdigest()
    if _read(directory / (name + ".sha256"), 64, cutoff) != digest.encode():
        raise ValueError("BSE checksum mismatch")
    lookup = parse(raw, day, members) if str(day) in PINS else _rows(raw, day, members)
    expected = {
        "session": str(day),
        "received_at": receipt["received_at"],
        "instruments": len(lookup),
        "sha256": digest,
        "url": "https://www.bseindia.com/download/BhavCopy/Equity/" + name,
    }
    if (
        not any(lookup.values())
        or payload != json.dumps(expected, sort_keys=True).encode()
    ):
        raise ValueError("invalid BSE receipt")
    return lookup, expected
