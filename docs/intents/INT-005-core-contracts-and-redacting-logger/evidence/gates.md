# INT-005 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, uv 0.11.32, Dec 13, 2026, at commit 9dfa900. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 294 passed, 2 skipped (no IPv6 here; the headless-only check). Core branch coverage 98% (errors 100%, models 97%, redaction 99%). The dependency audit is blocked in this workspace (api.osv.dev refused by network policy, see Known issues).

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49118186045 | c1342c2 | Full gate, windows-latest and macos-latest | Failed: secret scan flagged the two made-up Salesforce tokens in `tests/security/_planted.py` (the local scan reads tracked files only, and they were not yet tracked) |
| Gate 49118186045 | c1342c2 | Headless CLI without PySide6, ubuntu-latest and windows-latest | Green |
| Gate 49118675338 | 9dfa900 | Full gate and headless jobs, all four | Green, 11 of 11 gates, dependency audit included (48 packages, no known vulnerabilities) |

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Exit codes (CLI-07) and lineage models are not here; the intent's Out of scope names INT-008 and INT-010.
- [Security] A string reaches a log line only as `Safe` or as an ID made by `new_id`; a record value typed into the message itself is caught by ruff's `G` rules, not the formatter. Secrets are scrubbed everywhere.
- [Security] The canary found that the standard logging handler prints the raw record to stderr when a write fails; `RedactingStreamHandler` fixes it and the canary now covers it.
- [Bugs] An enum whose value is not a string, number or boolean is redacted rather than risk a JSON error that would drop the line.
