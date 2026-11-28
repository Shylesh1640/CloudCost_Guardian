"""Metric collection and persistence helpers.

System metrics come from ``psutil`` and are measured directly. Feature metrics
come from the in-memory registry, which is fed by real workload executions.
"""

from __future__ import annotations

import os
from typing import Any

import psutil
from sqlalchemy.orm import Session

from app.models.feature_metric import FeatureMetric
from app.models.metric_snapshot import MetricSnapshot
from app.monitoring.registry import FeatureWindow


def _to_mb(value: int) -> float:
    return round(value / (1024 * 1024), 2)


def collect_system_metrics() -> dict[str, Any]:
    """Collect a single measured system resource sample."""
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    network = psutil.net_io_counters()

    return {
        "cpu_percent": round(float(psutil.cpu_percent(interval=None)), 2),
        "memory_percent": round(float(memory.percent), 2),
        "memory_used_mb": _to_mb(memory.used),
        "disk_percent": round(float(disk.percent), 2),
        "disk_used_mb": _to_mb(disk.used),
        "net_sent_mb": _to_mb(network.bytes_sent),
        "net_recv_mb": _to_mb(network.bytes_recv),
        "process_count": len(psutil.pids()),
    }


def build_system_snapshot(metrics: dict[str, Any]) -> MetricSnapshot:
    return MetricSnapshot(**metrics)


def build_feature_metrics(
    windows: list[FeatureWindow], window_seconds: float
) -> list[FeatureMetric]:
    return [
        FeatureMetric(
            feature_name=window.feature_name,
            request_count=window.request_count,
            error_count=window.error_count,
            error_rate=round(window.error_rate, 4),
            avg_latency_ms=round(window.avg_latency_ms, 2),
            cpu_percent=round(window.cpu_percent, 2),
            memory_mb=round(window.memory_mb, 2),
            queue_depth=window.queue_depth,
            window_seconds=round(window_seconds, 2),
        )
        for window in windows
    ]


def persist_snapshot(
    db: Session,
    system: dict[str, Any],
    windows: list[FeatureWindow],
    window_seconds: float,
) -> None:
    """Persist one system snapshot and its feature-window metrics atomically."""
    db.add(build_system_snapshot(system))
    db.add_all(build_feature_metrics(windows, window_seconds))
    db.commit()
