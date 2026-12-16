# INT-002 spike: one PyInstaller folder holding the windowed DataLoaderPP and the console dlpp
# (SPEC CLI-16, ADR-0019). Build: pyinstaller --noconfirm spikes/int002/dataloaderpp.spec
# PyInstaller runs this file with Analysis, PYZ, EXE, COLLECT, BUNDLE and SPECPATH defined.
import os
import re
import sys
import tomllib

IS_MAC = sys.platform == "darwin"
ROOT = os.path.normpath(os.path.join(SPECPATH, "..", ".."))
SRC = os.path.join(ROOT, "src")
APP = "DataLoaderPP"
# INT-089: the name and icon the Dock, Cmd-Tab, Finder, the taskbar and Explorer show.
# The file names stay DataLoaderPP and dlpp; the names people see are DataLoader++.
NAME = "DataLoader++"
BUNDLE_ID = "com.venkatviswa.dataloaderpp"
BRAND = os.path.join(ROOT, "packaging", "brand")
ICNS = os.path.join(BRAND, "DLPP.icns")
ICO = os.path.join(BRAND, "DLPP.ico")
with open(os.path.join(ROOT, "pyproject.toml"), "rb") as handle:
    VERSION = tomllib.load(handle)["project"]["version"]
NUMBERS = tuple(int(part) for part in re.findall(r"\d+", VERSION)[:3])


def windows_version(description, exe_name):
    """The EXE's version resource: ProductName and FileDescription read DataLoader++."""
    if sys.platform != "win32":
        return None
    from PyInstaller.utils.win32 import versioninfo as vi

    numbers = (*NUMBERS, 0)
    strings = [
        vi.StringStruct("ProductName", NAME),
        vi.StringStruct("FileDescription", description),
        vi.StringStruct("FileVersion", VERSION),
        vi.StringStruct("ProductVersion", VERSION),
        vi.StringStruct("InternalName", exe_name),
        vi.StringStruct("OriginalFilename", f"{exe_name}.exe"),
    ]
    return vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            vi.StringFileInfo([vi.StringTable("040904B0", strings)]),
            vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])]),
        ],
    )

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
    icon=ICNS if IS_MAC else ICO,
    version=windows_version(NAME, APP),
)
console_exe = EXE(
    PYZ(console_analysis.pure),
    console_analysis.scripts,
    [],
    exclude_binaries=True,
    name="dlpp",
    console=True,
    icon=ICO if sys.platform == "win32" else None,
    version=windows_version(f"{NAME} command line", "dlpp"),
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
    BUNDLE(
        folder,
        name=f"{APP}.app",
        icon=ICNS,
        bundle_identifier=BUNDLE_ID,
        info_plist={
            "CFBundleName": NAME,
            "CFBundleDisplayName": NAME,
            "CFBundleShortVersionString": ".".join(str(part) for part in NUMBERS),
        },
    )
