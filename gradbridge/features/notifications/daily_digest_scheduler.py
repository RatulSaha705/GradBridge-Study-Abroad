"""Runs the daily scholarship deadline digest on a background loop.

Opts in via NOTIFICATION_SCHEDULER_ENABLED=1 (default off). On each tick it
sends pending digests to all opted-in students, then sleeps until the next
day at the configured time. A failed send leaves alerts undelivered so they
are retried on the next run.
"""

import os
import threading
import time
from datetime import datetime, timedelta

from .brevo_digest import send_digest_for_today


def _next_run_time(hour: int, minute: int) -> datetime:
    now = datetime.utcnow()
    run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if run <= now:
        run += timedelta(days=1)
    return run


def _loop(hour: int, minute: int) -> None:
    while True:
        try:
            send_digest_for_today()
        except Exception:  # noqa: BLE001 - scheduler must keep running
            pass
        next_run = _next_run_time(hour, minute)
        time.sleep((next_run - datetime.utcnow()).total_seconds())


def start(hour: int = 9, minute: int = 0) -> threading.Thread | None:
    """Start the digest scheduler in a daemon thread.

    Returns the thread, or None if the scheduler is disabled via
    NOTIFICATION_SCHEDULER_ENABLED.
    """
    if os.getenv("NOTIFICATION_SCHEDULER_ENABLED", "").lower() not in ("1", "true", "yes"):
        return None
    thread = threading.Thread(target=_loop, args=(hour, minute), daemon=True)
    thread.start()
    return thread
