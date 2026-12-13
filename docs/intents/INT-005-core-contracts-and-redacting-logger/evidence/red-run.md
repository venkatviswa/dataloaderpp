# INT-005 red run

Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 13, 2026, before any code in `core`. Also saved in `.task-notes/INT-005-red.md`.

```
uv run --frozen pytest tests/unit/test_core_models.py tests/unit/test_core_errors.py tests/unit/test_core_redaction.py tests/security/test_redaction_canary.py -q
_______________ ERROR collecting tests/unit/test_core_models.py ________________
E   ModuleNotFoundError: No module named 'dataloaderpp.core.errors'
_______________ ERROR collecting tests/unit/test_core_errors.py ________________
E   ModuleNotFoundError: No module named 'dataloaderpp.core.errors'
______________ ERROR collecting tests/unit/test_core_redaction.py ______________
E   ModuleNotFoundError: No module named 'dataloaderpp.core.errors'
___________ ERROR collecting tests/security/test_redaction_canary.py ___________
E   ModuleNotFoundError: No module named 'dataloaderpp.core.errors'
4 errors in 0.12s
```

Each failure is the expected one: the module under test did not exist.

## Failures found while building

The canary failed for every planted value on its first green attempt. Two causes, both fixed in the code, not the test:

- Python's standard `StreamHandler.handleError` prints the raw message and arguments to stderr when a write fails, which repeated planted secrets and record values. `RedactingStreamHandler` now reports the error type only, and the canary gained a closed-stream case.
- The session-ID pattern required exactly a 15- or 18-character org ID before `!`; it now accepts 15 to 18, so a malformed session string is still caught.
