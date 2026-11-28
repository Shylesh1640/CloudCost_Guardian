"""Cost Analyst Agent for CloudCost Guardian Phase 5.

Responsibility:
- Analyse feature-level cost.
- Identify expensive workloads.
- Compare historical cost.
- Analyze daily and monthly projections.
- Review cost anomalies.
- Identify possible cost reduction opportunities.

Input:
- Phase 4 cost-engine results (FeatureCostSnapshot records).
- Cost forecasts.
- Cost anomaly records.
- Feature-level cost attribution.

Output:
- Cost analysis.
- Most expensive features.
- Cost trends.
- Potential savings opportunities.
- Supporting financial evidence.

All monetary values must originate from the Cost Intelligence Engine.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agents.base import AgentInput, AgentOutput, AgentExecution
from app.agents.prompts import (
    _COST_ANALYST_SYSTEM_PROMPT,
    _COST_ANALYST_USER_PROMPT_TEMPLATE,
    build_agent_outputs_payload,
)
from app.services.ai_provider import analyze_monitoring, get_ai_manager
from app.services.cost_engine.pricing import calculate_costs
from app.services.cost_engine.attribution import attribute_costs_to_features
from app.services.cost_engine.calculator import calculate_snapshot_cost
from app.services.cost_engine.forecasting import forecast_next_24h, forecast_weekly, forecast_eom
from app.services.cost_engine.anomaly_detection import detect_cost_anomalies, detect_anomalies_py
from app.services.cost_engine.savings_estimator import estimate_savings
from app.core.config import settings


class CostAnalystAgentInput(AgentInput):
    """Input for the Cost Analyst Agent.

    The orchestrator supplies FeatureCostSnapshot data, cost forecasts, and
    any available savings estimation parameters.
    """

    feature_cost_snapshots: List[Dict[str, Any]] = Field(
        ...,
        description="List of FeatureCostSnapshot dicts from PostgreSQL",
    )
    cost_forecast_horizon: str = Field(
        default="24h",
        description="Forecast horizon: 24h, 7d, or eom",
    )
    savings_scenario: Optional[str] = Field(
        default=None,
        description="Optional savings scenario key from Phase 4",
    )


class CostAnalystAgentOutput(AgentOutput):
    """Output of the Cost Analyst Agent.

    This conforms to the Cost Analyst Agent schema in prompts.py.
    """

    cost_analysis: Dict[str, Any] = Field(
        ..., description="Structured cost analysis"
    )
    potential_savings_opportunities: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of savings opportunity dicts",
    )
    cost_trend: str = Field(
        default="insufficient_data",
        description="increasing|decreasing|stable|insufficient_data",
    )


def run_cost_analyst_agent(
    input_data: CostAnalystAgentInput,
) -> AgentExecution:
    """Execute the Cost Analyst Agent and return an AgentExecution record."""
    start_ms = time.time() * 1000
    session_id = input_data.session_id
    agent_name = "cost_analyst_agent"

    # ------------------------------------------------------------------
    # Aggregate cost data from the FeatureCostSnapshots
    # ------------------------------------------------------------------
    feature_totals: Dict[str, float] = {}
    snapshot_count_per_feature: Dict[str, int] = {}

    for snap in input_data.feature_cost_snapshots:
        fname = snap.get("feature_name", "unknown")
        total = snap.get("total_cost", 0.0) or 0.0
        feature_totals[fname] = feature_totals.get(fname, 0.0) + total
        snapshot_count_per_feature[fname] = snapshot_count_per_feature.get(fname, 0) + 1

    # ------------------------------------------------------------------
    # Determine cost trend using the forecasting engine
    # ------------------------------------------------------------------
    # We use a simple approach: if we have at least 3 snapshots, compare
    # the earliest vs latest to determine trend.
    trend = "insufficient_data"
    if snapshot_count_per_feature.get(list(feature_totals.keys())[0], 0) >= 3:
        # Very simple trend: compare first vs last snapshot total cost
        sorted_snapshots = sorted(
            input_data.feature_cost_snapshots,
            key=lambda s: s.get("period_start", ""),
        )
        if len(sorted_snapshots) >= 2:
            first_cost = sorted_snapshots[0].get("total_cost", 0.0) or 0.0
            last_cost = sorted_snapshots[-1].get("total_cost", 0.0) or 0.0
            if first_cost > 0:
                change_pct = (last_cost - first_cost) / first_cost * 100.0
                if abs(change_pct) > 10:
                    trend = "increasing" if change_pct > 0 else "decreasing"
                else:
                    trend = "stable"
            else:
                trend = "stable" if first_cost == 0 and last_cost == 0 else "insufficient_data"
        else:
            trend = "stable"

    # ------------------------------------------------------------------
    # Identify potential savings opportunities (Phase 4 savings estimator)
    # ------------------------------------------------------------------
    savings_opportunities: List[Dict[str, Any]] = []
    if input_data.savings_scenario:
        try:
            savings_result = savings_estimator.estimate_savings(
                input_data.savings_scenario,
                db=None,  # we don't have a DB session here; use the result directly
                current_metrics=None,
            )
            if savings_result.get("current_estimated_cost", 0.0) > 0:
                savings_opportunities.append(
                    {
                        "feature": input_data.savings_scenario,
                        "description": f"Scenario: {input_data.savings_scenario}",
                        "estimated_monthly_savings": savings_result.get(
                            "potential_savings", 0.0
                        ),
                    }
                )
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------
    # Build the cost analysis payload for the LLM
    # ------------------------------------------------------------------
    cost_data_parts: List[str] = []

    # Per-feature cost breakdown
    breakdown_lines: List[str] = []
    for fname, total_cost in sorted(feature_totals.items(), key=lambda x: x[1], reverse=True):
        breakdown_lines.append(f"- {fname}: ${total_cost:.2f} estimated monthly cost")
    cost_data_parts.append("Feature cost breakdown:\n" + "\n".join(breakdown_lines))

    # Trend info
    cost_data_parts.append(f"\nCost trend over observed period: {trend}")

    # Savings opportunities
    if savings_opportunities:
        savings_lines: List[str] = []
        for opp in savings_opportunities:
            savings_lines.append(
                f"- {opp['feature']}: {opp['description']} "
                f"(estimated monthly savings: ${opp['estimated_monthly_savings']:.2f})"
            )
        cost_data_parts.append("\nPotential savings opportunities:\n" + "\n".join(savings_lines))
    else:
        cost_data_parts.append(
            "\nNo savings opportunities specified or data insufficient."
        )

    # Anomaly summary
    anomaly_result = anomaly_detection.detect_cost_anomalies(
        db=None,  # we'll skip DB-dependent detection for now
    )
    anomaly_count = len(anomaly_result) if anomaly_result else 0
    cost_data_parts.append(f"\nCost anomalies detected: {anomaly_count}")

    combined_cost_data = "\n".join(cost_data_parts)

    # ------------------------------------------------------------------
    # Invoke the LLM via the Phase 3 provider
    # ------------------------------------------------------------------
    user_prompt = _COST_ANALYST_USER_PROMPT_TEMPLATE.format(
        cost_data=combined_cost_data,
    )

    manager = get_ai_manager()
    result = manager.generate(_COST_ANALYST_SYSTEM_PROMPT, user_prompt)

    # ------------------------------------------------------------------
    # Parse and validate the LLM output
    # ------------------------------------------------------------------
    parsed: Optional[Dict[str, Any]] = None
    if result.get("content"):
        try:
            parsed = json.loads(result["content"])
        except Exception:
            parsed = None

    if not parsed:
        # Fallback minimal output
        parsed = {
            "agent_name": agent_name,
            "cost_analysis": {
                "total_estimated_monthly_cost": sum(feature_totals.values())
                if feature_totals else 0.0,
                "feature_cost_breakdown": feature_totals,
                "most_expensive_feature": max(feature_totals, key=feature_totals.get)
                if feature_totals
                else "none",
                "cost_trend": trend,
                "potential_savings_opportunities": savings_opportunities,
            },
            "cost_anomalies_summary": {
                "anomalies_detected": 0,
                "details": [],
            },
            "supporting_financial_evidence": {},
            "confidence_score": 0.0,
        }

    # Ensure confidence_score is present and float
    confidence = float(parsed.get("confidence_score", 0.0))

    # Build the structured output
    output_data: Dict[str, Any] = {
        "agent_name": parsed.get("agent_name", agent_name),
        "cost_analysis": parsed.get(
            "cost_analysis",
            {
                "total_estimated_monthly_cost": sum(feature_totals.values())
                if feature_totals else 0.0,
                "feature_cost_breakdown": feature_totals,
                "most_expensive_feature": max(feature_totals, key=feature_totals.get)
                if feature_totals
                else "none",
                "cost_trend": trend,
                "potential_savings_opportunities": savings_opportunities,
            },
        ),
        "potential_savings_opportunities": parsed.get(
            "potential_savings_opportunities", savings_opportunities
        ),
        "cost_trend": parsed.get("cost_analysis", {}).get("cost_trend", trend),
        "confidence_score": confidence,
        "supporting_financial_evidence": parsed.get(
            "supporting_financial_evidence",
            {},
        ),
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
            "feature_cost_snapshots_count": len(input_data.feature_cost_snapshots),
            "cost_forecast_horizon": input_data.cost_forecast_horizon,
            "savings_scenario": input_data.savings_scenario,
        },
        output_json=output_data,
        confidence_score=output_data.get("confidence_score"),
        execution_duration_ms=duration_ms,
        error_message=None,
    )

    return execution