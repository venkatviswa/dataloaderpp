# INT-141: Same person across objects

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** §8.4 steps 1 to 6, AC-05
- **ADRs touched:** none
- **Size:** one day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none

## Why

INT-140 masks value by value, so two members who share a name get the same made-up
name, and one member spelled two ways gets two. A sandbox needs one made-up person per
real person, the same in Contact, Case and every other object, and fields that must be
unique (user names, emails) must stay unique from run to run.

## Scope

- `core/privacy_policy.py`:
  - `FieldRule.scope`: `entity` (the default) follows the object's identity key, `value`
    follows the value itself.
  - A warning (`source_record_id`) when an ID or reference field is kept as is, because
    the source record IDs then reach the sandbox; references should go by external key.
- `core/masking.py`:
  - `canonical_key`: an identity key is compared after Unicode NFC and trimming spaces;
    case and leading zeros count.
  - Entity-scoped synthetic values are keyed by the member's canonical key, so the same
    member gets the same made-up name, email or phone in every object that carries the
    key, and two members with the same name get different values. Tokens always follow
    the value, so references that carry a tokenized key still join.
  - `allocate_unique` for rules marked `unique`: a fresh value is checked against values
    already given in the namespace; a clash tries the next candidate, up to 64 rounds,
    then the run stops (`mask_domain_exhausted`). Phones hold 1,600 values.
  - `AllocationStore` and `AllocationFiles` ports; `MemoryAllocations` for tests.
- `engines/masking.py`:
  - Strict mode (the default) stops when a row has a value to mask but no identity key
    (`mask_identity_missing`); draft mode masks such rows by value and counts them.
  - Non-unique tokens are checked for clashes (`mask_collision`).
  - A made-up value longer than the target field's length stops the run before anything
    is written (`mask_truncation`).
- `infrastructure/masking_state`: `SqliteAllocationFiles`, one owner-only file per client
  (`mask-state/<client>.sqlite`, folder 0700, file 0600), keyed by the key's namespace.
  It holds keyed digests and made-up values only, never a source value.
- `application/privacy/masking.py`: `MaskingService.run` opens the client's allocation
  file, takes field lengths from an object describe when given, uses strict mode for a
  strict sandbox, and logs how many values were newly allocated.
- 4 new refusal codes in the CLI exit code table.

## Constraints

- No source value in the allocation file, a log, an error or the summary.
- A new key namespace starts a clean allocation space.
- No new library.

## Out of scope

- Record type mapping and lookups by external key at release (INT-143).
- The privacy gate (INT-142), screens (INT-144), `dlpp privacy mask` (INT-145).
- Kept allocations make results depend on run history: that is how first-come unique
  allocation works, and it is the reason the state is kept.

## Open questions

- None.
