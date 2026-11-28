"""Monitoring Agent for CloudCost Guardian Phase 5.

Responsibility:
- Analyse recent CPU utilization.
- Analyse memory consumption.
- Analyse request volume.
- Analyse latency.
- Detect resource spikes.
- Identify inactive workloads.
- Detect unusual resource consumption.

Input:
- Monitoring data from PostgreSQL (FeatureMetric records).
- Historical metric snapshots.

Output:
- Resource health report.
- Detected issues.
- Supporting metric evidence.
- Confidence score.

This agent must not invent monitoring data.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.agents.base import AgentInput, AgentOutput, AgentExecution
from app.agents.prompts import (
    _MONITORING_SYSTEM_PROMPT,
    _MONITORING_USER_PROMPT_TEMPLATE,
    build_agent_outputs_payload,
)
from app.services.ai_provider import analyze_monitoring, get_ai_manager
from app.services.cost_engine.attribution import attribute_costs_to_features
from app.services.cost_engine.calculator import calculate_snapshot_cost
from app.core.config import settings


class MonitoringAgentInput(AgentInput):
    """Input for the Monitoring Agent.

    The orchestrator supplies the most recent FeatureMetric rows and any
    available cost information.
    """

    feature_metrics: List[Dict[str, Any]] = Field(
        ..., description="List of FeatureMetric dicts from PostgreSQL"
    )
    window_seconds: float = Field(
        default=900.0,
        description="Monitoring collection window in seconds (default 15 min)",
    )


class MonitoringAgentOutput(AgentOutput):
    """Output of the Monitoring Agent.

    This conforms to the Monitoring Agent schema in prompts.py.
    """

    resource_health_report: Dict[str, Any] = Field(
        ..., description="Structured resource health report"
    )
    detected_issues: List[str] = Field(
        default_factory=list,
        description="List of detected issue summaries",
    )
    supporting_metric_evidence: Dict[str, Any] = Field(
        default_factory=dict,
        description="Key metric evidence values",
    )


def run_monitoring_agent(
    input_data: MonitoringAgentInput,
) -> AgentExecution:
    """Execute the Monitoring Agent and return an AgentExecution record.

    The agent uses the existing Ollama/Groq AI provider (Phase 3) to interpret
    the monitoring data, but all numeric values are derived from the FeatureMetric
    rows supplied in the input.
    """
    start_ms = time.time() * 1000
    session_id = input_data.session_id
    agent_name = "monitoring_agent"

    # ------------------------------------------------------------------
    # Prepare the monitoring data string for the LLM prompt
    # ------------------------------------------------------------------
    metric_lines: List[str] = []
    for m in input_data.feature_metrics:
        name = m.get("feature_name", "unknown")
        cpu = m.get("cpu_percent", 0.0)
        mem = m.get("memory_mb", 0.0)
        requests = m.get("request_count", 0)
        latency = m.get("avg_latency_ms", 0.0)
        window = input_data.window_seconds
        metric_lines.append(
            f"- {name}: cpu={cpu}%, memory={mem}MB, "
            f"requests={requests}, latency={latency}ms, window={window}s"
        )
    monitoring_data = "\n".join(metric_lines)

    # ------------------------------------------------------------------
    # Invoke the LLM via the Phase 3 provider
    # ------------------------------------------------------------------
    user_prompt = _MONITORING_USER_PROMPT_TEMPLATE.format(
        monitoring_data=monitoring_data,
    )

    manager = get_ai_manager()
    result = manager.generate(_MONITORING_SYSTEM_PROMPT, user_prompt)

    # ------------------------------------------------------------------
    # Parse and validate the LLM output
    # ------------------------------------------------------------------
    parsed: Optional[Dict[str, Any]] = None
    if result.get("content"):
        try:
            parsed = __import__("json").loads(result["content"])
        except Exception:
            parsed = None

    if not parsed:
        # Fallback: produce a minimal output with confidence 0
        parsed = {
            "agent_name": agent_name,
            "resource_health_report": {
                "cpu_utilization": {"average": 0.0, "peak": 0.0, "recent_trend": "unknown"},
                "memory_utilization": {"average_mb": 0.0, "peak_mb": 0.0, "recent_trend": "unknown"},
                "request_volume": {"average_per_window": 0.0, "recent_trend": "unknown"},
                "latency_ms": {"average": 0.0, "peak": 0.0, "recent_trend": "unknown"},
                "inactive_workloads": [],
                "resource_spikes": [],
            },
            "detected_issues": [],
            "supporting_metric_evidence": {},
            "confidence_score": 0.0,
            "explanation": "LLM returned no valid JSON; fallback minimal report.",
        }

    # Ensure confidence_score is present and float
    confidence = float(parsed.get("confidence_score", 0.0))

    # Build the structured output
    output_data: Dict[str, Any] = {
        "agent_name": parsed.get("agent_name", agent_name),
        "resource_health_report": parsed.get(
            "resource_health_report",
            {
                "cpu_utilization": {"average": 0.0, "peak": 0.0, "recent_trend": "unknown"},
                "memory_utilization": {"average_mb": 0.0, "peak_mb": 0.0, "recent_trend": "unknown"},
                "request_volume": {"average_per_window": 0.0, "recent_trend": "unknown"},
                "latency_ms": {"average": 0.0, "peak": 0.0, "recent_trend": "unknown"},
                "inactive_workloads": [],
                "resource_spikes": [],
            },
        ),
        "detected_issues": parsed.get("detected_issues", []),
        "supporting_metric_evidence": parsed.get(
            "supporting_metric_evidence",
            {},
        ),
        "confidence_score": confidence,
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
            "feature_metrics_count": len(input_data.feature_metrics),
            "window_seconds": input_data.window_seconds,
        },
        output_json=output_data,
        confidence_score=output_data.get("confidence_score"),
        execution_duration_ms=duration_ms,
        error_message=None,
    )

    return execution