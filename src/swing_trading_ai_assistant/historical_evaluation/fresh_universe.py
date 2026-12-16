"""Retain official same-session Nifty constituent evidence."""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
import urllib.request
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

from ..market_data.corporate_actions import (
    _valid_isin,  # pyright: ignore[reportPrivateUsage]
)
from ..market_data.historical_nifty_universe import read_historic_nifty_universe

URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv"
NIFTY500_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
NIFTY500_ARCHIVE = Path("universe_snapshots/nifty100-nifty500.json")
NIFTY500_CURRENT = Path("universe_snapshots/nifty500-current.json")
IST = timezone(timedelta(hours=5, minutes=30))


def pairs(raw: bytes) -> dict[str, str]:
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    result: dict[str, str] = {}
    for row in rows:
        symbol = row["Symbol"].strip()
        isin = row["ISIN Code"].strip()
        if (
            not symbol
            or symbol in result
            or not _valid_isin(isin)
            or row["Series"].strip() != "EQ"
        ):
            raise ValueError("invalid constituent identity")
        result[symbol] = isin
    if len(result) != 200 or len(set(result.values())) != 200:
        raise ValueError("invalid constituent count")
    return result


def nifty500_rows(raw: bytes) -> dict[str, tuple[str, str, str]]:
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    result: dict[str, tuple[str, str, str]] = {}
    for row in rows:
        symbol, isin = row["Symbol"].strip(), row["ISIN Code"].strip()
        series, industry = row["Series"].strip(), row["Industry"].strip()
        placeholder = symbol.startswith("DUMMY") and re.fullmatch(
            r"DUM[A-Z0-9]{9}", isin
        )
        if (
            not re.fullmatch(r"[A-Z0-9][A-Z0-9.&_-]{0,31}", symbol)
            or symbol in result
            or not (_valid_isin(isin) or placeholder)
            or (series not in {"EQ", "BE", "RR"} and not placeholder)
        ):
            raise ValueError("invalid Nifty 500 constituent")
        result[symbol] = (isin, series, industry or "Unknown")
    if len(result) not in {500, 501} or len({v[0] for v in result.values()}) != len(
        result
    ):
        raise ValueError("invalid Nifty 500 constituent count or duplicate ISIN")
    return result


def is_supported_eq(member: tuple[str, str, str]) -> bool:
    """Admit traded equity identities, excluding exchange placeholders even in EQ."""
    return member[1] == "EQ" and _valid_isin(member[0])


def read_nifty500(root: Path, *, day: date | None = None, allow_archive: bool = False):
    path = root / NIFTY500_CURRENT
    if not path.exists() and allow_archive and day is None:
        path = root / NIFTY500_ARCHIVE
    if path.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError("unsafe Nifty 500 evidence")
    value = cast(dict[str, Any], json.loads(path.read_bytes()))
    raw = base64.b64decode(value["nifty500_source_csv_base64"], validate=True)
    retrieved = datetime.fromisoformat(value["retrieved_at"])
    digest = hashlib.sha256(raw).hexdigest()
    if (
        value["nifty500_source_url"] != NIFTY500_URL
        or value["nifty500_source_sha256"] != digest
        or retrieved.utcoffset() is None
        or retrieved > datetime.now(UTC)
        or (day is not None and retrieved.astimezone(IST).date() != day)
    ):
        raise ValueError("Nifty 500 source mismatch or stale source")
    if path == root / NIFTY500_CURRENT:
        record = (
            path.parent
            / "same-session-nifty500"
            / f"{value['same_session_record_sha256']}.json"
        )
        encoded = dict(value)
        encoded.pop("same_session_record_sha256")
        if (
            value["schema"] != "same-session-nifty500-source@v1"
            or value["session"] != retrieved.astimezone(IST).date().isoformat()
            or not re.fullmatch(r"[0-9a-f]{64}", value["same_session_record_sha256"])
            or record.is_symlink()
            or hashlib.sha256(record.read_bytes()).hexdigest()
            != value["same_session_record_sha256"]
            or json.loads(record.read_bytes()) != encoded
        ):
            raise ValueError("Nifty 500 capture identity mismatch")
    return nifty500_rows(raw), value, path


def capture_nifty500(root: Path, day: date, raw: bytes, retrieved: datetime) -> str:
    from tempfile import NamedTemporaryFile  # noqa: PLC0415 - atomic pointer only

    if retrieved.utcoffset() is None or retrieved.astimezone(IST).date() != day:
        raise ValueError("source is not from requested session")
    nifty500_rows(raw)
    record = {
        "schema": "same-session-nifty500-source@v1",
        "nifty500_source_url": NIFTY500_URL,
        "nifty500_source_sha256": hashlib.sha256(raw).hexdigest(),
        "nifty500_source_csv_base64": base64.b64encode(raw).decode(),
        "retrieved_at": retrieved.astimezone(UTC).isoformat(),
        "session": day.isoformat(),
    }
    current = root / NIFTY500_CURRENT
    directory = current.parent / "same-session-nifty500"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        directory.is_symlink()
        or current.parent.is_symlink()
        or directory.stat().st_uid != os.geteuid()
    ):
        raise ValueError("unsafe universe evidence directory")
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(encoded).hexdigest()
    target = directory / f"{digest}.json"
    try:
        fd = os.open(
            target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600
        )
    except FileExistsError:
        if target.is_symlink() or target.read_bytes() != encoded:
            raise ValueError("conflicting source record") from None
    else:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    with NamedTemporaryFile("w", dir=current.parent, delete=False) as handle:
        try:
            json.dump(
                {**record, "same_session_record_sha256": digest}, handle, sort_keys=True
            )
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(handle.name, current)
        finally:
            Path(handle.name).unlink(missing_ok=True)
    return digest


def capture(root: Path, day: date, raw: bytes, retrieved: datetime) -> str:
    if retrieved.utcoffset() is None or retrieved.astimezone(IST).date() != day:
        raise ValueError("source is not from requested session")
    old = read_historic_nifty_universe(root)
    if pairs(raw) != pairs(old.nifty200_source_csv):
        raise ValueError("current constituents differ from scan universe")
    record = {
        "schema": "same-session-nifty200-source@v1",
        "source_url": URL,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "source_csv_base64": base64.b64encode(raw).decode(),
        "retrieved_at": retrieved.astimezone(UTC).isoformat(),
        "session": day.isoformat(),
    }
    encoded = json.dumps(
        record, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    identity = hashlib.sha256(encoded).hexdigest()
    directory = root / "universe_snapshots" / "same-session-nifty200"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.geteuid():
        raise ValueError("unsafe universe evidence directory")
    target = directory / f"{identity}.json"
    try:
        fd = os.open(
            target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600
        )
    except FileExistsError:
        if target.is_symlink() or target.read_bytes() != encoded:
            raise ValueError("conflicting source record") from None
        return identity
    with os.fdopen(fd, "wb") as output:
        output.write(encoded)
        output.flush()
        os.fsync(output.fileno())
    return identity


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--session", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--universe", choices=("nifty500", "nifty200"), default="nifty500"
    )
    args = parser.parse_args()
    url = NIFTY500_URL if args.universe == "nifty500" else URL
    request = urllib.request.Request(  # noqa: S310 - fixed official endpoint
        url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - fixed official endpoint
        if response.geturl() != url:
            raise ValueError("unexpected source redirect")
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("source response too large")
    handler = capture_nifty500 if args.universe == "nifty500" else capture
    print(handler(args.storage_root, args.session, raw, datetime.now(UTC)))


if __name__ == "__main__":
    main()
