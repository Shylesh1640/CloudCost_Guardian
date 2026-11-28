"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.monitoring.service import MonitoringService
from app.services.flagsmith import flagsmith_service

setup_logging(settings.LOG_LEVEL)
logger = logging.getLogger("cloudcost")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    logger.info("Starting CloudCost Guardian...")

    if settings.FLAGSMITH_ENABLED:
        flagsmith_service.initialize()
        logger.info("Flagsmith service initialized")

    monitoring: MonitoringService | None = None
    if settings.MONITORING_ENABLED:
        monitoring = MonitoringService(settings.MONITORING_INTERVAL_SECONDS)
        await monitoring.start()
    else:
        logger.info("Monitoring engine disabled by configuration")

    yield

    if monitoring is not None:
        await monitoring.stop()
    logger.info("Shutting down CloudCost Guardian...")


app = FastAPI(title=settings.APP_NAME, version="0.1.0", lifespan=lifespan)

app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["system"])
def health() -> dict:
    """Liveness check (no database dependency)."""
    return {"status": "healthy", "service": settings.APP_NAME, "env": settings.APP_ENV}


@app.get("/system/status", tags=["system"])
def system_status() -> dict:
    fs_status = flagsmith_service.status()
    operational = fs_status["connected"] or not fs_status["enabled"]
    return {
        "service": settings.APP_NAME,
        "version": "0.1.0",
        "env": settings.APP_ENV,
        "status": "operational" if operational else "degraded",
        "flagsmith": fs_status,
    }