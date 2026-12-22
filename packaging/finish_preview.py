"""INT-046: wrap a built preview folder for download and write its checksums (REL-05).

Windows: the DataLoaderPP folder in a zip. macOS: DataLoaderPP.app in a compressed DMG made
by hdiutil. Both are labelled "preview-unsigned" (RELEASE.md). Then SHA256SUMS lists every
file in the output folder (archive, SBOM, notices, smoke report) in sha256sum format.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
import subprocess
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

APP = "DataLoaderPP"
TARGETS = {"Windows": ("windows-x64", ".zip"), "Darwin": ("macos-arm64", ".dmg")}

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def _target(system: str) -> tuple[str, str]:
    if system not in TARGETS:
        raise ValueError(f"no preview build for {system}; Windows and macOS only")
    return TARGETS[system]


def archive_name(version: str, system: str) -> str:
    target, suffix = _target(system)
    return f"{APP}-{version}-preview-unsigned-{target}{suffix}"


def make_archive(
    dist: Path, system: str, version: str, out: Path, *, runner: Runner = subprocess.run
) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    path = out / archive_name(version, system)
    if system == "Darwin":
        runner(
            [
                "hdiutil",
                "create",
                "-volname",
                f"DataLoader++ {version} preview",
                "-srcfolder",
                str(dist / f"{APP}.app"),
                "-format",
                "UDZO",
                "-ov",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return path
    folder = dist / APP
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in sorted(folder.rglob("*")):
            if item.is_file():
                archive.write(item, item.relative_to(dist).as_posix())
    return path


def write_checksums(out: Path, version: str, system: str) -> Path:
    target, _ = _target(system)
    sums = out / f"SHA256SUMS-{target}.txt"
    lines = []
    for item in sorted(out.iterdir()):
        if item.is_file() and not item.name.startswith("SHA256SUMS"):
            digest = hashlib.sha256(item.read_bytes()).hexdigest()
            lines.append(f"{digest}  {item.name}")
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sums


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args(argv)
    system = platform.system()
    archive = make_archive(args.dist, system, args.version, args.out)
    sums = write_checksums(args.out, args.version, system)
    print(archive.name)
    print(sums.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
