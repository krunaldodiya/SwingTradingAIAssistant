"""Import-safe console bootstrap for the fundamentals command."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    """Load the fundamentals CLI only inside the sanitized boundary."""

    try:
        from ..fundamentals.cli import main as run  # noqa: PLC0415

        return run(argv)
    except Exception:
        sys.stderr.write("internal_error\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
