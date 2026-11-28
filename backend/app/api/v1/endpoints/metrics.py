"""Metrics API endpoints (v1).

Exposes the latest system snapshot, per-feature metrics, and historical series
stored by the monitoring engine.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.feature_metric import FeatureMetric
from app.models.metric_snapshot import MetricSnapshot
from app.schemas.metric import FeatureMetricOut, MetricsOverview, SystemMetricOut

router = APIRouter()


@router.get("", response_model=MetricsOverview, tags=["metrics"])
def get_metrics(db: Session = Depends(get_db)) -> MetricsOverview:
    """Return the latest system snapshot and the latest row per feature."""
    system = (
        db.query(MetricSnapshot)
        .order_by(MetricSnapshot.collected_at.desc(), MetricSnapshot.id.desc())
        .first()
    )

    feature_names = [
        row[0] for row in db.query(FeatureMetric.feature_name).distinct().all()
    ]
    features: list[FeatureMetric] = []
    for name in feature_names:
        latest = (
            db.query(FeatureMetric)
            .filter(FeatureMetric.feature_name == name)
            .order_by(FeatureMetric.collected_at.desc(), FeatureMetric.id.desc())
            .first()
        )
        if latest is not None:
            features.append(latest)

    return MetricsOverview(
        system=SystemMetricOut.model_validate(system) if system else None,
        features=[FeatureMetricOut.model_validate(feature) for feature in features],
        generated_at=datetime.now(timezone.utc),
    )


@router.get("/history", response_model=list[SystemMetricOut], tags=["metrics"])
def get_system_history(
    minutes: int = Query(60, ge=1, le=10080, description="Look-back window in minutes"),
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
) -> list[MetricSnapshot]:
    """Return system metric samples for the requested look-back window."""
    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return (
        db.query(MetricSnapshot)
        .filter(MetricSnapshot.collected_at >= since)
        .order_by(MetricSnapshot.collected_at.asc(), MetricSnapshot.id.asc())
        .limit(limit)
        .all()
    )


@router.get("/features", response_model=list[FeatureMetricOut], tags=["metrics"])
def get_feature_metrics(
    feature_name: str | None = Query(default=None),
    minutes: int = Query(60, ge=1, le=10080, description="Look-back window in minutes"),
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
) -> list[FeatureMetric]:
    """Return feature metric samples, optionally filtered by feature name."""
    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    query = db.query(FeatureMetric).filter(FeatureMetric.collected_at >= since)
    if feature_name:
        query = query.filter(FeatureMetric.feature_name == feature_name)
    return (
        query.order_by(FeatureMetric.collected_at.asc(), FeatureMetric.id.asc())
        .limit(limit)
        .all()
    )
