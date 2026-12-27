#!/usr/bin/env python3
"""Django management entrypoint for the Phase 7 private research browser."""

from __future__ import annotations

import os
import sys

from django.core.management import execute_from_command_line


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "swing_web.settings")
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
