"""Analytics Engine workload module."""

import random
import time
from typing import List, Optional

from app.workloads.base import BaseWorkload, WorkloadMetrics


class AnalyticsEngine(BaseWorkload):
    """Simulates analytics calculations with configurable complexity."""

    def __init__(self):
        super().__init__("analytics_engine", "analytics_engine_enabled")
        self._complexity = "standard"
        self._sampling_rate = 1.0

    def _update_config(self) -> None:
        """Refresh configuration from Flagsmith."""
        self._complexity = self.get_config("analytics_complexity", "standard")
        self._sampling_rate = self.get_config("analytics_sampling_rate", 1.0)

    def run(
        self,
        num_events: int = 1000,
        dimensions: Optional[List[str]] = None,
        metrics: Optional[List[str]] = None
    ) -> WorkloadMetrics:
        """Run analytics computations and return metrics."""
        if not self.is_enabled():
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=0,
                metadata={"status": "disabled_by_flag"},
            )

        self._update_config()
        request_id = self._generate_request_id()
        dimensions = dimensions or ["country", "device", "channel"]
        metrics = metrics or ["count", "sum", "avg", "percentile_95"]

        start_time = time.perf_counter()
        cpu_estimate = 0.0
        memory_estimate = 50.0
        computed = 0

        try:
            # Apply sampling
            effective_events = int(num_events * self._sampling_rate)
            memory_estimate += effective_events * 0.01  # ~10KB per event

            if self._complexity == "high":
                # High complexity: multiple aggregations, percentiles, joins
                for event_idx in range(effective_events):
                    # Simulate complex aggregation
                    for dim in dimensions:
                        for metric in metrics:
                            _ = [random.random() for _ in range(100)]
                            if metric == "percentile_95":
                                sorted_vals = sorted([random.random() for _ in range(1000)])
                                _ = sorted_vals[950]
                    cpu_estimate += 0.02
                    computed += 1
            else:
                # Standard complexity: basic aggregations
                for event_idx in range(effective_events):
                    for dim in dimensions:
                        for metric in metrics:
                            _ = random.random() * random.random()
                    cpu_estimate += 0.002
                    computed += 1

        except Exception as e:
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=1,
                error_rate=1.0,
                latency_ms=(time.perf_counter() - start_time) * 1000,
                metadata={"error": str(e), "request_id": request_id},
            )

        latency_ms = (time.perf_counter() - start_time) * 1000

        return WorkloadMetrics(
            feature_name=self.feature_name,
            cpu_percent=min(cpu_estimate, 100.0),
            memory_mb=memory_estimate,
            request_count=1,
            latency_ms=latency_ms,
            error_rate=0.0,
            metadata={
                "request_id": request_id,
                "num_events": num_events,
                "effective_events": effective_events,
                "dimensions": dimensions,
                "metrics": metrics,
                "complexity": self._complexity,
                "sampling_rate": self._sampling_rate,
                "computed": computed,
            },
        )