"""FeatureFlagChange model: audit trail for flag modifications.

Phase 2 only records changes; the approval/apply workflow arrives in a later
phase. Every row preserves the previous and new enabled state and value so a
future rollback can restore the exact prior configuration.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FeatureFlagChange(Base):
    __tablename__ = "feature_flag_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    flag_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    previous_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    new_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    previous_value: Mapped[Any] = mapped_column(JSON, nullable=True)
    new_value: Mapped[Any] = mapped_column(JSON, nullable=True)
    # "manual", "system" or "ai" (AI arrives in a later phase).
    change_source: Mapped[str] = mapped_column(
        String(50), nullable=False, default="manual"
    )
    changed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
