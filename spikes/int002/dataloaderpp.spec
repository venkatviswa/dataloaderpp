# INT-002 spike: one PyInstaller folder holding the windowed DataLoaderPP and the console dlpp
# (SPEC CLI-16, ADR-0019). Build: pyinstaller --noconfirm spikes/int002/dataloaderpp.spec
# PyInstaller runs this file with Analysis, PYZ, EXE, COLLECT, BUNDLE and SPECPATH defined.
import os
import sys

IS_MAC = sys.platform == "darwin"
SRC = os.path.normpath(os.path.join(SPECPATH, "..", "..", "src"))
APP = "DataLoaderPP"

window_analysis = Analysis(
    [os.path.join(SPECPATH, "hello_window.py")],
    pathex=[SRC],
    excludes=["tkinter"],
)
console_analysis = Analysis(
    [os.path.join(SPECPATH, "dlpp_console.py")],
    pathex=[SRC],
    excludes=["tkinter", "PySide6", "shiboken6"],
)

window_exe = EXE(
    PYZ(window_analysis.pure),
    window_analysis.scripts,
    [],
    exclude_binaries=True,
    name=APP,
    console=False,
    argv_emulation=False,
)
console_exe = EXE(
    PYZ(console_analysis.pure),
    console_analysis.scripts,
    [],
    exclude_binaries=True,
    name="dlpp",
    console=True,
)

folder = COLLECT(
    window_exe,
    window_analysis.binaries,
    window_analysis.datas,
    console_exe,
    console_analysis.binaries,
    console_analysis.datas,
    name=APP,
)

if IS_MAC:
    BUNDLE(folder, name=f"{APP}.app", bundle_identifier=None)
