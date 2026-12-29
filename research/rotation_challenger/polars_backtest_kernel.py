"""Optional Polars + Parquet warm-cache ranking kernel (Milestone B, slice 3a).

Polars is an optional dependency: this module never imports ``polars`` at module
import time.  Pure metadata/cache-key helpers work without Polars; all kernel
operations raise :class:`PolarsUnavailableError` when the optional package is
absent.  The module is read-only with respect to broker/order state and performs
no network calls.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import importlib
import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, cast

if TYPE_CHECKING:
    import polars as pl

KERNEL_VERSION: Final = "polars-backtest-kernel@v2"
RANKING_CONTRACT_VERSION: Final = "polars-backtest-ranking@v2"
LEGACY_RANKING_CONTRACT_VERSION: Final = "polars-backtest-ranking@v1"
SCORING_START_OBSERVATIONS: Final = 100
SCORING_START_DAY_INDEX: Final = SCORING_START_OBSERVATIONS - 1
LEGACY_V1_SCORING_START_DAY_INDEX: Final = 100
CACHE_SCHEMA: Final = "ohlcv-parquet-cache@v1"
CACHE_SCHEMA_VERSION: Final = 1
OHLCV_COLUMNS: Final[tuple[str, ...]] = (
    "symbol",
    "session",
    "open",
    "high",
    "low",
    "close",
    "volume",
)
FEATURE_COLUMNS: Final[tuple[str, ...]] = (
    "weekly",
    "candle",
    "clv5",
    "extension",
    "risk_neg_vol",
    "avg_range_pct",
    "sma100",
    "ret20",
    "med_range20",
    "prior_high20",
    "ext_range",
    "clenow90",
)
SUPPORTED_PROFILES: Final[tuple[str, ...]] = (
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
)
_PROFILE_WEIGHTS: Final[dict[str, tuple[float, float, float]]] = {
    "BASELINE_R4": (1.0, 0.0, 0.0),
    "GATE_RANK_NOVOL_PLUS_RETAIN": (0.75, 0.25, 0.0),
    "NOVOL15_CLENOW10_BREADTH42_CAP30": (0.75, 0.15, 0.10),
    "NOVOL15_CL10_WEEKLY3D_B42C30": (0.75, 0.15, 0.10),
}
_DIGEST: Final = re.compile(r"^[0-9a-f]{64}\Z")
_SYMBOL: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9&._-]{0,63}\Z")


class PolarsUnavailableError(RuntimeError):
    """Raised when the optional Polars dependency is not installed."""


class OhlcvKernelError(ValueError):
    """Invalid input or contract violation for the Polars ranking kernel."""


class OhlcvSchemaError(OhlcvKernelError):
    """Input OHLCV/ranking/feature frame violates the kernel schema."""


class OhlcvCalendarError(OhlcvKernelError):
    """Authoritative session calendar is missing or does not cover inputs."""


class MissingSessionCalendarError(OhlcvCalendarError):
    """No explicit authoritative session calendar was supplied."""


class IncompleteSessionCalendarError(OhlcvCalendarError):
    """Session calendar does not cover every ranking/OHLCV session."""


class OhlcvCacheError(RuntimeError):
    """Immutable cache storage or integrity error."""


class CacheNotFoundError(OhlcvCacheError):
    """Requested content-addressed cache entry does not exist."""


class CacheKeyMismatchError(OhlcvCacheError):
    """Cache key or manifest fields do not match the requested input/range."""


class CacheIntegrityError(OhlcvCacheError):
    """Existing immutable cache bytes or manifest are corrupt/conflicting."""


@dataclass(frozen=True, slots=True)
class OhlcvParquetCache:
    """Handle to an immutable content-addressed OHLCV Parquet cache entry."""

    cache_key: str
    cache_path: Path
    manifest_path: Path
    manifest: dict[str, Any]
    input_digest: str
    reused_existing: bool


@dataclass(frozen=True, slots=True)
class LoadedOhlcvParquetCache:
    """Validated warm cache frame plus its immutable provenance manifest."""

    frame: pl.DataFrame
    cache_key: str
    cache_path: Path
    manifest_path: Path
    manifest: dict[str, Any]
    input_digest: str


def polars_available() -> bool:
    """Return whether the optional ``polars`` package can be imported."""
    try:
        importlib.import_module("polars")
    except ImportError:
        return False
    return True


def _require_polars() -> Any:
    try:
        return importlib.import_module("polars")
    except ImportError:
        raise PolarsUnavailableError(
            "polars is optional and is not installed in this environment"
        ) from None


def polars_engine_metadata() -> dict[str, Any]:
    """Return optional-dependency status and the frozen supported profile list."""
    available = polars_available()
    version: str | None = None
    if available:
        try:
            module = importlib.import_module("polars")
        except ImportError:
            available = False
        else:
            raw_version = getattr(module, "__version__", None)
            if isinstance(raw_version, str):
                version = raw_version
    return {
        "kernel_version": KERNEL_VERSION,
        "polars_available": available,
        "polars_version": version,
        "optional_dependency": {
            "name": "polars",
            "installed": available,
            "version": version,
        },
        "cache_schema_version": CACHE_SCHEMA_VERSION,
        "supported_profiles": list(SUPPORTED_PROFILES),
        "ranking_contract_version": RANKING_CONTRACT_VERSION,
        "scoring_start_observations": SCORING_START_OBSERVATIONS,
        "scoring_start_day_index": SCORING_START_DAY_INDEX,
        "legacy_v1_scoring_start_day_index": LEGACY_V1_SCORING_START_DAY_INDEX,
    }


def _coerce_date_optional(value: date | str | None, field: str) -> date | None:
    if value is None:
        return None
    if type(value) is date:
        return value
    if type(value) is str:
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise OhlcvKernelError(f"invalid {field}")


def _coerce_symbols(symbols: Sequence[str] | None) -> tuple[str, ...] | None:
    if symbols is None:
        return None
    if isinstance(symbols, str):
        raise OhlcvKernelError("symbols must be a sequence of symbols, not text")
    normalized: set[str] = set()
    for raw in symbols:
        if type(raw) is not str:
            raise OhlcvKernelError("symbols must contain text")
        symbol = raw.strip()
        if _SYMBOL.fullmatch(symbol) is None:
            raise OhlcvKernelError("invalid symbol in symbols filter")
        normalized.add(symbol)
    if not normalized:
        raise OhlcvKernelError("symbols filter must not be empty")
    return tuple(sorted(normalized))


def _require_digest(value: object, field: str = "input_digest") -> str:
    if type(value) is not str or _DIGEST.fullmatch(value.lower()) is None:
        raise OhlcvKernelError(f"invalid {field}")
    return value.lower()


def ohlcv_cache_digest(
    *,
    input_digest: str,
    from_session: date | str | None = None,
    to_session: date | str | None = None,
    symbols: Sequence[str] | None = None,
    schema_version: int = CACHE_SCHEMA_VERSION,
    kernel_version: str = KERNEL_VERSION,
) -> str:
    """Compute deterministic content-addressed key for an OHLCV cache slice."""
    digest = _require_digest(input_digest)
    from_date = _coerce_date_optional(from_session, "from_session")
    to_date = _coerce_date_optional(to_session, "to_session")
    if from_date is not None and to_date is not None and from_date > to_date:
        raise OhlcvKernelError("from_session must be <= to_session")
    if type(schema_version) is not int or schema_version < 1:
        raise OhlcvKernelError("invalid schema_version")
    if type(kernel_version) is not str or not kernel_version.strip():
        raise OhlcvKernelError("invalid kernel_version")
    normalized_symbols = _coerce_symbols(symbols)
    payload = {
        "schema_version": schema_version,
        "kernel_version": kernel_version,
        "input_digest": digest,
        "from_session": None if from_date is None else from_date.isoformat(),
        "to_session": None if to_date is None else to_date.isoformat(),
        "symbols": None if normalized_symbols is None else list(normalized_symbols),
    }
    encoded = json.dumps(
        payload,
        allow_nan=False,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _discover_parquet_files(source: Path | str) -> tuple[tuple[Path, ...], Path]:
    path = Path(source)
    if path.is_file():
        if path.suffix.lower() != ".parquet":
            raise OhlcvCacheError("OHLCV source file must be Parquet")
        return (path,), path.parent
    if path.is_dir():
        data_files = tuple(sorted(p for p in path.rglob("data.parquet") if p.is_file()))
        files = data_files or tuple(
            sorted(p for p in path.rglob("*.parquet") if p.is_file())
        )
        if not files:
            raise OhlcvCacheError("no Parquet OHLCV input files found")
        return files, path
    raise OhlcvCacheError("OHLCV source path does not exist")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        raise OhlcvCacheError("could not read OHLCV source file") from None
    return digest.hexdigest()


def _hash_parquet_files(files: Sequence[Path], base: Path) -> str:
    digest = hashlib.sha256()
    digest.update(b"ohlcv-source-input@v1\n")
    for path in files:
        try:
            relative = path.relative_to(base).as_posix()
        except ValueError:
            relative = path.name
        file_digest = _sha256_file(path)
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_digest.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def ohlcv_source_input_digest(source: Path | str) -> str:
    """Hash sorted Parquet source files by relative path and file bytes."""
    files, base = _discover_parquet_files(source)
    return _hash_parquet_files(files, base)


def _numeric_dtypes(pl: Any) -> tuple[object, ...]:
    return (
        pl.Float64,
        pl.Float32,
        pl.Int64,
        pl.Int32,
        pl.Int16,
        pl.Int8,
        pl.UInt64,
        pl.UInt32,
        pl.UInt16,
        pl.UInt8,
    )


def _validate_input_schema(pl: Any, frame: object) -> pl.DataFrame:
    if not isinstance(frame, pl.DataFrame):
        raise OhlcvSchemaError("OHLCV input must be a Polars DataFrame")
    schema = frame.schema
    missing = [name for name in OHLCV_COLUMNS if name not in schema]
    if missing:
        raise OhlcvSchemaError(f"OHLCV schema missing columns: {', '.join(missing)}")
    if schema["symbol"] != pl.String:
        raise OhlcvSchemaError("symbol column must be String")
    if schema["session"] != pl.Date:
        raise OhlcvSchemaError("session column must be Date")
    numeric = _numeric_dtypes(pl)
    for name in ("open", "high", "low", "close", "volume"):
        if schema[name] not in numeric:
            raise OhlcvSchemaError(f"{name} column must be numeric")
    return frame


def _canonical_ohlcv_frame(pl: Any, frame: object) -> pl.DataFrame:
    validated = _validate_input_schema(pl, frame)
    return validated.select(
        [
            pl.col("symbol").cast(pl.String).alias("symbol"),
            pl.col("session").cast(pl.Date).alias("session"),
            pl.col("open").cast(pl.Float64).alias("open"),
            pl.col("high").cast(pl.Float64).alias("high"),
            pl.col("low").cast(pl.Float64).alias("low"),
            pl.col("close").cast(pl.Float64).alias("close"),
            pl.col("volume").cast(pl.Float64).alias("volume"),
        ]
    )


def _normalize_and_validate_filtered_frame(
    pl: Any,
    raw: pl.DataFrame,
    *,
    from_date: date | None,
    to_date: date | None,
    symbols: tuple[str, ...] | None,
) -> pl.DataFrame:
    frame = raw
    if from_date is not None:
        frame = frame.filter(pl.col("session") >= from_date)
    if to_date is not None:
        frame = frame.filter(pl.col("session") <= to_date)
    if symbols is not None:
        frame = frame.filter(pl.col("symbol").is_in(list(symbols)))
    if frame.height == 0:
        raise OhlcvSchemaError("OHLCV selection has no rows")
    if (
        frame.filter(
            pl.col("symbol").is_null()
            | pl.col("session").is_null()
            | (pl.col("symbol").str.strip_chars() == "")
        ).height
        > 0
    ):
        raise OhlcvSchemaError("OHLCV key columns contain null/blank values")
    duplicate = frame.select(
        pl.struct(["symbol", "session"]).is_duplicated().any()
    ).item()
    if bool(duplicate):
        value_columns = ("open", "high", "low", "close", "volume")
        conflicts = (
            frame.group_by(["symbol", "session"])
            .agg([pl.col(name).n_unique().alias(name) for name in value_columns])
            .filter(pl.any_horizontal([pl.col(name) > 1 for name in value_columns]))
        )
        if conflicts.height > 0:
            raise OhlcvSchemaError("conflicting duplicate (symbol, session) OHLCV keys")
        frame = frame.unique(
            subset=["symbol", "session"],
            keep="first",
            maintain_order=True,
        )
    return frame.sort(["symbol", "session"])


def _frame_input_digest(pl: Any, frame: pl.DataFrame) -> str:
    canonical = _canonical_ohlcv_frame(pl, frame).sort(["symbol", "session"])
    digest = hashlib.sha256()
    digest.update(b"ohlcv-frame-input@v1\n")
    digest.update(str(canonical.height).encode("ascii"))
    digest.update(b"\n")
    for row in canonical.iter_rows():
        symbol, session, open_value, high, low, close, volume = row
        symbol_text = "" if symbol is None else str(symbol)
        session_text = (
            session.isoformat()
            if isinstance(session, date)
            else ""
            if session is None
            else str(session)
        )
        value_texts = [
            "null" if value is None else repr(float(value))
            for value in (open_value, high, low, close, volume)
        ]
        digest.update(
            ("\0".join([symbol_text, session_text, *value_texts]) + "\n").encode(
                "utf-8"
            )
        )
    return digest.hexdigest()


def _manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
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


def _ensure_private_dir(path: Path) -> None:
    if path.is_symlink():
        raise OhlcvCacheError("cache directory must not be a symlink")
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        raise OhlcvCacheError("could not create cache directory") from None
    try:
        info = path.stat()
    except OSError:
        raise OhlcvCacheError("could not inspect cache directory") from None
    if not path.is_dir() or info.st_mode & 0o077:
        raise OhlcvCacheError("cache directory permissions are not private")


def _cache_paths(cache_root: Path, cache_key: str) -> tuple[Path, Path]:
    return (
        cache_root / "ohlcv" / f"{cache_key}.parquet",
        cache_root / "manifests" / f"{cache_key}.json",
    )


def _is_regular_file(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return path.is_file() and not path.is_symlink() and info.st_size > 0


def _parse_manifest_file(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise CacheIntegrityError("cache manifest is not a regular file")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise CacheIntegrityError("cache manifest is unreadable") from None
    if not isinstance(raw, dict):
        raise CacheIntegrityError("cache manifest is not an object")
    manifest = cast(dict[str, Any], raw)
    expected_keys = {
        "schema",
        "schema_version",
        "kernel_version",
        "cache_key",
        "input_digest",
        "from_session",
        "to_session",
        "symbols",
        "columns",
        "dtypes",
        "row_count",
        "symbol_count",
        "session_count",
        "min_session",
        "max_session",
        "parquet_sha256",
        "parquet_bytes",
        "compression",
    }
    if set(manifest) != expected_keys:
        raise CacheIntegrityError("cache manifest schema is invalid")
    return manifest


def _validate_manifest_fields(  # noqa: C901 - closed manifest contract
    manifest: Mapping[str, Any],
    *,
    cache_key: str,
    input_digest: str | None,
    from_date: date | None,
    to_date: date | None,
    symbols: tuple[str, ...] | None,
    require_requested_fields: bool,
) -> None:
    if manifest["schema"] != CACHE_SCHEMA:
        raise CacheIntegrityError("cache manifest schema identifier mismatch")
    if manifest["schema_version"] != CACHE_SCHEMA_VERSION:
        raise CacheIntegrityError("cache manifest schema version mismatch")
    if manifest["kernel_version"] != KERNEL_VERSION:
        raise CacheIntegrityError("cache manifest kernel version mismatch")
    if manifest["cache_key"] != cache_key:
        raise CacheKeyMismatchError("cache manifest key mismatch")
    if manifest["columns"] != list(OHLCV_COLUMNS):
        raise CacheIntegrityError("cache manifest column list mismatch")
    if manifest["dtypes"] != {
        "symbol": "String",
        "session": "Date",
        "open": "Float64",
        "high": "Float64",
        "low": "Float64",
        "close": "Float64",
        "volume": "Float64",
    }:
        raise CacheIntegrityError("cache manifest dtype map mismatch")
    if (
        type(manifest["input_digest"]) is not str
        or _DIGEST.fullmatch(manifest["input_digest"]) is None
    ):
        raise CacheIntegrityError("cache manifest input digest invalid")
    for field, expected in (
        ("from_session", None if from_date is None else from_date.isoformat()),
        ("to_session", None if to_date is None else to_date.isoformat()),
    ):
        value = manifest[field]
        if value is not None:
            if not isinstance(value, str):
                raise CacheIntegrityError(f"cache manifest {field} invalid")
            try:
                date.fromisoformat(value)
            except ValueError:
                raise CacheIntegrityError(f"cache manifest {field} invalid") from None
        if (expected is not None or require_requested_fields) and value != expected:
            raise CacheKeyMismatchError(
                f"cache manifest {field} does not match requested range"
            )
    if symbols is not None or require_requested_fields:
        expected_symbols = None if symbols is None else list(symbols)
        if manifest["symbols"] != expected_symbols:
            raise CacheKeyMismatchError(
                "cache manifest symbols do not match requested symbols"
            )
    else:
        value = manifest["symbols"]
        if value is not None and (
            not isinstance(value, list) or any(type(item) is not str for item in value)
        ):
            raise CacheIntegrityError("cache manifest symbols invalid")
    if input_digest is not None and manifest["input_digest"] != input_digest:
        raise CacheKeyMismatchError(
            "cache manifest input digest does not match requested digest"
        )
    try:
        recomputed_key = ohlcv_cache_digest(
            input_digest=manifest["input_digest"],
            from_session=manifest["from_session"],
            to_session=manifest["to_session"],
            symbols=manifest["symbols"],
            schema_version=manifest["schema_version"],
            kernel_version=manifest["kernel_version"],
        )
    except OhlcvKernelError as exc:
        raise CacheIntegrityError("cache manifest identity fields invalid") from exc
    if recomputed_key != cache_key:
        raise CacheKeyMismatchError(
            "cache manifest identity fields do not match cache key"
        )
    for field in ("row_count", "symbol_count", "session_count", "parquet_bytes"):
        if type(manifest[field]) is not int or manifest[field] < 0:
            raise CacheIntegrityError(f"cache manifest {field} invalid")
    for field in ("min_session", "max_session"):
        if type(manifest[field]) is not str:
            raise CacheIntegrityError(f"cache manifest {field} invalid")
        try:
            date.fromisoformat(manifest[field])
        except ValueError:
            raise CacheIntegrityError(f"cache manifest {field} invalid") from None
    if (
        type(manifest["parquet_sha256"]) is not str
        or _DIGEST.fullmatch(manifest["parquet_sha256"]) is None
    ):
        raise CacheIntegrityError("cache manifest parquet digest invalid")
    if type(manifest["compression"]) is not str or not manifest["compression"].strip():
        raise CacheIntegrityError("cache manifest compression invalid")


def _validate_loaded_frame(  # noqa: C901 - explicit cache integrity checks
    pl: Any,
    frame: pl.DataFrame,
    manifest: Mapping[str, Any],
) -> pl.DataFrame:
    if frame.columns != list(OHLCV_COLUMNS):
        raise CacheIntegrityError("cached Parquet schema columns mismatch")
    expected_dtypes = {
        "symbol": pl.String,
        "session": pl.Date,
        "open": pl.Float64,
        "high": pl.Float64,
        "low": pl.Float64,
        "close": pl.Float64,
        "volume": pl.Float64,
    }
    if any(frame.schema[name] != dtype for name, dtype in expected_dtypes.items()):
        raise CacheIntegrityError("cached Parquet schema dtypes mismatch")
    if frame.height != manifest["row_count"]:
        raise CacheIntegrityError("cached Parquet row count mismatch")
    if frame.height == 0:
        raise CacheIntegrityError("cached Parquet is empty")
    if not frame.select(["symbol", "session"]).equals(
        frame.select(["symbol", "session"]).sort(["symbol", "session"])
    ):
        raise CacheIntegrityError("cached Parquet keys are not canonically sorted")
    duplicate = frame.select(
        pl.struct(["symbol", "session"]).is_duplicated().any()
    ).item()
    if bool(duplicate):
        raise CacheIntegrityError("cached Parquet contains duplicate keys")
    if frame["symbol"].null_count() > 0 or frame["session"].null_count() > 0:
        raise CacheIntegrityError("cached Parquet key columns contain nulls")
    min_session = frame["session"].min()
    max_session = frame["session"].max()
    if not isinstance(min_session, date) or not isinstance(max_session, date):
        raise CacheIntegrityError("cached Parquet session range invalid")
    if min_session.isoformat() != manifest["min_session"]:
        raise CacheIntegrityError("cached Parquet min session mismatch")
    if max_session.isoformat() != manifest["max_session"]:
        raise CacheIntegrityError("cached Parquet max session mismatch")
    if int(frame["symbol"].n_unique()) != manifest["symbol_count"]:
        raise CacheIntegrityError("cached Parquet symbol count mismatch")
    if int(frame["session"].n_unique()) != manifest["session_count"]:
        raise CacheIntegrityError("cached Parquet session count mismatch")
    from_text = manifest["from_session"]
    to_text = manifest["to_session"]
    if isinstance(from_text, str) and min_session < date.fromisoformat(from_text):
        raise CacheIntegrityError("cached Parquet precedes requested from_session")
    if isinstance(to_text, str) and max_session > date.fromisoformat(to_text):
        raise CacheIntegrityError("cached Parquet exceeds requested to_session")
    symbols_value = manifest["symbols"]
    if isinstance(symbols_value, list):
        allowed = set(cast(list[str], symbols_value))
        observed = set(frame["symbol"].unique().to_list())
        if not observed.issubset(allowed):
            raise CacheIntegrityError("cached Parquet contains unrequested symbols")
    return frame


def _load_cache_validated(
    pl: Any,
    cache_root: Path,
    cache_key: str,
    *,
    input_digest: str | None,
    from_date: date | None,
    to_date: date | None,
    symbols: tuple[str, ...] | None,
    require_requested_fields: bool,
) -> LoadedOhlcvParquetCache:
    cache_path, manifest_path = _cache_paths(cache_root, cache_key)
    if manifest_path.is_symlink() or not manifest_path.exists():
        if manifest_path.is_symlink():
            raise CacheIntegrityError("cache manifest is a symlink")
        raise CacheNotFoundError("cache manifest entry not found")
    if cache_path.is_symlink():
        raise CacheIntegrityError("cache Parquet path is a symlink")
    if not cache_path.exists():
        raise CacheIntegrityError("cache Parquet payload is missing")
    manifest = _parse_manifest_file(manifest_path)
    _validate_manifest_fields(
        manifest,
        cache_key=cache_key,
        input_digest=input_digest,
        from_date=from_date,
        to_date=to_date,
        symbols=symbols,
        require_requested_fields=require_requested_fields,
    )
    if not _is_regular_file(cache_path):
        raise CacheIntegrityError("cache Parquet payload is not a regular file")
    payload_digest = _sha256_file(cache_path)
    if payload_digest != manifest["parquet_sha256"]:
        raise CacheIntegrityError("cache Parquet payload digest mismatch")
    try:
        payload_size = cache_path.stat().st_size
    except OSError:
        raise CacheIntegrityError("could not stat cache Parquet payload") from None
    if payload_size != manifest["parquet_bytes"]:
        raise CacheIntegrityError("cache Parquet payload size mismatch")
    try:
        frame = pl.read_parquet(str(cache_path))
    except Exception:  # noqa: BLE001 - corrupt Parquet fails closed
        raise CacheIntegrityError("cache Parquet payload is unreadable") from None
    _validate_loaded_frame(pl, frame, manifest)
    return LoadedOhlcvParquetCache(
        frame=frame,
        cache_key=cache_key,
        cache_path=cache_path,
        manifest_path=manifest_path,
        manifest=manifest,
        input_digest=manifest["input_digest"],
    )


def _write_temp(parent: Path, suffix: str) -> Path:
    _ensure_private_dir(parent)
    descriptor, raw_name = tempfile.mkstemp(dir=parent, prefix=".ohlcv-", suffix=suffix)
    os.close(descriptor)
    path = Path(raw_name)
    os.chmod(path, 0o600)
    return path


def _fsync_file(path: Path) -> None:
    try:
        with path.open("rb") as handle:
            os.fsync(handle.fileno())
    except OSError:
        raise OhlcvCacheError("could not fsync cache artifact") from None


def build_ohlcv_parquet_cache(  # noqa: C901 - atomic cache publish boundary
    source: Path | str | pl.DataFrame,
    *,
    cache_root: Path | str,
    from_session: date | str | None = None,
    to_session: date | str | None = None,
    symbols: Sequence[str] | None = None,
    compression: str = "zstd",
) -> OhlcvParquetCache:
    """Build (or idempotently reuse) an immutable content-addressed OHLCV cache."""
    pl = _require_polars()
    if type(compression) is not str or not compression.strip():
        raise OhlcvKernelError("invalid compression")
    from_date = _coerce_date_optional(from_session, "from_session")
    to_date = _coerce_date_optional(to_session, "to_session")
    if from_date is not None and to_date is not None and from_date > to_date:
        raise OhlcvKernelError("from_session must be <= to_session")
    normalized_symbols = _coerce_symbols(symbols)
    root_path = Path(cache_root)

    if isinstance(source, (Path, str)):
        files, base = _discover_parquet_files(source)
        input_digest = _hash_parquet_files(files, base)
        try:
            raw_frame = (
                pl.scan_parquet([str(path) for path in files])
                .select(list(OHLCV_COLUMNS))
                .collect()
            )
        except Exception:  # noqa: BLE001 - source parquet schema/read fail closed
            raise OhlcvSchemaError("could not read OHLCV Parquet source") from None
        if ohlcv_source_input_digest(source) != input_digest:
            raise CacheIntegrityError("OHLCV source changed during cache build")
        canonical_raw = _canonical_ohlcv_frame(pl, raw_frame)
    else:
        canonical_raw = _canonical_ohlcv_frame(pl, source)
        input_digest = _frame_input_digest(pl, canonical_raw)

    frame = _normalize_and_validate_filtered_frame(
        pl,
        canonical_raw,
        from_date=from_date,
        to_date=to_date,
        symbols=normalized_symbols,
    )
    cache_key = ohlcv_cache_digest(
        input_digest=input_digest,
        from_session=from_date,
        to_session=to_date,
        symbols=normalized_symbols,
    )
    cache_path, manifest_path = _cache_paths(root_path, cache_key)
    if cache_path.exists() and manifest_path.exists():
        loaded = _load_cache_validated(
            pl,
            root_path,
            cache_key,
            input_digest=input_digest,
            from_date=from_date,
            to_date=to_date,
            symbols=normalized_symbols,
            require_requested_fields=True,
        )
        return OhlcvParquetCache(
            cache_key=cache_key,
            cache_path=loaded.cache_path,
            manifest_path=loaded.manifest_path,
            manifest=loaded.manifest,
            input_digest=input_digest,
            reused_existing=True,
        )

    temp_parquet: Path | None = None
    temp_manifest: Path | None = None
    try:
        temp_parquet = _write_temp(cache_path.parent, ".parquet.tmp")
        frame.write_parquet(str(temp_parquet), compression=compression.strip())
        _fsync_file(temp_parquet)
        parquet_bytes = temp_parquet.read_bytes()
        parquet_digest = hashlib.sha256(parquet_bytes).hexdigest()
        min_session = frame["session"].min()
        max_session = frame["session"].max()
        if not isinstance(min_session, date) or not isinstance(max_session, date):
            raise OhlcvSchemaError("OHLCV session range invalid")
        manifest: dict[str, Any] = {
            "schema": CACHE_SCHEMA,
            "schema_version": CACHE_SCHEMA_VERSION,
            "kernel_version": KERNEL_VERSION,
            "cache_key": cache_key,
            "input_digest": input_digest,
            "from_session": None if from_date is None else from_date.isoformat(),
            "to_session": None if to_date is None else to_date.isoformat(),
            "symbols": (
                None if normalized_symbols is None else list(normalized_symbols)
            ),
            "columns": list(OHLCV_COLUMNS),
            "dtypes": {
                "symbol": "String",
                "session": "Date",
                "open": "Float64",
                "high": "Float64",
                "low": "Float64",
                "close": "Float64",
                "volume": "Float64",
            },
            "row_count": frame.height,
            "symbol_count": int(frame["symbol"].n_unique()),
            "session_count": int(frame["session"].n_unique()),
            "min_session": min_session.isoformat(),
            "max_session": max_session.isoformat(),
            "parquet_sha256": parquet_digest,
            "parquet_bytes": len(parquet_bytes),
            "compression": compression.strip(),
        }
        manifest_payload = _manifest_bytes(manifest)
        temp_manifest = _write_temp(manifest_path.parent, ".json.tmp")
        temp_manifest.write_bytes(manifest_payload)
        os.chmod(temp_manifest, 0o600)
        _fsync_file(temp_manifest)

        lock_dir = cache_path.parent / ".locks"
        lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = lock_dir / f"{cache_key}.lock"
        with lock_path.open("a+b") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            if cache_path.exists() and manifest_path.exists():
                loaded = _load_cache_validated(
                    pl,
                    root_path,
                    cache_key,
                    input_digest=input_digest,
                    from_date=from_date,
                    to_date=to_date,
                    symbols=normalized_symbols,
                    require_requested_fields=True,
                )
                return OhlcvParquetCache(
                    cache_key=cache_key,
                    cache_path=loaded.cache_path,
                    manifest_path=loaded.manifest_path,
                    manifest=loaded.manifest,
                    input_digest=input_digest,
                    reused_existing=True,
                )
            if cache_path.exists() and not manifest_path.exists():
                # Recover cleanly from an interrupted prior publish before linking
                # the coordinated payload + manifest pair.
                if cache_path.is_symlink():
                    raise CacheIntegrityError("cache payload path is a symlink")
                cache_path.unlink()
            if manifest_path.exists() and not cache_path.exists():
                raise CacheIntegrityError("cache payload missing for existing manifest")
            os.link(temp_parquet, cache_path)
            try:
                os.link(temp_manifest, manifest_path)
            except BaseException:
                with contextlib.suppress(FileNotFoundError):
                    cache_path.unlink()
                raise
            return OhlcvParquetCache(
                cache_key=cache_key,
                cache_path=cache_path,
                manifest_path=manifest_path,
                manifest=manifest,
                input_digest=input_digest,
                reused_existing=False,
            )
    finally:
        for temporary in (temp_parquet, temp_manifest):
            if temporary is not None:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    pass


def load_ohlcv_parquet_cache(
    cache_root: Path | str,
    *,
    input_digest: str | None = None,
    from_session: date | str | None = None,
    to_session: date | str | None = None,
    symbols: Sequence[str] | None = None,
    cache_key: str | None = None,
) -> LoadedOhlcvParquetCache:
    """Load and verify a warm cache entry; stale/mismatched keys fail closed."""
    pl = _require_polars()
    from_date = _coerce_date_optional(from_session, "from_session")
    to_date = _coerce_date_optional(to_session, "to_session")
    if from_date is not None and to_date is not None and from_date > to_date:
        raise OhlcvKernelError("from_session must be <= to_session")
    normalized_symbols = _coerce_symbols(symbols)
    root_path = Path(cache_root)
    if cache_key is None:
        if input_digest is None:
            raise OhlcvKernelError("input_digest or cache_key is required")
        normalized_digest = _require_digest(input_digest)
        cache_key = ohlcv_cache_digest(
            input_digest=normalized_digest,
            from_session=from_date,
            to_session=to_date,
            symbols=normalized_symbols,
        )
    else:
        cache_key = _require_digest(cache_key, "cache_key")
        if input_digest is not None:
            expected = ohlcv_cache_digest(
                input_digest=_require_digest(input_digest),
                from_session=from_date,
                to_session=to_date,
                symbols=normalized_symbols,
            )
            if expected != cache_key:
                raise CacheKeyMismatchError(
                    "requested cache_key does not match input digest/date range"
                )
        elif (
            from_date is not None
            or to_date is not None
            or normalized_symbols is not None
        ):
            raise OhlcvKernelError(
                "input_digest is required with cache_key and range/symbol filters"
            )
    return _load_cache_validated(
        pl,
        root_path,
        cache_key,
        input_digest=None if input_digest is None else input_digest.lower(),
        from_date=from_date,
        to_date=to_date,
        symbols=normalized_symbols,
        require_requested_fields=input_digest is not None,
    )


def _normalise_base_rankings(  # noqa: C901 - accepted frame/mapping inputs
    pl: Any,
    base_rankings: Mapping[date | str, Sequence[str]] | pl.DataFrame,
) -> pl.DataFrame:
    if isinstance(base_rankings, pl.DataFrame):
        required = {"session", "symbol"}
        if not required.issubset(base_rankings.columns):
            raise OhlcvSchemaError(
                "base_rankings DataFrame must contain session and symbol"
            )
        if "rank_pos" in base_rankings.columns:
            rankings = base_rankings.select(
                [
                    pl.col("session").cast(pl.Date).alias("session"),
                    pl.col("rank_pos").cast(pl.Int32).alias("rank_pos"),
                    pl.col("symbol").cast(pl.String).alias("symbol"),
                ]
            )
        else:
            rankings = base_rankings.select(
                [
                    pl.col("session").cast(pl.Date).alias("session"),
                    pl.col("symbol").cast(pl.String).alias("symbol"),
                ]
            )
            rankings = rankings.with_columns(
                pl.int_range(pl.len()).over("session").cast(pl.Int32).alias("rank_pos")
            )
        if rankings["symbol"].null_count() > 0 or rankings["session"].null_count() > 0:
            raise OhlcvSchemaError("base_rankings keys contain nulls")
    elif isinstance(base_rankings, Mapping):
        rows: list[dict[str, Any]] = []
        for raw_session, raw_symbols in base_rankings.items():
            session = _coerce_date_optional(raw_session, "ranking session")
            if session is None:
                raise OhlcvSchemaError("ranking session is required")
            if isinstance(raw_symbols, str):
                raise OhlcvSchemaError("ranking symbols must be a sequence")
            for position, raw_symbol in enumerate(raw_symbols):
                if (
                    type(raw_symbol) is not str
                    or _SYMBOL.fullmatch(raw_symbol.strip()) is None
                ):
                    raise OhlcvSchemaError("invalid ranking symbol")
                rows.append(
                    {
                        "session": session,
                        "rank_pos": position,
                        "symbol": raw_symbol.strip(),
                    }
                )
        if not rows:
            raise OhlcvSchemaError("base_rankings must not be empty")
        rankings = pl.DataFrame(
            rows,
            schema={
                "session": pl.Date,
                "rank_pos": pl.Int32,
                "symbol": pl.String,
            },
        )
    else:
        raise OhlcvSchemaError("base_rankings must be a mapping or Polars DataFrame")
    if rankings.height == 0:
        raise OhlcvSchemaError("base_rankings must not be empty")
    if rankings.filter(pl.col("rank_pos") < 0).height > 0:
        raise OhlcvSchemaError("rank_pos must be non-negative")
    duplicate = rankings.select(
        pl.struct(["session", "symbol"]).is_duplicated().any()
    ).item()
    if bool(duplicate):
        raise OhlcvSchemaError("duplicate (session, symbol) base ranking rows")
    duplicate_rank = rankings.select(
        pl.struct(["session", "rank_pos"]).is_duplicated().any()
    ).item()
    if bool(duplicate_rank):
        raise OhlcvSchemaError("duplicate (session, rank_pos) base ranking rows")
    sorted_rankings = rankings.sort(["session", "rank_pos"])
    checked = sorted_rankings.with_columns(
        pl.int_range(pl.len()).over("session").cast(pl.Int32).alias("expected_rank")
    )
    if checked.filter(pl.col("rank_pos") != pl.col("expected_rank")).height > 0:
        raise OhlcvSchemaError("base ranking rank_pos must be contiguous from zero")
    return sorted_rankings.select(["session", "rank_pos", "symbol"])


def _normalise_uncertain(  # noqa: C901 - accepted frame/mapping inputs
    pl: Any,
    uncertain: Mapping[date | str, Sequence[str]] | pl.DataFrame | None,
) -> pl.DataFrame:
    if uncertain is None:
        return pl.DataFrame(schema={"session": pl.Date, "symbol": pl.String})
    if isinstance(uncertain, pl.DataFrame):
        if {"session", "symbol"} - set(uncertain.columns):
            raise OhlcvSchemaError(
                "uncertain DataFrame must contain session and symbol"
            )
        result = uncertain.select(
            [
                pl.col("session").cast(pl.Date).alias("session"),
                pl.col("symbol").cast(pl.String).alias("symbol"),
            ]
        )
    elif isinstance(uncertain, Mapping):
        rows: list[dict[str, Any]] = []
        for raw_session, raw_symbols in uncertain.items():
            session = _coerce_date_optional(raw_session, "uncertain session")
            if session is None:
                raise OhlcvSchemaError("uncertain session is required")
            if isinstance(raw_symbols, str):
                raise OhlcvSchemaError("uncertain symbols must be a sequence")
            for raw_symbol in raw_symbols:
                if type(raw_symbol) is not str or not raw_symbol.strip():
                    raise OhlcvSchemaError("invalid uncertain symbol")
                rows.append({"session": session, "symbol": raw_symbol.strip()})
        if not rows:
            return pl.DataFrame(schema={"session": pl.Date, "symbol": pl.String})
        result = pl.DataFrame(rows, schema={"session": pl.Date, "symbol": pl.String})
    else:
        raise OhlcvSchemaError("uncertain must be a mapping, DataFrame or None")
    if (
        result.filter(pl.col("session").is_null() | pl.col("symbol").is_null()).height
        > 0
    ):
        raise OhlcvSchemaError("uncertain keys contain nulls")
    return result.unique().sort(["session", "symbol"])


def _session_index_frame(
    pl: Any,
    rankings: pl.DataFrame,
    session_calendar: Sequence[date | str] | None,
) -> pl.DataFrame:
    if session_calendar is None:
        raise MissingSessionCalendarError(
            "authoritative session_calendar with prehistory is required; "
            "calendar is never derived from ranking dates"
        )
    if isinstance(session_calendar, str):
        raise OhlcvCalendarError("session_calendar must be a sequence of dates")
    parsed: list[date] = []
    for raw in session_calendar:
        coerced = _coerce_date_optional(raw, "session_calendar")
        if coerced is None:
            raise OhlcvCalendarError("session_calendar contains null")
        parsed.append(coerced)
    if not parsed:
        raise OhlcvCalendarError("session_calendar must not be empty")
    unique_dates = sorted(set(parsed))
    if len(unique_dates) != len(parsed):
        raise OhlcvCalendarError("session_calendar contains duplicates")
    sessions = pl.DataFrame({"session": unique_dates}, schema={"session": pl.Date})
    calendar_set = set(unique_dates)
    missing_ranking = sorted(set(rankings["session"].to_list()) - calendar_set)
    if missing_ranking:
        preview = ", ".join(day.isoformat() for day in missing_ranking[:5])
        raise IncompleteSessionCalendarError(
            "ranking session missing from authoritative session_calendar: " + preview
        )
    return (
        sessions.sort("session")
        .with_row_index("day_idx")
        .with_columns(pl.col("day_idx").cast(pl.Int32))
        .select(["day_idx", "session"])
    )


def _clenow_expressions(pl: Any) -> list[Any]:
    seq_f = pl.col("seq_idx").cast(pl.Float64)
    log_close = (
        pl.when((pl.col("bar_valid") == 1) & (pl.col("close") > 0.0))
        .then(pl.col("close").log())
        .otherwise(None)
    )
    return [
        log_close.alias("log_close"),
        log_close.is_not_null().cast(pl.Int32).alias("log_valid"),
        (seq_f * log_close).alias("seq_log"),
        (log_close * log_close).alias("log_sq"),
        (seq_f * seq_f).alias("seq_sq"),
        seq_f.alias("seq_f"),
    ]


def _add_clenow_columns(pl: Any, bars: pl.DataFrame) -> pl.DataFrame:
    bars = bars.with_columns(_clenow_expressions(pl))
    bars = bars.with_columns(
        [
            pl.col("log_valid")
            .cast(pl.Int32)
            .rolling_sum(90, min_samples=90)
            .over("symbol")
            .alias("log_count_90"),
            pl.col("log_close")
            .rolling_sum(90, min_samples=90)
            .over("symbol")
            .alias("sum_log_90"),
            pl.col("log_sq")
            .rolling_sum(90, min_samples=90)
            .over("symbol")
            .alias("sum_log_sq_90"),
            pl.col("seq_log")
            .rolling_sum(90, min_samples=90)
            .over("symbol")
            .alias("sum_seq_log_90"),
            pl.col("seq_f")
            .rolling_sum(90, min_samples=90)
            .over("symbol")
            .alias("sum_seq_90"),
            pl.col("seq_sq")
            .rolling_sum(90, min_samples=90)
            .over("symbol")
            .alias("sum_seq_sq_90"),
            pl.col("close")
            .rolling_min(90, min_samples=90)
            .over("symbol")
            .alias("close_min_90"),
            pl.col("close")
            .rolling_max(90, min_samples=90)
            .over("symbol")
            .alias("close_max_90"),
        ]
    )
    n = pl.lit(90.0)
    bars = bars.with_columns(
        [
            (
                pl.col("sum_seq_sq_90")
                - (pl.col("sum_seq_90") * pl.col("sum_seq_90")) / n
            ).alias("clenow_sxx"),
            (
                pl.col("sum_log_sq_90")
                - (pl.col("sum_log_90") * pl.col("sum_log_90")) / n
            ).alias("clenow_syy"),
            (
                pl.col("sum_seq_log_90")
                - (pl.col("sum_seq_90") * pl.col("sum_log_90")) / n
            ).alias("clenow_sxy"),
        ]
    )
    bars = bars.with_columns(
        pl.when(
            (pl.col("log_count_90") == 90)
            & (pl.col("close_max_90") > pl.col("close_min_90"))
            & (pl.col("clenow_sxx") > 0.0)
            & (pl.col("clenow_syy") > 0.0)
            & pl.col("clenow_sxy").is_finite()
        )
        .then(
            (
                (pl.col("clenow_sxy") / pl.col("clenow_sxx"))
                .mul(252.0)
                .clip(-5.0, 5.0)
                .exp()
                - 1.0
            )
            * (
                (pl.col("clenow_sxy") * pl.col("clenow_sxy"))
                / (pl.col("clenow_sxx") * pl.col("clenow_syy"))
            )
        )
        .otherwise(None)
        .cast(pl.Float64)
        .alias("clenow90")
    )
    return bars


def compute_base_ranking_frame(
    bars: pl.DataFrame,
    base_rankings: Mapping[date | str, Sequence[str]] | pl.DataFrame,
    *,
    uncertain: Mapping[date | str, Sequence[str]] | pl.DataFrame | None = None,
    session_calendar: Sequence[date | str] | None = None,
) -> pl.DataFrame:
    """Compute causal NOVOL/Clenow base features over a canonical OHLCV frame."""
    pl = _require_polars()
    canonical_bars = _canonical_ohlcv_frame(pl, bars)
    canonical_bars = _normalize_and_validate_filtered_frame(
        pl,
        canonical_bars,
        from_date=None,
        to_date=None,
        symbols=None,
    )
    rankings = _normalise_base_rankings(pl, base_rankings)
    uncertain_frame = _normalise_uncertain(pl, uncertain)
    sessions = _session_index_frame(pl, rankings, session_calendar)
    calendar_sessions = set(sessions["session"].to_list())
    missing_bar_sessions = sorted(
        set(canonical_bars["session"].to_list()) - calendar_sessions
    )
    if missing_bar_sessions:
        preview = ", ".join(day.isoformat() for day in missing_bar_sessions[:5])
        raise IncompleteSessionCalendarError(
            "OHLCV session missing from authoritative session_calendar: " + preview
        )
    n_days = sessions.height
    bars_with_day = (
        canonical_bars.join(sessions, on="session", how="left")
        .with_columns(pl.col("day_idx").fill_null(pl.lit(-1, dtype=pl.Int32)))
        .sort(["symbol", "session"])
    )
    bars_with_day = bars_with_day.with_columns(
        pl.int_range(pl.len()).over("symbol").cast(pl.Int32).alias("seq_idx")
    )
    bars_with_day = bars_with_day.with_columns(
        [
            pl.col("open").cast(pl.Float64),
            pl.col("high").cast(pl.Float64),
            pl.col("low").cast(pl.Float64),
            pl.col("close").cast(pl.Float64),
            pl.col("volume").cast(pl.Float64),
        ]
    )
    valid_bar_expr = (
        pl.col("open").is_finite()
        & pl.col("high").is_finite()
        & pl.col("low").is_finite()
        & pl.col("close").is_finite()
        & pl.col("volume").is_finite()
        & (pl.col("close") > 0.0)
        & (pl.col("high") >= pl.col("low"))
        & (pl.col("volume") >= 0.0)
    ).fill_null(False)
    bars_with_day = bars_with_day.with_columns(
        [
            valid_bar_expr.cast(pl.Int8).alias("bar_valid"),
            (pl.col("high") - pl.col("low")).alias("bar_range"),
            pl.col("high").shift(1).over("symbol").alias("high_lag1"),
            pl.col("low").shift(1).over("symbol").alias("low_lag1"),
            pl.col("day_idx").shift(39).over("symbol").alias("day_idx_lag39"),
            pl.col("close").shift(20).over("symbol").alias("close_lag20"),
        ]
    )
    bars_with_day = bars_with_day.with_columns(
        (pl.col("high_lag1") - pl.col("low_lag1")).alias("range_lag1")
    )
    clv_expr = (
        pl.when(
            (pl.col("bar_valid") == 1)
            & pl.col("high").is_finite()
            & pl.col("low").is_finite()
            & pl.col("close").is_finite()
            & (pl.col("high") > pl.col("low"))
        )
        .then((pl.col("close") - pl.col("low")) / (pl.col("high") - pl.col("low")))
        .otherwise(None)
    )
    bars_with_day = bars_with_day.with_columns(
        [
            clv_expr.alias("clv_component"),
            pl.when(clv_expr.is_not_null()).then(1).otherwise(0).alias("clv_valid"),
        ]
    )
    bars_with_day = bars_with_day.with_columns(
        [
            pl.col("bar_valid")
            .cast(pl.Int32)
            .rolling_sum(100, min_samples=100)
            .over("symbol")
            .alias("valid_bar_count_100"),
            pl.col("close")
            .rolling_mean(100, min_samples=100)
            .over("symbol")
            .alias("sma100"),
            (pl.col("close") / pl.col("close_lag20") - 1.0).alias("ret20"),
            pl.col("range_lag1")
            .rolling_median(20, min_samples=20)
            .over("symbol")
            .alias("med_range20"),
            pl.col("range_lag1")
            .rolling_mean(20, min_samples=20)
            .over("symbol")
            .alias("mean_range20"),
            pl.col("high_lag1")
            .rolling_max(20, min_samples=20)
            .over("symbol")
            .alias("prior_high20"),
            pl.col("clv_component")
            .fill_null(0.0)
            .rolling_sum(5, min_samples=1)
            .over("symbol")
            .alias("clv_sum5"),
            pl.col("clv_valid")
            .cast(pl.Int32)
            .rolling_sum(5, min_samples=1)
            .over("symbol")
            .alias("clv_count5"),
        ]
    )
    bars_with_day = bars_with_day.with_columns(
        [
            pl.when(pl.col("clv_count5") > 0)
            .then(pl.col("clv_sum5") / pl.col("clv_count5"))
            .otherwise(None)
            .alias("clv5"),
            pl.when((pl.col("close") > pl.col("sma100")) & (pl.col("ret20") > 0.0))
            .then(1.0)
            .when(pl.col("close") > pl.col("sma100"))
            .then(0.5)
            .otherwise(0.0)
            .alias("weekly"),
        ]
    )
    bars_with_day = bars_with_day.with_columns(
        [
            pl.col("clv5").alias("candle"),
            pl.when(pl.col("med_range20").is_not_null() & (pl.col("med_range20") > 0.0))
            .then((pl.col("close") - pl.col("prior_high20")) / pl.col("med_range20"))
            .otherwise(None)
            .alias("ext_range"),
            pl.when(pl.col("med_range20").is_not_null() & (pl.col("med_range20") > 0.0))
            .then(pl.col("mean_range20") / pl.col("close"))
            .otherwise(None)
            .alias("avg_range_pct"),
        ]
    )
    bars_with_day = bars_with_day.with_columns(
        pl.when(pl.col("ext_range").is_not_null())
        .then(
            pl.min_horizontal(
                pl.lit(1.0),
                pl.max_horizontal(
                    pl.lit(0.0),
                    1.0 - pl.max_horizontal(pl.lit(0.0), pl.col("ext_range")) / 2.0,
                ),
            )
        )
        .otherwise(None)
        .alias("extension")
    )
    bars_with_day = bars_with_day.with_columns(
        (-pl.col("avg_range_pct")).alias("risk_neg_vol")
    )
    bars_with_day = _add_clenow_columns(pl, bars_with_day)

    join_cols = bars_with_day.select(
        [
            "day_idx",
            "symbol",
            "seq_idx",
            "day_idx_lag39",
            "valid_bar_count_100",
            "clv_count5",
            *FEATURE_COLUMNS,
        ]
    )
    ranked = rankings.join(sessions, on="session", how="left").select(
        ["day_idx", "session", "rank_pos", "symbol"]
    )
    if ranked["day_idx"].null_count() > 0:
        raise OhlcvSchemaError("ranking session missing from session index")
    joined = ranked.join(join_cols, on=["day_idx", "symbol"], how="left")

    if uncertain_frame.height > 0:
        uncertain_with_day = uncertain_frame.join(sessions, on="session", how="left")
        if uncertain_with_day["day_idx"].null_count() > 0:
            raise OhlcvSchemaError("uncertain session missing from session index")
        expanded = (
            uncertain_with_day.select(["symbol", "day_idx"])
            .unique()
            .with_columns(
                pl.int_ranges(
                    pl.col("day_idx"),
                    pl.min_horizontal(
                        pl.col("day_idx") + 40,
                        pl.lit(n_days, dtype=pl.Int32),
                    ),
                ).alias("window_day")
            )
            .explode("window_day")
            .select(
                [
                    "symbol",
                    pl.col("window_day").cast(pl.Int32).alias("day_idx"),
                    pl.lit(True).alias("uncertain_span"),
                ]
            )
            .unique()
        )
        joined = joined.join(expanded, on=["symbol", "day_idx"], how="left")
        joined = joined.with_columns(pl.col("uncertain_span").fill_null(False))
    else:
        joined = joined.with_columns(pl.lit(False).alias("uncertain_span"))

    valid_expr = (
        (pl.col("day_idx") >= SCORING_START_DAY_INDEX)
        & (pl.col("seq_idx") >= SCORING_START_DAY_INDEX)
        & (pl.col("valid_bar_count_100") == 100)
        & (pl.col("day_idx_lag39") == (pl.col("day_idx").cast(pl.Int32) - 39))
        & (pl.col("clv_count5") >= 1)
        & (pl.col("med_range20") > 0.0)
        & pl.col("clenow90").is_not_null()
        & pl.col("clenow90").is_finite()
        & (~pl.col("uncertain_span"))
    ).fill_null(False)
    joined = joined.with_columns(valid_expr.alias("valid"))
    feature_selects: list[Any] = [
        pl.col("day_idx").cast(pl.Int32),
        pl.col("session").cast(pl.Date),
        pl.col("rank_pos").cast(pl.Int32),
        pl.col("symbol").cast(pl.String),
        pl.col("valid").cast(pl.Boolean),
    ]
    feature_selects.extend(
        pl.when(pl.col("valid"))
        .then(pl.col(column).cast(pl.Float64))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .alias(column)
        for column in FEATURE_COLUMNS
    )
    return joined.select(feature_selects).sort(["day_idx", "rank_pos"])


def _validate_base_ranking_frame(
    pl: Any,
    base_frame: object,
    *,
    require_features: bool,
) -> pl.DataFrame:
    if not isinstance(base_frame, pl.DataFrame):
        raise OhlcvSchemaError("base_ranking_frame must be a Polars DataFrame")
    required = {"day_idx", "session", "rank_pos", "symbol", "valid"}
    if require_features:
        required.update(FEATURE_COLUMNS)
    missing = sorted(required - set(base_frame.columns))
    if missing:
        raise OhlcvSchemaError(
            f"base_ranking_frame missing columns: {', '.join(missing)}"
        )
    if base_frame.height == 0:
        raise OhlcvSchemaError("base_ranking_frame must not be empty")
    if (
        base_frame["day_idx"].null_count() > 0
        or base_frame["rank_pos"].null_count() > 0
    ):
        raise OhlcvSchemaError("base_ranking_frame keys contain nulls")
    duplicate = base_frame.select(
        pl.struct(["day_idx", "symbol"]).is_duplicated().any()
    ).item()
    if bool(duplicate):
        raise OhlcvSchemaError("base_ranking_frame has duplicate day/symbol rows")
    return base_frame.sort(["day_idx", "rank_pos"])


def _validate_top_n(top_n: int) -> int:
    if type(top_n) is not int or top_n < 1:
        raise OhlcvKernelError("top_n must be a positive integer")
    return top_n


def _profile_top20(
    pl: Any,
    work: pl.DataFrame,
    *,
    weights: tuple[float, float, float],
) -> pl.DataFrame:
    w_base, w_novol, w_clenow = weights
    top20 = work.filter(pl.col("rank_pos") < 20).sort(["day_idx", "rank_pos"])
    valid_rows = top20.filter(pl.col("valid").fill_null(False))
    valid_rows = valid_rows.with_columns(
        pl.col("risk_neg_vol").rank("average").over("day_idx").alias("risk_rank"),
        pl.len().over("day_idx").alias("risk_n"),
    ).with_columns(
        pl.when(pl.col("risk_n") == 1)
        .then(0.5)
        .otherwise((pl.col("risk_rank") - 1.0) / (pl.col("risk_n") - 1.0))
        .alias("risk_pct")
    )
    top_with_risk = top20.join(
        valid_rows.select(["day_idx", "symbol", "risk_pct"]),
        on=["day_idx", "symbol"],
        how="left",
    )
    top_with_risk = top_with_risk.with_columns(
        pl.when(pl.col("risk_pct").is_not_null())
        .then(
            (
                pl.col("weekly")
                + pl.col("candle")
                + pl.col("extension")
                + pl.col("risk_pct")
            )
            / 4.0
        )
        .otherwise(None)
        .alias("q_raw")
    )
    q_source = (
        top_with_risk.filter(pl.col("q_raw").is_not_null())
        .with_columns(
            pl.col("q_raw").rank("average").over("day_idx").alias("q_rank"),
            pl.len().over("day_idx").alias("q_n"),
        )
        .with_columns(
            pl.when(pl.col("q_n") == 1)
            .then(0.5)
            .otherwise((pl.col("q_rank") - 1.0) / (pl.col("q_n") - 1.0))
            .alias("q_pct")
        )
        .select(["day_idx", "symbol", "q_pct"])
    )
    top_metrics = top_with_risk.join(q_source, on=["day_idx", "symbol"], how="left")
    if w_clenow > 0.0:
        clenow_source = (
            top_metrics.filter(
                pl.col("valid").fill_null(False) & pl.col("clenow90").is_not_null()
            )
            .with_columns(
                pl.col("clenow90").rank("average").over("day_idx").alias("clenow_rank"),
                pl.len().over("day_idx").alias("clenow_n"),
            )
            .with_columns(
                pl.when(pl.col("clenow_n") == 1)
                .then(0.5)
                .otherwise((pl.col("clenow_rank") - 1.0) / (pl.col("clenow_n") - 1.0))
                .alias("clenow_pct")
            )
            .select(["day_idx", "symbol", "clenow_pct"])
        )
        top_metrics = top_metrics.join(
            clenow_source, on=["day_idx", "symbol"], how="left"
        )
    else:
        top_metrics = top_metrics.with_columns(
            pl.lit(None, dtype=pl.Float64).alias("clenow_pct")
        )
    top_metrics = top_metrics.with_columns(pl.len().over("day_idx").alias("m"))
    top_metrics = top_metrics.with_columns(
        pl.when(pl.col("m") > 1)
        .then(
            1.0
            - pl.col("rank_pos").cast(pl.Float64) / (pl.col("m").cast(pl.Float64) - 1.0)
        )
        .otherwise(0.5)
        .alias("base_pct")
    )
    top_metrics = top_metrics.with_columns(
        pl.col("q_pct").fill_null(0.5).alias("q_filled"),
        pl.col("clenow_pct").fill_null(0.5).alias("clenow_filled"),
    )
    top_metrics = top_metrics.with_columns(
        pl.when(pl.col("m") > 1)
        .then(
            w_base * pl.col("base_pct")
            + w_novol * pl.col("q_filled")
            + w_clenow * pl.col("clenow_filled")
        )
        .otherwise(0.5)
        .cast(pl.Float64)
        .alias("score"),
        pl.col("rank_pos").cast(pl.Int32).alias("base_rank_pos"),
    )
    ordered_top = (
        top_metrics.sort(
            ["day_idx", "score", "base_rank_pos"],
            descending=[False, True, False],
        )
        .with_columns(
            pl.int_range(pl.len()).over("day_idx").cast(pl.Int32).alias("rank_pos")
        )
        .select(
            [
                "day_idx",
                "session",
                "rank_pos",
                "base_rank_pos",
                "symbol",
                "score",
            ]
        )
    )
    rest = work.filter(pl.col("rank_pos") >= 20).select(
        [
            "day_idx",
            "session",
            pl.col("rank_pos").cast(pl.Int32).alias("rank_pos"),
            pl.col("rank_pos").cast(pl.Int32).alias("base_rank_pos"),
            "symbol",
            pl.lit(None, dtype=pl.Float64).alias("score"),
        ]
    )
    if rest.height > 0:
        return pl.concat([ordered_top, rest], how="vertical").sort(
            ["day_idx", "rank_pos"]
        )
    return ordered_top.sort(["day_idx", "rank_pos"])


def top_n_rankings(
    base_ranking_frame: pl.DataFrame,
    *,
    profile: str = "GATE_RANK_NOVOL_PLUS_RETAIN",
    top_n: int = 20,
) -> pl.DataFrame:
    """Produce top-N per-session rankings for a supported frozen profile."""
    if profile not in SUPPORTED_PROFILES:
        raise OhlcvKernelError("unsupported ranking profile")
    limit = _validate_top_n(top_n)
    pl = _require_polars()
    require_features = profile != "BASELINE_R4"
    work = _validate_base_ranking_frame(
        pl, base_ranking_frame, require_features=require_features
    )
    work = work.with_columns(
        pl.col("valid").fill_null(False).cast(pl.Boolean),
        pl.col("day_idx").cast(pl.Int32),
        pl.col("rank_pos").cast(pl.Int32),
        pl.col("symbol").cast(pl.String),
    )
    if profile == "BASELINE_R4":
        count_per_day = pl.len().over("day_idx")
        full = work.with_columns(
            count_per_day.alias("m"),
            pl.col("rank_pos").cast(pl.Int32).alias("base_rank_pos"),
        )
        full = full.with_columns(
            pl.when(pl.col("m") > 1)
            .then(
                1.0
                - pl.col("base_rank_pos").cast(pl.Float64)
                / (pl.col("m").cast(pl.Float64) - 1.0)
            )
            .otherwise(0.5)
            .cast(pl.Float64)
            .alias("score")
        ).select(
            [
                "day_idx",
                "session",
                "rank_pos",
                "base_rank_pos",
                "symbol",
                "score",
            ]
        )
    else:
        full = _profile_top20(
            pl,
            work,
            weights=_PROFILE_WEIGHTS[profile],
        )
    return (
        full.filter(pl.col("rank_pos") < limit)
        .sort(["day_idx", "rank_pos"])
        .select(
            [
                "day_idx",
                "session",
                "rank_pos",
                "base_rank_pos",
                "symbol",
                "score",
            ]
        )
    )


__all__ = [
    "CACHE_SCHEMA",
    "CACHE_SCHEMA_VERSION",
    "CacheIntegrityError",
    "CacheKeyMismatchError",
    "CacheNotFoundError",
    "FEATURE_COLUMNS",
    "IncompleteSessionCalendarError",
    "KERNEL_VERSION",
    "LEGACY_RANKING_CONTRACT_VERSION",
    "LEGACY_V1_SCORING_START_DAY_INDEX",
    "LoadedOhlcvParquetCache",
    "MissingSessionCalendarError",
    "OHLCV_COLUMNS",
    "OhlcvCacheError",
    "OhlcvCalendarError",
    "OhlcvKernelError",
    "OhlcvParquetCache",
    "OhlcvSchemaError",
    "PolarsUnavailableError",
    "RANKING_CONTRACT_VERSION",
    "SCORING_START_DAY_INDEX",
    "SCORING_START_OBSERVATIONS",
    "SUPPORTED_PROFILES",
    "build_ohlcv_parquet_cache",
    "compute_base_ranking_frame",
    "load_ohlcv_parquet_cache",
    "ohlcv_cache_digest",
    "ohlcv_source_input_digest",
    "polars_available",
    "polars_engine_metadata",
    "top_n_rankings",
]
