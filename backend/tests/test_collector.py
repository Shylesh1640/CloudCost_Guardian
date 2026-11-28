"""Tests for system collection and snapshot persistence."""

from app.models.feature_metric import FeatureMetric
from app.models.metric_snapshot import MetricSnapshot
from app.monitoring.collector import collect_system_metrics, persist_snapshot
from app.monitoring.registry import FeatureWindow


def test_collect_system_metrics_returns_measured_values():
    metrics = collect_system_metrics()

    expected_keys = {
        "cpu_percent",
        "memory_percent",
        "memory_used_mb",
        "disk_percent",
        "disk_used_mb",
        "net_sent_mb",
        "net_recv_mb",
        "process_count",
    }
    assert set(metrics) == expected_keys
    assert 0.0 <= metrics["cpu_percent"] <= 100.0
    assert 0.0 <= metrics["memory_percent"] <= 100.0
    assert 0.0 <= metrics["disk_percent"] <= 100.0
    assert metrics["process_count"] > 0


def test_persist_snapshot_writes_system_and_feature_rows(db_session):
    system = collect_system_metrics()
    windows = [
        FeatureWindow(
            feature_name="image_processing",
            request_count=3,
            error_count=0,
            error_rate=0.0,
            avg_latency_ms=42.5,
            cpu_percent=12.0,
            memory_mb=64.0,
            queue_depth=0,
        )
    ]

    persist_snapshot(db_session, system, windows, window_seconds=15.0)

    assert db_session.query(MetricSnapshot).count() == 1
    feature_row = db_session.query(FeatureMetric).one()
    assert feature_row.feature_name == "image_processing"
    assert feature_row.request_count == 3
    assert feature_row.avg_latency_ms == 42.5
    assert feature_row.window_seconds == 15.0
    assert feature_row.collected_at is not None
