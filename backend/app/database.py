"""SQLAlchemy database engine, session, and Base dependency.

All database access goes through the get_db() dependency so sessions are
closed deterministically after each request.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models.base import Base

connect_args: dict = {}
if settings.DATABASE_URL.startswith("sqlite"):
    # SQLite is used for local smoke tests; allow the connection to be shared
    # between the API thread and the monitoring worker thread.
    connect_args["check_same_thread"] = False

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,  # recover gracefully from transient DB disconnects
    connect_args=connect_args,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

__all__ = ["engine", "SessionLocal", "Base", "get_db"]


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()