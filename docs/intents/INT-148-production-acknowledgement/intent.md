# INT-148: Production loads approved with an acknowledgement

- **Release:** 0.6.0 (privacy studio), on the current branch; 0.4.0 stays as tagged
- **SPEC IDs:** REL-02, ENV-06, ENV-07, CON-04, QL-03, STO-04, LDS-06, AC-31, §11 V1 line
  ("no production write by default")
- **ADRs touched:** none (the production read-only default was a spec rule, not an ADR)
- **Size:** one day
- **Status:** built locally Dec 26, 2026 (Venkat's "Yes, build all three"); not pushed
- **Mockup:** board 45 on the mockup canvas, page "Production and download (Dec 26)"

## Why

Venkat, Dec 26, 2026: "Is loading to production blocked. I don't want to block it. Just an
acknowledgement saying I understand this is a production load." Production should load like
any other verified org, with one deliberate acknowledgement before approval.

## Scope

- **Approval (all three routes).** Before the approval code, a production target needs a
  ticked "I understand this is a production load" box: Quick Load step 5, the Plan this load
  panel, and `dlpp plan approve` (a typed `yes` at the prompt; no option answers it). The
  code box stays off until the box is ticked. The box replaces typing the environment's name:
  `confirmation_phrase` for production becomes the short code, as for every other target.
- **Approval record.** `Approval` gains `production_acknowledged: bool`; the job journal and
  `dlpp plan show` show it. Unticking the box, or any change that changes the plan hash,
  cancels the approval as today.
- **Default access for new production environments.** `RegistryService.create_environment`
  defaults production to `READ_WRITE` like every other type.
- **Production saved before this release.** Kept `READ_ONLY`: access policy changes keep no
  history, so the app can't tell the old default from a choice someone made. Environments
  shows a line on each: "Production can now be loaded. This one is still read-only.", with
  Allow writes and Keep read-only. Keep read-only hides the line for that environment.
- **Read-only by choice.** Any environment set to read-only keeps refusing every load, with
  wording that no longer says production is read-only: "This environment is read-only, so
  nothing can be written to it. Change Writes to Allowed in Environments to load it."
- **Texts.** Remove "production is read-only" wording: Quick Load's PRODUCTION_TITLE and
  PRODUCTION_TEXT and the line on the Quick Load page, Environments `_note` and
  `_writes_text`, README, SPEC, FEATURES, SECURITY_AND_PRIVACY (docs and in-app help copy),
  THREAT_MODEL, TEST_PLAN; a CHANGELOG entry says what changed.
- **Spec lines.** REL-02 ("production read-only default" becomes "production acknowledgement
  before approval"), ENV-06 (indicator says production and read-only separately), ENV-07
  (drop "Default production to read-only"), CON-04 unchanged in substance (verification still
  decides what is production), QL-03 (no shortcut skips approval or the production
  acknowledgement), STO-04 (a preference can't loosen the acknowledgement), LDS-06 (audit
  fields on production still need their own separate enable), AC-31 ("production stays
  read-only" becomes "a production load needs the acknowledgement"), §11 V1 line.

## Out of scope

- Unattended runs and MCP tools stay as they are (MCP still can't approve or run a load).
- Strict privacy workspaces: still refused for production, unchanged. StrictReleaseService
  doesn't change.
- Soft delete and other write operations keep their own enable rules.

## Constraints

- No load reaches production without a verified binding that says it is production
  (CON-04): the acknowledgement depends on the org type the app verified, never on a label.
- Tests that change (security suite; Venkat's ask is the reason):
  - `tests/security/test_production_read_only.py::test_production_is_read_only_by_default`
    becomes "production needs the acknowledgement"; new production defaults to read-write.
  - `tests/security/test_production_read_only.py::test_production_set_to_read_write_needs_the_alias`
    becomes "production approval needs the box and the code; the alias is no longer typed".
  - `tests/security/test_quick_load_gates.py::test_production_is_refused_at_the_first_step`
    becomes "production asks for the acknowledgement at approval".
  - The commit that changes them gives the reason for each one in its message.
  - New security tests: approval without the acknowledgement is refused on all three routes;
    a read-only environment (production or not) refuses; strict to production still refused.

## Decisions made before starting

- Venkat, Dec 26: production loads are allowed with an acknowledgement, not blocked.
- Venkat, Dec 26, 3:13 PM: "Keep strict blocked": strict privacy workspaces never load to
  production.
- The short code stays for every load (coordinator's brief from his ask).

## Open questions

- [x] Board 45 as drawn, including keeping existing production environments read-only with
      an Allow writes button? Yes (Venkat, Dec 26, 3:30 PM).

## As built

- `Environment.access_chosen` (registry schema 9) tells the old default from a choice:
  rows saved before are 0, so a read-only production among them shows the line with Allow
  writes and Keep read-only; Edit, Allow writes and Keep read-only set it.
- `Approval.production_acknowledged` (workspace state schema 16). `PlanService` asks for it
  when the target is declared production or its latest binding verified a production org,
  so relabelling a verified production as a sandbox can't skip it; the gate only counts a
  covering approval that has it.
- `dlpp plan approve` asks "This is a production load. Type yes if you understand:" before
  the code; anything but `yes` exits 14 (`production_not_acknowledged`) and records nothing.
- The job journal doesn't show the acknowledgement yet; `dlpp plan show` and the approval
  record do.
