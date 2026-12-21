# INT-131 red run

Dec 21, 2026, at local commit b611ebe. The new tests were written against boards 31 and 32. With the source changes set aside (`git stash push -u -- src/`), each new test file was run against that commit's source.

Three files stopped at collection, because what they import did not exist yet:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly <file>

tests/unit/test_failure_review.py
E   ImportError: cannot import name 'FailureReviewService' from 'dataloaderpp.application.jobs'
tests/security/test_failure_review_no_values.py
E   ModuleNotFoundError: No module named 'dataloaderpp.core.failure_review'
tests/gui/test_advisor_failures.py
E   ModuleNotFoundError: No module named 'dataloaderpp.ui.failure_review_view'
```

The CLI cases failed on the missing command:

```
PYTHONPATH=. uv run --frozen pytest -q -p no:randomly tests/unit/test_cli_advise_failures.py

E   AssertionError: {"ok": false, "exit_code": 2, "error": "usage_error", "message": "No such option: --workspace"}   (3 cases)
E   assert <ExitCode.USAGE: 2> == 0                                                                                  (4 cases)
E   assert <ExitCode.USAGE: 2> == <ExitCode.REFUSED: 3>
6 failed in 1.65s
```

At first one CLI case passed in this run: the check that no value is printed held because the command printed only a usage error. It now also checks that both runs succeed, and fails red as above.

Two existing tests were updated, not written red: `tests/unit/test_workspace_store.py` drops the new `failure_summaries` table in its old-schema case, and `tests/gui/test_settings_page.py` lists the new `settingsAdvisorCard`.

With the source back (`git stash pop`), all four files pass: 33 + 6 + 1 + 10.
