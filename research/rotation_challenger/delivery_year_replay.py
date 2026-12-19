"""Run the independent calendar years with or without a second research trial."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_rebound as rebound
import delivery_year_reports as reports


def main(repo, *, include_rebound=False):
    original = rebound.peer.trial

    def evaluate(args, prepared, ranks):
        reports.run(args, prepared, ranks)
        if include_rebound:
            return original(args, prepared, ranks)
        return []

    if include_rebound:
        with patch.object(rebound.peer, "trial", evaluate):
            rebound.main(repo)
        return
    framework = reports.framework
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "scratch.json"),
        patch.object(framework, "experiment", evaluate),
    ):
        framework.main(repo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    parser.add_argument("--include-rebound", action="store_true")
    args = parser.parse_args()
    main(args.original_repo, include_rebound=args.include_rebound)
