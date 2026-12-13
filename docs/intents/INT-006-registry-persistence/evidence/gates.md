# INT-006 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, at commit 07d7a2e. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 478 passed, 2 skipped (no IPv6 here; the headless-only check). Core branch coverage 99% (registry 100%). Import contracts 7 kept. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy, see Known issues) and passed in CI.

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49121585076 | d46b784 (part 1) | Full gate and headless jobs, all four | Green |
| Gate 49122057493 | 07d7a2e (part 2) | Full gate (windows-latest, macos-latest), headless CLI (ubuntu-latest, windows-latest) | Green, 11 of 11 gates on Windows, dependency audit included (53 packages, no known vulnerabilities); 477 passed, 3 skipped (owner-only permission checks skip on Windows) |

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Archive is one-way; restore is parked in BACKLOG. Bindings, connection history and scope checks wait for INT-013 and INT-021, as the intent's Out of scope says.
- [Spec] No `dlpp` command uses the registry yet; the service is reached through `bootstrap.registry_service`. Commands come with INT-047 and the Environment Manager with INT-012.
- [Security] A display name the redactor would change (a token, session ID or `client_secret=`) is refused; record-like names such as a company name are allowed, since a client name is the point. Registered secrets that match no pattern can only be caught once the keyring registers them (INT-020).
- [Security] The file is created owner-only (0600, folder 0700) on macOS and Linux; on Windows it relies on the user profile ACL.
- [Security] Log events carry IDs, kinds and counts; the test plants names and a path and finds none in the log lines.
- [Bugs] Turning Remember recents off clears entries before saving the setting; if the second write failed, recents would be empty but still on. Each is one statement in autocommit, and the next record would simply start again, so no data is at risk.
- [Bugs] `search_clients` filters in Python over the active list; fine for the 20-client scale the spec names.
