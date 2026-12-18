import json
import subprocess
from datetime import date
from pathlib import Path

import delivery_session_runner as runner
import pytest


def test_missing_origin_never_bootstraps(tmp_path):
    with pytest.raises(ValueError, match="environment"):
        runner.report(tmp_path, date(2026, 12, 18), morning=False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("stage", ["morning", "evening"])
def test_private_projection_retry(tmp_path, stage):
    script = (
        Path(__file__).resolve().parents[2] / "scripts/daily_delivery_simulation.sh"
    )
    output = tmp_path / "daily-scan"
    output.mkdir()
    python = tmp_path / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("""#!/bin/sh
printf '{"status":"TEST_ONLY"}'
""")
    python.chmod(0o700)

    def run(mode):
        return subprocess.run(  # noqa: S603 - repository script and isolated test fixture
            [
                "/bin/bash",
                str(script),
                str(tmp_path),
                "2026-12-18",
                stage,
                mode,
                str(tmp_path),
            ],
            check=False,
        ).returncode

    report = output / f"rank-first-simulation-{stage}-2026-12-18.json"
    assert run("project") == 0
    assert report.stat().st_mode & 0o077 == 0
    assert json.loads(report.read_bytes())["status"] == "TEST_ONLY"
    assert run("invalidate") == 0
    assert json.loads(report.read_bytes())["status"] == "BLOCKED"
    assert run("project") == 0
    python.write_text("#!/bin/sh\necho partial\nexit 1\n")
    assert run("project") != 0
    assert json.loads(report.read_bytes())["purchase_count"] is None
    assert list(output.iterdir()) == [report]
