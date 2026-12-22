"""INT-046: preview archives, checksums and third-party notices (REL-05, RELEASE.md 7-10)."""

import hashlib
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest

from tests.unit._packaging import load_packaging

finish = load_packaging("finish_preview")
notices = load_packaging("third_party_notices")


def test_archive_names_say_preview_version_and_target() -> None:
    assert (
        finish.archive_name("0.4.0", "Windows")
        == "DataLoaderPP-0.4.0-preview-unsigned-windows-x64.zip"
    )
    assert (
        finish.archive_name("0.4.0", "Darwin")
        == "DataLoaderPP-0.4.0-preview-unsigned-macos-arm64.dmg"
    )
    with pytest.raises(ValueError, match="Linux"):
        finish.archive_name("0.4.0", "Linux")


def test_windows_zip_holds_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "dist" / "DataLoaderPP"
    (folder / "_internal").mkdir(parents=True)
    (folder / "dlpp.exe").write_bytes(b"console")
    (folder / "_internal" / "lib.dll").write_bytes(b"lib")
    out = tmp_path / "out"
    path = finish.make_archive(tmp_path / "dist", "Windows", "0.4.0", out)
    with zipfile.ZipFile(path) as archive:
        assert sorted(archive.namelist()) == [
            "DataLoaderPP/_internal/lib.dll",
            "DataLoaderPP/dlpp.exe",
        ]


def test_macos_dmg_is_made_by_hdiutil_from_the_app(tmp_path: Path) -> None:
    (tmp_path / "dist" / "DataLoaderPP.app").mkdir(parents=True)
    calls: list[list[str]] = []

    def runner(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        Path(args[-1]).write_bytes(b"dmg")
        return subprocess.CompletedProcess(args, 0, "", "")

    path = finish.make_archive(
        tmp_path / "dist", "Darwin", "0.4.0", tmp_path / "out", runner=runner
    )
    [call] = calls
    assert call[:2] == ["hdiutil", "create"]
    assert call[call.index("-srcfolder") + 1] == str(tmp_path / "dist" / "DataLoaderPP.app")
    assert call[call.index("-volname") + 1] == "DataLoader++ 0.4.0 preview"
    assert call[call.index("-format") + 1] == "UDZO"
    assert path.name.endswith("macos-arm64.dmg")


def test_checksums_cover_every_file_in_sha256sum_format(tmp_path: Path) -> None:
    (tmp_path / "b.zip").write_bytes(b"zip")
    (tmp_path / "a.cdx.json").write_bytes(b"{}")
    sums = finish.write_checksums(tmp_path, "0.4.0", "Windows")
    lines = sums.read_text(encoding="utf-8").splitlines()
    assert lines == [
        f"{hashlib.sha256(b'{}').hexdigest()}  a.cdx.json",
        f"{hashlib.sha256(b'zip').hexdigest()}  b.zip",
    ]
    assert sums.name == "SHA256SUMS-windows-x64.txt"
    # Writing again leaves the sums file itself out.
    assert (
        len(
            finish.write_checksums(tmp_path, "0.4.0", "Windows")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        == 2
    )


def test_notices_list_each_package_with_its_license_text(tmp_path: Path) -> None:
    dists = [
        notices.Package("polars", "2.2.0", "MIT", (("LICENSE", "MIT text"),)),
        notices.Package("duckdb", "2.0.0", "MIT", ()),
    ]
    bundled = [("Inter font", "OFL text")]
    text = notices.render(dists, bundled)
    assert text.index("duckdb 2.0.0") < text.index("polars 2.2.0")
    assert "License: MIT" in text
    assert "MIT text" in text
    assert "Inter font" in text
    assert "OFL text" in text


def test_a_package_with_no_license_stops_the_notices() -> None:
    with pytest.raises(notices.NoLicenseError, match="mystery"):
        notices.check([notices.Package("mystery", "1.0", "", ())])


def test_license_is_read_from_expression_then_field_then_classifier() -> None:
    assert (
        notices.license_of({"License-Expression": "Apache-2.0", "License": "x"}, []) == "Apache-2.0"
    )
    assert notices.license_of({"License": "BSD"}, []) == "BSD"
    classifiers = ["License :: OSI Approved :: MIT License"]
    assert notices.license_of({"License": "UNKNOWN"}, classifiers) == "MIT License"
    assert notices.license_of({}, []) == ""


def test_requirement_names_come_from_uv_export_lines() -> None:
    lines = [
        "# comment",
        "polars==2.2.0 \\",
        "    --hash=sha256:x",
        "pyside6-essentials==6.12 ; sys_platform",
    ]
    assert notices.names_from_export(lines) == ["polars", "pyside6-essentials"]


def test_bundled_assets_cover_the_font_and_icons() -> None:
    names = [name for name, _ in notices.bundled_assets()]
    assert any("Inter" in n for n in names)
    assert any("Lucide" in n for n in names)


def test_a_package_this_platform_skips_is_left_out_but_others_must_exist() -> None:
    lines = ["pydantic==2.12", "colorama-not-here==0.4 ; sys_platform == 'win32'"]
    packages, skipped = notices.installed(lines)
    assert [p.name.lower() for p in packages] == ["pydantic"]
    assert skipped == ["colorama-not-here"]
    with pytest.raises(notices.metadata.PackageNotFoundError):
        notices.installed(["colorama-not-here==0.4"])


class _File:
    """Stands in for an importlib.metadata PackagePath."""

    def __init__(self, path: str, data: bytes | None) -> None:
        self.path = path
        self.data = data

    def __str__(self) -> str:
        return self.path

    def read_binary(self) -> bytes:
        if self.data is None:
            raise FileNotFoundError(self.path)
        return self.data


def test_license_texts_come_from_the_package_metadata_only() -> None:
    files = [
        _File("example-1.0.dist-info/LICENSE", b"MIT text"),
        _File("example-1.0.dist-info/licenses/NOTICE.md", b"notice text"),
        _File("example/license.py", b"def license(): ..."),
        _File("example/LICENSE_helpers/__init__.py", b"code"),
    ]
    assert notices.license_texts(files) == (
        ("example-1.0.dist-info/LICENSE", "MIT text"),
        ("example-1.0.dist-info/licenses/NOTICE.md", "notice text"),
    )


def test_a_license_not_in_utf8_or_missing_does_not_stop_the_notices() -> None:
    files = [
        _File("legacy-2.0.dist-info/LICENSE.txt", "Copyright \u00a9 Example".encode("cp1252")),
        _File("legacy-2.0.dist-info/AUTHORS", None),
    ]
    [(path, text)] = notices.license_texts(files)
    assert path == "legacy-2.0.dist-info/LICENSE.txt"
    assert text.startswith("Copyright ")
    assert text.endswith(" Example")
