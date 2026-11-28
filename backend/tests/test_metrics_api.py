"""API tests for the metrics endpoints."""

from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.main import app
from app.models.feature_metric import FeatureMetric
from app.models.metric_snapshot import MetricSnapshot


def _override_db(session):
    def dependency():
        yield session

    return dependency


def test_metrics_overview_returns_latest_data(db_session):
    db_session.add(
        MetricSnapshot(
            cpu_percent=12.5,
            memory_percent=40.0,
            memory_used_mb=1024.0,
            disk_percent=50.0,
            disk_used_mb=2048.0,
            net_sent_mb=1.0,
            net_recv_mb=2.0,
            process_count=100,
        )
    )
    db_session.add(
        FeatureMetric(
            feature_name="recommendation_engine",
            request_count=5,
            error_count=0,
            error_rate=0.0,
            avg_latency_ms=10.0,
            cpu_percent=20.0,
            memory_mb=50.0,
            queue_depth=0,
            window_seconds=15.0,
        )
    )
    db_session.commit()

    app.dependency_overrides[get_db] = _override_db(db_session)
    try:
        client = TestClient(app)
        response = client.get("/api/v1/metrics")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["system"]["cpu_percent"] == 12.5
    assert len(body["features"]) == 1
    assert body["features"][0]["feature_name"] == "recommendation_engine"
    assert body["generated_at"]


def test_metrics_overview_is_empty_before_collection(db_session):
    app.dependency_overrides[get_db] = _override_db(db_session)
    try:
        client = TestClient(app)
        response = client.get("/api/v1/metrics")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["system"] is None
    assert body["features"] == []
