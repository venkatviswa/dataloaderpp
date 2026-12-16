# INT-017 gate run

Code in one commit: b64d75a. Cloud workspace, Linux x86_64, CPython 3.14.6, Polars 2.2.0, Dec 13, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,197 passed, 2 skipped. mypy strict, ruff, import contracts and core branch coverage (core/transforms.py 99%, the two missed lines are INT-015's; core/recipes.py 100%) green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The dedup engine, transform service and recipe service tests also pass with `PYTHONTZPATH=/nonexistent` (no zone data, as on Windows). A 1,000,000-row table with 700,000 keys ran `keep_survivor` in 1.9 s.

GitHub Actions:

| Run | Commit | Result |
|---|---|---|
| Gate 49136110015 | b64d75a | Not run: GitHub did not start the jobs ("recent account payments have failed or your spending limit needs to be increased"). The account's included Actions minutes are used up. |

## Done when

- Identical copies removed and counted; conflicting groups block, go to quarantine as a group, or keep the survivor with the differing rows in quarantine; every survivor rule has a test (`tests/unit/test_dedup_engine.py`).
- A recipe with a dedup step runs end to end and twice gives the same bytes (`test_every_operation_runs_end_to_end`, `test_same_recipe_twice_gives_the_same_table_bytes`, `test_deduplicated_rows_are_counted_and_recorded`).
- Linux CI: owed until GitHub Actions can run again; Venkat chose on Dec 13 to keep building on local checks, so INT-017 is listed in docs/delivery/ci-owed.md.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] Survivor by source precedence and manual choice (§7.1) are on the backlog; the review screen is INT-018.
- [Security] The conflict error holds counts and lineage row numbers; state and logs hold the count; keys, values and key column names stay in the workspace (planted-value test).
- [Bugs] Content is compared by dense rank of the row's values, so two rows count as identical only when every value is equal; a float NaN compares as Polars ranks it. `order_by` is limited to number and date columns so a text date cannot pick the wrong survivor.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
