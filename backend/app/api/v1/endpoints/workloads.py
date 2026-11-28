"""Workload API endpoints (v1) - Demo application endpoints that generate measurable workloads."""

from typing import Optional

from fastapi import APIRouter, Body, HTTPException, Query, status

from app.workloads.registry import workload_registry
from app.workloads.base import WorkloadMetrics

router = APIRouter()


@router.get("", tags=["workloads"])
def list_workloads() -> dict:
    """List all available workload modules."""
    workloads = workload_registry.get_all()
    return {
        "workloads": [
            {
                "name": name,
                "enabled": wl.is_enabled(),
                "flag_key": wl.flag_key,
            }
            for name, wl in workloads.items()
        ]
    }


@router.get("/{name}", tags=["workloads"])
def get_workload(name: str) -> dict:
    """Get workload details."""
    workload = workload_registry.get(name)
    if not workload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workload '{name}' not found",
        )
    return {
        "name": workload.feature_name,
        "flag_key": workload.flag_key,
        "enabled": workload.is_enabled(),
    }


@router.post("/{name}/run", response_model=WorkloadMetrics, tags=["workloads"])
def run_workload(name: str, payload: dict = Body(default=None)) -> WorkloadMetrics:
    """Run a specific workload with a JSON body of workload-specific arguments."""
    workload = workload_registry.get(name)
    if not workload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workload '{name}' not found",
        )

    if not workload.is_enabled():
        return WorkloadMetrics(
            feature_name=name,
            request_count=0,
            metadata={"status": "disabled_by_flag"},
        )

    return workload_registry.run(name, **(payload or {}))


@router.post("/run-all", response_model=dict[str, WorkloadMetrics], tags=["workloads"])
def run_all_workloads(payload: dict = None) -> dict:
    """Run all enabled workloads."""
    payload = payload or {}
    return workload_registry.run_all(**payload)


# Convenience endpoints for each workload with specific parameters
@router.post("/recommendation_engine/generate", response_model=WorkloadMetrics, tags=["workloads"])
def generate_recommendations(
    num_recommendations: int = 10,
    user_id: str = None
) -> WorkloadMetrics:
    """Generate product recommendations."""
    return workload_registry.run(
        "recommendation_engine",
        num_recommendations=num_recommendations,
        user_id=user_id
    )


@router.post("/image_processing/process", response_model=WorkloadMetrics, tags=["workloads"])
def process_images(
    num_images: int = 5,
    image_size_mb: float = 2.0,
    operations: Optional[list[str]] = Query(default=None)
) -> WorkloadMetrics:
    """Process images."""
    return workload_registry.run(
        "image_processing",
        num_images=num_images,
        image_size_mb=image_size_mb,
        operations=operations
    )


@router.post("/background_jobs/enqueue", response_model=WorkloadMetrics, tags=["workloads"])
def enqueue_jobs(
    num_jobs: int = 10,
    job_type: str = "default",
    priority: str = "normal"
) -> WorkloadMetrics:
    """Enqueue and process background jobs."""
    return workload_registry.run(
        "background_jobs",
        num_jobs=num_jobs,
        job_type=job_type,
        priority=priority
    )


@router.post("/analytics_engine/compute", response_model=WorkloadMetrics, tags=["workloads"])
def compute_analytics(
    num_events: int = 1000,
    dimensions: Optional[list[str]] = Query(default=None),
    metrics: Optional[list[str]] = Query(default=None)
) -> WorkloadMetrics:
    """Compute analytics."""
    return workload_registry.run(
        "analytics_engine",
        num_events=num_events,
        dimensions=dimensions,
        metrics=metrics
    )


@router.post("/notifications/send", response_model=WorkloadMetrics, tags=["workloads"])
def send_notifications(
    num_notifications: int = 50,
    channels: Optional[list[str]] = Query(default=None),
    priority: str = "normal"
) -> WorkloadMetrics:
    """Send notifications."""
    return workload_registry.run(
        "notifications",
        num_notifications=num_notifications,
        channels=channels,
        priority=priority
    )