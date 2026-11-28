"""Cost calculation utilities for CloudCost Guardian Phase 4.

Re-exports and thin wrappers around ``app.services.cost_engine.pricing``
so that the rest of the application can depend on a stable import path.
"""

from __future__ import annotations

from decimal import Decimal

from app.services.cost_engine.pricing import (
    calculate_costs,
    aggregate_costs,
    CPU_RATE_PER_CORE_HOUR,
    MEMORY_RATE_PER_GB_HOUR,
    STORAGE_RATE_PER_GB_HOUR,
    NETWORK_RATE_PER_GB,
    REQUEST_RATE_PER_1000,
    DEFAULT_CURRENCY,
    _rate,
)


__all__ = [
    "calculate_costs",
    "aggregate_costs",
    "CPU_RATE_PER_CORE_HOUR",
    "MEMORY_RATE_PER_GB_HOUR",
    "STORAGE_RATE_PER_GB_HOUR",
    "NETWORK_RATE_PER_GB",
    "REQUEST_RATE_PER_1000",
    "DEFAULT_CURRENCY",
    "calculate_snapshot_cost",
    "aggregate_snapshot_costs",
]


def calculate_snapshot_cost(
    cpu_percent: float,
    memory_mb: float,
    request_count: int,
    window_seconds: float,
    currency: str = DEFAULT_CURRENCY,
) -> Dict[str, any]:
    """Thin wrapper that accepts native Python types and returns plain Python types.

    This is the function intended for use in API endpoints and the recommendation
    engine so that Decimal arithmetic does not leak into JSON serialization.
    """
    from decimal import Decimal as _D

    result = calculate_costs(
        cpu_percent=_D(str(cpu_percent)),
        memory_mb=_D(str(memory_mb)),
        request_count=request_count,
        window_seconds=_D(str(window_seconds)),
        currency=currency,
    )
    # Convert Decimal values to float/int for JSON-serialisable output
    out: Dict[str, any] = {
        "cpu_cost": float(result["cpu_cost"]),
        "memory_cost": float(result["memory_cost"]),
        "storage_cost": float(result["storage_cost"]),
        "network_cost": float(result["network_cost"]),
        "request_cost": float(result["request_cost"]),
        "total_cost": float(result["total_cost"]),
        "currency": result["currency"],
    }
    return out


def aggregate_snapshot_costs(
    cost_dicts: list[Dict[str, any]],
) -> Dict[str, any]:
    """Aggregate a list of per-snapshot cost dicts into a single dict."""
    from decimal import Decimal as _D

    # Convert any float/int values back to Decimal for aggregation
    dec_costs: list[Dict[_D, _D]] = []
    for cd in cost_dicts:
        dec = {
            "cpu_cost": _D(str(cd.get("cpu_cost", 0))),
            "memory_cost": _D(str(cd.get("memory_cost", 0))),
            "storage_cost": _D(str(cd.get("storage_cost", 0))),
            "network_cost": _D(str(cd.get("network_cost", 0))),
            "request_cost": _D(str(cd.get("request_cost", 0))),
            "total_cost": _D(str(cd.get("total_cost", 0))),
            "currency": cd.get("currency", DEFAULT_CURRENCY),
        }
        dec_costs.append(dec)

    total = aggregate_costs(dec_costs)
    # Convert back to Python types
    out: Dict[str, any] = {
        "cpu_cost": float(total["cpu_cost"]),
        "memory_cost": float(total["memory_cost"]),
        "storage_cost": float(total["storage_cost"]),
        "network_cost": float(total["network_cost"]),
        "request_cost": float(total["request_cost"]),
        "total_cost": float(total["total_cost"]),
        "currency": total["currency"],
    }
    return out