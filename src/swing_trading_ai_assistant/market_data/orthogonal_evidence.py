"""Pure parsers and immutable provenance contracts for orthogonal free data.

This module is intentionally offline-only: no network calls, scheduler hooks or
trading behavior live here. It parses NSE delivery files and validates typed
prospective evidence contracts, and writes immutable content-addressed raw
artifacts with JSON provenance manifests outside Git.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import tempfile
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, cast

IST: Final = timezone(timedelta(hours=5, minutes=30))

ORTHOGONAL_ARTIFACT_SCHEMA: Final = "orthogonal-evidence-artifact@v1"
_ISIN: Final = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_SYMBOL: Final = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
_SAFE_SOURCE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_URL: Final = re.compile(r"https?://\S+\Z")
_MAX_QTY: Final = (1 << 63) - 1
_MISSING_SENTINELS: Final = frozenset({"", "-"})
_DATE_FORMATS: Final = (
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d-%m-%Y",
    "%Y-%m-%d",
)
_SESSION_COLUMNS: Final = ("SYMBOL", "SERIES", "DATE1", "DELIV_QTY", "DELIV_PER")
_TRADE_DATE_LINE: Final = re.compile(r"^Trade Date\s*<([^>]+)>", re.IGNORECASE)
_MTO_PREAMBLE: Final = "security wise delivery position"


class OrthogonalEvidenceError(ValueError):
    """A source payload or evidence contract violates the frozen rules."""


class OrthogonalArtifactConflictError(OrthogonalEvidenceError):
    """An immutable artifact slot already contains conflicting bytes."""


class VintageType(StrEnum):
    PROVISIONAL = "PROVISIONAL"
    FINAL = "FINAL"
    SNAPSHOT = "SNAPSHOT"
    # The upstream payload omitted an explicit provisional/final vintage tag.
    UNKNOWN = "UNKNOWN"


class ArtifactStatus(StrEnum):
    OK = "OK"
    UNAVAILABLE = "UNAVAILABLE"
    MISSING_DATA = "MISSING_DATA"


class EvidenceStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


def _require_text(value: object, field: str) -> str:
    if type(value) is not str:
        raise OrthogonalEvidenceError(f"{field} must be a non-empty string")
    text = value.strip()
    if not text:
        raise OrthogonalEvidenceError(f"{field} must be a non-empty string")
    return text


def _require_identifier(
    value: object, field: str, pattern: re.Pattern[str] | None = None
) -> str:
    text = _require_text(value, field)
    if pattern is not None and pattern.fullmatch(text) is None:
        raise OrthogonalEvidenceError(f"invalid {field}")
    return text


def _require_aware_ist(value: object, field: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise OrthogonalEvidenceError(f"{field} must be a timezone-aware datetime")
    return value.astimezone(IST)


def _coerce_session(value: object, field: str = "session") -> date:
    if type(value) is date:
        return value
    if type(value) is str:
        date_text = value.strip()
        if date_text:
            for format_string in _DATE_FORMATS:
                try:
                    return datetime.strptime(date_text, format_string).date()
                except ValueError:
                    continue
    raise OrthogonalEvidenceError(f"invalid {field}")


def _coerce_enum(
    enum_type: type[VintageType] | type[ArtifactStatus],
    value: object,
    field: str,
) -> Any:
    if isinstance(value, enum_type):
        return value
    if type(value) is str:
        try:
            return enum_type(value.strip().upper())
        except ValueError:
            pass
    raise OrthogonalEvidenceError(f"invalid {field}")


def _coerce_vintage(value: object) -> VintageType:
    return _coerce_enum(VintageType, value, "vintage_type")


def _coerce_artifact_status(value: object) -> ArtifactStatus:
    return _coerce_enum(ArtifactStatus, value, "status")


def _optional_int(value: object, field: str) -> int | None:
    if type(value) is not str:
        raise OrthogonalEvidenceError(f"{field} must be text")
    text = value.strip()
    if text in _MISSING_SENTINELS:
        return None
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError):
        raise OrthogonalEvidenceError(f"invalid {field}") from None
    if (
        not parsed.is_finite()
        or parsed < 0
        or parsed != parsed.to_integral_value()
        or parsed > _MAX_QTY
    ):
        raise OrthogonalEvidenceError(f"invalid {field}")
    return int(parsed)


def _required_int(value: object, field: str) -> int:
    parsed = _optional_int(value, field)
    if parsed is None:
        raise OrthogonalEvidenceError(f"missing {field}")
    return parsed


def _optional_decimal(
    value: object, field: str, *, maximum: Decimal | None = None
) -> Decimal | None:
    if type(value) is not str:
        raise OrthogonalEvidenceError(f"{field} must be text")
    text = value.strip()
    if text in _MISSING_SENTINELS:
        return None
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError):
        raise OrthogonalEvidenceError(f"invalid {field}") from None
    if not parsed.is_finite() or parsed < 0:
        raise OrthogonalEvidenceError(f"invalid {field}")
    if maximum is not None and parsed > maximum:
        raise OrthogonalEvidenceError(f"invalid {field}")
    return parsed


def _require_decimal(value: object, field: str) -> Decimal:
    if value is None or isinstance(value, bool):
        raise OrthogonalEvidenceError(f"{field} is required")
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, int):
        parsed = Decimal(value)
    elif isinstance(value, float):
        try:
            parsed = Decimal(str(value))
        except InvalidOperation:
            raise OrthogonalEvidenceError(f"invalid {field}") from None
    elif isinstance(value, str):
        try:
            parsed = Decimal(value.strip())
        except InvalidOperation:
            raise OrthogonalEvidenceError(f"invalid {field}") from None
    else:
        raise OrthogonalEvidenceError(f"invalid {field}")
    if not parsed.is_finite():
        raise OrthogonalEvidenceError(f"invalid {field}")
    return parsed


def _validate_url_or_none(value: object, field: str) -> str | None:
    if value is None:
        return None
    text = _require_text(value, field)
    if _URL.fullmatch(text) is None:
        raise OrthogonalEvidenceError(f"invalid {field}")
    return text


def _validate_isin_or_none(value: object, field: str) -> str | None:
    if value is None:
        return None
    text = _require_text(value, field)
    if _ISIN.fullmatch(text) is None:
        raise OrthogonalEvidenceError(f"invalid {field}")
    return text


@dataclass(frozen=True, slots=True)
class NseSecBhavdataDeliveryRow:
    symbol: str
    series: str
    session: date
    deliverable_qty: int | None
    delivery_percent: Decimal | None

    def __post_init__(self) -> None:
        if (
            _SYMBOL.fullmatch(self.symbol) is None
            or not self.series
            or type(self.session) is not date
            or (
                self.deliverable_qty is not None
                and (
                    type(self.deliverable_qty) is not int
                    or not 0 <= self.deliverable_qty <= _MAX_QTY
                )
            )
            or (
                self.delivery_percent is not None
                and (
                    not self.delivery_percent.is_finite()
                    or not Decimal(0) <= self.delivery_percent <= Decimal(100)
                )
            )
        ):
            raise OrthogonalEvidenceError("invalid NSE delivery row")

    @property
    def deliv_qty(self) -> int | None:
        return self.deliverable_qty

    @property
    def deliv_per(self) -> Decimal | None:
        return self.delivery_percent


@dataclass(frozen=True, slots=True)
class NseSecBhavdataDeliveryParseResult:
    session: date
    rows: tuple[NseSecBhavdataDeliveryRow, ...]
    total_rows: int
    non_eq_rejected_count: int
    non_eq_rejected_rows: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class NseMtoDeliveryRow:
    sequence: int
    symbol: str
    series: str
    traded_qty: int
    deliverable_qty: int | None
    delivery_percent: Decimal | None

    def __post_init__(self) -> None:
        if (
            type(self.sequence) is not int
            or self.sequence < 0
            or _SYMBOL.fullmatch(self.symbol) is None
            or not self.series
            or type(self.traded_qty) is not int
            or not 0 <= self.traded_qty <= _MAX_QTY
            or (
                self.deliverable_qty is not None
                and (
                    type(self.deliverable_qty) is not int
                    or not 0 <= self.deliverable_qty <= _MAX_QTY
                    or self.deliverable_qty > self.traded_qty
                )
            )
            or (
                self.delivery_percent is not None
                and (
                    not self.delivery_percent.is_finite()
                    or not Decimal(0) <= self.delivery_percent <= Decimal(100)
                )
            )
        ):
            raise OrthogonalEvidenceError("invalid NSE MTO row")

    @property
    def deliv_qty(self) -> int | None:
        return self.deliverable_qty

    @property
    def deliv_per(self) -> Decimal | None:
        return self.delivery_percent


@dataclass(frozen=True, slots=True)
class NseMtoDeliveryParseResult:
    session: date
    rows: tuple[NseMtoDeliveryRow, ...]
    declared_total_qty: int
    declared_record_count: int
    parsed_record_count: int


def _decode_text(value: str | bytes, field: str) -> str:
    if type(value) is str:
        return value.lstrip("\ufeff")
    if type(value) is bytes:
        try:
            return value.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise OrthogonalEvidenceError(f"invalid {field} encoding") from None
    raise OrthogonalEvidenceError(f"{field} must be text")


def _parse_date_text(value: str, field: str) -> date:
    text = value.strip()
    for format_string in _DATE_FORMATS:
        try:
            return datetime.strptime(text, format_string).date()
        except ValueError:
            continue
    raise OrthogonalEvidenceError(f"invalid {field}")


def _parse_sec_header(
    text: str,
) -> tuple[int, dict[str, int], list[list[str]]]:
    try:
        all_rows = list(csv.reader(io.StringIO(text), strict=True))
    except csv.Error as exc:
        raise OrthogonalEvidenceError("malformed NSE delivery CSV") from exc
    nonempty = [row for row in all_rows if any(cell.strip() for cell in row)]
    if not nonempty:
        raise OrthogonalEvidenceError("empty NSE delivery CSV")
    header = [cell.strip().upper() for cell in nonempty[0]]
    if len(set(header)) != len(header):
        raise OrthogonalEvidenceError("duplicate NSE delivery header column")
    missing = [column for column in _SESSION_COLUMNS if column not in header]
    if missing:
        raise OrthogonalEvidenceError(
            f"missing NSE delivery columns: {', '.join(missing)}"
        )
    index = {column: header.index(column) for column in _SESSION_COLUMNS}
    return len(header), index, nonempty[1:]


def _parse_sec_data_row(
    raw_row: list[str],
    *,
    header_len: int,
    index: Mapping[str, int],
    expected: date,
) -> tuple[NseSecBhavdataDeliveryRow | None, tuple[str, str] | None]:
    if len(raw_row) != header_len:
        raise OrthogonalEvidenceError("malformed NSE delivery CSV row")
    symbol = raw_row[index["SYMBOL"]].strip()
    series = raw_row[index["SERIES"]].strip()
    if not symbol or not series:
        raise OrthogonalEvidenceError("missing NSE delivery symbol or series")
    session = _parse_date_text(raw_row[index["DATE1"]], "DATE1")
    if session != expected:
        raise OrthogonalEvidenceError(
            f"NSE delivery session mismatch: {session.isoformat()} != "
            f"{expected.isoformat()}"
        )
    if series.upper() != "EQ":
        return None, (symbol, series)
    deliverable_qty = _optional_int(raw_row[index["DELIV_QTY"]], "DELIV_QTY")
    delivery_percent = _optional_decimal(
        raw_row[index["DELIV_PER"]],
        "DELIV_PER",
        maximum=Decimal(100),
    )
    return (
        NseSecBhavdataDeliveryRow(
            symbol=symbol,
            series=series,
            session=session,
            deliverable_qty=deliverable_qty,
            delivery_percent=delivery_percent,
        ),
        None,
    )


def parse_nse_sec_bhavdata_delivery(
    csv_text: str | bytes, *, expected_session: date | str
) -> NseSecBhavdataDeliveryParseResult:
    """Parse NSE ``sec_bhavdata_full`` CSV rows for one expected session."""
    text = _decode_text(csv_text, "csv_text")
    expected = _coerce_session(expected_session, "expected_session")
    header_len, index, data_rows = _parse_sec_header(text)
    rows: list[NseSecBhavdataDeliveryRow] = []
    rejected: list[tuple[str, str]] = []
    seen_symbols: set[str] = set()
    for raw_row in data_rows:
        row, rejected_pair = _parse_sec_data_row(
            raw_row, header_len=header_len, index=index, expected=expected
        )
        if rejected_pair is not None:
            rejected.append(rejected_pair)
            continue
        if row is None:
            continue
        if row.symbol in seen_symbols:
            raise OrthogonalEvidenceError(f"duplicate EQ symbol: {row.symbol}")
        seen_symbols.add(row.symbol)
        rows.append(row)
    total_rows = len(data_rows)
    if total_rows == 0:
        raise OrthogonalEvidenceError("NSE delivery CSV has no data rows")
    return NseSecBhavdataDeliveryParseResult(
        session=expected,
        rows=tuple(rows),
        total_rows=total_rows,
        non_eq_rejected_count=len(rejected),
        non_eq_rejected_rows=tuple(rejected),
    )


def _parse_mto_date(value: str, field: str) -> date:
    text = value.strip()
    try:
        return datetime.strptime(text, "%d%m%Y").date()
    except ValueError:
        raise OrthogonalEvidenceError(f"invalid {field}") from None


def _parse_mto_row(fields: list[str]) -> NseMtoDeliveryRow:
    if len(fields) != 7:
        raise OrthogonalEvidenceError("malformed MTO data row")
    sequence = _required_int(fields[1], "MTO sequence")
    symbol = fields[2].strip()
    series = fields[3].strip()
    if _SYMBOL.fullmatch(symbol) is None or not series:
        raise OrthogonalEvidenceError("invalid MTO symbol or series")
    return NseMtoDeliveryRow(
        sequence=sequence,
        symbol=symbol,
        series=series,
        traded_qty=_required_int(fields[4], "MTO traded quantity"),
        deliverable_qty=_optional_int(fields[5], "MTO deliverable quantity"),
        delivery_percent=_optional_decimal(
            fields[6], "MTO delivery percent", maximum=Decimal(100)
        ),
    )


def _parse_mto_header(fields: list[str]) -> tuple[date, int, int]:
    if len(fields) != 5 or fields[1].strip().upper() != "MTO":
        raise OrthogonalEvidenceError("malformed MTO header")
    session = _parse_mto_date(fields[2], "MTO application date")
    total_qty = _required_int(fields[3], "MTO total quantity")
    record_count = _required_int(fields[4], "MTO record count")
    return session, total_qty, record_count


def parse_nse_mto_delivery(  # noqa: C901 - explicit NSE MTO format boundary
    text: str | bytes, *, expected_session: date | str
) -> NseMtoDeliveryParseResult:
    """Parse NSE MTO DAT text with explicit header record-count validation."""
    body = _decode_text(text, "text")
    expected = _coerce_session(expected_session, "expected_session")
    header_seen = False
    session: date | None = None
    declared_total_qty = 0
    declared_record_count = 0
    trade_date: date | None = None
    rows: list[NseMtoDeliveryRow] = []
    seen: set[tuple[str, str]] = set()
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.casefold()
        if lowered.startswith(_MTO_PREAMBLE):
            if header_seen:
                raise OrthogonalEvidenceError("unexpected MTO preamble")
            continue
        fields = [field.strip() for field in line.split(",")]
        record_type = fields[0]
        if record_type == "10":
            if header_seen:
                raise OrthogonalEvidenceError("duplicate MTO header")
            session, declared_total_qty, declared_record_count = _parse_mto_header(
                fields
            )
            if session != expected:
                raise OrthogonalEvidenceError(
                    "MTO session mismatch: "
                    f"{session.isoformat()} != {expected.isoformat()}"
                )
            header_seen = True
            continue
        match = _TRADE_DATE_LINE.match(line)
        if match is not None:
            parsed_trade_date = _parse_date_text(match.group(1), "MTO trade date")
            if trade_date is not None and parsed_trade_date != trade_date:
                raise OrthogonalEvidenceError("conflicting MTO trade date")
            if session is not None and parsed_trade_date != session:
                raise OrthogonalEvidenceError("conflicting MTO trade date")
            trade_date = parsed_trade_date
            continue
        if line.casefold().startswith("record type"):
            if header_seen and session is not None:
                continue
            raise OrthogonalEvidenceError("MTO column header before header record")
        if record_type == "20":
            if not header_seen:
                raise OrthogonalEvidenceError("MTO data before header")
            row = _parse_mto_row(fields)
            key = (row.symbol, row.series)
            if key in seen:
                raise OrthogonalEvidenceError(
                    f"duplicate MTO symbol/series: {row.symbol} {row.series}"
                )
            seen.add(key)
            rows.append(row)
            continue
        raise OrthogonalEvidenceError(f"unexpected MTO record type: {record_type}")
    if not header_seen or session is None:
        raise OrthogonalEvidenceError("missing MTO header")
    if trade_date is not None and trade_date != session:
        raise OrthogonalEvidenceError("conflicting MTO trade date")
    if not rows:
        raise OrthogonalEvidenceError("MTO file has no data rows")
    if len(rows) != declared_record_count:
        raise OrthogonalEvidenceError(
            "MTO record count mismatch: "
            f"declared {declared_record_count}, parsed {len(rows)}"
        )
    return NseMtoDeliveryParseResult(
        session=session,
        rows=tuple(rows),
        declared_total_qty=declared_total_qty,
        declared_record_count=declared_record_count,
        parsed_record_count=len(rows),
    )


@dataclass(frozen=True, slots=True)
class CorporateAnnouncement:
    broadcast_at_ist: datetime
    first_observed_at_ist: datetime
    symbol: str
    isin: str | None
    subject: str
    attachment_url: str | None
    source: str

    def __post_init__(self) -> None:
        broadcast = _require_aware_ist(self.broadcast_at_ist, "broadcast_at_ist")
        observed = _require_aware_ist(
            self.first_observed_at_ist, "first_observed_at_ist"
        )
        if observed < broadcast:
            raise OrthogonalEvidenceError(
                "first_observed_at_ist precedes broadcast_at_ist"
            )
        symbol = _require_identifier(self.symbol, "symbol", _SYMBOL)
        isin = _validate_isin_or_none(self.isin, "isin")
        subject = _require_text(self.subject, "subject")
        attachment_url = _validate_url_or_none(self.attachment_url, "attachment_url")
        source = _require_text(self.source, "source")
        object.__setattr__(self, "broadcast_at_ist", broadcast)
        object.__setattr__(self, "first_observed_at_ist", observed)
        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "isin", isin)
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "attachment_url", attachment_url)
        object.__setattr__(self, "source", source)


@dataclass(frozen=True, slots=True)
class CorporateAnnouncementUnavailable:
    source: str
    symbol: str
    first_observed_at_ist: datetime
    missing_reason: str
    isin: str | None = None
    subject: str | None = None
    attachment_url: str | None = None
    status: EvidenceStatus | str = EvidenceStatus.UNAVAILABLE

    def __post_init__(self) -> None:
        raw_status = (
            self.status.value
            if isinstance(self.status, EvidenceStatus)
            else self.status
        )
        if type(raw_status) is not str or raw_status.strip().upper() != "UNAVAILABLE":
            raise OrthogonalEvidenceError("invalid unavailable announcement status")
        object.__setattr__(self, "status", EvidenceStatus.UNAVAILABLE)
        source = _require_text(self.source, "source")
        symbol = _require_identifier(self.symbol, "symbol", _SYMBOL)
        observed = _require_aware_ist(
            self.first_observed_at_ist, "first_observed_at_ist"
        )
        reason = _require_text(self.missing_reason, "missing_reason")
        isin = _validate_isin_or_none(self.isin, "isin")
        subject = (
            None if self.subject is None else _require_text(self.subject, "subject")
        )
        attachment_url = _validate_url_or_none(self.attachment_url, "attachment_url")
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "first_observed_at_ist", observed)
        object.__setattr__(self, "missing_reason", reason)
        object.__setattr__(self, "isin", isin)
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "attachment_url", attachment_url)

    @property
    def broadcast_at_ist(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class FiiDiiFlowVintage:
    session: date
    category: str
    buy_value_cr: Decimal
    sell_value_cr: Decimal
    net_value_cr: Decimal
    vintage_type: VintageType

    def __post_init__(self) -> None:
        if type(self.session) is not date:
            raise OrthogonalEvidenceError("invalid flow session")
        category = _require_text(self.category, "category")
        buy = _require_decimal(self.buy_value_cr, "buy_value_cr")
        sell = _require_decimal(self.sell_value_cr, "sell_value_cr")
        net = _require_decimal(self.net_value_cr, "net_value_cr")
        if buy < 0 or sell < 0:
            raise OrthogonalEvidenceError("invalid flow buy or sell value")
        if abs(net - (buy - sell)) > Decimal("0.01"):
            raise OrthogonalEvidenceError("flow net does not match buy minus sell")
        vintage = _coerce_vintage(self.vintage_type)
        if vintage not in (
            VintageType.PROVISIONAL,
            VintageType.FINAL,
            VintageType.UNKNOWN,
        ):
            raise OrthogonalEvidenceError(
                "flow vintage must be PROVISIONAL or FINAL (or explicit UNKNOWN)"
            )
        object.__setattr__(self, "category", category)
        object.__setattr__(self, "buy_value_cr", buy)
        object.__setattr__(self, "sell_value_cr", sell)
        object.__setattr__(self, "net_value_cr", net)
        object.__setattr__(self, "vintage_type", vintage)


@dataclass(frozen=True, slots=True)
class OrthogonalArtifact:
    manifest: dict[str, str | None]
    raw_path: Path
    manifest_path: Path
    payload_sha256: str
    manifest_sha256: str


def _manifest_bytes(manifest: Mapping[str, str | None]) -> bytes:
    return (
        json.dumps(
            dict(manifest),
            allow_nan=False,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def _ensure_private_directory(path: Path) -> None:
    missing: list[Path] = []
    current = path
    while not current.exists():
        missing.append(current)
        if current.parent == current:
            break
        current = current.parent
    if not current.is_dir():
        raise OrthogonalEvidenceError("artifact directory is not a directory")
    for directory in reversed(missing):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            if not directory.is_dir():
                raise OrthogonalEvidenceError(
                    "artifact directory is not a directory"
                ) from None
        else:
            directory.chmod(0o700)


def _validate_existing_file(path: Path, body: bytes) -> None:
    if path.is_symlink() or not path.is_file():
        raise OrthogonalArtifactConflictError("artifact path is not a regular file")
    if path.read_bytes() != body:
        raise OrthogonalArtifactConflictError("immutable artifact bytes differ")


def _write_immutable(path: Path, body: bytes) -> None:
    if path.is_symlink() or path.exists():
        _validate_existing_file(path, body)
        return
    _ensure_private_directory(path.parent)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=".orthogonal-", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        try:
            os.link(temporary, path)
        except FileExistsError:
            _validate_existing_file(path, body)
    finally:
        with suppress(OSError):
            temporary.unlink()


def _normalize_missing_reason(
    status: ArtifactStatus, missing_reason: object
) -> str | None:
    if status is ArtifactStatus.OK:
        if missing_reason is not None:
            raise OrthogonalEvidenceError("missing_reason must be absent for OK")
        return None
    if missing_reason is None:
        raise OrthogonalEvidenceError("missing_reason is required for non-OK status")
    return _require_text(missing_reason, "missing_reason")


def _load_existing_manifest(manifest_path: Path) -> dict[str, str | None]:
    try:
        parsed = cast(
            object,
            json.loads(manifest_path.read_text(encoding="utf-8")),
        )
    except (OSError, json.JSONDecodeError):
        raise OrthogonalArtifactConflictError(
            "existing manifest is unreadable"
        ) from None
    if not isinstance(parsed, dict):
        raise OrthogonalArtifactConflictError("existing manifest is malformed")
    existing: dict[str, str | None] = {}
    for raw_key, raw_value in cast(Mapping[object, object], parsed).items():
        if type(raw_key) is not str:
            raise OrthogonalArtifactConflictError("existing manifest is malformed")
        if raw_value is not None and type(raw_value) is not str:
            raise OrthogonalArtifactConflictError("existing manifest is malformed")
        existing[raw_key] = raw_value
    return existing


def _existing_artifact(
    manifest_path: Path,
    raw_path: Path,
    *,
    payload: bytes,
    manifest: Mapping[str, str | None],
    fetched_at_ist: datetime | None,
    fetched_text: str,
) -> OrthogonalArtifact:
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise OrthogonalArtifactConflictError("manifest path is not a regular file")
    existing = _load_existing_manifest(manifest_path)
    if set(existing) != set(manifest):
        raise OrthogonalArtifactConflictError("existing manifest is malformed")
    if type(existing["fetched_at_ist"]) is not str:
        raise OrthogonalArtifactConflictError("existing manifest is malformed")
    expected_core = {
        key: value for key, value in manifest.items() if key != "fetched_at_ist"
    }
    existing_core = {
        key: value for key, value in existing.items() if key != "fetched_at_ist"
    }
    if existing_core != expected_core:
        raise OrthogonalArtifactConflictError(
            "immutable artifact slot conflicts with existing manifest"
        )
    if fetched_at_ist is not None and existing["fetched_at_ist"] != fetched_text:
        raise OrthogonalArtifactConflictError(
            "immutable artifact slot conflicts with fetched timestamp"
        )
    if (
        raw_path.is_symlink()
        or not raw_path.is_file()
        or raw_path.read_bytes() != payload
    ):
        raise OrthogonalArtifactConflictError(
            "immutable artifact raw payload is missing or differs"
        )
    return OrthogonalArtifact(
        manifest=existing,
        raw_path=raw_path,
        manifest_path=manifest_path,
        payload_sha256=str(existing["payload_sha256"]),
        manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    )


def write_orthogonal_artifact(
    root: Path | str,
    payload: bytes,
    *,
    source: str,
    url: str,
    session: date | str,
    vintage_type: VintageType | str,
    status: ArtifactStatus | str = ArtifactStatus.OK,
    missing_reason: str | None = None,
    schema: str = ORTHOGONAL_ARTIFACT_SCHEMA,
    fetched_at_ist: datetime | None = None,
) -> OrthogonalArtifact:
    """Write an immutable content-addressed payload and provenance manifest."""
    root_path = Path(root)
    if root_path.exists() and not root_path.is_dir():
        raise OrthogonalEvidenceError("root must be a directory")
    if type(payload) is not bytes:
        raise OrthogonalEvidenceError("payload must be bytes")
    source_text = _require_identifier(source, "source", _SAFE_SOURCE)
    url_text = _require_text(url, "url")
    session_date = _coerce_session(session, "session")
    vintage = _coerce_vintage(vintage_type)
    status_value = _coerce_artifact_status(status)
    reason = _normalize_missing_reason(status_value, missing_reason)
    schema_text = _require_text(schema, "schema")
    if fetched_at_ist is None:
        fetched = datetime.now(IST)
    else:
        fetched = _require_aware_ist(fetched_at_ist, "fetched_at_ist")
    fetched_text = fetched.isoformat()
    digest = hashlib.sha256(payload).hexdigest()
    manifest: dict[str, str | None] = {
        "schema": schema_text,
        "source": source_text,
        "url": url_text,
        "session": session_date.isoformat(),
        "fetched_at_ist": fetched_text,
        "vintage_type": vintage.value,
        "payload_sha256": digest,
        "status": status_value.value,
        "missing_reason": reason,
    }
    raw_path = root_path / "raw" / f"sha256={digest}"
    manifest_path = (
        root_path
        / "manifests"
        / source_text
        / session_date.isoformat()
        / f"{vintage.value}.json"
    )
    if manifest_path.is_symlink() or manifest_path.exists():
        return _existing_artifact(
            manifest_path,
            raw_path,
            payload=payload,
            manifest=manifest,
            fetched_at_ist=fetched_at_ist,
            fetched_text=fetched_text,
        )
    _ensure_private_directory(root_path)
    _write_immutable(raw_path, payload)
    manifest_body = _manifest_bytes(manifest)
    try:
        _write_immutable(manifest_path, manifest_body)
    except OrthogonalArtifactConflictError:
        if manifest_path.is_symlink() or manifest_path.exists():
            return _existing_artifact(
                manifest_path,
                raw_path,
                payload=payload,
                manifest=manifest,
                fetched_at_ist=fetched_at_ist,
                fetched_text=fetched_text,
            )
        raise
    return OrthogonalArtifact(
        manifest=manifest,
        raw_path=raw_path,
        manifest_path=manifest_path,
        payload_sha256=digest,
        manifest_sha256=hashlib.sha256(manifest_body).hexdigest(),
    )
