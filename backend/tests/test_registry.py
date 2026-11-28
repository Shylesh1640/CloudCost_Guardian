"""Tests for the feature metrics registry and workload recording integration."""

import pytest

from app.monitoring.registry import FeatureMetricsRegistry, registry
from app.workloads.base import WorkloadMetrics
from app.workloads.registry import workload_registry


def test_registry_accumulates_and_drains():
    reg = FeatureMetricsRegistry()

    reg.record(
        WorkloadMetrics(
            feature_name="recommendation_engine",
            cpu_percent=10.0,
            memory_mb=5.0,
            request_count=2,
            latency_ms=100.0,
            error_rate=0.5,
        )
    )
    reg.record(
        WorkloadMetrics(
            feature_name="recommendation_engine",
            cpu_percent=20.0,
            memory_mb=7.0,
            request_count=1,
            latency_ms=50.0,
            error_rate=0.0,
        )
    )

    windows, window_seconds = reg.drain()

    assert window_seconds >= 0
    assert len(windows) == 1
    window = windows[0]
    assert window.feature_name == "recommendation_engine"
    assert window.request_count == 3
    assert window.error_count == 1
    assert window.error_rate == pytest.approx(1 / 3)
    assert window.avg_latency_ms == pytest.approx(50.0)
    assert window.cpu_percent == pytest.approx(15.0)
    assert window.memory_mb == pytest.approx(7.0)

    # A second drain without new activity must report zero requests.
    windows_again, _ = reg.drain()
    assert windows_again[0].request_count == 0
    assert windows_again[0].avg_latency_ms == 0


def test_workload_execution_is_recorded():
    registry.reset()
    metrics = workload_registry.run("recommendation_engine", num_recommendations=1)
    assert metrics is not None

    windows, _ = registry.drain()
    matching = [w for w in windows if w.feature_name == "recommendation_engine"]
    assert len(matching) == 1
    assert matching[0].request_count == 1
