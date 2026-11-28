"""Application configuration loaded from environment variables.

Uses pydantic-settings so all configuration is explicit, typed, and sourced
from the environment (or a .env file during local development). No secrets are
hardcoded here.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    APP_NAME: str = "CloudCost Guardian"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    API_V1_STR: str = "/api/v1"
    BACKEND_CORS_ORIGINS: str = ""

    # Database
    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/cloudcost_guardian"

    # Flagsmith
    FLAGSMITH_API_URL: str = "http://localhost:8080/api/v1"
    FLAGSMITH_ENVIRONMENT_KEY: str = ""
    FLAGSMITH_ENABLED: bool = True

    # Monitoring engine
    MONITORING_ENABLED: bool = True
    MONITORING_INTERVAL_SECONDS: float = 15.0


settings = Settings()