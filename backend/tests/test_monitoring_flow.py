"""End-to-end Phase 1 flow: workload -> registry -> collector -> PostgreSQL tables.

Uses an isolated SQLite database so the full monitoring loop can be exercised
without a running PostgreSQL instance.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base
from app.models.feature_metric import FeatureMetric
from app.models.metric_snapshot import MetricSnapshot
from app.monitoring.registry import registry
from app.monitoring.service import MonitoringService
from app.workloads.registry import workload_registry


def test_workload_to_database_monitoring_flow():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    registry.reset()
    workload_registry.run("analytics_engine", num_events=25)
    workload_registry.run("notifications", num_notifications=5)

    service = MonitoringService(interval_seconds=1, session_factory=session_factory)
    service.collect_once()

    session = session_factory()
    try:
        assert session.query(MetricSnapshot).count() == 1
        features = {row.feature_name for row in session.query(FeatureMetric).all()}
        assert {"analytics_engine", "notifications"} <= features

        analytics = (
            session.query(FeatureMetric)
            .filter(FeatureMetric.feature_name == "analytics_engine")
            .one()
        )
        assert analytics.request_count == 1
        assert analytics.avg_latency_ms >= 0
    finally:
        session.close()
        engine.dispose()
