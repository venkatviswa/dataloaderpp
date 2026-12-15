# INT-043 design

## Problem

SPEC §11.8 and mockup 09 need the Load Advisor in the window: describe a load (objects, counts, operations), optionally against a target, and read deterministic advice where every line cites what produced it (ADV-07), with what was not checked kept apart (ADV-08), exported in Markdown or JSON the same way as `dlpp advise` (ADV-11). Counts are typed or measured from a table (ADV-01). Advice never writes to Salesforce and never starts a load. GUI-04 forbids a sign-in on the window's thread.

## Options considered

| Option | For | Against |
|---|---|---|
| Target picked means connected advice (sign in, describes and /limits) | The richest advice | Every click in the tree could sign in; slow; needs the network |
| Target picked means the cached schema (no request), with a checkbox to sign in | Instant, offline, matches the mockup's "Offline: use the schema snapshot only" | /limits is not read; uncached objects aren't described |
| Label cached-describe advice as Connected | No new mode | Says a request was made when none was; misleads the person |
| A third mode, Schema snapshot | Honest about what was read | One more enum value in core and the exports |
| Make "Create draft plan" work now | Matches the mockup | Plans are made by the plan step, which isn't in the window; the advisor would gain a write path |

## Chosen approach

- `core.advisor.Mode.SNAPSHOT`: `advise(..., snapshot=True)` with describes says Schema snapshot; `/limits` stays not checked; an object missing from the cache gets a Not checked line ("not in the schema snapshot; connect to describe it"). Snapshot with limits is refused. `AdvisorService(..., snapshot=True)` skips cache misses only in that mode; connected advice still fails on a missing describe.
- `ui.advisor_view.AdvisorPresenter` (Qt-free) holds the rows (name, records, operation, typed or measured and from which table), the target from the tree, the snapshot choice (on by default), and the advice. `advice_job()` captures the scenario on the window's thread; the page runs it on `ui.workers.Worker`. Any edit clears the advice, so what is shown always matches what is described.
- `ui.advisor_page.AdvisorPage` follows mockup 09: Describe the load (rows table with record and operation boxes, counts line, Add object, remove, Use saved mappings, Count from table, Target, snapshot checkbox, Get advice, the read-only note) and Advice (heading with target and org ID when connected, mode badge, summary, lines with section, state and citation, Not checked box, Create draft plan off with its reason, Export Markdown and JSON, the determinism and export notes). The status bar says "Advisor rules v1 · no model used".
- `ui.app.advisor_connector`: snapshot reads `bootstrap.cached_schema`; connected opens `open_connected_reads`, which now also hands back its `/limits` client. An unbound environment says to connect first.
- Skins gain spin box styling (none existed before; the record counts are the first spin boxes).

## Interfaces

- `core.advisor.advise(..., snapshot: bool = False)`; `Mode.SNAPSHOT`.
- `application.advisor.AdvisorService(describes, limits, *, policy, logger, snapshot=False)`; the log line gains `snapshot`.
- `bootstrap.ConnectedReads.limits: LimitsSource`.
- `ui.advisor_view.AdvisorPresenter(tables, mappings, sources)`; `AdvisorSources(describes, limits, snapshot, org_id)`; `AdvisorPort = Callable[[str, bool], AdvisorSources | None]`.
- `ui.advisor_page.AdvisorPage(presenter)`, signal `message(str)`; `MainWindow(..., advisor=AdvisorPresenter | None)`.

## Risks and how the tests cover them

- Saying a request was made when none was: `test_a_target_defaults_to_the_schema_snapshot` (no limits read, mode Schema snapshot) and the core and service snapshot tests.
- A sign-in freezing the window: the page runs advice on a worker; `test_a_target_uses_the_snapshot_until_it_is_turned_off` waits for the result through the event loop.
- Stale advice after an edit: `test_any_change_clears_the_advice`, `test_an_edit_clears_the_advice`.
- A missing describe passing silently: `test_connected_still_fails_on_a_missing_describe`, `test_snapshot_names_objects_missing_from_the_cache`.
- Exports drifting from the CLI: `test_exports_match_the_cli_and_leave_no_values`.
