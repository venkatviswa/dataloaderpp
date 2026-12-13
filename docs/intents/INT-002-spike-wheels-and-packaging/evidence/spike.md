# INT-002 spike: wheels and packaging

GitHub Actions, Dec 13, 2026. Spike run 49115833013 at commit 9699fef (`.github/workflows/spike-packaging.yml`); the gate run at the same commit is 49115833018. Both green. Runners: `windows-latest` (windows-2025, Windows Server 2025 x64) and `macos-latest` (macos-26-arm64). Python came from `uv python install 3.14` and the packages from `uv.lock`.

## What was tried

1. `probe_wheels.py`: import PySide6, Polars, DuckDB and keyring, and make one small call on each. No secret is written to the keyring.
2. `dataloaderpp.spec`: build one PyInstaller 6.22.3 folder with two executables, the windowed `DataLoaderPP` (the hello window) and the console `dlpp` (the real CLI entry point). On macOS the folder is wrapped in `DataLoaderPP.app`.
3. `smoke_bundle.py`: run `dlpp` and check its output, start the window offscreen with `--smoke` and check its marker, and on Windows read each executable's PE subsystem. Then a separate `cmd` step ran `dlpp.exe` directly in the runner's terminal.

## Results

| Check | Windows x64 | macOS arm64 |
|---|---|---|
| CPython | 3.14.6 | 3.14.6 |
| PySide6-Essentials | 6.12.1, Qt 6.12.1 | 6.12.1, Qt 6.12.1 |
| Polars | 2.2.0 (with `polars-runtime-32` 2.2.0), sum=6 | 2.2.0, sum=6 |
| DuckDB | 2.0.1, `select 42` = 42 | 2.0.1, `select 42` = 42 |
| keyring | 25.7.0, backend `WinVaultKeyring` (Credential Manager) | 25.7.0, backend `Keyring` (macOS Keychain) |
| Both executables in one folder | `DataLoaderPP\DataLoaderPP.exe` and `DataLoaderPP\dlpp.exe` | `DataLoaderPP.app/Contents/MacOS/DataLoaderPP` and `.../MacOS/dlpp` |
| `dlpp` output | Not-built line, exit 0, also printed in a plain `cmd` step | Not-built line, exit 0 |
| Window starts and quits | Marker "hello-window ok Qt 6.12.1 platform offscreen", exit 0 | Same marker, exit 0 |
| PE subsystem | Window 2 (windowed), `dlpp` 3 (console) | Not applicable |
| Folder size | 103.6 MB | 85.1 MB (`.app`) |

The folder sizes cover Qt and the Python runtime only. The hello window imports neither Polars nor DuckDB, so neither is in the bundle. The real app adds both: the Polars runtime wheel alone is 43 to 49 MB.

## Found on the way

- **DuckDB 2.0 removed `Relation.fetchone()`.** The first spike run (49115587836) failed on both targets with "Relations no longer have fetchone() ... Use rel.limit(1).fetchall()". Code written from older DuckDB examples has to use `fetchall()` or a connection cursor. This matters to INT-007 and the SQL console intents.
- **keyring has no `__version__`.** The probe reads the version from package metadata instead.
- **macOS floor.** The PySide6-Essentials 6.12.1 wheel is tagged `macosx_14_0`, so the app needs macOS 14 (Sonoma) or later. DuckDB's and Python's floors are lower.
- **Two executables in one bundle work with one `COLLECT` and two `EXE`.** The old `MERGE` is not needed. On macOS, `BUNDLE` puts both executables in `Contents/MacOS`, which matches CLI-16's layout.
- **The console executable leaves PySide6 out of its own Analysis** (`excludes`). The shared folder still holds Qt for the window.
- **PyInstaller license.** GPL-2.0-or-later with the bootloader exception, which allows distributing bundled apps under any license, so Apache 2.0 is fine. Recorded for the third-party notices (§17).

## Not settled here

- Signing both executables (Authenticode) and notarizing the `.app`: no certificates yet; stays TBC until the signing cost is approved before 1.0 (REL-05).
- A real-display start: the spike used the offscreen platform; GUI-07 in INT-049 covers a real display.
- The installer, the `bin` folder on the PATH and the macOS "Install command-line tool" action: INT-046.

## Recommendation

No gap was found, so no new ADR. Keep Python 3.14 (STD-01), PySide6-Essentials 6.12.1 in the `gui` extra, and PyInstaller one-folder bundles with two executables. This is the evidence for DEC-02 and DEC-03. Venkat decided both on Dec 13, 2026 ("Record both"); the counsel license review before public release stays open.
