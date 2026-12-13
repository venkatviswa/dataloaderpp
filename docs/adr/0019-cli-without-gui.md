# ADR-0019: CLI installable and shipped without the GUI

- **Status:** Accepted (SPEC v0.6)
- **Date:** December 12, 2026
- **SPEC:** §15.1, §17, CLI-11–17, AC-39

## Context

Nobody should need the GUI, even once, to go from install to an approved run. A windowed Windows executable cannot write to a terminal, and installing the CLI should not pull in PySide6.

## Decision

PySide6 moves to a `gui` extra, so `uv tool install` installs `dlpp` without it. The installers ship a separate console `dlpp` from the same bundle beside the windowed app: on Windows `dlpp.exe` in a `bin` folder the installer adds to the user's PATH (an option, on by default, removed on uninstall); on macOS `dlpp` inside the .app with an opt-in action that links it into `~/.local/bin`. A CI job installs without the `gui` extra, asserts that PySide6 cannot be imported and runs the CLI suite.

## Consequences

The CI job backs the import-linter rule that `cli` never imports PySide6. Preview builds include `dlpp` from 0.4.0, signed in 1.0.0. The packaging spike (INT-002, Dec 13, 2026) proved the layout with PyInstaller 6.22.3: one `COLLECT` holding two `EXE`s gives `DataLoaderPP.exe` (windowed, PE subsystem 2) and `dlpp.exe` (console, subsystem 3) in one folder on Windows, and `BUNDLE` puts both in `Contents/MacOS` on macOS; `dlpp` prints to a Windows terminal. Signing and notarizing both executables stays TBC until certificates are approved (REL-05).
