"""Background Job Processor workload module."""

import random
import time
from collections import deque
from typing import Optional

from app.workloads.base import BaseWorkload, WorkloadMetrics


class BackgroundJobProcessor(BaseWorkload):
    """Simulates queued background jobs with configurable processing."""

    def __init__(self):
        super().__init__("background_jobs", "background_jobs_enabled")
        self._queue: deque = deque()
        self._processing_interval = 1.0
        self._max_concurrent = 5

    def _update_config(self) -> None:
        """Refresh configuration from Flagsmith."""
        self._processing_interval = self.get_config("job_processing_interval", 1.0)
        self._max_concurrent = self.get_config("max_concurrent_jobs", 5)

    def run(
        self,
        num_jobs: int = 10,
        job_type: str = "default",
        priority: str = "normal"
    ) -> WorkloadMetrics:
        """Enqueue and process background jobs."""
        if not self.is_enabled():
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=0,
                queue_depth=len(self._queue),
                metadata={"status": "disabled_by_flag"},
            )

        self._update_config()
        request_id = self._generate_request_id()

        start_time = time.perf_counter()
        cpu_estimate = 0.0
        enqueued = 0
        processed = 0
        failed = 0

        try:
            # Enqueue jobs
            for i in range(num_jobs):
                job = {
                    "id": f"job_{self._generate_request_id()}",
                    "type": job_type,
                    "priority": priority,
                    "created_at": time.time(),
                }
                self._queue.append(job)
                enqueued += 1

            # Process jobs (simulate worker)
            queue_depth_start = len(self._queue)
            concurrent = 0

            while self._queue and concurrent < self._max_concurrent:
                job = self._queue.popleft()
                concurrent += 1

                # Simulate job processing
                if job_type == "heavy":
                    for _ in range(50000):
                        _ = random.random() ** 2
                    time.sleep(0.02)
                    cpu_estimate += 3.0
                else:
                    for _ in range(10000):
                        _ = random.random()
                    time.sleep(0.005)
                    cpu_estimate += 0.5

                # Simulate occasional failures
                if random.random() < 0.02:
                    failed += 1
                else:
                    processed += 1

                concurrent -= 1

            queue_depth_end = len(self._queue)

        except Exception as e:
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=1,
                error_rate=1.0,
                latency_ms=(time.perf_counter() - start_time) * 1000,
                queue_depth=len(self._queue),
                metadata={"error": str(e), "request_id": request_id},
            )

        latency_ms = (time.perf_counter() - start_time) * 1000
        error_rate = failed / max(enqueued, 1)

        return WorkloadMetrics(
            feature_name=self.feature_name,
            cpu_percent=min(cpu_estimate, 100.0),
            memory_mb=20.0 + (len(self._queue) * 0.5),
            request_count=1,
            latency_ms=latency_ms,
            error_rate=error_rate,
            queue_depth=len(self._queue),
            metadata={
                "request_id": request_id,
                "enqueued": enqueued,
                "processed": processed,
                "failed": failed,
                "queue_depth_start": queue_depth_start,
                "queue_depth_end": queue_depth_end,
                "job_type": job_type,
                "max_concurrent": self._max_concurrent,
            },
        )

    def get_queue_depth(self) -> int:
        """Get current queue depth."""
        return len(self._queue)