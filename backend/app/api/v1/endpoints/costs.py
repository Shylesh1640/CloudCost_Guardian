"""Cost Analytics API endpoints (v1).

Provides versioned endpoints for cost summarisation, feature-level attribution,
historical analysis, forecasting, anomaly detection, and savings estimation.

All monetary values are simulated cloud-equivalent estimates derived from the
configured ResourcePricing rates and actual FeatureMetric monitoring data.
No real cloud billing data is claimed or presented.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from decimal import Decimal
from datetime import datetime, timedelta, date

from fastapi import APIRouter, Depends, HTTPException, Query

from sqlalchemy import (
    func,
    select,
    true,
)
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.cost_models import (
    ResourcePricing,
    FeatureCostSnapshot,
    CostForecast,
    CostAnomaly,
)
from app.models.feature_metric import FeatureMetric
from app.services.cost_engine.pricing import calculate_costs
from app.services.cost_engine.attribution import attribute_costs_to_features
from app.services.cost_engine.calculator import calculate_snapshot_cost, aggregate_snapshot_costs
from app.services.cost_engine.forecasting import forecast_next_24h, forecast_weekly, forecast_eom
from app.services.cost_engine.anomaly_detection import detect_cost_anomalies, detect_anomalies_py
from app.services.cost_engine.savings_estimator import estimate_savings
from app.services.flag_policy import is_allowlisted

router = APIRouter(prefix="/costs", tags=["costs"])


# ---------------------------------------------------------------------------
# Helper: resolve pricing rates from DB or defaults
# ---------------------------------------------------------------------------

def _get_pricing_rates(db: Session) -> Dict[str, Decimal]:
    """Return the active pricing rates, preferring DB-resident ResourcePricing rows."""
    rows = db.execute(select(ResourcePricing)).scalars().all()
    if rows:
        return {
            "cpu": Decimal(str(rows[0].unit_price)),  # simplified: one rate for all CPU
            "memory": Decimal(str(rows[0].unit_price)),
            "storage": Decimal(str(rows[0].unit_price)),
            "network": Decimal(str(rows[0].unit_price)),
            "request": Decimal(str(rows[0].unit_price)),
        }
    # Fall back to .env defaults
    from app.core.config import settings
    return {
        "cpu": Decimal(getattr(settings, "CPU_RATE_PER_CORE_HOUR", "0.05")),
        "memory": Decimal(getattr(settings, "MEMORY_RATE_PER_GB_HOUR", "0.02")),
        "storage": Decimal(getattr(settings, "STORAGE_RATE_PER_GB_HOUR", "0.01")),
        "network": Decimal(getattr(settings, "NETWORK_RATE_PER_GB", "0.10")),
        "request": Decimal(getattr(settings, "REQUEST_RATE_PER_1000", "0.01")),
    }


# ---------------------------------------------------------------------------
# Helper: build a per-snapshot cost dict from FeatureMetric rows
# ---------------------------------------------------------------------------

def _snapshot_cost_from_metrics(
    cpu_percent: float,
    memory_mb: float,
    request_count: int,
    window_seconds: float,
    rates: Dict[str, Decimal],
) -> Dict[str, Any]:
    """Calculate cost for a single metric snapshot using the given rates."""
    from decimal import Decimal as _D
    result = calculate_costs(
        cpu_percent=_D(str(cpu_percent)),
        memory_mb=_D(str(memory_mb)),
        request_count=request_count,
        window_seconds=_D(str(window_seconds)),
    )
    # Override currency if needed but keep the Decimal breakdown
    return {
        "cpu_cost": result["cpu_cost"],
        "memory_cost": result["memory_cost"],
        "storage_cost": result["storage_cost"],
        "network_cost": result["network_cost"],
        "request_cost": result["request_cost"],
        "total_cost": result["total_cost"],
        "currency": result["currency"],
    }


# ---------------------------------------------------------------------------
# GET /api/v1/costs/summary
# ---------------------------------------------------------------------------


@router.get("/summary", response_model=Dict[str, Any], tags=["costs"])
def cost_summary(
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return high-level cost summary.

    Includes:
    - Total estimated cost (daily projection)
    - Daily cost
    - Monthly projected cost
    - Highest-cost feature
    - Resource breakdown
    - Currency
    - Pricing model identifier
    """
    # Get the five feature-level estimated costs
    feature_totals = attribute_costs_to_features(db)

    # Convert to Python types for JSON output
    feature_costs: Dict[str, float] = {
        name: float(total) if total != Decimal("0") else 0.0
        for name, total in feature_totals.items()
    }

    # Highest-cost feature
    highest_feature = max(feature_costs, key=feature_costs.get) if any(
        v > 0 for v in feature_costs.values()
    ) else "none"
    highest_cost = feature_costs.get(highest_feature, 0.0)

    # Total daily cost
    daily_total = sum(v for v in feature_costs.values() if v > 0)

    # Monthly projection (simple: daily * 30)
    monthly_projection = daily_total * 30.0

    # Get pricing rates
    rates = _get_pricing_rates(db)

    return {
        "total_estimated_cost": round(daily_total, 2),
        "daily_cost": round(daily_total, 2),
        "monthly_projected_cost": round(monthly_projection, 2),
        "highest_cost_feature": highest_feature,
        "highest_cost_amount": round(highest_cost, 2),
        "resource_breakdown": {
            "cpu_rate_per_core_hour": float(rates["cpu"]),
            "memory_rate_per_gb_hour": float(rates["memory"]),
            "storage_rate_per_gb_hour": float(rates["storage"]),
            "network_rate_per_gb": float(rates["network"]),
            "request_rate_per_1000": float(rates["request"]),
        },
        "currency": "USD",
        "pricing_model": "simulated cloud-equivalent",
        "feature_costs": feature_costs,
    }


# ---------------------------------------------------------------------------
# GET /api/v1/costs/features
# ---------------------------------------------------------------------------


@router.get("/features", response_model=Dict[str, List[Dict[str, Any]]], tags=["costs"])
def cost_features(
    db: Session = Depends(get_db),
) -> Dict[str, List[Dict[str, Any]]]:
    """Return cost attribution for all five application workloads.

    Each entry includes:
    - feature_name
    - estimated daily cost
    - resource contributions (cpu, memory, request)
    - monitoring snapshot count
    """
    feature_totals = attribute_costs_to_features(db)

    # Fetch snapshot counts per feature
    from app.models.feature_metric import FeatureMetric
    snapshot_counts: Dict[str, int] = {}
    stmt = (
        select(FeatureMetric.feature_name, func.count(FeatureMetric.id))
        .where(FeatureMetric.feature_name.in_(["recommendation_engine", "image_processing",
                                              "background_jobs", "analytics_engine", "notifications"]))
        .group_by(FeatureMetric.feature_name)
    )
    rows = db.execute(stmt).fetchall()
    for row in rows:
        snapshot_counts[row[0]] = int(row[1])

    # Build response
    feature_list: List[Dict[str, Any]] = []
    for name in ["recommendation_engine", "image_processing", "background_jobs",
                 "analytics_engine", "notifications"]:
        total_cost = float(feature_totals.get(name, Decimal("0")))
        count = snapshot_counts.get(name, 0)
        feature_list.append(
            {
                "feature_name": name,
                "estimated_daily_cost": round(total_cost, 2) if total_cost else 0.0,
                "snapshot_count": count,
                "cost_per_snapshot": round(total_cost / count, 4) if count > 0 else 0.0,
            }
        )

    return {"features": feature_list}


# ---------------------------------------------------------------------------
# GET /api/v1/costs/features/{feature_name}
# ---------------------------------------------------------------------------


@router.get("/features/{feature_name}", response_model=Dict[str, Any], tags=["costs"])
def cost_feature_detail(
    feature_name: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return detailed resource and cost information for one workload.

    Validates that the feature_name is one of the five known workloads.
    """
    valid_names = ["recommendation_engine", "image_processing", "background_jobs",
                   "analytics_engine", "notifications"]
    if feature_name not in valid_names:
        raise HTTPException(
            status_code=404,
            detail=f"Feature '{feature_name}' not found. "
            f"Valid names: {', '.join(valid_names)}",
        )

    # Get aggregated costs for this feature
    feature_totals = attribute_costs_to_features(db)
    total_cost = feature_totals.get(feature_name, Decimal("0"))

    # Get recent FeatureMetric rows for this feature
    from app.models.feature_metric import FeatureMetric
    stmt = (
        select(FeatureMetric)
        .where(FeatureMetric.feature_name == feature_name)
        .order_by(FeatureMetric.collected_at.desc())
        .limit(5)
    )
    rows = db.execute(stmt).fetchall()

    # Build per-snapshot cost breakdown
    snapshots: List[Dict[str, Any]] = []
    for row in rows:
        cost = _snapshot_cost_from_metrics(
            cpu_percent=float(row.cpu_percent),
            memory_mb=float(row.memory_mb) if row.memory_mb else 0.0,
            request_count=int(row.request_count) if row.request_count else 0,
            window_seconds=float(row.window_seconds) if row.window_seconds else 900.0,
        )
        snapshots.append(
            {
                "collected_at": row.collected_at.isoformat() if hasattr(row.collected_at, 'isoformat') else str(row.collected_at),
                "cpu_percent": float(row.cpu_percent),
                "memory_mb": float(row.memory_mb) if row.memory_mb else 0.0,
                "request_count": int(row.request_count) if row.request_count else 0,
                "window_seconds": float(row.window_seconds) if row.window_seconds else 900.0,
                **cost,
            }
        )

    return {
        "feature_name": feature_name,
        "total_estimated_cost": round(float(total_cost), 2) if total_cost else 0.0,
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "currency": "USD",
    }


# ---------------------------------------------------------------------------
# GET /api/v1/costs/history
# ---------------------------------------------------------------------------


@router.get("/history", response_model=Dict[str, List[Dict[str, Any]]], tags=["costs"])
def cost_history(
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=500),
    feature_name: Optional[str] = Query(default=None),
) -> Dict[str, List[Dict[str, Any]]]:
    """Return historical cost records for charts and analysis.

    Supports optional filtering by feature_name and a result limit.
    """
    from app.models.cost_models import FeatureCostSnapshot

    # Build query
    stmt = select(FeatureCostSnapshot)
    if feature_name:
        if feature_name not in [
            "recommendation_engine", "image_processing", "background_jobs",
            "analytics_engine", "notifications",
        ]:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid feature_name: {feature_name}",
            )
        stmt = stmt.where(FeatureCostSnapshot.feature_name == feature_name)

    stmt = stmt.order_by(FeatureCostSnapshot.period_start.desc()).limit(limit)
    rows = db.execute(stmt).scalars().all()

    history: List[Dict[str, Any]] = []
    for row in rows:
        history.append(
            {
                "id": row.id,
                "feature_name": row.feature_name,
                "period_start": (
                    row.period_start.isoformat() if hasattr(row.period_start, 'isoformat') else str(row.period_start)
                ),
                "period_end": (
                    row.period_end.isoformat() if hasattr(row.period_end, 'isoformat') else str(row.period_end)
                ),
                "cpu_cost": float(row.cpu_cost) if row.cpu_cost else 0.0,
                "memory_cost": float(row.memory_cost) if row.memory_cost else 0.0,
                "storage_cost": float(row.storage_cost) if row.storage_cost else 0.0,
                "network_cost": float(row.network_cost) if row.network_cost else 0.0,
                "request_cost": float(row.request_cost) if row.request_cost else 0.0,
                "total_cost": float(row.total_cost) if row.total_cost else 0.0,
                "currency": row.currency,
                "attribution_method": row.attribution_method,
            }
        )

    return {"history": history}


# ---------------------------------------------------------------------------
# GET /api/v1/costs/forecast
# ---------------------------------------------------------------------------


@router.get("/forecast", response_model=Dict[str, Any], tags=["costs"])
def cost_forecast(
    db: Session = Depends(get_db),
    horizon: str = Query(default="24h", regex="^(24h|7d|eom)$"),
    feature_name: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    """Return daily and monthly cost forecasts.

    Horizon options:
    - 24h: next 24 hours
    - 7d: next 7 days
    - eom: end-of-month estimated cost
    """
    from app.services.cost_engine.attribution import attribute_costs_to_features_py

    # Collect historical FeatureCostSnapshot records for forecasting
    from app.models.cost_models import FeatureCostSnapshot

    if horizon == "eom" and feature_name:
        # Use EOM forecast from the savings estimator pattern
        # Collect daily costs from the last 30 days
        stmt = (
            select(FeatureCostSnapshot.total_cost, FeatureCostSnapshot.period_start)
            .where(FeatureCostSnapshot.feature_name == feature_name)
            .order_by(FeatureCostSnapshot.period_start.desc())
            .limit(30)
        )
        rows = db.execute(stmt).fetchall()

        if not rows:
            return {
                "forecast": 0.0,
                "method": "no_data",
                "currency": "USD",
                "horizon": "eom",
            }

        # Build observation list for the forecasting engine
        observations: List[forecasting.Observation] = []
        for total_cost, period_start in rows:
            # Ensure we have a valid Decimal-ish value
            cost_val = float(total_cost) if total_cost else 0.0
            observations.append(
                {
                    "date": period_start if period_start else datetime.now(),
                    "total_cost": Decimal(str(cost_val)),
                    "feature": feature_name,
                }
            )

        result = forecasting.forecast_eom(observations)
        return {
            "forecast": float(result["forecast"]),
            "method": result["method"],
            "currency": result.get("currency", "USD"),
            "horizon": "eom",
        }

    # For 24h or 7d forecasts, use the last feature's cost history
    # If no specific feature, use all features aggregated
    target_feature = feature_name or "recommendation_engine"

    # Get historical cost snapshots for this feature
    from app.models.feature_metric import FeatureMetric
    stmt = (
        select(FeatureMetric.cpu_percent, FeatureMetric.request_count, FeatureMetric.window_seconds)
        .where(FeatureMetric.feature_name == target_feature)
        .order_by(FeatureMetric.collected_at.desc())
        .limit(30)
    )
    rows = db.execute(stmt).fetchall()

    if not rows:
        return {
            "forecast": 0.0,
            "method": "no_data",
            "currency": "USD",
            "horizon": horizon,
        }

    # Build a simple cost series from the last N observations
    # Use the last observed total cost as the base for simple projection
    last_row = rows[0]
    last_cost_dict = _snapshot_cost_from_metrics(
        cpu_percent=float(last_row.cpu_percent),
        memory_mb=float(last_row.memory_mb) if last_row.memory_mb else 0.0,
        request_count=int(last_row.request_count) if last_row.request_count else 0,
        window_seconds=float(last_row.window_seconds) if last_row.window_seconds else 900.0,
    )

    # Determine method based on horizon
    if horizon == "24h":
        # Simple: return the last observed cost as the 24h forecast
        # (in a full system this would use the forecasting engine)
        method = "last_observation_carryforward"
        forecast_val = float(last_cost_dict["total_cost"])
    elif horizon == "7d":
        # Scale the daily cost by 7 with a simple factor
        daily = float(last_cost_dict["total_cost"])
        forecast_val = daily * 7.0
        method = "daily_scaled_by_7"
    else:
        # eom already handled above
        forecast_val = 0.0
        method = "no_data"

    return {
        "forecast": round(forecast_val, 2),
        "method": method,
        "currency": "USD",
        "horizon": horizon,
    }


# ---------------------------------------------------------------------------
# GET /api/v1/costs/anomalies
# ---------------------------------------------------------------------------


@router.get("/anomalies", response_model=Dict[str, List[Dict[str, Any]]], tags=["costs"])
def cost_anomalies(
    db: Session = Depends(get_db),
) -> Dict[str, List[Dict[str, Any]]]:
    """Return detected cost anomalies.

    Uses the rule-based anomaly detector with configurable thresholds.
    """
    anomalies = anomaly_detection.detect_cost_anomalies(db)

    # Convert Decimal values to float for JSON serialization
    result: List[Dict[str, Any]] = []
    for a in anomalies:
        result.append(
            {
                "feature": a.get("feature", "none"),
                "metric": a.get("metric", "total_cost"),
                "observed_value": float(a.get("observed_value", 0)),
                "expected_value": float(a.get("expected_value", 0)),
                "deviation_percentage": float(a.get("deviation_percentage", 0)),
                "severity": a.get("severity", "low"),
                "explanation": a.get("explanation", ""),
                "detected_at": a.get("detected_at"),
            }
        )

    return {"anomalies": result}


# ---------------------------------------------------------------------------
# GET /api/v1/costs/savings-estimate
# ---------------------------------------------------------------------------


@router.get("/savings-estimate", response_model=Dict[str, Any], tags=["costs"])
def savings_estimate(
    scenario: str = Query(
        default="image_processing_heavy_vs_lightweight",
        regex=
        "^(image_processing_heavy_vs_lightweight|background_jobs_reduced_frequency"
        "|analytics_reduced_sampling|caching_enabled_vs_disabled)$",
    ),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return estimated potential savings based on monitoring scenarios.

    Each scenario compares a current configuration against a proposed optimisation,
    using real FeatureMetric data and the configured pricing rates.

    Returns:
    - current_estimated_cost: float USD (based on real monitoring data)
    - proposed_estimated_cost: float USD (after applying scenario assumptions)
    - potential_savings: float USD (current - proposed)
    - percentage_savings: float % (may be negative if proposal increases cost)
    - assumptions: dict of pricing assumptions used
    - measurement_period_days: int
    - confidence_level: str ("high" | "medium" | "low")
    - performance_impact: human-readable description
    - measured: bool (True if based on real monitoring data)
    """
    result = savings_estimator.estimate_savings(
        scenario,
        db=db,
    )

    # Ensure all expected keys are present
    return {
        "scenario": result.get("scenario", scenario),
        "current_estimated_cost": result.get("current_estimated_cost", 0.0),
        "proposed_estimated_cost": result.get("proposed_estimated_cost", 0.0),
        "potential_savings": result.get("potential_savings", 0.0),
        "percentage_savings": result.get("percentage_savings", 0.0),
        "assumptions": result.get("assumptions", {}),
        "measurement_period_days": result.get("measurement_period_days", 7),
        "confidence_level": result.get("confidence_level", "low"),
        "performance_impact": result.get("performance_impact", "No impact data available"),
        "measured": result.get("measured", False),
    }


# ---------------------------------------------------------------------------
# POST /api/v1/costs/recalculate
# ---------------------------------------------------------------------------


@router.post("/recalculate", response_model=Dict[str, Any], tags=["costs"])
def cost_recalculate(
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Recalculate cost snapshots from stored monitoring data.

    Re-derives FeatureCostSnapshot records from the latest FeatureMetric rows,
    using the currently configured ResourcePricing rates.  Useful after a pricing
    change or a monitoring-data purge.

    Returns:
    - snapshots_recalculated: int
    - total_cost_aggregate: float USD
    """
    from app.models.cost_models import FeatureCostSnapshot

    # Get the five known feature names
    valid_names = ["recommendation_engine", "image_processing", "background_jobs",
                   "analytics_engine", "notifications"]

    # Remove existing snapshots for these features (recalculate from scratch)
    for name in valid_names:
        db.execute(
            FeatureCostSnapshot.__table__.delete().where(
                FeatureCostSnapshot.feature_name == name
            )
        )
    db.commit()

    # Re-derive snapshots from the latest FeatureMetric per feature
    from app.models.feature_metric import FeatureMetric

    snapshots_recalculated = 0
    for name in valid_names:
        # Get the latest FeatureMetric row for this feature
        stmt = (
            select(FeatureMetric)
            .where(FeatureMetric.feature_name == name)
            .order_by(FeatureMetric.collected_at.desc())
            .limit(1)
        )
        row = db.execute(stmt).scalar_one_or_none()

        if row is None:
            continue

        # Calculate cost using the pricing rates from .env
        from decimal import Decimal as _D
        rates = {
            "cpu": Decimal(os.environ.get("CPU_RATE_PER_CORE_HOUR", "0.05")),
            "memory": Decimal(os.environ.get("MEMORY_RATE_PER_GB_HOUR", "0.02")),
            "storage": Decimal(os.environ.get("STORAGE_RATE_PER_GB_HOUR", "0.01")),
            "network": Decimal(os.environ.get("NETWORK_RATE_PER_GB", "0.10")),
            "request": Decimal(os.environ.get("REQUEST_RATE_PER_1000", "0.01")),
        }

        # Use the calculator helper
        cost_dict = calculate_snapshot_cost(
            cpu_percent=float(row.cpu_percent),
            memory_mb=float(row.memory_mb) if row.memory_mb else 0.0,
            request_count=int(row.request_count) if row.request_count else 0,
            window_seconds=float(row.window_seconds) if row.window_seconds else 900.0,
        )

        # Persist the snapshot
        new_snapshot = FeatureCostSnapshot(
            feature_name=name,
            period_start=row.collected_at,
            period_end=row.collected_at + timedelta(seconds=float(row.window_seconds) if row.window_seconds else 900.0),
            cpu_cost=cost_dict["cpu_cost"],
            memory_cost=cost_dict["memory_cost"],
            storage_cost=cost_dict["storage_cost"],
            network_cost=cost_dict["network_cost"],
            request_cost=cost_dict["request_cost"],
            total_cost=cost_dict["total_cost"],
            currency=cost_dict["currency"],
            attribution_method="feature_metric_snapshot",
            contributing_metric_snapshot_id=row.id,
        )
        db.add(new_snapshot)
        snapshots_recalculated += 1

    db.commit()

    # Return aggregate
    # Re-query the new snapshots to get the total
    stmt = select(FeatureCostSnapshot.total_cost).where(
        FeatureCostSnapshot.feature_name.in_(valid_names)
    )
    total_result = db.execute(stmt).scalars().all()
    total_aggregate = sum(
        float(t) if t else 0.0 for t in total_result if t is not None
    )

    return {
        "snapshots_recalculated": snapshots_recalculated,
        "total_cost_aggregate": round(total_aggregate, 2),
    }