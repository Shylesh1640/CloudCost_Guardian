"""Flagsmith feature flag service.

Wraps the installed Flagsmith SDK (5.4.x). The SDK exposes environment-key
evaluation through ``Flagsmith.get_environment_flags()`` returning a ``Flags``
object with ``is_feature_enabled``, ``get_feature_value``, ``get_flag`` and
``all_flags``. Configuration is refreshed with ``update_environment()``.

Integration failures are never reported as successful evaluations: they are
logged, recorded in ``last_error`` and exposed through ``status()`` so callers
can distinguish an unavailable Flagsmith instance from a disabled feature.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

try:  # pragma: no cover - import guard is exercised by tests via monkeypatch
    from flagsmith import Flagsmith
    from flagsmith.exceptions import FlagsmithFeatureDoesNotExistError
    from flagsmith.models import Flags

    FLAGSMITH_AVAILABLE = True
except ImportError:  # pragma: no cover
    Flagsmith = None  # type: ignore[assignment]
    Flags = None  # type: ignore[assignment]

    class FlagsmithFeatureDoesNotExistError(Exception):  # type: ignore[no-redef]
        """Fallback used when the SDK is not installed."""

    FLAGSMITH_AVAILABLE = False

from app.core.config import settings

logger = logging.getLogger("cloudcost.flagsmith")


class FlagsmithService:
    """Thin, typed wrapper around the Flagsmith SDK."""

    def __init__(self) -> None:
        self._client: Optional[Any] = None
        self._flags: Optional[Any] = None
        self._initialized = False
        self._last_refresh: Optional[datetime] = None
        self._last_error: Optional[str] = None

    @property
    def initialized(self) -> bool:
        return self._initialized

    def is_connected(self) -> bool:
        """True when the client is initialized and the last fetch succeeded."""
        return (
            self._initialized
            and self._last_refresh is not None
            and self._last_error is None
        )

    def initialize(self) -> None:
        """Create the SDK client and perform an initial flag fetch."""
        if not settings.FLAGSMITH_ENABLED:
            logger.info("Flagsmith integration disabled by configuration")
            return

        if not FLAGSMITH_AVAILABLE:
            self._last_error = "Flagsmith SDK not installed"
            logger.warning("Flagsmith SDK not installed - integration disabled")
            return

        if not settings.FLAGSMITH_ENVIRONMENT_KEY:
            self._last_error = "FLAGSMITH_ENVIRONMENT_KEY is not set"
            logger.warning(
                "FLAGSMITH_ENVIRONMENT_KEY not set - Flagsmith integration will not work"
            )
            return

        try:
            self._client = Flagsmith(
                environment_key=settings.FLAGSMITH_ENVIRONMENT_KEY,
                api_url=settings.FLAGSMITH_API_URL,
                enable_local_evaluation=True,
                environment_refresh_interval_seconds=10,
                request_timeout_seconds=10,
            )
            self._initialized = True
            if self._fetch_flags():
                logger.info(
                    "Flagsmith client initialized (api_url=%s, flags=%d)",
                    settings.FLAGSMITH_API_URL,
                    self._flag_count(),
                )
            else:
                logger.warning(
                    "Flagsmith client created but initial flag fetch failed; "
                    "flags will use workload defaults until refresh succeeds"
                )
        except Exception as exc:  # noqa: BLE001 - surfaced via status()
            self._client = None
            self._initialized = False
            self._last_error = str(exc)
            logger.error("Failed to initialize Flagsmith client: %s", exc)

    def _flag_count(self) -> int:
        if self._flags is None:
            return 0
        try:
            return len(self._flags.all_flags())
        except Exception:  # noqa: BLE001 - defensive; status must not raise
            return 0

    def _fetch_flags(self) -> bool:
        """Fetch the current environment flags and update refresh metadata."""
        if not self._client:
            return False
        try:
            self._flags = self._client.get_environment_flags()
            self._last_refresh = datetime.now(timezone.utc)
            self._last_error = None
            return True
        except Exception as exc:  # noqa: BLE001 - surfaced via status()
            self._last_error = str(exc)
            logger.warning("Failed to fetch Flagsmith flags: %s", exc)
            return False

    def _get_flag(self, flag_name: str) -> Optional[Any]:
        if not self._initialized or not self._client:
            return None
        if self._flags is None:
            if not self._fetch_flags():
                return None
        elif self._last_error is not None and self._last_refresh is not None:
            # Retry a failed refresh at most every 10 seconds without blocking
            # every workload call on a dead Flagsmith instance.
            age = (datetime.now(timezone.utc) - self._last_refresh).total_seconds()
            if age >= 10:
                self._fetch_flags()
        try:
            return self._flags.get_flag(flag_name)
        except FlagsmithFeatureDoesNotExistError:
            logger.warning("Feature flag '%s' does not exist in Flagsmith", flag_name)
            return None
        except Exception as exc:  # noqa: BLE001 - surfaced via status()
            self._last_error = str(exc)
            logger.warning("Error evaluating flag '%s': %s", flag_name, exc)
            return None

    def is_enabled(self, flag_name: str, default: bool = False) -> bool:
        """Evaluate a boolean flag, falling back to ``default`` when unknown."""
        flag = self._get_flag(flag_name)
        if flag is None:
            return default
        return bool(flag.enabled)

    def get_value(self, flag_name: str, default: Any = None) -> Any:
        """Return a flag's typed value, falling back to ``default``."""
        flag = self._get_flag(flag_name)
        if flag is None:
            return default
        value = flag.value
        return default if value is None else value

    def get_flags(self) -> dict[str, bool]:
        """Return ``{flag_name: enabled}`` for all flags (backwards compatible)."""
        return {
            item["name"]: item["enabled"] for item in self.get_all_flags()
        }

    def get_all_flags(self) -> list[dict[str, Any]]:
        """Return evaluated details for every flag in the environment."""
        if not self._initialized or not self._client:
            return []
        if self._flags is None and not self._fetch_flags():
            return []
        try:
            return [
                {
                    "name": flag.feature_name,
                    "enabled": flag.enabled,
                    "value": flag.value,
                    "description": None,
                    "is_default": bool(getattr(flag, "is_default", False)),
                }
                for flag in self._flags.all_flags()
            ]
        except Exception as exc:  # noqa: BLE001 - surfaced via status()
            self._last_error = str(exc)
            logger.error("Error listing Flagsmith flags: %s", exc)
            return []

    def get_flag_details(self, flag_name: str) -> Optional[dict[str, Any]]:
        """Return details for one flag, or ``None`` if it does not exist."""
        flag = self._get_flag(flag_name)
        if flag is None:
            return None
        return {
            "name": flag_name,
            "enabled": bool(flag.enabled),
            "value": flag.value,
            "description": None,
            "is_default": bool(getattr(flag, "is_default", False)),
        }

    def refresh(self) -> bool:
        """Force an environment refresh from the Flagsmith server."""
        if not self._initialized or not self._client:
            return False
        try:
            self._client.update_environment()
            if not self._fetch_flags():
                return False
            logger.info(
                "Flagsmith flags refreshed (%d flags)", self._flag_count()
            )
            return True
        except Exception as exc:  # noqa: BLE001 - surfaced via status()
            self._last_error = str(exc)
            logger.error("Error refreshing Flagsmith flags: %s", exc)
            return False

    def status(self) -> dict[str, Any]:
        """Return a credential-free snapshot of the integration state."""
        return {
            "enabled": settings.FLAGSMITH_ENABLED,
            "sdk_available": FLAGSMITH_AVAILABLE,
            "initialized": self._initialized,
            "connected": self.is_connected(),
            "api_url": settings.FLAGSMITH_API_URL,
            "environment_key_configured": bool(
                settings.FLAGSMITH_ENVIRONMENT_KEY
            ),
            "flag_count": self._flag_count(),
            "last_refresh": (
                self._last_refresh.isoformat() if self._last_refresh else None
            ),
            "last_error": self._last_error,
        }


# Global instance
flagsmith_service = FlagsmithService()


def get_flagsmith_service() -> FlagsmithService:
    """FastAPI dependency to get the Flagsmith service."""
    return flagsmith_service
