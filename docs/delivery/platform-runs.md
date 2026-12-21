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
| 2026-12-15 | 19b96a9 | INT-003, INT-067, INT-017, INT-019, INT-050, INT-010, INT-051, INT-048, INT-012, INT-013, INT-014, INT-018, INT-052, INT-053, INT-020, INT-021, INT-054, INT-055, INT-056, INT-057, INT-058, INT-059, INT-060, INT-061, INT-062, INT-063, INT-064, INT-065, INT-024, INT-026, INT-027, INT-028, INT-030, INT-032, INT-029, INT-022, INT-025, INT-023, INT-031, INT-033, INT-034, INT-035, INT-036, INT-037, INT-038, INT-040, INT-045, INT-041, INT-039, INT-042, INT-043, INT-044 (Gate run 49629079689, all three platforms, after the INT-067 Windows fixes) |
| 2026-12-15 | ac8dbea | INT-066 (Gate run 49642813667, all three platforms; the run lock on fcntl and msvcrt) |
| 2026-12-15 | 7814b49 | INT-068, INT-069 (Gate run 49658335134, all three platforms) |
| 2026-12-16 | 67dc670 | INT-076, INT-077 (Gate run 49683378870, all three platforms; run 49678535449 on 4f12b57 failed one Settings layout test on Windows and macOS, fixed in 67dc670) |
| 2026-12-16 | c500ff5 | INT-071, INT-072 (Gate run 49696664334, all three platforms) |
| 2026-12-16 | ff58990 | INT-073, INT-074, INT-075, INT-078, INT-079, INT-080, INT-081 (Gate run 49791382967, all three platforms) |
| 2026-12-16 | 63c2226 | INT-004 (spike run 49611520404 on macOS and Windows, the OpenSSL path; Linux in Gate run 49629079689 on 19b96a9) |
| 2026-12-16 | c603afb | INT-082, INT-083, INT-084 (Gate run 49812163927, all three platforms; run 49800282813 on 3dade54 failed Enter on macOS, fixed in ed1b901, and three shortcut tests on Windows, fixed in c603afb) |
| 2026-12-16 | 7f75b3a | INT-085 (Gate run 49827019117, all three platforms) |
| 2026-12-16 | 290050e | INT-086, INT-087, INT-088, INT-089 (Gate run 49866390930, all three platforms; packaging spike run 49866445701 on Windows and macOS with the app icon, bundle name and version resource) |
| 2026-12-16 | d467968 | INT-090, INT-091, INT-092 (Gate run 49929229585, all three platforms) |
| 2026-12-17 | 5eb8b19 | INT-093, INT-094, INT-095, INT-096, INT-097, INT-098, INT-099, INT-100, INT-101, INT-102 (Gate run 50035025982, all three platforms) |
| 2026-12-17 | 71a65cd | INT-103, INT-104, INT-105, INT-106 (Gate run 50047614957, all three platforms) |
| 2026-12-17 | 1324b9a | INT-107 (Gate run 50058680073, all three platforms) |
| 2026-12-17 | 17f89aa | INT-108 (Gate run 50100664141, all three platforms) |
| 2026-12-17 | 5c369c5 | INT-109, INT-110, INT-111, INT-112, INT-113, INT-114, INT-115 (Gate run 50133811761, all three platforms) |
| 2026-12-19 | feeecf9 | INT-116, INT-117, INT-118, INT-119, INT-120, INT-121, INT-122 (Gate run 50448454996, all three platforms) |
| 2026-12-20 | 9f53b26 | INT-123 (Gate run 50644838548, all three platforms) |
| 2026-12-20 | 12a2ea8 | INT-124, INT-130 (Gate run 50672288922, all three platforms) |
| 2026-12-21 | 14919b1 | INT-131 (Gate run 50911468856, all three platforms) |
