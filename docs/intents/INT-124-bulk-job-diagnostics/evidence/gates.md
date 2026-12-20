# INT-124 gates (part a: everything but the Jobs card)

Run on Dec 20, 2026, Linux, `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, on the working tree that became the part a commit.

| Gate | Result |
|---|---|
| Lockfile | ok |
| ruff lint and format | ok |
| mypy (235 files) | ok, no issues |
| Import contracts (7) | ok, all kept |
| Tests with coverage | 6,026 passed, 2 skipped, 5 deselected in 586 s |
| Core branch coverage | 99% (at least 90% needed) |
| Model allowlist | ok, 0 models |
| Deny-list scan | skipped (DLPP_DENY_LIST not set) |
| Secret scan | 0 findings |
| Dependency audit | could not run here: api.osv.dev is not reachable from this workspace (HTTP 403). It runs in CI. |

Two earlier full runs found one failure each, both fixed before this run:

- `tests/unit/test_workspace_store.py::test_migration_5_adds_deduplicated_counts_with_zero_for_old_rows`: its v4 rebuild did not drop the new `job_diagnoses` table. The rebuild now drops it first.
- `tests/gui/test_help_menu.py::test_the_bundled_guide_matches_the_docs`: the bundled CLI guide was out of date after the `job show` paragraph. Refreshed with `scripts/copy_help_docs.py`.
