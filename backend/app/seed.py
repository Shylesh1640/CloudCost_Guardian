"""Seed the five demonstration workload features into PostgreSQL.

Run automatically at container startup (idempotent: existing features are not
duplicated). These features are what CloudCost Guardian monitors and optimizes.
"""

import logging

from app.database import SessionLocal, engine
from app.models import Base
from app.models.application_feature import ApplicationFeature

logger = logging.getLogger("cloudcost.seed")

FEATURES = [
    {
        "name": "recommendation_engine",
        "display_name": "Recommendation Engine",
        "description": "Generates product/content recommendations with normal and heavy workloads.",
        "flag_key": "recommendation_engine_enabled",
    },
    {
        "name": "image_processing",
        "display_name": "Image Processing",
        "description": "Simulates image-processing workloads; measures CPU time and processing duration.",
        "flag_key": "image_processing_enabled",
    },
    {
        "name": "background_jobs",
        "display_name": "Background Job Processor",
        "description": "Simulates queued background jobs; tracks queue depth and completion.",
        "flag_key": "background_jobs_enabled",
    },
    {
        "name": "analytics_engine",
        "display_name": "Analytics Engine",
        "description": "Simulates analytics calculations; tracks request count, latency, and processing time.",
        "flag_key": "analytics_engine_enabled",
    },
    {
        "name": "notifications",
        "display_name": "Notification Service",
        "description": "Simulates notification workloads; tracks request volume and delivery overhead.",
        "flag_key": "notifications_enabled",
    },
]


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        for feature in FEATURES:
            exists = (
                db.query(ApplicationFeature)
                .filter_by(name=feature["name"])
                .first()
            )
            if not exists:
                db.add(ApplicationFeature(**feature))
        db.commit()
        logger.info("Seeded %d application features", len(FEATURES))
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed()