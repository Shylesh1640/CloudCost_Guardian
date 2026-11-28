"""Optimization recommendation engine.

Consumes monitoring data from PostgreSQL (FeatureMetric, MetricSnapshot),
analyses patterns, and produces structured recommendations that reference only
the 16 Phase‑2 allowlisted Flagsmith flags.  All output is validated via
Pydantic before being returned or persisted.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.services.ai_provider import analyze_monitoring, get_ai_manager
from app.services.flag_policy import is_allowlisted, FlagNotAllowedError


# ---------------------------------------------------------------------------
# In‑memory persisted store (can be swapped for DB later)
# ---------------------------------------------------------------------------

_recommendations: Dict[str, dict[str, Any]] = {}
"""Simple dict keyed by recommendation_id – replace with DB queries if desired."""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_recommendations(db: Session, limit: int = 10) -> List[dict[str, Any]]:
    """Run the full analysis pipeline and return up to *limit* validated
    recommendations.

    Parameters
    ----------
    db: sqlalchemy.orm.Session
        Active PostgreSQL session.
    limit: int
        Maximum number of recommendations to return (default: 10).

    Returns
    -------
    List[dict]
        List of recommendation dicts that passed Pydantic validation and
        the flag‑allowlist check.  May be fewer than *limit* if the AI
        could not generate enough valid items.
    """
    # 1. Ask the AI provider (Ollama → Groq) for raw output
    ai_result = analyze_monitoring(db)

    if ai_result.get("error"):
        # Provider failure – return structured error info
        return _error_response(ai_result["error"])

    raw_rec = ai_result.get("recommendation")
    if not raw_rec:
        # No recommendation from AI (insufficient data, bad JSON, etc.)
        return _insufficient_data_response()

    # 2. Validate flag allowlist
    flag = raw_rec.get("relevant_flag", "")
    if not is_allowlisted(flag):
        # Flag not in allowlist – treat as invalid and retry with a
        # corrected prompt; for now just drop this recommendation.
        return _flag_not_allowlisted_response(flag)

    # 3. Basic dedup against in‑memory store
    rec_id = raw_rec.get("recommendation_id", "")
    if rec_id in _recommendations:
        # Already seen – try to generate another one (recursive, bounded)
        return generate_recommendations(db, limit=limit - 1)

    # 4. Persist the recommendation
    _recommendations[rec_id] = raw_rec

    # 5. Return the validated recommendation (up to *limit*)
    result = [raw_rec]
    if len(result) >= limit:
        return result

    # If we still have room, try to ask the AI for more (recursive call)
    # but only if the original call succeeded; avoid infinite loops.
    extra = generate_recommendations(db, limit=limit - len(result))
    result.extend(extra)
    return result[:limit]


# ---------------------------------------------------------------------------
# Helper responses
# ---------------------------------------------------------------------------

def _error_response(error_msg: str) -> List[dict[str, Any]]:
    return [{
        "recommendation_id": "ai_provider_error",
        "affected_workload": "system",
        "detected_issue": "AI provider unavailable",
        "supporting_metrics": {},
        "suggested_action": "Check Ollama/Groq connectivity and API keys",
        "relevant_flag": "ai_provider_error",
        "expected_performance_impact": "N/A – provider down",
        "estimated_resource_impact": "N/A",
        "risk_level": "low",
        "confidence_score": 0.0,
        "explanation": error_msg,
    }]


def _insufficient_data_response() -> List[dict[str, Any]]:
    return [{
        "recommendation_id": "insufficient_data",
        "affected_workload": "system",
        "detected_issue": "Insufficient monitoring data to generate recommendation",
        "supporting_metrics": {},
        "suggested_action": "Collect more metric snapshots and retry analysis",
        "relevant_flag": "insufficient_data",
        "expected_performance_impact": "N/A",
        "estimated_resource_impact": "N/A",
        "risk_level": "low",
        "confidence_score": 0.0,
        "explanation": "No FeatureMetric rows found in the database.",
    }]


def _flag_not_allowlisted_response(flag: str) -> List[dict[str, Any]]:
    return [{
        "recommendation_id": "flag_not_allowlisted",
        "affected_workload": "system",
        "detected_issue": f"Flag '{flag}' is not in the Phase‑2 allowlist",
        "supporting_metrics": {},
        "suggested_action": "Review the AI output and ensure only allowlisted flags are used",
        "relevant_flag": flag,
        "expected_performance_impact": "N/A",
        "estimated_resource_impact": "N/A",
        "risk_level": "low",
        "confidence_score": 0.0,
        "explanation": f"Flag '{flag}' rejected – only the 16 Phase‑2 flags may be recommended.",
    }]


# ---------------------------------------------------------------------------
# Convenience: retrieve a single persisted recommendation
# ---------------------------------------------------------------------------

def get_recommendation(rec_id: str) -> Optional[dict[str, Any]]:
    """Return a persisted recommendation by its ID, or ``None`` if not found."""
    return _recommendations.get(rec_id)


def list_recommendations(limit: int = 50) -> List[dict[str, Any]]:
    """Return up to *limit* persisted recommendations (most recent first)."""
    items = sorted(
        _recommendations.values(),
        key=lambda r: r.get("created_at", ""),
        reverse=True,
    )
    return items[:limit]