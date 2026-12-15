"""The Map page presenter (INT-031, VAL-01, VAL-02, VAL-09, VAL-10, mockup 06, GUI-01).

Qt-free: every word the Map page shows and every rule behind a click lives here. The page
in ``mapping_page.py`` only draws what this presenter holds.

A mapping is built for one table and one target object: a row per source column, with the
target field it fills or "Not mapped". Suggestions are proposals and say so; nothing is
saved until Save, which keeps a new numbered version. The target's metadata comes from the
environment's cache (``TargetPort``) and is never fetched from here; an object that was
never fetched asks the person to sign in once.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.lookups import RecordFinder
from dataloaderpp.core.mapping import (
    FieldEntry,
    Mapping,
    MappingReport,
    Operation,
    Readiness,
    SourceColumn,
    Suggestion,
)
from dataloaderpp.core.mapping_import import MappingImport
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.preview import TableChoice
from dataloaderpp.core.schema import FieldInfo, GlobalDescribe, ObjectDescribe
from dataloaderpp.ui.data_view import table_label

NOT_MAPPED: Final = "Not mapped"
NO_WORKSPACE: Final = "Open a workspace to map one of its tables."
NO_TABLE: Final = "Pick a table to map."
NO_ENVIRONMENT: Final = "Pick a target environment in the left panel to read its fields."
REVIEW_NOTE: Final = (
    "Suggestions are never applied without your review. Every change is saved in the "
    "mapping version history."
)
OPERATIONS: Final = tuple(op.value for op in Operation)
_REASONS: Final = {
    "api_name": "API name",
    "label": "Label",
    "alias": "Alias",
    "similar": "Similar name",
}
FINDING_WORDS: Final = {
    "required_missing": "A required field has no column",
    "external_id_unmapped": "The upsert key has no column",
    "external_id_invalid": "The upsert key is not an external ID field",
    "id_missing": "Update and delete need the Id field",
    "target_unknown": "This field isn't on the object",
    "target_duplicate": "Two columns fill the same field",
    "read_only_field": "This field can't be written for this operation",
    "source_missing": "The table has no column of this name",
    "unmapped_source": "A column is neither mapped nor excluded",
    "constant_not_allowed": "A constant can't fill this field",
    "clear_not_allowed": "This field can't be cleared",
    "delete_extra_field": "Delete uses the Id only",
    "object_mismatch": "The mapping is for another object",
    "polymorphic_lookup": "This lookup can point at several objects",
    "access_unknown": "Field access isn't known yet",
    "type_unknown": "A field type this version doesn't know",
    "stale_source": "The table changed since the mapping was saved",
    "stale_target": "The object changed since the mapping was saved",
}
_READINESS_MARK: Final = {
    Readiness.PASS_LOCAL: "✓",
    Readiness.WARNING: "⚠",
    Readiness.UNKNOWN: "?",
    Readiness.BLOCKED: "✗",
}


class SchemaPort(Protocol):
    def objects(self) -> GlobalDescribe: ...
    def describe(self, object_name: str) -> ObjectDescribe: ...


@dataclass(frozen=True, slots=True)
class TargetSession:
    """One environment's metadata, and a record finder when signed in."""

    schema: SchemaPort
    finder: RecordFinder | None = None
    org_id: str = ""


#: (environment ID, sign in) -> the session, or None when the environment was never bound.
TargetPort = Callable[[str, bool], TargetSession | None]


class MappingsPort(Protocol):
    def columns(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> tuple[str, ...]: ...
    def save(
        self, workspace_id: str, mapping: Mapping, *, active_client: str | None
    ) -> MappingVersion: ...
    def mappings(self, workspace_id: str, *, active_client: str | None) -> list[MappingVersion]: ...
    def load(
        self,
        workspace_id: str,
        mapping_id: str,
        version: int | None = None,
        *,
        active_client: str | None,
    ) -> tuple[MappingVersion, Mapping]: ...
    def suggest(
        self, columns: Sequence[SourceColumn], describe: ObjectDescribe, operation: Operation
    ) -> list[Suggestion]: ...
    def check(
        self, mapping: Mapping, describe: ObjectDescribe, columns: Sequence[str]
    ) -> MappingReport: ...
    def import_sdl(
        self,
        data: bytes,
        *,
        mapping_id: str,
        object_name: str,
        operation: Operation,
        external_id_field: str | None = None,
        describe: ObjectDescribe | None = None,
    ) -> MappingImport: ...
    def import_sheet(
        self,
        source: Path,
        *,
        mapping_id: str,
        object_name: str,
        operation: Operation,
        external_id_field: str | None = None,
    ) -> MappingImport: ...


class TablesPort(Protocol):
    def tables(
        self, workspace_id: str, *, active_client: str | None
    ) -> tuple[TableChoice, ...]: ...


@dataclass(slots=True)
class MapRow:
    """One source column: the field it fills, how it got there and a note."""

    source: str
    target: str | None = None
    reason: str = ""
    score: float | None = None
    note: str = ""

    @property
    def match(self) -> str:
        if self.target is None:
            return ""
        return _REASONS.get(self.reason, "Chosen by you")

    @property
    def confidence(self) -> str:
        return "" if self.score is None else f"{round(self.score * 100)}%"


@dataclass(slots=True)
class _State:
    workspace_id: str | None = None
    client_id: str | None = None
    environment_id: str | None = None
    label: str = ""
    target: TargetSession | None = None
    target_error: str | None = None
    table_id: str | None = None
    columns: tuple[str, ...] = ()
    object_name: str = ""
    operation: Operation = Operation.UPSERT
    external_id: str | None = None
    describe: ObjectDescribe | None = None
    describe_error: str | None = None
    rows: list[MapRow] = field(default_factory=list)
    version: int | None = None
    dirty: bool = False


def mapping_id_for(object_name: str, operation: Operation) -> str:
    """The mapping's ID: the object and the operation, as a lowercase slug."""
    name = "".join(ch if ch.isalnum() else "-" for ch in object_name.lower()).strip("-")
    return f"{name or 'object'}-{operation.value}"[:64]


class MappingPresenter:
    """The Map page's words and rules over the mapping service and the target's cache."""

    def __init__(self, mappings: MappingsPort, tables: TablesPort, target: TargetPort) -> None:
        self._mappings = mappings
        self._tables = tables
        self._target = target
        self._state = _State()

    # -- workspace, environment and table -----------------------------------------------

    def set_workspace(self, workspace_id: str | None, client_id: str | None) -> None:
        state = self._state
        if workspace_id != state.workspace_id:
            state.table_id, state.columns, state.rows, state.version = None, (), [], None
            state.dirty = False
        state.workspace_id, state.client_id = workspace_id, client_id

    def set_environment(self, environment_id: str | None, label: str) -> None:
        """Read the environment's cached metadata; nothing is fetched."""
        state = self._state
        if environment_id == state.environment_id:
            state.label = label
            return
        state.environment_id, state.label = environment_id, label
        state.target, state.target_error = None, None
        if environment_id is not None:
            try:
                state.target = self._target(environment_id, False)
            except (DataLoaderError, OSError) as error:
                state.target_error = str(error)
        self._describe()

    @property
    def workspace_id(self) -> str | None:
        return self._state.workspace_id

    @property
    def client_id(self) -> str | None:
        return self._state.client_id

    @property
    def environment_id(self) -> str | None:
        return self._state.environment_id

    @property
    def environment_label(self) -> str:
        return self._state.label

    def tables(self) -> list[tuple[str, str]]:
        """(artifact ID, label) of every table in the workspace, newest first."""
        state = self._state
        if state.workspace_id is None:
            return []
        try:
            found = self._tables.tables(state.workspace_id, active_client=state.client_id)
        except DataLoaderError:
            return []
        return [(t.artifact_id, table_label(t)) for t in found]

    @property
    def table_id(self) -> str | None:
        return self._state.table_id

    def choose_table(self, artifact_id: str | None) -> str | None:
        """Read the table's columns; every column starts as not mapped. Returns an error's
        words, or None."""
        state = self._state
        state.table_id, state.columns, state.rows = artifact_id, (), []
        state.version, state.dirty = None, False
        if artifact_id is None or state.workspace_id is None:
            return None
        try:
            state.columns = self._mappings.columns(
                state.workspace_id, artifact_id, active_client=state.client_id
            )
        except DataLoaderError as error:
            return str(error)
        state.rows = [MapRow(name) for name in state.columns]
        return None

    # -- object and operation ------------------------------------------------------------

    def objects(self) -> tuple[str, ...]:
        """Cached object names that can be written, sorted; empty when none is cached."""
        target = self._state.target
        if target is None:
            return ()
        try:
            described = target.schema.objects()
        except DataLoaderError:
            return ()
        names = (o.name for o in described.objects if o.createable or o.updateable)
        return tuple(sorted(names, key=str.casefold))

    def set_object(self, object_name: str, operation: Operation | str) -> None:
        state = self._state
        op = Operation(operation)
        if object_name == state.object_name and op is state.operation:
            return
        state.object_name, state.operation = object_name.strip(), op
        if op is not Operation.UPSERT:
            state.external_id = None
        state.version, state.dirty = None, bool(state.rows and any(r.target for r in state.rows))
        self._describe()

    def _describe(self) -> None:
        state = self._state
        state.describe, state.describe_error = None, None
        if not state.object_name or state.target is None:
            return
        try:
            state.describe = state.target.schema.describe(state.object_name)
        except DataLoaderError as error:
            state.describe_error = str(error)

    @property
    def object_name(self) -> str:
        return self._state.object_name

    @property
    def operation(self) -> Operation:
        return self._state.operation

    @property
    def describe(self) -> ObjectDescribe | None:
        return self._state.describe

    def external_id_choices(self) -> tuple[str, ...]:
        described = self._state.describe
        if described is None:
            return ()
        return tuple(
            sorted(
                (f.name for f in described.fields if f.external_id or f.name == "Id"),
                key=str.casefold,
            )
        )

    def set_external_id(self, name: str | None) -> None:
        state = self._state
        if state.operation is Operation.UPSERT and name != state.external_id:
            state.external_id = name or None
            state.dirty = True

    @property
    def external_id(self) -> str | None:
        return self._state.external_id

    def target_choices(self) -> tuple[str, ...]:
        """Fields this operation can fill, sorted, with "Not mapped" first."""
        described = self._state.describe
        if described is None:
            return (NOT_MAPPED,)
        op = self._state.operation
        names = [
            f.name
            for f in described.fields
            if f.name == "Id"
            or (op is Operation.INSERT and f.createable)
            or (op in (Operation.UPDATE, Operation.UPSERT) and (f.updateable or f.createable))
        ]
        return (NOT_MAPPED, *sorted(names, key=str.casefold))

    # -- rows ----------------------------------------------------------------------------

    @property
    def rows(self) -> tuple[MapRow, ...]:
        return tuple(self._state.rows)

    def chips(self) -> str:
        """The counts line above the grid."""
        rows = self._state.rows
        mapped = sum(1 for r in rows if r.target)
        suggested = sum(1 for r in rows if r.target and r.reason in _REASONS)
        return f"{mapped} of {len(rows)} columns mapped · {suggested} suggested, to review"

    def auto_suggest(self) -> str:
        """Fill every column that is not mapped yet with the best suggestion."""
        state = self._state
        if state.describe is None:
            return self.banner()
        found = self._mappings.suggest(
            [SourceColumn(name=r.source) for r in state.rows], state.describe, state.operation
        )
        taken = {r.target for r in state.rows if r.target}
        added = 0
        by_source = {s.source: s for s in found}
        for row in state.rows:
            suggestion = by_source.get(row.source)
            if row.target or suggestion is None or suggestion.target in taken:
                continue
            row.target, row.reason, row.score = (
                suggestion.target,
                suggestion.reason,
                suggestion.score,
            )
            row.note = "Suggested: review it"
            taken.add(suggestion.target)
            added += 1
        state.dirty = state.dirty or added > 0
        if not added:
            return "No new suggestions."
        return (
            f"{added} suggestion{'s' if added != 1 else ''} added. Review each one before saving."
        )

    def set_target(self, source: str, target: str | None) -> None:
        """Map ``source`` to ``target`` (None or "Not mapped" to leave it out)."""
        chosen = None if target in (None, "", NOT_MAPPED) else target
        for row in self._state.rows:
            if row.source == source and row.target != chosen:
                row.target, row.reason, row.score, row.note = chosen, "", None, ""
                self._state.dirty = True

    def accept(self, source: str) -> None:
        """Keep a suggestion as reviewed."""
        for row in self._state.rows:
            if row.source == source and row.target:
                row.reason, row.score, row.note = "", None, "Reviewed"
                self._state.dirty = True

    # -- details panel ---------------------------------------------------------------------

    def field_facts(self, source: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        """The details panel: a heading and (label, value) facts of the mapped field."""
        row = next((r for r in self._state.rows if r.source == source), None)
        described = self._state.describe
        if row is None:
            return "Details", ()
        if row.target is None or described is None:
            return source, (("Target", NOT_MAPPED),)
        info = next((f for f in described.fields if f.name == row.target), None)
        if info is None:
            return row.target, (("Target", "Not on this object"),)
        return info.name, _facts(info)

    # -- the mapping ---------------------------------------------------------------------

    @property
    def mapping_id(self) -> str:
        return mapping_id_for(self._state.object_name, self._state.operation)

    def mapping(self) -> Mapping:
        """The mapping as the grid shows it; raises when no column is mapped."""
        state = self._state
        fields = [FieldEntry(target=r.target, source=r.source) for r in state.rows if r.target]
        if not fields:
            raise DataLoaderError("Map at least one column first.")
        return Mapping(
            mapping_id=self.mapping_id,
            object=state.object_name,
            operation=state.operation,
            external_id_field=state.external_id if state.operation is Operation.UPSERT else None,
            fields=fields,
            excluded_sources=[r.source for r in state.rows if not r.target],
        )

    def check_lines(self) -> tuple[Readiness, tuple[str, ...]]:
        """The mapping's readiness and one line per finding."""
        state = self._state
        if state.describe is None:
            return Readiness.UNKNOWN, ()
        try:
            mapping = self.mapping()
        except (DataLoaderError, ValueError) as error:
            return Readiness.BLOCKED, (_first_line(error),)
        report = self._mappings.check(mapping, state.describe, state.columns)
        lines = []
        for finding in report.findings:
            words = FINDING_WORDS.get(finding.code, finding.code.replace("_", " ").capitalize())
            where = finding.target or finding.source
            mark = _READINESS_MARK[finding.readiness]
            lines.append(f"{mark} {words}{f': {where}' if where else ''}")
        return report.readiness, tuple(lines)

    def can_save(self) -> str | None:
        """Why Save is off, or None."""
        state = self._state
        if state.workspace_id is None:
            return NO_WORKSPACE
        if state.table_id is None:
            return NO_TABLE
        if not state.object_name:
            return "Pick a target object."
        if state.operation is Operation.UPSERT and not state.external_id:
            return "Pick the external ID field that upsert matches on."
        if not any(r.target for r in state.rows):
            return "Map at least one column first."
        waiting = sum(1 for r in state.rows if r.target and r.reason in _REASONS)
        if waiting:
            fields = "field" if waiting == 1 else "fields"
            return f"Accept or change the {waiting} suggested {fields} first."
        return None

    def save_label(self) -> str:
        state = self._state
        if state.version is None:
            return "Save mapping v1" if not self._saved_versions() else "Save mapping"
        return f"Save mapping v{state.version + 1}" if state.dirty else f"Saved v{state.version}"

    def _saved_versions(self) -> list[MappingVersion]:
        state = self._state
        if state.workspace_id is None:
            return []
        try:
            return self._mappings.mappings(state.workspace_id, active_client=state.client_id)
        except DataLoaderError:
            return []

    def save(self) -> str:
        """Save a new version; returns the words for the status line."""
        reason = self.can_save()
        if reason is not None:
            raise DataLoaderError(reason)
        state = self._state
        assert state.workspace_id is not None  # noqa: S101 - can_save checked it
        try:
            mapping = self.mapping()
        except ValueError as error:
            raise DataLoaderError(_first_line(error)) from error
        saved = self._mappings.save(state.workspace_id, mapping, active_client=state.client_id)
        unchanged = saved.version == state.version
        state.version, state.dirty = saved.version, False
        if unchanged:
            return f"No changes since mapping v{saved.version}."
        return f"Saved mapping v{saved.version}."

    def status(self) -> str:
        state = self._state
        if state.version is None:
            return "Mapping not saved yet" if state.rows else ""
        return (
            f"Mapping v{state.version + 1} unsaved" if state.dirty else f"Mapping v{state.version}"
        )

    def saved(self) -> list[tuple[str, str]]:
        """(mapping ID, label) of the saved mappings, for Open."""
        return [
            (v.mapping_id, f"{v.mapping_id} · v{v.version} · {v.entries} fields")
            for v in self._saved_versions()
        ]

    def open_saved(self, mapping_id: str) -> str:
        """Load the newest version of a saved mapping into the grid."""
        state = self._state
        if state.workspace_id is None:
            raise DataLoaderError(NO_WORKSPACE)
        record, mapping = self._mappings.load(
            state.workspace_id, mapping_id, active_client=state.client_id
        )
        state.object_name, state.operation = mapping.object, mapping.operation
        state.external_id = mapping.external_id_field
        self._describe()
        self._apply(mapping)
        state.version, state.dirty = record.version, False
        return f"Opened {mapping_id} v{record.version}."

    def _apply(self, mapping: Mapping) -> int:
        by_source = {e.source: e.target for e in mapping.fields if e.source}
        state = self._state
        matched = 0
        for row in state.rows:
            target = by_source.get(row.source)
            row.target, row.reason, row.score = target, "", None
            row.note = "From file" if target else ""
            matched += target is not None
        return matched

    # -- imports ---------------------------------------------------------------------------

    def import_file(self, path: str) -> str:
        """Read a Data Loader ``.sdl`` file or an Excel mapping sheet into the grid, unsaved."""
        state = self._state
        if not state.object_name:
            raise DataLoaderError("Pick the target object before importing a mapping.")
        ext = state.external_id if state.operation is Operation.UPSERT else None
        source = Path(path)
        if source.suffix.lower() == ".sdl":
            done = self._mappings.import_sdl(
                source.read_bytes(),
                mapping_id=self.mapping_id,
                object_name=state.object_name,
                operation=state.operation,
                external_id_field=ext,
                describe=state.describe,
            )
        else:
            done = self._mappings.import_sheet(
                source,
                mapping_id=self.mapping_id,
                object_name=state.object_name,
                operation=state.operation,
                external_id_field=ext,
            )
        if done.mapping is None:
            return f"Nothing could be imported ({len(done.problems)} lines left out)."
        matched = self._apply(done.mapping)
        state.dirty = True
        left = f", {len(done.problems)} lines left out" if done.problems else ""
        return f"Imported {matched} mapped columns{left}. Review, then save."

    # -- words ---------------------------------------------------------------------------

    def banner(self) -> str:
        state = self._state
        if state.workspace_id is None:
            return NO_WORKSPACE
        if state.environment_id is None:
            return NO_ENVIRONMENT
        if state.target is None:
            return (
                f"{state.label}: {state.target_error or 'not signed in yet.'} "
                "Sign in once so its fields can be cached."
            )
        if state.describe_error:
            return f"{state.object_name}: {state.describe_error}"
        if state.describe is not None:
            return f"Mapping to {state.object_name} on {state.label}, from cached metadata."
        return f"Target: {state.label}. Pick an object."


def _facts(info: FieldInfo) -> tuple[tuple[str, str], ...]:
    facts = [("Label", info.label), ("Type", info.type)]
    if info.length:
        facts.append(("Length", f"{info.length:,}"))
    required = info.createable and info.nillable is False and not info.defaulted_on_create
    facts.append(("Required", "Yes" if required else "No"))
    if info.reference_to:
        facts.append(("Points to", ", ".join(info.reference_to)))
    if info.external_id:
        facts.append(("External ID", "Yes"))
    if info.picklist_values:
        facts.append(("Picklist values", f"{len(info.picklist_values):,}"))
    return tuple(facts)


def _first_line(error: Exception) -> str:
    text = str(error).splitlines()[0] if str(error) else type(error).__name__
    return text


__all__ = [
    "NOT_MAPPED",
    "OPERATIONS",
    "REVIEW_NOTE",
    "MapRow",
    "MappingPresenter",
    "MappingsPort",
    "SchemaPort",
    "TablesPort",
    "TargetPort",
    "TargetSession",
    "mapping_id_for",
]
