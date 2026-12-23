"""Background scheduler for daily summaries and booking reminders."""

import os
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

import features

_scheduler = None


async def run_due_jobs() -> dict:
    """Run all due background jobs. Errors are logged and do not stop the loop."""
    report = {"daily_summaries": [], "booking_reminders": [], "errors": []}
    try:
        report["daily_summaries"] = await features.run_daily_summaries()
    except Exception as error:  # noqa: BLE001
        print(f"daily summaries job error: {type(error).__name__}")
        report["errors"].append("daily_summaries")
    try:
        report["booking_reminders"] = await features.run_booking_reminders()
    except Exception as error:  # noqa: BLE001
        print(f"booking reminders job error: {type(error).__name__}")
        report["errors"].append("booking_reminders")
    return report


def start_scheduler():
    global _scheduler
    if os.getenv("SCHEDULER_ENABLED", "true").lower() in ("0", "false", "no"):
        return None
    if _scheduler is not None and _scheduler.running:
        return _scheduler
    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.add_job(
        run_due_jobs,
        "interval",
        seconds=60,
        id="duka_due_jobs",
        replace_existing=True,
        next_run_time=datetime.now(timezone.utc),
    )
    _scheduler.start()
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None
