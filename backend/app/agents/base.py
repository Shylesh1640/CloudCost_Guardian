"""Multi-agent orchestration for CloudCost Guardian Phase 5.

Defines the shared base class, communication schemas, and session management
for the five specialized agents (Monitoring, Cost Analyst, Optimization, Risk,
Reporting) and the central orchestrator.

All agent responses use Pydantic validation.  The orchestrator coordinates
agents in a deterministic sequence, handles individual agent failures gracefully,
and produces a unified executive report.
"""

from __future__ import annotations

import uuid
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, UUID4

# ---------------------------------------------------------------------------
# Shared types
# ---------------------------------------------------------------------------

SessionId = UUID4
"""Unique identifier for an analysis session."""


# ---------------------------------------------------------------------------
# Agent communication schema
# ---------------------------------------------------------------------------

class AgentInput(BaseModel):
    """Base class for agent inputs.

    Each agent defines its own input schema by extending this class or
    providing a dict that conforms to the expected structure.
    """

    session_id: SessionId = Field(default_factory=uuid.uuid4)
    """Identifier linking this execution to a session."""


class AgentOutput(BaseModel):
    """Base class for agent outputs.

    Every agent must return output conforming to this schema (or a subclass).
    """

    agent_name: str = Field(..., description="Name of the agent")
    session_id: SessionId = Field(..., description="Session identifier")
    status: str = Field(
        ..., description="Execution status: pending, running, completed, failed"
    )
    input_summary: Dict[str, Any] = Field(
        ..., description="Concise summary of the inputs received"
    )
    output_data: Dict[str, Any] = Field(
        ..., description="Agent's computed results"
    )
    evidence_refs: List[str] = Field(
        default_factory=list,
        description="References to supporting data (metric IDs, snapshot IDs, etc.)",
    )
    confidence_score: float = Field(
        ge=0.0, le=1.0,
        description="Confidence in the output (0.0–1.0)",
    )
    execution_duration_ms: float = Field(
        ge=0.0,
        description="How long the agent took, in milliseconds",
    )
    error_details: Optional[str] = Field(
        default=None,
        description="Error message if status is failed",
    )

    model_config = {"protected_namespaces": ()}


# ---------------------------------------------------------------------------
# Agent session persistence models
# ---------------------------------------------------------------------------

class AgentSession(BaseModel):
    """Represents a multi-agent analysis session."""

    id: SessionId = Field(default_factory=uuid.uuid4)
    status: str = Field(
        default="pending",
        description="Session status: pending, running, completed, failed",
    )
    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the session started",
    )
    completed_at: Optional[datetime] = Field(
        default=None,
        description="When the session completed",
    )
    overall_summary: Optional[str] = Field(
        default=None,
        description="Human-readable summary of the entire analysis",
    )
    provider_used: Optional[str] = Field(
        default=None,
        description="Which AI provider generated the majority of content",
    )
    error_summary: Optional[str] = Field(
        default=None,
        description="Concatenated error messages from failed agents",
    )

    model_config = {"protected_namespaces": ()}


class AgentExecution(BaseModel):
    """Represents one agent's execution within a session."""

    id: int = Field(default_factory=int.__call__)
    session_id: SessionId = Field(..., description="Link to the parent session")
    agent_name: str = Field(..., description="Name of the agent")
    status: str = Field(
        default="pending",
        description="pending, running, completed, failed",
    )
    input_summary: Dict[str, Any] = Field(
        ..., description="What the agent received"
    )
    output_json: Optional[Dict[str, Any]] = Field(
        default=None,
        description="The agent's output as a JSON‑serialisable dict",
    )
    confidence_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Agent's self-reported confidence",
    )
    execution_duration_ms: float = Field(
        default=0.0,
        ge=0.0,
        description="How long the agent ran, in ms",
    )
    error_message: Optional[str] = Field(
        default=None,
        description="What went wrong, if the agent failed",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
    )

    model_config = {"protected_namespaces": ()}


class AgentRecommendation(BaseModel):
    """A single optimisation recommendation produced by the orchestration."""

    id: int = Field(default_factory=int.__call__)
    session_id: SessionId = Field(..., description="Parent session")
    feature_name: str = Field(..., description="Affected workload/feature")
    recommendation_type: str = Field(
        ..., description="Type of optimisation"
    )
    suggested_flag: str = Field(
        ..., description="Flagsmith flag referenced"
    )
    current_value: bool = Field(..., description="Current flag value")
    proposed_value: bool = Field(..., description="Proposed flag value")
    estimated_savings: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Estimated monthly savings in USD (may be None if hypothetical)",
    )
    priority: str = Field(
        ..., description="Critical, High, Medium, Low"
    )
    risk_level: str = Field(
        ..., description="low, medium, high"
    )
    confidence_score: float = Field(
        ge=0.0, le=1.0,
        description="Confidence in this recommendation",
    )
    evidence_json: Dict[str, Any] = Field(
        default_factory=dict,
        description="Traceable evidence references",
    )
    explanation: str = Field(
        ..., description="Human-readable explanation"
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
    )

    model_config = {"protected_namespaces": ()}


# ---------------------------------------------------------------------------
# Orchestrator execution result
# ---------------------------------------------------------------------------

class OrchestrationResult(BaseModel):
    """The final unified report produced by the orchestrator."""

    session_id: SessionId = Field(..., description="Parent session")
    overall_system_health: str = Field(
        ..., description="Summary of system health"
    )
    estimated_current_costs: Dict[str, float] = Field(
        default_factory=dict,
        description="Per-feature estimated costs in USD",
    )
    highest_cost_features: List[str] = Field(
        default_factory=list,
        description="Features with the greatest estimated cost",
    )
    detected_anomalies: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of cost anomalies",
    )
    top_optimization_opportunities: List[AgentRecommendation] = Field(
        default_factory=list,
        description="Ranked optimization recommendations"
    )
    risk_assessment: Dict[str, Any] = Field(
        default_factory=dict,
        description="Aggregate risk evaluation",
    )
    recommended_next_actions: List[str] = Field(
        default_factory=list,
        description="Prioritised actions for a human operator"
    )
    produced_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
    )

    model_config = {"protected_namespaces": ()}