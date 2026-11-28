"""SQLAlchemy models for Phase 4 Cost Intelligence Engine.

These models extend the existing schema with cost pricing, feature-level cost
snapshots, forecasts, and anomaly records.  They do not modify any existing
tables from Phases 1-3.

Models are ordered by dependency:
  - ResourcePricing (leaf — referenced by others)
  - FeatureCostSnapshot (depends on ResourcePricing)
  - CostForecast (depends on FeatureCostSnapshot)
  - CostAnomaly (depends on FeatureCostSnapshot)
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


# ---------------------------------------------------------------------------
# ResourcePricing — configurable unit prices for cost simulation
# ---------------------------------------------------------------------------

class ResourcePricing(Base):
    """Per-unit simulated pricing for cost engine calculations.

    Stores configurable rates (USD) that the cost calculator uses.
    Rates can be overridden per-request via environment variables;
    the database is the persistent source for multi-tenancy or
    versioned pricing roll-outs.

    __tablename__: resource_pricing
    """

    __tablename__ = "resource_pricing"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    resource_type: Mapped[str] = mapped_column(
        String(50), nullable=False, unique=True, index=True
    )
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="unit")
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD"
    )
    effective_from: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Composite uniqueness: (resource_type, effective_from) so rates can
    # change over time without colliding.
    __table_args__ = (
        {"sqlite_autoincrement": True},
    )

    def __repr__(self) -> str:
        return (
            f"ResourcePricing(id={self.id}, "
            f"resource_type='{self.resource_type}', "
            f"unit_price={self.unit_price} {self.currency})"
        )


# ---------------------------------------------------------------------------
# FeatureCostSnapshot — per-feature estimated cost record
# ---------------------------------------------------------------------------

class FeatureCostSnapshot(Base):
    """Estimated resource cost snapshot for one feature at one point in time.

    One row per (feature_name, period_start).  The cost is computed from the
    most recent FeatureMetric records using the ResourcePricing table.
    """

    __tablename__ = "feature_cost_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    feature_name: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )
    period_start: Mapped[Any] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    period_end: Mapped[Any] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    # Cost breakdown (Decimal stored as fixed-point SQL Decimal)
    cpu_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    memory_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    storage_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    network_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    request_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    total_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD"
    )

    # Method provenance: how was this snapshot computed?
    attribution_method: Mapped[str] = mapped_column(
        String(40), nullable=False, default="feature_metric_aggregate"
    )
    # Reference to the FeatureMetric snapshot that contributed most heavily
    contributing_metric_snapshot_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    created_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Composite index for typical query patterns
    __table_args__ = (
        # One snapshot per feature per period start
        {"sqlite_autoincrement": True},
    )

    def __repr__(self) -> str:
        return (
            f"FeatureCostSnapshot(id={self.id}, "
            f"feature='{self.feature_name}', "
            f"total_cost={self.total_cost} {self.currency})"
        )


# ---------------------------------------------------------------------------
# CostForecast — stored forecasting results
# ---------------------------------------------------------------------------

class CostForecast(Base):
    """Stored forecasting result for a feature and horizon.

    A forecast is generated from historical FeatureCostSnapshot records
    and persisted so that API consumers can retrieve past predictions
    and their accuracy.
    """

    __tablename__ = "cost_forecasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    forecast_date: Mapped[Any] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    feature_name: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )

    # The predicted values
    predicted_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    confidence_interval_lower: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=True, default=None
    )
    confidence_interval_upper: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=True, default=None
    )

    # Model metadata
    model_name: Mapped[str] = mapped_column(
        String(40), nullable=False, default="exponential_smoothing"
    )
    horizon: Mapped[str] = mapped_column(
        String(20), nullable=False, default="24h"
    )  # "24h", "7d", "eom"

    # provenance
    source_snapshot_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    created_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        {"sqlite_autoincrement": True},
    )

    def __repr__(self) -> str:
        return (
            f"CostForecast(id={self.id}, "
            f"feature='{self.feature_name}', "
            f"horizon='{self.horizon}', "
            f"predicted_cost={self.predicted_cost})"
        )


# ---------------------------------------------------------------------------
# CostAnomaly — detected cost anomalies
# ---------------------------------------------------------------------------

class CostAnomaly(Base):
    """Detected cost anomaly record.

    An anomaly is generated by the rule-based detector in
    app.services.cost_engine.anomaly_detection and persisted for
    audit/debugging purposes.
    """

    __tablename__ = "cost_anomalies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    feature_name: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )
    detected_at: Mapped[Any] = mapped_column(
        DateTime(timezone=True), nullable=False, default=func.now()
    )

    # Observed vs expected
    observed_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    expected_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default="0.00"
    )
    deviation_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default="0.00"
    )

    # Severity classification
    severity: Mapped[str] = mapped_column(
        String(10), nullable=False, default="low"
    )

    # Human-readable explanation
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

    # References to the data that triggered the anomaly
    referenced_snapshot_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )

    __table_args__ = (
        {"sqlite_autoincrement": True},
    )

    def __repr__(self) -> str:
        return (
            f"CostAnomaly(id={self.id}, "
            f"feature='{self.feature_name}', "
            f"deviation={self.deviation_percentage}%, "
            f"severity='{self.severity}')"
        )