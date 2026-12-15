# INT-044: Quick Load

- **Release:** 0.4.0 (loader)
- **SPEC IDs:** §3.4, QL-01 to QL-05, QL-08, REL-03, GUI-04
- **ADRs touched:** none
- **Size:** two parts. Part 1, the Quick Load service, Dec 15 overnight. Part 2, the page (mockup 10), after Venkat accepts the Dec 15 visual standard.
- **Status:** done on local checks (part 1 the service, part 2 the page, Dec 15). The window has no runner yet: sending the approved job waits for INT-066.
- **Mockup:** mockup 10 on the mockups canvas (approved Dec 14), drawn in the Dec 15 visual standard (part 2), with the outside review's Approve and run notes

## Why

Administrators who need one object inserted, updated or upserted shouldn't have to learn the whole workbench. Quick Load is a five-step front door: target, file, mapping, check, approve and run. It is a different door, not a different engine: each step calls the services the workbench uses, and every gate (verified binding, production read-only, frozen plan, typed approval bound to the plan hash, API budget) applies unchanged (QL-03).

## Scope (part 1)

- `core/quick_load.py` (no Qt, no I/O): the operations Quick Load offers (insert, update, upsert) and the file types (CSV, XLSX); `QuickTarget`, `BoundOrg` and `QuickContext` (client / family / environment breadcrumb, environment type, read-only, verified org ID, QL-01); `QuickCheck` and its blocking reasons; the errors `QuickLoadNeedsWorkbenchError`, `QuickLoadStrictPrivacyError`, `QuickLoadNotReadyError` and `UpsertKeyError`.
- `application/quick_load/service.py`: `QuickLoadService` over the registry, workspace, import, mapping, validation, plan and job services, with a privacy gate port.
  - Step 1 `target`: refuses delete with a pointer to the workbench, refuses a read-only environment (the plan service's own error), refuses an upsert with no external ID, refuses under strict privacy (QL-04), and returns the context.
  - Step 2 `import_file`: CSV or XLSX through the import service; other files go to the workbench.
  - Step 3 `suggest` and `save_mapping`: the mapping service's suggestions, best match per target, every other column excluded; saved as a mapping version like any other.
  - Step 4 `check`: the mapping report, a validation run, the API route and budget, and the Load Advisor's summary for the one object (QL-08), with the load settings' short summary (QL-05). Blocking reasons send the person back to the mapping.
  - Step 5 `draft_plan`, `approve` and `start`: a frozen plan from the checked artifact, mapping and the verified binding; approval by typed phrase through the plan service (method UI); the job started through the job service, which checks the approval against a plan request rebuilt from the current binding. The privacy gate is asked again at each of these.
- `application/plans/service.py`: `check_target`, the plan service's own target checks before there is a plan, so step 1 refuses with the same errors.
- `cli/exit_codes.py`: the new error codes.

## Scope (part 2: the page)

Started Dec 15 after Venkat accepted the Data Explorer ("Let's do the next ones") and said "Yes proceed" for Advisor then Quick Load.

- `application/quick_load/service.py`: `columns`, the imported table's columns in file order, so the mapping step lists every column.
- `ui/quick_load_view.py` (new, no Qt): `QuickLoadPresenter`, the five steps' state over `QuickLoadService`: the target (object, operation, upsert key), the file, the mapping rows (one field box per column, Not mapped to leave a column out, at least one column kept), the check (tiles for the mapping, rows ready and blocked, API, API budget and the Load Advisor; every blocking reason, the mapping's own findings included; the advisor's lines with their rule IDs), and the approval (load summary, execution safeguards, load settings, warnings, the code to type, the Run label naming the operation and environment). Going back to the mapping or earlier voids the check, the plan and the typed code. A target set in the window stays: picking another environment in the tree doesn't retarget the load (ENV-08). A production environment shows a read-only banner and a strict workspace a strict banner, each with its words, not only a color (GUI-04).
- `ui/quick_load_page.py` (new): the page. Title row with the zap mark, the breadcrumb (client / family / environment, type, verified org) and Start over; a five-step stepper with ticks for done steps; one panel per step; the check as tiles, What blocks this load and the Load Advisor lines; Approve and run as Load summary, Execution safeguards, Load settings, then the Approve card, where the typed code sits right above the Run button (outside review: "typed confirmation sits immediately above an explicit button"). Run stays off until the typed code matches, and says why when the window has no runner. The import and the check run on the page's worker.
- `ui/shell.py` and `ui/app.py`: the rail item opens the page; `quick_connector` gives the check its session (connected: schema, routing, advisor and record finder from the verified binding; offline: the cached schema); the presenter gets no runner until INT-066.
- `scripts/ui_screenshots.py`: `--quick_load` renders the page in four skins and three sizes, plus the mapping, check, ready (with a fake runner and the code typed), production and strict states.

## Out of scope

- Sending the batches. No code yet builds the requests from a plan and hands them to `CollectionsRun` or `BulkIngestRun`; `dlpp run` (INT-066, split out of INT-045 part 2) builds that once, and the window then passes it to the presenter as its runner. Until then Run says so and nothing is sent.
- Strict privacy mode itself arrives with the privacy studio (0.5.0). Until then the gate's default answers "not strict"; the refusal is built and tested with a strict gate.
- Saved Quick Load templates (QL-07, P1) and "Open in workbench" carrying a plan draft (QL-06, P1). The import, mapping and plan are ordinary workspace artifacts, so the workbench already sees them.
- Set Audit Fields: there is no such setting yet, so Quick Load writes none.

## Constraints

- No new library. No Salesforce call: describes, limits and the record finder come from the caller; tests use fakes.
- No shortcut: Quick Load never builds an `ExecutionPlan` or `Approval` itself and never writes the job journal itself.
- No record values in errors, logs or the context text.
- Tests that must not change: `tests/security/test_production_read_only.py`, `tests/security/test_write_requires_approval.py`, `tests/security/test_binding_verification.py`, `tests/unit/test_plan_service.py`, `tests/unit/test_job_service.py`.

## Decisions made before starting

- Quick Load stops at blocked rows; it doesn't offer to load the ready rows only. Excluding rows is a workbench step.
- An upsert's external ID is chosen at the target step and must be an external ID field on the object.
- The API is the router's recommendation (Collections up to 2,000 records, Bulk 2.0 above); the plan binds it.

## Open questions

- None.

## Files that change

- src/dataloaderpp/core/quick_load.py
- src/dataloaderpp/application/quick_load/*
- src/dataloaderpp/application/plans/service.py
- src/dataloaderpp/cli/exit_codes.py
- tests/unit/test_core_quick_load.py
- tests/unit/test_quick_load_service.py
- tests/security/test_quick_load_gates.py
- src/dataloaderpp/ui/quick_load_view.py
- src/dataloaderpp/ui/quick_load_page.py
- src/dataloaderpp/ui/shell.py
- src/dataloaderpp/ui/app.py
- scripts/ui_screenshots.py
- tests/unit/test_ui_quick_load_view.py
- tests/gui/test_quick_load_page.py
- docs/intents/INT-044-quick-load/**
- docs/delivery/*
- docs/ARCHITECTURE.md
- docs/TEST_PLAN.md
- docs/planning/build-order-v0.6.md
- BUILD_PLAN.md
- BUILD_STATUS.md
- CHANGELOG.md
- docs/intents/BACKLOG.md

## Done when

- [x] Step 1 refuses delete, a read-only environment, an upsert with no external ID and strict privacy, and returns the breadcrumb, type and verified org ID
- [x] Step 2 imports CSV and XLSX and refuses other files with a pointer to the workbench
- [x] Step 3 suggests a mapping from the mapping service and saves it as a version
- [x] Step 4 returns the mapping report, validation summary, route and budget, the advisor's summary and the load settings' summary, and names every blocking reason
- [x] Step 5 makes the plan through the plan service, approves only with the typed phrase, and starts the job only with an approval that covers a plan rebuilt from the current binding; production stays read-only
- [x] Strict privacy refuses at the target, plan, approval and start (QL-04, REL-03)
- [x] Full gate green apart from the offline dependency audit (`bash scripts/check.sh`)
- [x] Red run saved in `evidence/`
- [x] The page matches mockup 10 in the Dec 15 standard, with screenshots in four skins (part 2)
- [x] GUI-04 through real widgets: the production and strict banners in words, the typed code bound to the plan, a step back voiding the plan and the code, the tree not retargeting a set load (part 2)
- [x] Part 2 red run and full gate saved in `evidence/`

## Departures

- Part 2 was to hand the started job to the Collections or Bulk runner. No runner exists yet that turns a plan into requests, so that moves to INT-066 (`dlpp plan create` and `dlpp run`, split out of INT-045 on Dec 15), and the window gets it from there. Recorded in the thread on Dec 15.
