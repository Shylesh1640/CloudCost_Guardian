"""Thread-safe in-memory aggregation of feature-level workload metrics.

Workload executions record a :class:`WorkloadMetrics` object here. The
monitoring service periodically *drains* the accumulated counters, turning them
into per-window feature metrics that can be persisted to PostgreSQL.

Using a registry avoids writing a database row for every workload execution
while still keeping the measurements tied to real runs.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from app.workloads.base import WorkloadMetrics


@dataclass
class _Counters:
    requests: int = 0
    errors: int = 0
    latency_total_ms: float = 0.0
    cpu_percent_total: float = 0.0
    cpu_samples: int = 0
    memory_mb: float = 0.0
    queue_depth: int = 0
    last_run_at: Optional[datetime] = None


@dataclass
class FeatureWindow:
    """Aggregated metrics for one feature over a collection window."""

    feature_name: str
    request_count: int
    error_count: int
    error_rate: float
    avg_latency_ms: float
    cpu_percent: float
    memory_mb: float
    queue_depth: int


class FeatureMetricsRegistry:
    """Accumulates workload results and exposes per-window deltas."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._totals: dict[str, _Counters] = {}
        self._baseline: dict[str, _Counters] = {}
        self._last_drain = datetime.now(timezone.utc)

    def record(self, metrics: WorkloadMetrics) -> None:
        """Record the result of a single workload execution."""
        with self._lock:
            counters = self._totals.setdefault(metrics.feature_name, _Counters())
            counters.requests += metrics.request_count
            if metrics.request_count > 0:
                counters.errors += round(metrics.error_rate * metrics.request_count)
                counters.latency_total_ms += metrics.latency_ms
            counters.cpu_percent_total += metrics.cpu_percent
            counters.cpu_samples += 1
            counters.memory_mb = metrics.memory_mb
            counters.queue_depth = metrics.queue_depth
            counters.last_run_at = datetime.now(timezone.utc)

    def drain(self) -> tuple[list[FeatureWindow], float]:
        """Return deltas since the previous drain and advance the baseline.

        Returns a tuple of ``(windows, window_seconds)``. Features that have
        never executed are omitted.
        """
        with self._lock:
            now = datetime.now(timezone.utc)
            window_seconds = max((now - self._last_drain).total_seconds(), 0.0)
            windows: list[FeatureWindow] = []

            for name, totals in self._totals.items():
                base = self._baseline.get(name, _Counters())
                requests = totals.requests - base.requests
                errors = totals.errors - base.errors
                latency_delta = totals.latency_total_ms - base.latency_total_ms
                cpu_delta = totals.cpu_percent_total - base.cpu_percent_total
                cpu_samples = totals.cpu_samples - base.cpu_samples

                windows.append(
                    FeatureWindow(
                        feature_name=name,
                        request_count=max(requests, 0),
                        error_count=max(errors, 0),
                        error_rate=(errors / requests) if requests > 0 else 0.0,
                        avg_latency_ms=(latency_delta / requests) if requests > 0 else 0.0,
                        cpu_percent=(cpu_delta / cpu_samples) if cpu_samples > 0 else 0.0,
                        memory_mb=totals.memory_mb,
                        queue_depth=totals.queue_depth,
                    )
                )

            self._baseline = {
                name: _Counters(**vars(counters)) for name, counters in self._totals.items()
            }
            self._last_drain = now
            return windows, window_seconds

    def reset(self) -> None:
        """Clear all accumulated state (used by tests)."""
        with self._lock:
            self._totals.clear()
            self._baseline.clear()
            self._last_drain = datetime.now(timezone.utc)


# Process-wide registry shared by the workloads and the monitoring service.
registry = FeatureMetricsRegistry()
