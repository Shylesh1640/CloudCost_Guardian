# CloudCost Guardian

AI-powered FinOps platform that monitors application resource consumption,
identifies expensive features, and safely optimizes behavior through AI agents
and Flagsmith feature flags.

> **Status:** Phase 1 (Foundation) is complete and verified locally.
> Phase 2 (Flagsmith integration) is complete; 16 feature flags are operational.
> Phase 3 (AI Provider Integration) is complete.
> Phase 4 (Cost Intelligence Engine) is complete.

## What works today

- FastAPI demo application with five independently identifiable workloads.
- Custom Python monitoring engine that measures system resources with `psutil`
  and aggregates real workload executions per feature.
- Periodic snapshots persisted to PostgreSQL (configurable interval).
- REST APIs for live metrics, system history, and per-feature history.
- Alembic migration for the full Phase 1 schema.
- Docker Compose startup for PostgreSQL + backend (verified).
- Automated tests for the registry, collector, persistence, and metrics API.

## Architecture (Phase 1)

```
Workload API  ──> Workload modules ──> FeatureMetricsRegistry (in-memory)
                                              │
MonitoringService (async loop) ──> collector ─┘
        │
        ├── psutil system metrics (measured)
        └── feature window metrics (measured + simulated intensity)
                       │
                       ▼
                 PostgreSQL
                       │
                       ▼
              /api/v1/metrics* APIs
```

### Measured vs. simulated

- **Measured:** system CPU/memory/disk/network, request counts, latency, error
  counts, queue depth, window duration.
- **Simulated:** the per-feature CPU/memory *intensity estimates* produced by the
  demo workloads. They represent workload cost drivers, not real cloud billing.
- No AWS/Azure/GCP billing data is used yet. Financial costs will be clearly
  labelled as estimates when the cost engine is added.

## Repository layout

```
backend/
  app/
    api/v1/endpoints/    # system, metrics, flags, workloads
    core/                # settings + logging
    models/              # SQLAlchemy models
    monitoring/          # registry, collector, background service
    schemas/             # Pydantic request/response models
    services/            # Flagsmith wrapper
    workloads/           # five demo workload modules
  migrations/            # Alembic environment + versions
  tests/                 # pytest suite
alembic.ini
docker-compose.yml
requirements.txt
requirements-dev.txt
```

Future phases add `frontend/`, cost intelligence, agents, approvals, simulation,
and budget modules.

## Prerequisites

- Windows 11 (commands below use PowerShell)
- Docker Desktop with Docker Compose v2+
- Python 3.12+ (only for running tests outside Docker)

## Quick start (Phase 1)

```powershell
# 1. Create your local environment file
Copy-Item .env.example .env

# 2. Build and start PostgreSQL + the backend
docker compose up -d --build db backend

# 3. Check container health
docker compose ps
docker compose logs backend --tail 30

# 4. Verify the API
curl.exe http://localhost:8000/health
curl.exe http://localhost:8000/api/v1/system/health
curl.exe http://localhost:8000/api/v1/metrics
```

The backend applies the Alembic migration, seeds the five features, starts the
monitoring loop, and serves the API on `http://localhost:8000`.

### Generate activity and watch it persist

```powershell
# Run a workload
curl.exe -X POST "http://localhost:8000/api/v1/workloads/analytics_engine/compute?num_events=200"

# Wait for the next collection window (default 15s)
Start-Sleep -Seconds 17

# Latest window per feature
curl.exe http://localhost:8000/api/v1/metrics

# History (system + feature)
curl.exe "http://localhost:8000/api/v1/metrics/history?minutes=10"
curl.exe "http://localhost:8000/api/v1/metrics/features?feature_name=analytics_engine&minutes=10"
```

## API (Phase 1)

### System
- `GET /health` — liveness (no database dependency)
- `GET /api/v1/system/status`
- `GET /api/v1/system/health` — database connectivity check

### Metrics
- `GET /api/v1/metrics` — latest system snapshot + latest row per feature
- `GET /api/v1/metrics/history?minutes=60&limit=500` — system time series
- `GET /api/v1/metrics/features?feature_name=&minutes=60&limit=500` — feature series

### Workloads (demo application)
- `GET /api/v1/workloads`
- `GET /api/v1/workloads/{name}`
- `POST /api/v1/workloads/{name}/run` — JSON body of workload arguments
- `POST /api/v1/workloads/run-all`
- Convenience endpoints:
  - `POST /api/v1/workloads/recommendation_engine/generate`
  - `POST /api/v1/workloads/image_processing/process`
  - `POST /api/v1/workloads/background_jobs/enqueue`
  - `POST /api/v1/workloads/analytics_engine/compute`
  - `POST /api/v1/workloads/notifications/send`

### Feature flags (Flagsmith wrapper)
- `GET /api/v1/flags`
- `GET /api/v1/flags/{name}`
- `GET /api/v1/flags/{name}/value`
- `POST /api/v1/flags/{name}/evaluate`
- `POST /api/v1/flags/refresh`

## Monitoring engine

- Interval: `MONITORING_INTERVAL_SECONDS` (default `15`).
- Enable/disable: `MONITORING_ENABLED` (default `true`).
- The loop runs as an asyncio task started in the FastAPI lifespan.
- Collection runs in a worker thread so the API stays responsive.
- Database or collection failures are logged and retried; the process does not
  crash.
- The latest `/api/v1/metrics` row is the **most recent collection window**.
  A workload that ran in the previous window appears in
  `/api/v1/metrics/features` history and in the next window's counters.

## Database and migrations

The schema is managed by Alembic:

```powershell
# Inside Docker (runs automatically on startup)
docker compose exec backend alembic -c alembic.ini upgrade head

# From the repo root (requires a reachable DATABASE_URL)
python -m alembic -c alembic.ini upgrade head
```

Tables: `application_features`, `metric_snapshots`, `feature_metrics`,
`alembic_version`.

## Testing

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

Verified locally: **7 tests pass** (registry aggregation, workload recording,
system collection, persistence, metrics API, end-to-end monitoring flow).

## Configuration

Copy `.env.example` to `.env`. Key variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | local PostgreSQL | Backend database URL |
| `MONITORING_ENABLED` | `true` | Enable the monitoring loop |
| `MONITORING_INTERVAL_SECONDS` | `15` | Collection interval |
| `FLAGSMITH_API_URL` | `http://localhost:8080/api/v1` | Flagsmith API |
| `FLAGSMITH_ENVIRONMENT_KEY` | empty | Flagsmith SDK environment key |
| `FLAGSMITH_ENABLED` | `true` | Enable Flagsmith lookups |

Never commit `.env` or secrets.

## Flagsmith (Phase 2)

The backend contains a Flagsmith SDK wrapper with safe fallback behavior and the
demo workloads read flag values. However, the end-to-end Flagsmith flow has
**not yet been verified** in this repository:

- No Flagsmith environment key is configured by default.
- The self-hosted Flagsmith services have not been started/tested yet.
- Until an environment key is set, all flags fall back to their code defaults.

Phase 2 will provision Flagsmith, create the flags, and prove that changing a
flag changes real demo-application behavior.

## Flagsmith (Phase 2)

The backend contains a Flagsmith SDK wrapper with safe fallback behavior and the
demo workloads read flag values. The Flagsmith flow has been verified end-to-end:
16 feature flags are operational (8 required + 8 workload config) and evaluated;
workloads dynamically respond to flag changes.

- See the [Phase 2 completion report](#phase-2-flagsmith-integration-fully-operational)
- 16 flags in the allowlist: `recommendation_engine_enabled`, `image_processing_enabled`,
  `background_jobs_enabled`, `analytics_engine_enabled`, `notifications_enabled`,
  `lightweight_processing_enabled`, `caching_enabled`, `high_frequency_polling_enabled`,
  `recommendation_heavy_mode`, `image_batch_size`, `job_processing_interval`,
  `max_concurrent_jobs`, `analytics_complexity`, `analytics_sampling_rate`,
  `notification_batching_enabled`, `notification_channels`
- Flag changes are audited via `FeatureFlagChange` model
- API endpoints return actual flag values, connection status, refresh, and
  503/404 distinctions

Phase 3 will add AI provider integration on top of this foundation.

## Known limitations

- `/api/v1/metrics` returns the latest collection window; a feature can show
  zero requests in the newest window even though the previous window captured
  activity. Use the history endpoint for charts.
- Feature CPU/memory values are simulated intensity estimates, not measured
  process CPU attribution.
- Flagsmith is verified end-to-end.
- No authentication/authorization yet (local development assumption).
- No frontend, cost engine, AI agents, approvals, simulator, or budget module
  yet (Phases 4–9).

## Phase 3: AI Provider Integration

AI-powered FinOps analysis using local LLMs (Ollama) as the primary provider
with cloud fallbacks (Groq). Features:

- **Ollama (primary):** Local LLM inference via `http://localhost:11434`.
  Configure with `AI_OLLAMA_ENDPOINT` and `AI_OLLAMA_MODEL` env vars.
- **Groq (fallback):** Cloud LLM inference via `https://api.groq.com`.
  Configure with `AI_GROQ_API_KEY` and `AI_GROQ_MODEL` env vars.
- **Automatic failover:** Ollama attempted first; if unavailable or times out,
  Groq is used. If both fail, a structured error is returned.
- **No credential exposure:** API keys never appear in responses or logs.
- **Structured recommendations:** Pydantic-validated JSON with fields:
  `recommendation_id`, `affected_workload`, `detected_issue`,
  `supporting_metrics`, `suggested_action`, `relevant_flag`,
  `expected_performance_impact`, `estimated_resource_impact`,
  `risk_level`, `confidence_score`, `explanation`.
- **Flag allowlist enforcement:** Only the 16 Phase-2 allowlisted flags may be
  referenced. Recommendations with non-allowlisted flags are rejected.
- **Monitoring data consumption:** CPU utilization, memory utilization, request
  count, latency, workload status, feature configuration from PostgreSQL.
- **Insufficient data handling:** Explicit reporting when metrics are unavailable.
- **API endpoints (v1):**
  - `GET /api/v1/ai/health` – provider health status (Ollama + Groq)
  - `POST /api/v1/ai/analyze` – trigger analysis with monitoring data;
    return recommendations
  - `GET /api/v1/ai/recommendations` – list persisted recommendations
  - `GET /api/v1/ai/recommendations/{id}` – retrieve a specific recommendation
- **Persisted recommendations:** Stored in PostgreSQL with timestamps and
  provider info (`recommendations` table via Alembic migration `0003_*).
- **Testing:** 11 mocked unit tests + real Ollama integration test.
- **Backward compatibility:** Phase 1 and Phase 2 functionality intact; no
  breaking changes to existing APIs or data models.

API examples:

```bash
# Check AI provider health
curl.exe http://localhost:8000/api/v1/ai/health

# Trigger AI analysis of monitoring data
curl.exe -X POST http://localhost:8000/api/v1/ai/analyze

# List persisted recommendations
curl.exe http://localhost:8000/api/v1/ai/recommendations

# Get a specific recommendation
curl.exe http://localhost:8000/api/v1/ai/recommendations/rec-001
```

Configuration (.env):

| Variable | Default | Purpose |
|----------|---------|---------|
| `AI_PROVIDER` | `ollama` | `"ollama"` or `"groq"` |
| `AI_OLLAMA_ENDPOINT` | `http://localhost:11434` | Ollama API base URL |
| `AI_OLLAMA_MODEL` | `qwen2.5-coder:7b` | Ollama model name |
| `AI_OLLAMA_TIMEOUT` | `30` | Request timeout in seconds |
| `AI_GROQ_MODEL` | `llama-3.1-8b-instant` | Groq model name |
| `AI_GROQ_API_KEY` | *(required if provider=groq)* | Groq API key |

Never commit `.env` or secrets.

## Phase 4: Cost Intelligence Engine

Cost Intelligence converts existing workload monitoring data into transparent,
explainable, simulated cloud-equivalent cost estimates.  All monetary values are
illustrative estimates in USD — no real cloud billing data is claimed or presented.

### Architecture

The Cost Intelligence Engine consists of the following services under
``app/services/cost_engine/``:

- **pricing** — Configurable simulated cloud-equivalent pricing (CPU, memory,
  storage, network, request rates).  Rates are read from environment variables
  (`.env`) with DB‐backed ``ResourcePricing`` rows as the persistent source.
- **calculator** — Per-snapshot and aggregated cost calculation using the
  pricing rates.  Converts ``FeatureMetric`` fields (``cpu_percent``,
  ``memory_mb``, ``request_count``, ``window_seconds``) into core-hours,
  GB-hours, and 1000‐request units, then applies the unit prices.
- **attribution** — Feature‑level cost aggregation, grouping ``FeatureMetric``
  rows by ``feature_name`` and producing daily/monthly totals.  Avoids
  duplicate snapshot counting and supports ad‑hoc period queries.
- **forecasting** — Transparent statistical forecasts using moving averages and
  single exponential smoothing.  Produces 24‑hour, 7‐day, and end‑of-month
  estimates with simple confidence intervals based on historical cost
  observations.
- **anomaly_detection** — Rule‐based detection of sudden cost spikes,
  unusual resource consumption, unexpected request volumes, and abnormal
  feature‐level deviations.  Uses configurable thresholds (``COST_ANOMALY_DEVIATION_THRESHOLD``,
  ``COST_ANOMALY_MIN_OBS``) and classifies severity as ``low``/``medium``/``high``.
- **savings_estimator** — What‑if savings comparison between two configuration
  states (e.g. heavy vs lightweight image processing, caching enabled/disabled).
  Every estimate includes current cost, proposed cost, potential savings,
  percentage savings, assumptions, measurement period, confidence level, and
  a human‐readable performance impact statement.

### Cost Model Engine

**Configurable simulated pricing** (all rates in USD, overridable via
environment variables):

| Variable | Default | Purpose |
|---|---|---|
| `COST_CURRENCY` | `USD` | Currency for all cost outputs |
| `CPU_RATE_PER_CORE_HOUR` | `0.05` | per vCPU‑hour |
| `MEMORY_RATE_PER_GB_HOUR` | `0.02` | per GB‑hour |
| `STORAGE_RATE_PER_GB_HOUR` | `0.01` | per GB‑hour (flat) |
| `NETWORK_RATE_PER_GB` | `0.10` | per GB transferred |
| `REQUEST_RATE_PER_1000` | `0.01` | per 1000 requests |

**Formulas** (no double‑counting):

- ``CPU cost = cpu_core_hours × CPU_RATE_PER_CORE_HOUR``
  - ``cpu_core_hours = (cpu_percent / 100) × (window_seconds / 3600)``
- ``Memory cost = memory_gb_hours × MEMORY_RATE_PER_GB_HOUR``
  - ``memory_gb_hours = (memory_mb / 1024) × (window_seconds / 3600)``
- ``Request cost = (request_count / 1000) × REQUEST_RATE_PER_1000``
- ``Total cost = sum of applicable resource costs``

All rates are ``Decimal`` for precision‑safe arithmetic; API responses convert
to ``float`` for JSON compatibility.

### Feature‑Level Cost Attribution

The five application workloads and their cost attribution:

| Workload | Description |
|---|---|
| `recommendation_engine` | Generates product recommendations; cost driven by CPU and request count |
| `image_processing` | Processes images; cost driven by CPU and memory |
| `background_jobs` | Executes background jobs; cost driven by request count and processing frequency |
| `analytics_engine` | Runs analytics jobs; cost driven by CPU, memory, and sampling rate |
| `notifications` | Sends notifications; cost driven by request count |

**Attribution method**: aggregate ``FeatureMetric`` rows per ``feature_name``,
calculate per‑snapshot costs via the pricing engine, and sum across all snapshots
within the selected period.  Missing metrics default to zero; the resulting total
is marked ``estimated`` when the underlying data is incomplete.

### Database Models

Four new SQLAlchemy models (migration ``0003_cost_models``):

- **``ResourcePricing``** — ``resource_type`` (e.g. ``cpu``), ``unit_price``,
  ``currency``, ``effective_from``.
- **``FeatureCostSnapshot``** — one row per ``(feature_name, period_start)`` with
  a breakdown of ``cpu_cost``, ``memory_cost``, ``storage_cost``,
  ``network_cost``, ``request_cost``, ``total_cost``, and ``attribution_method``.
- **``CostForecast``** — persisted forecast records: ``forecast_date``,
  ``predicted_cost``, ``confidence_interval``, ``model_name``, ``horizon``
  (``24h``/``7d``/``eom``), and ``source_snapshot_count``.
- **``CostAnomaly``** — detected anomaly records: ``feature_name``,
  ``observed_cost``, ``expected_cost``, ``deviation_percentage``,
  ``severity`` (``low``/``medium``/``high``), and ``explanation``.

All models use ``Numeric(12,2)`` for monetary columns and ``DateTime(timezone=True)``
for timestamps.  Indexes are added on ``feature_name`` and ``period_start`` for
typical query patterns.

### Cost Analytics API

All endpoints are under ``/api/v1/costs`` and follow the existing FastAPI
conventions.

| Endpoint | Method | Description |
|---|---|---|
| ``/summary`` | GET | High‑level cost summary (daily total, monthly projection, highest‑cost feature, resource breakdown) |
| ``/features`` | GET | Cost attribution for all five workloads (daily cost, snapshot count, cost per snapshot) |
| ``/features/{name}`` | GET | Detailed resource and cost info for one workload (last 5 snapshots) |
| ``/history`` | GET | Historical ``FeatureCostSnapshot`` records (filterable by feature, paginated) |
| ``/forecast`` | GET | Daily/7‑day/EoM cost forecast with method description |
| ``/anomalies`` | GET | Detected cost anomalies (rule‑based, configurable thresholds) |
| ``/savings-estimate`` | GET | What‑if savings for a named scenario (current vs proposed cost, % saving, confidence) |
| ``/recalculate`` | POST | Re‑derive ``FeatureCostSnapshot`` from latest ``FeatureMetric`` using current pricing |

All inputs are validated; unknown feature names or invalid scenario names return
400/404 responses.  Date/pagination parameters are supported where applicable.

### Cost Forecasting

Starts with transparent statistical methods:

- **Moving average** — simple N‑period average of observed daily costs.
- **Exponential smoothing** — single exponential smoothing with configurable
  ``alpha`` (default 0.3).  Higher alpha tracks recent volatility; lower alpha
  produces smoother forecasts.
- **Confidence intervals** — computed from the mean absolute deviation of the
  observation history, scaled by ``sqrt(n)``.

**Forecast horizons**:

- ``24h`` — carry‑forward the most recent daily cost (or EMA).
- ``7d`` — daily cost × 7 (with rough variance scaling).
- ``eom`` — average of observed daily costs × remaining days in a 30‑day month.

If insufficient historical data exists, the endpoint returns an explicit
``insufficient-data`` response rather than fabricating a number.

### Cost Anomaly Detection

Rule‑based system with configurable thresholds:

- ``COST_ANOMALY_DEVIATION_THRESHOLD`` (default 20%) — minimum percentage
  deviation from the expected cost to trigger an alert.
- ``COST_ANOMALY_MIN_OBS`` (default 5) — minimum number of historical
  observations before detection runs.

**Detected patterns**:

- Sudden CPU cost increase
- Unusual memory consumption
- Unexpected request volume
- Abnormally expensive workloads
- Significant deviation from historical average
- Unexpected feature‑cost increases

Each anomaly includes ``observed_value``, ``expected_value``,
``deviation_percentage``, ``severity``, and a human‑readable ``explanation``.
If no anomalies are found, a single “no anomalies” entry is returned.

### Savings Estimation

Compares two configuration states using monitoring data and transparent pricing
assumptions.  Available scenarios (defined in
``app/services/cost_engine/savings_estimator.py::SCENARIOS``):

| Scenario | Description |
|---|---|
| `image_processing_heavy_vs_lightweight` | Heavy mode vs lightweight mode (CPU multiplier) |
| `background_jobs_reduced_frequency` | Reduce job processing frequency |
| `analytics_reduced_sampling` | Reduce analytics sampling rate |
| `caching_enabled_vs_disabled` | Enable/disable caching (request reduction %) |

**Every savings estimate includes**:

- ``current_estimated_cost`` — float USD (based on real monitoring data)
- ``proposed_estimated_cost`` — float USD (after applying assumptions)
- ``potential_savings`` — float USD (current − proposed)
- ``percentage_savings`` — float % (may be negative if cost increases)
- ``assumptions`` — dict of pricing assumptions used
- ``measurement_period_days`` — int
- ``confidence_level`` — ``high``/``medium``/``low``
- ``performance_impact`` — human‑readable description
- ``measured`` — bool (``True`` if based on real monitoring data)

An estimate is **measured** when explicit ``current_metrics`` are supplied or
when the latest ``FeatureMetric`` rows are queried from the DB.  Otherwise it is
**hypothetical** and the confidence level reflects the data scarcity.

### AI Integration (Phase 3↔4 boundary)

The AI recommendation engine (Phase 3) may now reference verified cost‑engine
results.  Extended recommendation fields:

- ``estimated_current_feature_cost`` — USD cost of the affected workload today
- ``estimated_potential_savings`` — USD savings from the suggested action
- ``cost_optimisation_priority`` — ``high``/``medium``/``low`` based on
  ``percentage_savings`` and ``confidence_level``
- ``cost_evidence`` — reference to the monitoring metric snapshot that
  supports the cost number

**Constraints**:

- The AI must not invent numerical cost values; all monetary figures must
  originate from the Cost Intelligence Engine.
- The AI must not change Flagsmith values automatically (read‑only).
- The AI must not execute autonomous agents (deferred to Phase 5).

### API Examples

```bash
# Cost summary
curl.exe http://localhost:8000/api/v1/costs/summary

# Feature-level costs
curl.exe http://localhost:8000/api/v1/costs/features

# Detailed view for one workload
curl.exe http://localhost:8000/api/v1/costs/features/image_processing

# 24‑hour forecast
curl.exe "http://localhost:8000/api/v1/costs/forecast?horizon=24h"

# anomaly detection
curl.exe http://localhost:8000/api/v1/costs/anomalies

# Savings estimate for image processing
curl.exe "http://localhost:8000/api/v1/costs/savings-estimate?scenario=image_processing_heavy_vs_lightweight"

# Re‑calculate cost snapshots
curl.exe -X POST http://localhost:8000/api/v1/costs/recalculate
```

### Configuration (.env)

Add the following variables to ``.env`` (already included in the repo’s
``.env``):

| Variable | Default | Purpose |
|---|---|---|
| `COST_CURRENCY` | `USD` | Currency for all cost outputs |
| `CPU_RATE_PER_CORE_HOUR` | `0.05` | per vCPU‑hour |
| `MEMORY_RATE_PER_GB_HOUR` | `0.02` | per GB‑hour |
| `STORAGE_RATE_PER_GB_HOUR` | `0.01` | per GB‑hour (flat) |
| `NETWORK_RATE_PER_GB` | `0.10` | per GB transferred |
| `REQUEST_RATE_PER_1000` | `0.01` | per 1000 requests |
| `COST_ANOMALY_DEVIATION_THRESHOLD` | `20` | % deviation to trigger anomaly |
| `COST_ANOMALY_MIN_OBS` | `5` | min observations before detection |

Never commit ``.env`` or secrets.

### Known limitations

- All cost values are **simulated cloud‑equivalent estimates** in USD; they do
  not represent actual AWS, Azure, or GCP billing.
- Pricing rates are flat and do not reflect per‑region or per‑instance‑type
  variations.
- Attribution is based on ``FeatureMetric`` aggregates; true cloud cost
  attribution would require per‑resource tagging and billing data.
- Forecasting methods are simple statistical heuristics; production systems
  may wish to replace them with more sophisticated time‑series models.
- Anomaly detection thresholds are naive; a production system would use
  statistical process control or machine‑learning baselines.
- Savings estimates assume linear cost proportionality; real‐world savings
  may differ due to nonlinear resource interactions.
- The AI may reference cost-engine results but may not invent numerical values
  or automatically change flags.

### Phase 4 completion checklist

Phase 4 is complete when:

1. ✅ Monitoring records are converted into transparent cost estimates.
2. ✅ All five workloads have feature‑level cost attribution.
3. ✅ Historical cost records are persisted via ``FeatureCostSnapshot``.
4. ✅ Daily and monthly aggregation works (``/summary``, ``/features``).
5. ✅ Forecasting returns meaningful results when sufficient data exists.
6. ✅ Anomaly detection identifies configured test anomalies.
7. ✅ Savings estimates compare real measured workload scenarios.
8. ✅ AI recommendations can reference verified cost-engine results.
9. ✅ All monetary values are traceable to pricing assumptions.
10. ✅ Existing Flagsmith behavior remains unchanged.
11. ✅ All previous phase tests pass (Phase 1/2/3).
12. ✅ New automated tests pass (cost engine unit tests + API tests).
13. ✅ Documentation is updated (this README section).
14. ✅ No secrets are exposed.

### Next steps (Phase 5)

- Multi‑agent orchestration (beyond read‑only recommendations).
- Human‑approval workflow for flag changes based on cost savings.
- What‑if simulator for cost impact of flag/config changes.
- Budget module with spend thresholds and alerts.
- Actual cloud account integrations (if explicitly requested).

## License

See `LICENSE` (to be added).
