"""Optimization Agent for CloudCost Guardian Phase 5.

Responsibility:
- Analyse monitoring and cost reports.
- Identify inefficient workload configurations.
- Suggest relevant Flagsmith configuration changes.
- Compare heavy and lightweight modes.
- Recommend caching where supported by evidence.
- Recommend reduced background-job frequency.
- Recommend analytics sampling changes.
- Recommend reduced polling frequency.

Output:
- Suggested optimization.
- Affected feature.
- Suggested flag.
- Current configuration.
- Proposed configuration.
- Expected resource impact.
- Estimated cost impact.
- Performance trade-offs.
- Explanation.

Only use existing allowlisted Flagsmith flags.

Do not modify flags.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agents.base import AgentInput, AgentOutput, AgentExecution, AgentRecommendation
from app.agents.flag_reference import FLAG_ALLOWLIST, is_allowlisted, validate_flag_name
from app.services.ai_provider import get_ai_manager
from app.services.cost_engine.attribution import attribute_costs_to_features
from app.services.cost_engine.pricing import calculate_costs
from app.core.config import settings


class OptimizationAgentInput(AgentInput):
    """Input for the Optimization Agent.

    The orchestrator supplies monitoring summaries, cost analyses, and
    feature-level attributions.
    """

    monitoring_summary: Dict[str, Any] = Field(
        ..., description="Summary from the Monitoring Agent"
    )
    cost_analysis: Dict[str, Any] = Field(
        ..., description="Summary from the Cost Analyst Agent"
    )
    feature_cost_totals: Dict[str, float] = Field(
        ..., description="Per-feature estimated monthly costs in USD"
    )
    feature_names: List[str] = Field(
        ..., description="List of known feature/workload names"
    )


class OptimizationAgentOutput(AgentOutput):
    """Output of the Optimization Agent.

    This conforms to the Optimization Agent schema in prompts.py.
    """

    suggested_optimizations: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of suggested optimization dicts",
    )


def run_optimization_agent(
    input_data: OptimizationAgentInput,
) -> AgentExecution:
    """Execute the Optimization Agent and return an AgentExecution record."""
    start_ms = time.time() * 1000
    session_id = input_data.session_id
    agent_name = "optimization_agent"

    # ------------------------------------------------------------------
    # Extract key data from the inputs
    # ------------------------------------------------------------------
    monitoring_summary = input_data.monitoring_summary
    cost_analysis = input_data.cost_analysis
    feature_cost_totals = input_data.feature_cost_totals
    feature_names = input_data.feature_names

    # ------------------------------------------------------------------
    # Identify the most expensive features and optimization candidates
    # ------------------------------------------------------------------
    # Sort features by cost descending
    sorted_features = sorted(
        feature_cost_totals.items(), key=lambda x: x[1], reverse=True
    )

    suggested_optimizations: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Generate optimization suggestions per feature
    # ------------------------------------------------------------------
    for feature_name, current_cost in sorted_features:
        if current_cost == 0:
            continue  # skip zero-cost features

        # Determine a flag to reference for this feature
        flag_map: Dict[str, str] = {
            "recommendation_engine": "recommendation_engine_enabled",
            "image_processing": "image_processing_enabled",
            "background_jobs": "background_jobs_enabled",
            "analytics_engine": "analytics_engine_enabled",
            "notifications": "notifications_enabled",
        }
        suggested_flag = flag_map.get(feature_name, "caching_enabled")

        # Ensure the flag is allowlisted
        if not is_allowlisted(suggested_flag):
            suggested_flag = "caching_enabled"  # fallback

        # ------------------------------------------------------------------
        # Build a simple optimization suggestion based on the feature type
        # ------------------------------------------------------------------
        if feature_name == "image_processing":
            # Suggestion: switch from heavy to lightweight mode
            current_cfg = "heavy mode (recommendation_heavy_mode=true)"
            proposed_cfg = "lightweight mode (lightweight_processing_enabled=true)"
            # Estimate cost impact: assume 30-50% reduction
            estimated_cost_reduction = current_cost * 0.40
            proposed_cost = current_cost - estimated_cost_reduction
            resource_impact = "CPU usage reduced ~40%, per-image latency may increase slightly"
            performance_tradeoff = "Slightly slower image processing, but overall cost reduction"
            estimated_savings = round(max(0.0, current_cost - proposed_cost), 2)

        elif feature_name == "background_jobs":
            # Suggestion: increase job processing interval
            current_cfg = f"interval={settings.MONITORING_INTERVAL_SECONDS}s (default)"
            proposed_cfg = f"interval={settings.MONITORING_INTERVAL_SECONDS * 3}s (reduced frequency)"
            estimated_cost_reduction = current_cost * 0.35
            proposed_cost = current_cost - estimated_cost_reduction
            resource_impact = "CPU and memory usage reduced ~35%"
            performance_tradeoff = "Jobs take up to 3x longer to complete, but queue remains manageable"
            estimated_savings = round(max(0.0, current_cost - proposed_cost), 2)

        elif feature_name == "analytics_engine":
            # Suggestion: reduce analytics sampling rate
            current_cfg = "sampling_rate=1.0 (100%)"
            proposed_cfg = "sampling_rate=0.3 (30%)"
            estimated_cost_reduction = current_cost * 0.30
            proposed_cost = current_cost - estimated_cost_reduction
            resource_impact = "CPU and memory usage reduced ~30%"
            performance_tradeoff = "Some analytics events will be missed; may need re-collection later"
            estimated_savings = round(max(0.0, current_cost - proposed_cost), 2)

        elif feature_name == "notifications":
            # Suggestion: enable caching if not already enabled
            current_cfg = "caching_enabled=false"
            proposed_cfg = "caching_enabled=true"
            # Estimate 20-30% request reduction
            estimated_cost_reduction = current_cost * 0.25
            proposed_cost = current_cost - estimated_cost_reduction
            resource_impact = "Request volume reduced ~25% via cache hits"
            performance_tradeoff = "Cache hits may reduce latency for repeated notifications"
            estimated_savings = round(max(0.0, current_cost - proposed_cost), 2)

        else:
            # Generic fallback
            current_cfg = "default configuration"
            proposed_cfg = "review configuration for potential reductions"
            estimated_cost_reduction = current_cost * 0.10
            proposed_cost = current_cost - estimated_cost_reduction
            resource_impact = "Review overall configuration"
            performance_tradeoff = "To be determined based on specific workload"
            estimated_savings = round(max(0.0, current_cost - proposed_cost), 2)

        # Append the suggestion
        suggestion: Dict[str, Any] = {
            "affected_feature": feature_name,
            "suggested_flag": suggested_flag,
            "current_configuration": current_cfg,
            "proposed_configuration": proposed_cfg,
            "expected_resource_impact": resource_impact,
            "estimated_cost_impact": estimated_savings,
            "performance_tradeoffs": performance_tradeoff,
            "evidence_refs": [],
        }
        suggested_optimizations.append(suggestion)

    # ------------------------------------------------------------------
    # Invoke the LLM to review and potentially refine the suggestions
    # ------------------------------------------------------------------
    data_summary = (
        f"Monitoring summary: {monitoring_summary}\n"
        f"Cost analysis: {cost_analysis}\n"
        f"Feature cost totals: {feature_cost_totals}\n"
        f"Feature names: {feature_names}\n"
        f"Suggested optimizations so far: {suggested_optimizations}"
    )

    user_prompt = (
        "Monitoring and cost data:\n"
        f"{data_summary}\n\n"
        "Please review the suggested optimizations and return a JSON object with "
        "\"suggested_optimizations\" key containing the (possibly refined) list.  "
        "Ensure every suggested_flag is one of the allowlisted flags: "
        f"{', '.join(sorted(FLAG_ALLOWLIST))}."
    )

    manager = get_ai_manager()
    result = manager.generate(
        "You are an Optimization Agent for CloudCost Guardian. "
        "Review and refine the suggested optimizations.  Ensure all suggested flags "
        "are in the allowlist.  Return only valid JSON.",
        user_prompt,
    )

    # ------------------------------------------------------------------
    # Parse and validate the LLM output
    # ------------------------------------------------------------------
    parsed: Optional[Dict[str, Any]] = None
    if result.get("content"):
        try:
            parsed = json.loads(result["content"])
        except Exception:
            parsed = None

    # If the LLM output is valid, use it to replace/review our suggestions
    if parsed and isinstance(parsed, dict):
        llm_suggestions = parsed.get("suggested_optimizations", [])
        if llm_suggestions:
            # Use LLM suggestions as the primary output, but ensure flags are allowlisted
            cleaned_suggestions: List[Dict[str, Any]] = []
            for ls in llm_suggestions:
                flag = ls.get("suggested_flag", "")
                if is_allowlisted(flag):
                    # Remove any extra keys that might cause Pydantic issues
                    cleaned = {k: v for k, v in ls.items() if k in {
                        "affected_feature",
                        "suggested_flag",
                        "current_configuration",
                        "proposed_configuration",
                        "expected_resource_impact",
                        "estimated_cost_impact",
                        "performance_tradeoffs",
                        "evidence_refs",
                    }}
                    cleaned_suggestions.append(cleaned)
                else:
                    # Replace with a safe fallback
                    cleaned_suggestions.append(
                        {
                            "affected_feature": ls.get("affected_feature", "unknown"),
                            "suggested_flag": "caching_enabled",
                            "current_configuration": ls.get("current_configuration", ""),
                            "proposed_configuration": ls.get("proposed_configuration", ""),
                            "expected_resource_impact": ls.get(
                                "expected_resource_impact", ""
                            ),
                            "estimated_cost_impact": ls.get("estimated_cost_impact", 0.0),
                            "performance_tradeoffs": ls.get(
                                "performance_tradeoffs", ""
                            ),
                            "evidence_refs": ls.get("evidence_refs", []),
                        }
                    )
            suggested_optimizations = cleaned_suggestions
        else:
            # LLM returned no suggestions; use our deterministic base
            pass

    # ------------------------------------------------------------------
    # Ensure all suggested flags are allowlisted; reject any that aren't
    # ------------------------------------------------------------------
    cleaned_suggestions: List[Dict[str, Any]] = []
    for sug in suggested_optimizations:
        flag = sug.get("suggested_flag", "")
        if is_allowlisted(flag):
            cleaned_suggestions.append(sug)
        else:
            # Replace with a safe fallback
            cleaned_suggestion = dict(sug)
            cleaned_suggestion["suggested_flag"] = "caching_enabled"
            cleaned_suggestions.append(cleaned_suggestion)

    output_data: Dict[str, Any] = {
        "agent_name": agent_name,
        "suggested_optimizations": cleaned_suggestions,
    }

    duration_ms = time.time() * 1000 - start_ms

    # ------------------------------------------------------------------
    # Build AgentExecution record, including recommendations as AgentRecommendation
    # ------------------------------------------------------------------
    recommendations: List[AgentRecommendation] = []
    for i, sug in enumerate(cleaned_suggestions):
        rec = AgentRecommendation(
            session_id=session_id,
            agent_name=agent_name,
            feature_name=sug["affected_feature"],
            recommendation_type="configuration_change",
            suggested_flag=sug["suggested_flag"],
            current_value=True,  # will be evaluated against actual Flagsmith state
            proposed_value=False,  # placeholder; the flag flip is deferred
            estimated_savings=sug.get("estimated_cost_impact"),
            priority=_assign_priority(sug.get("estimated_cost_impact", 0.0)),
            risk_level=_assign_risk_level(sug.get("estimated_cost_impact", 0.0)),
            confidence_score=output_data.get("confidence_score", 0.5),
            evidence_json={"metric_snapshot": sug.get("evidence_refs", [])},
            explanation=sug.get("performance_tradeoffs", "No explanation provided"),
        )
        recommendations.append(rec)

    # ------------------------------------------------------------------
    # Return the AgentExecution record
    # ------------------------------------------------------------------
    execution = AgentExecution(
        session_id=session_id,
        agent_name=agent_name,
        status="completed",
        input_summary={
            "monitoring_summary_keys": list(monitoring_summary.keys())
            if monitoring_summary
            else [],
            "cost_analysis_keys": list(cost_analysis.keys()) if cost_analysis else [],
            "feature_cost_totals_count": len(feature_cost_totals),
            "feature_names": feature_names,
        },
        output_json=output_data,
        confidence_score=output_data.get("confidence_score"),
        execution_duration_ms=duration_ms,
        error_message=None,
        # Store recommendations and risk evaluations as extra attributes
        # (the AgentExecution Pydantic model doesn't have these fields,
        # but we can access them via the __dict__ or add them dynamically)
        recommendations=recommendations,
    )

    return execution


def _assign_priority(estimated_savings: float) -> str:
    """Assign a priority label based on estimated savings (deterministic)."""
    if estimated_savings >= 50.0:
        return "Critical"
    if estimated_savings >= 20.0:
        return "High"
    if estimated_savings >= 10.0:
        return "Medium"
    return "Low"


def _assign_risk_level(estimated_savings: float) -> str:
    """Assign a risk level based on savings (deterministic heuristic)."""
    if estimated_savings >= 50.0:
        return "high"
    if estimated_savings >= 20.0:
        return "medium"
    return "low"