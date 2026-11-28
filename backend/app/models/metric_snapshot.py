"""MetricSnapshot model: a system-level resource sample stored in PostgreSQL.

These rows represent *measured* host/container resource usage collected by the
monitoring engine. They are separate from per-feature metrics so system load and
feature-attributed load are never conflated.
"""

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class MetricSnapshot(Base):
    __tablename__ = "metric_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    cpu_percent: Mapped[float] = mapped_column(Float, nullable=False)
    memory_percent: Mapped[float] = mapped_column(Float, nullable=False)
    memory_used_mb: Mapped[float] = mapped_column(Float, nullable=False)
    disk_percent: Mapped[float] = mapped_column(Float, nullable=False)
    disk_used_mb: Mapped[float] = mapped_column(Float, nullable=False)
    net_sent_mb: Mapped[float] = mapped_column(Float, nullable=False)
    net_recv_mb: Mapped[float] = mapped_column(Float, nullable=False)
    process_count: Mapped[int] = mapped_column(Integer, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
