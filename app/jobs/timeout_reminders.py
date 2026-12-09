"""Timeout reminder job.

Run it from cron / a scheduled task every few minutes::

    python -m app.jobs.timeout_reminders --once

It is idempotent, so overlapping runs cannot double-notify (the marker columns
are updated in the same transaction as the notification).
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from app.core.clock import SystemClock
from app.core.config import Settings
from app.core.db import get_session_factory
from app.core.notify import HttpNotifier, InMemoryNotifier
from app.services.reminders import scan_reminders


def run_once() -> dict:
    settings = Settings.load()
    notifier = (
        HttpNotifier(settings.notify_base_url)
        if settings.notify_base_url
        else InMemoryNotifier()
    )
    factory = get_session_factory()
    with factory() as session:
        result = scan_reminders(
            session,
            clock=SystemClock(),
            notifier=notifier,
            remind_after_hours=settings.remind_after_hours,
            escalate_after_hours=settings.escalate_after_hours,
        )
        session.commit()
    return {**result, "notifications": len(getattr(notifier, "calls", []))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sales approval timeout scan")
    parser.add_argument("--once", action="store_true", help="scan once and exit")
    parser.add_argument("--interval", type=int, default=300, help="seconds between scans")
    args = parser.parse_args(argv)

    if args.once:
        print(json.dumps(run_once(), default=str, ensure_ascii=False))
        return 0

    while True:
        try:
            print(json.dumps(run_once(), default=str, ensure_ascii=False), flush=True)
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print("scan failed: " + repr(exc), file=sys.stderr, flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
