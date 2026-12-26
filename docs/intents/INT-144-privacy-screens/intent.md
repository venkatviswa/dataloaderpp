# INT-144: Privacy studio screens

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** §8.1 to §8.7, PRV-01 to PRV-08, REL-03, STO-04, GUI-01
- **ADRs touched:** none
- **Size:** two to three days
- **Status:** in progress (local, Dec 26, 2026)
- **Mockups:** boards 41 (field review), 42 (policy) and 43 (privacy gate), canvas page p15

## Why

INT-136 to INT-143 built detection, policies, keys, masking, the gate and strict release
behind `dlpp privacy`. A consultant working in the window could not reach any of it, and
the rail still hid Mask. This intent puts the privacy studio in the window as drawn.

## Decisions (Venkat, Dec 26: "Build, hide SSN digits")

- **Mask is step 4 of 7**, between Prepare and Map. It is optional unless strict privacy
  is on for the workspace or its client. Without strict privacy, Prepare's Continue goes
  to Map and Home never names Mask as the next step; with it, Prepare leads to Mask and
  Mask counts as done only once the privacy gate approved a masked table.
- **Strict privacy is set per client or for one workspace.** It refuses production and
  Developer Edition orgs and turns Quick Load off for that client (INT-143 already
  enforces both; the gate screen shows the switches).
- **Masking rules live in one file per client**, `<data folder>/privacy-policies/
  <client id>.toml`, owner-only (0700 folder, 0600 file on POSIX), written whole through a
  partial file. Every workspace of the client uses it. Starter sets stay off until
  reviewed: a client starts from a starter, which is a draft that can't approve a table.
- **If masking can't finish, no table is made** (INT-140 already guarantees this; the
  screen says so in the run's failure line).
- **Evidence shows shapes, never digits**: every digit is 9 and every letter A or a.
  Board 41 was redrawn so no sample shows any real digit, SSNs included.

## Scope

- `application/privacy/client_policies.py`: `ClientPolicyService` over a `PolicyFiles`
  port: read, start from a starter (refuses to replace), save (a changed rule set gets
  the next `policy_version`; the same rules again change nothing), set one field's rule,
  change the policy's settings, and replace from a whole file (checked first).
- `infrastructure/privacy_policies/store.py`: `PolicyFolder`, the owner-only file store.
- `Step.MASK` in the step model (rail, strip, Home tracker, tips, page marks), with
  `Progress.strict` and strict-aware Continue (`ui/step_flow.py`).
- A masked table now shows in every table list as "Masked table" (it used to make the
  Data page's list fail, since the preview service didn't know the kind).
- The Mask page: field review (board 41), policy (board 42), gate and strict switches
  (board 43).

## Departures from the boards

- The page asks which Salesforce object the table is for, since the coverage check needs
  it and Map comes after Mask. It offers the objects the policy names.
- Board 41's "Why" note isn't kept: the policy file has no place for notes on a field
  rule yet. Backlog item.
- Fixture sets are chosen as files on the page for the session, as `dlpp privacy mask
  --fixtures` takes them; the app keeps no fixture library yet.
- The approval's optional note isn't kept: a gate approval holds the reviewer and the
  count of review findings accepted, nothing else.

## Constraints

- No record value on any screen, in any log line or in the policy file: field names,
  classifications, strategies, counts and redacted shapes only.
- No new library. Nothing is sent to Salesforce from these screens.

## Out of scope

- Encryption at rest (INT-147, waits on DEC-04).
- A fixture library, field-rule notes and per-field history.

## Acceptance

- [x] Client policy file: start, save with version bump, settings, replace, owner-only.
- [x] Mask is step 4 of 7; Continue and Home follow strict privacy.
- [x] Field review, policy and gate screens as drawn, with screenshots from synthetic data.
- [x] Full gate passes (osv audit runs in CI).
