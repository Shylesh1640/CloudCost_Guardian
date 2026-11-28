"""Image Processing workload module."""

import random
import time
from typing import Optional

from app.workloads.base import BaseWorkload, WorkloadMetrics


class ImageProcessing(BaseWorkload):
    """Simulates image-processing workloads with configurable intensity."""

    def __init__(self):
        super().__init__("image_processing", "image_processing_enabled")
        self._lightweight_mode = False
        self._batch_size = 1

    def _update_config(self) -> None:
        """Refresh configuration from Flagsmith."""
        self._lightweight_mode = self.get_config("lightweight_processing_enabled", False)
        self._batch_size = self.get_config("image_batch_size", 1)

    def run(
        self,
        num_images: int = 5,
        image_size_mb: float = 2.0,
        operations: Optional[list] = None
    ) -> WorkloadMetrics:
        """Process images and return metrics."""
        if not self.is_enabled():
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=0,
                metadata={"status": "disabled_by_flag"},
            )

        self._update_config()
        request_id = self._generate_request_id()
        operations = operations or ["resize", "compress", "filter"]

        start_time = time.perf_counter()
        cpu_estimate = 0.0
        memory_estimate = 0.0
        processed = 0

        try:
            for i in range(num_images):
                # Simulate image loading
                memory_estimate += image_size_mb

                if self._lightweight_mode:
                    # Lightweight: only essential operations, lower quality
                    ops_to_run = ["resize"]
                    time.sleep(0.01)  # Fast processing
                    cpu_estimate += 1.0
                else:
                    # Full processing pipeline
                    ops_to_run = operations
                    # Simulate CPU-intensive operations
                    for _ in range(100000):
                        _ = random.random() ** 2
                    time.sleep(0.05)  # Processing time
                    cpu_estimate += 5.0

                processed += 1

                # Simulate memory release after processing
                if i % self._batch_size == 0:
                    memory_estimate *= 0.5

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
                "num_images": num_images,
                "processed": processed,
                "image_size_mb": image_size_mb,
                "lightweight_mode": self._lightweight_mode,
                "operations": ops_to_run if 'ops_to_run' in locals() else operations,
            },
        )