# INT-047 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, at commit 3f5ea91. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 593 passed, 2 skipped. Core branch coverage 99%. Import contracts 7 kept. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and passed in CI.

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49124099644 | 8e3428b (part 1) | Full gate and headless jobs, all four | Green |
| Gate 49124520287 | 3f5ea91 (part 2) | Full gate (windows-latest, macos-latest), headless CLI (ubuntu-latest, windows-latest) | Green; Windows 11 of 11 gates, dependency audit included (53 packages, no known vulnerabilities); 591 passed, 4 skipped |

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] `ENV` is an ID or `CLIENT FAMILY ALIAS`, and `--family` is a flag; recorded under Departures in the intent.
- [Spec] Connection state is always `not_connected` and the verified org ID is null until sign-in (INT-021) and verify (INT-023).
- [Security] Command results show names and folders, as asked; logs carry IDs only; the AC-38 scan finds no name, ID or path in `preferences.toml` and no name in folder or file names.
- [Security] Not-found refusals never quote the name typed; another client's workspace refuses like a missing one, by name or by ID.
- [Bugs] Assign moves the folder before the index row changes; a refused index write moves it back. A crash between the two would leave the index pointing at the old folder; opening then refuses with a missing state file rather than reading the wrong scope. Parked as a recovery check in BACKLOG.
