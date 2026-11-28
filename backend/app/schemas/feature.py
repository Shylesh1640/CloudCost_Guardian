"""Schemas for application features."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class ApplicationFeatureBase(BaseModel):
    name: str
    display_name: str
    description: Optional[str] = None
    flag_key: Optional[str] = None
    is_active: bool = True


class ApplicationFeatureCreate(ApplicationFeatureBase):
    pass


class ApplicationFeatureUpdate(BaseModel):
    display_name: Optional[str] = None
    description: Optional[str] = None
    flag_key: Optional[str] = None
    is_active: Optional[bool] = None


class ApplicationFeatureOut(ApplicationFeatureBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)