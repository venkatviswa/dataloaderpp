"""Model allowlist check (SPEC STD-06 to STD-08, ADR-0012).

Every model the app bundles or can download is listed in models/manifest.yaml. Each one
must be on models/allowlist.yaml, and no entry in either file may come from a denied
publisher or a denied model family (fine-tunes carry the family name, STD-07). Any
problem, including a file that cannot be read, fails the check.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
DEFAULT_ALLOWLIST = REPO / "models" / "allowlist.yaml"
DEFAULT_MANIFEST = REPO / "models" / "manifest.yaml"
APPROVAL_FIELDS = ("id", "publisher", "country", "license", "source", "sha256", "intended_use")


class ModelFileError(ValueError):
    """An allowlist or manifest file is missing, unreadable or the wrong shape."""


@dataclass(frozen=True)
class ModelEntry:
    """One model, by its repository ID and its publisher."""

    id: str
    publisher: str


@dataclass(frozen=True)
class Allowlist:
    """Approved models and the publishers and families that are never allowed."""

    allowed: list[ModelEntry]
    denied_publishers: list[str]
    denied_families: list[str]


def _read(path: Path) -> dict[str, object]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ModelFileError(f"{path.name}: cannot read it ({exc.__class__.__name__})") from exc
    if not isinstance(data, dict):
        raise ModelFileError(f"{path.name}: expected a mapping at the top level")
    return {str(key): value for key, value in data.items()}


def _strings(data: dict[str, object], key: str, path: Path) -> list[str]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ModelFileError(f"{path.name}: '{key}' must be a list of strings")
    return list(value)


def _entries(
    data: dict[str, object], key: str, path: Path, fields: Sequence[str]
) -> list[ModelEntry]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ModelFileError(f"{path.name}: '{key}' must be a list")
    entries: list[ModelEntry] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ModelFileError(f"{path.name}: '{key}' item {index} must be a mapping")
        missing = [field for field in fields if not str(item.get(field) or "").strip()]
        if missing:
            raise ModelFileError(f"{path.name}: '{key}' item {index} lacks {', '.join(missing)}")
        entries.append(ModelEntry(id=str(item["id"]), publisher=str(item["publisher"])))
    return entries


def load_allowlist(path: Path) -> Allowlist:
    """Read and validate the allowlist file."""
    data = _read(path)
    return Allowlist(
        allowed=_entries(data, "allowed", path, APPROVAL_FIELDS),
        denied_publishers=_strings(data, "denied_publishers", path),
        denied_families=_strings(data, "denied_families", path),
    )


def load_manifest(path: Path) -> list[ModelEntry]:
    """Read the list of models the app bundles or can download."""
    return _entries(_read(path), "models", path, ("id", "publisher"))


def _word_parts(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+|[0-9]+", text.casefold()))


def denied_reason(model_id: str, publisher: str, allowlist: Allowlist) -> str | None:
    """Why a model is never allowed, or None when neither its publisher nor family is denied."""
    org = model_id.split("/", 1)[0] if "/" in model_id else ""
    denied = {name.casefold() for name in allowlist.denied_publishers}
    if publisher.casefold() in denied or org.casefold() in denied:
        return "its publisher is on the denied list"
    name_parts = _word_parts(model_id)
    for family in allowlist.denied_families:
        family_parts = _word_parts(family)
        if family_parts and family_parts <= name_parts:
            return f"it belongs to the denied {family} family"
    return None


def check(models: Sequence[ModelEntry], allowlist: Allowlist) -> list[str]:
    """Every problem found, one line each; an empty list means the check passes."""
    problems: list[str] = []
    for entry in allowlist.allowed:
        reason = denied_reason(entry.id, entry.publisher, allowlist)
        if reason:
            problems.append(f"allowlist entry {entry.id} is not allowed: {reason}")
    allowed_ids = {entry.id.casefold() for entry in allowlist.allowed}
    for entry in models:
        reason = denied_reason(entry.id, entry.publisher, allowlist)
        if reason:
            problems.append(f"model {entry.id} is not allowed: {reason}")
        elif entry.id.casefold() not in allowed_ids:
            problems.append(f"model {entry.id} is not on models/allowlist.yaml")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    """Run the check; 0 when every model is allowed, 1 otherwise."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)
    try:
        allowlist = load_allowlist(args.allowlist)
        models = load_manifest(args.manifest)
    except ModelFileError as exc:
        print(f"model allowlist check failed: {exc}")
        return 1
    problems = check(models, allowlist)
    for problem in problems:
        print(f"model allowlist check failed: {problem}")
    if problems:
        return 1
    print(f"model allowlist check passed: {len(models)} model(s), all allowed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
