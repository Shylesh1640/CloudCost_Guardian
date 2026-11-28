"""Schemas for feature flags."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class FlagBase(BaseModel):
    name: str
    enabled: bool
    value: Optional[Any] = None
    description: Optional[str] = None


class FlagOut(FlagBase):
    model_config = ConfigDict(from_attributes=True)

    is_default: bool = False


class FlagUpdate(BaseModel):
    enabled: Optional[bool] = None
    value: Optional[Any] = None
    description: Optional[str] = None


class FlagValue(BaseModel):
    name: str
    enabled: bool
    value: Any = None
    is_default: bool = False


class FlagChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    flag_name: str
    previous_enabled: Optional[bool] = None
    new_enabled: Optional[bool] = None
    previous_value: Optional[Any] = None
    new_value: Optional[Any] = None
    change_source: str
    changed_by: Optional[str] = None
    reason: Optional[str] = None
    created_at: datetime
