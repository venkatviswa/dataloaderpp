# INT-048 gate run

Code in one commit: 5179071. Cloud workspace, Linux x86_64, CPython 3.14.6, PySide6-Essentials 6.12.1, pytest-qt 4.5.0, Dec 13, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 1,546 passed, 2 skipped (48 new). mypy strict, ruff, import contracts and core branch coverage green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

Headless check (CLI-17): with the lockfile installed without the `gui` extra, `DLPP_HEADLESS=1 uv run --no-sync pytest -m "not live" tests/unit tests/security` passed (1,506 passed, 1 skipped) and collecting the whole suite works, so pytest-qt's absence-of-Qt failure no longer reaches that job.

GitHub Actions: not run. GitHub stopped starting jobs on Dec 13 (spending limit), and Venkat chose to keep building on local checks; INT-048 is listed in docs/delivery/ci-owed.md. Its first CI run also proves the Linux job's new system-library step and the native Windows and macOS GUI runs (TBC in GUI-02).

## Done when

- `tests/gui` passes on Linux offscreen with fake services and the fake transport: `tests/gui/test_harness_transport.py`, `tests/gui/test_harness_services.py`; the CLI suite runs with PySide6 absent (headless check above).
- The harness bites: a broken model fails its inner test run (`test_a_broken_model_fails_its_test`), unnamed widgets are listed (`test_an_unnamed_edit_and_an_icon_only_button_are_found`), unreachable widgets are listed (`test_a_button_without_keyboard_focus_is_unreachable`, `test_widgets_after_a_tab_trap_are_unreachable`), and a changed screenshot fails with images written (`test_a_moved_shape_fails_and_writes_the_images`).
- Static rules: `tests/unit/test_gui_test_rules.py` (no fixed waits, no `QT_QPA_PLATFORM` in the app, every `ui` model named in a model test, offscreen only in the Linux full-gate job).
- Linux CI: owed (docs/delivery/ci-owed.md).

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Spec] "Fake services" are the real application services over a throwaway data folder, not hand-written stubs, so a screen is tested against the same rules as the CLI (GUI-01). A screen test that needs a failure the real services can't produce can still pass its own stub to the presenter.
- [Spec] The Tab check is strict: a widget with no keyboard focus counts as unreachable, and so does everything after a table that keeps Tab inside its cells. Screens will need `setTabKeyNavigation(False)` on grids or another key path; INT-012 to INT-014 decide per screen.
- [Bugs] The screenshot baseline in the repository was written here; text-free flat fills render the same everywhere, but real screens need the fixed bundled font that GUI-06 asks for, which comes with the screenshot set in 0.4.0.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
