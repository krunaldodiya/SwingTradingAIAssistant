"""Bind research decisions to the retained same-session Nifty 200 source."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

from ..market_data.corporate_actions import (
    _valid_isin,  # pyright: ignore[reportPrivateUsage]
)
from .fresh_universe import pairs as universe_pairs
from .fresh_universe import read_nifty500

_IST = timezone(timedelta(hours=5, minutes=30))
_ISIN = re.compile(r"INE[A-Z0-9]{9}\Z")
_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv"


def _fresh_source(
    root: Path, day: date, scan_at: datetime, original: bytes
) -> tuple[datetime, str, bytes, str] | None:
    directory = root / "universe_snapshots" / "same-session-nifty200"
    if directory.is_symlink() or not directory.is_dir():
        return None
    candidates: list[tuple[datetime, str, bytes, str]] = []
    for path in directory.glob("*.json"):
        try:
            if path.is_symlink() or path.stat().st_size > 2_000_000:
                continue
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != path.stem:
                continue
            value = json.loads(raw)
            source = base64.b64decode(value["source_csv_base64"], validate=True)
            stamp = datetime.fromisoformat(value["retrieved_at"].replace("Z", "+00:00"))
            if (
                value["schema"] != "same-session-nifty200-source@v1"
                or value["source_url"] != _URL
                or value["source_sha256"] != hashlib.sha256(source).hexdigest()
                or value["session"] != day.isoformat()
                or stamp.utcoffset() is None
                or stamp.astimezone(_IST).date() != day
                or stamp > scan_at
                or universe_pairs(source) != universe_pairs(original)
            ):
                continue
            candidates.append((stamp, path.stem, source, value["source_csv_base64"]))
        except (OSError, ValueError, TypeError, KeyError, UnicodeError):
            continue
    return max(candidates, default=None)


def _bind_nifty500(root: Path, scan: dict[str, Any], day: date) -> dict[str, Any]:
    members, source, path = read_nifty500(root, day=day)
    evidence = scan["universe_evidence"]
    scanned = datetime.fromisoformat(scan["scan_timestamp"])
    retrieved = datetime.fromisoformat(source["retrieved_at"])
    if (
        scanned.utcoffset() is None
        or scanned.astimezone(_IST).date() != day
        or retrieved > scanned
        or any(
            evidence[key] != source[key]
            for key in (
                "same_session_record_sha256",
                "nifty500_source_sha256",
                "nifty500_source_url",
                "retrieved_at",
            )
        )
        or set(members) != set(scan["evaluated_symbols"])
        or len(members) != len(scan["evaluated_symbols"])
    ):
        raise ValueError("Nifty 500 source binding mismatch")
    return {
        "status": "VERIFIED_SAME_SESSION_SOURCE",
        "source_sha256": source["nifty500_source_sha256"],
        "source_url": source["nifty500_source_url"],
        "source_csv_base64": source["nifty500_source_csv_base64"],
        "same_session_record_sha256": source["same_session_record_sha256"],
        "snapshot_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "retrieved_at": retrieved.isoformat(),
        "symbols": {symbol: values[0] for symbol, values in sorted(members.items())},
    }


def bind(root: Path, scan: dict[str, Any], day: date) -> dict[str, Any]:  # noqa: C901 - both evidence versions fail closed
    """Return same-session source binding or an explicit unavailable state."""
    try:
        if scan.get("universe_type") == "NIFTY_500":
            return _bind_nifty500(root, scan, day)
        path = root / "universe_snapshots" / "nifty-universe-v3.json"
        if path.is_symlink() or path.stat().st_size > 4_000_000:
            raise ValueError("unsafe snapshot")
        raw = path.read_bytes()
        snapshot = cast(dict[str, Any], json.loads(raw))
        scan_evidence = scan["universe_evidence"]
        source = base64.b64decode(snapshot["nifty200_source_csv_base64"], validate=True)
        digest = hashlib.sha256(source).hexdigest()
        if (
            snapshot["nifty200_source_url"] != _URL
            or scan_evidence["nifty200_source_url"] != _URL
            or snapshot["nifty200_source_sha256"] != digest
            or scan_evidence["nifty200_source_sha256"] != digest
        ):
            raise ValueError("source mismatch")
        retrieved = datetime.fromisoformat(
            snapshot["retrieved_at"].replace("Z", "+00:00")
        )
        scan_at = datetime.fromisoformat(scan["scan_timestamp"].replace("Z", "+00:00"))
        if (
            retrieved.utcoffset() is None
            or scan_at.utcoffset() is None
            or retrieved > scan_at
            or scan_at.astimezone(_IST).date() != day
            or datetime.fromisoformat(
                scan_evidence["retrieved_at"].replace("Z", "+00:00")
            )
            != retrieved
        ):
            raise ValueError("timestamp mismatch")
        encoded_source = snapshot["nifty200_source_csv_base64"]
        current_identity = None
        if retrieved.astimezone(_IST).date() != day:
            current = _fresh_source(root, day, scan_at, source)
            if current is None:
                return {"status": "UNAVAILABLE_STALE_UNIVERSE_SOURCE"}
            retrieved, current_identity, source, encoded_source = current
            digest = hashlib.sha256(source).hexdigest()
        rows = list(csv.DictReader(io.StringIO(source.decode("utf-8-sig"))))
        pairs: dict[str, str] = {}
        for row in rows:
            symbol = row["Symbol"].strip()
            isin = row["ISIN Code"].strip()
            if (
                not symbol
                or (_ISIN.fullmatch(isin) is None or not _valid_isin(isin))
                or row["Series"].strip() != "EQ"
                or symbol in pairs
            ):
                raise ValueError("invalid constituent identity")
            pairs[symbol] = isin
        if (
            len(pairs) != 200
            or len(set(pairs.values())) != 200
            or set(pairs) != set(scan["evaluated_symbols"])
        ):
            raise ValueError("universe mismatch")
        return {
            "status": "VERIFIED_SAME_SESSION_SOURCE",
            "source_sha256": digest,
            "source_url": _URL,
            "source_csv_base64": encoded_source,
            "same_session_record_sha256": current_identity,
            "snapshot_sha256": hashlib.sha256(raw).hexdigest(),
            "retrieved_at": retrieved.isoformat(),
            "symbols": dict(sorted(pairs.items())),
        }
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        UnicodeError,
        json.JSONDecodeError,
    ):
        return {"status": "UNAVAILABLE_IDENTITY_EVIDENCE"}
