"""SQLAlchemy domain models.

Importing the models here ensures ``Base.metadata`` is fully populated for
Alembic autogeneration and for ``Base.metadata.create_all`` in local runs.
"""

from app.models.application_feature import ApplicationFeature
from app.models.base import Base
from app.models.feature_flag_change import FeatureFlagChange
from app.models.feature_metric import FeatureMetric
from app.models.metric_snapshot import MetricSnapshot

__all__ = [
    "Base",
    "ApplicationFeature",
    "FeatureFlagChange",
    "MetricSnapshot",
    "FeatureMetric",
]
