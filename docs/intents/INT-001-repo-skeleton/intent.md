# INT-001: Repo skeleton and gates

- **Release:** 0.1.0 (foundation)
- **SPEC IDs:** STD-01, STD-02, STD-03, STD-04, STD-05, STD-08, AC-34
- **ADRs touched:** none (ADR-0012 model allowlist is enforced here)
- **Size:** one to two days part-time
- **Status:** in progress (green on Linux Dec 13, 2026 except the dependency audit, which the cloud workspace cannot reach; waiting on the Windows and macOS CI run)
- **Mockup:** none

## Why

Every later intent depends on one command that proves the code is safe to commit. Building the gates first means no rule in CLAUDE.md or AGENTS.md is only written down.

## Scope

- In: `pyproject.toml` (`requires-python = ">=3.14"`, package `dataloaderpp`, console scripts `dataloaderpp` and `dlpp` as stubs), `uv.lock`, empty layer packages from ARCHITECTURE §1 (`core`, `engines`, `application`, `connectors/salesforce`, `infrastructure`, `cli`, `ui`) each with `__init__.py`, `.importlinter` with the contracts in ARCHITECTURE §2, ruff and mypy config (strict on `core`, `engines`, `application`, `connectors`), `scripts/check.sh`, `scripts/check_models.py` with `models/allowlist.yaml` (empty list plus a denied-publisher list), `scripts/scan_deny_list.py`, `tests/conftest.py` with the socket guard and the `DLPP_DATA_DIR`/`HOME` guard, GitHub Actions workflow running the gate on `windows-latest` and `macos-latest` (arm64).
- Out: any app code (INT-005 onward); PyInstaller (INT-002); CLI commands (INT-008).

## Decisions made before starting

- Package name `dataloaderpp`; CLI name `dlpp` (TBC with the product name review, SPEC §15.1).
- Coverage floor: 90% branch for `core` now; floors for other packages are set by the intent that first fills them.
- The denied-publisher list for models names Chinese-origin publishers and the Qwen, BGE and GTE families (STD-06); the allowlist starts empty because the MVP ships no model.
- `uv audit` runs in the gate; a finding with no fix is recorded in Known issues, not suppressed.
- Made while building (Dec 13, 2026), for review:
  - The models the app bundles or can download are listed in `models/manifest.yaml` (empty); `scripts/check_models.py` checks each against `models/allowlist.yaml`, and also refuses an allowlist entry from a denied publisher or family. Families match on whole word parts of the model ID, so fine-tunes are caught (STD-07).
  - The `gui` extra names `PySide6-Essentials>=6.12` (the core Qt modules); INT-002 confirms the exact pin on Windows and macOS.
  - pytest-qt is not added yet: INT-048 adds it with the GUI harness, so the headless job has no Qt plugin to load.
  - `ruff format` skips Markdown, because the code samples in `docs/standards/` are examples, not gated code.
  - CI pins uv 0.11.32, the version that writes `uv.lock`, and the action tags in `docs/standards/ci.md` "Versions checked".
  - The per-package coverage floor is a separate gate: `coverage report --include` on `core` with `--fail-under=90`.

## Open questions

- None.

## Files that change

- pyproject.toml
- uv.lock
- .importlinter
- .gitignore
- .github/workflows/gate.yml
- src/dataloaderpp/**
- scripts/check.sh
- scripts/check_models.py
- scripts/scan_deny_list.py
- models/allowlist.yaml
- models/manifest.yaml
- tests/**

## Departures

- `tests/unit/test_cli_stub.py`, `tests/unit/test_scan_deny_list.py`: tests for the entry-point stub and the deny-list scan, which the Tests first table did not name.
- `tests/security/test_no_pyside6.py`: the CLI-17 check from the BUILD_PLAN row; it runs everywhere for the entry point and in the headless job for the missing package.

## Guardrails

- Rules 4, 5, 6 and 10 in CLAUDE.md §4.
- No network in tests; the gate itself may fetch only through `uv` with the lockfile.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/unit/test_gate_script.py` | `check.sh` exits non-zero when any one gate fails (simulated by a stub) | Script missing |
| `tests/security/test_model_allowlist.py` | A model entry from a denied publisher fails the check; an entry not on the allowlist fails | Checker missing |
| `tests/security/test_import_boundaries.py` | A planted `import PySide6` in `core` fails `lint-imports` | Contracts missing |
| `tests/security/test_data_dir_isolation.py` | `DLPP_DATA_DIR` and `HOME` point at temp folders during tests; the real default folder does not exist after the run | Fixture missing |
| `tests/security/test_no_network.py` | Opening a socket in a test fails | Guard missing |

## Done when

- [ ] `uv sync --frozen` and `bash scripts/check.sh` pass on Windows x64 and macOS arm64 in CI, with `scripts/ain/scan_secrets.py --tracked` as one of its gates
- [x] Each of the five tests above failed first (red run saved) and passes now
- [x] `uv run dlpp` and `uv run dataloaderpp` start and exit 0 with a "not built yet" message
- [x] ARCHITECTURE layer table matches `.importlinter`; TEST_PLAN §3 and §4 rows for INT-001 marked built
- [ ] Intent ledger row INT-001 has the commit; CHANGELOG Unreleased lists the skeleton
