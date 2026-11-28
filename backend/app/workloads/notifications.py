"""Notification Service workload module."""

import random
import time
from typing import List, Optional

from app.workloads.base import BaseWorkload, WorkloadMetrics


class NotificationService(BaseWorkload):
    """Simulates notification delivery workloads."""

    def __init__(self):
        super().__init__("notifications", "notifications_enabled")
        self._batch_enabled = False
        self._delivery_channels: List[str] = ["email", "push", "sms"]

    def _update_config(self) -> None:
        """Refresh configuration from Flagsmith."""
        self._batch_enabled = self.get_config("notification_batching_enabled", False)
        channels = self.get_config("notification_channels", "email,push,sms")
        if isinstance(channels, str):
            self._delivery_channels = [c.strip() for c in channels.split(",")]

    def run(
        self,
        num_notifications: int = 50,
        channels: Optional[List[str]] = None,
        priority: str = "normal"
    ) -> WorkloadMetrics:
        """Send notifications and return metrics."""
        if not self.is_enabled():
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=0,
                metadata={"status": "disabled_by_flag"},
            )

        self._update_config()
        request_id = self._generate_request_id()
        channels = channels or self._delivery_channels

        start_time = time.perf_counter()
        cpu_estimate = 0.0
        memory_estimate = 10.0
        sent = 0
        failed = 0

        try:
            for i in range(num_notifications):
                for channel in channels:
                    # Simulate notification delivery
                    if channel == "email":
                        # Email: template rendering + SMTP
                        _ = " ".join([f"word{random.randint(1, 100)}" for _ in range(200)])
                        time.sleep(0.005)
                        cpu_estimate += 0.2
                    elif channel == "push":
                        # Push: JSON payload + APNs/FCM
                        _ = {"title": "Test", "body": "Message", "data": {k: random.random() for k in range(10)}}
                        time.sleep(0.002)
                        cpu_estimate += 0.1
                    elif channel == "sms":
                        # SMS: provider API call
                        time.sleep(0.01)
                        cpu_estimate += 0.3

                    # Simulate delivery success/failure
                    if random.random() < 0.01:
                        failed += 1
                    else:
                        sent += 1

                # Batch processing optimization
                if self._batch_enabled and i % 10 == 0:
                    time.sleep(0.001)  # Batch overhead
                    cpu_estimate *= 0.7  # 30% CPU reduction from batching

                memory_estimate += 0.1  # Per-notification memory

        except Exception as e:
            return WorkloadMetrics(
                feature_name=self.feature_name,
                request_count=1,
                error_rate=1.0,
                latency_ms=(time.perf_counter() - start_time) * 1000,
                metadata={"error": str(e), "request_id": request_id},
            )

        latency_ms = (time.perf_counter() - start_time) * 1000
        error_rate = failed / max(sent + failed, 1)

        return WorkloadMetrics(
            feature_name=self.feature_name,
            cpu_percent=min(cpu_estimate, 100.0),
            memory_mb=memory_estimate,
            request_count=1,
            latency_ms=latency_ms,
            error_rate=error_rate,
            metadata={
                "request_id": request_id,
                "num_notifications": num_notifications,
                "channels": channels,
                "sent": sent,
                "failed": failed,
                "priority": priority,
                "batching_enabled": self._batch_enabled,
            },
        )