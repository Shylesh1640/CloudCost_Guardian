"""Multi-agent orchestration for CloudCost Guardian Phase 5.

Exports the sub-modules and shared schemas so the API and other packages
can import from ``app.agents`` without needing to know about individual
agent files.
"""

from __future__ import annotations

from app.agents.base import *
from app.agents.schemas import *
from app.agents.flag_reference import *
from app.agents.monitoring_agent import *
from app.agents.cost_analyst_agent import *
from app.agents.optimization_agent import *
from app.agents.risk_agent import *
from app.agents.reporting_agent import *
from app.agents.orchestrator import *

__all__ = [
    "AgentInput",
    "AgentOutput",
    "AgentSession",
    "AgentExecution",
    "AgentRecommendation",
    "OrchestrationResult",
    "FLAG_ALLOWLIST",
    "is_allowlisted",
    "validate_flag_name",
    "run_monitoring_agent",
    "run_cost_analyst_agent",
    "run_optimization_agent",
    "run_risk_assessment_agent",
    "run_reporting_agent",
    "Orchestrator",
    # "run_orchestration",  # moved to Orchestrator class method
]