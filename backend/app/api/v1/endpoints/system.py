"""System status and health endpoints (v1)."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.flagsmith import FlagsmithService, get_flagsmith_service

router = APIRouter()


@router.get("/status", tags=["system"])
def system_status(
    flagsmith: FlagsmithService = Depends(get_flagsmith_service),
) -> dict:
    """Overall status including Flagsmith connection/refresh details."""
    fs_status = flagsmith.status()
    operational = fs_status["connected"] or not fs_status["enabled"]
    return {
        "status": "operational" if operational else "degraded",
        "flagsmith": fs_status,
    }


@router.get("/health", tags=["system"])
def system_health(db: Session = Depends(get_db)) -> dict:
    # Deterministic validation that the database is reachable.
    db.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}
