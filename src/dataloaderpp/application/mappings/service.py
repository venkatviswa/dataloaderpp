"""The mapping service (INT-031, VAL-01, VAL-02, VAL-09, VAL-10, §10).

``save`` keeps a mapping as a numbered version in the workspace: a new version only when
the content differs from the newest, each written once and never replaced. ``suggest``,
``check`` and the two imports wrap the INT-026 and INT-029 engines for the Map page; an
import is only a proposal, nothing is saved until the person saves it.

The log gets the workspace ID, the version number, the entry count and the mapping hash;
never a mapping ID, a column, a field name or a constant (they can name a client).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from collections.abc import Mapping as MappingOf
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import DataLoaderError, parse_contract
from dataloaderpp.core.mapping import (
    Mapping,
    MappingReport,
    Operation,
    SourceColumn,
    Suggestion,
    mapping_file_text,
    mapping_sha256,
)
from dataloaderpp.core.mapping_import import (
    Direction,
    HeaderMap,
    ImportOptions,
    MappingImport,
    MappingOutExistsError,
)
from dataloaderpp.core.mapping_versions import (
    MAX_VERSIONS,
    MappingVersion,
    MappingVersionExistsError,
    MappingVersionStore,
    dump_version,
    parse_version,
)
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.workspace import Workspace
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.load_values import as_text
from dataloaderpp.engines.mapping import check_mapping, prefer_code_fields, suggest_mapping
from dataloaderpp.engines.mapping_sheet import read_mapping_sheet
from dataloaderpp.engines.sdl_export import ExportFormat, LeftOut, export_sdl
from dataloaderpp.engines.sdl_import import parse_sdl

SAMPLE_ROWS: Final = 200
_LOGGER: Final = logging.getLogger("dataloaderpp.mappings")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class MappingExport:
    """One saved version as the text of an exported file (INT-117), with what an ``.sdl``
    file leaves out and the lookups whose relationship came from the field's name."""

    mapping_id: str
    version: int
    format: ExportFormat
    text: str
    entries: int
    left_out: tuple[LeftOut, ...] = ()
    guessed: tuple[str, ...] = ()


class MappingService:
    """Save and load mapping versions in a workspace of the active client."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: MappingVersionStore,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._now = now
        self._logger = logger if logger is not None else _LOGGER

    def _active(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def columns(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> tuple[str, ...]:
        """The table's column names, in order, without the app's own ``__dlpp_`` columns.
        Reads the Parquet schema only, never a row."""
        path = self._workspaces.artifact_path(
            workspace_id, artifact_id, active_client=active_client
        )
        names = pl.scan_parquet(path).collect_schema().names()
        return tuple(n for n in names if n != LINEAGE_COLUMN and not n.startswith("__dlpp_"))

    def samples(
        self,
        workspace_id: str,
        artifact_id: str,
        *,
        active_client: str | None,
        rows: int = SAMPLE_ROWS,
    ) -> dict[str, tuple[str, ...]]:
        """The first ``rows`` values of each column, as text, for Auto-suggest's look at
        state and country codes (INT-099). Held in memory only, never saved or logged."""
        path = self._workspaces.artifact_path(
            workspace_id, artifact_id, active_client=active_client
        )
        names = self.columns(workspace_id, artifact_id, active_client=active_client)
        frame = pl.scan_parquet(path).select(names).head(rows).collect()
        return {
            name: tuple(value for value in as_text(frame[name]).to_list() if value is not None)
            for name in names
        }

    # Versions

    def save(
        self, workspace_id: str, mapping: Mapping, *, active_client: str | None
    ) -> MappingVersion:
        """Save ``mapping`` as its next version; content equal to the newest version is not
        saved again, and that version is returned."""
        workspace = self._active(workspace_id, active_client)
        digest = mapping_sha256(mapping)
        with self._store.database(workspace.folder):
            numbers = self._store.list_mapping_versions(workspace.folder, mapping.mapping_id)
            if numbers:
                newest = self._read(workspace, mapping.mapping_id, numbers[-1])
                if newest.sha256 == digest:
                    return newest
            number = (numbers[-1] if numbers else 0) + 1
            if number > MAX_VERSIONS:
                raise MappingVersionExistsError
            record = MappingVersion(
                mapping_id=mapping.mapping_id,
                version=number,
                sha256=digest,
                saved_at=self._now(),
                entries=len(mapping.fields),
            )
            self._store.save_mapping_version(
                workspace.folder, mapping.mapping_id, number, dump_version(record, mapping)
            )
        log_event(
            self._logger,
            logging.INFO,
            "mapping.saved",
            workspace_id=workspace.id,
            version=number,
            entries=len(mapping.fields),
            mapping_sha256=Safe(digest),
        )
        return record

    def _read(self, workspace: Workspace, mapping_id: str, version: int) -> MappingVersion:
        text = self._store.load_mapping_version(workspace.folder, mapping_id, version)
        return parse_version(text).record

    def versions(
        self, workspace_id: str, mapping_id: str, *, active_client: str | None
    ) -> list[MappingVersion]:
        """Every saved version of ``mapping_id``, oldest first."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        numbers = self._store.list_mapping_versions(workspace.folder, mapping_id)
        return [self._read(workspace, mapping_id, number) for number in numbers]

    def load(
        self,
        workspace_id: str,
        mapping_id: str,
        version: int | None = None,
        *,
        active_client: str | None,
    ) -> tuple[MappingVersion, Mapping]:
        """One saved version (the newest when ``version`` is None) and its mapping."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if version is None:
            numbers = self._store.list_mapping_versions(workspace.folder, mapping_id)
            version = numbers[-1] if numbers else 1
        stored = parse_version(
            self._store.load_mapping_version(workspace.folder, mapping_id, version)
        )
        return stored.record, stored.mapping

    def mappings(self, workspace_id: str, *, active_client: str | None) -> list[MappingVersion]:
        """The newest version of every saved mapping, by mapping ID."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        newest: list[MappingVersion] = []
        for mapping_id in self._store.list_mappings(workspace.folder):
            numbers = self._store.list_mapping_versions(workspace.folder, mapping_id)
            newest.append(self._read(workspace, mapping_id, numbers[-1]))
        return newest

    def client_mappings(
        self, workspace_id: str, *, active_client: str | None
    ) -> list[tuple[Workspace, MappingVersion]]:
        """The newest version of every mapping saved in the client's other active
        workspaces (INT-117), by workspace name and mapping ID. A workspace whose folder
        can't be read is skipped; another client's workspaces are never listed."""
        found: list[tuple[Workspace, MappingVersion]] = []
        others = [ws for ws in self._workspaces.list(active_client) if ws.id != workspace_id]
        for workspace in sorted(others, key=lambda ws: (ws.display_name.lower(), ws.id)):
            try:
                versions = self.mappings(workspace.id, active_client=active_client)
            except DataLoaderError, OSError:
                continue
            found += [(workspace, version) for version in versions]
        return found

    def export(
        self,
        workspace_id: str,
        mapping_id: str,
        version: int | None,
        fmt: ExportFormat,
        *,
        active_client: str | None,
        describe: ObjectDescribe | None = None,
    ) -> MappingExport:
        """One saved version (the newest when ``version`` is None) as the text of a mapping
        file or a Data Loader ``.sdl`` file (INT-117). ``describe`` gives an ``.sdl`` file
        its relationship names. Nothing is written: see ``write_export``."""
        record, mapping = self.load(workspace_id, mapping_id, version, active_client=active_client)
        if fmt is ExportFormat.SDL:
            sdl = export_sdl(mapping, describe)
            done = MappingExport(
                mapping_id, record.version, fmt, sdl.text, record.entries, sdl.left_out,
                sdl.guessed,
            )  # fmt: skip
        else:
            text = mapping_file_text(mapping)
            done = MappingExport(mapping_id, record.version, fmt, text, record.entries)
        log_event(
            self._logger,
            logging.INFO,
            "mapping.exported",
            workspace_id=workspace_id,
            version=record.version,
            format=fmt.value,
            entries=record.entries,
            left_out=len(done.left_out),
        )
        return done

    @staticmethod
    def write_export(path: Path, text: str, *, replace: bool = False) -> None:
        """Write an exported mapping to ``path`` through a partial file beside it, so a
        reader never sees half a file. An existing file is replaced only when ``replace``
        says so (the Map page's save dialog has asked); otherwise it is refused."""
        partial = path.with_name(f".{path.name}.partial")
        partial.write_text(text, encoding="utf-8", newline="\n")
        try:
            if replace:
                partial.replace(path)
            else:
                os.link(partial, path)
        except FileExistsError:
            raise MappingOutExistsError from None
        finally:
            partial.unlink(missing_ok=True)

    # Suggestions, checks and imports (no workspace needed)

    @staticmethod
    def suggest(
        columns: Sequence[SourceColumn],
        describe: ObjectDescribe,
        operation: Operation,
        samples: MappingOf[str, Sequence[str]] | None = None,
    ) -> list[Suggestion]:
        """One proposed target per column at most (VAL-01). Proposals only: the Map page
        shows each as needing review. With ``samples``, a column of state or country codes
        goes to the Code field when the org has those picklists on (INT-099)."""
        found = suggest_mapping(columns, describe, operation)
        return prefer_code_fields(found, describe, samples) if samples else found

    @staticmethod
    def check(mapping: Mapping, describe: ObjectDescribe, columns: Sequence[str]) -> MappingReport:
        """Every reason the mapping is not ready for the object and the table's columns."""
        return check_mapping(mapping, describe, columns)

    @staticmethod
    def _options(
        mapping_id: str,
        object_name: str,
        operation: Operation,
        external_id_field: str | None,
        direction: Direction = Direction.IMPORT,
    ) -> ImportOptions:
        return parse_contract(
            ImportOptions,
            {
                "mapping_id": mapping_id,
                "object": object_name,
                "operation": operation,
                "external_id_field": external_id_field,
                "direction": direction,
            },
        )

    def import_sdl(
        self,
        data: bytes,
        *,
        mapping_id: str,
        object_name: str,
        operation: Operation,
        external_id_field: str | None = None,
        describe: ObjectDescribe | None = None,
    ) -> MappingImport:
        """A Data Loader ``.sdl`` file as a proposed mapping (VAL-09); nothing is saved."""
        options = self._options(mapping_id, object_name, operation, external_id_field)
        return parse_sdl(data, options, describe=describe)

    def import_sheet(
        self,
        source: Path,
        *,
        mapping_id: str,
        object_name: str,
        operation: Operation,
        external_id_field: str | None = None,
        headers: HeaderMap | None = None,
    ) -> MappingImport:
        """An Excel mapping sheet as a proposed mapping (VAL-10); formulas read as values,
        macros never run; nothing is saved."""
        options = self._options(mapping_id, object_name, operation, external_id_field)
        return read_mapping_sheet(source, options, headers=headers)


__all__ = ["MappingExport", "MappingService"]
