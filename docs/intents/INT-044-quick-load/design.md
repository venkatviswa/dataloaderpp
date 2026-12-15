# INT-044 design (part 1: the Quick Load service)

## Shape

`QuickLoadService` holds no state between steps. The page (part 2) keeps the step it is on and passes back what each step returned: the table, the saved mapping, the check, the plan view. Each method calls one or more of the workbench's services and returns their own objects, so the page can show the same reports the workbench shows.

| Step | Method | Calls | Refuses with |
|---|---|---|---|
| 1 target | `target` | privacy gate, `PlanService.check_target`, the object describe | `QuickLoadStrictPrivacyError`, `QuickLoadNeedsWorkbenchError` (delete), `EnvironmentReadOnlyError`, `PlanTargetMismatchError`, `RegistryArchivedError`, `UpsertKeyError` |
| 2 file | `import_file` | `ImportService.import_csv` / `import_xlsx` | `QuickLoadNeedsWorkbenchError` (other files) and the import service's own errors |
| 3 mapping | `suggest`, `save_mapping` | `MappingService.columns`, `suggest`, `save` | the mapping contract |
| 4 check | `check` | `MappingService.load` and `check`, `ValidationService.run`, `RoutingService.assess`, `AdvisorService.advise` | nothing: it reports |
| 5 run | `request`, `draft_plan`, `approve`, `start` | `PlanService.create`, `show`, `approve`; `JobService.start` | `QuickLoadNotReadyError`, the plan and job services' own errors |

The routing and advisor services are passed to `check` rather than held, because they read from the connected session (limits, describes) that the page has when it checks; offline they run as the workbench runs them, with "not checked" lines.

## Choices

- **No shortcut.** Quick Load never builds an `ExecutionPlan`, `Approval` or job record. `draft_plan` calls `PlanService.create`; `approve` calls `PlanService.approve` with method UI; `start` calls `JobService.start`, which calls `require_approved` against a plan request the caller rebuilds from the binding it has now. A rebind, a changed file or a changed mapping changes the hash and the start is refused (`PlanChangedError`).
- **Target checks before a file is read.** `PlanService.check_target` runs the plan service's own `_target` checks (same client, active client, family and environment, read-write), so a production or foreign target is refused at step 1 with the same errors the plan would raise later.
- **Privacy gate at every write step.** `PrivacyGate.strict(client_id, workspace_id)` is asked at the target and again in `draft_plan`, `approve` and `start`, so a workspace switched to strict mid-way can't be loaded through Quick Load. `NoStrictMode` answers "not strict" until the privacy studio (0.5.0) supplies the real answer.
- **Suggestion.** The mapping service already proposes at most one target per column; Quick Load keeps the highest-scoring proposal per field and per column, and lists every other column as excluded, so the saved mapping is complete and reviewable. The page shows it as needing review, like the Map page.
- **Upsert key at step 1.** The key must be a field the describe marks as an external ID. It goes into the mapping as `external_id_field`; a key on insert or update is refused rather than ignored.
- **The plan binds the route.** `request` puts the load settings (`load.*`) and the router's choice (`route.*`) in the plan settings, so the approval covers the API too. `start` reads `route.adapter` back from the stored plan: Collections → REST Collections, Bulk 2.0 → Bulk ingest.
- **Blocked rows block.** Any blocking reason (mapping blocked, rows that would fail, budget blocked, an advisor block) stops `draft_plan` with every reason listed. Excluding rows stays a workbench step.

## Part 2: the page

`QuickLoadPresenter` (Qt-free) holds the step, the target, the table, the mapping rows, the check, the request and the plan, and turns them into views: `StepView`, `Blocked`, `MapRow`, `Tile`, `SummaryLine`, `Safeguard`, `ApprovalView`. The page only draws views and calls the presenter, so the rules are tested without Qt.

- **One session per check.** `QuickPort(environment_id, connected)` returns a `QuickSession` (schema, routing, advisor, the bound org and the record finder). The window's port opens the connected reads for the check and the cached schema otherwise; the presenter never opens infrastructure.
- **Going back voids.** Back to the mapping or earlier drops the check, the request, the plan and the session; back to the target clears everything and takes the tree's environment. The typed code is cleared whenever there is no plan.
- **The tree doesn't retarget.** `set_environment` is ignored once a target is set (ENV-08); the page says so in a note under the title.
- **Refusals are states.** Production (`EnvironmentReadOnlyError`) and strict privacy (`QuickLoadStrictPrivacyError`) become a `Blocked` banner with a chip and words, and Next is off.
- **Run sits under the code.** The Approve card holds the code to type, the text box and the Run button in that order, with a note that the job runs on after the window closes. The page's bottom Next is hidden on that step, so there is one primary button.
- **No runner, no Run.** `approve_and_start` needs a `LoadRunner`; without one it refuses before approving, and the page shows why under the button.
- **Busy until handled.** The page counts a step as running until its result has reached the page, not only until the worker thread ends, so buttons stay off in between.

## Not built

Sending the batches (INT-066 provides the runner), templates (QL-07) and "Open in workbench" (QL-06).
