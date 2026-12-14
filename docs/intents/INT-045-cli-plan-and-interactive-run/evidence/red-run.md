# INT-045 red run

The tests were written before the code. On Dec 14, 2026, before `dlpp plan` and `dlpp job` existed, the three new test files were run:

```text
E       AssertionError: {"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such command 'plan'."}
E       AssertionError: {"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such command 'job'."}
FAILED tests/security/test_cli_approval_needs_a_person.py::test_no_flag_approves[--yes]
FAILED tests/security/test_cli_approval_needs_a_person.py::test_piped_input_never_approves
31 failed, 2 passed in 4.83s
```

31 tests fail because neither command exists. The two that pass are the "no record value" checks, which pass trivially while every command is a usage error; they pass again after the build, with real output.
