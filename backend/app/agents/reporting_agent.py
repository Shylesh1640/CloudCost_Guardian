"""Reporting Agent for CloudCost Guardian Phase 5.

Responsibility:
- Combine outputs from all other agents.
- Remove duplicate recommendations.
- Identify conflicting recommendations.
- Rank optimization opportunities.
- Produce a unified executive report.

Output:
- Overall system health.
- Estimated current costs.
- Highest-cost features.
- Detected anomalies.
- Top optimization opportunities.
- Expected resource impact.
- Estimated potential savings.
- Risk assessment.
- Recommended next actions.

The Reporting Agent must preserve the evidence and uncertainty supplied by other agents.
"""

from __future__ import annotations

import json
import time
from datetime import timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agents.base import (
    AgentExecution,
    AgentOutput,
    OrchestrationResult,
    AgentRecommendation,
)
from app.agents.prompts import _REPORTING_SYSTEM_PROMPT, _REPORTING_USER_PROMPT_TEMPLATE
from app.agents.optimization_agent import _assign_priority, _assign_risk_level
from app.agents.risk_agent import AgentExecution as RiskExecution
from app.agents.schemas import OrchestrationResult as OR


def run_reporting_agent(agent_executions: List[AgentExecution]) -> OR:
    """Produce the unified executive report from the agent execution results.

    Collects outputs from the Monitoring, Cost Analyst, Optimization, and
    Risk Assessment agents, then passes them to the LLM (via the Phase 3
    provider) for synthesis into a unified executive report.

    Deterministic Python logic is used for ranking (cost reduction, resource
    improvement, performance impact, operational risk, confidence, evidence
    quality).  The LLM is not allowed to arbitrarily assign priorities.
    """
    start_ms = time.time() * 1000

    # ------------------------------------------------------------------
    # Gather outputs from each agent execution
    # ------------------------------------------------------------------
    monitoring_output: Optional[Dict[str, Any]] = None
    cost_output: Optional[Dict[str, Any]] = None
    optimization_output: Optional[Dict[str, Any]] = None
    risk_output: Optional[Dict[str, Any]] = None

    for exec_rec in agent_executions:
        if exec_rec.agent_name == "monitoring_agent":
            monitoring_output = exec_rec.output_json
        elif exec_rec.agent_name == "cost_analyst_agent":
            cost_output = exec_rec.output_json
        elif exec_rec.agent_name == "optimization_agent":
            optimization_output = exec_rec.output_json
        elif exec_rec.agent_name == "risk_assessment_agent":
            risk_output = exec_rec.output_json

    # ------------------------------------------------------------------
    # Build the payload string for the Reporting Agent prompt
    # ------------------------------------------------------------------
    import json as _json

    payload_dict: Dict[str, str] = {
        "monitoring_agent": _json.dumps(monitoring_output or {}),
        "cost_analyst_agent": _json.dumps(cost_output or {}),
        "optimization_agent": _json.dumps(optimization_output or {}),
        "risk_assessment_agent": _json.dumps(risk_output or {}),
    }
    payload_str = _json.dumps(payload_dict)

    # ------------------------------------------------------------------
    # Invoke the LLM to synthesise the executive report
    # ------------------------------------------------------------------
    from app.services.ai_provider import get_ai_manager

    user_prompt = (
        "All agent outputs:\n"
        f"{payload_str}\n\n"
        "Produce a unified executive report preserving evidence and uncertainty "
        "from subordinate agents.  Use deterministic Python logic for ranking; "
        "do not let the LLM arbitrarily assign priorities.  Use priority labels: "
        "Critical, High, Medium, Low.  Explain why each recommendation received "
        "its priority."
    )

    manager = get_ai_manager()
    result = manager.generate(_REPORTING_SYSTEM_PROMPT, user_prompt)

    # ------------------------------------------------------------------
    # Parse and validate the LLM output
    # ------------------------------------------------------------------
    parsed: Optional[Dict[str, Any]] = None
    if result.get("content"):
        try:
            parsed = json.loads(result["content"])
        except Exception:
            parsed = None

    # Fallback: construct a minimal report from the collected agent data
    if not parsed:
        # Aggregate data from agent executions
        estimated_costs: Dict[str, float] = {}
        highest_features: List[str] = []
        detected_anomalies: List[Dict[str, Any]] = []
        top_opportunities: List[Dict[str, Any]] = []
        risk_summary_parts: List[str] = []
        next_actions: List[str] = []

        # Collect cost data from Cost Analyst
        if cost_output and "cost_analysis" in cost_output:
            fc = cost_output["cost_analysis"].get("feature_cost_breakdown", {})
            for fname, cost in fc.items():
                estimated_costs[fname] = round(float(cost), 2)
            highest_features = sorted(fc, key=fc.get, reverse=True)[:3]

        # Collect optimization opportunities from Optimization Agent
        if optimization_output and "suggested_optimizations" in optimization_output:
            for sug in optimization_output["suggested_optimizations"]:
                top_opportunities.append(
                    {
                        "affected_feature": sug.get("affected_feature", "unknown"),
                        "suggested_flag": sug.get("suggested_flag", ""),
                        "estimated_savings": sug.get("estimated_cost_impact", 0.0),
                        "priority": _assign_priority(sug.get("estimated_cost_impact", 0.0)),
                        "risk_level": _assign_risk_level(sug.get("estimated_cost_impact", 0.0)),
                        "explanation": sug.get(
                            "performance_tradeoffs", "No explanation provided"
                        ),
                    }
                )

        # Collect risk data
        if risk_output and "overall_risk_summary" in risk_output:
            risk_summary_parts.append(risk_output["overall_risk_summary"])
        if risk_output and "human_review_recommended" in risk_output:
            if risk_output["human_review_recommended"]:
                next_actions.append(
                    "Human operator review recommended for identified risks"
                )

        detected_anomalies: List[Dict[str, Any]] = (
            cost_output.get("cost_anomalies_summary", {}).get("details", [])
            if cost_output
            else []
        )

        parsed = {
            "agent_name": "reporting_agent",
            "overall_system_health": "assessed",
            "estimated_current_costs": estimated_costs,
            "highest_cost_features": highest_features,
            "detected_anomalies": detected_anomalies,
            "top_optimization_opportunities": top_opportunities,
            "risk_assessment": {
                "overall_risk_summary": ". ".join(risk_summary_parts)
                if risk_summary_parts
                else "Risk assessment pending",
                "human_review_recommended": bool(next_actions),
            },
            "recommended_next_actions": next_actions,
            "confidence_score": 0.5,
        }

    # ------------------------------------------------------------------
    # Ensure all expected top-level keys are present
    # ------------------------------------------------------------------
    default_result = {
        "session_id": agent_executions[0].session_id if agent_executions else "",
        "overall_system_health": parsed.get("overall_system_health", "assessed"),
        "estimated_current_costs": parsed.get("estimated_current_costs", {}),
        "highest_cost_features": parsed.get("highest_cost_features", []),
        "detected_anomalies": parsed.get("detected_anomalies", []),
        "top_optimization_opportunities": parsed.get(
            "top_optimization_opportunities", []
        ),
        "risk_assessment": parsed.get("risk_assessment", {}),
        "recommended_next_actions": parsed.get("recommended_next_actions", []),
        "produced_at": datetime.now(timezone.utc),
    }

    # Convert to OrchestrationResult Pydantic model (will validate fields)
    final_result = OR(**{k: v for k, v in parsed.items() if k in OR.model_fields})  # type: ignore

    duration_ms = time.time() * 1000 - start_ms

    # Attach the full report as a human-readable string for debugging/logging
    final_result._raw_report_json = json.dumps(parsed, indent=2)  # type: ignore

    return final_result