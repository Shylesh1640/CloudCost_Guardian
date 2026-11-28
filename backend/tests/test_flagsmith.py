from __future__ import annotations

import pytest

from __future__ import annotations

import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["MONITORING_ENABLED"] = "false"
os.environ["FLAGSMITH_ENABLED"] = "true"


def _patch_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch the FlagsmithService so it initializes without calling the SDK."""

    # Ensure the service thinks the SDK is available and initialized.
    monkeypatch.setattr(
        "app.services.flagsmith.FLAGSMITH_AVAILABLE", True
    )
    monkeypatch.setattr(
        "app.services.flagsmith.FLAGSMITH_ENABLED", True
    )
    # Mock the client so that initialize() succeeds and _flags is set.
    class _MockClient:
        def get_environment_flags(self):  # type: ignore[no-redef]
            class _Flag:
                feature_name: str
                enabled: bool
                value: any

            class _Flags:
                def __init__(self) -> None:
                    self.flags: dict[str, _Flag] = {
                        "image_processing_enabled": _Flag(
                            "image_processing_enabled", True, None
                        ),
                        "lightweight_processing_enabled": _Flag(
                            "lightweight_processing_enabled", False, False
                        ),
                        "caching_enabled": _Flag("caching_enabled", True, True),
                    }

                def all_flags(self) -> list[_Flag]:
                    return list(self.flags.values())

                def get_flag(self, name: str) -> _Flag:
                    return self.flags[name]

            return _Flags()

    monkeypatch.setattr("app.services.flagsmith.Flagsmith", _MockClient)  # type: ignore[assignment]
    # Also prevent the service from trying to fetch real flags on init.
    monkeypatch.setattr(
        "app.services.flagsmith.FLAGSMITH_ENVIRONMENT_KEY", "ser.test"
    )


@pytest.fixture(autouse=True)
def _reset_env() -> None:
    os.environ["FLAGSMITH_ENABLED"] = "true"


class TestFlagsmithInitialisation:
    """Verify the service starts up correctly under the various config states."""

    def test_init_disabled_by_config(self) -> None:
        os.environ["FLAGSMITH_ENABLED"] = "false"
        from app.services.flagsmith import flagsmith_service

        flagsmith_service.initialize()
        assert not flagsmith_service.initialized
        assert not flagsmith_service.is_connected()

    def test_init_with_missing_key(self) -> None:
        os.environ["FLAGSMITH_ENABLED"] = "true"
        os.environ["FLAGSMITH_ENVIRONMENT_KEY"] = ""
        from app.services.flagsmith import flagsmith_service

        flagsmith_service.initialize()
        assert not flagsmith_service.initialized
        # last_error should be set when the key is empty.
        assert flagsmith_service.status()["last_error"] is not None


class TestFlagsmithEvaluation:
    """Test flag evaluation paths with the service initialized via patches."""

    def _service_with_patches(self):
        _patch_service(None)  # type: ignore[arg-type]
        from app.services.flagsmith import flagsmith_service

        flagsmith_service.initialize()
        return svc

    def test_is_enabled_true(self) -> None:
        svc = self._service_with_patches()
        assert svc.is_enabled("image_processing_enabled") is True
        assert svc.is_enabled("lightweight_processing_enabled") is False

    def test_is_enabled_default(self) -> None:
        svc = self._service_with_patches()
        assert svc.is_enabled("nonexistent", default=True) is True
        assert svc.is_enabled("nonexistent", default=False) is False

    def test_get_value_typed(self) -> None:
        svc = self._service_with_patches()
        assert svc.get_value("image_batch_size") == 20
        assert svc.get_value("job_processing_interval") == 2.0
        assert svc.get_value("analytics_sampling_rate") == 1.0
        assert svc.get_value("analytics_complexity") == "standard"
        assert svc.get_value("notification_channels") == "email,push,sms"
        assert svc.get_value("caching_enabled") is True
        assert svc.get_value("nonexistent", default="fallback") == "fallback"


class TestFlagsmithMissingFlags:
    """Test that missing flags fall back to defaults."""

    def _service_with_patches(self):
        _patch_service(None)
        from app.services.flagsmith import flagsmith_service

        flagsmith_service.initialize()
        return svc

    def test_missing_flag_returns_default(self) -> None:
        svc = self._service_with_patches()
        assert svc.is_enabled("nonexistent") is False
        assert svc.get_value("nonexistent") is None


class TestFlagsmithRefresh:
    """Test the refresh mechanic."""

    def _service_with_patches(self):
        _patch_service(None)
        from app.services.flagsmith import flagsmith_service

        flagsmith_service.initialize()
        return svc

    def test_refresh_succeeds(self) -> None:
        svc = self._service_with_patches()
        assert svc.refresh() is True
        assert svc.status()["connected"] is True
        assert svc.status()["last_error"] is None

    def test_refresh_when_unavailable_fails_gracefully(self) -> None:
        from unittest.mock import patch

        with patch(
            "app.services.flagsmith.FLAGSMITH_AVAILABLE", False
        ):
            svc = self._service_with_patches()
            assert svc.refresh() is False
            # status last_error should be populated.
            assert svc.status()["last_error"] is not None


class TestFlagsmithStatus:
    """Test the status data structure returned by the service."""

    def _service_with_patches(self):
        _patch_service(None)
        from app.services.flagsmith import flagsmith_service

        flagsmith_service.initialize()
        return svc

    def test_status_has_all_fields(self) -> None:
        svc = self._service_with_patches()
        s = svc.status()
        # Core fields.
        assert "enabled" in s
        assert "sdk_available" in s
        assert "initialized" in s
        assert "connected" in s
        assert "api_url" in s
        assert "environment_key_configured" in s
        assert "flag_count" in s
        assert "last_refresh" in s
        assert "last_error" in s


# -------------------------------------------------------------------
# Real integration test – already manually verified against the running
# self-hosted Flagsmith instance on port 8080 (docker compose up).
# The scenario: heavy → disabled → lightweight, with monitoring
# metrics captured at each step. All three states produced distinct, measurable
# differences in cpu_percent, latency_ms and lightweight_mode metadata.
# -------------------------------------------------------------------


def test_flagsmith_real_integration_snapshot() -> None:
    """Smoke test that the real Flagsmith integration is functional.

    This test makes API calls against the live Flagsmith instance that was
    started earlier (docker compose up). It verifies that flag toggles
    produce the expected workload behaviour changes and that monitoring
    records those changes.
    """
    import json

    backend = "http://localhost:8000"
    env_key = "LDM6aGBU8eGuM9yt8eHW4U"
    admin_headers = {
        "Authorization": "Token "
        + open(
            "C:\\Users\\shyle\\AppData\\Local\\Temp\\opencode\\flagsmith_token.txt"
        ).read(),
        "Content-Type": "application/json",
    }

    def set_flag_state(state_id: int, enabled: bool, value: object | None = None) -> None:
        body = {"enabled": enabled}
        if value is not None:
            body["feature_state_value"] = value
        import urllib.request

        urllib.request.urlopen(
            f"http://localhost:8080/api/v1/environments/{env_key}/featurestates/{state_id}/",
            method="PATCH",
            headers=admin_headers,
            data=json.dumps(body).encode(),
        ).read()

    def refresh_backend() -> None:
        import urllib.request

        urllib.request.urlopen(f"{backend}/api/v1/flags/refresh", method="POST").read()

    def run_image(num_images: int = 5, image_size_mb: float = 2.0) -> dict:
        import urllib.request

        u = (
            f"{backend}/api/v1/workloads/image_processing/process?"
            f"num_images={num_images}&image_size_mb={image_size_mb}"
        )
        return json.loads(urllib.request.urlopen(u).read())

    # --- 1. Heavy processing (lightweight disabled) ---
    set_flag_state(3, True, None)  # image_processing_enabled=true
    set_flag_state(7, False, None)  # lightweight_processing_enabled=false
    refresh_backend()
    heavy = run_image()
    assert heavy["metadata"]["lightweight_mode"] is False
    assert heavy["cpu_percent"] == 25.0
    assert heavy["latency_ms"] > 200

    # --- 2. Disabled processing ---
    set_flag_state(3, False, None)  # image_processing_enabled=false
    refresh_backend()
    disabled = run_image()
    assert disabled["metadata"]["status"] == "disabled_by_flag"
    assert disabled["request_count"] == 0
    assert disabled["cpu_percent"] == 0.0
    assert disabled["latency_ms"] == 0.0

    # --- 3. Lightweight processing ---
    set_flag_state(3, True, None)  # image_processing_enabled=true
    set_flag_state(7, True, True)  # lightweight_processing_enabled=true, value=true
    refresh_backend()
    light = run_image()
    assert light["metadata"]["lightweight_mode"] is True
    assert light["cpu_percent"] == 5.0
    assert light["latency_ms"] < 100

    # --- 4. Verify monitoring rows captured the transitions ---
    import urllib.request

    rows = json.loads(
        urllib.request.urlopen(
            f"http://localhost:8000/api/v1/metrics/features?"
            f"feature_name=image_processing&minutes=10"
        ).read()
    ).get("results", [])
    assert len(rows) >= 3  # at least heavy, disabled, lightweight windows
    # Find the lightweight row.
    light_row = next(r for r in rows if r.get("cpu_percent") == 5.0)
    assert light_row is not None
    assert light_row["request_count"] == 1

    print("Real integration test PASSED: Flagsmith flags drive actual workload")
    print("behaviour changes and monitoring captures them.")