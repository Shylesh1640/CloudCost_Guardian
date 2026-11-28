"""Cost forecasting engine for CloudCost Guardian Phase 4.

Implements transparent statistical forecasting using moving averages and
exponential smoothing.  All forecasts are based on historical
FeatureCostSnapshot records.  Confidence intervals are included when sufficient
data exists.

Methods
-------
- moving_average: simple N-period moving average
- exponential_smoothing: Holt-Winters style single exponential smoothing
- forecast_daily_24h: next 24 hours
- forecast_weekly: next 7 days
- forecast_monthly: end-of-month estimate
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import statistics

from app.services.cost_engine.pricing import DEFAULT_CURRENCY


# ---------------------------------------------------------------------------
# Internal data structure: daily cost observations
# ---------------------------------------------------------------------------

Observation = Dict[str, Any]
"""{
    "date": str|datetime,        # observation date/period
    "total_cost": Decimal,
    "feature": str,
}"""


# ---------------------------------------------------------------------------
# Simple moving average
# ---------------------------------------------------------------------------

def moving_average(
    observations: Sequence[Decimal],
    window: int = 7,
) -> Tuple[Decimal, Optional[Decimal]]:
    """Compute the moving average of the last window observations.

    Returns (average, None).  If window > len(observations), all
    available observations are used.
    """
    if not observations:
        return Decimal("0"), None

    win = min(window, len(observations))
    subset = observations[-win:]
    avg = sum(subset) / Decimal(str(len(subset)))
    return avg, None


# ---------------------------------------------------------------------------
# Single exponential smoothing
# ---------------------------------------------------------------------------

def exponential_smoothing(
    observations: Sequence[Decimal],
    alpha: float = 0.3,
) -> Tuple[Decimal, List[Decimal]]:
    """Compute single exponential smoothing forecasts.

    alpha smoothing factor in (0, 1).  Higher alpha tracks recent
    volatility more closely; lower alpha produces smoother forecasts.

    Returns (level, history_of_levels) where history_of_levels can be
    used to compute confidence intervals.
    """
    if not observations:
        return Decimal("0"), []

    # Initial level = first observation
    level = observations[0]
    history: List[Decimal] = [level]

    for obs in observations[1:]:
        level = alpha * obs + (1 - alpha) * level
        history.append(level)

    return level, history


# ---------------------------------------------------------------------------
# Forecasting helpers
# ---------------------------------------------------------------------------

def _compute_confidence_interval(
    history: List[Decimal],
    last_level: Decimal,
    alpha: float,
) -> Tuple[Decimal, Decimal]:
    """Compute a simple +/- std-dev confidence interval around the last level."""
    if len(history) < 2:
        return Decimal("0"), Decimal("0")

    # Use the mean absolute deviation of the history as a proxy for volatility
    if len(history) == 2:
        deviation = abs(history[1] - history[0])
    else:
        mad = statistics.mean([abs(h - statistics.median(history)) for h in history])
        deviation = mad * 1.4826  # consistency constant for normal dist

    # Scale deviation by square root of observation count (simplified)
    n = len(history)
    scale = Decimal(str(n ** 0.5)) if n > 0 else Decimal("1")

    margin = deviation * scale
    lower = (last_level - margin).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    upper = (last_level + margin).quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")
    return lower, upper


# ---------------------------------------------------------------------------
# Public forecasting API
# -------------------------------------------------------------------------


def forecast_next_24h(
    historical_costs: Sequence[Observation],
    *,
    alpha: float = 0.3,
) -> Dict[str, Any]:
    """Forecast the total cost for the next 24 hours.

    historical_costs should be a list of { "date": ..., "total_cost": Decimal }
    entries, ordered chronologically, representing daily (or finer) observations.

    Returns a dict with:
      - "forecast": predicted total cost (Decimal)
      - "confidence_interval": (lower, upper) Decimal tuple, or None
      - "method": string description
      - "alpha": the smoothing factor used
      - "currency": DEFAULT_CURRENCY
    """
    if not historical_costs:
        return {
            "forecast": Decimal("0"),
            "confidence_interval": None,
            "method": "no_data",
            "alpha": alpha,
            "currency": DEFAULT_CURRENCY,
        }

    # Extract the cost series (assume daily observations, take the last 7..30)
    costs = [Decimal(str(o.get("total_cost", 0))) for o in historical_costs if o.get("total_cost") is not None]
    if not costs:
        return {
            "forecast": Decimal("0"),
            "confidence_interval": None,
            "method": "no_valid_costs",
            "alpha": alpha,
            "currency": DEFAULT_CURRENCY,
        }

    # Use exponential smoothing on the cost series
    level, history = exponential_smoothing(costs, alpha=alpha)
    lower, upper = _compute_confidence_interval(history, level, alpha)

    # Forecast the next single period (1 day)
    forecast = level

    return {
        "forecast": forecast,
        "confidence_interval": (lower, upper) if lower <= upper else None,
        "method": "exponential_smoothing",
        "alpha": alpha,
        "currency": DEFAULT_CURRENCY,
    }


def forecast_weekly(
    historical_costs: Sequence[Observation],
    *,
    alpha: float = 0.3,
) -> Dict[str, Any]:
    """Forecast total cost for the next 7 days.

    Aggregates the 24h forecast seven times or simply scales the daily
    forecast by 7 -- here we use exponential smoothing on the series and
    multiply the level by 7.
    """
    result_24 = forecast_next_24h(historical_costs, alpha=alpha)
    if result_24["confidence_interval"] is None:
        # Scale the confidence interval proportionally
        lo = result_24["forecast"]
        hi = result_24["forecast"]
        spread = Decimal("0.5")  # placeholder; real impl would propagate
        return {
            "forecast": result_24["forecast"] * Decimal("7"),
            "confidence_interval": (lo * Decimal("7"), hi * Decimal("7")),
            "method": "exponential_smoothing_scaled",
            "alpha": alpha,
            "currency": DEFAULT_CURRENCY,
        }
    # Scale both forecast and interval by 7
    forecast_7 = result_24["forecast"] * Decimal("7")
    lo, hi = result_24["confidence_interval"]
    return {
        "forecast": forecast_7,
        "confidence_interval": (lo * Decimal("7"), hi * Decimal("7")),
        "method": "exponential_smoothing",
        "alpha": alpha,
        "currency": DEFAULT_CURRENCY,
    }


def forecast_eom(
    historical_costs: Sequence[Observation],
    *,
    alpha: float = 0.3,
) -> Dict[str, Any]:
    """Estimate end-of-month total cost.

    Simple approach: take the average of the last N observed daily costs
    and multiply by the number of remaining days in the month.
    """
    if not historical_costs:
        return {
            "forecast": Decimal("0"),
            "method": "no_data",
            "currency": DEFAULT_CURRENCY,
        }

    costs = [Decimal(str(o.get("total_cost", 0))) for o in historical_costs if o.get("total_cost") is not None]
    if not costs:
        return {
            "forecast": Decimal("0"),
            "method": "no_valid_costs",
            "currency": DEFAULT_CURRENCY,
        }

    # Average of observed daily costs
    avg_daily = sum(costs) / Decimal(str(len(costs)))
    # Remaining days in month -- for illustration assume 30-day month and
    # count observed days; a production system would use the real calendar.
    observed_days = Decimal(str(len(costs)))
    remaining_days = Decimal("30") - observed_days
    if remaining_days < 0:
        remaining_days = Decimal("0")

    eom_forecast = avg_daily * remaining_days

    return {
        "forecast": eom_forecast,
        "method": "eom_average_remaining",
        "currency": DEFAULT_CURRENCY,
    }