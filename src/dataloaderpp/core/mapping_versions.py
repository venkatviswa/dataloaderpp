"""Saved mapping versions (INT-031, VAL-01, §10).

The Map page saves each mapping as a numbered version in the workspace: version 1, 2, 3,
each written once and never replaced, so the history shows every change and a plan can
name the exact version it used. Saving content that equals the newest version makes no new
version. The files stay in the workspace because constants can be record values; logs get
the version number and the mapping hash only.
"""

from __future__ import annotations

import json
from contextlib import AbstractContextManager
from typing import Any, Final, Protocol

from pydantic import AwareDatetime, Field

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.mapping import Mapping, mapping_sha256
from dataloaderpp.core.models import Count, Sha256, _Contract
from dataloaderpp.core.recipes import Slug

#: The most versions one mapping keeps (a guard, far above any real history).
MAX_VERSIONS: Final = 9999


class MappingVersion(_Contract):
    """One saved version: which mapping, its number, its hash, when and how many entries."""

    mapping_id: Slug
    version: int = Field(ge=1, le=MAX_VERSIONS)
    sha256: Sha256
    saved_at: AwareDatetime
    entries: Count


class StoredVersion(_Contract):
    """A version's file: its record and the mapping itself."""

    record: MappingVersion
    mapping: Mapping


def dump_version(record: MappingVersion, mapping: Mapping) -> str:
    """A version file's text: indented JSON, the record first."""
    data = {"record": record.model_dump(mode="json"), "mapping": mapping.model_dump(mode="json")}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def parse_version(text: str) -> StoredVersion:
    """A version file read back; a file whose mapping no longer gives its hash is refused."""
    stored = StoredVersion.model_validate_json(text)
    if mapping_sha256(stored.mapping) != stored.record.sha256:
        raise MappingVersionDamagedError
    return stored


class MappingVersionStore(Protocol):
    """The workspace's lock, its ``mappings/`` folder and its ``user-matches/`` folder
    (INT-118)."""

    def database(self, folder: str) -> AbstractContextManager[Any]: ...
    def save_mapping_version(
        self, folder: str, mapping_id: str, version: int, text: str
    ) -> None: ...
    def load_mapping_version(self, folder: str, mapping_id: str, version: int) -> str: ...
    def list_mapping_versions(self, folder: str, mapping_id: str) -> list[int]: ...
    def list_mappings(self, folder: str) -> list[str]: ...
    def save_user_match(self, folder: str, version: str, text: str) -> None: ...
    def list_user_matches(self, folder: str) -> list[str]: ...


# Errors. Messages hold no value, name or path.


class MappingVersionNotFoundError(DataLoaderError):
    code = "mapping_version_not_found"

    def __init__(self) -> None:
        super().__init__("No saved mapping with that ID and version in this workspace.")


class MappingVersionExistsError(DataLoaderError):
    code = "mapping_version_exists"

    def __init__(self) -> None:
        super().__init__("That mapping version is already saved; saved versions never change.")


class MappingVersionDamagedError(DataLoaderError):
    code = "mapping_version_damaged"

    def __init__(self) -> None:
        super().__init__("A saved mapping version no longer matches its hash, so it was not used.")


__all__ = [
    "MAX_VERSIONS",
    "MappingVersion",
    "MappingVersionDamagedError",
    "MappingVersionExistsError",
    "MappingVersionNotFoundError",
    "MappingVersionStore",
    "StoredVersion",
    "dump_version",
    "parse_version",
]
