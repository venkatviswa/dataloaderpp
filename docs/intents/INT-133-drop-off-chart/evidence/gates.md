# INT-133 gates

Run on Dec 25, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became each commit.

## Part a (counts by stage and `dlpp trace`, commit 9986cc8)

| Gate | Result |
|---|---|
| Lockfile, ruff lint and format, mypy strict, import contracts (7) | ok |
| Tests with coverage | 6,293 passed, 2 skipped, 5 deselected in 621 s |
| Core branch coverage | at least 90% needed; ok |
| Model allowlist, deny-list scan (skipped, DLPP_DENY_LIST not set), secret scan | ok |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. No dependency was added. |

## Part b (the "Where rows went" tab)

| Gate | Result |
|---|---|
| Lockfile | ok |
| ruff lint and format | ok |
| mypy strict (248 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,304 passed, 2 skipped, 5 deselected in 634 s |
| Core branch coverage | 99% (at least 90% needed); `core/drop_off.py` 100% |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here (api.osv.dev, HTTP 403). It runs in CI. No dependency was added. |

New tests: `tests/unit/test_drop_off_view.py` (6) and `tests/gui/test_jobs_drop_off.py` (5); `tests/gui/test_jobs_redesign.py` now expects six tabs.

Screenshots (made-up data, `scripts/ui_screenshots.py --jobs`): `screenshots/INT-133-where-rows-went-standard-1280x800.png` and `-dark-`. The first screenshot showed "−0 →" between two stages that dropped nothing; the strip now shows a bare arrow there (test `test_a_stage_that_dropped_nothing_shows_no_minus`).

Still owed: a CI run on Windows and macOS, after a push Venkat approves.
