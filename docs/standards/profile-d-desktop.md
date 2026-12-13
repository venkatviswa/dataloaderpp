# Profile D: PySide6 desktop applications

Read this when the project has a Qt desktop interface.

**Profile D — desktop applications (PySide6 / Qt 6).** Use the baseline plus PySide6; `pytest-qt` is **required** for GUI behavioral tests. Add `pydantic-settings` for environment/app config and QSettings for nonsecret user preferences; keep GUI event-loop operations on the main Qt thread, use QThread/QThreadPool and signals for long-running operations, and give workers explicit cancel/cleanup/error behavior. Share typed domain/services/adapters with Profile A's CLI rather than calling CLI handlers from widgets. Package with `pyside6-deploy`/Nuitka when appropriate and run OS-specific executable smoke tests.

This is the desktop-specific extension of the universal agent contract in `AGENTS.md`. It stands alone: a desktop repository needs this file plus the core.

## Approved stack and selection rules

| Concern | Preferred choice | Rules |
|---|---|---|
| Desktop framework | **PySide6 / Qt Widgets** | Default for conventional forms, tables, wizards, utilities, and operator dashboards. Use Qt Quick/QML only when a genuinely custom/declarative interface warrants it. |
| Build, environments, locks | **uv**, `pyproject.toml`, `uv.lock` | Keep one reproducible project; do not use `pip` or a separate GUI-only environment manager. |
| Quality and schemas | **Ruff**, **mypy**, **Pydantic** | Type the application core; validate files, settings, API results, and job inputs at boundaries. Do not force every Qt object through Pydantic. |
| Tests | **pytest**, **pytest-cov**, **pytest-qt** | Pure unit tests first; use `qtbot` for interactions, signals, and widget lifecycle. |
| Long-running work | **QThread** + worker `QObject`; **QThreadPool** + `QRunnable` | Pick one model per use case. Queue results back to GUI thread via signals/slots; never mutate widgets from workers. |
| Configuration | **pydantic-settings** + **QSettings** | Pydantic for typed application/environment settings; QSettings for *non-secret* user preferences such as window geometry and recent folders. |
| Network | **HTTPX** | Inject clients; enforce timeouts, bounded concurrency, safe retries, test transports, and cancellation policies. |
| Data and files | `pathlib`, `sqlite3` when needed, **QStandardPaths**, **QSaveFile** | Use app-specific writable locations; transactions and safe saves. No data next to a frozen executable. |
| Diagnostics | Standard `logging` or **structlog** | Structured, redacted job events; GUI may offer a filtered diagnostics panel. Rich stays a CLI concern. |
| Desktop release | **pyside6-deploy** / **Nuitka** as a first packaging candidate | Build and test *on each target OS*. An ordinary wheel from `uv build` is not a stand-alone desktop installer. |
| Optional | `qasync`, keyring, Qt Designer, OpenTelemetry, Sentry | Add only when necessary, after verifying Python 3.14/Qt/OS compatibility and security/licensing. |

Do **not** add Typer, Rich, qasync, PyInstaller, Qt Quick, ML packages, or telemetry by default merely because they exist in another profile. Where a project already uses a mature alternative, preserve it unless a migration is requested and tested.

## Architecture: one application core, multiple front ends

**MUST:** A desktop button and CLI command invoke the same typed *use case/service*, with adapters injected for network, database, filesystem, and time. Presentation code is not the owner of business rules.

```text
project-root/
├── AGENTS.md
├── docs/standards/                # These files
├── pyproject.toml
├── uv.lock
├── src/my_project/
│   ├── __init__.py
│   ├── domain/                    # Entities, validations, invariants (no PySide6 imports)
│   ├── services/                  # Use cases, planning, retries, audit decisions
│   ├── adapters/                  # HTTPX, SQLite, files, Salesforce, etc.
│   ├── config.py                  # Pydantic settings and wiring
│   ├── cli.py                     # Thin Typer/argparse adapter (optional)
│   └── desktop/
│       ├── __init__.py
│       ├── main.py                # QApplication bootstrap, composition root
│       ├── windows/              # QMainWindow/QDialog construction
│       ├── widgets/              # Reusable widgets (view-only)
│       ├── models/               # QAbstractTableModel / proxy models
│       ├── controllers/          # UI state and service orchestration
│       ├── workers/              # Thread lifecycle and signals
│       └── resources/            # Icons, .qrc and bundled assets
├── tests/
│   ├── unit/                     # No QApplication required
│   ├── gui/                      # pytest-qt, no real network
│   ├── integration/              # Authorized sandbox-only resources
│   └── packaging/                # Installed/frozen application smoke checks
└── .github/workflows/
```

Recommended dependency direction:

```text
                  ┌────────────────┐   ┌────────────────┐
                  │ CLI / scripts  │   │ PySide6 desktop│
                  └────────┬───────┘   └───────┬────────┘
                           └─────────┬─────────┘
                                     ▼
                            ┌────────────────┐
                            │ Typed services │
                            │ + domain rules │
                            └────────┬───────┘
                                     ▼
                            ┌────────────────┐
                            │ I/O adapters   │
                            └────────────────┘
```

- **MUST NOT:** Call Typer/CLI handlers from widget code, or run a CLI subprocess merely to reuse a Python method. Extract a shared service instead. `QProcess` is appropriate when process isolation, a trusted external executable, stdout streaming, or a crash boundary is itself a requirement.
- **MUST NOT:** Import `PySide6` inside the domain and service layers; avoid initializing `QApplication`, actual remote clients, or configuration during module import.
- **SHOULD:** Use a small presenter/controller or view-model for nontrivial screens. Widgets render state, capture input, emit intent, and display typed results. Avoid an oversized `MainWindow` that manages networking, SQL, state machines, retries, and presentation together.
- **SHOULD:** Expose important operations as explicit `validate`, `preview`, `execute`, `cancel` and `reconcile` use cases where relevant. The GUI must not silently bypass preflight or write authorization.
- **MUST:** Preserve the same outcome, error categories, audit IDs, and authorization checks across CLI and desktop front ends.

### Shared entry points

The package may define both entry points in `pyproject.toml` (replace `my_project` with the real package):

```toml
[project.scripts]
my-tool = "my_project.cli:main"

[project.gui-scripts]
my-tool-desktop = "my_project.desktop.main:main"
```

Use `[project.gui-scripts]` to signal GUI entry-point intent; verify the generated Windows launcher behaves correctly. Either executable constructs and calls the same services. For a desktop-only application, omit the CLI entry point entirely.

## Setup with uv (adapt for the existing repository)

```bash
# For a NEW packaged application only; do not reinitialize an existing repo
uv init --package --python 3.14 my-desktop-app
cd my-desktop-app
uv python pin 3.14

# Runtime: include only dependencies the actual app needs
uv add pyside6 pydantic
# Optional when appropriate: uv add pydantic-settings httpx structlog
# Optional shared CLI: uv add typer rich

# Tests and static quality
uv add --dev pytest pytest-cov pytest-qt ruff mypy
uv lock
uv sync --locked

# Local verification
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest -m "not integration" -q
uv build
```

For GUI tests, set `qt_api = "pyside6"` in `[tool.pytest.ini_options]`, for example:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers --strict-config"
qt_api = "pyside6"
markers = [
    "gui: Qt widget and signal behavior",
    "integration: tests using approved external resources",
    "packaging: installed/frozen executable smoke tests",
]
```

**Important:** The above TOML extends the *existing* `[tool.pytest.ini_options]` block—merge these fields; do not add a duplicate table. In CI, a Linux runner may need Qt system libraries. `QT_QPA_PLATFORM=offscreen` is useful for headless widget tests, but it is **not** a replacement for a real-display and packaged-app smoke test on supported OS versions.

### Runtime assets and plugins

- Use `importlib.resources` or Qt `.qrc` assets for bundled read-only icons, translations, and UI files. Never assume the current working directory is the repository root.
- Do not use arbitrary relative file paths for executable-adjacent writes. Use QStandardPaths for app-data/cache, and user-selected locations for exports.
- Verify Qt platform plugins, translations/resources, SSL/network behavior, and native library resolution in the packaged artifact—not just in the developer virtual environment.
- Keep Python 3.14, PySide6, Nuitka, CPU architecture, and OS versions compatible and locked. Validate actual wheels during `uv sync` on each target platform.

## GUI responsiveness, worker ownership, and safe shutdown

**Non-negotiable:** The Qt GUI/main thread owns widgets and the event loop. No blocking `httpx` calls, large CSV parsing, dataframes, CPU-intensive transformations, `time.sleep()`, or database scans in button handlers, paint methods, or other GUI callbacks.

- **Short, independent background tasks:** `QThreadPool`/`QRunnable` with a `QObject` signal emitter. Keep the emitter and related Python objects alive until completion; do not assume `QRunnable` owns a GUI widget.
- **Long-lived or stateful work:** `QObject` worker moved to `QThread`; connect the worker's `run` slot to `thread.started`, and use queued signals to update the main-thread receiver. Connect thread completion to cleanup; retain references until the thread is stopped.
- **Signals/slots:** Use `Signal` for `progress`, `result`, `error`, `finished`, etc. Connect to `@Slot` methods on a GUI-thread `QObject` for predictable receiver affinity. Emit plain typed results, dataclasses, or Pydantic DTOs—not widget objects.
- **Cancellation:** Expose a cooperative `threading.Event`/interruption flag or a domain cancellation token; check between batches and before side effects. A cancel request is *not* proof a remote write did not happen. Reconcile ambiguous submissions.
- **Window closure:** Decide whether to cancel, block closure with a clear reason, safely detach an externally durable job, or await bounded shutdown. Never destroy a running `QThread` object or leave workers accessing deleted QObjects.
- **Progress:** Separate `queued`, `starting`, `preflight`, `running`, `reconciling`, `completed`, `failed`, and `cancelled` when appropriate. Progress bars must represent measurable units; use an indeterminate spinner when totals are unknown.
- **CPU-bound workloads:** A `QThread` preserves UI responsiveness but does not guarantee multi-core acceleration for pure Python. Benchmark a process pool or independently deployed worker for CPU-heavy workloads; confirm picklability and frozen-executable process startup on Windows.
- **Async I/O:** Consider `qasync` only after checking current compatibility and documenting event-loop ownership. Do not run conflicting Qt and `asyncio` event loops with ad hoc nested `asyncio.run()` calls.

**Worker-object pattern (illustrative, attach to a controller and retain lifecycle references):**

```python
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Slot


class OperationWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, action: Callable[[], Any]) -> None:
        super().__init__()
        self._action = action

    @Slot()
    def run(self) -> None:
        try:
            result = self._action()  # Pure service call; no widget access
        except Exception:  # Narrow, outermost worker boundary
            # Log a redacted error with the job ID in production.
            self.failed.emit("Operation failed; see sanitized diagnostics")
        else:
            self.succeeded.emit(result)
        finally:
            self.finished.emit()


def start_operation(
    worker: OperationWorker,
    *,
    on_success: Callable[[object], None],
    on_error: Callable[[str], None],
) -> QThread:
    """Return a thread that the calling controller MUST retain until finished."""
    thread = QThread()
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.succeeded.connect(on_success)
    worker.failed.connect(on_error)
    worker.finished.connect(thread.quit)
    worker.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)
    thread.start()
    return thread
```

This is a **teaching example**, not a complete lifecycle manager. In production, make callbacks `@Slot` methods on a receiver with main-thread affinity; hold strong references to workers/threads; disconnect or guard destroyed views; implement cancellation, a `thread.finished` reference cleanup callback, error categories, logging, and close-event policy. Do not block the GUI with an unbounded `thread.wait()`.

### Qt UI design and data models

- For modest forms and tools, prefer **Qt Widgets** (`QMainWindow`, `QDialog`, `QWidget`) plus layouts and reusable components. Keep generated Qt Designer code unedited; subclass/wrap the generated UI.
- For large or frequently updated tables, favor `QAbstractTableModel` + `QTableView` and `QSortFilterProxyModel` over populating thousands of `QTableWidgetItem` objects. Implement incremental loading/pagination and `beginResetModel`/`endResetModel` appropriately.
- Use `QTimer` for cheap scheduled GUI updates or debouncing, never to disguise a long-running blocking call. Avoid high-frequency signal floods; batch/coalesce progress updates.
- Provide explicit disabled/busy states, keyboard navigation, accessible labels, sensible focus order, appropriate confirmations, and actionable error messages. Avoid blocking modal dialogs for every recoverable validation issue.
- Manage QWidget/QObject ownership deliberately. Parent widgets, clean up timers and signal connections, and avoid references to deleted C++ Qt objects.

## Desktop-specific configuration, persistence, security

- **Pydantic** validates untrusted files, external responses, job requests, and typed application settings. `pydantic-settings` reads environment-controlled configuration once at entry point; inject settings into services.
- **QSettings** stores local **non-sensitive** preferences only: geometry, theme, last-used nonsecret folder, table widths. Do not store auth tokens or passwords in plaintext preferences, local logs, or SQLite tables. Use approved OS credential storage/SSO/token broker and respect client VDI rules.
- **DataLoader++ exception (ADR-0017, DEC-17).** This repository does not use QSettings for preferences. Global UI preferences live in `preferences.toml` (allowlisted keys, no paths, names or IDs), so the headless CLI can share defaults without importing PySide6 and preferences stay readable and testable without Qt; recents and per-client UI state live in `registry.sqlite`. See `docs/adr/0017-preferences-toml-storage-split.md` and SPEC §5.4.
- **QStandardPaths** selects writable application storage. Do not assume permissions to `Program Files`, a network drive, home directory, or current working directory.
- **QSaveFile** supports atomic replacement for complete local document writes. Always check `commit()` result, and keep `directWriteFallback` disabled when atomicity is required.
- **SQLite** is appropriate for local state and offline job journals when durability is needed. Use per-thread connections (or a dedicated storage worker); manage transactions and schema migrations; test crash recovery and concurrent access. Do not share a default `sqlite3.Connection` across arbitrary Qt worker threads.
- **External-system writes:** Use allowlists, preflight, dry-run, explicit consent for destructive operations, audit IDs, idempotency/reconciliation, safe retries, and a visible status/error path. A GUI confirmation box does not substitute for service-layer authorization.
- **File dialogs and exports:** Treat user-provided paths as untrusted; detect overwrite collisions, path traversal and symlink hazards in workflows that extract archives or move data. Avoid logging full sensitive paths if they can contain PII.
- **Telemetry:** Request approval before enabling analytics, crash upload, or automatic update checks. Redact payloads, credentials, identifiers, screenshots, and local filenames as appropriate.

## Test-first workflow for PySide6

**RED → GREEN → REFACTOR → VERIFY** still applies. Choose the cheapest test that proves the requirement:

1. **Pure domain/service test first:** Specify output, failure, authorization, idempotency, cancellation, and recovery behavior with fakes and `pytest`. A new CSV validation rule should be tested without creating a QApplication.
2. **GUI behavior test next:** Use `pytest-qt` / `qtbot` to verify user-visible controls, signal emissions, enabled/disabled state, dialog behavior, selected rows, and status transitions. Use injected fake services; block real network and writes.
3. **Thread/lifecycle tests:** Explicitly verify errors, mid-flight cancel, duplicate-click prevention, progress, worker completion, window closure, and reference cleanup. Use `qtbot.waitSignal` or `qtbot.waitUntil`, never `time.sleep()` to make tests pass.
4. **Platform smoke tests:** On each supported OS, install/run the **packaged** executable, open the main window, load icons/resources, exercise a safe local operation, and exit cleanly. Headless offscreen tests alone cannot validate native plugins, DPI, paths, dialogs, or installers.
5. **External integration tests:** Only on explicitly approved sandbox systems. Failure of org/environment allowlists is a blocker; never disable safeguards to make a test green.

**Minimal, executable GUI test example:**

```python
# src/my_project/desktop/widgets/counter.py
from PySide6.QtCore import Slot
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


class CounterWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0
        self.label = QLabel("Count: 0")
        self.increment_button = QPushButton("Increment")
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.increment_button)
        self.increment_button.clicked.connect(self.increment)

    @Slot()
    def increment(self) -> None:
        self.count += 1
        self.label.setText(f"Count: {self.count}")
```

```python
# tests/gui/test_counter.py
import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from my_project.desktop.widgets.counter import CounterWidget

pytestmark = pytest.mark.gui


def test_click_updates_visible_count(qtbot: QtBot) -> None:
    widget = CounterWidget()
    qtbot.addWidget(widget)
    widget.show()

    qtbot.mouseClick(widget.increment_button, Qt.MouseButton.LeftButton)

    assert widget.count == 1
    assert widget.label.text() == "Count: 1"
```

Before implementing a production feature, the agent must first write the relevant behavior assertion, run it to demonstrate the expected failure, then implement the smallest change and rerun it. The counter test is only a `pytest-qt` mechanics example; business logic belongs in the shared core and should be independently unit-tested.

**Typical Windows PowerShell quality gates:**

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest tests/unit -q
uv run --locked pytest tests/gui -q
uv run --locked pytest -m "not integration and not packaging" --cov=my_project --cov-branch
uv lock --check
uv audit                 # When supported by pinned uv and network policy
uv build                 # Wheel/sdist; NOT a desktop .exe
```

On Linux CI only, set `QT_QPA_PLATFORM=offscreen` for headless tests (for example in the job environment). Never force that value globally in the application or Windows release builds.

## Packaging, updates, and Windows client environments

**Distinguish two outputs:** `uv build` validates and creates standard Python distribution artifacts; `pyside6-deploy` packages a runnable Qt desktop application. A wheel/sdist alone does not contain a normal end-user Windows `.exe` installer.

**Packaging candidates:**

1. First evaluate `pyside6-deploy` (Qt's Nuitka-based workflow) for the PySide6 desktop entry point. Keep its spec under version control and review bundled plugins, license notices, and binary size.
2. If requirements favor existing PyInstaller/cx_Freeze/other tooling, use that instead with explicit target-platform smoke tests. Do not change a functioning release process without need.
3. Prefer **standalone directory mode** while diagnosing packaging and Qt plugin issues. Evaluate one-file packaging for distribution convenience only after verifying startup, extraction, AV/EDR policy, and updates.

For reproducibility, do not allow a packaging tool to install undeclared dependencies behind `uv`'s back. Qt's deploy helper supports `--no-install` in recent versions: add its build requirements to the project's dev/build group, lock them, and use the option when verified for the pinned version.

```bash
# Optional only when the project is producing frozen releases:
uv add --dev nuitka ordered-set zstandard
uv lock
uv sync --locked
uv run --locked pyside6-deploy --no-install --dry-run
# After reviewing generated configuration, paths, and resource inclusion:
uv run --locked pyside6-deploy --no-install
```

Check tool flags against the **installed PySide6 release**, and initialize/configure `pysidedeploy.spec` as required before using it. The dry run is a diagnostic step, not proof of a functioning installer. Never blindly put real secrets, customer data, or developer machine paths into the spec or output bundle.

**Desktop release gates:**

- **Windows:** Build/test on a Windows runner matching supported architecture; verify icons, launcher behavior, DPI scaling, Qt plugins, access under standard non-admin accounts, writable app directories, proxy/certificate policy, and client-managed VDI restrictions. For external distribution, evaluate Authenticode signing, installer signing/reputation, enterprise allowlisting, and a tested uninstall/upgrade path.
- **macOS:** Build on macOS, verify `.app` bundle metadata and resources, and sign/notarize where required for distribution.
- **Linux:** Validate Qt platform dependencies, display server compatibility (X11/Wayland as supported), packaged resources, and the intended distro/runtime baseline.
- **All targets:** Smoke test a clean machine or VM without the developer venv and without Python already installed, check startup/shutdown and a safe local workflow, and inspect packaged logs for plugin/missing-file errors. Keep update and rollback paths documented.
- **License review:** PySide6/Qt licensing depends on distribution, Qt modules, and license path (LGPL/GPL/commercial). Complete project-specific legal review before commercial distribution; packaging does not erase license obligations.

## Agent desktop definition of done

A change involving the desktop layer is done only when the normal `AGENTS.md` gates pass **and**:

- [ ] Shared business logic remains importable and testable without Qt.
- [ ] UI is responsive during representative slow I/O and large data operations.
- [ ] Widgets are only touched in the Qt GUI thread.
- [ ] Background tasks have progress, failure, cancel, completion, and close-event semantics appropriate to the feature.
- [ ] Duplicate-click and ambiguous-retry scenarios cannot accidentally repeat remote writes.
- [ ] GUI tests cover the changed user path and relevant failure behavior.
- [ ] No GUI test needs real production credentials, services, or mutable data.
- [ ] Settings, secrets, paths, and persistent files respect OS/user policies.
- [ ] GUI logs and dialogs do not disclose secrets or unredacted sensitive records.
- [ ] Qt resources/plugins work in the packaged app if packaging was changed.
- [ ] Windows (and other supported OS) smoke tests are reported as **passed, failed, or not run**—never assumed.
- [ ] All installed third-party packages and packaging assets passed the applicable dependency/license review.
