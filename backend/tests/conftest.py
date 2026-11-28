"""Shared pytest fixtures and test-only environment defaults.

The environment is configured *before* importing any application module so the
global SQLAlchemy engine points at SQLite and the background monitoring loop /
Flagsmith client stay disabled during tests.
"""

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["MONITORING_ENABLED"] = "false"
os.environ["FLAGSMITH_ENABLED"] = "false"

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.models import Base  # noqa: E402


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
