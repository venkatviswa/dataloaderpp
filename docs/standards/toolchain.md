# Toolchain: uv, Ruff, mypy, pytest

The baseline tools, how to set up a project, and the configuration that enforces these standards. Read this before changing `pyproject.toml`, adding a dependency or bootstrapping a repo.

## Canonical toolchain: baseline versus opt-in

**Universal baseline for new application repositories**: Python 3.14, `uv` + `pyproject.toml` + committed `uv.lock`, Ruff, mypy (or a project-approved type checker), `pytest`, `pytest-cov`, and Pydantic at data boundaries. Keep **runtime dependencies** separate from **developer dependencies**. Do not add a dependency only because it appears in this catalog.

| Capability | Recommended tool | Default status | Engineering requirement |
|---|---|---|---|
| Interpreter, dependency resolution, environments, builds | `uv` | **Required** | One manager, reproducible lock and build |
| Lint, import sorting, formatting | Ruff | **Required** | `ruff check` and `ruff format --check` must pass |
| Static type checking | mypy | **Required by default** | Use strict mode on owned modules; another checker only if the repo standard requires it |
| Behavioral and regression tests | `pytest` | **Required** | Test-first for features and defects; meaningful assertions |
| Coverage reporting | `pytest-cov` | **Required** | Measure branch coverage, inspect important uncovered paths |
| Data/schema validation | Pydantic | **Default for application boundaries** | Reject malformed inputs; model business invariants explicitly |
| Environment and secret configuration | `pydantic-settings` | **When configuration is nontrivial** | Validate once at startup and avoid import-time I/O |
| HTTP clients | HTTPX | **When HTTP is required** | Inject clients; explicit timeout/retry policy; offline tests |
| Human-readable terminal output | Rich | **CLI option** | UI only; never substitute it for operational logs |
| Native desktop GUI | PySide6 | **Profile D only** | Thin GUI; safe Qt event loop, signals, worker lifecycle, and OS packaging |
| Native desktop GUI testing | `pytest-qt` | **Required for Profile D** | Widget interactions, signals, errors, teardown, and regression tests |
| CLI command framework | Typer | **CLI option** | Keep command handlers thin; avoid for a single trivial command |
| JSON/event logging | structlog | **Production/integration option** | Configure processors, contextvars, PII filtering and exporters |
| Local Git checks | `prek` **or** `pre-commit` | **Strongly recommended** | One runner and one hook config; CI remains authoritative |
| Dependency risk scanning | `uv audit` | **Required in connected CI/release workflows** | Triage advisories; never ignore a nonzero exit without review |
| Automated verification | GitHub Actions (or approved CI) | **Required for shared repos** | Locked install; isolated tests; immutable review trail |
| Distributed tracing/metrics | OpenTelemetry | **Service option** | Propagate trace context; sample and redact appropriately |
| Error aggregation | Sentry or approved alternative | **Operations option** | Scrub sensitive events; manage alerts and retention |
| Property-based tests | Hypothesis | **High-value option** | Parsers, boundaries, transformations, and invariants |
| Documentation site | MkDocs | **Team/project option** | README is mandatory; docs site only when warranted |

**Boundaries are not interchangeable:** Ruff catches syntax/style/lint smells; mypy finds static type mismatches; Pydantic validates runtime input schemas; pytest proves selected behaviors; coverage measures exercised lines/branches; `uv audit` detects reported dependency risks. None guarantees overall correctness or security on its own.

## Bootstrap recipes (choose one, do not combine all)

Start from the universal baseline in [New project bootstrap](#new-project-bootstrap), then add only what the profile needs:

```bash
# Profile A: interactive CLI or automation (only if needed)
uv add typer rich pydantic-settings httpx

# Profile B: API / integration service (only if needed)
uv add fastapi pydantic-settings httpx structlog
# Optional as requirements arise: uv add opentelemetry-api opentelemetry-sdk sentry-sdk

# Profile C: modeling pipeline (only if needed)
uv add numpy pandas scikit-learn
uv add --dev jupyter hypothesis
# Optional as requirements arise: uv add mlflow streamlit

# Profile D: desktop UI on the same core/service layer as a CLI
uv add pyside6
uv add --dev pytest-qt
# Optional desktop settings/HTTP: uv add pydantic-settings httpx
# Optional shared CLI: uv add typer rich
# Optional frozen releases: uv add --dev nuitka ordered-set zstandard

# Profile E: MCP server or agent tool (the SDK as an optional extra of a library)
uv add --optional mcp mcp
```

**Interpretation:** Those profile commands are separate examples, not a universal install script. For non-packaged one-off scripts, use the existing project style; do not retrofit packaging if it adds no value. Notebook kernels and native binary dependencies must be verified for Python 3.14 and the actual target OS/architecture.

## `uv` is the only Python project and dependency manager

### New project bootstrap

```bash
# Ensure uv is installed using your organization's approved method.
uv --version
uv python install 3.14
uv init --package --python 3.14 my-project
cd my-project
uv python pin 3.14
uv add pydantic
uv add --dev pytest pytest-cov ruff mypy
uv lock
uv sync --locked
uv run --locked python --version
```

`uv init --package` is an explicit packaged-project choice. For an existing repository, **do not run `uv init` over it**. Applications, libraries, and scripts have different packaging needs; use the repository's existing generated `[build-system]` or initialize deliberately. `uv python install` may need internet access and may be disallowed on locked-down corporate machines; in that case use an approved CPython 3.14 interpreter already installed and point `uv` at it.

Do not activate `.venv` solely to run project commands. `uv run` automatically uses the project environment; this avoids Windows/macOS/Linux activation differences.

### Dependency operations

```bash
uv add httpx                     # Example runtime dependency for network apps
uv add --dev pytest             # Development group
uv add --group lint ruff         # Optional dedicated group
uv remove httpx
uv lock                         # Resolve/update the lockfile intentionally
uv lock --check                 # Fail if lockfile is stale
uv sync --locked                # Use the committed lockfile
uv tree                         # Inspect resolved dependencies
uv run --locked python -m my_project
uv build                        # Produce sdist and wheel under dist/
uv build --no-sources           # Stronger check for publishable packages
uv audit                        # Needs network; check `uv audit --help` on the pinned uv
```

The examples above are **alternatives**, not instructions to add dependencies that the project does not need. Prefer `uv add`/`uv remove` to hand-editing dependency lists. `uv.lock` should be committed for reproducible applications and normally for this repository's development workflow; publishing a library does not force downstream consumers to adopt its lockfile.

- Do not mix `uv` and `pip` in instructions or automation. Avoid `uv pip ...` in ordinary managed-project workflows: the high-level `uv add`, `uv sync`, and `uv run` workflow is the source of truth.
- Use normal runtime dependencies for code needed in production; development tools belong in dependency groups; optional features belong in extras only when they are actually optional to consumers.
- Do not silently upgrade every package for a localized change. Use the smallest needed dependency update; inspect changed transitive dependencies.
- CI must use `uv sync --locked` or equivalent locked/frozen behavior and `uv lock --check` to prevent accidental lock regeneration.
- Check package license, release health, supply-chain posture, Python 3.14 support, platform wheels, and transitive impact before adding packages.
- Do not commit `.venv/`, secrets, caches, `dist/`, or machine-specific paths.

### Representative `pyproject.toml`

This example is for a **packaged** project called `my-project`. The `uv_build` constraint shown is an example; keep the version range generated by your installed `uv init` or deliberately update it in a reviewed dependency change. If the package name differs, adjust the import package and coverage target.

```toml
[project]
name = "my-project"
version = "0.1.0"
description = "A test-first Python 3.14 application"
readme = "README.md"
requires-python = ">=3.14"
dependencies = ["pydantic"]

[build-system]
requires = ["uv_build>=0.13.7,<0.14"]
build-backend = "uv_build"

[dependency-groups]
dev = [
    "pytest",
    "pytest-cov",
    "ruff",
    "mypy",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers --strict-config"
xfail_strict = true
filterwarnings = ["error"]
markers = [
    "integration: tests requiring controlled external resources",
    "slow: tests excluded from fast feedback",
    "contract: provider/client compatibility tests",
]

[tool.ruff]
target-version = "py314"
line-length = 100

[tool.ruff.lint]
# The first line is the minimum. The second line enforces rules this guide states in words;
# see "Enforcement" below for what each one catches.
select = [
    "E4", "E7", "E9", "F", "I", "UP", "B", "SIM", "RUF",
    "S", "BLE", "DTZ", "PTH", "PT", "C4", "TID", "PGH", "C90",
]

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106"]   # assert, and fake credentials in tests

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.ruff.format]
quote-style = "double"
indent-style = "space"

[tool.mypy]
python_version = "3.14"
strict = true
mypy_path = "src"
plugins = ["pydantic.mypy"]              # Pydantic is in the baseline; without this, settings models fail strict mode
enable_error_code = ["ignore-without-code"]

[tool.coverage.run]
branch = true
source = ["my_project"]

[tool.coverage.report]
show_missing = true
fail_under = 85
```

The coverage threshold is an initial **project-level policy example**; do not confuse a percentage with quality. Increase it for critical business logic. If an existing repo already uses Pyright, ty, Hatchling, or another established checker/build backend, preserve that setup unless a deliberate migration is requested.

### Universal commands and Windows/PyCharm notes

```bash
uv run --locked pytest -q
uv run --locked pytest tests/unit/test_pricing.py -q
uv run --locked pytest -k "retry or idempotency" -q
uv run --locked pytest -m "not integration and not slow" -q
uv run --locked pytest -m integration -q   # Only with authorized test resources
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest --cov=my_project --cov-branch --cov-report=term-missing
uv lock --check
uv audit                       # Requires network and uv with audit support
uv build
```

`uv run ...` works in PowerShell, Windows Terminal, macOS, and Linux shells without activation. In a Windows IDE, select `.venv\\Scripts\\python.exe` as the interpreter; on Unix, `.venv/bin/python`. Never hardcode those platform paths inside application code. For controlled VDI environments, respect client IT policies, proxy/certificate policies, and approved package indexes; do not bypass TLS verification to make installations work.

## Enforcement: make the rules fail the build

A rule that lives only in prose gets broken. Wherever this guide states a rule, prefer a check that fails when the rule is broken. Add the checks a repository needs; do not add all of them by reflex.

| Rule in this guide | Check that enforces it |
|---|---|
| No broad `except Exception` | Ruff `BLE` |
| Timezone-aware datetimes only | Ruff `DTZ` |
| No `shell=True`, no SQL built from strings, no unsafe deserialization | Ruff `S` |
| `pathlib` over `os.path` | Ruff `PTH` |
| Idiomatic pytest (parametrize, `raises` with `match`) | Ruff `PT` |
| No blanket `# noqa` or `# type: ignore` | Ruff `PGH`; mypy `ignore-without-code`; `RUF100` flags suppressions that no longer apply |
| Small, cohesive functions | Ruff `C90` with `max-complexity = 10` |
| A banned import (for example `requests` where HTTPX is the standard) | Ruff `TID251` with a `banned-api` table |
| No `print` in library or service code | Ruff `T20` (leave it off for scripts and CLIs that print on purpose) |
| Docstrings on public interfaces | Ruff `D` with one convention (`google` or `numpy`), tests excluded |
| Async code does not block | Ruff `ASYNC` (only when the project has async code) |
| Domain and services never import adapters, the CLI or a UI framework | `import-linter` contracts |
| Unit tests never touch the network | `pytest-socket` with `--disable-socket` |
| No `from __future__ import annotations` | A small test over `src/` (below) |
| `xfail` cannot hide a test that now passes | `xfail_strict = true` |
| Warnings do not pile up unread | `filterwarnings = ["error"]`, with narrow, commented exceptions |

### Layer boundaries with import-linter

```bash
uv add --dev import-linter
uv run --locked lint-imports
```

```toml
[tool.importlinter]
root_package = "my_project"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "Domain and services never import adapters or entry points"
type = "forbidden"
source_modules = ["my_project.domain", "my_project.services"]
forbidden_modules = ["my_project.adapters", "my_project.cli", "typer", "fastapi", "PySide6"]

[[tool.importlinter.contracts]]
name = "Only adapters import the HTTP client"
type = "forbidden"
source_modules = ["my_project.domain", "my_project.services", "my_project.cli"]
forbidden_modules = ["httpx"]
allow_indirect_imports = true
```

Run it in CI next to Ruff and mypy. Add a test that plants a forbidden import and confirms the contract fails, so the contract itself cannot silently stop working.

### No network in unit tests

```bash
uv add --dev pytest-socket
```

```toml
[tool.pytest.ini_options]
addopts = "-ra --strict-markers --strict-config --disable-socket --allow-unix-socket"
```

A test that needs a socket then has to say so, with the `integration` marker and the plugin's own opt-in.

### No future-annotations import

```python
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"


def test_no_future_annotations_import() -> None:
    offenders = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if "from __future__ import annotations" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
```

### Third-party packages without type information

Do not set `ignore_missing_imports` globally. Name each package, and say why:

```toml
[[tool.mypy.overrides]]
module = ["docx", "docx.*"]
# python-docx ships no type information; only the converter adapter imports it.
ignore_missing_imports = true
```

Keep such imports inside one adapter module, so the untyped surface stays small.

## Suppressions

Every suppression is a small debt. It must be narrow, explained and findable.

| Suppression | Rule |
|---|---|
| `# noqa` | Always with a code and a reason: `# noqa: S608  # values are bound parameters`. Never bare. |
| `# type: ignore` | Always with an error code and a reason: `# type: ignore[call-overload]  # stub is wrong, see <link>` |
| `# pragma: no cover` | Only for code that cannot run in the test environment (another operating system's branch, a defensive `raise AssertionError`). Say which. |
| `pytest.mark.skip` | Only with `reason=`, and only for an environment the test cannot run in. Not for a failing test. |
| `pytest.mark.xfail` | Only for a known, tracked defect, with `reason=` naming it. `xfail_strict` makes it fail once the defect is fixed. |
| `git commit --no-verify`, `SKIP=...` | Never to get past a failing hook. If a tool's own commits must skip hooks by design, record that as a decision and run the same check another way. |
| Lowering `fail_under`, deleting a test, narrowing a marker expression in CI | A requirement change. It needs the same review as code. |

Before adding one, ask whether the code can change so the check passes. Remove a suppression when its reason goes away; `RUF100` and mypy's `warn_unused_ignores` (part of strict mode) report the ones that are no longer needed.

## Size and complexity

"Small cohesive functions" needs a number, or files grow one reasonable change at a time.

- **Functions:** complexity at most 10 (`C90`). Split at a natural seam, not arbitrarily.
- **Modules:** treat about 500 lines as the point to stop and split by responsibility. A module past 800 lines needs a reason in the review.
- **Split by what changes together.** A module that both decides and performs I/O is two modules.
- Do not split purely to satisfy the number. Three cohesive 600-line modules beat nine fragments that only make sense read together.
