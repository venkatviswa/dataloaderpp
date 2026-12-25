# INT-133 red run

Dec 25, 2026, part a, before any code: `pytest tests/unit/test_drop_off.py` stopped at collection, because `dataloaderpp.core.drop_off` did not exist ("1 error during collection"). The service and CLI tests were written against the contracts next and failed on the missing `application.drop_off` package and `dlpp trace` command before each was added.
