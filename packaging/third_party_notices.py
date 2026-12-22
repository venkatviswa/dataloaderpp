"""INT-046: write THIRD_PARTY_NOTICES.txt for a preview build (RELEASE.md step 7).

Reads the runtime package list from `uv export` (stdin or --requirements), then each
installed package's license and license files through importlib.metadata, adds the bundled
Inter font and Lucide icons, and stops with exit 1 naming any package with no license.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "dataloaderpp" / "ui"
#: A license file in a package's metadata folder (`*.dist-info/`, its `licenses/` included),
#: never a module of the package that happens to be called license.
LICENSE_FILE = re.compile(
    r"\.dist-info/(?:licenses/(?:.*/)?)?(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$",
    re.IGNORECASE,
)
NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(==|@|;|\\|$)")


class NoLicenseError(Exception):
    """A package names no license, so it can't ship until someone reviews it."""


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    license: str
    files: tuple[tuple[str, str], ...]


def names_from_export(lines: Iterable[str]) -> list[str]:
    names = []
    for line in lines:
        text = line.strip()
        if not text or text.startswith(("#", "-")):
            continue
        match = NAME.match(text)
        if match:
            names.append(match.group(1))
    return names


def platform_only(lines: Iterable[str]) -> set[str]:
    """Packages whose export line carries an environment marker, such as Windows only."""
    return {
        name
        for line in lines
        if ";" in line and not line.lstrip().startswith("#")
        for name in names_from_export([line])
    }


def installed(lines: Sequence[str]) -> tuple[list[Package], list[str]]:
    """Read every exported package; one this platform doesn't install is skipped by name."""
    conditional = platform_only(lines)
    packages, skipped = [], []
    for name in names_from_export(lines):
        try:
            packages.append(read_package(name))
        except metadata.PackageNotFoundError:
            if name not in conditional:
                raise
            skipped.append(name)
    return packages, skipped


def license_of(fields: dict[str, str], classifiers: Sequence[str]) -> str:
    expression = fields.get("License-Expression", "").strip()
    if expression:
        return expression
    field = fields.get("License", "").strip()
    if field and field.upper() != "UNKNOWN" and len(field) < 200:
        return field
    named = [c.split("::")[-1].strip() for c in classifiers if c.startswith("License ::")]
    return "; ".join(named)


def read_package(name: str) -> Package:
    dist = metadata.distribution(name)
    meta = dist.metadata
    fields = {key: meta.get(key) or "" for key in ("License-Expression", "License")}
    classifiers = meta.get_all("Classifier") or []
    return Package(
        name=meta["Name"],
        version=dist.version,
        license=license_of(fields, classifiers),
        files=license_texts(dist.files or []),
    )


class _ReadableFile(Protocol):
    def read_binary(self) -> bytes: ...


def license_texts(files: Iterable[_ReadableFile]) -> tuple[tuple[str, str], ...]:
    """The license files of one package's metadata, as text.

    A file listed in the package's RECORD but not on disk is left out, and one that isn't
    UTF-8 is read with replacement characters, so neither stops the build.
    """
    texts = []
    for item in files:
        path = str(item).replace("\\", "/")
        if not LICENSE_FILE.search(path):
            continue
        try:
            data = item.read_binary()
        except FileNotFoundError:
            continue
        texts.append((path, data.decode("utf-8", errors="replace")))
    return tuple(texts)


def bundled_assets() -> list[tuple[str, str]]:
    return [
        ("Inter font (ui/fonts)", (UI / "fonts" / "LICENSE.txt").read_text(encoding="utf-8")),
        ("Lucide icons (ui/icons)", (UI / "icons" / "LICENSE").read_text(encoding="utf-8")),
    ]


def check(packages: Sequence[Package]) -> None:
    missing = sorted(p.name for p in packages if not p.license)
    if missing:
        raise NoLicenseError(f"no license found for: {', '.join(missing)}")


def render(packages: Sequence[Package], bundled: Sequence[tuple[str, str]]) -> str:
    rule = "=" * 78
    parts = [
        "DataLoader++ third-party notices",
        "",
        "This build includes the software listed below. Each is used under its own license.",
        "",
    ]
    for package in sorted(packages, key=lambda p: p.name.lower()):
        parts += [rule, f"{package.name} {package.version}", f"License: {package.license}", ""]
        for path, text in package.files:
            parts += [f"--- {path}", text.rstrip(), ""]
    for name, text in bundled:
        parts += [rule, name, "", text.rstrip(), ""]
    return "\n".join(parts) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", type=Path, help="uv export output; stdin if left out")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    source = (
        args.requirements.read_text(encoding="utf-8") if args.requirements else sys.stdin.read()
    )
    packages, skipped = installed(source.splitlines())
    try:
        check(packages)
    except NoLicenseError as exc:
        print(exc, file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(packages, bundled_assets()), encoding="utf-8")
    print(f"{len(packages)} packages and {len(bundled_assets())} bundled assets")
    if skipped:
        print(f"not on this platform: {', '.join(skipped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
