"""Periodic monitoring service.

Runs inside the FastAPI event loop as a background task. Collection itself is
synchronous (psutil + SQLAlchemy), so it is executed in a worker thread to keep
the API responsive. Collection failures are logged and retried; they never kill
the process.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

import psutil
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.monitoring.collector import collect_system_metrics, persist_snapshot
from app.monitoring.registry import registry
from app.services.flagsmith import get_flagsmith_service

logger = logging.getLogger("cloudcost.monitoring")


class MonitoringService:
    def __init__(
        self,
        interval_seconds: float,
        session_factory: Callable[[], Session] = SessionLocal,
    ) -> None:
        self.interval_seconds = max(interval_seconds, 1.0)
        self._active_interval = self.interval_seconds
        self._session_factory = session_factory
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is not None:
            return
        # Prime psutil so the first non-blocking CPU reading is meaningful.
        psutil.cpu_percent(interval=None)
        self._task = asyncio.create_task(self._run(), name="cloudcost-monitoring")
        logger.info(
            "Monitoring service started (interval=%.1fs)", self.interval_seconds
        )

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        logger.info("Monitoring service stopped")

    def _current_interval(self) -> float:
        """Flagsmith can opt into faster polling without a restart."""
        flagsmith = get_flagsmith_service()
        if flagsmith.is_enabled("high_frequency_polling_enabled", default=False):
            return min(self.interval_seconds, 5.0)
        return self.interval_seconds

    async def _run(self) -> None:
        while True:
            interval = self._current_interval()
            if interval != self._active_interval:
                logger.info(
                    "Monitoring interval changed from %.1fs to %.1fs",
                    self._active_interval,
                    interval,
                )
                self._active_interval = interval
            await asyncio.sleep(interval)
            try:
                await asyncio.to_thread(self.collect_once)
            except Exception:
                logger.exception(
                    "Monitoring collection failed; retrying next interval"
                )

    def collect_once(self) -> None:
        """Collect and persist one snapshot. Safe to call from any thread."""
        system = collect_system_metrics()
        windows, window_seconds = registry.drain()

        db = self._session_factory()
        try:
            persist_snapshot(db, system, windows, window_seconds)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

        logger.debug("Stored monitoring snapshot with %d feature rows", len(windows))
