"""Feature flags API endpoints (v1).

These endpoints are read-only with respect to flag configuration. They expose
evaluated values and integration status only; a public endpoint that mutates
Flagsmith is intentionally not provided. Mutations will go through the future
approval workflow and the allowlist in ``app.services.flag_policy``.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.flag import FlagChangeOut, FlagOut, FlagValue
from app.services.flag_policy import get_recent_changes
from app.services.flagsmith import FlagsmithService, get_flagsmith_service

router = APIRouter()


def _unavailable(flagsmith: FlagsmithService) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "message": "Flagsmith is unavailable",
            "flagsmith": flagsmith.status(),
        },
    )


@router.get("", response_model=list[FlagOut], tags=["flags"])
def list_flags(
    flagsmith: FlagsmithService = Depends(get_flagsmith_service),
) -> list[FlagOut]:
    """List all flags with their evaluated enabled state and value."""
    if not flagsmith.initialized or not flagsmith.is_connected():
        raise _unavailable(flagsmith)
    return [FlagOut(**item) for item in flagsmith.get_all_flags()]


@router.get("/changes", response_model=list[FlagChangeOut], tags=["flags"])
def list_flag_changes(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[FlagChangeOut]:
    """Read the local flag-change audit trail (no credentials exposed)."""
    return [
        FlagChangeOut.model_validate(change)
        for change in get_recent_changes(db, limit)
    ]


@router.post("/refresh", tags=["flags"])
def refresh_flags(
    flagsmith: FlagsmithService = Depends(get_flagsmith_service),
) -> dict:
    """Force a refresh from Flagsmith and report the integration status."""
    if not flagsmith.initialized:
        raise _unavailable(flagsmith)
    if not flagsmith.refresh():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": "Flagsmith refresh failed",
                "flagsmith": flagsmith.status(),
            },
        )
    return {"refreshed": True, "flagsmith": flagsmith.status()}


@router.get("/{name}", response_model=FlagOut, tags=["flags"])
def get_flag(
    name: str,
    flagsmith: FlagsmithService = Depends(get_flagsmith_service),
) -> FlagOut:
    """Get a specific flag. Missing flags are 404; an outage is 503."""
    if not flagsmith.initialized or not flagsmith.is_connected():
        raise _unavailable(flagsmith)
    details = flagsmith.get_flag_details(name)
    if not details:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Flag '{name}' not found",
        )
    return FlagOut(**details)


@router.get("/{name}/value", response_model=FlagValue, tags=["flags"])
def get_flag_value(
    name: str,
    flagsmith: FlagsmithService = Depends(get_flagsmith_service),
) -> FlagValue:
    """Get a flag's evaluated enabled state and typed value."""
    if not flagsmith.initialized or not flagsmith.is_connected():
        raise _unavailable(flagsmith)
    details = flagsmith.get_flag_details(name)
    if not details:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Flag '{name}' not found",
        )
    return FlagValue(**details)


@router.post("/{name}/evaluate", response_model=FlagValue, tags=["flags"])
def evaluate_flag(
    name: str,
    flagsmith: FlagsmithService = Depends(get_flagsmith_service),
) -> FlagValue:
    """Refresh from Flagsmith and return the freshly evaluated flag."""
    if not flagsmith.initialized:
        raise _unavailable(flagsmith)
    if not flagsmith.refresh():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": "Flagsmith refresh failed",
                "flagsmith": flagsmith.status(),
            },
        )
    details = flagsmith.get_flag_details(name)
    if not details:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Flag '{name}' not found",
        )
    return FlagValue(**details)
