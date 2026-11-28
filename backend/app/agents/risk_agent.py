"""Risk Assessment Agent for CloudCost Guardian Phase 5.

Responsibility:
- Evaluate the risks of optimization recommendations.
- Identify possible performance degradation.
- Identify potential service interruptions.
- Evaluate whether evidence is sufficient.
- Assess operational impact.
- Assign risk levels.

Output:
- Risk level: low, medium or high.
- Risk explanation.
- Potential negative impact.
- Required safeguards.
- Confidence score.
- Whether human review is recommended.

Do not mark an optimization safe merely because it reduces estimated cost.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agents.base import AgentInput, AgentOutput, AgentExecution
from app.agents.prompts import (
    _RISK_SYSTEM_PROMPT,
    _RISK_USER_PROMPT_TEMPLATE,
)
from app.agents.optimization_agent import AgentRecommendation


class RiskAgentInput(AgentInput):
    """Input for the Risk Assessment Agent.

    The orchestrator supplies the optimization suggestions produced by the
    Optimization Agent and any relevant monitoring/cost context.
    """

    optimization_suggestions: List[Dict[str, Any]] = Field(
        ..., description="List of optimization dicts from the Optimization Agent"
    )
    monitoring_summary: Dict[str, Any] = Field(
        ..., description="Summary from the Monitoring Agent"
    )
    cost_analysis: Dict[str, Any] = Field(
        ..., description="Summary from the Cost Analyst Agent"
    )


class RiskAgentOutput(AgentOutput):
    """Output of the Risk Assessment Agent.

    This conforms to the Risk Assessment Agent schema in prompts.py.
    """

    risk_evaluations: List[Dict[str, Any]] = Field(
        ..., description="List of risk evaluation dicts"
    )
    overall_risk_summary: str = Field(
        ..., description="Aggregate risk summary string"
    )
    human_review_recommended: bool = Field(
        default=False,
        description="Whether a human operator should review the recommendations",
    )


def run_risk_assessment_agent(
    input_data: RiskAgentInput,
) -> AgentExecution:
    """Execute the Risk Assessment Agent and return an AgentExecution record."""
    start_ms = time.time() * 1000
    session_id = input_data.session_id
    agent_name = "risk_assessment_agent"

    # ------------------------------------------------------------------
    # Extract optimization suggestions and cost/monitoring context
    # ------------------------------------------------------------------
    suggestions = input_data.optimization_suggestions
    monitoring_summary = input_data.monitoring_summary
    cost_analysis = input_data.cost_analysis

    # ------------------------------------------------------------------
    # Evaluate risk for each optimization suggestion
    # ------------------------------------------------------------------
    risk_evaluations: List[Dict[str, Any]] = []

    for sug in suggestions:
        flag = sug.get("suggested_flag", "")
        affected_feature = sug.get("affected_feature", "")
        estimated_cost_impact = sug.get("estimated_cost_impact", 0.0)
        resource_impact = sug.get("expected_resource_impact", "")

        # Determine risk level using deterministic heuristics:
        # - High savings + resource degradation → high risk
        # - Medium savings + moderate resource impact → medium risk
        # - Low savings + low resource impact → low risk
        savings = abs(estimated_cost_impact)

        if savings >= 50.0 and ("latency" in resource_impact.lower() or "decrease" in resource_impact.lower()):
            risk_level = "high"
        elif savings >= 20.0 or "reduce" in resource_impact.lower():
            risk_level = "medium"
        else:
            risk_level = "low"

        # Build risk explanation
        explanation_parts: List[str] = []
        if savings >= 30.0:
            explanation_parts.append(
                f"Estimated savings of ${savings:.2f} may significantly reduce resource consumption."
            )
        if "lightweight" in resource_impact.lower():
            explanation_parts.append(
                "Switching to lightweight mode may affect per-operation latency."
            )
        if "reduce" in resource_impact.lower() and "frequency" in resource_impact.lower():
            explanation_parts.append(
                "Reducing frequency may delay task completion."
            )
        if not explanation_parts:
            explanation_parts.append(
                "Risk level determined by cost savings and resource impact heuristics."
            )

        # Determine whether human review is recommended
        human_review = risk_level in ("high", "medium") and savings >= 20.0

        # Potential negative impact
        negative_impact_parts: List[str] = []
        if risk_level in ("high", "medium"):
            negative_impact_parts.append(
                "Possible performance degradation or service delay."
            )
        if "latency" in resource_impact.lower():
            negative_impact_parts.append(
                "Increased latency for affected operations."
            )
        if not negative_impact_parts:
            negative_impact_parts.append(
                "Minimal impact expected based on current data."
            )

        evaluation: Dict[str, Any] = {
            "recommendation_id": sug.get("affected_feature", "unknown"),
            "risk_level": risk_level,
            "risk_explanation": " ".join(explanation_parts),
            "potential_negative_impact": " ".join(negative_impact_parts),
            "suggested_safeguards": _suggest_safeguards(risk_level, resource_impact),
            "human_review_recommended": human_review,
            "confidence_score": 0.7,  # conservative default
        }
        risk_evaluations.append(evaluation)

    # ------------------------------------------------------------------
    # Invoke the LLM to review and potentially refine the risk evaluations
    # ------------------------------------------------------------------
    data_summary = (
        f"Optimization suggestions: {suggestions}\n"
        f"Monitoring summary: {monitoring_summary}\n"
        f"Cost analysis: {cost_analysis}"
    )

    user_prompt = _RISK_USER_PROMPT_TEMPLATE.format(data=data_summary)

    manager = get_ai_manager()
    result = manager.generate(_RISK_SYSTEM_PROMPT, user_prompt)

    # ------------------------------------------------------------------
    # Parse and validate the LLM output
    # ------------------------------------------------------------------
    parsed: Optional[Dict[str, Any]] = None
    if result.get("content"):
        try:
            parsed = json.loads(result["content"])
        except Exception:
            parsed = None

    if parsed and isinstance(parsed, dict):
        # Use LLM output to override/evaluate our deterministic risk levels
        llm_evaluations = parsed.get("risk_evaluations", [])
        if llm_evaluations:
            # Merge: use LLM evaluations where available, fall back to our
            # deterministic ones
            eval_by_feature: Dict[str, Dict[str, Any]] = {}
            for le in llm_evaluations:
                fid = le.get("recommendation_id", "")
                if fid:
                    eval_by_feature[fid] = le
            for re in risk_evaluations:
                fid = re["recommendation_id"]
                if fid in eval_by_feature:
                    # LLM takes precedence
                    merged = eval_by_feature[fid]
                    # Preserve our structure but inject LLM values where non-empty
                    for key in merged:
                        if merged[key] and merged[key] != eval_by_feature[fid].get(key):
                            # LLM value is non-empty, use it
                            re[key] = merged[key]
                else:
                    risk_evaluations.append(le)
        else:
            # No LLM evaluations; keep our deterministic ones
            pass

    # ------------------------------------------------------------------
    # Build the overall risk summary
    # ------------------------------------------------------------------
    high_risk_count = sum(1 for r in risk_evaluations if r.get("risk_level") == "high")
    medium_risk_count = sum(1 for r in risk_evaluations if r.get("risk_level") == "medium")
    overall_risk_summary = (
        f"{high_risk_count} high-risk, {medium_risk_count} medium-risk "
        f"optimizations identified out of {len(risk_evaluations)} total."
    )

    human_review_overall = any(
        r.get("human_review_recommended", False) for r in risk_evaluations
    )

    output_data: Dict[str, Any] = {
        "agent_name": agent_name,
        "risk_evaluations": risk_evaluations,
        "overall_risk_summary": overall_risk_summary,
        "human_review_recommended": human_review_overall,
        "confidence_score": 0.7,
    }

    duration_ms = time.time() * 1000 - start_ms

    # ------------------------------------------------------------------
    # Return the AgentExecution record
    # ------------------------------------------------------------------
    execution = AgentExecution(
        session_id=session_id,
        agent_name=agent_name,
        status="completed",
        input_summary={
            "optimization_suggestions_count": len(suggestions),
            "monitoring_summary_keys": list(monitoring_summary.keys())
            if monitoring_summary
            else [],
            "cost_analysis_keys": list(cost_analysis.keys()) if cost_analysis else [],
        },
        output_json=output_data,
        confidence_score=output_data.get("confidence_score"),
        execution_duration_ms=duration_ms,
        error_message=None,
    )

    # Store risk evaluations on the execution for the orchestrator
    execution.risk_evaluations = risk_evaluations  # type: ignore

    return execution


def _suggest_safeguards(
    risk_level: str,
    resource_impact: str,
) -> List[str]:
    """Return a list of suggested safeguards based on risk level and resource impact."""
    safeguards: List[str] = []
    if risk_level == "high":
        safeguards.extend(
            [
                "Run optimization in a staged environment first",
                "Monitor key metrics for 48 hours after deployment",
                "Prepare rollback plan to restore previous flag values",
                "Schedule deployment during low-traffic window",
            ]
        )
    elif risk_level == "medium":
        safeguards.extend(
            [
                "Monitor key metrics for 24 hours after deployment",
                "Have rollback plan ready",
                "Notify team before flag change",
            ]
        )
    else:
        safeguards.append(
            "Standard monitoring applies; no extra safeguards required"
        )

    if "latency" in resource_impact.lower():
        safeguards.append("Verify latency SLAs after flag change")

    return safeguards