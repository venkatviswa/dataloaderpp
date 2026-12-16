# INT-092 red run

The unit tests ran before the change (Dec 16) and could not be collected: there was no email rules module.

```text
ERROR tests/unit/test_email_checks.py
E   ModuleNotFoundError: No module named 'dataloaderpp.engines.emails'
```

The two GUI tests in `tests/gui/test_email_checks.py` were written after the presenter part, to check that the page draws the bad-address and lowercase choices as radio buttons and shows a saved "clear the address" again; they passed on the first run.
