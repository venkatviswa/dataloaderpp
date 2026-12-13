# Windows and macOS runs

Each push runs the full gate on Linux only, to save runner minutes (Venkat, Dec 13). An
intent can close on Linux green; Windows and macOS run when a release milestone closes, by
a manual run of the Gate workflow or a `v*` tag, and for `[platforms]` commits
(docs/standards/ci.md). Add a row after each green Windows and macOS run, listing the done
intents it covered. `scripts/build_status.py` shows every done intent not listed here as
owed a Windows and macOS run; a milestone closes only once that list is empty for it.

| Date | Commit | Intents covered |
|---|---|---|
| 2026-12-13 | abd50fd | INT-001, INT-002, INT-005, INT-006, INT-007, INT-008, INT-009, INT-011, INT-015, INT-047 |
| 2026-12-13 | 78d5fb0 | INT-016 (Gate run 49134306424, all three platforms) |
