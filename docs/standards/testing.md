# Testing

Test-first development with `pytest`. Read this before writing or changing a test.

## Red → Green → Refactor → Verify

**RED — write the smallest meaningful failing test first**

1. Derive the expected behavior from the requirement or reproducible bug.
2. Add one focused test with a descriptive name and a real assertion.
3. Run it and confirm it fails for the **intended missing behavior**, not because imports, fixtures, credentials, or syntax are broken.
4. Capture the original failure in the final report for nontrivial bug fixes.

**GREEN — implement only enough behavior to pass**

5. Implement the minimum clean solution, not a broad unrelated rewrite.
6. Re-run the focused test, then related tests.
7. Do not change the test to match incorrect implementation behavior.

**REFACTOR — improve design while keeping tests green**

8. Remove duplication, clarify naming, add types, and refine boundaries.
9. Re-run tests after each meaningful refactor.

**VERIFY — release-quality evidence**

10. Add edge/error/negative tests; run the fast suite, static checks, and build where appropriate.
11. Add regression coverage for past bugs; verify unrelated tests remain intact.
12. Record any deliberate exceptions to test-first development.

## TDD worked example: exact money arithmetic

**Requirement:** Calculate a nonnegative subtotal plus a tax rate from 0 through 1 inclusive, rounded to cents using `ROUND_HALF_UP`. Use `Decimal`, not float, for monetary values.

**Write tests FIRST** in `tests/unit/test_pricing.py`:

```python
from decimal import Decimal

import pytest

from my_project.domain.pricing import calculate_total

@pytest.mark.parametrize(
    ("subtotal", "tax_rate", "expected"),
    [
        ("100.00", "0.08", "108.00"),
        ("19.99", "0.075", "21.49"),
        ("0", "0", "0.00"),
        ("1.005", "0", "1.01"),
    ],
)
def test_calculate_total_rounds_half_up(
    subtotal: str, tax_rate: str, expected: str
) -> None:
    result = calculate_total(Decimal(subtotal), Decimal(tax_rate))
    assert result == Decimal(expected)

@pytest.mark.parametrize(
    ("subtotal", "tax_rate"),
    [
        ("-0.01", "0.1"),
        ("10", "-0.01"),
        ("10", "1.01"),
    ],
)
def test_calculate_total_rejects_invalid_inputs(
    subtotal: str, tax_rate: str
) -> None:
    with pytest.raises(ValueError, match="subtotal|tax_rate"):
        calculate_total(Decimal(subtotal), Decimal(tax_rate))
```

Run the RED test:

```bash
uv run --locked pytest tests/unit/test_pricing.py -q
```

The initial import may fail if the module does not exist yet; for strict RED feedback, create an empty module with the declared function raising `NotImplementedError` before the test run. Verify it fails on the assertion/NotImplementedError rather than on an unrelated import/configuration issue.

**Then implement** `src/my_project/domain/pricing.py`:

```python
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ONE = Decimal("1")
ZERO = Decimal("0")

def calculate_total(subtotal: Decimal, tax_rate: Decimal) -> Decimal:
    """Return subtotal including tax, rounded half up to two decimal places."""
    if not subtotal.is_finite() or subtotal < ZERO:
        raise ValueError("subtotal must be finite and nonnegative")
    if not tax_rate.is_finite() or not ZERO <= tax_rate <= ONE:
        raise ValueError("tax_rate must be finite and between 0 and 1")
    return (subtotal * (ONE + tax_rate)).quantize(CENT, rounding=ROUND_HALF_UP)
```

Then run GREEN + verification:

```bash
uv run --locked pytest tests/unit/test_pricing.py -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
```

This is illustrative domain logic, not a universal tax rule; real tax calculations may round per line or per invoice and must be tested against the actual business contract.

## Test pyramid and what each layer owns

| Layer | Purpose | Isolation policy | Typical execution |
|---|---|---|---|
| Unit | Rules, transforms, edge cases, errors | No network, no real DB, no clock dependence | Every local edit / PR |
| Component | Multiple internal modules together | Temporary DB/files or fakes | Every PR |
| Contract | API schema, payloads, serialization, provider assumptions | Recorded fixtures or sandbox contract | PR / scheduled |
| Integration | Real DB / sandbox API / worker / deployment wiring | Explicit test-only endpoints and credentials | Gated CI / pre-release |
| End-to-end | User journey and realistic recovery | Controlled environment, cleanup, audit | Release gate |

Do not use an expensive integration test to prove a pure calculation. Do not pretend a mocked request proves that a real provider's credentials, schema, or permissions are correct.

## Required test scenarios

For every affected feature, include applicable cases:

- Happy path with explicit expected output.
- Empty, missing, `None`, malformed, and boundary inputs.
- Wrong types or schema-invalid payloads at public boundaries.
- Duplicate, repeated, and out-of-order events; idempotency.
- Errors and their exact classes/messages; exception chaining when appropriate.
- Network timeout, rate limit, transient 5xx, permanent 4xx, and malformed API responses.
- Partially completed batches, restart, crash, retry, reconciliation, and rollback.
- Encoding/Unicode, newline variants, date/timezone boundaries, decimal precision.
- Concurrency, ordering, resource cleanup, and cancellation when relevant.
- Security/authorization denials and audit trails for mutations.

## Fixtures, mocks, temporary data, and deterministic tests

- Prefer `tmp_path` for filesystem tests; never use shared real output paths.
- Prefer `monkeypatch` for controlled environment variables, clocks, or dependency attributes; patches automatically revert.
- Use small named fixtures rather than a giant magical `conftest.py`.
- Inject HTTP clients, gateways, repositories, clock functions, and retry/sleep dependencies. Do not monkeypatch deep inside unrelated internals when an interface can be injected.
- Use `unittest.mock` sparingly; assert outcomes and collaborator contracts rather than every internal call.
- No arbitrary `time.sleep()` to make races pass. Use events, barriers, deterministic schedulers, and bounded waits.
- No real secrets, production URLs, or external writes in unit tests.
- Do not overuse snapshots for unstable output. Prefer explicit stable assertions.

```python
from pathlib import Path

def test_export_writes_utf8_file(tmp_path: Path) -> None:
    output = tmp_path / "exports" / "customers.csv"
    output.parent.mkdir()
    output.write_text("id,name\n1,Zoë\n", encoding="utf-8")
    assert output.read_text(encoding="utf-8") == "id,name\n1,Zoë\n"
```

The above demonstrates `tmp_path`; in production tests, call the real export function instead of writing the fixture file manually.

## Regression test rule for bug fixes

**First reproduce the original bug with a failing test.** Include the precise triggering input and assert on the user-observable invariant. After the fix, keep the test permanently with a descriptive regression name. Do not delete the test once the bug is fixed. If the bug is environment-specific, isolate the environmental precondition or supply a controlled integration fixture and label any blocked verification.

## Isolation and live integration gates

Integration tests that require external services must be marked (for example, `@pytest.mark.integration`) and must **skip or fail with a clear explanation** when an approved test environment is not configured. They must never silently fall back to production. For mutation-capable API tests, enforce:

- An explicit test-organization/tenant allowlist distinct from production.
- Permission verification and a positive opt-in for writes.
- Unique test identifiers and reliable cleanup, or durable read-only reconciliation.
- Limited data volumes and rate limits.
- Audit evidence and idempotency tokens for repeat calls.
- Separate credentials/secret stores, not hardcoded fixture secrets.

If a test fails due to an org allowlist, inaccessible sandbox, missing credential, or proxy policy, **do not loosen the safety check** to make it green. Classify it accurately as an environment/authorization blocker and run what can be verified locally.

## Coverage and test-review standards

- Measure branch coverage on meaningful application code; inspect uncovered decision branches, not just the percentage.
- Prefer realistic tests that would fail if the intended logic were removed (mutation-testing mindset).
- Avoid `assert True`, assertions that only check non-`None` when exact behavior is known, and large mocked call-count scripts.
- Keep tests independent of order and shared state; `pytest` should be repeatable.
- A flaky test is a defect. Investigate its time source, resource ownership, races, network, or hidden shared state; do not add random retries by default.
- Consider `hypothesis` property-based testing for parser, geometry, numeric, schema, and transformation invariants, but add it deliberately with `uv add --dev hypothesis`.

## Rules the test suite enforces on itself

- **No network in unit tests.** Use `pytest-socket` so an accidental live call fails; see [toolchain](toolchain.md#no-network-in-unit-tests).
- **`xfail_strict = true`.** An expected failure that starts passing fails the run, so stale `xfail` marks get removed.
- **Warnings are errors.** `filterwarnings = ["error"]` with narrow, commented exceptions. A `ResourceWarning` is a leak, not noise.
- **Every skip has a reason.** `pytest.mark.skip(reason=...)` or `skipif` with the environment it needs. A skipped test is reported as skipped, never as passed.
- **Markers are declared.** `--strict-markers` rejects a typo that would otherwise deselect a test silently.
- **Contract tests run against the real thing and the fake.** When tests use an in-memory stand-in for a dependency, run the same cases against the real dependency too, so the fake cannot drift.
- **Guarantees get their own folder.** Security, isolation and "must never happen" rules live in a named suite (for example `tests/security`) that CI runs as its own step, so a filter cannot quietly skip them.
- **Test the installed artifact.** For a packaged tool, at least one test builds the wheel, installs it into a clean environment and runs the entry point.
