# INT-009 gate run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, at commit 4012c54. `bash scripts/check.sh`: 10 of 11 gates passed. Tests: 649 passed, 2 skipped. Import contracts 7 kept. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions:

| Run | Commit | Job | Result |
|---|---|---|---|
| Gate 49128620169 | 4012c54 | Full gate (windows-latest, macos-latest), headless CLI (ubuntu-latest, windows-latest) | Green, dependency audit included |

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Column names live only in the Parquet table inside the workspace; `state.sqlite` keeps the column count and a checksum of the column list.
- [Security] DuckDB's error text quotes the record ("Original Line: ..."); `_translate` keeps only the line number and a reason code, and the tests check that no value reaches a message.
- [Security] The source file is copied into the workspace `tmp/` before parsing, so the locked workspace database never reads outside its folder, and the stored bytes are the ones parsed.
- [Bugs] If the second artifact write fails after the first, the source artifact stays without a table and no import record is written. Rare (disk full); the source is still a valid immutable artifact.
- [Bugs] The whole file is held in memory; streaming is on the backlog.
