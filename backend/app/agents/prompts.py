"""Prompt templates and Pydantic output schemas for the Phase 5 agents.

All LLM interactions use the existing Ollama primary / Groq fallback provider
from Phase 3.  The prompts are designed to elicit structured JSON that conforms
to the Pydantic schemas defined in ``base.py``.  Deterministic Python logic
handles calculations, validation, and ranking; the LLM is used only for
reasoning, interpretation and explanation.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, StrictStr, model_validator


# ---------------------------------------------------------------------------
# Monitoring Agent prompt & output schema
# ---------------------------------------------------------------------------

_MONITORING_SYSTEM_PROMPT = """You are a Monitoring Agent for CloudCost Guardian.
Analyse the provided monitoring data and return a structured health report.

Guidelines:
- Only use the data provided; do not invent CPU%, memory, request count, or latency values.
- If data is insufficient, set confidence_score to 0 and explain what is missing.
- Report resource spikes (e.g. CPU > 80% sustained), inactive workloads,
  and any unusual consumption you can confirm from the data.
- Include evidence references (metric IDs or snapshot numbers) for every claim.

JSON schema (must be exact):
{
  "agent_name": "monitoring_agent",
  "resource_health_report": {
    "cpu_utilization": { "average": number, "peak": number, "recent_trend": "up|down|stable|unknown" },
    "memory_utilization": { "average_mb": number, "peak_mb": number, "recent_trend": "up|down|stable|unknown" },
    "request_volume": { "average_per_window": number, "recent_trend": "up|down|stable|unknown" },
    "latency_ms": { "average": number, "peak": number, "recent_trend": "up|down|stable|unknown" },
    "inactive_workloads": ["workload_name", ...],
    "resource_spikes": [
      { "workload": "workload_name", "metric": "cpu|memory|requests|latency",
        "value": number, "threshold_triggered": number, "window": "recent" }
    ]
  },
  "detected_issues": ["short_issue_description", ...],
  "supporting_metric_evidence": { "key": "value", ... },
  "confidence_score": 0.0-1.0
}
"""

_MONITORING_USER_PROMPT_TEMPLATE = """Monitoring data (most recent window per feature):

{monitoring_data}

Please produce the JSON object above.  If you cannot produce a full report because
data is missing, set confidence_score = 0 and include an "explanation" field
describing what is missing.
"""


# ---------------------------------------------------------------------------
# Cost Analyst Agent prompt & output schema
# ---------------------------------------------------------------------------

_COST_ANALYST_SYSTEM_PROMPT = """You are a Cost Analyst Agent for CloudCost Guardian.
Analyse feature-level cost data and return a financial analysis.

Guidelines:
- Only use values that originate from the Cost Intelligence Engine (Phase 4).
- All monetary figures must be traceable to configured pricing assumptions.
- If cost data is insufficient, set confidence_score to 0 and explain what is missing.
- Identify the most expensive features, cost trends, and potential savings
  opportunities.  Do not claim savings as verified unless the data supports it.

JSON schema (must be exact):
{
  "agent_name": "cost_analyst_agent",
  "cost_analysis": {
    "total_estimated_monthly_cost": number,
    "feature_cost_breakdown": { "feature_name": number, ... },
    "most_expensive_feature": "feature_name",
    "cost_trend": "increasing|decreasing|stable|insufficient_data",
    "potential_savings_opportunities": [
      { "feature": "feature_name", "description": "description", "estimated_monthly_savings": number }
    ]
  },
  "cost_anomalies_summary": { "anomalies_detected": number, "details": ["description", ...] },
  "supporting_financial_evidence": { "key": "value", ... },
  "confidence_score": 0.0-1.0
}
"""

_COST_ANALYST_USER_PROMPT_TEMPLATE = """Cost and monitoring data:

{cost_data}

Please produce the JSON object above.  If you cannot produce a full analysis because
data is missing, set confidence_score = 0 and include an "explanation" field
describing what is missing.
"""


# ---------------------------------------------------------------------------
# Optimization Agent prompt & output schema
# ---------------------------------------------------------------------------

_OPTIMIZATION_SYSTEM_PROMPT = """You are an Optimization Agent for CloudCost Guardian.
Analyse monitoring and cost reports and suggest Flagsmith configuration changes.

Guidelines:
- Only reference flags that exist in the Phase-2 allowlist:
  recommendation_engine_enabled, image_processing_enabled,
  background_jobs_enabled, analytics_engine_enabled, notifications_enabled,
  lightweight_processing_enabled, caching_enabled,
  high_frequency_polling_enabled, recommendation_heavy_mode,
  image_batch_size, job_processing_interval, max_concurrent_jobs,
  analytics_complexity, analytics_sampling_rate,
  notification_batching_enabled, notification_channels.
- Never suggest modifying a flag that is not in this allowlist.
- Base suggestions on the provided monitoring and cost evidence.
- For every suggestion include: current configuration, proposed configuration,
  expected resource impact, estimated cost impact, and performance trade-offs.
- Do not mark an optimization safe merely because it reduces estimated cost.

JSON schema (must be exact):
{
  "agent_name": "optimization_agent",
  "suggested_optimizations": [
    {
      "affected_feature": "workload_name",
      "suggested_flag": "flag_name_from_allowlist",
      "current_configuration": "description",
      "proposed_configuration": "description",
      "expected_resource_impact": "brief description",
      "estimated_cost_impact": number,  // monthly USD savings (may be None if hypothetical)
      "performance_tradeoffs": "brief description",
      "evidence_refs": ["metric_id", "snapshot_id", ...]
    }
  ],
  "confidence_score": 0.0-1.0
}
"""

_OPTIMIZATION_USER_PROMPT_TEMPLATE = """Monitoring and cost data:

{data}

Please produce the JSON object above.  If you cannot produce suggestions because
data is insufficient, set confidence_score = 0 and include an "explanation" field
describing what is missing.
"""


# ---------------------------------------------------------------------------
# Risk Assessment Agent prompt & output schema
# ---------------------------------------------------------------------------

_RISK_SYSTEM_PROMPT = """You are a Risk Assessment Agent for CloudCost Guardian.
Evaluate the risks of optimization recommendations.

Guidelines:
- Evaluate each optimization for possible performance degradation,
  service interruptions, and operational impact.
- Do not mark an optimization safe merely because it reduces estimated cost.
- Assign a risk level: low, medium, or high.
- Provide a risk explanation, potential negative impact, and suggested safeguards.
- Include a confidence score and whether human review is recommended.

JSON schema (must be exact):
{
  "agent_name": "risk_assessment_agent",
  "risk_evaluations": [
    {
      "recommendation_id": "unique_id",
      "risk_level": "low|medium|high",
      "risk_explanation": "human-readable explanation",
      "potential_negative_impact": "what could go wrong",
      "suggested_safeguards": ["action", ...],
      "human_review_recommended": boolean,
      "confidence_score": 0.0-1.0
    }
  ],
  "overall_risk_summary": "summary statement",
  "confidence_score": 0.0-1.0
}
"""

_RISK_USER_PROMPT_TEMPLATE = """Optimization suggestions and risk data:

{data}

Please produce the JSON object above.
"""


# ---------------------------------------------------------------------------
# Reporting Agent prompt & output schema
# ---------------------------------------------------------------------------

_REPORTING_SYSTEM_PROMPT = """You are a Reporting Agent for CloudCost Guardian.
Combine the outputs from all other agents into a unified executive report.

Guidelines:
- Preserve the evidence and uncertainty supplied by other agents.
- Remove duplicate recommendations.
- Identify conflicting recommendations.
- Rank optimization opportunities by using deterministic Python logic
  (consider: potential cost reduction, resource improvement, performance impact,
  operational risk, confidence level, quality of evidence).
- Do not allow an LLM to arbitrarily assign the final priority.
- Use the priority labels: Critical, High, Medium, Low.
- Explain why each recommendation received its priority.
- Preserve any "insufficient data" or "confidence score = 0" markers from
  subordinate agents.

JSON schema (must be exact):
{
  "agent_name": "reporting_agent",
  "overall_system_health": "string",
  "estimated_current_costs": { "feature_name": number, ... },
  "highest_cost_features": ["feature_name", ...],
  "detected_anomalies": ["anomaly_description", ...],
  "top_optimization_opportunities": [
    {
      "recommendation_id": "unique_id",
      "affected_feature": "workload_name",
      "suggested_flag": "flag_name",
      "current_value": boolean,
      "proposed_value": boolean,
      "estimated_savings": number | null,
      "priority": "Critical|High|Medium|Low",
      "risk_level": "low|medium|high",
      "confidence_score": number,
      "explanation": "string"
    }
  ],
  "risk_assessment": {
    "overall_risk_summary": "string",
    "human_review_recommended": boolean
  },
  "recommended_next_actions": ["action_string", ...],
  "confidence_score": 0.0-1.0
}
"""

_REPORTING_USER_PROMPT_TEMPLATE = """All agent outputs:

{agent_outputs}

Please produce the JSON object above.  Preserve evidence and uncertainty from
subordinate agents.  Use deterministic Python logic for ranking;
do not let the LLM arbitrarily assign priorities.
"""


# ---------------------------------------------------------------------------
# Helper: build the agent outputs payload for the Reporting Agent
# ---------------------------------------------------------------------------

def build_agent_outputs_payload(
    monitoring_output: Dict[str, Any],
    cost_output: Dict[str, Any],
    optimization_output: Dict[str, Any],
    risk_output: Dict[str, Any],
) -> str:
    """Format the four agent outputs into the string the Reporting Agent prompt expects."""
    import json as _json

    payload = {
        "monitoring_agent": _json.dumps(monitoring_output),
        "cost_analyst_agent": _json.dumps(cost_output),
        "optimization_agent": _json.dumps(optimization_output),
        "risk_assessment_agent": _json.dumps(risk_output),
    }
    return _json.dumps(payload)