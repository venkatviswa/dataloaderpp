# INT-048: GUI test harness

- **Release:** 0.2.0 (offline studio)
- **SPEC IDs:** GUI-01, GUI-02, GUI-03, GUI-05, GUI-06 (tooling), GUI-08, STD-04
- **ADRs touched:** none
- **Size:** one day part-time, one commit for the code, one for the docs
- **Status:** done
- **Mockup:** none

## Why

Venkat, Dec 12 (round 2 of v0.6) asked how the desktop app would be tested, and on Dec 13 said "Add both" to pytest-qt. Every screen from INT-012 on needs one shared, network-free way to drive real widgets, check custom models, check names and Tab order, and compare a few screenshots, so the screen intents only add tests and never build tooling.

## Scope

- `pyproject.toml` and `uv.lock`: `pytest-qt` in the `dev` group (test-only). The plugin's own automatic loading is turned off (`-p no:pytest-qt`), because it fails the whole run when PySide6 is absent, as in the headless CLI job (CLI-17).
- `tests/conftest.py`: loads `pytestqt.plugin` and collects `tests/gui` and `tests/e2e` only when PySide6 is installed.
- `tests/gui/conftest.py`: every GUI test fails on any Qt warning (except the offscreen plugin's size-hint notice) and gets two fixtures:
  - `fake_transport`: records every request, answers GET from routes it was given (404 otherwise), and refuses any other method; a refused request fails the test at teardown even if the code under test swallowed the error.
  - `fake_services`: the real application services from the composition root (registry, workspace, preferences) over a throwaway data folder per test, with `fake_transport` as the only way out.
- `tests/gui/harness/transport.py`: `FakeTransport`, `FakeRequest`, `FakeResponse`, `NonGetRequestError`.
- `tests/gui/harness/services.py`: `FakeServices` and `open_fake_services(data_dir, transport)`.
- `tests/gui/harness/accessibility.py`: `unnamed_widgets(root)` lists every visible interactive widget whose accessible name (as Qt reports it to screen readers, so button text and form labels count) is empty, ignoring the parts inside a compound widget and scroll bars; `tab_stops(window)` presses Tab from the first focusable widget and records each stop until focus comes back round; `unreachable_by_tab(window)` lists the visible, enabled interactive widgets Tab never reaches, including those with no keyboard focus and those after a widget that traps Tab.
- `tests/gui/harness/screenshots.py`: `render(widget, width, height)`, `compare(actual, baseline, channel_tolerance, max_mismatch_ratio)` and `assert_matches_baseline(widget_image, name, out_dir)`. Baselines live in `tests/gui/baselines/`; a missing baseline fails with how to write one (`DLPP_UPDATE_BASELINES=1`, run locally, reviewed in a pull request); a mismatch writes the actual image and a diff image for the report. Screenshot tests run on Linux offscreen only (GUI-06's single reference platform) and skip elsewhere.
- `tests/gui/samples.py`: small custom models and forms used only to prove the harness (a two-level tree like the environment tree, a table, a deliberately broken model).
- `tests/gui/test_harness_*.py` and `tests/gui/test_models.py`: the harness's own tests (below).
- `tests/unit/test_gui_test_rules.py` (runs without PySide6): no sleeps or fixed waits in `tests/gui` and `tests/e2e`; no `QT_QPA_PLATFORM` anywhere in `src/` or the packaging spec; every model class in `src/dataloaderpp/ui` is named in a `qtmodeltester` test; in `gate.yml`, offscreen is set only in the Linux full-gate job's environment, which installs the `gui` extra.
- `.github/workflows/gate.yml`: the Linux full gate installs the `gui` extra and the system libraries Qt needs, and sets `QT_QPA_PLATFORM=offscreen` on that job only.

## Out of scope

- Real screens, models and their tests: INT-012 (shell), INT-013 (environment tree and its proxy), INT-014 (data grid), each of which adds its `qtmodeltester`, accessibility and Tab-order tests.
- The GUI-04 safety flows (`tests/e2e`): INT-042 to INT-044.
- Screenshot baselines of real screens, light and dark themes, and the fixed bundled font they need: GUI-06 is P1 for 0.4.0, with the screens.
- Focus visibility and "status never by color alone": checked per screen and in the release hand check, since no generic test can see them.
- Native Windows and macOS GUI runs: they need GitHub Actions, which is stopped; the Gate workflow already installs the `gui` extra there.

## Constraints

- No PySide6 import in `src/` outside `ui` (import-linter, CLI-17); the CLI suite still runs with PySide6 absent.
- `QT_QPA_PLATFORM=offscreen` is set only in the Linux CI job and the local test run's environment, never in the app or release builds (Profile D, GUI-02).
- Waits use `qtbot.waitSignal` or `qtbot.waitUntil`; no `time.sleep`, `qWait` or `qtbot.wait`.
- No new runtime library; the screenshot comparison uses Qt's own `QImage`.
- Tests that must not change: all existing tests. Assertions that may change, and why: none.

## Decisions made before starting

- Screenshot tool (TBC in SPEC GUI-06): Qt's own `QWidget.grab` and `QImage` with an in-house per-pixel comparison (a per-channel tolerance and a maximum share of differing pixels), so no new library is needed. Defaults: tolerance 8 of 255 per channel, at most 0.2% of pixels differing.
- "Fake services" means the real application services over a throwaway data folder with a fake transport, so screens are tested against the same rules as the CLI (GUI-01), with no real data folder and no network.
- Tab order counts as reaching an action when Tab, pressed from the first focusable widget, lands on it before focus comes back round (at most 200 presses).

## Open questions

- [x] Which screenshot tool? Qt's `QImage` with an in-house comparison (above).

## Files that change

- pyproject.toml
- uv.lock
- tests/conftest.py
- tests/gui/**
- tests/unit/test_gui_test_rules.py
- .github/workflows/gate.yml

## Departures

- `tests/conftest.py` also loads pytest's own `pytester` plugin when PySide6 is installed: the broken-model test runs a small inner pytest session, because pytest-qt fails any test on a model tester message by itself and that failure cannot be caught inside the same test.
- The Linux full-gate job also installs a few system libraries (EGL, OpenGL, xkbcommon, fontconfig, D-Bus), which PySide6's offscreen plugin needs and a fresh runner may lack; this workspace needed them too.
- Tests changed after the first red run (before the one saved): the proxy filter test expected three matches for a case-sensitive "C" (two match), and the broken-model test now uses the inner run above. After the code, the services test read a client's `client_id`, whose field is `id`.

## Tests first

| Test file | Case | Expected failure before the change |
|---|---|---|
| `tests/gui/test_harness_transport.py` | GET answered from routes or 404; POST, PUT, PATCH and DELETE refused and recorded; lower-case methods; teardown check fails on a swallowed refusal | harness functions raise `NotImplementedError` |
| `tests/gui/test_harness_services.py` | services use a throwaway data folder, not the session one; preferences load defaults; registry starts empty and creates a client; the transport is the fixture's | `NotImplementedError` |
| `tests/gui/test_models.py` | tree and its filter proxy, and the table, pass `qtmodeltester` through inserts, removals, resets, sorting and filtering; a broken model is caught | sample models missing |
| `tests/gui/test_harness_accessibility.py` | named widgets pass; unnamed edit and icon-only button found; form labels and button text count; parts inside a combo box and scroll bars ignored; Tab reaches every widget of a form in order; a no-focus button and widgets after a Tab trap reported | `NotImplementedError` |
| `tests/gui/test_harness_screenshots.py` | same image matches; small jitter within tolerance matches; a moved shape fails and writes a diff; size change fails; missing baseline fails with how to write one; update mode writes it; the committed swatch baseline matches | `NotImplementedError` |
| `tests/unit/test_gui_test_rules.py` | no sleeps in GUI tests; no `QT_QPA_PLATFORM` in `src/`; every `ui` model has a model test; gate.yml sets offscreen only in the Linux full gate, which installs the `gui` extra | gate.yml check fails |

## Done when

- [x] `uv run pytest tests/gui` passes on Linux offscreen with fake services and the fake transport, and the CLI suite still runs with PySide6 absent
- [x] The broken sample model, an unnamed widget, an unreachable widget and a changed screenshot each make a harness test fail as intended
- [x] Full gate green on local checks (the network-blocked audit excepted); CI run owed while Actions is stopped
- [x] Red run saved in `evidence/` and quoted in the report
- [x] ARCHITECTURE, TEST_PLAN, intent ledger and CHANGELOG Unreleased updated
