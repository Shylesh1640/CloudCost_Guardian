"""Workload registry - manages all available workload modules."""

from typing import Dict, Optional

from app.monitoring.registry import registry as metrics_registry
from app.workloads.recommendation import RecommendationEngine
from app.workloads.image_processing import ImageProcessing
from app.workloads.background_jobs import BackgroundJobProcessor
from app.workloads.analytics import AnalyticsEngine
from app.workloads.notifications import NotificationService
from app.workloads.base import BaseWorkload, WorkloadMetrics


class WorkloadRegistry:
    """Registry for all workload modules."""

    def __init__(self):
        self._workloads: Dict[str, BaseWorkload] = {
            "recommendation_engine": RecommendationEngine(),
            "image_processing": ImageProcessing(),
            "background_jobs": BackgroundJobProcessor(),
            "analytics_engine": AnalyticsEngine(),
            "notifications": NotificationService(),
        }

    def get(self, name: str) -> Optional[BaseWorkload]:
        """Get a workload by name."""
        return self._workloads.get(name)

    def get_all(self) -> Dict[str, BaseWorkload]:
        """Get all workloads."""
        return self._workloads.copy()

    def get_enabled(self) -> Dict[str, BaseWorkload]:
        """Get only enabled workloads."""
        return {name: wl for name, wl in self._workloads.items() if wl.is_enabled()}

    def run(self, name: str, **kwargs) -> Optional[WorkloadMetrics]:
        """Run a specific workload and record its metrics for monitoring."""
        workload = self.get(name)
        if not workload:
            return None
        metrics = workload.run(**kwargs)
        if metrics is not None:
            metrics_registry.record(metrics)
        return metrics

    def run_all(self, **kwargs) -> Dict[str, WorkloadMetrics]:
        """Run all enabled workloads."""
        results = {}
        for name, workload in self.get_enabled().items():
            try:
                metrics = workload.run(**kwargs.get(name, {}))
            except Exception as e:
                metrics = WorkloadMetrics(
                    feature_name=name,
                    request_count=1,
                    error_rate=1.0,
                    metadata={"error": str(e)},
                )
            metrics_registry.record(metrics)
            results[name] = metrics
        return results


# Global registry instance
workload_registry = WorkloadRegistry()