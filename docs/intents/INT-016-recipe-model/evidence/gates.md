# INT-016 gate run

Code in one commit: 96acde2. Cloud workspace, Linux x86_64, CPython 3.14.6, Polars 2.2.0, Dec 13, 2026: `bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,165 passed, 2 skipped. mypy strict, ruff, import contracts (7 kept) and core branch coverage (core/recipes.py 100%) green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. The recipe engine and service tests also pass with `PYTHONTZPATH=/nonexistent` (no zone data, as on Windows). The wheel built with `uv build` holds `dataloaderpp/schemas/recipe.schema.json`.

GitHub Actions, pushed with the CI change 78d5fb0 on top:

| Run | Commit | Result |
|---|---|---|
| Gate 49134306424 | 78d5fb0 | Green: full gate on ubuntu-latest, windows-latest and macos-latest, dependency audit included, and the headless CLI jobs on Ubuntu and Windows. Windows and macOS ran because the CI commit's message held the `[platforms]` marker. |
| Performance 49134306407 | 78d5fb0 | Green on ubuntu-latest (the workflow file changed) |

## Done when

- A recipe with one step of every INT-015 operation runs end to end through the service (`test_every_operation_runs_end_to_end`), and two runs give the same table and quarantine SHA-256 (`test_same_recipe_twice_gives_the_same_table_bytes`).
- `recipe.schema.json` is generated from the model and `test_published_schema_matches_the_model` fails when it is out of date.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] JSON only; YAML waits on Venkat's word about PyYAML as an app dependency. Invalidation of previews, approvals and plans (§7.2) waits for those objects; the stored recipe hash is what they will compare.
- [Security] A recipe's parameters, recipe ID, step IDs and name stay in `recipes/<id>.json`; state and logs hold artifact IDs, the hash and counts. The planted-value test covers state, logs and the blocked error. Recipe files are owner-only (0600) on macOS and Linux and written through a temporary file.
- [Bugs] Each step reads and writes a whole Parquet file; fine at the INT-015 1M-row timings, and a 200-step recipe on a large table would be slow. Streaming stays with the backlog row.
