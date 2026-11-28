"""FastAPI dependencies."""

from app.database import SessionLocal, Session


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()