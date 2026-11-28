"""Configurable simulated cloud-equivalent pricing for CloudCost Guardian.

All rates are in USD and configured via environment variables . Defaults are
illustrative examples — do not use for actual cloud billing.

Formula conventions (all simulated):
  CPU cost = cpu_core_hours * CPU_RATE_PER_CORE_HOUR
  Memory cost = memory_gb_hours * MEMORY_RATE_PER_GB_HOUR
  Storage cost = storage_gb_hours * STORAGE_RATE_PER_GB_HOUR
  Network cost = transferred_gb * NETWORK_RATE_PER_GB
  Request cost = request_count * REQUEST_RATE_PER_1000
  Total cost = sum of applicable resource costs (no double-counting).

Currency defaults to USD.  Rates should be tuned to produce reasonable
simulated numbers for the demo workloads.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from app.core.config import settings


# ---------------------------------------------------------------------------
# Currency
# ---------------------------------------------------------------------------

DEFAULT_CURRENCY: str = getattr(settings, "COST_CURRENCY", "USD")


# ---------------------------------------------------------------------------
# Configurable rates (USD) — override via environment variables:
#
#   CPU_RATE_PER_CORE_HOUR
#   MEMORY_RATE_PER_GB_HOUR
#   STORAGE_RATE_PER_GB_HOUR
#   NETWORK_RATE_PER_GB
#   REQUEST_RATE_PER_1000
#
# Rates are read as *Decimal* strings from the settings layer so that
# floating-point surprise is minimised.
# ---------------------------------------------------------------------------

def _rate(name: str, default: str) -> Decimal:
    """Read a Decimal rate from settings; fall back to os.environ."""
    try:
        val = getattr(settings, name, default)
        if val is None:
            import os
            val = os.environ.get(name, default)
        return Decimal(str(val))
    except Exception:  # noqa: BLE001
        return Decimal(str(default))


CPU_RATE_PER_CORE_HOUR: Decimal = _rate(
    "CPU_RATE_PER_CORE_HOUR", "0.05"
)  # per vCPU-hour
MEMORY_RATE_PER_GB_HOUR: Decimal = _rate(
    "MEMORY_RATE_PER_GB_HOUR", "0.02"
)  # per GB-hour
STORAGE_RATE_PER_GB_HOUR: Decimal = _rate(
    "STORAGE_RATE_PER_GB_HOUR", "0.01"
)  # per GB-hour (flat)
NETWORK_RATE_PER_GB: Decimal = _rate(
    "NETWORK_RATE_PER_GB", "0.10"
)  # per GB transferred
REQUEST_RATE_PER_1000: Decimal = _rate(
    "REQUEST_RATE_PER_1000", "0.01"
)  # per 1000 requests


# ---------------------------------------------------------------------------
# Helper: convert FeatureMetric fields into core-hours / GB-hours
# ---------------------------------------------------------------------------

def cpu_percent_to_core_hours(
    cpu_percent: Decimal,
    window_seconds: Decimal,
) -> Decimal:
    """Convert a CPU-% reading over a window into core-hours.

    Assumption: 100% = 1 vCPU for the full window.
    core-hours = (cpu_percent / 100) * (window_seconds / 3600)
    """
    if window_seconds <= 0:
        return Decimal("0")
    return (cpu_percent / 100) * (window_seconds / Decimal("3600"))


def memory_mb_to_gb_hours(
    memory_mb: Decimal,
    window_seconds: Decimal,
) -> Decimal:
    """Convert memory MB-reading into GB-hours.

    Assumption: the reported memory_mb is the average over the window.
    """
    memory_gb = memory_mb / Decimal("1024")
    if window_seconds <= 0:
        return Decimal("0")
    return memory_gb * (window_seconds / Decimal("3600"))


def request_count_to_thousand_requests(
    request_count: int,
) -> Decimal:
    """Convert a raw request count into units of 1000 requests."""
    if request_count <= 0:
        return Decimal("0")
    return Decimal(str(request_count)) / Decimal("1000")


# ---------------------------------------------------------------------------
# Core cost calculation
# ---------------------------------------------------------------------------

def calculate_costs(
    cpu_percent: Decimal,
    memory_mb: Decimal,
    request_count: int,
    window_seconds: Decimal,
    *,
    cpu_rate: Optional[Decimal] = None,
    memory_rate: Optional[Decimal] = None,
    storage_rate: Optional[Decimal] = None,
    network_rate: Optional[Decimal] = None,
    request_rate: Optional[Decimal] = None,
    currency: str = DEFAULT_CURRENCY,
) -> Dict[str, Decimal]:
    """Calculate simulated cost breakdown for a single metric snapshot.

    Returns a dict with Decimal values keyed by resource type.
    """
    cpu_rate = cpu_rate or CPU_RATE_PER_CORE_HOUR
    memory_rate = memory_rate or MEMORY_RATE_PER_GB_HOUR
    storage_rate = storage_rate or STORAGE_RATE_PER_GB_HOUR
    network_rate = network_rate or NETWORK_RATE_PER_GB
    request_rate = request_rate or REQUEST_RATE_PER_1000

    core_hours = cpu_percent_to_core_hours(cpu_percent, window_seconds)
    gb_hours = memory_mb_to_gb_hours(memory_mb, window_seconds)
    thousand_reqs = request_count_to_thousand_requests(request_count)

    cpu_cost = (core_hours * cpu_rate).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    memory_cost = (gb_hours * memory_rate).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    # Storage is a flat rate per GB-hour of *observed* metric snapshot; we
    # approximate using the snapshot's memory as a proxy for resident storage.
    storage_cost = (gb_hours * storage_rate).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    network_cost = Decimal("0")  # network not directly in FeatureMetric; set 0
    request_cost = (thousand_reqs * request_rate).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP
    )

    total = cpu_cost + memory_cost + storage_cost + network_cost + request_cost

    return {
        "cpu_cost": cpu_cost,
        "memory_cost": memory_cost,
        "storage_cost": storage_cost,
        "network_cost": network_cost,
        "request_cost": request_cost,
        "total_cost": total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        "currency": currency,
    }


# Convenience: aggregate a dict of per-snapshot costs
def aggregate_costs(
    cost_dicts: list[Dict[str, Decimal]],
) -> Dict[str, Decimal]:
    """Sum a list of per-snapshot cost dicts into a single aggregated dict."""
    if not cost_dicts:
        return {
            "cpu_cost": Decimal("0"),
            "memory_cost": Decimal("0"),
            "storage_cost": Decimal("0"),
            "network_cost": Decimal("0"),
            "request_cost": Decimal("0"),
            "total_cost": Decimal("0"),
            "currency": DEFAULT_CURRENCY,
        }
    totals: Dict[str, Decimal] = {
        "cpu_cost": Decimal("0"),
        "memory_cost": Decimal("0"),
        "storage_cost": Decimal("0"),
        "network_cost": Decimal("0"),
        "request_cost": Decimal("0"),
        "total_cost": Decimal("0"),
    }
    for cd in cost_dicts:
        for key in totals:
            totals[key] += cd.get(key, Decimal("0"))
    totals["total_cost"] = totals["total_cost"].quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    totals["currency"] = DEFAULT_CURRENCY
    return totals