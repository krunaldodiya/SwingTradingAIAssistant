# ruff: noqa: S101, S105, S106
from __future__ import annotations

import json
import os
import shlex
import time
from pathlib import Path
from typing import Any

import pytest

from research_browser import evaluation_source, job_executor

VALID_REQUEST: dict[str, Any] = {
    "schema": evaluation_source.LOCAL_ENGINE_REQUEST_SCHEMA,
    "job_id": "12345678-1234-1234-1234-123456789abc",
    "run_revision": "local-engine-worker@v1",
    "parameters": {
        "profiles": ["BASELINE_R4"],
        "from_date": "2015-01-01",
        "to_date": "2026-12-14",
        "starting_cash_inr": 1_000_000,
        "cost_bps": 25,
    },
    "data_root": "synthetic-local-engine-data",
}


def _script(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _use_script(monkeypatch: pytest.MonkeyPatch, script: Path) -> None:
    monkeypatch.setattr(job_executor.sys, "executable", str(script))


def _assert_dead(pid: int) -> None:
    for _ in range(200):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            return
        time.sleep(0.01)
    raise AssertionError(f"process {pid} is still alive")


def _wait_for_file(path: Path) -> str:
    for _ in range(200):
        if path.is_file() and path.read_text(encoding="utf-8").strip():
            return path.read_text(encoding="utf-8").strip()
        time.sleep(0.01)
    raise AssertionError(f"pid file {path} was not written")


def test_supervisor_success_records_stdin_env_and_heartbeat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    stdin_path = tmp_path / "stdin.json"
    env_path = tmp_path / "env.txt"
    script = _script(
        tmp_path,
        "success.sh",
        (
            f"cat > {shlex.quote(str(stdin_path))}\n"
            f"env > {shlex.quote(str(env_path))}\n"
            "printf '%s' '{\"ok\":true}'\n"
        ),
    )
    _use_script(monkeypatch, script)
    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-test-secret")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "synthetic-test-secret")
    monkeypatch.setenv("HOME", str(tmp_path))
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 5
    settings.SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES = 4096

    result = job_executor._run_local_engine_subprocess(
        VALID_REQUEST, poll_interval=0.01
    )
    assert result == b'{"ok":true}'
    assert json.loads(stdin_path.read_text(encoding="utf-8")) == VALID_REQUEST
    env_lines = env_path.read_text(encoding="utf-8").splitlines()
    env_values = {
        line.split("=", 1)[0]: line.split("=", 1)[1]
        for line in env_lines
        if "=" in line
    }
    env_names = set(env_values)
    assert "HOME" not in env_names
    assert "POSTGRES_PASSWORD" not in env_names
    assert "DJANGO_SECRET_KEY" not in env_names
    assert "DJANGO_SETTINGS_MODULE" not in env_names
    assert {
        "TMPDIR",
        "POLARS_MAX_THREADS",
        "OMP_NUM_THREADS",
        "PYTHONPATH",
        "SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT",
    } <= env_names
    assert Path(env_values["SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT"]).is_absolute()
    assert env_values["SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT"] == str(
        job_executor._engine_root()
    )

    slow_path = tmp_path / "slow-ok.sh"
    slow_path.write_text(
        "#!/bin/sh\ncat >/dev/null\nsleep 0.15\nprintf '%s' '{\"ok\":true}'\n",
        encoding="utf-8",
    )
    slow_path.chmod(0o755)
    _use_script(monkeypatch, slow_path)
    heartbeats: list[tuple[int, str]] = []
    result = job_executor._run_local_engine_subprocess(
        VALID_REQUEST,
        progress_callback=lambda percent, message: heartbeats.append(
            (percent, message)
        ),
        poll_interval=0.01,
        heartbeat_interval=0.02,
    )
    assert result == b'{"ok":true}'
    assert heartbeats
    assert all(
        item == (50, "Running isolated local engine worker") for item in heartbeats
    )


def test_supervisor_maps_error_envelopes_and_malformed_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 5
    settings.SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES = 4096
    cases = [
        (
            "#!/bin/sh\ncat >/dev/null\n"
            'printf \'%s\\n\' \'{"code":"LOCAL_ENGINE_DATA_UNAVAILABLE",'
            '"schema":"local-engine-error@v1"}\'\nexit 3\n',
            "LOCAL_ENGINE_DATA_UNAVAILABLE",
        ),
        (
            "#!/bin/sh\ncat >/dev/null\n"
            'printf \'%s\\n\' \'{"code":"LOCAL_ENGINE_UNSUPPORTED_WINDOW",'
            '"schema":"local-engine-error@v1"}\'\nexit 2\n',
            "LOCAL_ENGINE_UNSUPPORTED_WINDOW",
        ),
        (
            "#!/bin/sh\ncat >/dev/null\nprintf '%s\\n' 'Traceback: secret path' >&2\n"
            "printf '%s' 'not-json'\nexit 1\n",
            "LOCAL_ENGINE_WORKER_FAILED",
        ),
        (
            "#!/bin/sh\ncat >/dev/null\n"
            'printf \'%s\\n\' \'{"code":"UNKNOWN_CODE",'
            '"schema":"local-engine-error@v1"}\'\nexit 2\n',
            "LOCAL_ENGINE_WORKER_FAILED",
        ),
        (
            "#!/bin/sh\ncat >/dev/null\n"
            'printf \'%s\\n\' \'{"code":"LOCAL_ENGINE_TIMEOUT",'
            '"schema":"wrong-schema"}\'\nexit 3\n',
            "LOCAL_ENGINE_WORKER_FAILED",
        ),
        (
            "#!/bin/sh\ncat >/dev/null\nexit 0\n",
            "LOCAL_ENGINE_CORRUPT_OUTPUT",
        ),
        (
            "#!/bin/sh\ncat >/dev/null\nexit 3\n",
            "LOCAL_ENGINE_WORKER_FAILED",
        ),
    ]
    for index, (body, expected_code) in enumerate(cases):
        script = _script(tmp_path, f"case-{index}.sh", body)
        _use_script(monkeypatch, script)
        with pytest.raises(job_executor.LocalEngineError) as exc_info:
            job_executor._run_local_engine_subprocess(VALID_REQUEST, poll_interval=0.01)
        assert exc_info.value.code == expected_code
        assert "secret path" not in exc_info.value.message
        assert "Traceback" not in exc_info.value.message


def test_supervisor_maps_window_too_short_code_and_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 5
    settings.SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES = 4096
    payload = (
        b'{"code":"LOCAL_ENGINE_WINDOW_TOO_SHORT","schema":"local-engine-error@v1"}'
    )
    assert job_executor._worker_error_code(payload) == "LOCAL_ENGINE_WINDOW_TOO_SHORT"
    script = _script(
        tmp_path,
        "too-short.sh",
        "cat >/dev/null\n"
        'printf \'%s\' \'{"code":"LOCAL_ENGINE_WINDOW_TOO_SHORT",'
        '"schema":"local-engine-error@v1"}\'\nexit 2\n',
    )
    _use_script(monkeypatch, script)
    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(VALID_REQUEST, poll_interval=0.01)
    assert exc_info.value.code == "LOCAL_ENGINE_WINDOW_TOO_SHORT"
    assert exc_info.value.message == (
        "Local engine window has too few evaluated sessions; choose a wider date range."
    )


def test_engine_root_resolves_configured_and_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT", raising=False)
    assert job_executor._engine_root() == job_executor.WEB_ROOT.parent.resolve()
    target = tmp_path / "engine"
    monkeypatch.setenv("SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT", str(target))
    assert job_executor._engine_root() == target.resolve()
    monkeypatch.setenv("SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT", "relative-engine")
    assert job_executor._engine_root() == Path("relative-engine").resolve()


def test_terminate_worker_process_guards_group_and_swallows_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProc:
        def __init__(self, pid: int) -> None:
            self.pid = pid

        def poll(self) -> None:
            return None

        def kill(self) -> None:
            raise OSError("already gone")

        def wait(self, timeout: float | None = None) -> int:
            return 0

    killpg_calls: list[tuple[int, int]] = []

    def fake_killpg(pid: int, sig: int) -> None:
        killpg_calls.append((pid, sig))
        raise OSError("gone")

    monkeypatch.setattr(job_executor.os, "killpg", fake_killpg)
    job_executor._terminate_worker_process(FakeProc(os.getpgrp()))  # type: ignore[arg-type]
    assert killpg_calls == []
    job_executor._terminate_worker_process(FakeProc(999_999))  # type: ignore[arg-type]
    assert killpg_calls == [(999_999, job_executor.signal.SIGKILL)]


def test_supervisor_output_overflow_kills_child_without_pipe_deadlock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    pid_file = tmp_path / "flood.pid"
    script = _script(
        tmp_path,
        "flood.sh",
        (
            f"echo $$ > {shlex.quote(str(pid_file))}\n"
            "cat >/dev/null\n"
            "i=0\nwhile [ $i -lt 200 ]; do printf '0123456789'; i=$((i+1)); done\n"
            "sleep 10\n"
        ),
    )
    _use_script(monkeypatch, script)
    settings.SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES = 512
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 10
    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(VALID_REQUEST, poll_interval=0.01)
    assert exc_info.value.code == "LOCAL_ENGINE_OUTPUT_TOO_LARGE"
    _assert_dead(int(_wait_for_file(pid_file)))


def test_supervisor_timeout_and_rss_limit_kill_process_group(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    timeout_pid = tmp_path / "timeout.pid"
    child_pid = tmp_path / "child.pid"
    timeout_script = _script(
        tmp_path,
        "timeout.sh",
        (
            "trap '' TERM INT\n"
            f"echo $$ > {shlex.quote(str(timeout_pid))}\n"
            f"sleep 10 & echo $! > {shlex.quote(str(child_pid))}\n"
            "cat >/dev/null\nwait\n"
        ),
    )
    _use_script(monkeypatch, timeout_script)
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 0.25
    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(VALID_REQUEST, poll_interval=0.02)
    assert exc_info.value.code == "LOCAL_ENGINE_TIMEOUT"
    _assert_dead(int(_wait_for_file(timeout_pid)))
    _assert_dead(int(_wait_for_file(child_pid)))

    rss_pid = tmp_path / "rss.pid"
    rss_script = _script(
        tmp_path,
        "rss.sh",
        (f"echo $$ > {shlex.quote(str(rss_pid))}\ncat >/dev/null\nsleep 10\n"),
    )
    _use_script(monkeypatch, rss_script)
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 10
    settings.SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB = 100
    monkeypatch.setattr(
        job_executor,
        "_process_rss_kb",
        lambda pid: 101 if rss_pid.is_file() else None,
    )
    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(VALID_REQUEST, poll_interval=0.01)
    assert exc_info.value.code == "LOCAL_ENGINE_RSS_LIMIT"
    _assert_dead(int(_wait_for_file(rss_pid)))


def test_supervisor_heartbeat_cancel_and_lease_loss_kill_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 10
    for index, exception_type in enumerate(
        (job_executor.JobCancelled, job_executor.JobLeaseLost)
    ):
        pid_file = tmp_path / f"heartbeat-{index}.pid"
        script = _script(
            tmp_path,
            f"heartbeat-{index}.sh",
            (f"echo $$ > {shlex.quote(str(pid_file))}\ncat >/dev/null\nsleep 10\n"),
        )
        _use_script(monkeypatch, script)

        def callback(
            percent: int, message: str, *, exc: type[Exception] = exception_type
        ) -> None:
            assert percent == 50
            assert message == "Running isolated local engine worker"
            raise exc()

        with pytest.raises(exception_type):
            job_executor._run_local_engine_subprocess(
                VALID_REQUEST,
                progress_callback=callback,
                poll_interval=0.01,
                heartbeat_interval=0.03,
            )
        _assert_dead(int(_wait_for_file(pid_file)))


def test_supervisor_stderr_flood_and_early_exit_do_not_deadlock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 5
    settings.SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES = 4096
    stderr_script = _script(
        tmp_path,
        "stderr-flood.sh",
        (
            "cat >/dev/null\n"
            "i=0\nwhile [ $i -lt 2000 ]; do printf 'stderr-noise-0123456789' >&2; "
            "i=$((i+1)); done\n"
            "printf '%s' '{\"ok\":true}'\n"
        ),
    )
    _use_script(monkeypatch, stderr_script)
    assert (
        job_executor._run_local_engine_subprocess(VALID_REQUEST, poll_interval=0.01)
        == b'{"ok":true}'
    )

    broken_pipe_script = _script(
        tmp_path,
        "broken-pipe.sh",
        "printf '%s\\n' '{\"ok\":true}'\nexit 0\n",
    )
    _use_script(monkeypatch, broken_pipe_script)
    oversized_request = {
        **VALID_REQUEST,
        "padding": "x" * 200_000,
    }
    assert (
        job_executor._run_local_engine_subprocess(oversized_request, poll_interval=0.01)
        == b'{"ok":true}\n'
    )


def test_supervisor_timeout_precedes_heartbeat_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    pid_file = tmp_path / "precedence.pid"
    script = _script(
        tmp_path,
        "precedence.sh",
        f"echo $$ > {shlex.quote(str(pid_file))}\ncat >/dev/null\nsleep 10\n",
    )
    _use_script(monkeypatch, script)
    settings.SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = 0.08
    calls = {"count": 0}

    def callback(percent: int, message: str) -> None:
        calls["count"] += 1
        raise job_executor.JobCancelled()

    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(
            VALID_REQUEST,
            progress_callback=callback,
            poll_interval=0.2,
            heartbeat_interval=0.01,
        )
    assert exc_info.value.code == "LOCAL_ENGINE_TIMEOUT"
    assert calls["count"] == 0
    _assert_dead(int(_wait_for_file(pid_file)))


def test_prevalidation_rejects_bad_types_before_spawn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = tmp_path / "spawned.marker"
    script = _script(tmp_path, "marker.sh", f"touch {shlex.quote(str(marker))}\n")
    _use_script(monkeypatch, script)
    bad_cases = [
        (
            {
                "from_date": "2015-01-01",
                "to_date": "2026-12-14",
                "starting_cash_inr": True,
                "cost_bps": 25,
            },
            "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
        ),
        (
            {
                "from_date": "2015-01-01",
                "to_date": "2026-12-14",
                "starting_cash_inr": 1_000_000.0,
                "cost_bps": 25,
            },
            "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
        ),
        (
            {
                "from_date": "2015-01-01",
                "to_date": "2026-12-14",
                "starting_cash_inr": 1_000_000,
                "cost_bps": True,
            },
            "LOCAL_ENGINE_UNSUPPORTED_COST_BPS",
        ),
        (
            {
                "from_date": "2014-12-31",
                "to_date": "2026-12-14",
                "starting_cash_inr": 1_000_000,
                "cost_bps": 25,
            },
            "LOCAL_ENGINE_UNSUPPORTED_WINDOW",
        ),
    ]
    for parameters, expected_code in bad_cases:
        with pytest.raises(job_executor.LocalEngineError) as exc_info:
            job_executor.validate_local_engine_subprocess_parameters(parameters)
        assert exc_info.value.code == expected_code
        request = {**VALID_REQUEST, "parameters": parameters}
        with pytest.raises(job_executor.LocalEngineError):
            job_executor._run_local_engine_subprocess(request)
    assert not marker.exists()
