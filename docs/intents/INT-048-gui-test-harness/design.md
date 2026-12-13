# INT-048 design

## Problem

From INT-012 on, every screen needs tests that drive real widgets without a real data folder or network, check each custom model, check names and Tab order, and compare a few screenshots (GUI-02, GUI-03, GUI-05, GUI-06). That tooling must exist before the first screen, run offscreen on Linux and natively on Windows and macOS, and never break the headless CLI job, which installs no PySide6 (CLI-17).

## Options considered

| Question | Options | Chosen |
|---|---|---|
| Loading pytest-qt | Plugin autoload; load from the root conftest when PySide6 is present | Root conftest, with autoload turned off: pytest-qt's autoload fails the whole run when no Qt binding is installed |
| Fake services | Hand-written stubs per service; real services over a throwaway folder | Real services over a throwaway folder, so screens meet the same rules as the CLI; a test can still pass its own stub to a presenter |
| Model checks | Our own tester; Qt's `QAbstractItemModelTester` through pytest-qt's `qtmodeltester` | `qtmodeltester` with Qt's C++ tester: pytest-qt fails a test on any model tester message by itself |
| Names | Our own rule per widget type; what Qt reports to screen readers | `QAccessible` Name: button text and form labels count, as they do for NVDA and VoiceOver |
| Screenshot tool (TBC in GUI-06) | pytest-regressions or Pillow; Qt's own `QImage` | `QWidget.grab` and `QImage` with a per-pixel comparison: no new library, and the diff image is written for review |
| Baselines | Written on first run; written only when asked, never in CI | Only when asked locally (`DLPP_UPDATE_BASELINES=1`, ignored when `CI` is set), so a new or changed baseline arrives in a pull request |

## Interfaces

- `tests.gui.harness.transport`: `FakeTransport.route(url, response)`, `.send(method, url) -> FakeResponse`, `.assert_nothing_refused()`; `FakeRequest`, `FakeResponse`, `NonGetRequestError`.
- `tests.gui.harness.services`: `FakeServices(data_dir, registry, workspaces, preferences, transport)`; `open_fake_services(data_dir, transport)` (context manager).
- `tests.gui.harness.accessibility`: `interactive_widgets(root)`, `accessible_name(widget)`, `unnamed_widgets(root) -> list[str]`, `tab_stops(window) -> list[QWidget]`, `unreachable_by_tab(window) -> list[str]`.
- `tests.gui.harness.screenshots`: `render(widget, width, height) -> QImage`, `compare(actual, baseline, *, channel_tolerance) -> ImageDiff`, `assert_matches_baseline(actual, name, out_dir, ...)`, `update_requested()`.
- Fixtures in `tests/gui/conftest.py`: `fake_transport`, `fake_services`; every test under `tests/gui` and `tests/e2e` fails on a Qt warning.

## Risks and how the tests cover them

- The harness passes everything: each check has a case that must fail (broken model, unnamed widget, unreachable widget, moved shape).
- The headless job breaks: checked by running the CLI suite with the `gui` extra removed (gates.md).
- Offscreen leaks into the app: `test_the_app_never_sets_the_offscreen_platform` and the gate.yml rule.
- Fixed waits creep in: `test_gui_tests_never_wait_on_time` scans `tests/gui` and `tests/e2e`.
