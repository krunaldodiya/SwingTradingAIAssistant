"""Shared fail-closed read-only JSON snapshot IO and strict validation helpers."""

from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from django.conf import settings

from .market_data_source import sanitize_public_json
from .session_source import _SYMBOL

_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")
_CODE_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_MAX_JSON_DEPTH = 12


class SnapshotLoadError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _reject_constant(value: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {value}")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number")
    return parsed


def _bounded_int(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > 24:
        raise ValueError("JSON integer exceeds bound")
    return int(value)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _open_root(directory: Path, missing_code: str, unavailable_code: str) -> int:
    if not directory.is_absolute():
        raise SnapshotLoadError(missing_code)
    try:
        metadata = directory.lstat()
    except FileNotFoundError as exc:
        raise SnapshotLoadError(missing_code) from exc
    except OSError as exc:
        raise SnapshotLoadError(unavailable_code) from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise SnapshotLoadError(missing_code)
    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        return os.open(directory, flags)
    except FileNotFoundError as exc:
        raise SnapshotLoadError(missing_code) from exc
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise SnapshotLoadError(missing_code) from exc
        raise SnapshotLoadError(unavailable_code) from exc


def load_fixed_json_snapshot(  # noqa: C901
    *,
    directory_setting: str,
    filename: str,
    max_bytes_setting: str,
    default_max_bytes: int,
    missing_code: str,
    malformed_code: str,
    unavailable_code: str,
) -> Any:
    configured = getattr(settings, directory_setting, None)
    if not isinstance(configured, (str, Path)):
        raise SnapshotLoadError(missing_code)
    directory = Path(configured)
    max_bytes = int(getattr(settings, max_bytes_setting, default_max_bytes))
    dir_fd = _open_root(directory, missing_code, unavailable_code)
    try:
        try:
            dir_metadata = os.fstat(dir_fd)
        except OSError as exc:
            raise SnapshotLoadError(unavailable_code) from exc
        if not stat.S_ISDIR(dir_metadata.st_mode):
            raise SnapshotLoadError(missing_code)
        file_flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        try:
            descriptor = os.open(filename, file_flags, dir_fd=dir_fd)
        except FileNotFoundError as exc:
            raise SnapshotLoadError(missing_code) from exc
        except OSError as exc:
            if exc.errno in {errno.ELOOP, errno.EISDIR}:
                raise SnapshotLoadError(malformed_code) from exc
            raise SnapshotLoadError(unavailable_code) from exc
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > max_bytes:
                raise SnapshotLoadError(malformed_code)
            with os.fdopen(descriptor, "rb") as handle:
                descriptor = -1
                raw_bytes = handle.read(max_bytes + 1)
        except SnapshotLoadError:
            raise
        except OSError as exc:
            raise SnapshotLoadError(unavailable_code) from exc
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        if len(raw_bytes) > max_bytes:
            raise SnapshotLoadError(malformed_code)
    finally:
        os.close(dir_fd)
    try:
        decoded = raw_bytes.decode("utf-8")
        raw = json.loads(
            decoded,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
            parse_int=_bounded_int,
        )
        return sanitize_public_json(raw)
    except (
        UnicodeDecodeError,
        ValueError,
        RecursionError,
        json.JSONDecodeError,
    ) as exc:
        raise SnapshotLoadError(malformed_code) from exc


def require_mapping(value: object, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value.keys()) != set(keys):
        raise ValueError("unexpected object shape")
    return value


def require_list(value: object, *, maximum: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError("unexpected list shape")
    return value


def require_string(value: object, *, minimum: int = 1, maximum: int = 500) -> str:
    if type(value) is not str or not minimum <= len(value) <= maximum:
        raise ValueError("invalid string")
    return value


def optional_string(
    value: object, *, minimum: int = 1, maximum: int = 500
) -> str | None:
    if value is None:
        return None
    return require_string(value, minimum=minimum, maximum=maximum)


def require_int(value: object, *, minimum: int = 0, maximum: int | None = None) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError("invalid integer")
    if maximum is not None and value > maximum:
        raise ValueError("integer exceeds bound")
    return value


def optional_int(
    value: object, *, minimum: int = 0, maximum: int | None = None
) -> int | None:
    if value is None:
        return None
    return require_int(value, minimum=minimum, maximum=maximum)


def require_bool(value: object) -> bool:
    if type(value) is not bool:
        raise ValueError("invalid boolean")
    return value


def require_number(
    value: object, *, minimum: float | None = None, maximum: float | None = None
) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("invalid number")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError("invalid number")
    if minimum is not None and numeric < minimum:
        raise ValueError("number below bound")
    if maximum is not None and numeric > maximum:
        raise ValueError("number above bound")
    return value


def optional_number(
    value: object, *, minimum: float | None = None, maximum: float | None = None
) -> int | float | None:
    if value is None:
        return None
    return require_number(value, minimum=minimum, maximum=maximum)


def require_symbol(value: object) -> str:
    if type(value) is not str or _SYMBOL.fullmatch(value) is None:
        raise ValueError("invalid symbol")
    return value


def require_iso_date(value: object) -> str:
    if type(value) is not str or _ISO_DATE_RE.fullmatch(value) is None:
        raise ValueError("invalid ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError("invalid ISO date")
    return value


def require_iso_instant(value: object) -> str:
    if type(value) is not str or not 1 <= len(value) <= 40:
        raise ValueError("invalid instant")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid instant") from exc
    if parsed.tzinfo is None:
        raise ValueError("invalid instant")
    parsed.astimezone(UTC)
    return value


def require_code(value: object) -> str:
    if type(value) is not str or _CODE_RE.fullmatch(value) is None:
        raise ValueError("invalid code")
    return value


def optional_digest(value: object) -> str | None:
    if value is None:
        return None
    if type(value) is not str or _HEX64_RE.fullmatch(value) is None:
        raise ValueError("invalid digest")
    return value
