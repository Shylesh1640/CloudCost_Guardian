"""AI Provider abstraction for CloudCost Guardian.

Supports Ollama (local) as primary provider and Groq (cloud) as fallback.
Never exposes API keys in responses or logs. Falls back gracefully when
providers are unavailable.

Environment variables (via .env or Docker compose):
  AI_PROVIDER        - "ollama" or "groq" (default: "ollama")
  AI_OLLAMA_ENDPOINT - Ollama API endpoint (default: "http://localhost:11434")
  AI_OLLAMA_MODEL    - Model name (default: "qwen2.5-coder:7b")
  AI_OLLAMA_TIMEOUT  - Request timeout in seconds (default: 30)
  AI_GROQ_MODEL      - Groq model name (default: "llama-3.1-8b-instant")
  AI_GROQ_API_KEY    - Groq API key (required if provider=groq)
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Optional

import requests

from app.core.config import settings

logger = logging.getLogger("cloudcost.ai_provider")

# ---------------------------------------------------------------------------
# Provider identification
# ---------------------------------------------------------------------------

PROVIDER_OLLAMA = "ollama"
PROVIDER_GROQ = "groq"

_AVAILABLE_PROVIDERS = {PROVIDER_OLLAMA, PROVIDER_GROQ}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _env(name: str, default: str = "") -> str:
    """Read a settings value; fall back to the plain ``os.environ`` dict so
    that ``settings`` (which reads ``.env``) and a direct ``os.environ`` check
    are both satisfied."""
    try:
        return getattr(settings, name, default)
    except Exception:
        import os
        return os.environ.get(name, default)


def _is_connected(url: str, timeout: float = 2.0) -> bool:
    """Lightweight health‑check – returns *True* if the HTTP endpoint replies
    within *timeout* seconds."""
    try:
        requests.get(url, timeout=timeout)
        return True
    except Exception:  # noqa: BLE001 – we just need a yes/no
        return False


# ---------------------------------------------------------------------------
# Provider base class
# ---------------------------------------------------------------------------

class AIProvider:  # type: ignore[misc]
    """Minimal interface that both OllamaProvider and GroqProvider satisfy."""

    name: str
    timeout: float

    def health_check(self) -> bool:
        """Return *True* if the provider endpoint is reachable."""
        raise NotImplementedError

    def generate(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> Any:
        """Generate a completion.  Returns whatever the SDK returns; callers
        should validate the result against a Pydantic schema."""
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Ollama provider
# ---------------------------------------------------------------------------

class OllamaProvider(AIProvider):
    """Local LLM via Ollama ``/api/chat`` endpoint.

    Parameters
    ----------
    endpoint: str
        Base URL of the Ollama server, e.g. ``"http://localhost:11434"``.
    model: str
        Model name, e.g. ``"qwen2.5-coder:7b"``.
    timeout: float
        Request timeout in seconds.
    """

    def __init__(
        self,
        endpoint: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.endpoint = endpoint or _env("AI_OLLAMA_ENDPOINT", "http://localhost:11434")
        self.model = model or _env("AI_OLLAMA_MODEL", "qwen2.5-coder:7b")
        self.timeout = timeout or float(_env("AI_OLLAMA_TIMEOUT", "30"))
        self._base_url = f"{self.endpoint}/api"

    def health_check(self) -> bool:
        return _is_connected(f"{self.endpoint}/api/tags", timeout=2.0)

    def generate(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> Any:
        url = f"{self._base_url}/chat"
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            **kwargs,
        }
        try:
            resp = requests.post(url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            # Ollama returns: {"model": "...", "created_at": "...", "message": {"role": "assistant", "content": "..."}, "done": true, "context": [...], "total_duration": ..., "load_duration": ..., "prompt_eval_count": ..., "prompt_eval_duration": ...}
            msg = data.get("message", {})
            content = msg.get("content", "")
            return {
                "content": content,
                "model": data.get("model", self.model),
                "done": data.get("done", False),
                "raw": data,
                "provider": PROVIDER_OLLAMA,
            }
        except Exception as exc:  # noqa: BLE001 – surface via status()
            logger.error("Ollama request failed: %s", exc)
            return {"content": None, "model": self.model, "done": False, "raw": {}, "error": str(exc)}


# ---------------------------------------------------------------------------
# Groq provider
# ---------------------------------------------------------------------------

class GroqProvider(AIProvider):
    """Cloud LLM via Groq API.

    Requires ``AI_GROQ_API_KEY`` in the environment.  The Groq chat
    completion endpoint is ``https://api.groq.com/openai/v1/chat/completions``.
    """

    def __init__(
        self,
        model: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.model = model or _env("AI_GROQ_MODEL", "llama-3.1-8b-instant")
        self.timeout = timeout or float(_env("AI_GROQ_TIMEOUT", "30"))
        self.api_key = _env("AI_GROQ_API_KEY", "")
        if not self.api_key:
            logger.warning("AI_GROQ_API_KEY not set – Groq provider will fail")
        self._base_url = "https://api.groq.com/openai/v1"

    def health_check(self) -> bool:
        if not self.api_key:
            return False
        # A minimal ping – we just need connectivity, not a full model call.
        return _is_connected("https://api.groq.com/openai/v1/models", timeout=3.0)

    def generate(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> Any:
        if not self.api_key:
            return {"content": None, "model": self.model, "done": False, "error": "Missing Groq API key"}

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            **kwargs,
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            # Groq returns the standard OpenAI‑shaped response:
            # {"id": "...", "object": "chat.completion", "created": ..., "model": "...", "choices": [{"index": 0, "message": {"role": "assistant", "content": "..."}, "finish_reason": "stop"}], "usage": {...}}
            choice = data.get("choices", [{}])[0]
            msg = choice.get("message", {})
            content = msg.get("content", "")
            return {
                "content": content,
                "model": data.get("model", self.model),
                "done": choice.get("finish_reason") == "stop",
                "raw": data,
            }
        except Exception as exc:  # noqa: BLE001 – surface via status()
            logger.error("Groq request failed: %s", exc)
            return {"content": None, "model": self.model, "done": False, "raw": {}, "error": str(exc)}


# ---------------------------------------------------------------------------
# Provider orchestration
# ---------------------------------------------------------------------------

class ProviderManager:
    """Select and switch between available AI providers.

    Strategy:
      1. Initialise both providers (Ollama + Groq) but mark Groq as
         *inactive* until its API key is confirmed.
      2. Attempt Ollama first on every request.
      2a. If Ollama health‑check fails or the call times out, fall back to
         Groq.
      2b. If Groq also fails, return a structured error.
      3. Record which provider generated each recommendation so that
         operations teams can see the source.

    Example
    -------
    .. code-block:: python

        mgr = ProviderManager()
        result = mgr.generate(system_prompt, user_prompt)
        # result["provider"] will be "ollama" or "groq" or "none"
    """

    def __init__(self) -> None:
        self.ollama = OllamaProvider()
        groq_api_key = _env("AI_GROQ_API_KEY", "").strip()
        self.groq = GroqProvider() if groq_api_key else None
        self._last_provider: Optional[str] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def health_check(self) -> dict[str, Any]:
        """Return a status dict describing each provider."""
        ollama_ok = self.ollama.health_check()
        groq_ok = self.groq is not None and (self.groq.health_check() if self.groq else False)
        return {
            "ollama": {"available": ollama_ok, "model": self.ollama.model},
            "groq": {"available": groq_ok, "model": self.groq.model if self.groq else None},
            "selected": self._last_provider or "none",
        }

    def generate(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Try Ollama first, then Groq, then error.

        Returns a dict with:
          - ``content``: the LLM's free‑form response (may be ``None``)
          - ``provider``: "ollama" | "groq" | "none"
          - ``done``: whether the model considered the request finished
          - ``error``: error string if anything went wrong
        """
        # ── Attempt Ollama ────────────────────────────────────────────
        if self.ollama.health_check():
            result = self.ollama.generate(system_prompt, user_prompt)
            if result.get("content") and result.get("done"):
                self._last_provider = PROVIDER_OLLAMA
                return {
                    "content": result["content"],
                    "provider": PROVIDER_OLLAMA,
                    "done": result["done"],
                    "model": result.get("model", self.ollama.model),
                    "error": None,
                }
            # Ollama responded but didn't produce usable content – fall through

        # ── Fallback to Groq ──────────────────────────────────────────
        if self.groq and self.groq.health_check():
            result = self.groq.generate(system_prompt, user_prompt)
            if result.get("content") and result.get("done"):
                self._last_provider = PROVIDER_GROQ
                return {
                    "content": result["content"],
                    "provider": PROVIDER_GROQ,
                    "done": result["done"],
                    "model": result.get("model", self.groq.model),
                    "error": None,
                }
            # Groq responded but no usable content – fall through

        # ── Both providers failed ─────────────────────────────────────
        self._last_provider = "none"
        return {
            "content": None,
            "provider": "none",
            "done": False,
            "model": None,
            "error": "Both Ollama and Groq are unavailable or returned invalid output",
        }


# ---------------------------------------------------------------------------
# Global instance – lazily initialised
# ---------------------------------------------------------------------------

_manager: Optional[ProviderManager] = None


def get_manager() -> ProviderManager:
    """Return the global ``ProviderManager``, creating it once."""
    global _manager
    if _manager is None:
        _manager = ProviderManager()
    return _manager


# Convenience shorthand used by the API endpoints.
get_ai_manager = get_manager


# ---------------------------------------------------------------------------
# Prompt templates (keep them short & deterministic)
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """You are an AI FinOps analyst for CloudCost Guardian, a demo
application that simulates cloud workloads. Your task is to analyse the
provided monitoring data and return **exactly one** actionable optimisation
recommendation as valid JSON matching the schema described below.

Guidelines:
- Only recommend flags that already exist in the CloudCost Guardian feature‑flag
  allowlist (see Phase 2).  Do NOT invent new flags.
- Never suggest executing arbitrary code or directly modifying Flagsmith.
- Be concise.  The recommendation will be shown to a human operator.
- If the monitoring data is insufficient, state exactly what is missing and
  return JSON with ``confidence`` = 0.

JSON schema (must be exact):
{
  "recommendation_id": "unique‑id-string",
  "affected_workload": "workload‑name",
  "detected_issue": "short‑description",
  "supporting_metrics": {"key": "value", ...},
  "suggested_action": "what to do",
  "relevant_flag": "flag‑name-from‑allowlist",
  "expected_performance_impact": "brief description",
  "estimated_resource_impact": "brief description",
  "risk_level": "low|medium|high",
  "confidence_score": 0.0-1.0,
  "explanation": "human‑readable explanation"
}
"""

_USER_PROMPT_TEMPLATE = """Monitoring data (most recent snapshot per feature):

{monitoring_data}

Please analyse this data and return **one** recommendation JSON object following the
schema above.  If you cannot produce a recommendation because the data is
insufficient, return JSON with ``confidence`` = 0 and an ``explanation`` field
describing what is missing.
"""


# ---------------------------------------------------------------------------
# Monitoring data helper
# ---------------------------------------------------------------------------

def _format_monitoring_data(db_session) -> str:
    """Fetch the latest per‑feature metrics from PostgreSQL and format them
    as a concise string for the LLM prompt.

    Returns a string that can be embedded directly into the system prompt.
    """
    try:
        from sqlalchemy import select
        from app.models.feature_metric import FeatureMetric
        from app.models.base import Base

        # Ensure tables exist
        Base.metadata.create_all(db_session.bind)

        stmt = (
            select(FeatureMetric.feature_name, FeatureMetric.cpu_percent,
                   FeatureMetric.avg_latency_ms, FeatureMetric.request_count,
                   FeatureMetric.error_rate, FeatureMetric.memory_mb,
                   FeatureMetric.window_seconds)
            .order_by(FeatureMetric.feature_name)
        )
        rows = db_session.execute(stmt).fetchall()

        if not rows:
            return "No feature metrics found in the database."

        lines: list[str] = []
        for row in rows:
            name, cpu, latency, requests, error_rate, mem, window = row
            lines.append(
                f"- {name}: cpu={cpu}%, latency={latency}ms, "
                f"requests={requests}, error_rate={error_rate}, "
                f"memory={mem}MB, window={window}s"
            )
        return "\n".join(lines)
    except Exception as exc:  # noqa: BLE001 – surface via status()
        return f"Error fetching monitoring data: {exc}"


# ---------------------------------------------------------------------------
# Main analysis function
# ---------------------------------------------------------------------------

def analyze_monitoring(db_session) -> dict[str, Any]:
    """Run the full AI analysis pipeline and return a result dict.

    The result contains:
      - ``content``: the LLM's recommendation text (or ``None``)
      - ``provider``: "ollama" | "groq" | "none"
      - ``recommendation``: a Pydantic‑validated recommendation dict or ``None``
      - ``error``: human‑readable error string if anything failed
    """
    from sqlalchemy.orm import Session

    manager = get_manager()
    monitoring_data = _format_monitoring_data(db_session)

    # Build the user prompt
    user_prompt = _USER_PROMPT_TEMPLATE.format(monitoring_data=monitoring_data)

    result = manager.generate(_SYSTEM_PROMPT, user_prompt)

    # ------------------------------------------------------------------
    # Parse and validate the LLM output
    # ------------------------------------------------------------------
    parsed: Optional[dict[str, Any]] = None
    if result.get("content"):
        try:
            parsed = json.loads(result["content"])
        except json.JSONDecodeError:
            parsed = None

    # Validate against the schema if we have parsed JSON
    from pydantic import BaseModel, Field, ValidationError

    class Recommendation(BaseModel):
        recommendation_id: str = Field(..., description="Unique recommendation identifier")
        affected_workload: str = Field(..., description="Workload name")
        detected_issue: str = Field(..., description="Detected issue description")
        supporting_metrics: dict[str, Any] = Field(
            default_factory=dict, description="Key metric evidence")
        suggested_action: str = Field(..., description="Suggested action")
        relevant_flag: str = Field(
            ..., description="Flag name from the Phase‑2 allowlist")
        expected_performance_impact: str = Field(
            ..., description="Expected performance impact")
        estimated_resource_impact: str = Field(
            ..., description="Estimated resource impact")
        risk_level: str = Field(
            ..., description="Risk level", pattern=r"^(low|medium|high)$")
        confidence_score: float = Field(
            ..., ge=0.0, le=1.0, description="Confidence score")

    recommendation: Optional[dict[str, Any]] = None
    if parsed:
        try:
            rec = Recommendation(**parsed)
            # Additional business‑rule check: flag must be in the allowlist
            from app.services.flag_policy import is_allowlisted
            if not is_allowlisted(rec.relevant_flag):
                # Flag not allowlisted – treat as invalid and fall back
                rec = None
            else:
                recommendation = rec.model_dump()
        except ValidationError:
            recommendation = None

    return {
        "content": result.get("content"),
        "provider": result.get("provider", "none"),
        "recommendation": recommendation,
        "error": result.get("error"),
    }