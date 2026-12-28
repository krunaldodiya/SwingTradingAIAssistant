"""Run the internal Redis-backed Phase 7C-2 job worker loop."""

from __future__ import annotations

import signal
import threading
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from research_browser.job_worker import run_worker
from research_browser.jobs import JobQueueUnavailable


class Command(BaseCommand):
    help = "Process bounded research jobs from the internal Redis queue."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process at most one queued job and exit.",
        )
        parser.add_argument(
            "--poll-timeout",
            type=int,
            default=None,
            help="Queue poll timeout seconds (default from settings).",
        )
        parser.add_argument(
            "--worker-id",
            type=str,
            default="",
            help="Optional safe worker identifier for tests/diagnostics.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        stop = threading.Event()

        def _request_stop(_signum: int, _frame: Any) -> None:
            stop.set()

        previous_term = signal.getsignal(signal.SIGTERM)
        previous_int = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGTERM, _request_stop)
        signal.signal(signal.SIGINT, _request_stop)
        try:
            processed = run_worker(
                once=bool(options["once"]),
                poll_timeout=options["poll_timeout"],
                worker_id=options["worker_id"] or None,
                should_stop=stop.is_set,
            )
        except JobQueueUnavailable as exc:
            raise CommandError("Job queue unavailable.") from exc
        finally:
            signal.signal(signal.SIGTERM, previous_term)
            signal.signal(signal.SIGINT, previous_int)
        self.stdout.write(f"Processed {processed} job(s).")
