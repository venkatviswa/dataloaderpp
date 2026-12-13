# INT-008 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, at commit 85edf7c. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 382 passed, 2 skipped (no IPv6 here; the headless-only check). Core branch coverage 99% (preferences 100%). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy, see Known issues). By hand: `dlpp --version`, `DLPP_CLI_OUTPUT=json dlpp --version`, `dlpp --text`, `DLPP_CLI_OUTPUT=yaml dlpp` (exit 2, value not shown) and `dlpp` over a damaged `preferences.toml` (note on stderr, file renamed, exit 0) behaved as the tests say.

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49119704828 | 46e0d06 (part 1) | Full gate and headless jobs, all four | Green |
| Spike packaging 49119704777 | 46e0d06 (part 1) | One-folder bundle smoke, Windows and macOS | Green; the bundled `dlpp` still prints the not-built line |
| Gate 49120573044 | 85edf7c (part 2) | Full gate (windows-latest, macos-latest), headless CLI (ubuntu-latest, windows-latest) | Green, 11 of 11 gates on Windows, dependency audit included (53 packages, no known vulnerabilities) |

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] The AC-38 scan after a two-client session waits for INT-047, as the intent's Out of scope says; this intent scans a file written with every preference set.
- [Spec] A newer `schema_version` is set aside, not migrated. Migrations come with the first schema change.
- [Security] Refusals of a preference or `DLPP_*` value name the setting, never the value; tested with planted values. A notice about a damaged file names the backup file only.
- [Security] Window state is a base64 blob capped at 16 KB; the alphabet keeps out paths and prose, but it is opaque bytes from Qt by design (ADR-0017).
- [Bugs] `--json` and `--text` are found by a plain scan of the arguments before parsing, so the error format is right even when parsing fails; a later command whose argument is literally `--json` would also switch the format. Fine until such a command exists.
- [Bugs] A preference file that cannot be opened or renamed is left as it is and the run goes on with defaults.
