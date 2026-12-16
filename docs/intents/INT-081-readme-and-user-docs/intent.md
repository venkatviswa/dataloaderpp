# INT-081: README and user docs clean-up

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §17, CLI-01, CLI-07, AC-39
- **ADRs touched:** none
- **Size:** about three hours part-time
- **Status:** draft shown to Venkat; not committed
- **Mockup:** none
- **Screen:** none (screenshots wait for INT-080)

## Why

Venkat, Dec 16 04:40Z: "Clean up of read me and other pages. Here's some feedback. Review and apply accordingly", with an outside review of the repository's front page. Each point of the review was checked against the code first; what held is below, with the code that settles it.

- The quickstart left out `--extra gui`: PySide6 is an optional extra in `pyproject.toml`, so `uv sync --frozen` alone installs no window.
- `dlpp` with no command still printed the 0.1.0 skeleton line from INT-001, and its help named privacy masking, which isn't built.
- The REST Collections boundary is "at or below 2,000" (`core/routing.py`), not "under 2,000".
- Cancel aborts running Bulk API 2.0 jobs only (`application/jobs/bulk_ingest.py`); Collections has none.
- Recovery: a job is marked submitted before its first request and is never sent twice; an unclear Collections outcome goes to Unknown and nothing is resent (`application/jobs/collections.py`). A Bulk job left running is not watched again from the app yet.
- Approval and payload binding: the final checks run inside the run lock right before the first request, and the exact requests are bound to the job then (`application/jobs/send.py`), not at approval.
- Tokens: browser sign-in keeps the refresh token in the OS keyring with no file fallback and the access token in memory; the `sf` CLI keeps its own sign-in and DataLoader++ holds the access token in memory.
- `dlpp job errors` and `dlpp job retry` refuse Bulk jobs (`cli/commands/jobs.py`).
- In the app, only Quick Load sends rows; Validate's Go to load button is still disabled with a 0.4.0 tooltip.
- The architecture link pointed at `#tech-stack`; the heading is "6. Tech stack".
- The export warning still named 0.2.0.
- The README cites a LICENSE file that the repository doesn't have.

## Scope

- `README.md` rewritten in the review's order, about 1,300 words of prose: badges, tagline, status, why, quickstart, five-minute example, what it does today, screenshots (pending), a 10-row comparison, safety, current limitations, roadmap, docs split into users and contributors, license.
- User docs: `docs/GETTING_STARTED.md`, `FEATURES.md`, `COMPARISON.md` (full matrix), `CLI_GUIDE.md`, `SECURITY_AND_PRIVACY.md`, `BENCHMARKS.md` (with how to rerun `scripts/measure_scale.py`), `ROADMAP.md`, `assets/screenshots/README.md`.
- `examples/`: made-up `accounts.csv` (42 rows), `tidy-accounts.recipe.json`, `load-scenario.json`.
- `cli/main.py`: `dlpp` alone prints the version, the tagline and the first commands; JSON gives the same. Help no longer names masking.
- `cli/commands/exports.py`: the unmasked-export warning names 0.5.0, not 0.2.0.
- `spikes/int002/smoke_bundle.py`: the packaged smoke check looks for the welcome.
- `LICENSE`: the standard Apache 2.0 text, which the README and `pyproject.toml` already name.

## Out of scope

- A walkthrough GIF. Screenshots followed on Dec 16 once INT-080 was in: four pictures from made-up data, rendered with `scripts/ui_screenshots.py`.
- A logo or video: Venkat's call.
- The default branch: `main` is untouched by the build; a note on `main` or a merge is Venkat's call.
- Wiring Validate's Go to load button.

## Constraints

- No new library. No new icon file. Made-up data only. No Salesforce call.
- No org, client or person names in committed files.
- Tests that must not change: `tests/security/`.

## Decisions made before starting

- Venkat asked for the clean-up on Dec 16 (04:40Z). The draft goes to him before it is committed.
- Dec 16 (10:35Z): Venkat said yes to committing the draft as it stands with the standard Apache 2.0 `LICENSE` added. No `NOTICE` file.
- Dec 16 (12:17Z): Venkat said yes to five more README refinements from an outside review, as checked against the code: the Import and Profile picture under the intro, `TABLE_ID` placeholders that a shell can't misread, a plainer local-first paragraph, recovery wording that says unknown rows are never retried, and a capability table (hard delete not planned for the first public release, delete in 0.6.0, masking in 0.5.0).

## Open questions

- `main`: a short note pointing to the build branch, or merge the branch into `main`?

## Files that change

- README.md
- LICENSE
- CHANGELOG.md
- BUILD_PLAN.md
- docs/TEST_PLAN.md
- docs/delivery/intent-ledger.md
- docs/GETTING_STARTED.md
- docs/FEATURES.md
- docs/COMPARISON.md
- docs/CLI_GUIDE.md
- docs/SECURITY_AND_PRIVACY.md
- docs/BENCHMARKS.md
- docs/ROADMAP.md
- docs/assets/screenshots/README.md
- docs/assets/screenshots/home.png
- docs/assets/screenshots/import-and-profile.png
- docs/assets/screenshots/prepare.png
- docs/assets/screenshots/map.png
- examples/accounts.csv
- examples/tidy-accounts.recipe.json
- examples/load-scenario.json
- src/dataloaderpp/cli/main.py
- src/dataloaderpp/cli/commands/exports.py
- spikes/int002/smoke_bundle.py
- tests/unit/test_cli_stub.py
- tests/unit/test_cli_main.py
- tests/unit/test_spike_smoke_bundle.py
- tests/unit/test_cli_offline.py
- tests/unit/test_examples_tutorial.py
