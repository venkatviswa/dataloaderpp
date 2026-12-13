# INT-001 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, uv 0.11.32, Dec 13, 2026, after Venkat approved installing the dev tools. `uv sync --frozen --extra gui`, then `bash scripts/check.sh`: 10 of 11 gates passed. The dependency audit could not run here, because this workspace's network settings refuse api.osv.dev; that is a blocked check, not a pass, and the Windows and macOS CI runs must show it green. Windows x64 and macOS arm64 have not run yet.

`uv run --frozen dlpp` and `uv run --frozen dataloaderpp` both printed the not-built-yet line and exited 0.

Headless check (separate environment, `uv sync --frozen` without the gui extra): PySide6 not found, then `DLPP_HEADLESS=1 pytest tests/unit tests/security`: 46 passed, 1 skipped (IPv6 sockets unavailable on this machine).

```text
==> lockfile is current
Resolved 25 packages in 2ms
    ok: lockfile is current
==> ruff lint
All checks passed!
    ok: ruff lint
==> ruff format
27 files already formatted
    ok: ruff format
==> mypy (strict)
Success: no issues found in 10 source files
    ok: mypy (strict)
==> import contracts

╔══╗─────────▶╔╗ ╔╗      ╔╗◀───┐
╚╣╠╝◀─────┐  ╔╝╚╗║║────▶╔╝╚╗   │
 ║║   ╔══╦══╦╩╗╔╝║║  ╔╦═╩╗╔╝╔═╦══╗
 ║║╔══╣╔╗║╔╗║╔╣║ ║║ ╔╬╣╔╗║║ ║│║╔═╝
╔╣╠╣║║║╚╝║╚╝║║║╚╗║╚═╝║║║║║╚╗║═╣║
╚══╩╩╩╣╔═╩══╩╝╚═╝╚═══╩╩╝╚╩═╩╩═╩╝
  └──▶║║                    ▲ 
      ╚╝────────────────────┘


---------
Contracts
---------

Analyzed 12 files, 2 dependencies.
----------------------------------

core imports only the standard library and Pydantic KEPT
engines import only core, Polars and DuckDB from the package KEPT
application never imports connectors, infrastructure, clients, PySide6 or HTTPX KEPT
connectors.salesforce never imports application, engines, clients or PySide6 KEPT
infrastructure never imports application, engines, clients or PySide6 KEPT
cli never imports PySide6 or ui, directly or indirectly (CLI-17) KEPT
ui reaches connectors and infrastructure only through the composition root KEPT

Contracts: 7 kept, 0 broken.
    ok: import contracts
==> tests
..........................s.s..................                          [100%]
=========================== short test summary info ============================
SKIPPED [1] tests/security/test_no_network.py:26: this machine cannot open IPv6 sockets
SKIPPED [1] tests/security/test_no_pyside6.py:32: only the headless CI job installs without the gui extra (CLI-17)
45 passed, 2 skipped in 2.85s
    ok: tests
==> core branch coverage of at least 90%
Name                                Stmts   Miss Branch BrPart  Cover   Missing
-------------------------------------------------------------------------------
src/dataloaderpp/core/__init__.py       0      0      0      0   100%
-------------------------------------------------------------------------------
TOTAL                                   0      0      0      0   100%
    ok: core branch coverage of at least 90%
==> model allowlist
model allowlist check passed: 0 model(s), all allowed
    ok: model allowlist
==> deny-list scan
deny-list scan skipped: DLPP_DENY_LIST is not set
    ok: deny-list scan
==> secret scan
scan_secrets: 0 finding(s)
    ok: secret scan
==> dependency audit
warning: `uv audit` is experimental and may change without warning. Pass `--preview-features audit-command` to disable this warning.
error: Request failed after 3 retries
  Caused by: error sending request for url (https://api.osv.dev/v1/querybatch)
  Caused by: client error (Connect)
  Caused by: tunnel error: unsuccessful
    FAILED: dependency audit

FAILED gates: dependency audit
```

## CI run, Windows and macOS

GitHub Actions run 49114685780 on branch `build/0.1.0-foundation` at commit 7e1a8c6, Dec 13, 2026, 13:20 UTC, workflow `.github/workflows/gate.yml`. All four jobs passed.

| Job | Runner image | Result |
|---|---|---|
| Full gate (windows-latest) | windows-2025-vs2026, Windows Server 2025 x64 | All gates passed, 11 of 11 |
| Full gate (macos-latest) | macos-26-arm64 | All gates passed, 11 of 11 |
| Headless CLI without PySide6 (windows-latest) | windows-2025-vs2026 | PySide6 not found; 47 passed |
| Headless CLI without PySide6 (ubuntu-latest) | ubuntu-latest | PySide6 not found; 47 passed |

Both full-gate jobs installed CPython 3.14.6 and `pyside6-essentials==6.12.1` with `uv sync --frozen --extra gui`, printed the not-built-yet line from `dlpp` and `dataloaderpp`, and ran `bash scripts/check.sh`. Tests: 46 passed, 1 skipped (the headless-only check, by design). The dependency audit ran there: "Found no known vulnerabilities and no adverse project statuses in 24 packages". The gate-script test with its stub `uv` passed under Git Bash on Windows.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Bugs] The Windows run of the gate-script test (stub `uv` under Git Bash) was unproven until CI; it passed in run 49114685780.
- [Security] The socket guard blocks TCP connects and `create_connection`, not UDP sends or DNS lookups; widen it if a later intent needs that.
- [Security] The deny-list scan prints file paths; a path that itself holds a listed name would show it.
- [Spec] `models/manifest.yaml` is new beside the allowlist; it is in Files that change and in Decisions.
