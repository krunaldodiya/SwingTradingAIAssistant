#!/usr/bin/env python3
"""Keep runtime source owner-writable before an automated research pass.

The runtime source verifier rejects any source file with group or other write
permission. A checkout created under ``umask 002`` can leave newly written
tracked files at ``0664``; the verifier then fails, and the scanner's per-symbol
fail-closed boundary can turn that infrastructure error into an all-UNKNOWN
page. This preflight removes only those write bits. It never reads, rewrites,
or refreshes source content or runtime-identity manifests.

Safety rules:

- Only regular ``*.py`` files under ``src/swing_trading_ai_assistant`` are
  considered.
- The repository, ``src``, package root, and every traversed directory must be
  real directories owned by the current user.
- Source files must be single-link regular files owned by the current user.
- A symlinked, hard-linked, foreign-owned, or otherwise changing path fails
  closed instead of being followed or rewritten.
- ``--check`` reports the stale modes without writing.

The traversal is path-based and does not pin directory edges with ``openat``.
The runtime verifier independently re-pins them during the pass. A same-user or
group co-owner able to rewrite a source directory can race this preflight, but
cannot change source content through it.

Exit codes: 0 healthy or repaired, 1 stale in check mode, 2 invalid input or
missing source root, 3 unsafe path or failed repair.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path
from typing import Final

SOURCE_RELATIVE: Final = Path("src") / "swing_trading_ai_assistant"
_WRITE_BITS: Final = 0o022
_MAX_LISTED: Final = 20
_DEFAULT_REPO: Final = Path(__file__).resolve().parent.parent


class SourcePermissionError(Exception):
    """One precise, fail-closed preflight outcome."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PreflightResult:
    """Counts and paths observed during one traversal."""

    __slots__ = ("checked", "repaired", "stale")

    def __init__(self) -> None:
        self.checked = 0
        self.stale: list[tuple[Path, int]] = []
        self.repaired: list[Path] = []


def _relative(path: Path, repo: Path) -> str:
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return str(path)


def _require_plain_directory(path: Path, repo: Path) -> None:
    try:
        observed = os.lstat(path)
    except OSError as error:
        raise SourcePermissionError(
            2, f"source_permission_invalid: cannot inspect {path}: {error}"
        ) from error
    relative = _relative(path, repo)
    if stat.S_ISLNK(observed.st_mode):
        raise SourcePermissionError(
            3, f"source_permission_unsafe: {relative} is a symlink"
        )
    if not stat.S_ISDIR(observed.st_mode):
        raise SourcePermissionError(
            3, f"source_permission_unsafe: {relative} is not a directory"
        )
    if observed.st_uid != os.geteuid():
        raise SourcePermissionError(
            3,
            f"source_permission_unsafe: {relative} is not owned by the current user",
        )


def _require_owned_entry(path: Path, repo: Path, observed: os.stat_result) -> None:
    if observed.st_uid != os.geteuid():
        raise SourcePermissionError(
            3,
            "source_permission_unsafe: "
            f"{_relative(path, repo)} is not owned by the current user",
        )


def _require_single_link_file(path: Path, repo: Path, observed: os.stat_result) -> None:
    if not stat.S_ISREG(observed.st_mode):
        raise SourcePermissionError(
            3, f"source_permission_unsafe: {_relative(path, repo)} is not a file"
        )
    if observed.st_nlink != 1:
        raise SourcePermissionError(
            3,
            "source_permission_unsafe: "
            f"{_relative(path, repo)} is a hard link (link count {observed.st_nlink})",
        )


def _repair_mode(
    path: Path,
    repo: Path,
    observed: os.stat_result,
    *,
    check: bool,
    result: PreflightResult,
) -> None:
    mode = stat.S_IMODE(observed.st_mode)
    if mode & _WRITE_BITS == 0:
        return
    if check:
        result.stale.append((path, mode))
        return
    try:
        os.chmod(path, mode & ~_WRITE_BITS, follow_symlinks=False)
    except (OSError, NotImplementedError) as error:
        raise SourcePermissionError(
            3,
            f"source_permission_failed: cannot repair {_relative(path, repo)}: {error}",
        ) from error
    try:
        after = os.lstat(path)
    except OSError as error:
        raise SourcePermissionError(
            3,
            f"source_permission_failed: cannot re-inspect {_relative(path, repo)}: {error}",
        ) from error
    if (
        after.st_dev,
        after.st_ino,
        after.st_uid,
        after.st_nlink,
    ) != (
        observed.st_dev,
        observed.st_ino,
        observed.st_uid,
        observed.st_nlink,
    ):
        raise SourcePermissionError(
            3,
            f"source_permission_failed: {_relative(path, repo)} changed while repairing",
        )
    if stat.S_IMODE(after.st_mode) & _WRITE_BITS:
        raise SourcePermissionError(
            3,
            f"source_permission_failed: {_relative(path, repo)} is still writable by group/other",
        )
    result.repaired.append(path)


def _scan(root: Path, repo: Path, *, check: bool) -> PreflightResult:
    result = PreflightResult()
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as scan:
                entries = sorted(scan, key=lambda entry: entry.name)
        except OSError as error:
            raise SourcePermissionError(
                3,
                f"source_permission_failed: cannot read {_relative(directory, repo)}: {error}",
            ) from error
        for entry in entries:
            path = Path(entry.path)
            try:
                is_symlink = entry.is_symlink()
                observed = entry.stat(follow_symlinks=False)
            except OSError as error:
                raise SourcePermissionError(
                    3,
                    f"source_permission_failed: cannot inspect {_relative(path, repo)}: {error}",
                ) from error
            if is_symlink or stat.S_ISLNK(observed.st_mode):
                raise SourcePermissionError(
                    3,
                    f"source_permission_unsafe: {_relative(path, repo)} is a symlink",
                )
            if stat.S_ISDIR(observed.st_mode):
                if entry.name == "__pycache__":
                    continue
                _require_owned_entry(path, repo, observed)
                pending.append(path)
                continue
            if not stat.S_ISREG(observed.st_mode):
                raise SourcePermissionError(
                    3,
                    "source_permission_unsafe: "
                    f"{_relative(path, repo)} is not a regular file or directory",
                )
            if path.suffix != ".py":
                continue
            _require_owned_entry(path, repo, observed)
            _require_single_link_file(path, repo, observed)
            result.checked += 1
            _repair_mode(path, repo, observed, check=check, result=result)
    return result


def _source_root(repo: Path) -> Path:
    root = repo / SOURCE_RELATIVE
    _require_plain_directory(repo, repo)
    _require_plain_directory(repo / "src", repo)
    _require_plain_directory(root, repo)
    return root


def _print_paths(paths: list[Path], repo: Path) -> None:
    for path in paths[:_MAX_LISTED]:
        print(f"  - {_relative(path, repo)}")
    if len(paths) > _MAX_LISTED:
        print(f"  ... and {len(paths) - _MAX_LISTED} more")


def _report(
    result: PreflightResult,
    repo: Path,
    *,
    check: bool,
    quiet: bool,
) -> int:
    if check and result.stale:
        for path, mode in result.stale[:_MAX_LISTED]:
            print(
                "source_permission_stale: "
                f"{_relative(path, repo)} has mode {mode:04o} "
                "(group/other writable)",
                file=sys.stderr,
            )
        if len(result.stale) > _MAX_LISTED:
            print(
                f"source_permission_stale: ... and {len(result.stale) - _MAX_LISTED} more",
                file=sys.stderr,
            )
        print(
            "source_permission_stale: "
            f"{len(result.stale)} path(s) require repair; "
            "run scripts/ensure_local_environment.sh",
            file=sys.stderr,
        )
        return 1
    if result.repaired:
        print(
            "source_permissions: "
            f"repaired {len(result.repaired)} path(s) under {SOURCE_RELATIVE}"
        )
        _print_paths(result.repaired, repo)
        return 0
    if not quiet:
        print(f"source_permissions: ok {result.checked} source file(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Keep runtime source files free of group/other write bits."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=_DEFAULT_REPO,
        help="checkout root (default: parent of this script)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report stale modes without writing",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="suppress the healthy summary; repairs are still reported",
    )
    args = parser.parse_args(argv)
    repo = Path(os.path.abspath(args.repo))
    try:
        root = _source_root(repo)
        result = _scan(root, repo, check=args.check)
    except SourcePermissionError as error:
        print(error.message, file=sys.stderr)
        return error.code
    return _report(result, repo, check=args.check, quiet=args.quiet)


if __name__ == "__main__":
    raise SystemExit(main())
