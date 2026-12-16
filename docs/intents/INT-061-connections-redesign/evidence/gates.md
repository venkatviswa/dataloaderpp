# INT-061 gate run

Code in one commit: 7274fef. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 5,012 passed, 2 skipped, 5 deselected (20 more than the INT-060 run). mypy strict, ruff, import contracts (7 kept), core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-061 is listed in docs/delivery/ci-owed.md.

No new Python library, font or icon file. No Salesforce call; the screenshots sign in through the test suite's fake `sf` CLI opener.

Owed by Venkat: his look at the Connect and Rebind dialogs, from `screenshots/` and a run on his Mac.

## Done when

- The layout: `tests/gui/test_connect_redesign.py` (the header mark; method cards with only the picked card's fields, picked by a click anywhere on them; the certificate card greyed with a V1 chip; verifying hides the choices and marks the steps; the org question after the sign-in step; a failure shows the stopped step, the warning card, details that open and close, Back and Try again; the consumer key never in the details; icons in the window's skin; the Rebind dialog's warning, plans and form cards).
- The rules without Qt: `tests/unit/test_ui_connect_steps.py` (the steps per method, the track moving forward only, the technical details for both methods, the step marks at the skin's contrast in all four skins).
- Older tests unchanged: `test_connect_dialog.py`, `test_ui_connect_view.py`.
- Screenshots: `screenshots/` (20 PNGs). Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Found while closing and fixed:

- [Correctness] High contrast's warning color is black, so a stopped step's mark vanished on its black panel; the marks now use `readable_color`, the same rule as the SOQL token colors.
- [Quality] The dialogs kept the height of their tallest state; they now fit each state's height at their width.
- [Quality] A greyed card's labels kept the text color; the certificate card's radio and hint now carry the disabled color.

Known gaps: the verify step completes as one, because the services report the checks together; the org confirmation's form rows sit close under the org ID box, as before.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
