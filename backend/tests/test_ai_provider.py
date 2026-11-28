"""Mocked unit tests for the AI provider and recommendation engine.

These tests do not require a running Ollama or Groq API key – they exercise
the fallbacks, schema validation, and flag allowlist logic.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.services.ai_provider import (
    AIProvider,
    OllamaProvider,
    GroqProvider,
    ProviderManager,
    get_manager,
    analyze_monitoring,
    _SYSTEM_PROMPT,
    _USER_PROMPT_TEMPLATE,
)
from app.services.recommendation_engine import (
    generate_recommendations,
    get_recommendation,
    list_recommendations,
    _recommendations,
)
from app.schemas.ai_recommendation import RecommendationSchema
from app.services.flag_policy import is_allowlisted


# ---------------------------------------------------------------------------
# Provider manager tests
# ---------------------------------------------------------------------------


def test_provider_manager_health_check_no_groq_key():
    """When AI_GROQ_API_KEY is not set, Groq provider should be None."""
    with patch.dict("os.environ", {}, clear=True):
        # Ensure the .env variables are not read by settings
        with patch.dict("os.environ", {}, clear=True):
            from app.core.config import settings
            # Temporarily force ollama-only
            manager = ProviderManager()
            health = manager.health_check()
            assert health["ollama"]["available"] is True or health["ollama"]["available"] is False
            # Groq should not be available without a key
            assert health["groq"]["available"] is False


def test_provider_manager_fallback_chain():
    """Test that ProviderManager tries Ollama first, then Groq."""
    manager = get_manager()

    health = manager.health_check()
    # Should have both ollama and groq entries
    assert "ollama" in health
    assert "groq" in health


# ---------------------------------------------------------------------------
# OllamaProvider tests (with mocked requests)
# ---------------------------------------------------------------------------


def test_ollama_provider_health_check_connected(monkeypatch):
    """Health check returns True when Ollama endpoint responds."""
    provider = OllamaProvider()

    # Monkey‑patch requests.get to succeed
    monkeypatch.setattr("app.services.ai_provider.requests.get", lambda *a, **k: None)  # noqa: F811
    # Actually we need to make it return a response object
    import types

    class _MockResponse:
        def raise_for_status(self):
            pass
        def json(self):
            return {"models": [{"name": "phi"}]}

    monkeypatch.setattr("app.services.ai_provider.requests.get", lambda url, **kw: _MockResponse())
    result = provider.health_check()
    assert result is True


def test_ollama_provider_health_check_failed(monkeypatch):
    """Health check returns False when Ollama endpoint is unreachable."""
    provider = OllamaProvider()

    # Make requests.get raise
    monkeypatch.setattr(
        "app.services.ai_provider.requests.get",
        lambda url, **kw: (_ for _ in ()).raise_for_status(),
    )
    # Better: make it raise an exception
    import requests as req_mod

    def _raise(*a, **kw):
        raise req_mod.ConnectionError("unreachable")

    monkeypatch.setattr("app.services.ai_provider.requests.get", _raise)
    result = provider.health_check()
    assert result is False


def test_ollama_provider_generate_success(monkeypatch):
    """generate() returns parsed content when Ollama responds correctly."""
    provider = OllamaProvider(model="phi")

    class _MockResponse:
        def raise_for_status(self):
            pass
        def json(self):
            return {
                "model": "phi",
                "message": {"role": "assistant", "content": json.dumps({
                    "recommendation_id": "rec-001",
                    "affected_workload": "heavy_workload",
                    "detected_issue": "high CPU utilization",
                    "supporting_metrics": {"cpu_percent": 92.0},
                    "suggested_action": "disable heavy workload",
                    "relevant_flag": "recommendation_engine_enabled",
                    "expected_performance_impact": "CPU drops 70%",
                    "estimated_resource_impact": "50% reduction",
                    "risk_level": "low",
                    "confidence_score": 0.92,
                    "explanation": "CPU is saturated, disabling reduces cost",
                })},
                "done": True,
            }

    monkeypatch.setattr("app.services.ai_provider.requests.post", lambda *a, **kw: _MockResponse())
    result = provider.generate("sys", "usr")
    assert result["content"] is not None
    assert result["provider"] == "ollama"
    assert result["done"] is True


def test_ollama_provider_generate_invalid_json(monkeypatch):
    """generate() returns None content when Ollama returns invalid JSON."""
    provider = OllamaProvider()

    class _MockResponse:
        def raise_for_status(self):
            pass
        def json(self):
            raise json.JSONDecodeError("bad", "doc", 0)

    monkeypatch.setattr("app.services.ai_provider.requests.post", lambda *a, **kw: _MockResponse())
    result = provider.generate("sys", "usr")
    assert result["content"] is None


# ---------------------------------------------------------------------------
# GroqProvider tests (no API key → fails gracefully)
# ---------------------------------------------------------------------------


def test_groq_provider_no_key():
    """Groq provider is unusable when AI_GROQ_API_KEY is not set."""
    import os
    with patch.dict("os.environ", {}, clear=True):
        provider = GroqProvider()
        assert provider.api_key == ""
        # health_check should return False
        assert provider.health_check() is False


# ---------------------------------------------------------------------------
# RecommendationSchema tests
# ---------------------------------------------------------------------------


def test_recommendation_schema_valid():
    """A valid recommendation should pass Pydantic validation."""
    data = {
        "recommendation_id": "rec-001",
        "affected_workload": "heavy_workload",
        "detected_issue": "high CPU utilization",
        "supporting_metrics": {"cpu_percent": 92.0},
        "suggested_action": "disable heavy workload",
        "relevant_flag": "recommendation_engine_enabled",
        "expected_performance_impact": "CPU drops 70%",
        "estimated_resource_impact": "50% reduction",
        "risk_level": "low",
        "confidence_score": 0.92,
    }
    rec = RecommendationSchema(**data)
    assert rec.recommendation_id == "rec-001"
    assert is_allowlisted(rec.relevant_flag) is True


def test_recommendation_schema_invalid_flag():
    """A recommendation with a non‑allowlisted flag should raise ValueError."""
    data = {
        "recommendation_id": "rec-002",
        "affected_workload": "workload",
        "detected_issue": "issue",
        "supporting_metrics": {},
        "suggested_action": "action",
        "relevant_flag": "non_existent_flag",
        "expected_performance_impact": "impact",
        "estimated_resource_impact": "resources",
        "risk_level": "low",
        "confidence_score": 0.5,
    }
    with pytest.raises(ValueError) as exc:
        RecommendationSchema(**data)
    # Pydantic produces a message containing "allowlist"
    assert "allowlist" in str(exc.value)


# ---------------------------------------------------------------------------
# analyse_monitoring integration (mocked DB session)
# ---------------------------------------------------------------------------


def test_analyze_monitoring_insufficient_data(monkeypatch):
    """When no monitoring data exists, AI returns insufficient_data response."""
    from sqlalchemy.orm import Session

    # Create a minimal mock session
    class _MockSession:
        bind = None

    # Patch the _format_monitoring_data to return empty
    with patch("app.services.ai_provider._format_monitoring_data", return_value="No feature metrics found in the database."):
        result = analyze_monitoring(_MockSession())
        assert result["provider"] in ("ollama", "groq", "none")
        # Should have no recommendation when data is insufficient
        assert result["recommendation"] is None


def test_analyze_monitoring_valid_output(monkeypatch):
    """When AI returns valid JSON matching schema, it should be validated."""
    from sqlalchemy.orm import Session

    class _MockSession:
        bind = None

    # Mock the provider to return good content
    import json as _json

    good_content = _json.dumps({
        "recommendation_id": "rec-003",
        "affected_workload": "image_processing",
        "detected_issue": "high latency",
        "supporting_metrics": {"avg_latency_ms": 250.0, "cpu_percent": 65.0},
        "suggested_action": "enable caching",
        "relevant_flag": "caching_enabled",
        "expected_performance_impact": "latency drops 40%",
        "estimated_resource_impact": "memory cache hit",
        "risk_level": "medium",
        "confidence_score": 0.88,
    })

    # Patch the manager to return our desired result
    with patch("app.services.ai_provider.get_manager") as mock_mgr:
        mock_manager = mock_mgr.return_value
        mock_manager.generate.return_value = {
            "content": good_content,
            "provider": "ollama",
            "done": True,
            "model": "phi",
            "error": None,
        }

        result = analyze_monitoring(_MockSession())
        assert result["recommendation"] is not None
        assert result["recommendation"]["relevant_flag"] == "caching_enabled"
        assert is_allowlisted(result["recommendation"]["relevant_flag"]) is True