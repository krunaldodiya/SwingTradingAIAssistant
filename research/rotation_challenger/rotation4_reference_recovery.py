"""Read-only recovery of retained reference closes and causal volatility decisions."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import stat
from collections.abc import Sequence
from datetime import date
from math import isfinite
from pathlib import Path
from typing import Any

import delivery_selective_preview as preview
import delivery_selective_reference as reference

SCHEMA = "rotation4-reference-recovery@v1"
WINDOW_CLOSES = 253
WINDOW_RETURNS = 252
EXTRA_TO_MODELED_COST_BPS = {0: 25, 25: 50}
CAPTURE_MANIFEST = Path(__file__).with_name("delivery_selective_cases_v1.json")
CAPTURE_MANIFEST_SHA256 = (
    "78de898ef8ca8c7fdde08589b8764001d9e651bf908c3eaa06f152324867e2d0"
)
NOTICE_TRIAL_MANIFEST = Path(__file__).with_name("delivery_notice_trial_v1.json")
NOTICE_TRIAL_SHA256 = "24febea89b582f9cff1a375268e3d4de72b7c9552556320814452e7d3750a824"
CAPTURE_DIRECTORY = Path("reports") / "selective-notice-cases-v1"
MAX_CAPTURE_BYTES = 64 * 1024 * 1024
ERROR_CODES = {
    "REFERENCE_RECOVERY_ROOT_INVALID",
    "REFERENCE_RECOVERY_MANIFEST_INVALID",
    "REFERENCE_RECOVERY_CAPTURE_MISSING",
    "REFERENCE_RECOVERY_CAPTURE_UNSAFE",
    "REFERENCE_RECOVERY_CAPTURE_TOO_LARGE",
    "REFERENCE_RECOVERY_CAPTURE_DIGEST_MISMATCH",
    "REFERENCE_RECOVERY_CAPTURE_INVALID",
    "REFERENCE_RECOVERY_WINDOW_INVALID",
    "REFERENCE_RECOVERY_DECISION_MISMATCH",
    "REFERENCE_RECOVERY_FAILED",
}


class ReferenceRecoveryError(ValueError):
    """Typed recovery failure carrying one exact error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _is_hex_digest(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _is_strict_int(value: object) -> bool:
    return type(value) is int


def _finite_number(value: object) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        converted = float(value)
    except (OverflowError, ValueError):
        return None
    if not isfinite(converted):
        return None
    return converted


def _strict_json(raw: bytes, code: str) -> object:
    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def constant(_value: str) -> object:
        raise ValueError("non-finite constant")

    try:
        text = raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=pairs,
            parse_constant=constant,
        )
    except (UnicodeDecodeError, ValueError, TypeError, RecursionError):
        raise ReferenceRecoveryError(code) from None


def _load_manifest(path: Path, expected_sha256: str) -> object:
    code = "REFERENCE_RECOVERY_MANIFEST_INVALID"
    try:
        raw = path.read_bytes()
    except OSError:
        raise ReferenceRecoveryError(code) from None
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ReferenceRecoveryError(code)
    return _strict_json(raw, code)


def _validate_capture_manifest() -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    code = "REFERENCE_RECOVERY_MANIFEST_INVALID"
    doc = _load_manifest(CAPTURE_MANIFEST, CAPTURE_MANIFEST_SHA256)
    if not isinstance(doc, dict):
        raise ReferenceRecoveryError(code)
    if (
        set(doc) != {"handoff", "results", "runner", "source"}
        or doc["source"] != NOTICE_TRIAL_SHA256
        or not _is_hex_digest(doc["handoff"])
        or not _is_hex_digest(doc["runner"])
        or not isinstance(doc["results"], list)
        or len(doc["results"]) != 2
    ):
        raise ReferenceRecoveryError(code)
    results: dict[int, dict[str, Any]] = {}
    for row in doc["results"]:
        if not isinstance(row, dict) or set(row) != {
            "cases",
            "extra",
            "marked",
            "private",
        }:
            raise ReferenceRecoveryError(code)
        extra = row["extra"]
        cases = row["cases"]
        marked = row["marked"]
        if (
            not _is_strict_int(extra)
            or not _is_strict_int(cases)
            or cases < 0
            or not _is_strict_int(marked)
            or marked < 0
            or not _is_hex_digest(row["private"])
            or extra in results
        ):
            raise ReferenceRecoveryError(code)
        results[extra] = row
    if set(results) != {0, 25}:
        raise ReferenceRecoveryError(code)
    return doc, results


def _validate_trial_manifest() -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    code = "REFERENCE_RECOVERY_MANIFEST_INVALID"
    doc = _load_manifest(NOTICE_TRIAL_MANIFEST, NOTICE_TRIAL_SHA256)
    if not isinstance(doc, dict):
        raise ReferenceRecoveryError(code)
    rows = doc.get("results")
    if not isinstance(rows, list) or len(rows) != 2:
        raise ReferenceRecoveryError(code)
    results: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ReferenceRecoveryError(code)
        extra = row.get("extra")
        daily = row.get("daily")
        if not _is_strict_int(extra) or extra in results or not isinstance(daily, dict):
            raise ReferenceRecoveryError(code)
        daily_extra = daily.get("extra_round_trip_bps")
        if (
            not _is_strict_int(daily_extra)
            or daily_extra != extra
            or daily.get("status") != "VERIFIED"
            or not _is_hex_digest(daily.get("nav_sha256"))
        ):
            raise ReferenceRecoveryError(code)
        results[extra] = daily
    if set(results) != {0, 25}:
        raise ReferenceRecoveryError(code)
    return doc, results


def _validate_root(root: Path) -> None:
    code = "REFERENCE_RECOVERY_ROOT_INVALID"
    try:
        info = root.lstat()
    except OSError:
        raise ReferenceRecoveryError(code) from None
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
    ):
        raise ReferenceRecoveryError(code)


def _private_directory(root: Path, extra: int) -> Path:
    missing = "REFERENCE_RECOVERY_CAPTURE_MISSING"
    unsafe = "REFERENCE_RECOVERY_CAPTURE_UNSAFE"
    directory = root / CAPTURE_DIRECTORY / str(extra)
    for component in (
        root,
        root / "reports",
        root / CAPTURE_DIRECTORY,
        directory,
    ):
        try:
            info = component.lstat()
        except FileNotFoundError:
            raise ReferenceRecoveryError(missing) from None
        except OSError:
            raise ReferenceRecoveryError(unsafe) from None
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
        ):
            raise ReferenceRecoveryError(unsafe)
    return directory


def _read_capture_descriptor(fd: int) -> bytes:
    unsafe = "REFERENCE_RECOVERY_CAPTURE_UNSAFE"
    try:
        info = os.fstat(fd)
    except OSError:
        raise ReferenceRecoveryError(unsafe) from None
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_nlink != 1
        or stat.S_IMODE(info.st_mode) != 0o600
    ):
        raise ReferenceRecoveryError(unsafe)
    if info.st_size > MAX_CAPTURE_BYTES:
        raise ReferenceRecoveryError("REFERENCE_RECOVERY_CAPTURE_TOO_LARGE")
    if info.st_size < 1:
        raise ReferenceRecoveryError(unsafe)
    chunks: list[bytes] = []
    remaining = MAX_CAPTURE_BYTES + 1
    while remaining > 0:
        try:
            chunk = os.read(fd, min(1_048_576, remaining))
        except OSError:
            raise ReferenceRecoveryError(unsafe) from None
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    raw = b"".join(chunks)
    if len(raw) != info.st_size:
        raise ReferenceRecoveryError(unsafe)
    return raw


def _read_capture(root: Path, extra: int, expected_sha256: str) -> bytes:
    missing = "REFERENCE_RECOVERY_CAPTURE_MISSING"
    unsafe = "REFERENCE_RECOVERY_CAPTURE_UNSAFE"
    path = _private_directory(root, extra) / "accounts.json"
    try:
        before = path.lstat()
    except FileNotFoundError:
        raise ReferenceRecoveryError(missing) from None
    except OSError:
        raise ReferenceRecoveryError(unsafe) from None
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise ReferenceRecoveryError(unsafe)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        raise ReferenceRecoveryError(missing) from None
    except OSError as exc:
        code = missing if exc.errno == errno.ENOENT else unsafe
        raise ReferenceRecoveryError(code) from None
    try:
        raw = _read_capture_descriptor(fd)
    finally:
        os.close(fd)
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ReferenceRecoveryError("REFERENCE_RECOVERY_CAPTURE_DIGEST_MISMATCH")
    return raw


def _validate_daily(daily: list[object]) -> list[str]:
    code = "REFERENCE_RECOVERY_CAPTURE_INVALID"
    dates: list[str] = []
    previous = ""
    for row in daily:
        if not isinstance(row, list) or len(row) != 5:
            raise ReferenceRecoveryError(code)
        day = row[0]
        nav = row[1]
        cash = row[2]
        third = row[3]
        regime = row[4]
        if not isinstance(day, str):
            raise ReferenceRecoveryError(code)
        try:
            canonical = date.fromisoformat(day).isoformat()
        except ValueError:
            raise ReferenceRecoveryError(code) from None
        if canonical != day or day <= previous:
            raise ReferenceRecoveryError(code)
        nav_value = _finite_number(nav)
        if nav_value is None or nav_value <= 0:
            raise ReferenceRecoveryError(code)
        if type(cash) is not int or type(third) is not int:
            raise ReferenceRecoveryError(code)
        if not isinstance(regime, str) or not regime:
            raise ReferenceRecoveryError(code)
        previous = day
        dates.append(day)
    return dates


def _validate_flags(flags: object, dates: list[str]) -> None:
    code = "REFERENCE_RECOVERY_CAPTURE_INVALID"
    if not isinstance(flags, dict) or list(flags) != dates:
        raise ReferenceRecoveryError(code)
    if any(type(value) is not bool for value in flags.values()):
        raise ReferenceRecoveryError(code)


def _parse_account(
    raw: bytes,
    extra: int,
    capture_doc: dict[str, Any],
    capture_row: dict[str, Any],
    trial_daily: dict[str, Any],
) -> dict[str, Any]:
    code = "REFERENCE_RECOVERY_CAPTURE_INVALID"
    doc = _strict_json(raw, code)
    if not isinstance(doc, dict) or set(doc) != {
        "records",
        "runner",
        "source",
    }:
        raise ReferenceRecoveryError(code)
    if doc["source"] != capture_doc["source"] or doc["runner"] != capture_doc["runner"]:
        raise ReferenceRecoveryError(code)
    records = doc["records"]
    if not isinstance(records, dict) or set(records) != {
        "capital",
        "cases",
        "daily",
        "extra",
        "flags",
    }:
        raise ReferenceRecoveryError(code)
    capital = records["capital"]
    capital_value = _finite_number(capital)
    if capital_value is None or capital_value != 1_000_000:
        raise ReferenceRecoveryError(code)
    account_extra = records["extra"]
    if type(account_extra) is not int or account_extra != extra:
        raise ReferenceRecoveryError(code)
    daily = records["daily"]
    cases = records["cases"]
    expected_cases = capture_row["cases"]
    if (
        not isinstance(daily, list)
        or len(daily) < WINDOW_CLOSES
        or len(daily) != expected_cases + 1
        or not isinstance(cases, list)
        or len(cases) != len(daily) - 1
    ):
        raise ReferenceRecoveryError(code)
    dates = _validate_daily(daily)
    _validate_flags(records["flags"], dates)
    nav_digest = preview.digest([float(capital), *(float(row[1]) for row in daily)])
    if nav_digest != trial_daily["nav_sha256"]:
        raise ReferenceRecoveryError(code)
    return doc


def _load_account(
    root: Path,
    extra: int,
    capture_doc: dict[str, Any],
    capture_results: dict[int, dict[str, Any]],
    trial_results: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    capture_row = capture_results[extra]
    raw = _read_capture(root, extra, capture_row["private"])
    return _parse_account(
        raw,
        extra,
        capture_doc,
        capture_row,
        trial_results[extra],
    )


def _causal_states(rows: list[object], capital: float) -> list[str | None]:
    code = "REFERENCE_RECOVERY_DECISION_MISMATCH"
    values = [capital, *(float(row[1]) for row in rows)]
    states: list[str | None] = []
    for index in range(len(rows)):
        position = index + 1
        start = max(0, position - WINDOW_RETURNS)
        try:
            state = reference.volatility(
                values[start], values[start + 1 : position + 1]
            )
        except (ValueError, ArithmeticError, AttributeError, TypeError):
            raise ReferenceRecoveryError(code) from None
        if state not in (None, "calm", "elevated"):
            raise ReferenceRecoveryError(code)
        states.append(state)
    return states


def _compute_returns(closes: list[float]) -> list[float]:
    code = "REFERENCE_RECOVERY_DECISION_MISMATCH"
    returns: list[float] = []
    for index in range(1, len(closes)):
        try:
            value = closes[index] / closes[index - 1] - 1.0
        except ArithmeticError:
            raise ReferenceRecoveryError(code) from None
        if not isfinite(value) or not value > -1.0:
            raise ReferenceRecoveryError(code)
        returns.append(value)
    return returns


def _recover_profile(
    extra: int,
    rows: list[object],
    capital: float,
    capture_row: dict[str, Any],
    trial_daily: dict[str, Any],
) -> dict[str, Any]:
    code = "REFERENCE_RECOVERY_DECISION_MISMATCH"
    states = _causal_states(rows, capital)
    try:
        batch = list(preview.model.vol.classifications(rows, capital))
    except Exception:
        raise ReferenceRecoveryError(code) from None
    if len(batch) != len(states):
        raise ReferenceRecoveryError(code)
    for state, expected in zip(batch, states, strict=True):
        if state not in (None, "calm", "elevated") or state != expected:
            raise ReferenceRecoveryError(code)
    closes = [float(row[1]) for row in rows[-WINDOW_CLOSES:]]
    sessions = [str(row[0]) for row in rows[-WINDOW_CLOSES:]]
    return_sessions = sessions[1:]
    returns = _compute_returns(closes)
    try:
        volatility = reference.volatility(closes[0], closes[1:])
    except (ValueError, ArithmeticError, AttributeError, TypeError):
        volatility = None
    if volatility not in ("calm", "elevated") or volatility != states[-1]:
        raise ReferenceRecoveryError(code)
    counts = {
        "warmup": sum(state is None for state in states),
        "calm": sum(state == "calm" for state in states),
        "elevated": sum(state == "elevated" for state in states),
    }
    digest_payload = {
        "extra_bps": extra,
        "sessions": sessions,
        "closes": closes,
        "return_sessions": return_sessions,
        "returns": returns,
    }
    recovered_digest = hashlib.sha256(
        json.dumps(
            digest_payload,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()
    return {
        "extra_bps": extra,
        "modeled_cost_bps": EXTRA_TO_MODELED_COST_BPS[extra],
        "source_account_sha256": capture_row["private"],
        "historical_nav_sha256": trial_daily["nav_sha256"],
        "sessions": sessions,
        "closes": closes,
        "return_sessions": return_sessions,
        "returns": returns,
        "volatility": volatility,
        "decisions_verified": len(rows),
        "decision_counts": counts,
        "recovered_digest": recovered_digest,
    }


def recover_reference_history(
    root: Path, *, end_session: str | None = None
) -> dict[str, Any]:
    capture_doc, capture_results = _validate_capture_manifest()
    _, trial_results = _validate_trial_manifest()
    _validate_root(root)
    accounts = {
        extra: _load_account(
            root,
            extra,
            capture_doc,
            capture_results,
            trial_results,
        )
        for extra in (0, 25)
    }
    dates_by_extra = {
        extra: [row[0] for row in accounts[extra]["records"]["daily"]]
        for extra in (0, 25)
    }
    if dates_by_extra[0] != dates_by_extra[25]:
        raise ReferenceRecoveryError("REFERENCE_RECOVERY_WINDOW_INVALID")
    common_dates = dates_by_extra[0]
    if end_session is None:
        resolved = common_dates[-1]
    else:
        if type(end_session) is not str:
            raise ReferenceRecoveryError("REFERENCE_RECOVERY_WINDOW_INVALID")
        try:
            canonical = date.fromisoformat(end_session).isoformat()
        except ValueError:
            raise ReferenceRecoveryError("REFERENCE_RECOVERY_WINDOW_INVALID") from None
        if canonical != end_session or end_session not in common_dates:
            raise ReferenceRecoveryError("REFERENCE_RECOVERY_WINDOW_INVALID")
        if common_dates.index(end_session) < WINDOW_RETURNS:
            raise ReferenceRecoveryError("REFERENCE_RECOVERY_WINDOW_INVALID")
        resolved = end_session
    end_index = common_dates.index(resolved)
    profiles: dict[str, dict[str, Any]] = {}
    for extra in (0, 25):
        account = accounts[extra]
        rows = account["records"]["daily"][: end_index + 1]
        profiles[str(extra)] = _recover_profile(
            extra,
            rows,
            float(account["records"]["capital"]),
            capture_results[extra],
            trial_results[extra],
        )
    return {
        "schema": SCHEMA,
        "source_manifest_sha256": CAPTURE_MANIFEST_SHA256,
        "end_session": resolved,
        "profiles": profiles,
        "research_only": True,
        "live_readiness_admitted": False,
    }


def _cli_summary(result: dict[str, Any]) -> dict[str, Any]:
    profiles: dict[str, dict[str, Any]] = {}
    for key in ("0", "25"):
        profile = result["profiles"][key]
        profiles[key] = {
            "extra_bps": profile["extra_bps"],
            "modeled_cost_bps": profile["modeled_cost_bps"],
            "close_count": len(profile["closes"]),
            "return_count": len(profile["returns"]),
            "volatility": profile["volatility"],
            "decisions_verified": profile["decisions_verified"],
            "decision_counts": profile["decision_counts"],
            "recovered_digest": profile["recovered_digest"],
            "source_account_sha256": profile["source_account_sha256"],
            "historical_nav_sha256": profile["historical_nav_sha256"],
        }
    return {
        "status": "RECOVERED",
        "schema": result["schema"],
        "end_session": result["end_session"],
        "profiles": profiles,
    }


def _blocked_line(code: str) -> str:
    return json.dumps(
        {"status": "BLOCKED", "error": code},
        separators=(",", ":"),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path.home() / "SwingTradingAIAssistantData",
    )
    parser.add_argument("--end-session", default=None)
    args = parser.parse_args(argv)
    try:
        result = recover_reference_history(args.data_root, end_session=args.end_session)
    except ReferenceRecoveryError as exc:
        print(_blocked_line(exc.code))
        return 2
    except Exception:
        print(_blocked_line("REFERENCE_RECOVERY_FAILED"))
        return 2
    try:
        encoded = json.dumps(_cli_summary(result), separators=(",", ":"))
    except Exception:
        print(_blocked_line("REFERENCE_RECOVERY_FAILED"))
        return 2
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
