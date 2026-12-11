"""Download and persist provider-reported daily OHLCV for explicit periods."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import stat
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from typing import Any, Final, Protocol, cast

import pyarrow as _pyarrow  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

from swing_trading_ai_assistant.market_data.bharatstock import (
    PRICE_BASIS,
    PROVIDER_SOURCE,
    VOLUME_BASIS,
    BharatStockClient,
    BharatStockDailyPrice,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from swing_trading_ai_assistant.market_data.bharatstock_capture import (
    NSE_PRICE_BASIS,
    NSE_PROVIDER_SOURCE,
    NSE_VOLUME_BASIS,
)
from swing_trading_ai_assistant.market_data.nse_capture import NseCaptureClient
from swing_trading_ai_assistant.market_data.storage_root_lease import (
    LeaseOutcome,
    StorageRootLease,
    StorageRootLeaseOperation,
)

_YAHOO_V2_PROVIDER: Final = "YFINANCE"
_YAHOO_V2_PRICE_BASIS: Final = "YFINANCE_AUTO_ADJUSTED_OHLC"
_YAHOO_V2_VOLUME_BASIS: Final = "YFINANCE_SOURCE_REPORTED_VOLUME"
_YAHOO_V2_SCHEMA_VERSION: Final = "2"
_YAHOO_V2_CONTRACT_VERSION: Final = "equity-data-downloader@v2"
_YAHOO_V2_PROVIDER_DIRECTORY: Final = "provider=yfinance"
_YAHOO_V2_DEFAULT_PROVIDER_VERSION: Final = "1.6.0"
_YAHOO_V2_SYMBOL = re.compile(r"[A-Za-z0-9^][A-Za-z0-9.^=&_-]{0,63}\Z")
_PROVIDER: Final = "BHARATSTOCK"
_VOLUME_BASIS: Final = VOLUME_BASIS
_MAX_SYMBOLS: Final = 100
pa: Any = cast(Any, _pyarrow)
pq: Any = cast(Any, _pyarrow_parquet)
_DATASET_DIRECTORY: Final = "adjusted_daily"
_PROVIDER_DIRECTORY: Final = "provider=bharatstock"


@dataclass(frozen=True, slots=True)
class _ProviderProfile:
    """One admitted provider identity for persisted daily OHLCV."""

    provider_id: str
    provider: str
    price_basis: str
    volume_basis: str
    directory: str


_BHARATSTOCK_PROFILE: Final = _ProviderProfile(
    "bharatstock", _PROVIDER, PRICE_BASIS, _VOLUME_BASIS, _PROVIDER_DIRECTORY
)
_NSE_PROFILE: Final = _ProviderProfile(
    "nse-bhavcopy",
    "NSE_BHAVCOPY",
    NSE_PRICE_BASIS,
    NSE_VOLUME_BASIS,
    "provider=nse-bhavcopy",
)
_PROVIDER_PROFILES: Final = {
    "bharatstock": _BHARATSTOCK_PROFILE,
    "nse-bhavcopy": _NSE_PROFILE,
}
_PARQUET_NAME: Final = "data.parquet"
_SCHEMA_VERSION: Final = "5"
_CONTRACT_VERSION: Final = "equity-data-downloader@v5"
_MAX_VOLUME: Final = (1 << 63) - 1
_DIRECTORY_FLAGS: Final = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_READ_FLAGS: Final = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
_FILE_CREATE_FLAGS: Final = (
    os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
)


_CALL_CONFIGURATION: Final[dict[str, object]] = {
    "endpoint": "https://bharatstockapi.com/v1/stocks/{isin}/prices",
    "page_size": 1000,
    "max_requests": 2000,
    "max_pages_per_member": 40,
    "max_body_bytes": 2 * 1024 * 1024,
    "timeout_seconds": 30,
    "redirects": False,
    "retries": 0,
    "price_projection": "source-reported-ohlc",
}


_NSE_CALL_CONFIGURATION: Final[dict[str, object]] = {
    "provider": "nse-bhavcopy",
    "source_profile": "nse-cm-bhavcopy@v1",
    "parser_version": "nse-bhavcopy-parser@v1",
    "session_url_udiff": (
        "https://nsearchives.nseindia.com/content/cm/"
        "BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip"
    ),
    "session_url_legacy": (
        "https://nsearchives.nseindia.com/content/historical/EQUITIES/"
        "{yyyy}/{month}/cm{dd}{month}{yyyy}bhav.csv.zip"
    ),
    "corporate_action_url": ("https://www.nseindia.in/api/corporates-corporateActions"),
    "udiff_start": "2024-01-01",
    "max_requests": 5000,
    "max_body_bytes": 8 * 1024 * 1024,
    "max_csv_bytes": 16 * 1024 * 1024,
    "max_corporate_action_bytes": 16 * 1024 * 1024,
    "timeout_seconds": 30,
    "redirects": False,
    "retries": 0,
    "price_projection": "split-and-bonus-adjusted-source-ohlc",
    "volume_projection": "source-reported-volume",
}


_YAHOO_V2_CALL_CONFIGURATION: Final[dict[str, object]] = {
    "actions": False,
    "threads": True,
    "ignore_tz": True,
    "group_by": "ticker",
    "auto_adjust": True,
    "back_adjust": False,
    "repair": False,
    "keepna": False,
    "progress": False,
    "prepost": False,
    "rounding": False,
    "timeout": 10,
    "multi_level_index": True,
}


class _HistoryClient(Protocol):
    def history(
        self,
        instrument: BharatStockInstrument,
        start: date,
        end: date,
        *,
        expected_sessions: tuple[date, ...] | None = None,
    ) -> BharatStockHistory: ...


class DownloadError(RuntimeError):
    """The provider did not return a persistable daily OHLCV response."""


class PersistenceError(RuntimeError):
    """The requested destination could not be published safely."""


@dataclass(frozen=True, slots=True)
class DownloadReceipt:
    """Operational receipt for one inserted or reused Parquet dataset."""

    instruments: tuple[BharatStockInstrument, ...]
    start: date
    end: date
    destination: Path
    request_identity_sha256: str
    retrieved_at: datetime
    provider: str
    provider_version: str
    price_basis: str
    volume_basis: str
    row_count: int
    rows_by_instrument: tuple[tuple[str, int], ...]
    outcome: str
    provider_requests_used: int | None = None

    def __post_init__(self) -> None:
        if self.outcome not in {"INSERTED", "REUSED"}:
            raise ValueError("invalid download receipt")
        if self.provider_requests_used is not None and (
            type(self.provider_requests_used) is not int
            or self.provider_requests_used < 0
        ):
            raise ValueError("invalid provider request count")


@dataclass(frozen=True, slots=True)
class RetainedYahooDatasetReceiptV2:
    """Receipt for one read-only retained Yahoo V2 Parquet dataset."""

    symbols: tuple[str, ...]
    start: date
    end: date
    destination: Path
    request_identity_sha256: str
    retrieved_at: datetime
    provider: str
    provider_version: str
    price_basis: str
    volume_basis: str
    row_count: int
    rows_by_symbol: tuple[tuple[str, int], ...]
    outcome: str

    def __post_init__(self) -> None:
        if self.outcome != "REUSED":
            raise ValueError("invalid retained Yahoo receipt")


@dataclass(slots=True)
class _PrivateDirectory:
    operation: StorageRootLeaseOperation
    parent_descriptor: int
    name: str
    descriptor: int
    identity: tuple[int, int]

    def ensure_live(self) -> None:
        self.operation.ensure_live()
        held = os.fstat(self.descriptor)
        named = os.stat(
            self.name,
            dir_fd=self.parent_descriptor,
            follow_symlinks=False,
        )
        if not _valid_private_directory(held, named, self.identity):
            raise OSError(errno.EBUSY, "storage directory authority changed")

    def close(self) -> None:
        descriptor = self.descriptor
        self.descriptor = -1
        if descriptor >= 0:
            os.close(descriptor)


def download_daily_ohlcv(
    instruments: tuple[BharatStockInstrument, ...],
    start: date,
    end: date,
    storage_root: Path | None = None,
    *,
    client: _HistoryClient | None = None,
    provider: str = "bharatstock",
    expected_sessions: tuple[date, ...] | None = None,
) -> DownloadReceipt:
    """Persist provider-reported OHLCV for an explicit period.

    Canonical ISIN/exchange/symbol identities and supplied order bind the
    request. Exact retained requests are read without credentials or acquisition.
    Historical Yahoo Parquet files remain unchanged in their original namespace.
    This transport utility does not itself admit governed capture evidence.
    """
    root = default_storage_root() if storage_root is None else storage_root
    if provider not in _PROVIDER_PROFILES:
        raise ValueError("unsupported provider")
    if expected_sessions is not None and (
        not expected_sessions
        or tuple(sorted(set(expected_sessions))) != expected_sessions
        or any(session < start or session > end for session in expected_sessions)
    ):
        raise ValueError("invalid expected sessions")
    profile = _PROVIDER_PROFILES[provider]
    if profile is _NSE_PROFILE and expected_sessions is None:
        raise ValueError("expected sessions are required for nse-bhavcopy")
    normalized = _validate_request(instruments, start, end, root)
    provider_version = (
        PROVIDER_SOURCE if profile is _BHARATSTOCK_PROFILE else NSE_PROVIDER_SOURCE
    )
    request_identity = _request_identity(
        normalized,
        start,
        end,
        provider_version=provider_version,
        profile=profile,
        expected_sessions=expected_sessions,
    )
    destination = _destination(root, request_identity, profile)
    lease = _acquire_storage_root(root)
    try:
        with lease.root_operation(root) as operation:
            existing_chain = _open_dataset_chain(
                operation, request_identity, profile=profile, create=False
            )
            if existing_chain is not None:
                try:
                    return _receipt_from_existing(
                        existing_chain[-1],
                        destination=destination,
                        symbols=normalized,
                        start=start,
                        end=end,
                        request_identity_sha256=request_identity,
                        provider_version=provider_version,
                        profile=profile,
                        expected_sessions=expected_sessions,
                        outcome="REUSED",
                        provider_requests_used=0,
                    )
                finally:
                    _close_directories(existing_chain)
            provider_client = (
                _new_provider_client(root, profile, expected_sessions)
                if client is None
                else client
            )
            rows = _download_rows(
                provider_client,
                instruments,
                start,
                end,
                expected_sessions=expected_sessions,
            )
            observed_requests = getattr(provider_client, "requests_used", None)
            provider_requests_used = (
                observed_requests
                if type(observed_requests) is int and observed_requests >= 0
                else None
            )
            operation.ensure_live()
            retrieved_at = datetime.now(UTC)
            table = _parquet_table(
                rows,
                symbols=normalized,
                start=start,
                end=end,
                request_identity_sha256=request_identity,
                retrieved_at=retrieved_at,
                provider_version=provider_version,
                profile=profile,
            )
            dataset_chain = _open_dataset_chain(
                operation, request_identity, profile=profile, create=True
            )
            if dataset_chain is None:
                raise PersistenceError("destination write failed")
            published_descriptor: int | None = None
            try:
                published_descriptor = _persist(table, dataset_chain[-1], _PARQUET_NAME)
                _ensure_directories(dataset_chain)
                receipt = _receipt_from_existing(
                    dataset_chain[-1],
                    destination=destination,
                    symbols=normalized,
                    start=start,
                    end=end,
                    request_identity_sha256=request_identity,
                    provider_version=provider_version,
                    profile=profile,
                    expected_sessions=expected_sessions,
                    outcome="INSERTED",
                    held_descriptor=published_descriptor,
                    provider_requests_used=provider_requests_used,
                )
            finally:
                if published_descriptor is not None:
                    os.close(published_descriptor)
                _close_directories(dataset_chain)
    finally:
        lease.close()
    return receipt


def read_retained_yahoo_daily_ohlcv_v2(
    symbols: tuple[str, ...],
    start: date,
    end: date,
    storage_root: Path | None = None,
    *,
    provider_version: str = _YAHOO_V2_DEFAULT_PROVIDER_VERSION,
) -> RetainedYahooDatasetReceiptV2:
    """Read one immutable Yahoo V2 dataset without provider or storage mutation."""

    root = default_storage_root() if storage_root is None else storage_root
    normalized = _validate_retained_yahoo_v2_request(
        symbols, start, end, root, provider_version
    )
    request_identity = _yahoo_v2_request_identity(
        normalized, start, end, provider_version=provider_version
    )
    destination = _yahoo_v2_destination(root, request_identity)
    result = StorageRootLease.try_admit_read_existing(root)
    if result.outcome is not LeaseOutcome.ACQUIRED or result.lease is None:
        raise PersistenceError("retained Yahoo V2 storage is unavailable")
    lease = result.lease
    try:
        with lease.read_operation(root) as operation:
            dataset_chain = _open_retained_yahoo_v2_dataset_chain(
                operation, request_identity
            )
            if dataset_chain is None:
                raise PersistenceError("retained Yahoo V2 dataset is unavailable")
            try:
                return _retained_yahoo_v2_receipt_from_existing(
                    dataset_chain[-1],
                    destination=destination,
                    symbols=normalized,
                    start=start,
                    end=end,
                    request_identity_sha256=request_identity,
                    provider_version=provider_version,
                )
            finally:
                _close_directories(dataset_chain)
    finally:
        lease.close()


def _validate_request(
    instruments: object,
    start: object,
    end: object,
    storage_root: object,
) -> tuple[str, ...]:
    if type(instruments) is not tuple:
        raise ValueError("invalid download request")
    members = cast(tuple[object, ...], instruments)
    if (
        not 1 <= len(members) <= _MAX_SYMBOLS
        or any(type(member) is not BharatStockInstrument for member in members)
        or type(start) is not date
        or type(end) is not date
        or start > end
        or (end - start).days > 36525
        or type(storage_root) is not type(Path())
        or not storage_root.is_absolute()
        or any(part in {".", ".."} for part in storage_root.parts)
    ):
        raise ValueError("invalid download request")
    typed = cast(tuple[BharatStockInstrument, ...], members)
    for member in typed:
        member.__post_init__()
    if len({(member.isin, member.exchange) for member in typed}) != len(typed):
        raise ValueError("duplicate download instrument")
    return tuple(_instrument_key(member) for member in typed)


def _instrument_key(member: BharatStockInstrument) -> str:
    return f"{member.isin}:{member.exchange}:{member.symbol}"


def _instrument_from_key(value: str) -> BharatStockInstrument:
    isin, exchange, symbol = value.split(":")
    return BharatStockInstrument(isin, exchange, symbol)


def _new_provider_client(
    storage_root: Path,
    profile: _ProviderProfile,
    expected_sessions: tuple[date, ...] | None = None,
) -> _HistoryClient:
    if profile is _BHARATSTOCK_PROFILE:
        return BharatStockClient()
    return NseCaptureClient(
        storage_root=storage_root,
        sessions=expected_sessions,
        request_gate=_pace_nse_requests,
    )


def _pace_nse_requests() -> None:
    time.sleep(0.1)


def _download_rows(
    client: _HistoryClient,
    instruments: tuple[BharatStockInstrument, ...],
    start: date,
    end: date,
    *,
    expected_sessions: tuple[date, ...] | None = None,
) -> list[tuple[object, ...]]:
    rows: list[tuple[object, ...]] = []
    for member in instruments:
        history: BharatStockHistory
        try:
            if expected_sessions is not None and getattr(
                client, "supports_expected_sessions", False
            ):
                history = client.history(
                    member, start, end, expected_sessions=expected_sessions
                )
            else:
                history = client.history(member, start, end)
        except BharatStockError as error:
            # An exact-session batch is all-or-nothing. A member-local failure
            # means one requested member has no complete session series, so the
            # batch must not persist a partial dataset under the exact identity.
            if error.member_local and expected_sessions is None:
                continue
            raise DownloadError(error.category) from None
        if type(history) is not BharatStockHistory or history.instrument != member:
            raise DownloadError("provider history identity is invalid")
        history.__post_init__()
        if (
            expected_sessions is not None
            and tuple(bar.session for bar in history.rows) != expected_sessions
        ):
            raise DownloadError("provider history is incomplete")
        key = _instrument_key(member)
        for bar in history.rows:
            bar.__post_init__()
            if not start <= bar.session <= end:
                raise DownloadError("provider session outside requested period")
            source_ohlc = tuple(
                str(value) for value in (bar.open, bar.high, bar.low, bar.close)
            )
            source_reported_ohlc = tuple(
                float(value) for value in (bar.open, bar.high, bar.low, bar.close)
            )
            source_adjusted_close = (
                None if bar.adjusted_close is None else str(bar.adjusted_close)
            )
            source_adjustment_factor = (
                None if bar.adjustment_factor is None else str(bar.adjustment_factor)
            )
            _validate_ohlcv_values((*source_reported_ohlc, bar.volume), DownloadError)
            rows.append(
                (
                    key,
                    bar.session.isoformat(),
                    *source_reported_ohlc,
                    bar.volume,
                    *source_ohlc,
                    source_adjusted_close,
                    source_adjustment_factor,
                )
            )
    if not rows:
        raise DownloadError("provider returned no valid requested member history")
    return rows


def _validate_ohlcv_values(
    values: tuple[object, ...],
    error_type: type[DownloadError] | type[ValueError],
) -> None:
    if len(values) != 5 or any(type(value) not in {int, float} for value in values):
        raise error_type("OHLCV values are invalid")
    typed_values = cast(tuple[int | float, ...], values)
    volume = typed_values[4]
    try:
        numeric_values = tuple(float(value) for value in typed_values)
    except OverflowError:
        raise error_type("OHLCV values are invalid") from None
    normalized_open, normalized_high, normalized_low, normalized_close, _ = (
        numeric_values
    )
    if (
        not all(isfinite(value) for value in numeric_values)
        or any(
            value <= 0
            for value in (
                normalized_open,
                normalized_high,
                normalized_low,
                normalized_close,
            )
        )
        or float(volume) < 0
        or not float(volume).is_integer()
        or int(volume) > _MAX_VOLUME
        or normalized_high < max(normalized_open, normalized_low, normalized_close)
        or normalized_low > min(normalized_open, normalized_high, normalized_close)
    ):
        raise error_type("OHLCV values are invalid")


def default_storage_root() -> Path:
    """Return the only default location for persistent downloader output."""

    return Path.home() / "SwingTradingAIAssistantData"


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _call_configuration(profile: _ProviderProfile) -> dict[str, object]:
    return _NSE_CALL_CONFIGURATION if profile is _NSE_PROFILE else _CALL_CONFIGURATION


def _configuration_identity(
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
) -> str:
    return hashlib.sha256(_canonical(_call_configuration(profile))).hexdigest()


def _schema_identity(profile: _ProviderProfile = _BHARATSTOCK_PROFILE) -> str:
    return hashlib.sha256(
        _canonical(
            {
                "fields": (
                    ("isin", "string", False),
                    ("exchange", "string", False),
                    ("symbol", "string", False),
                    ("session", "date32", False),
                    ("open", "float64", False),
                    ("high", "float64", False),
                    ("low", "float64", False),
                    ("close", "float64", False),
                    ("volume", "int64", False),
                    ("source_open", "string", False),
                    ("source_high", "string", False),
                    ("source_low", "string", False),
                    ("source_close", "string", False),
                    ("source_adjusted_close", "string", True),
                    ("source_adjustment_factor", "string", True),
                ),
                "price_basis": profile.price_basis,
                "volume_basis": profile.volume_basis,
            }
        )
    ).hexdigest()


def _request_identity(
    symbols: tuple[str, ...],
    start: date,
    end: date,
    *,
    provider_version: str,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
    expected_sessions: tuple[date, ...] | None = None,
) -> str:
    payload: dict[str, object] = {
        "configuration_identity_sha256": _configuration_identity(profile),
        "contract_version": _CONTRACT_VERSION,
        "end": end.isoformat(),
        "interval": "1d",
        "price_basis": profile.price_basis,
        "provider": profile.provider,
        "provider_version": provider_version,
        "schema_identity_sha256": _schema_identity(profile),
        "start": start.isoformat(),
        "instruments": list(symbols),
        "volume_basis": profile.volume_basis,
    }
    if expected_sessions is not None:
        payload["expected_sessions"] = [
            session.isoformat() for session in expected_sessions
        ]
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _validate_retained_yahoo_v2_request(
    symbols: object,
    start: object,
    end: object,
    storage_root: object,
    provider_version: object,
) -> tuple[str, ...]:
    if (
        type(symbols) is not tuple
        or type(provider_version) is not str
        or not provider_version
    ):
        raise ValueError("invalid retained Yahoo V2 request")
    raw_symbols = cast(tuple[object, ...], symbols)
    if (
        not 1 <= len(raw_symbols) <= _MAX_SYMBOLS
        or any(
            type(symbol) is not str or _YAHOO_V2_SYMBOL.fullmatch(symbol) is None
            for symbol in raw_symbols
        )
        or type(start) is not date
        or type(end) is not date
        or start > end
        or end == date.max
        or type(storage_root) is not type(Path())
        or not storage_root.is_absolute()
        or any(part in {".", ".."} for part in storage_root.parts)
    ):
        raise ValueError("invalid retained Yahoo V2 request")
    normalized = tuple(sorted(cast(str, symbol).upper() for symbol in raw_symbols))
    if len(set(normalized)) != len(normalized):
        raise ValueError("invalid retained Yahoo V2 request")
    return normalized


def _yahoo_v2_configuration_identity() -> str:
    return hashlib.sha256(_canonical(_YAHOO_V2_CALL_CONFIGURATION)).hexdigest()


def _yahoo_v2_schema_identity() -> str:
    return hashlib.sha256(
        _canonical(
            (
                ("symbol", "string", False),
                ("session", "date32", False),
                ("open", "float64", False),
                ("high", "float64", False),
                ("low", "float64", False),
                ("close", "float64", False),
                ("volume", "int64", False),
            )
        )
    ).hexdigest()


def _yahoo_v2_request_identity(
    symbols: tuple[str, ...],
    start: date,
    end: date,
    *,
    provider_version: str,
) -> str:
    return hashlib.sha256(
        _canonical(
            {
                "configuration_identity_sha256": _yahoo_v2_configuration_identity(),
                "contract_version": _YAHOO_V2_CONTRACT_VERSION,
                "end": end.isoformat(),
                "interval": "1d",
                "price_basis": _YAHOO_V2_PRICE_BASIS,
                "provider": _YAHOO_V2_PROVIDER,
                "provider_version": provider_version,
                "schema_identity_sha256": _yahoo_v2_schema_identity(),
                "start": start.isoformat(),
                "symbols": list(symbols),
                "volume_basis": _YAHOO_V2_VOLUME_BASIS,
            }
        )
    ).hexdigest()


def _yahoo_v2_destination(storage_root: Path, request_identity_sha256: str) -> Path:
    return (
        storage_root
        / _DATASET_DIRECTORY
        / _YAHOO_V2_PROVIDER_DIRECTORY
        / f"request={request_identity_sha256}"
        / _PARQUET_NAME
    )


def _destination(
    storage_root: Path,
    request_identity_sha256: str,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
) -> Path:
    return (
        storage_root
        / _DATASET_DIRECTORY
        / profile.directory
        / f"request={request_identity_sha256}"
        / _PARQUET_NAME
    )


def _acquire_storage_root(root: Path) -> StorageRootLease:
    identity = StorageRootLease.admit_existing_private_identity(root)
    if identity is None:
        raise PersistenceError("storage root is unavailable")
    result = StorageRootLease.try_acquire_existing_identity(root, identity)
    if result.outcome is LeaseOutcome.FAILED:
        result = StorageRootLease.try_acquire_private_empty_identity(root, identity)
    if result.outcome is not LeaseOutcome.ACQUIRED or result.lease is None:
        raise PersistenceError("storage root is unavailable")
    return result.lease


def _open_private_directory(
    operation: StorageRootLeaseOperation,
    parent_descriptor: int,
    name: str,
    *,
    create: bool,
) -> _PrivateDirectory | None:
    operation.ensure_live()
    if create:
        try:
            os.mkdir(name, 0o700, dir_fd=parent_descriptor)
            os.fsync(parent_descriptor)
        except FileExistsError:
            pass
        except OSError:
            raise PersistenceError("storage directory is unsafe") from None
    descriptor: int | None = None
    try:
        descriptor = os.open(name, _DIRECTORY_FLAGS, dir_fd=parent_descriptor)
    except FileNotFoundError:
        if not create:
            return None
        raise PersistenceError("storage directory is unavailable") from None
    except OSError:
        raise PersistenceError("storage directory is unsafe") from None
    try:
        held = os.fstat(descriptor)
        named = os.stat(name, dir_fd=parent_descriptor, follow_symlinks=False)
        identity = (held.st_dev, held.st_ino)
        if not _valid_private_directory(held, named, identity):
            raise PersistenceError("storage directory is unsafe")
        result = _PrivateDirectory(
            operation,
            parent_descriptor,
            name,
            descriptor,
            identity,
        )
        descriptor = None
        return result
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _valid_private_directory(
    held: os.stat_result,
    named: os.stat_result,
    identity: tuple[int, int],
) -> bool:
    return (
        stat.S_ISDIR(held.st_mode)
        and held.st_uid == os.geteuid()
        and stat.S_IMODE(held.st_mode) == 0o700
        and held.st_dev == identity[0]
        and held.st_ino == identity[1]
        and named.st_dev == identity[0]
        and named.st_ino == identity[1]
    )


def _open_chain(
    operation: StorageRootLeaseOperation,
    names: tuple[str, ...],
    *,
    create: bool,
) -> list[_PrivateDirectory] | None:
    directories: list[_PrivateDirectory] = []
    parent_descriptor = operation.descriptor
    try:
        for name in names:
            directory = _open_private_directory(
                operation,
                parent_descriptor,
                name,
                create=create,
            )
            if directory is None:
                _close_directories(directories)
                return None
            directories.append(directory)
            parent_descriptor = directory.descriptor
        return directories
    except Exception:
        _close_directories(directories)
        raise


def _open_dataset_chain(
    operation: StorageRootLeaseOperation,
    request_identity_sha256: str,
    *,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
    create: bool,
) -> list[_PrivateDirectory] | None:
    return _open_chain(
        operation,
        (
            _DATASET_DIRECTORY,
            profile.directory,
            f"request={request_identity_sha256}",
        ),
        create=create,
    )


def _open_retained_yahoo_v2_dataset_chain(
    operation: StorageRootLeaseOperation, request_identity_sha256: str
) -> list[_PrivateDirectory] | None:
    return _open_chain(
        operation,
        (
            _DATASET_DIRECTORY,
            _YAHOO_V2_PROVIDER_DIRECTORY,
            f"request={request_identity_sha256}",
        ),
        create=False,
    )


def _ensure_directories(directories: list[_PrivateDirectory]) -> None:
    for directory in directories:
        directory.ensure_live()


def _close_directories(directories: list[_PrivateDirectory]) -> None:
    error: OSError | None = None
    for directory in reversed(directories):
        try:
            directory.close()
        except OSError as current:
            error = current
    if error is not None:
        raise PersistenceError("storage descriptor cleanup failed") from None


def _receipt_from_existing(
    directory: _PrivateDirectory,
    *,
    destination: Path,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    provider_version: str,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
    expected_sessions: tuple[date, ...] | None = None,
    outcome: str,
    held_descriptor: int | None = None,
    provider_requests_used: int | None = None,
) -> DownloadReceipt:
    descriptor = held_descriptor
    owns_descriptor = held_descriptor is None
    try:
        directory.ensure_live()
        if descriptor is None:
            descriptor = os.open(
                _PARQUET_NAME,
                _FILE_READ_FLAGS,
                dir_fd=directory.descriptor,
            )
        held_mode = stat.S_IMODE(os.fstat(descriptor).st_mode)
        if held_mode not in (0o400, 0o600):
            raise ValueError
        identity = _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=held_mode,
        )
        with os.fdopen(os.dup(descriptor), "rb") as stream:
            table = pq.read_table(stream)
        _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=held_mode,
            expected_identity=identity,
        )
        retrieved_at, counts = _validate_existing_table(
            table,
            symbols=symbols,
            start=start,
            end=end,
            request_identity_sha256=request_identity_sha256,
            provider_version=provider_version,
            profile=profile,
            expected_sessions=expected_sessions,
        )
        precommit_digest = _held_file_sha256(descriptor)
        _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=held_mode,
            expected_identity=identity,
        )
        os.fsync(descriptor)
        os.fsync(directory.descriptor)
        _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=held_mode,
            expected_identity=identity,
        )
        if held_mode == 0o600:
            os.fchmod(descriptor, 0o400)
            os.fsync(descriptor)
            directory.ensure_live()
            os.fsync(directory.descriptor)
            committed_identity = _require_exact_private_file(
                directory,
                _PARQUET_NAME,
                descriptor,
                expected_mode=0o400,
            )
            committed_digest = _held_file_sha256(descriptor)
            _require_exact_private_file(
                directory,
                _PARQUET_NAME,
                descriptor,
                expected_mode=0o400,
                expected_identity=committed_identity,
            )
            with os.fdopen(os.dup(descriptor), "rb") as stream:
                committed_table = pq.read_table(stream)
            _require_exact_private_file(
                directory,
                _PARQUET_NAME,
                descriptor,
                expected_mode=0o400,
                expected_identity=committed_identity,
            )
            committed_retrieved_at, committed_counts = _validate_existing_table(
                committed_table,
                symbols=symbols,
                start=start,
                end=end,
                request_identity_sha256=request_identity_sha256,
                provider_version=provider_version,
                profile=profile,
                expected_sessions=expected_sessions,
            )
            _require_exact_private_file(
                directory,
                _PARQUET_NAME,
                descriptor,
                expected_mode=0o400,
                expected_identity=committed_identity,
            )
            if committed_digest != precommit_digest or not committed_table.equals(
                table, check_metadata=True
            ):
                raise ValueError
            table = committed_table
            retrieved_at = committed_retrieved_at
            counts = committed_counts
        else:
            _require_exact_private_file(
                directory,
                _PARQUET_NAME,
                descriptor,
                expected_mode=0o400,
                expected_identity=identity,
            )
    except Exception:
        raise PersistenceError("existing dataset is invalid") from None
    finally:
        if owns_descriptor and descriptor is not None:
            os.close(descriptor)
    return DownloadReceipt(
        instruments=tuple(_instrument_from_key(value) for value in symbols),
        start=start,
        end=end,
        destination=destination,
        request_identity_sha256=request_identity_sha256,
        retrieved_at=retrieved_at,
        provider=profile.provider,
        provider_version=provider_version,
        price_basis=profile.price_basis,
        volume_basis=profile.volume_basis,
        row_count=table.num_rows,
        rows_by_instrument=tuple((symbol, counts[symbol]) for symbol in symbols),
        outcome=outcome,
        provider_requests_used=provider_requests_used,
    )


def _retained_yahoo_v2_receipt_from_existing(
    directory: _PrivateDirectory,
    *,
    destination: Path,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    provider_version: str,
) -> RetainedYahooDatasetReceiptV2:
    descriptor: int | None = None
    try:
        directory.ensure_live()
        descriptor = os.open(
            _PARQUET_NAME,
            _FILE_READ_FLAGS,
            dir_fd=directory.descriptor,
        )
        identity = _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=0o400,
        )
        before_digest = _held_file_sha256(descriptor)
        with os.fdopen(os.dup(descriptor), "rb") as stream:
            table = pq.read_table(stream)
        _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=0o400,
            expected_identity=identity,
        )
        retrieved_at, counts = _validate_retained_yahoo_v2_table(
            table,
            symbols=symbols,
            start=start,
            end=end,
            request_identity_sha256=request_identity_sha256,
            provider_version=provider_version,
        )
        if _held_file_sha256(descriptor) != before_digest:
            raise ValueError
        _require_exact_private_file(
            directory,
            _PARQUET_NAME,
            descriptor,
            expected_mode=0o400,
            expected_identity=identity,
        )
    except Exception:
        raise PersistenceError("retained Yahoo V2 dataset is invalid") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return RetainedYahooDatasetReceiptV2(
        symbols=symbols,
        start=start,
        end=end,
        destination=destination,
        request_identity_sha256=request_identity_sha256,
        retrieved_at=retrieved_at,
        provider=_YAHOO_V2_PROVIDER,
        provider_version=provider_version,
        price_basis=_YAHOO_V2_PRICE_BASIS,
        volume_basis=_YAHOO_V2_VOLUME_BASIS,
        row_count=table.num_rows,
        rows_by_symbol=tuple((symbol, counts[symbol]) for symbol in symbols),
        outcome="REUSED",
    )


def _file_identity(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        metadata.st_uid,
        metadata.st_nlink,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _require_exact_private_file(
    directory: _PrivateDirectory,
    name: str,
    descriptor: int,
    *,
    expected_mode: int = 0o400,
    expected_nlink: int = 1,
    expected_identity: tuple[int, ...] | None = None,
) -> tuple[int, ...]:
    directory.ensure_live()
    held = os.fstat(descriptor)
    named = os.stat(name, dir_fd=directory.descriptor, follow_symlinks=False)
    identity = _file_identity(held)
    if (
        not stat.S_ISREG(held.st_mode)
        or held.st_uid != os.geteuid()
        or stat.S_IMODE(held.st_mode) != expected_mode
        or held.st_nlink != expected_nlink
        or _file_identity(named) != identity
        or (expected_identity is not None and identity != expected_identity)
    ):
        raise OSError(errno.EBUSY, "dataset identity changed")
    return identity


def _held_file_sha256(descriptor: int) -> str:
    digest = hashlib.sha256()
    size = os.fstat(descriptor).st_size
    offset = 0
    while offset < size:
        chunk = os.pread(descriptor, min(size - offset, 1024 * 1024), offset)
        if not chunk:
            raise OSError(errno.EIO, "dataset read failed")
        digest.update(chunk)
        offset += len(chunk)
    return digest.hexdigest()


def _parquet_metadata(
    *,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    retrieved_at: datetime,
    provider_version: str,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
) -> dict[bytes, bytes]:
    return {
        b"configuration_identity_sha256": _configuration_identity(profile).encode(
            "ascii"
        ),
        b"contract_version": _CONTRACT_VERSION.encode("ascii"),
        b"end": end.isoformat().encode("ascii"),
        b"price_basis": profile.price_basis.encode("ascii"),
        b"provider": profile.provider.encode("ascii"),
        b"provider_version": provider_version.encode("ascii"),
        b"request_identity_sha256": request_identity_sha256.encode("ascii"),
        b"retrieved_at": retrieved_at.isoformat().encode("ascii"),
        b"schema_identity_sha256": _schema_identity(profile).encode("ascii"),
        b"schema_version": _SCHEMA_VERSION.encode("ascii"),
        b"start": start.isoformat().encode("ascii"),
        b"instrument_keys": json.dumps(
            symbols,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("ascii"),
        b"volume_basis": profile.volume_basis.encode("ascii"),
    }


def _validate_existing_table(  # noqa: C901 - explicit retained-table bounds
    table: Any,
    *,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    provider_version: str,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
    expected_sessions: tuple[date, ...] | None = None,
) -> tuple[datetime, dict[str, int]]:
    raw_metadata: object = table.schema.metadata
    if type(raw_metadata) is not dict:
        raise ValueError
    metadata = cast(dict[bytes, bytes], raw_metadata)
    raw_retrieved_at = metadata.get(b"retrieved_at")
    if type(raw_retrieved_at) is not bytes:
        raise ValueError
    retrieved_at = datetime.fromisoformat(raw_retrieved_at.decode("ascii"))
    if not table.schema.remove_metadata().equals(
        _data_schema(),
        check_metadata=True,
    ) or metadata != _parquet_metadata(
        symbols=symbols,
        start=start,
        end=end,
        request_identity_sha256=request_identity_sha256,
        retrieved_at=retrieved_at,
        provider_version=provider_version,
        profile=profile,
    ):
        raise ValueError
    records = cast(list[Mapping[str, object]], table.to_pylist())
    if (
        retrieved_at.tzinfo is None
        or retrieved_at.utcoffset() != timedelta(0)
        or not records
    ):
        raise ValueError
    keys: list[tuple[str, date]] = []
    counts = dict.fromkeys(symbols, 0)
    for record in records:
        if set(record) != {
            "isin",
            "exchange",
            "symbol",
            "session",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "source_open",
            "source_high",
            "source_low",
            "source_close",
            "source_adjusted_close",
            "source_adjustment_factor",
        }:
            raise ValueError
        identity = BharatStockInstrument(
            cast(str, record["isin"]),
            cast(str, record["exchange"]),
            cast(str, record["symbol"]),
        )
        symbol = _instrument_key(identity)
        session = record["session"]
        if (
            type(symbol) is not str
            or symbol not in symbols
            or type(session) is not date
            or session < start
            or session > end
        ):
            raise ValueError
        _validate_source_reported_record(record)
        keys.append((symbol, session))
        counts[symbol] += 1
    positions = {symbol: position for position, symbol in enumerate(symbols)}
    if tuple(keys) != tuple(
        sorted(set(keys), key=lambda key: (positions[key[0]], key[1]))
    ):
        raise ValueError
    if expected_sessions is not None:
        expected = set(expected_sessions)
        observed: dict[str, set[date]] = {}
        for symbol, session in keys:
            observed.setdefault(symbol, set()).add(session)
        if any(observed.get(symbol, set()) != expected for symbol in symbols):
            raise ValueError
    return retrieved_at, counts


def _validate_source_reported_record(record: Mapping[str, object]) -> None:
    price = BharatStockDailyPrice(
        session=cast(date, record["session"]),
        open=_source_decimal(record["source_open"]),
        high=_source_decimal(record["source_high"]),
        low=_source_decimal(record["source_low"]),
        close=_source_decimal(record["source_close"]),
        volume=cast(int, record["volume"]),
        adjusted_close=(
            None
            if record["source_adjusted_close"] is None
            else _source_decimal(record["source_adjusted_close"])
        ),
        adjustment_factor=(
            None
            if record["source_adjustment_factor"] is None
            else _source_decimal(record["source_adjustment_factor"])
        ),
    )
    source_reported_ohlc = (
        float(price.open),
        float(price.high),
        float(price.low),
        float(price.close),
    )
    _validate_ohlcv_values((*source_reported_ohlc, price.volume), ValueError)
    if tuple(record[field] for field in ("open", "high", "low", "close")) != (
        source_reported_ohlc
    ):
        raise ValueError("stored OHLC differs from source-reported OHLC")


def _source_decimal(value: object) -> Decimal:
    if type(value) is not str:
        raise ValueError("source price must retain its decimal representation")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError("source price is invalid") from None
    if str(result) != value:
        raise ValueError("source price representation is not canonical")
    return result


def _data_schema() -> Any:
    return pa.schema(
        (
            pa.field("isin", pa.string(), nullable=False),
            pa.field("exchange", pa.string(), nullable=False),
            pa.field("symbol", pa.string(), nullable=False),
            pa.field("session", pa.date32(), nullable=False),
            pa.field("open", pa.float64(), nullable=False),
            pa.field("high", pa.float64(), nullable=False),
            pa.field("low", pa.float64(), nullable=False),
            pa.field("close", pa.float64(), nullable=False),
            pa.field("volume", pa.int64(), nullable=False),
            pa.field("source_open", pa.string(), nullable=False),
            pa.field("source_high", pa.string(), nullable=False),
            pa.field("source_low", pa.string(), nullable=False),
            pa.field("source_close", pa.string(), nullable=False),
            pa.field("source_adjusted_close", pa.string(), nullable=True),
            pa.field("source_adjustment_factor", pa.string(), nullable=True),
        )
    )


def _yahoo_v2_parquet_metadata(
    *,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    retrieved_at: datetime,
    provider_version: str,
) -> dict[bytes, bytes]:
    return {
        b"configuration_identity_sha256": _yahoo_v2_configuration_identity().encode(
            "ascii"
        ),
        b"contract_version": _YAHOO_V2_CONTRACT_VERSION.encode("ascii"),
        b"end": end.isoformat().encode("ascii"),
        b"price_basis": _YAHOO_V2_PRICE_BASIS.encode("ascii"),
        b"provider": _YAHOO_V2_PROVIDER.encode("ascii"),
        b"provider_version": provider_version.encode("ascii"),
        b"request_identity_sha256": request_identity_sha256.encode("ascii"),
        b"retrieved_at": retrieved_at.isoformat().encode("ascii"),
        b"schema_identity_sha256": _yahoo_v2_schema_identity().encode("ascii"),
        b"schema_version": _YAHOO_V2_SCHEMA_VERSION.encode("ascii"),
        b"start": start.isoformat().encode("ascii"),
        b"symbols": json.dumps(
            symbols,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("ascii"),
        b"volume_basis": _YAHOO_V2_VOLUME_BASIS.encode("ascii"),
    }


def _yahoo_v2_data_schema() -> Any:
    return pa.schema(
        (
            pa.field("symbol", pa.string(), nullable=False),
            pa.field("session", pa.date32(), nullable=False),
            pa.field("open", pa.float64(), nullable=False),
            pa.field("high", pa.float64(), nullable=False),
            pa.field("low", pa.float64(), nullable=False),
            pa.field("close", pa.float64(), nullable=False),
            pa.field("volume", pa.int64(), nullable=False),
        )
    )


def _validate_retained_yahoo_v2_table(
    table: Any,
    *,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    provider_version: str,
) -> tuple[datetime, dict[str, int]]:
    raw_metadata: object = table.schema.metadata
    if type(raw_metadata) is not dict:
        raise ValueError
    metadata = cast(dict[bytes, bytes], raw_metadata)
    raw_retrieved_at = metadata.get(b"retrieved_at")
    if type(raw_retrieved_at) is not bytes:
        raise ValueError
    retrieved_at = datetime.fromisoformat(raw_retrieved_at.decode("ascii"))
    if not table.schema.remove_metadata().equals(
        _yahoo_v2_data_schema(),
        check_metadata=True,
    ) or metadata != _yahoo_v2_parquet_metadata(
        symbols=symbols,
        start=start,
        end=end,
        request_identity_sha256=request_identity_sha256,
        retrieved_at=retrieved_at,
        provider_version=provider_version,
    ):
        raise ValueError
    records = cast(list[Mapping[str, object]], table.to_pylist())
    if (
        retrieved_at.tzinfo is None
        or retrieved_at.utcoffset() != timedelta(0)
        or not records
    ):
        raise ValueError
    keys: list[tuple[str, date]] = []
    counts = dict.fromkeys(symbols, 0)
    for record in records:
        if set(record) != {
            "symbol",
            "session",
            "open",
            "high",
            "low",
            "close",
            "volume",
        }:
            raise ValueError
        symbol = record["symbol"]
        session = record["session"]
        if (
            type(symbol) is not str
            or symbol not in symbols
            or type(session) is not date
            or session < start
            or session > end
        ):
            raise ValueError
        _validate_ohlcv_values(
            (
                record["open"],
                record["high"],
                record["low"],
                record["close"],
                record["volume"],
            ),
            ValueError,
        )
        keys.append((symbol, session))
        counts[symbol] += 1
    positions = {symbol: position for position, symbol in enumerate(symbols)}
    if tuple(keys) != tuple(
        sorted(set(keys), key=lambda key: (positions[key[0]], key[1]))
    ):
        raise ValueError
    return retrieved_at, counts


def _parquet_table(
    rows: list[tuple[object, ...]],
    *,
    symbols: tuple[str, ...],
    start: date,
    end: date,
    request_identity_sha256: str,
    retrieved_at: datetime,
    provider_version: str,
    profile: _ProviderProfile = _BHARATSTOCK_PROFILE,
) -> Any:
    schema = _data_schema().with_metadata(
        _parquet_metadata(
            symbols=symbols,
            start=start,
            end=end,
            request_identity_sha256=request_identity_sha256,
            retrieved_at=retrieved_at,
            provider_version=provider_version,
            profile=profile,
        )
    )
    identities = {key: _instrument_from_key(key) for key in symbols}
    records = tuple(
        {
            "isin": identities[cast(str, row[0])].isin,
            "exchange": identities[cast(str, row[0])].exchange,
            "symbol": identities[cast(str, row[0])].symbol,
            "session": date.fromisoformat(cast(str, row[1])),
            "open": row[2],
            "high": row[3],
            "low": row[4],
            "close": row[5],
            "volume": row[6],
            "source_open": row[7],
            "source_high": row[8],
            "source_low": row[9],
            "source_close": row[10],
            "source_adjusted_close": row[11],
            "source_adjustment_factor": row[12],
        }
        for row in rows
    )
    return pa.Table.from_pylist(records, schema=schema)


def _persist(table: Any, directory: _PrivateDirectory, name: str) -> int:
    descriptor: int | None = None
    complete = False
    try:
        directory.ensure_live()
        descriptor = os.open(
            name,
            _FILE_CREATE_FLAGS,
            0o600,
            dir_fd=directory.descriptor,
        )
        with os.fdopen(os.dup(descriptor), "wb") as stream:
            pq.write_table(
                table,
                stream,
                compression="zstd",
                version="2.6",
                write_statistics=True,
            )
            stream.flush()
        os.fsync(descriptor)
        identity = _require_exact_private_file(
            directory,
            name,
            descriptor,
            expected_mode=0o600,
        )
        os.fsync(directory.descriptor)
        _require_exact_private_file(
            directory,
            name,
            descriptor,
            expected_mode=0o600,
            expected_identity=identity,
        )
        complete = True
        return descriptor
    except FileExistsError:
        raise PersistenceError("destination already exists") from None
    except Exception:
        raise PersistenceError("destination write failed") from None
    finally:
        if descriptor is not None and not complete:
            os.close(descriptor)
