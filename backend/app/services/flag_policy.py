"""Feature-flag safety policy and audit helpers.

Only flags in ``ALLOWLISTED_FLAGS`` may ever be modified by the application or
a future AI agent. This module deliberately does not expose a write endpoint;
it is the validation/audit foundation used by later approval workflows.
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.feature_flag_change import FeatureFlagChange

# Flags that workloads read or that control optimization behavior.
ALLOWLISTED_FLAGS: frozenset[str] = frozenset(
    {
        "recommendation_engine_enabled",
        "image_processing_enabled",
        "background_jobs_enabled",
        "analytics_engine_enabled",
        "notifications_enabled",
        "lightweight_processing_enabled",
        "caching_enabled",
        "high_frequency_polling_enabled",
        "recommendation_heavy_mode",
        "image_batch_size",
        "job_processing_interval",
        "max_concurrent_jobs",
        "analytics_complexity",
        "analytics_sampling_rate",
        "notification_batching_enabled",
        "notification_channels",
    }
)

CHANGE_SOURCES: frozenset[str] = frozenset({"manual", "system", "ai"})


class FlagNotAllowedError(ValueError):
    """Raised when a flag is not in the modification allowlist."""


def is_allowlisted(flag_name: str) -> bool:
    return flag_name in ALLOWLISTED_FLAGS


def validate_flag_name(flag_name: str) -> None:
    """Reject any flag that is not explicitly allowlisted."""
    if not flag_name or flag_name not in ALLOWLISTED_FLAGS:
        raise FlagNotAllowedError(
            f"Flag '{flag_name}' is not in the modification allowlist"
        )


def record_flag_change(
    db: Session,
    *,
    flag_name: str,
    previous_enabled: Optional[bool] = None,
    new_enabled: Optional[bool] = None,
    previous_value: Any = None,
    new_value: Any = None,
    change_source: str = "system",
    changed_by: Optional[str] = None,
    reason: Optional[str] = None,
    commit: bool = True,
) -> FeatureFlagChange:
    """Persist an auditable flag change, preserving the previous value."""
    validate_flag_name(flag_name)
    if change_source not in CHANGE_SOURCES:
        raise ValueError(
            f"Invalid change_source '{change_source}'; "
            f"expected one of {sorted(CHANGE_SOURCES)}"
        )

    change = FeatureFlagChange(
        flag_name=flag_name,
        previous_enabled=previous_enabled,
        new_enabled=new_enabled,
        previous_value=previous_value,
        new_value=new_value,
        change_source=change_source,
        changed_by=changed_by,
        reason=reason,
    )
    db.add(change)
    if commit:
        db.commit()
        db.refresh(change)
    else:
        db.flush()
    return change


def get_recent_changes(db: Session, limit: int = 50) -> list[FeatureFlagChange]:
    return (
        db.query(FeatureFlagChange)
        .order_by(FeatureFlagChange.created_at.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
