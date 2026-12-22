# INT-046 preview build: one PyInstaller folder holding the windowed DataLoaderPP and the
# console dlpp (SPEC CLI-16, REL-05, ADR-0019), built on Windows x64 and macOS arm64 by
# .github/workflows/preview-build.yml. Unsigned. Build:
#   uv run --frozen pyinstaller --noconfirm packaging/dataloaderpp.spec
# PyInstaller runs this file with Analysis, PYZ, EXE, COLLECT, BUNDLE and SPECPATH defined.
# Set DLPP_NOTICES to the generated THIRD_PARTY_NOTICES.txt to ship it in the folder.
import os
import re
import sys
import tomllib

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

IS_MAC = sys.platform == "darwin"
ROOT = os.path.normpath(os.path.join(SPECPATH, ".."))
SRC = os.path.join(ROOT, "src")
APP = "DataLoaderPP"
# INT-089: the names people see are DataLoader++; the file names stay DataLoaderPP and dlpp.
NAME = "DataLoader++"
BUNDLE_ID = "com.venkatviswa.dataloaderpp"
BRAND = os.path.join(SPECPATH, "brand")
ICNS = os.path.join(BRAND, "DLPP.icns")
ICO = os.path.join(BRAND, "DLPP.ico")
QT = ["PySide6", "shiboken6"]
with open(os.path.join(ROOT, "pyproject.toml"), "rb") as handle:
    VERSION = tomllib.load(handle)["project"]["version"]
# Three numbers for the Windows version resource, padded: "1.0" gives (1, 0, 0).
NUMBERS = (*(int(part) for part in re.findall(r"\d+", VERSION)[:3]), 0, 0, 0)[:3]

# The package's own files (fonts, icons, brand, help, JSON schemas) and its version metadata,
# which `dlpp --version` and About read through importlib.metadata.
PACKAGE_FILES = collect_data_files("dataloaderpp") + copy_metadata("dataloaderpp")
NOTICES = os.environ.get("DLPP_NOTICES")
if NOTICES:
    if not os.path.isfile(NOTICES):
        raise SystemExit(f"DLPP_NOTICES names no notices file: {NOTICES}")
    PACKAGE_FILES.append((NOTICES, "."))


def _not_ui(name):
    return not (name == "dataloaderpp.ui" or name.startswith("dataloaderpp.ui."))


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
    [os.path.join(SPECPATH, "app_entry.py")],
    pathex=[SRC],
    datas=PACKAGE_FILES,
    hiddenimports=collect_submodules("dataloaderpp"),
    excludes=["tkinter"],
)
console_analysis = Analysis(
    [os.path.join(SPECPATH, "dlpp_entry.py")],
    pathex=[SRC],
    datas=PACKAGE_FILES,
    hiddenimports=collect_submodules("dataloaderpp", filter=_not_ui),
    excludes=["tkinter", *QT, "dataloaderpp.ui"],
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
        version=".".join(str(part) for part in NUMBERS),
        info_plist={
            "CFBundleName": NAME,
            "CFBundleDisplayName": NAME,
            "CFBundleShortVersionString": ".".join(str(part) for part in NUMBERS),
            # DEC-03: macOS 14 or later on Apple Silicon.
            "LSMinimumSystemVersion": "14.0",
            "NSHighResolutionCapable": True,
        },
    )
