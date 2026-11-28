"""Pydantic schemas for system and feature metrics."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class SystemMetricOut(BaseModel):
    id: int
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    disk_percent: float
    disk_used_mb: float
    net_sent_mb: float
    net_recv_mb: float
    process_count: int
    collected_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FeatureMetricOut(BaseModel):
    id: int
    feature_name: str
    request_count: int
    error_count: int
    error_rate: float
    avg_latency_ms: float
    cpu_percent: float
    memory_mb: float
    queue_depth: int
    window_seconds: float
    collected_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MetricsOverview(BaseModel):
    """Latest system snapshot plus the most recent row for each feature."""

    system: Optional[SystemMetricOut] = None
    features: list[FeatureMetricOut]
    generated_at: datetime
