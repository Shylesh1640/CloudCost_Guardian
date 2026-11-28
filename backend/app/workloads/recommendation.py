"""Recommendation Engine workload module."""

import random
import time
from typing import List

from app.workloads.base import BaseWorkload, WorkloadMetrics


class RecommendationEngine(BaseWorkload):
    """Generates product/content recommendations with configurable workload intensity."""

    def __init__(self):
        super().__init__("recommendation_engine", "recommendation_engine_enabled")
        # Configurable via Flagsmith flags
        self._heavy_mode = False
        self._cache_enabled = False

    def _update_config(self) -> None:
        """Refresh configuration from Flagsmith."""
        self._heavy_mode = self.get_config("recommendation_heavy_mode", False)
        self._cache_enabled = self.get_config("caching_enabled", False)

    def run(self, num_recommendations: int = 10, user_id: str = None) -> WorkloadMetrics:
        """Generate recommendations and return metrics."""
        if not self.is_enabled():
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=0,
                metadata={"status": "disabled_by_flag"},
            )

        self._update_config()
        request_id = self._generate_request_id()
        user_id = user_id or f"user_{random.randint(1, 1000)}"

        start_time = time.perf_counter()
        recommendations = []
        cpu_estimate = 0.0

        try:
            if self._heavy_mode:
                # Heavy workload: complex ML-like computations
                for i in range(num_recommendations):
                    # Simulate heavy computation (e.g., matrix factorization)
                    _ = [random.random() * random.random() for _ in range(10000)]
                    recommendations.append({
                        "item_id": f"item_{random.randint(1, 10000)}",
                        "score": random.random(),
                        "reason": "collaborative_filtering",
                    })
                cpu_estimate = num_recommendations * 2.5  # Higher CPU per recommendation
            else:
                # Normal workload: simple rule-based recommendations
                for i in range(num_recommendations):
                    recommendations.append({
                        "item_id": f"item_{random.randint(1, 1000)}",
                        "score": random.random(),
                        "reason": "popularity_based",
                    })
                cpu_estimate = num_recommendations * 0.3

            # Simulate cache lookup
            if self._cache_enabled:
                time.sleep(0.001)  # Cache hit latency
                cpu_estimate *= 0.1  # Much lower CPU with caching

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
            memory_mb=50.0 + (num_recommendations * 2 if self._heavy_mode else num_recommendations * 0.5),
            request_count=1,
            latency_ms=latency_ms,
            error_rate=0.0,
            metadata={
                "request_id": request_id,
                "user_id": user_id,
                "num_recommendations": num_recommendations,
                "heavy_mode": self._heavy_mode,
                "cache_enabled": self._cache_enabled,
                "recommendations_count": len(recommendations),
            },
        )