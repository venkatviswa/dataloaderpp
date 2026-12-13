# INT-005 design

## Problem

Logs must never hold secrets, record values, payloads, literals or exception bodies (§13 Logging, CLI-08), yet every layer logs, and a redactor cannot recognise an arbitrary record value by looking at it.

## Options considered

| Option | For | Against |
|---|---|---|
| Scrub free text by pattern only | No change to how code logs | Cannot spot a name, address or account number; one missed pattern leaks |
| Allowlist of field names whose strings pass | Readable logs | A record value logged under an allowed name leaks |
| Deny by type: only numbers, booleans, enums, own IDs and `Safe` strings pass; everything is scrubbed | A record value can only leak if an author types it into the message or marks it `Safe`; lint blocks the first | Log calls must mark the few strings they want shown |

## Chosen approach

Deny by type. `RedactingFormatter` rebuilds the message from a scrubbed template and redacted arguments, redacts structured fields by the same rule (and always for secret-named keys), and replaces an exception's text with its type, frames and, for a `DataLoaderError`, its code and author-written message. Ruff's `G` rules stop f-strings, `%`, `+` and `.format` inside log calls. `RedactingStreamHandler` reports a failed write by error type only, because the standard handler prints the raw record to stderr; the canary found that path.

## Interfaces

- `core.models`: `new_id(prefix) -> str`; `Classification`, `Operation`, `JobState`, `ApprovalMethod`; `Dataset`, `Artifact`, `ExecutionPlan` (`plan_hash`, `setting(name)`), `Job` (`transition(to, *, now) -> Job`), `Approval` (`covers(plan) -> bool`); `ALLOWED_TRANSITIONS`, `TERMINAL_STATES`; `require_approval(plan, approval) -> None`.
- `core.errors`: `DataLoaderError(message)` with `code`; `ContractError(model, problems)`, `FieldProblem(loc, type)`, `InvalidTransitionError(current, requested)`, `ApprovalMismatchError(message)`; `parse_contract(model, data) -> model`.
- `core.redaction`: `REDACTED`, `Safe`, `Redactor.register(secret)`, `Redactor.scrub(text) -> str`, `RedactingFormatter(redactor)`, `RedactingStreamHandler`, `log_event(logger, level, event, **fields)`, `configure_logging(stream, redactor, *, level, logger) -> Handler`.

## Risks and how the tests cover them

- A secret in a message, argument, field, exception, Pydantic error or `Safe` string, and a record value in an argument, field, exception or Pydantic error: `tests/security/test_redaction_canary.py`, once per planted value.
- A failed log write repeating the record: the canary's closed-stream case.
- A plan changed after approval: `test_approval_does_not_cover_a_changed_plan` and the plan-hash tests.
- A job skipping a state: every pair outside the §11.2 table is refused.
