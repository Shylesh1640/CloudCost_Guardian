"""Pydantic schemas for the Phase 5 multi-agent system.

Re-exports the shared schemas defined in ``app.agents.base`` and provides
any additional types needed by the agent modules.
"""

from __future__ import annotations

from app.agents.base import (
    AgentInput,
    AgentOutput,
    AgentSession,
    AgentExecution,
    AgentRecommendation,
    OrchestrationResult,
)

__all__ = [
    "AgentInput",
    "AgentOutput",
    "AgentSession",
    "AgentExecution",
    "AgentRecommendation",
    "OrchestrationResult",
]