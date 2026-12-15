# Intents closed on local checks

GitHub Actions stopped starting jobs on Dec 13, 2026 (the account's included minutes are
used up). Venkat chose to keep building: an intent closes on the full local gate
(`bash scripts/check.sh`, every gate but the dependency audit, which needs CI) and is
listed here as owing a CI run. Nothing is pushed that would start Actions until Venkat
says CI is back. Then one Gate run on Linux, plus a Windows and macOS run, covers the
list: fill in the run for each row it cleared. `scripts/build_status.py` shows every row
without a run as owing CI.

| Intent | Closed on | Local gate commit | Cleared by CI run |
|---|---|---|---|
| INT-017 | 2026-12-13 | b64d75a | |
| INT-019 | 2026-12-13 | 06b6aed | |
| INT-050 | 2026-12-13 | 0845f44 | |
| INT-010 | 2026-12-13 | 2f39c35 | |
| INT-051 | 2026-12-13 | d2febc7 | |
| INT-048 | 2026-12-13 | 5179071 | |
| INT-024 | 2026-12-13 | 1a2fa4c | |
| INT-026 | 2026-12-13 | d38025b | |
| INT-027 | 2026-12-13 | 046e2aa | |
| INT-028 | 2026-12-13 | 25a05dd | |
| INT-029 | 2026-12-13 | d970816 | |
| INT-033 | 2026-12-13 | f2d0bd6 | |
| INT-034 | 2026-12-13 | c6b80d8 | |
| INT-035 | 2026-12-13 | 652235f | |
| INT-041 | 2026-12-13 | ad6b9f3 | |
| INT-039 | 2026-12-13 | 7eb3763 | |
| INT-036 | 2026-12-14 | 7b3f68a | |
| INT-037 | 2026-12-14 | 88e3d0f | |
| INT-038 | 2026-12-14 | 0b26d92 | |
| INT-040 | 2026-12-14 | 3e15ccc | |
| INT-045 | 2026-12-14 | 2980fa8 | |
| INT-012 | 2026-12-14 | d1fd9e5 | |
| INT-030 | 2026-12-14 | f959d3c | |
| INT-003 | 2026-12-14 | 29c1123 | |
| INT-013 | 2026-12-14 | 44e123b | |
| INT-014 | 2026-12-14 | 1e33fde | |
| INT-018 | 2026-12-14 | 7321335 | |
| Review fix (INT-009, 010, 015, 017, 018, 051) | 2026-12-14 | 382c47d | |
| INT-018 addition: Import recipe | 2026-12-14 | 28088f3 | |
| INT-052 | 2026-12-14 | e21ec9b | |
| Encoding follow-up (cp1252, preference list) | 2026-12-14 | bfec353 | |
| INT-053 | 2026-12-14 | dbeb87f | |
| INT-020 | 2026-12-14 | bb9aa55 | Keyring backends differ by platform; tests use fakes |
| INT-021 | 2026-12-14 | c2b2b1b | `sf` lookup differs on Windows (`sf.cmd`); tests use a fake runner |
| INT-054 | 2026-12-14 | 7debda9 | Fusion and fonts look different on Windows and macOS; the width checks run on each |
| INT-032 | 2026-12-15 | fabf292 | File times and owner-only folders differ on Windows; tests use fakes for Salesforce |
| INT-022 | 2026-12-15 | c1ee1bd | Loopback listening and the default browser differ on Windows and macOS; tests use a fake browser and fakes for Salesforce |
| INT-025 | 2026-12-15 | bf23123 | The rail and the Query page draw differently under Fusion on Windows and macOS; tests use a scripted reader for Salesforce |
| INT-023 | 2026-12-15 | 6b3897a | The Connect and Rebind dialogs and the worker thread draw and run differently under Fusion on Windows and macOS; tests use fake sign-in openers for Salesforce |
| INT-031 | 2026-12-15 | 2537f20 | The Map and Validate pages and the validation worker thread draw and run differently under Fusion on Windows and macOS; tests use a fake schema and record finder for Salesforce |
| INT-055 | 2026-12-15 | 1298965 | The banding, list popups (see-through except on X11), check-box ticks and the Environment Manager menus draw differently under Fusion on Windows and macOS |
| INT-042 | 2026-12-15 | f8a36a1 | The Jobs page and its refresh timer draw and run differently under Fusion on Windows and macOS; jobs come from the job services with fake Salesforce clients |
| INT-043 | 2026-12-15 | ee557ec | The Advisor page's spin boxes, operation boxes and worker draw and run differently under Fusion on Windows and macOS; describes and limits are fakes |
| INT-056 | 2026-12-15 | 555eba0 | Inter, the grid header painting and the dock hiding draw and run differently under Fusion on Windows and macOS |
| INT-057 | 2026-12-15 | ddf9389 | The step tracker's painting, the file dialog and the quiet header buttons draw differently under Fusion on Windows and macOS; Quick offline import reads real CSV, XLSX and Parquet files on each OS |
| INT-058 | 2026-12-15 | 33b582f | The page's tabs, chips, "…" menu and tree icons draw differently under Fusion on Windows and macOS; sign-in runs through the fake Salesforce CLI only |
| INT-059 | 2026-12-15 | 7321ee3 | The step cards, status marks and tinted preview cells draw differently under Fusion on Windows and macOS |
| INT-060 | 2026-12-15 | 7f02895 | The editor's gutter, highlighting and completion popup, the chips and the safety card draw differently under Fusion on Windows and macOS; the monospace font differs per OS |
| INT-061 | 2026-12-15 | 7274fef | The method cards, step marks, warning cards and the dialogs fitted to each state draw differently under Fusion on Windows and macOS; the monospace font in the details differs per OS |
| INT-062 | 2026-12-15 | eb23f5d | The status chips, the Connect view's arrows and the drag with a real mouse or trackpad draw and behave differently under Fusion on Windows and macOS; scroll bars there overlay the lists, so the arrow ends may sit closer to the items |
| INT-063 | 2026-12-15 | cd1718d | The tiles' icons, the quality bar's rounded ends and the washed cells draw differently under Fusion on Windows and macOS; the navigator's painted rows and chips use the platform font metrics |
| INT-064 | 2026-12-15 | 133239b | The history rows, the state chips and the timeline rail are painted with the platform font metrics; the underlined tabs and the stage chips draw differently under Fusion on Windows and macOS |
| INT-065 | 2026-12-15 | a0bade6 | The decision summary icons, the card chips and the expandable cards draw with the platform font metrics; the flat toggle buttons and the scroll area look different under Fusion on Windows and macOS |
| INT-044 | 2026-12-15 | bc343a9 | The stepper chips, tiles, banners and the Approve card draw with the platform font metrics; the worker's import and check timing and the scroll areas behave differently under Fusion on Windows and macOS |
| INT-067 | 2026-12-15 | 56e04e8 | The whole point of this intent: the Gate on Windows x64 (wide Parquet, mypy, any test the crash hid) and macOS arm64 (Tab to drop-downs, mapping drags, the 1,440 fit). Run 49622937534 on eadb0f1: Linux and macOS green; Windows fixes in 56e04e8 await the next run |
