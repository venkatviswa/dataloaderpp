# INT-127 and INT-132 red run

Dec 22, 2026, at local commit b2758ff (the plan commit on build/0.5.0-bulk-recovery). The tests were written against boards 33 to 36, as redrawn for Venkat's pick "Mark as not sent". With the source changes set aside (`git stash push -u -- src/`), each new test file was run against that commit's source. Every file stopped at collection, because what it imports did not exist yet:

```
PYTHONPATH=. QT_QPA_PLATFORM=offscreen uv run --frozen pytest -q -p no:randomly <file>

tests/unit/test_bulk_not_sent.py
E   ImportError: cannot import name 'BulkRecovery' from 'dataloaderpp.application.jobs'
tests/unit/test_bulk_keep_watching.py
E   ImportError: cannot import name 'BulkRecovery' from 'dataloaderpp.application.jobs'
tests/unit/test_ui_jobs_recovery.py
E   ImportError: cannot import name 'KEEP_WATCHING_TIP' from 'dataloaderpp.ui.jobs_view'
tests/gui/test_jobs_recovery_page.py
E   ImportError: cannot import name 'KEEP_WATCHING_TIP' from 'dataloaderpp.ui.jobs_view'
tests/unit/test_cli_job_resume.py
E   ImportError: cannot import name 'RowsMayHaveGoneError' from 'dataloaderpp.core.journal'
```

With the source back (`git stash pop`), all five files pass: 17, 9, 12, 5 and 8 tests.

INT-132 shares these files; its intent links here.
