# INT-145: CLI privacy commands

- **Release:** 0.6.0 (privacy studio)
- **SPEC IDs:** CLI-03, CLI-08, CLI-15
- **ADRs touched:** none
- **Size:** half a day
- **Status:** done (local, Dec 26, 2026)
- **Mockup:** none (command line only)

## Why

The Mask step's services (INT-136 to INT-143) had no way in from the command line, and
strict privacy mode had setters but nothing to call them. CLI-15 asks for every step to
have a command.

## Scope

`dlpp privacy`, over the same services as the Mask step:

- `scan TABLE`: detection; with `--object` and `--env` the org's saved sensitivity labels
  are added (cache only, no request).
- `coverage TABLE --policy --object [--scan]`: every field against the policy; exit 1 when
  a field blocks. With `--env` the org's describe is used.
- `mask TABLE --policy --object --coverage [--fixtures ...]`: a masked table, or no table
  when the run stops.
- `gate MASKED --policy --object --coverage [--fixtures ...]`: the privacy gate; exit 11
  when blocked.
- `approve GATE_REPORT --policy --reviewer [--reviewed]`: the reviewer's approval;
  findings marked for review need `--reviewed`.
- `status MASKED --policy`: the gate state.
- `strict on|off --client [--workspace]`: strict privacy for a client or one workspace.
- `key create --policy --client`: the client's masking key in the OS keyring.

Output names fields, categories, strategies and counts. It never holds a value, a piece of
evidence or a key. Errors reuse the existing codes and exit codes.

## Constraints

- No new library. No network: describes and labels come from the schema cache.

## Out of scope

- Custom detection rules on the command line (no file format for them yet).
- Key rotate and delete commands (the service has them; no command until asked).
