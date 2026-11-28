"""Schema for AI-generated optimization recommendations."""

from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, StrictStr, model_validator


class RecommendationSchema(BaseModel):
    """A single optimisation recommendation produced by the AI provider.

    Only flags from the Phase‑2 allowlist (see ``app.services.flag_policy.ALLOWLISTED_FLAGS``)
    may be referenced.
    """

    recommendation_id: StrictStr = Field(
        ..., description="Unique recommendation identifier (UUID or similar)"
    )
    affected_workload: StrictStr = Field(
        ..., description="Workload name this recommendation applies to"
    )
    detected_issue: StrictStr = Field(
        ..., description="Short description of the detected issue"
    )
    supporting_metrics: Dict[str, Any] = Field(
        default_factory=dict,
        description="Key metric evidence from monitoring data",
    )
    suggested_action: StrictStr = Field(
        ..., description="Concrete action to address the issue"
    )
    relevant_flag: StrictStr = Field(
        ..., description="Flag name from the Phase‑2 allowlist")
    expected_performance_impact: StrictStr = Field(
        ..., description="Brief expected performance impact"
    )
    estimated_resource_impact: StrictStr = Field(
        ..., description="Brief estimated resource impact")
    risk_level: StrictStr = Field(
        ..., description="Risk level", pattern=r"^(low|medium|high)$")
    confidence_score: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score (0.0–1.0)")

    @model_validator(mode="after")
    def _flag_must_be_allowlisted(self) -> "RecommendationSchema":
        from app.services.flag_policy import is_allowlisted

        if not is_allowlisted(self.relevant_flag):
            raise ValueError(
                f"Flag '{self.relevant_flag}' is not in the Phase‑2 allowlist"
            )
        return self

    model_config = {"protected_namespaces": ()}