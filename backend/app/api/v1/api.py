"""Aggregate API v1 router."""

from fastapi import APIRouter

from app.api.v1.endpoints import flags, metrics, system, workloads, ai, costs

api_router = APIRouter()

api_router.include_router(system.router, prefix="/system", tags=["system"])
api_router.include_router(metrics.router, prefix="/metrics", tags=["metrics"])
api_router.include_router(flags.router, prefix="/flags", tags=["flags"])
api_router.include_router(workloads.router, prefix="/workloads", tags=["workloads"])
api_router.include_router(ai.router, prefix="/ai", tags=["ai"])
api_router.include_router(costs.router, prefix="/costs", tags=["costs"])