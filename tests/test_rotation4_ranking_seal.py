from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "seal_rotation4_ranking.py"
SESSION = date(2026, 12, 24)
DIGEST = "a" * 64
RECEIPT = "b" * 64


def _load():
    spec = importlib.util.spec_from_file_location("seal_rotation4_ranking", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    return root


def _ranked_directory(root: Path) -> Path:
    directory = (
        root / "paper-observations-v1" / "rank-first-daily" / "ranked-watchlists"
    )
    directory.mkdir(mode=0o700, parents=True)
    for parent in (
        directory.parent,
        directory.parent.parent,
        directory.parent.parent.parent,
    ):
        parent.chmod(0o700)
    return directory


def _row(**overrides: object) -> dict:
    row = {
        "session": SESSION.isoformat(),
        "status": "WATCHLIST_ONLY",
        "digest": DIGEST,
    }
    row.update(overrides)
    return row


def _patch_valid(  # noqa: C901 - fixture wiring
    module,
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: list[tuple[object, ...]] | None = None,
):
    directory = _ranked_directory(root)
    row = _row()
    header = {"decision": row, "receipt_digest": RECEIPT}

    def ranked_dir(value: Path, *, create: bool = False) -> Path:
        if calls is not None:
            calls.append(("directory", value, create))
        return directory

    def watchlist(value: Path, day: date, target: Path, *, ranked_source: bool) -> dict:
        if calls is not None:
            calls.append(("watchlist", value, day, target, ranked_source))
        return row

    def schedules(value: Path):
        if calls is not None:
            calls.append(("schedules", value))
        return ()

    def source(value: Path, day: date, calendar, cutoff, *, ranked_source: bool):
        if calls is not None:
            calls.append(("source", value, day, calendar, ranked_source))
        return directory, row, header, datetime.now(UTC), None

    def envelope(path: Path) -> dict:
        if calls is not None:
            calls.append(("envelope", path))
        return header

    monkeypatch.setattr(module.research, "paper_daily_ranked_directory", ranked_dir)
    monkeypatch.setattr(module.research, "paper_watchlist", watchlist)
    monkeypatch.setattr(module.research, "verified_paper_schedules", schedules)
    monkeypatch.setattr(module.research, "paper_daily_source", source)
    monkeypatch.setattr(module.research, "paper_record_envelope", envelope)
    return directory, row, header


def test_seal_uses_ranked_watchlist_path_full_validation_and_sanitized_digests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load()
    root = _root(tmp_path)
    calls: list[tuple[object, ...]] = []
    directory, _, _ = _patch_valid(module, root, monkeypatch, calls)

    result = module.seal_ranking(root, SESSION)

    assert result == {
        "status": "RANKING_SEALED",
        "session": "2026-12-24",
        "watchlist_digest": DIGEST,
        "watchlist_receipt_digest": RECEIPT,
    }
    names = [call[0] for call in calls]
    assert names == ["directory", "watchlist", "schedules", "source", "envelope"]
    assert calls[0] == ("directory", root, True)
    assert calls[1] == ("watchlist", root, SESSION, directory, True)
    assert calls[3][4:] == (True,)
    assert calls[4] == ("envelope", directory / "paper-rank-first-2026-12-24.json")
    assert "paper-observations-v1" not in json.dumps(result)


@pytest.mark.parametrize("root_case", ["relative", "missing", "file", "symlink"])
def test_invalid_storage_root_is_rejected(tmp_path: Path, root_case: str) -> None:
    module = _load()
    if root_case == "relative":
        root = Path("relative-data")
    elif root_case == "missing":
        root = tmp_path / "absent"
    elif root_case == "file":
        root = tmp_path / "file"
        root.write_text("x")
    else:
        target = tmp_path / "real"
        target.mkdir(mode=0o700)
        root = tmp_path / "link"
        root.symlink_to(target)
    with pytest.raises(ValueError, match="RANKING_ROOT_INVALID"):
        module.seal_ranking(root, SESSION)


@pytest.mark.parametrize("kind", ["mode", "symlink"])
def test_unsafe_ranked_directory_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    module = _load()
    root = _root(tmp_path)
    directory = _ranked_directory(root)
    if kind == "mode":
        directory.chmod(0o755)
    else:
        moved = directory.with_name("moved")
        directory.rename(moved)
        directory.symlink_to(moved, target_is_directory=True)
    monkeypatch.setattr(
        module.research, "paper_daily_ranked_directory", lambda *_a, **_k: directory
    )
    with pytest.raises(ValueError, match="RANKING_DIRECTORY_UNSAFE"):
        module.seal_ranking(root, SESSION)


@pytest.mark.parametrize(
    "marker", ["inception.json", "paper-rank-first-inception.json"]
)
def test_inception_markers_are_rejected_before_watchlist_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, marker: str
) -> None:
    module = _load()
    root = _root(tmp_path)
    directory = _ranked_directory(root)
    if marker == "inception.json":
        (directory.parent / "inception.json").write_text("{}")
    else:
        (directory / "inception.json").write_text("{}")
    called = tmp_path / "watchlist-called"
    monkeypatch.setattr(
        module.research, "paper_daily_ranked_directory", lambda *_a, **_k: directory
    )
    monkeypatch.setattr(
        module.research,
        "paper_watchlist",
        lambda *_a, **_k: called.write_text("x") or {},
    )
    with pytest.raises(ValueError, match="RANKING_INCEPTION_PRESENT"):
        module.seal_ranking(root, SESSION)
    assert not called.exists()


def test_full_daily_source_validation_failure_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load()
    root = _root(tmp_path)
    directory, row, header = _patch_valid(module, root, monkeypatch)

    def bad_source(*_args, **_kwargs):
        raise ValueError("ranking source rejected")

    monkeypatch.setattr(module.research, "paper_daily_source", bad_source)
    with pytest.raises(ValueError, match="ranking source rejected"):
        module.seal_ranking(root, SESSION)


@pytest.mark.parametrize(
    ("row_override", "verified_override", "code"),
    [
        ({"session": "2026-12-23"}, None, "RANKING_SEAL_MISMATCH"),
        ({"status": "REPLAY_ONLY"}, None, "RANKING_SEAL_MISMATCH"),
        ({}, {"session": "2026-12-23"}, "RANKING_SEAL_MISMATCH"),
        ({"digest": "short"}, None, "RANKING_DIGEST_INVALID"),
    ],
)
def test_tampered_ranked_watchlist_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    row_override: dict,
    verified_override: dict | None,
    code: str,
) -> None:
    module = _load()
    root = _root(tmp_path)
    directory, row, _ = _patch_valid(module, root, monkeypatch)
    tampered = {**row, **row_override}
    verified = {**tampered, **(verified_override or {})}
    header = {"decision": verified, "receipt_digest": RECEIPT}
    monkeypatch.setattr(module.research, "paper_watchlist", lambda *_a, **_k: tampered)
    monkeypatch.setattr(
        module.research,
        "paper_daily_source",
        lambda *_a, **_k: (directory, verified, header, datetime.now(UTC), None),
    )
    monkeypatch.setattr(
        module.research, "paper_record_envelope", lambda *_a, **_k: header
    )
    with pytest.raises(ValueError, match=code):
        module.seal_ranking(root, SESSION)


def test_main_prints_sanitized_json_and_failure_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _load()
    root = _root(tmp_path)

    def boom(*_args, **_kwargs):
        raise ValueError("private path /home/owner/ledger and synthetic data")

    monkeypatch.setattr(module, "seal_ranking", boom)
    code = module.main(["--storage-root", str(root), "--session", SESSION.isoformat()])
    assert code == 3
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "status": "REJECTED",
        "error": "RANKING_SEAL_FAILED",
    }
    assert "private" not in captured.out
    assert "ledger" not in captured.out
    assert captured.err == ""

    monkeypatch.setattr(module, "seal_ranking", lambda *_a, **_k: {"status": "X"})
    code = module.main(["--storage-root", str(root), "--session", SESSION.isoformat()])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"status": "X"}


def test_script_entrypoint_imports_without_caller_pythonpath(tmp_path: Path) -> None:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "PYTHONHOME"}
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            "-B",
            str(SCRIPT),
            "--storage-root",
            str(tmp_path / "missing"),
            "--session",
            SESSION.isoformat(),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "RANKING_SEAL_FAILED",
    }
    assert result.stderr == ""
    assert str(tmp_path) not in result.stdout


def test_fresh_root_creates_owner_only_ranked_directory(tmp_path: Path) -> None:
    module = _load()
    root = _root(tmp_path)
    ranked = module._ensure_ranked_directory(root)
    assert ranked == (
        root / "paper-observations-v1" / "rank-first-daily" / "ranked-watchlists"
    )
    for path in (
        root / "paper-observations-v1",
        root / "paper-observations-v1" / "rank-first-daily",
        ranked,
    ):
        assert path.stat().st_mode & 0o777 == 0o700


def test_root_with_group_read_bit_is_rejected(tmp_path: Path) -> None:
    module = _load()
    root = _root(tmp_path)
    root.chmod(0o755)
    with pytest.raises(ValueError, match="RANKING_ROOT_INVALID"):
        module.seal_ranking(root, SESSION)
