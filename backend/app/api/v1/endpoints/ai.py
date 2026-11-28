"""AI provider and recommendation endpoints (v1)."""

from fastapi import APIRouter, Depends, HTTPException

from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.ai_provider import analyze_monitoring, get_ai_manager
from app.services.recommendation_engine import generate_recommendations, get_recommendation, list_recommendations
from app.schemas.ai_recommendation import RecommendationSchema

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/health", tags=["health"])
def ai_health() -> dict:
    """Return the health status of each AI provider (Ollama primary, Groq fallback)."""
    manager = get_ai_manager()
    return manager.health_check()


@router.post("/analyze", response_model=dict)
def ai_analyze(db: Session = Depends(get_db)) -> dict:
    """Trigger AI analysis of current monitoring data and return recommendations.

    The request flows:
      1. Ollama is attempted first.
      2. If Ollama is unavailable or returns invalid output, Groq is used as fallback.
      3. The AI output is validated against the ``RecommendationSchema`` and the
         Phase‑2 flag allowlist.
      4. Valid recommendations are persisted and returned.

    Returns a dict with:
      - ``content``: the raw LLM output string (or ``None``)
      - ``provider``: which provider generated the output ("ollama" | "groq" | "none")
      - ``recommendation``: a validated ``RecommendationSchema`` dict or ``None``
      - ``error``: human‑readable error string if anything failed
    """
    try:
        # Run the full AI analysis pipeline
        ai_result = analyze_monitoring(db)

        # Build the response
        response: dict = {
            "content": ai_result.get("content"),
            "provider": ai_result.get("provider", "none"),
            "recommendation": None,
            "error": ai_result.get("error"),
        }

        # If we have a validated recommendation, include it
        rec = ai_result.get("recommendation")
        if rec:
            response["recommendation"] = RecommendationSchema(**rec).model_dump()

        return response
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 – surface a clean error
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error during AI analysis: {exc}",
        )


@router.get("/recommendations", tags=["recommendations"])
def ai_recommendations(limit: int = 50, db: Session = Depends(get_db)) -> dict:
    """List persisted recommendations (most recent first)."""
    recs = list_recommendations(limit=limit)
    return {"recommendations": recs, "count": len(recs)}


@router.get("/recommendations/{rec_id}", tags=["recommendations"])
def ai_recommendation_detail(rec_id: str, db: Session = Depends(get_db)) -> dict:
    """Retrieve a specific persisted recommendation by ID."""
    rec = get_recommendation(rec_id)
    if not rec:
        raise HTTPException(
            status_code=404,
            detail=f"Recommendation '{rec_id}' not found",
        )
    return {"recommendation": rec}