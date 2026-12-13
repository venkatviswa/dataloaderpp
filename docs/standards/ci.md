# CI, hooks and review gates

The CI pipeline, local hooks, supply-chain checks and the pre-merge checklist. Read this before changing a workflow or preparing a merge.

A typical CI pipeline using an already-installed approved `uv` executable and Python 3.14 should run:

```bash
uv python install 3.14
uv lock --check
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest -m "not integration and not slow" --cov=my_project --cov-branch --cov-report=term-missing
uv audit                    # Supported uv version + network needed; track blockers
uv build
```

Use the CI runner's official `uv` installation/setup action when available, pin action versions according to organizational policy, and cache dependencies appropriately. For a public distributable package, add `uv build --no-sources` and a smoke test installing the produced wheel into an isolated environment. Run sandbox integration and end-to-end checks only in appropriately authorized jobs, never from an untrusted pull request with write credentials.

## Example GitHub Actions check workflow

A new shared repository should include `.github/workflows/ci.yml` with read-only permissions and no access to live integration secrets on untrusted pull requests. This example uses current **major-version action tags for readability**; in a production repository, replace them with reviewed, pinned commit SHAs, and pin the `uv` version through the setup action or organizational toolchain configuration. Check the action and tool versions against [Versions checked](#versions-checked) before copying this file: they go stale quickly.

```yaml
name: Python quality
on:
  push:
  pull_request:
permissions:
  contents: read
jobs:
  quality:
    runs-on: ubuntu-latest       # Add macos-latest and windows-latest in a matrix when the product supports them
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@v10.3.2   # Full release tag; a commit SHA is better
        with:
          version: "0.13.7"       # Pin the tool; upgrade intentionally
          enable-cache: true
      - name: Install CPython 3.14
        run: uv python install 3.14
      - name: Check lockfile and install
        run: |
          uv lock --check
          uv sync --locked
      - name: Lint, format, and typing
        run: |
          uv run --locked ruff check .
          uv run --locked ruff format --check .
          uv run --locked mypy src
      - name: Offline tests and branch coverage
        run: uv run --locked pytest -m "not integration and not slow" --cov=my_project --cov-branch --cov-report=term-missing
      - name: Dependency advisory audit
        run: uv audit
      - name: Package build
        run: uv build
```

Replace `my_project` with the real import package. Use separate, explicitly authorized jobs for sandbox integration, E2E, database migration and publishing. An interrupted advisory service is a **blocked security check**, not a verified pass. Production deployments need artifact provenance, signed/pinned dependencies or other organizational supply-chain controls as required.

## This repository: GUI job matrix and headless CLI job

DataLoader++ adds two kinds of CI job to the quality workflow above (SPEC §16.1, §16.1.1, CLI-17, GUI-02, ADR-0019). Every job uses Python 3.14 and `uv sync --frozen`.

| Job | Runners | Install | What it runs |
|---|---|---|---|
| GUI tests | Windows, macOS, Linux | With the `gui` extra | `tests/gui` and `tests/e2e` with pytest-qt. Windows and macOS use the native Qt platform plugin; Linux sets `QT_QPA_PLATFORM=offscreen` in the job environment only, never in the app or release builds (Profile D). Native GUI runs on hosted Windows and macOS runners are TBC in the first CI intent. The screenshot comparisons (GUI-06) run on Linux offscreen only, as the single reference platform. |
| Headless CLI | Linux, Windows | Without the `gui` extra | Asserts that `import PySide6` fails, then runs the CLI suite and the CLI side of the parity scenarios (CLI-01). It backs the import-linter rule that `cli` never imports PySide6 (CLI-17). |

**Runner minutes (Venkat, Dec 13).** Each push runs the full gate and the headless job on Linux only, and an intent can close on Linux green. Windows and macOS run when a release milestone closes (a `v*` tag, or a manual run of the Gate workflow before the release is tagged) and for commits whose message holds `[platforms]`, which platform-specific changes use (packaging, paths, keyring, disks, time zones). `BUILD_STATUS.md` lists the intents closed since the last Windows and macOS run; a milestone closes only once that run is green. The performance workflow runs on Linux per change and on Windows and macOS by hand.

GUI tests are part of the full gate (GUI-08): an intent that changes `ui/` adds or updates GUI tests, and its red run includes them. Offscreen runs do not replace the packaged smoke test on a real display each release (GUI-07, `docs/RELEASE.md`).

## Local hooks: choose `prek` or `pre-commit`

CI is the source of truth; local Git hooks provide fast feedback. For new repos, `prek` is a practical, compatible hook runner; an existing team using `pre-commit` need not migrate. Configure **one** tool, not both, and run the same Ruff commands under the committed `uv.lock`.

```bash
uv add --dev prek
uv run --locked prek install
uv run --locked prek run --all-files
```

Example `.pre-commit-config.yaml` for either hook runner:

```yaml
repos:
  - repo: local
    hooks:
      - id: ruff-check
        name: Ruff lint
        entry: uv run --locked ruff check
        language: system
        types_or: [python, pyi]
      - id: ruff-format
        name: Ruff format validation
        entry: uv run --locked ruff format --check
        language: system
        types_or: [python, pyi]
```

Run full mypy, pytest and security audits in CI rather than blocking every local commit with long, environment-dependent checks. `prek` itself is a developer dependency; it is *not* a replacement dependency manager for `uv`.

## Pre-merge checklist

- [ ] Feature/bug acceptance criteria are recorded.
- [ ] New or changed behavior has a meaningful pre-implementation failing test (or documented exception).
- [ ] Unit, boundary, failure, and regression scenarios are covered.
- [ ] External integration tests are isolated and gated.
- [ ] Python 3.14 syntax, typing, and runtime compatibility are reviewed.
- [ ] `ruff check`, `ruff format --check`, and the configured type checker pass.
- [ ] Relevant pytest suites pass deterministically.
- [ ] Pydantic schemas and `pydantic-settings` cover changed external/configuration boundaries; secrets never enter logs.
- [ ] HTTP integrations use bounded HTTPX timeouts and offline tests where applicable.
- [ ] `uv.lock` is current, reviewed, and committed when needed.
- [ ] `uv audit` ran in an authorized networked environment, or is explicitly marked blocked with an owner.
- [ ] `uv build` passes for packaged projects.
- [ ] No secrets, unsafe logging, auth bypasses, or accidental destructive writes are introduced.
- [ ] Trace/log context is propagated and sensitive data is scrubbed if observability changed.
- [ ] Appropriate profile-specific tools are installed; unnecessary dependencies were avoided.
- [ ] For Profile D: GUI and worker-lifecycle tests pass; native OS packaging smoke tests are reported; Qt thread affinity and secrets/preferences are reviewed.
- [ ] Documentation, examples, and changelog/migration notes are updated if required.
- [ ] Performance/concurrency claims have benchmarks or are clearly marked unverified.
- [ ] Any skipped checks are disclosed with reason and follow-up.

## Dependency and software-supply-chain checks

For a version of `uv` that supports the command (verify with `uv audit --help`), run `uv audit` against the lockfile to check for known vulnerabilities and adverse dependency statuses. `uv audit` uses online advisory data and **cannot run fully offline**; CI must classify a blocked audit as **not executed**, not as a clean report. Audit **all** project dependency groups and extras by default (the current command does this unless excluded).

```bash
uv --version               # Then `uv audit --help`: the command arrived in the 0.11 series
uv lock --check             # Confirms dependency declarations and lock agree
uv audit                   # Requires network/advisory service access
uv tree                    # Review transitive dependency changes
```

Treat actionable critical/high advisories as blocking under the team's security policy. Evaluate false positives, affected versions, reachability, remediation and temporary exceptions; document the owner, expiration date and mitigation. Do not silence the command or auto-upgrade every dependency without reviewing behavior changes. In regulated environments, consider a CycloneDX software bill of materials (`uv export --format cyclonedx1.5`) and required license analysis. A green advisory report does not prove dependencies are free from all vulnerabilities.

## Versions checked

Tool and action versions are the part of this guide that goes stale first. Before copying a version from an example, confirm it. Update this table when you do.

| Item | In the examples | Last checked | What was found |
|---|---|---|---|
| `actions/checkout` | `@v7` | 2026-11-22 | v7 is current (v7.0.1 in its changelog) |
| `astral-sh/setup-uv` | `@v10.3.2` | 2026-11-22 | v10.3.2 was released on 2026-10-22. Its documentation shows full release tags or commit SHAs, so do not assume a floating `@v10` tag. |
| `uv audit` | used in CI | 2026-11-22 | Present in uv 0.11.32 (`uv audit --help` works). Announced in June 2026 as a preview feature that may change; check whether the pinned uv still warns that it is experimental. |
| `uv export --format cyclonedx1.5` | supply-chain section | 2026-11-22 | Present in uv 0.11.32 |
| uv `0.13.7`, `uv_build>=0.13.7,<0.14` | examples | not checked | Confirm the release exists before pinning. Prefer the range your installed `uv init` generates. |
| `pyside6-deploy --no-install` | Profile D | not checked | Confirm against the installed PySide6 release |

Rules for agents:

- **Never copy a version number from memory or from this guide into a workflow without checking it.** Look at the action's releases page, or run the tool's `--version` and `--help`.
- **Pin, then upgrade on purpose.** Pin actions to a full release tag or a commit SHA, and the `uv` version through the setup action. Let Dependabot or Renovate propose updates.
- **A preview feature is not a stable gate.** If `uv audit` prints an experimental warning, keep the step but expect its flags and output to change.
- **Say what you could not verify.** An unchecked version goes in the report as unchecked.
