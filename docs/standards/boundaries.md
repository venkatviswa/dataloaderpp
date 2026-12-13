# Boundaries: validation, settings, HTTP and logging

Pydantic models, `pydantic-settings`, HTTPX clients and logging. Read this before touching anything that crosses a process boundary.

## Pydantic boundary models and `pydantic-settings`

**Default rules:** Use Pydantic models for external JSON, API requests/responses, job manifests, configuration payloads, and other untrusted structured inputs. Keep core domain functions typed without forcing all internal state through Pydantic. `BaseModel.model_validate(...)` validates an object; `model_validate_json(...)` validates JSON. Prefer explicit fields, `Literal`/enums, bounded numbers, `extra="forbid"` for critical contracts, and targeted validators. Validation **is not sanitization**: it does not make a URL authorized, a string safe for SQL, or a remote instruction trustworthy.

```python
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    job_id: str = Field(min_length=1, max_length=100)
    mode: Literal["dry_run", "validate", "execute"]
    max_records: int = Field(ge=1, le=10_000)


request = JobRequest.model_validate(
    {"job_id": "job-123", "mode": "dry_run", "max_records": 100}
)
```

For multiple environments, use `pydantic-settings`, not scattered `os.environ[...]` reads across modules. Keep credentials in approved secret stores/environment injection. An optional local `.env` is a **developer convenience**, never a deployment secret store; commit only `.env.example` with fake placeholders. Construct settings at the entry point and inject them into services, rather than initializing them as module-level globals.

```python
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",            # Optional local development only
        env_file_encoding="utf-8",
        extra="ignore",             # Shared .env files may contain unrelated keys
        frozen=True,
    )

    environment: Literal["local", "test", "sandbox", "production"] = "local"
    api_base_url: HttpUrl
    api_token: SecretStr
    request_timeout_seconds: float = Field(default=10, gt=0, le=120)
    allow_external_writes: bool = False


def load_settings() -> AppSettings:
    return AppSettings()  # Run at entry point; surface invalid configuration early
```

**Security invariant:** `allow_external_writes=True` is not authorization by itself. Real writes still require separately validated tenant/environment allowlists, user permissions, dry-run/approval gates, and idempotency/reconciliation protections. Do not log `api_token.get_secret_value()`; ensure exception reports are scrubbed.

Test configuration without reading the developer's `.env` and without requiring real credentials:

```python
from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from my_project.config import AppSettings


@pytest.fixture
def app_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_API_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("APP_API_TOKEN", "test-placeholder-not-a-real-secret")
    monkeypatch.setenv("APP_ENVIRONMENT", "test")
    monkeypatch.delenv("APP_ALLOW_EXTERNAL_WRITES", raising=False)
    monkeypatch.delenv("APP_REQUEST_TIMEOUT_SECONDS", raising=False)
    yield


def test_settings_reads_valid_environment(app_environment: None) -> None:
    settings = AppSettings(_env_file=None)
    assert settings.environment == "test"
    assert str(settings.api_base_url) == "https://api.example.test/"
    assert settings.allow_external_writes is False


def test_settings_rejects_invalid_timeout(
    app_environment: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_REQUEST_TIMEOUT_SECONDS", "-1")
    with pytest.raises(ValidationError, match="request_timeout_seconds"):
        AppSettings(_env_file=None)
```

When a test depends on unknown host environment variables, explicitly clear those variables using `monkeypatch.delenv(..., raising=False)` or instantiate with explicit test data. Prefer settings factories that make the boundary completely deterministic. In FastAPI, inject validated settings through the framework's dependency mechanism; never create a different settings instance per HTTP request without a reason.

## HTTPX integration and testable external clients

Use `httpx.Client` / `httpx.AsyncClient` when an HTTP client is needed; reuse and close clients via context managers or application lifespan. Inject the client so tests can use `httpx.MockTransport` rather than making live requests. Set connect/read/write/pool timeouts; HTTPX's per-operation timeouts are **not necessarily a total request deadline**. Validate status codes and Pydantic response shapes. Encode query values using `params`, never concatenate unsafe query strings.

```python
import httpx
from pydantic import BaseModel, ConfigDict


class CustomerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    active: bool


def fetch_customer(client: httpx.Client, customer_id: str) -> CustomerResponse:
    response = client.get("/customers", params={"id": customer_id})
    response.raise_for_status()
    return CustomerResponse.model_validate(response.json())
```

The test can run fully offline:

```python
import httpx

from my_project.adapters.customers import fetch_customer


def test_fetch_customer_validates_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["id"] == "c-1"
        return httpx.Response(200, json={"id": "c-1", "active": True})

    with httpx.Client(
        base_url="https://api.example.test",
        transport=httpx.MockTransport(handler),
        timeout=httpx.Timeout(10, connect=3),
    ) as client:
        assert fetch_customer(client, "c-1").active is True
```

Add separate tests for malformed JSON, Pydantic `ValidationError`, `httpx.HTTPStatusError`, `httpx.TimeoutException`, and duplicate/retry scenarios. Retry only idempotent operations or use explicit idempotency keys and reconciliation. For FastAPI, use HTTPX test transports/test clients; for async work, add `pytest-asyncio` only when async tests actually exist.

## Logging rules

- Use `logging` for small apps. Use `structlog` only if structured events, centralized log queries, or an established observability stack justify it. `rich` can improve human-oriented CLI output but must not replace machine-readable logging.
- Record stable event names, UTC timestamps, batch/task IDs, record counts, lifecycle state, duration, and sanitized failure category.
- Never log passwords, tokens, private keys, raw PHI/PII, full headers, or sensitive payloads. Redaction rules apply to exception traces too.
- Use INFO for normal lifecycle milestones, WARNING for recoverable anomalies, ERROR for failures, and DEBUG for non-sensitive investigation detail.
- Distinguish expected rejected-row validation from application crashes. Preserve rejected-row reason codes and counts.

## Rich, structlog, context propagation, and tracing

**Rich** is for terminal presentation (tables, progress, readable tracebacks); **structlog** is for producing structured log events that a separate backend can collect, index, search, and retain. Neither requires the other. structlog has its own console renderer; installing Rich does **not** automatically route all structlog output through Rich's handler. Configure display and logging separately.

For structured services, prefer stable machine-readable events, fields such as `request_id`/`job_id`/`tenant_hash`, and explicit context propagation. `structlog.contextvars` only adds bound values when `merge_contextvars` is configured. Clear and rebind context at each request/job boundary; verify context propagation across FastAPI sync/async boundaries and worker handoffs.

```python
import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars, merge_contextvars


structlog.configure(
    processors=[
        merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.JSONRenderer(),
    ]
)

logger = structlog.get_logger()
clear_contextvars()               # At the start of a request/job
bind_contextvars(job_id="job-123")
logger.info("batch_started", record_count=250)
```

Configure standard `logging` integration, output handlers, request lifecycle cleanup, and a redaction processor according to your deployment platform; the minimal example is **not** a complete production logging configuration. Mask/omit PII, PHI, tokens, full headers, request/response bodies, and customer-facing sensitive fields. Log sanitized event IDs, counts, durations and error *categories* instead of raw data.

**OpenTelemetry** adds distributed traces, correlated spans and metrics when the system benefits from cross-service diagnosis; logs answer *what happened*, traces help answer *where a request traveled and where time was spent*. Instrument selectively, sample intelligently, and avoid high-cardinality identifiers and sensitive span attributes. **Sentry** (optional) aggregates errors and supports release/regression tracking, but is not a replacement for structured logs, tracing, or correctly raised exceptions. Confirm export endpoints and retention/privacy policy before enabling telemetry.
