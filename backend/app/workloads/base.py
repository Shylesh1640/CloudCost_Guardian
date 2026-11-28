"""Base workload class and common utilities."""

import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Optional

from app.services.flagsmith import get_flagsmith_service


@dataclass
class WorkloadMetrics:
    """Metrics collected during workload execution."""

    feature_name: str
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    request_count: int = 0
    latency_ms: float = 0.0
    error_rate: float = 0.0
    queue_depth: int = 0
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class BaseWorkload(ABC):
    """Base class for all workload modules."""

    def __init__(self, feature_name: str, flag_key: str):
        self.feature_name = feature_name
        self.flag_key = flag_key
        self._flagsmith = get_flagsmith_service()

    def is_enabled(self) -> bool:
        """Check if this workload is enabled via feature flag."""
        return self._flagsmith.is_enabled(self.flag_key, default=True)

    def get_config(self, key: str, default: Any = None) -> Any:
        """Get a configuration value from Flagsmith.

        Flagsmith stores floats as strings (it only has string/integer/boolean
        value types), so coerce to the type implied by ``default``. This keeps
        workload configuration typed without leaking SDK details into modules.
        """
        value = self._flagsmith.get_value(key, default)
        if value is None:
            return default
        if isinstance(default, bool) and isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(default, int) and not isinstance(default, bool) and isinstance(value, str):
            try:
                return int(float(value))
            except ValueError:
                return default
        if isinstance(default, float) and isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return default
        return value

    @abstractmethod
    def run(self, **kwargs) -> WorkloadMetrics:
        """Execute the workload and return metrics."""
        pass

    def _measure_time(self, func, *args, **kwargs) -> tuple[Any, float]:
        """Measure execution time of a function."""
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed_ms = (time.perf_counter() - start) * 1000
        return result, elapsed_ms

    def _generate_request_id(self) -> str:
        """Generate a unique request ID."""
        return str(uuid.uuid4())[:8]