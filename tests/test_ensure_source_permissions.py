"""Automated scans must not be defeated by checkout permission mode bits."""

from __future__ import annotations

import importlib.util
import os
import stat
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "ensure_source_permissions.py"

spec = importlib.util.spec_from_file_location("ensure_source_permissions", SCRIPT)
assert spec is not None and spec.loader is not None
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def _repo(
    tmp_path: Path, *, mode: int = 0o644, name: str = "sample.py"
) -> tuple[Path, Path]:
    repo = tmp_path / "checkout"
    source = repo / "src" / "swing_trading_ai_assistant" / "market_data"
    source.mkdir(parents=True)
    path = source / name
    path.write_text("VALUE = 1\n")
    path.chmod(mode)
    return repo, path


def test_group_writable_source_is_repaired(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, path = _repo(tmp_path, mode=0o664)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert _mode(path) == 0o644
    assert "repaired 1" in captured.out
    assert str(path.relative_to(repo)) in captured.out


def test_check_mode_reports_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, path = _repo(tmp_path, mode=0o664)

    result = guard.main(["--repo", str(repo), "--check"])

    captured = capsys.readouterr()
    assert result == 1
    assert _mode(path) == 0o664
    assert "source_permission_stale" in captured.err
    assert "0664" in captured.err
    assert str(path.relative_to(repo)) in captured.err


def test_clean_tree_is_ok(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, path = _repo(tmp_path, mode=0o644)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert _mode(path) == 0o644
    assert "ok 1 source file" in captured.out
    assert "repaired" not in captured.out


def test_quiet_success_has_no_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _ = _repo(tmp_path, mode=0o644)

    result = guard.main(["--repo", str(repo), "--quiet"])

    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert captured.out == ""
    assert captured.err == ""


def test_quiet_repair_is_still_logged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, path = _repo(tmp_path, mode=0o664)

    result = guard.main(["--repo", str(repo), "--quiet"])

    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert _mode(path) == 0o644
    assert "repaired 1" in captured.out


def test_repair_is_idempotent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, path = _repo(tmp_path, mode=0o664)

    assert guard.main(["--repo", str(repo)]) == 0
    capsys.readouterr()
    assert guard.main(["--repo", str(repo)]) == 0

    captured = capsys.readouterr()
    assert _mode(path) == 0o644
    assert "ok 1 source file" in captured.out


def test_symlinked_source_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _ = _repo(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("VALUE = 2\n")
    outside.chmod(0o644)
    link = repo / "src" / "swing_trading_ai_assistant" / "market_data" / "linked.py"
    link.symlink_to(outside)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 3
    assert "source_permission_unsafe" in captured.err
    assert "symlink" in captured.err
    assert _mode(outside) == 0o644


def test_symlinked_source_directory_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _ = _repo(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "hidden.py").write_text("VALUE = 2\n")
    (outside / "hidden.py").chmod(0o644)
    link = repo / "src" / "swing_trading_ai_assistant" / "linked"
    link.symlink_to(outside, target_is_directory=True)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 3
    assert "source_permission_unsafe" in captured.err
    assert "symlink" in captured.err
    assert (outside / "hidden.py").exists()
    assert _mode(outside / "hidden.py") == 0o644


def test_hard_linked_source_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, path = _repo(tmp_path)
    os.link(path, repo / "hardlink.py")

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 3
    assert "source_permission_unsafe" in captured.err
    assert "hard link" in captured.err
    assert _mode(path) == 0o644


def test_foreign_owned_source_file_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, path = _repo(tmp_path)
    monkeypatch.setattr(guard.os, "geteuid", lambda: path.stat().st_uid + 1)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 3
    assert "source_permission_unsafe" in captured.err
    assert "owned by the current user" in captured.err
    assert _mode(path) == 0o644


def test_missing_source_root_is_invalid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "checkout"
    (repo / "src").mkdir(parents=True)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 2
    assert "source_permission_invalid" in captured.err


def test_missing_repository_is_invalid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = guard.main(["--repo", str(tmp_path / "missing")])

    captured = capsys.readouterr()
    assert result == 2
    assert "source_permission_invalid" in captured.err


def test_non_python_files_are_not_touched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _ = _repo(tmp_path)
    note = repo / "src" / "swing_trading_ai_assistant" / "market_data" / "note.txt"
    note.write_text("not source\n")
    note.chmod(0o666)

    result = guard.main(["--repo", str(repo)])

    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert _mode(note) == 0o666


def test_multiple_writable_files_are_all_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, first = _repo(tmp_path, mode=0o664)
    second = first.with_name("other.py")
    second.write_text("VALUE = 2\n")
    second.chmod(0o666)

    result = guard.main(["--repo", str(repo), "--check"])

    captured = capsys.readouterr()
    assert result == 1
    assert str(first.relative_to(repo)) in captured.err
    assert str(second.relative_to(repo)) in captured.err


def test_unknown_argument_exits_two() -> None:
    with pytest.raises(SystemExit) as error:
        guard.main(["--not-an-option"])

    assert error.value.code == 2
