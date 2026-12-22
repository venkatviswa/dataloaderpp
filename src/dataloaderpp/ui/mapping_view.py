"""The Map page presenter (INT-031, VAL-01, VAL-02, VAL-09, VAL-10, mockup 06, GUI-01).

Qt-free: every word the Map page shows and every rule behind a click lives here. The page
in ``mapping_page.py`` only draws what this presenter holds.

A mapping is built for one table and one target object: a row per source column, with the
target field it fills or "Not mapped". Suggestions are proposals and say so; nothing is
saved until Save, which keeps a new numbered version. The target's metadata comes from the
environment's cache (``TargetPort``). Only Load fields (INT-078) makes a request: it opens
the environment's saved sign-in read-only, fetches what is missing into the cache, then
reads the cache again.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from dataloaderpp.application.mappings import MappingExport
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.lookups import RecordFinder
from dataloaderpp.core.mapping import (
    MAX_MAPPING_BYTES,
    FieldEntry,
    Lookup,
    Mapping,
    MappingReport,
    Operation,
    Readiness,
    SourceColumn,
    Suggestion,
    UserMatchKey,
    parse_mapping,
)
from dataloaderpp.core.mapping_import import MappingImport
from dataloaderpp.core.mapping_versions import MappingVersion
from dataloaderpp.core.preview import TableChoice
from dataloaderpp.core.schema import (
    FieldInfo,
    GlobalDescribe,
    ObjectDescribe,
    SchemaNotCachedError,
)
from dataloaderpp.core.workspace import Workspace
from dataloaderpp.core.xref import ReferenceReader, UserMatchTable, XrefStatus
from dataloaderpp.engines.parent_keys import (
    RECORD_ID,
    ParentKey,
    looks_like_record_ids,
    parent_key_choices,
    reference_header,
    suggest_parent_key,
)
from dataloaderpp.engines.sdl_export import SUFFIXES, ExportFormat, left_out_words
from dataloaderpp.engines.user_match import UserMatchCounts
from dataloaderpp.ui.data_view import table_label

NOT_MAPPED: Final = "Not mapped"
NO_WORKSPACE: Final = "Open a workspace to map one of its tables."
#: INT-117: Export writes a saved version, so the file matches one the workspace keeps.
SAVE_BEFORE_EXPORT: Final = "Save the mapping first: Export writes a saved version."
#: INT-117: Open saved mapping's value for a mapping saved in another workspace.
OTHER_WORKSPACE: Final = "other:"
NO_TABLE: Final = "Pick a table to map."
#: INT-114: the Environment Manager is a page (INT-058), and the Connect card says the same.
NO_ENVIRONMENT: Final = (
    "Connect an org to read its fields. Pick one in the Environment Manager and connect it."
)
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
    "parent_key": "Parent key",
}
#: INT-116, board 24: a lookup row whose column holds keys, not record IDs, and no key yet.
PICK_PARENT: Final = "Pick how"
RECORD_ID_WORDS: Final = "Record ID"
#: A suggested parent key reads as Medium: one External ID whose name fits the column.
PARENT_KEY_SCORE: Final = 0.9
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
    "lookup_not_reference": "Only a lookup field can match its parent by a key",
    "parent_object_invalid": "This lookup can't point at the picked parent object",
}


class MapStatus(StrEnum):
    """A row's status chip (INT-062), from the review's mapping studio."""

    REVIEW = "Review"
    KEY = "Upsert key"
    LOOKUP = "Lookup"
    TRANSLATION = "Translation"
    MAPPED = "Mapped"
    EXCLUDED = "Excluded"


#: Each status's chip tone.
STATUS_TONES: Final = {
    MapStatus.REVIEW: "warning",
    MapStatus.KEY: "info",
    MapStatus.LOOKUP: "info",
    MapStatus.TRANSLATION: "info",
    MapStatus.MAPPED: "success",
    MapStatus.EXCLUDED: "neutral",
}
_KIND_WORDS: Final = {
    MapStatus.REVIEW: (
        "A suggestion from the column's name. Keep it or pick another field: "
        "Save waits until you do."
    ),
    MapStatus.KEY: (
        "Upsert matches existing records on this field: a row whose key is found "
        "updates that record, and the others are inserted."
    ),
    MapStatus.MAPPED: "The column's values fill this field.",
    MapStatus.TRANSLATION: (
        "Each value is a user's email, username or federation ID. Check owners matches it "
        "to one active user in the org, and the load sends that user's ID."
    ),
    MapStatus.EXCLUDED: "This column is left out of the load. Pick a field to map it.",
}


#: A suggestion at or above this score reads as High confidence (INT-062, INT-095).
HIGH_CONFIDENCE: Final = 0.95


def confidence_words(score: float | None) -> str:
    """A suggestion's confidence in words and percent; empty for a row nobody suggested."""
    if score is None:
        return ""
    level = "High" if score >= HIGH_CONFIDENCE else "Medium" if score >= 0.8 else "Low"
    return f"{level} · {round(score * 100)}%"


@dataclass(frozen=True, slots=True)
class InspectorView:
    """What the Map page's inspector shows for the picked row (INT-062)."""

    status: MapStatus
    tone: str
    heading: str
    route: tuple[str, str]
    matched: str
    kind: str


_READINESS_MARK: Final = {
    Readiness.PASS_LOCAL: "✓",
    Readiness.WARNING: "⚠",
    Readiness.UNKNOWN: "?",
    Readiness.BLOCKED: "✗",
}


@dataclass(frozen=True, slots=True)
class TargetField:
    """A field in the Connect view's list (INT-062)."""

    name: str
    label: str
    type: str
    required: bool


class SchemaPort(Protocol):
    def objects(self) -> GlobalDescribe: ...
    def describe(self, object_name: str, *, refresh: bool = False) -> ObjectDescribe: ...
    def age(self, object_name: str) -> timedelta | None: ...


def age_words(age: timedelta | None) -> str:
    """How old a saved copy is, in plain words (INT-096); empty when unknown."""
    if age is None:
        return ""
    seconds = int(age.total_seconds())
    if seconds < 60:
        return "just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return "just now"


@dataclass(frozen=True, slots=True)
class TargetSession:
    """One environment's metadata, and a record finder and a reference reader when signed
    in (the reader lets Check owners read the org's users, INT-118)."""

    schema: SchemaPort
    finder: RecordFinder | None = None
    org_id: str = ""
    references: ReferenceReader | None = None


#: Match owner by, in the picker's order (INT-118): record IDs, or one of the user keys.
OWNER_MATCH_WORDS: Final = ("Record ID", "Email", "Username", "Federation ID")
#: The mapping file's word for each user key in the picker.
OWNER_MATCH_KEYS: Final = {
    "Email": "email",
    "Username": "username",
    "Federation ID": "federation_id",
}
_OWNER_KEY_WORDS: Final = {key: words for words, key in OWNER_MATCH_KEYS.items()}
_OWNER_FIELD: Final = {
    "email": "Email",
    "username": "Username",
    "federation_id": "FederationIdentifier",
}
_OWNER_PLURAL: Final = {
    "email": "emails",
    "username": "usernames",
    "federation_id": "federation IDs",
}
_UNMATCHED_WORDS: Final = {
    XrefStatus.AMBIGUOUS: "Matches 2+ users",
    XrefStatus.INACTIVE: "Only an inactive user",
    XrefStatus.MISSING: "No user found",
}
#: For values that don't match: Block, or a default user or queue (DEC-12, board 06).
DEFAULT_OWNER_KINDS: Final = ("block", "user", "queue")
DEFAULT_OWNER_WORDS: Final = {
    "block": "Block those rows in Validate",
    "user": "Use this user (username)",
    "queue": "Use this queue (API name)",
}
_OWNER_KEY_TEXT: Final = re.compile(r"^\S{1,255}$")
NEEDS_OWNER_MATCH: Final = "Pick Match owner by first: Email, Username or Federation ID."
OWNER_HINT: Final = (
    "Check owners reads the org's users, read-only, and counts how each value matches."
)


@dataclass(frozen=True, slots=True)
class OwnerView:
    """The inspector's owner translation for a row (board 06): the counts after Check
    owners, the chip, when the user list was read and whether rows will block."""

    heading: str
    lines: tuple[tuple[str, str], ...] = ()
    chip: str = ""
    checked: str = ""
    hint: str = ""
    unresolved: int = 0
    blocks: bool = False


@dataclass(frozen=True, slots=True)
class _OwnerCheck:
    table: UserMatchTable
    counts: UserMatchCounts
    unmatched: tuple[tuple[str, XrefStatus | None, int], ...]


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
    def samples(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> dict[str, tuple[str, ...]]: ...
    def suggest(
        self,
        columns: Sequence[SourceColumn],
        describe: ObjectDescribe,
        operation: Operation,
        samples: dict[str, tuple[str, ...]] | None = None,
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
    def client_mappings(
        self, workspace_id: str, *, active_client: str | None
    ) -> list[tuple[Workspace, MappingVersion]]: ...
    def export(
        self,
        workspace_id: str,
        mapping_id: str,
        version: int | None,
        fmt: ExportFormat,
        *,
        active_client: str | None,
        describe: ObjectDescribe | None = None,
    ) -> MappingExport: ...
    def write_export(self, path: Path, text: str, *, replace: bool = False) -> None: ...
    def check_owners(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping: Mapping,
        target: str,
        reader: ReferenceReader,
        *,
        org_id: str,
        active_client: str | None,
    ) -> UserMatchTable: ...
    def tables_for(
        self,
        workspace_id: str,
        mapping: Mapping,
        *,
        active_client: str | None,
        org_id: str | None = None,
    ) -> dict[str, UserMatchTable]: ...
    def owner_counts(
        self,
        workspace_id: str,
        artifact_id: str,
        column: str,
        table: UserMatchTable,
        *,
        active_client: str | None,
    ) -> tuple[UserMatchCounts, tuple[tuple[str, XrefStatus | None, int], ...]]: ...


class TablesPort(Protocol):
    def tables(
        self, workspace_id: str, *, active_client: str | None
    ) -> tuple[TableChoice, ...]: ...


@dataclass(frozen=True, slots=True)
class ExportDraft:
    """An export ready to write (INT-117): the file's text and, for an ``.sdl`` file, one
    sentence for each thing it leaves out, to show before writing."""

    format: ExportFormat
    version: int
    text: str
    left_out_words: tuple[str, ...] = ()
    guessed: tuple[str, ...] = ()


@dataclass(slots=True)
class MapRow:
    """One source column: the field it fills, how it got there and a note."""

    source: str
    target: str | None = None
    reason: str = ""
    score: float | None = None
    note: str = ""
    #: INT-116: the parent key a lookup column holds; None means record IDs.
    lookup: Lookup | None = None
    #: True once Match parent by was chosen for this row, Record ID included (INT-116).
    parent_picked: bool = False
    #: INT-118: the user key an owner column holds; None means record IDs.
    match_user_by: UserMatchKey | None = None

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
    #: The object's fields were never fetched to this computer (INT-078).
    fields_missing: bool = False
    rows: list[MapRow] = field(default_factory=list)
    version: int | None = None
    dirty: bool = False
    #: A few values per column, read once per table for the parent-key checks (INT-116).
    samples: dict[str, tuple[str, ...]] | None = None
    #: Parents' describes read from the cache, None where the cache has none (INT-116).
    parents: dict[str, ObjectDescribe | None] = field(default_factory=dict)
    #: INT-118: the plan's default owner, ``user:<username>`` or ``queue:<name>``.
    default_owner: str | None = None
    #: INT-118: owner checks by (table, field, column, key, default owner); None = none saved.
    owners: dict[tuple[str, str, str, str, str], _OwnerCheck | None] = field(default_factory=dict)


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
        # INT-108: the same environment with no binding yet is read again, so a sign-in on
        # the Environment Manager shows here without picking another environment first.
        if environment_id == state.environment_id and not self.needs_org:
            state.label = label
            return
        state.environment_id, state.label = environment_id, label
        state.target, state.target_error = None, None
        # Owner counts belong to the org that was checked, so another org reads its own.
        state.parents, state.owners = {}, {}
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
    def needs_org(self) -> bool:
        """Whether Map has no connected org to read fields from (INT-108): no environment
        picked, or one never bound. A bound one with nothing saved yet is connected; Load
        fields fetches what it lacks."""
        state = self._state
        return state.environment_id is None or (state.target is None and not state.target_error)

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

    def pick_newest_table(self) -> str | None:
        """With no table chosen, choose the workspace's newest (the prepared table after
        Replay all, otherwise the imported one), so Map never opens on an empty box
        (INT-094). Returns an error's words, or None."""
        if self._state.table_id is not None:
            return None
        found = self.tables()
        return self.choose_table(found[0][0]) if found else None

    def choose_table(self, artifact_id: str | None) -> str | None:
        """Read the table's columns; every column starts as not mapped. Returns an error's
        words, or None."""
        state = self._state
        state.table_id, state.columns, state.rows = artifact_id, (), []
        state.version, state.dirty, state.samples = None, False, None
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
        changed = object_name.strip().casefold() != state.object_name.casefold()
        state.object_name, state.operation = object_name.strip(), op
        if op is not Operation.UPSERT or changed:
            # Another object's match key is not this object's: pick it again (review fix).
            state.external_id = None
        state.version, state.dirty = None, bool(state.rows and any(r.target for r in state.rows))
        self._describe()

    def _describe(self) -> None:
        state = self._state
        state.describe, state.describe_error, state.fields_missing = None, None, False
        if not state.object_name or state.target is None:
            return
        try:
            state.describe = state.target.schema.describe(state.object_name)
        except SchemaNotCachedError:
            state.fields_missing = True
        except DataLoaderError as error:
            state.describe_error = str(error)

    # -- loading fields (INT-078) ---------------------------------------------------------

    def _objects_saved(self) -> bool:
        target = self._state.target
        if target is None:
            return False
        try:
            target.schema.objects()
        except DataLoaderError:
            return False
        return True

    def can_load_fields(self) -> str | None:
        """None when Load fields has something to fetch; otherwise why it is off."""
        state = self._state
        if state.environment_id is None:
            return NO_ENVIRONMENT
        if state.target is None or not self._objects_saved():
            return None
        if not state.object_name:
            return "Pick an object to load its fields."
        return None

    @property
    def fields_saved(self) -> bool:
        """Whether the picked object's fields are saved, so Load fields refreshes them."""
        return self._state.describe is not None

    def fields_age_words(self) -> str:
        """How old the picked object's saved fields are (INT-096); empty when unknown."""
        state = self._state
        if state.target is None or state.describe is None or not state.object_name:
            return ""
        try:
            return age_words(state.target.schema.age(state.object_name))
        except DataLoaderError:
            return ""

    def load_fields(self) -> str:
        """Fetch the object list and the picked object's fields, read-only, through the
        environment's saved sign-in (checked against its binding), then read the cache
        again. Blocking, so the page calls it off the window's thread. A failure leaves the
        page as it was."""
        state = self._state
        environment_id, label, object_name = state.environment_id, state.label, state.object_name
        if environment_id is None:
            raise DataLoaderError(NO_ENVIRONMENT)
        session = self._target(environment_id, True)
        if session is None:
            raise DataLoaderError(_unbound(label))
        listed = None
        if not self._objects_saved():
            described = session.schema.objects().objects
            listed = sum(1 for o in described if o.createable or o.updateable)
        before = state.describe
        if before is not None and object_name:
            return self._refreshed(session, before, label)
        fields = len(session.schema.describe(object_name).fields) if object_name else None
        state.target, state.target_error = self._target(environment_id, False), None
        self._describe()
        parts = []
        if listed is not None:
            parts.append(f"{listed:,} objects")
        if fields is not None:
            parts.append(f"{object_name}'s {fields:,} fields")
        loaded = " and ".join(parts) if parts else "nothing new"
        pick = " Pick an object." if not object_name else ""
        return f"Loaded {loaded} from {label}.{pick}"

    def _refreshed(self, session: TargetSession, before: ObjectDescribe, label: str) -> str:
        """INT-096: fetch saved fields again and name the new ones. The mapping's rows
        are left as they are, so every link stays."""
        state = self._state
        known = {f.name.lower() for f in before.fields}
        fresh = session.schema.describe(state.object_name, refresh=True)
        new = [f.name for f in fresh.fields if f.name.lower() not in known]
        environment_id = state.environment_id
        if environment_id is not None:
            state.target, state.target_error = self._target(environment_id, False), None
        self._describe()
        if not new:
            found = "No new fields."
        else:
            shown = ", ".join(new[:3])
            more = f" and {len(new) - 3} more" if len(new) > 3 else ""
            found = f"{len(new)} new: {shown}{more}."
        count = len(fresh.fields)
        return f"Refreshed {state.object_name}'s {count:,} fields from {label}. {found}"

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

    @property
    def unsaved(self) -> bool:
        """True while the mapping on screen has changes no saved version holds (INT-086)."""
        return self._state.dirty

    def to_review(self) -> int:
        """How many columns still carry a suggestion to review, as the summary counts them."""
        return sum(self._status_of(r) is MapStatus.REVIEW for r in self._state.rows)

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
        samples = self._samples() or None
        found = self._mappings.suggest(
            [SourceColumn(name=r.source) for r in state.rows],
            state.describe,
            state.operation,
            samples,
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
        added += self._suggest_parent_keys()
        state.dirty = state.dirty or added > 0
        if not added:
            return "No new suggestions."
        return (
            f"{added} suggestion{'s' if added != 1 else ''} added. Review each one before saving."
        )

    def set_target(self, source: str, target: str | None) -> None:
        """Map ``source``'s first link to ``target`` (None or "Not mapped" to leave it out)."""
        index = self.row_index(source)
        if index is not None:
            self.set_row_target(index, target)

    # -- links: one column to one or more fields (INT-062) ---------------------------------

    def row_index(self, source: str, target: str | None = None) -> int | None:
        """The grid row of ``source``'s link to ``target``, or of its first row."""
        for index, row in enumerate(self._state.rows):
            if row.source == source and (target is None or row.target == target):
                return index
        return None

    def links(self) -> tuple[tuple[str, str], ...]:
        """Every (column, field) link, in grid order."""
        return tuple((r.source, r.target) for r in self._state.rows if r.target)

    def targets_of(self, source: str) -> tuple[str, ...]:
        """The fields a column fills, in grid order."""
        return tuple(r.target for r in self._state.rows if r.source == source and r.target)

    def source_of(self, target: str) -> str | None:
        """The column that fills ``target``, if any: a field takes one column."""
        return next((r.source for r in self._state.rows if r.target == target), None)

    def _drop_row(self, index: int) -> None:
        """Remove the link in row ``index``; a column's last row stays, as not mapped."""
        rows = self._state.rows
        row = rows[index]
        if sum(1 for r in rows if r.source == row.source) > 1:
            del rows[index]
        else:
            row.target, row.reason, row.score, row.note = None, "", None, ""
            row.lookup, row.parent_picked, row.match_user_by = None, False, None
        self._state.dirty = True

    def set_row_target(self, index: int, target: str | None) -> None:
        """Point grid row ``index`` at ``target``; a field already filled by another row
        moves here, and "Not mapped" removes this link."""
        rows = self._state.rows
        if not 0 <= index < len(rows):
            return
        chosen = None if target in (None, "", NOT_MAPPED) else target
        row = rows[index]
        if row.target == chosen:
            return
        if chosen is None:
            self._drop_row(index)
            return
        taken = self.row_index_of_target(chosen)
        if taken is not None:
            self._drop_row(taken)
        row.target, row.reason, row.score, row.note = chosen, "", None, ""
        row.lookup, row.parent_picked, row.match_user_by = None, False, None
        self._state.dirty = True

    def row_index_of_target(self, target: str) -> int | None:
        return next((i for i, r in enumerate(self._state.rows) if r.target == target), None)

    def link(self, source: str, target: str) -> str:
        """Add a link from ``source`` to ``target`` (a drag in the Connect view). A field
        takes one column, so a field filled by another column moves to this one; a column
        can fill several fields. Returns the words for the status line."""
        if target in ("", NOT_MAPPED) or target not in self.target_choices():
            return f"{target} isn't a field this operation can fill."
        rows = self._state.rows
        first = self.row_index(source)
        if first is None:
            return f"{source} isn't a column of this table."
        if self.row_index(source, target) is not None:
            return f"{source} already fills {target}."
        moved_from = self.source_of(target)
        taken = self.row_index_of_target(target)
        if taken is not None:
            self._drop_row(taken)
        mine = [i for i, r in enumerate(rows) if r.source == source]
        if len(mine) == 1 and rows[mine[0]].target is None:
            row = rows[mine[0]]
            row.target, row.reason, row.score, row.note = target, "", None, ""
            row.lookup, row.parent_picked, row.match_user_by = None, False, None
        else:
            rows.insert(mine[-1] + 1, MapRow(source, target))
        self._state.dirty = True
        if moved_from is not None and moved_from != source:
            return f"{target} now comes from {source} instead of {moved_from}."
        count = len(self.targets_of(source))
        if count > 1:
            return f"{source} now fills {count} fields."
        return f"{source} fills {target}."

    def unlink(self, source: str, target: str) -> str:
        """Remove the link from ``source`` to ``target``."""
        index = self.row_index(source, target)
        if index is None:
            return ""
        self._drop_row(index)
        return f"{source} no longer fills {target}."

    def accept_row(self, index: int) -> None:
        """Keep the suggestion in grid row ``index`` as reviewed."""
        rows = self._state.rows
        if 0 <= index < len(rows) and rows[index].target:
            rows[index].reason, rows[index].score, rows[index].note = "", None, "Reviewed"
            self._state.dirty = True

    def accept(self, source: str) -> None:
        """Keep a suggestion as reviewed."""
        for row in self._state.rows:
            if row.source == source and row.target:
                row.reason, row.score, row.note = "", None, "Reviewed"
                self._state.dirty = True

    def suggestion_counts(self) -> tuple[int, int]:
        """(waiting, High) suggestions not reviewed yet; High is 95% or more (INT-095)."""
        waiting = [r for r in self._state.rows if r.target and r.reason in _REASONS]
        high = sum(1 for r in waiting if r.score is not None and r.score >= HIGH_CONFIDENCE)
        return len(waiting), high

    def keep_suggestions(self, *, high_only: bool = False) -> str:
        """Keep every waiting suggestion, or only the High ones, as reviewed (INT-095).
        Nothing is saved: Save stays the user's press. Returns the status line's words."""
        kept = 0
        for row in self._state.rows:
            if not row.target or row.reason not in _REASONS:
                continue
            if high_only and (row.score is None or row.score < HIGH_CONFIDENCE):
                continue
            row.reason, row.score, row.note = "", None, "Reviewed"
            kept += 1
        if not kept:
            return "No suggestions wait for review."
        self._state.dirty = True
        which = "high-confidence suggestion" if high_only else "suggestion"
        left = self.to_review()
        tail = (
            f" {left} still {'waits' if left == 1 else 'wait'} for review."
            if left
            else " Save the mapping when it looks right."
        )
        return f"Kept {kept} {which}{'' if kept == 1 else 's'}.{tail}"

    # -- parent keys (INT-116, boards 24 and 25) --------------------------------------------

    def _samples(self) -> dict[str, tuple[str, ...]]:
        """A few values per column, read once per table; empty when they can't be read."""
        state = self._state
        if state.samples is None:
            state.samples = {}
            if state.workspace_id is not None and state.table_id is not None:
                try:
                    state.samples = dict(
                        self._mappings.samples(
                            state.workspace_id, state.table_id, active_client=state.client_id
                        )
                    )
                except DataLoaderError:
                    state.samples = {}
        return state.samples

    def _parent(self, name: str) -> ObjectDescribe | None:
        """A parent object's cached describe, or None when the cache has none."""
        state = self._state
        key = name.lower()
        if key not in state.parents:
            found: ObjectDescribe | None = None
            if state.target is not None:
                try:
                    found = state.target.schema.describe(name)
                except SchemaNotCachedError, DataLoaderError:
                    found = None
            state.parents[key] = found
        return state.parents[key]

    def _reference_at(self, index: int) -> FieldInfo | None:
        rows = self._state.rows
        if not 0 <= index < len(rows) or rows[index].target is None:
            return None
        info = self._field(rows[index].target or "")
        return info if info is not None and info.type == "reference" else None

    def is_lookup_at(self, index: int) -> bool:
        """True when grid row ``index`` fills a lookup field, so Match parent by applies."""
        return self._reference_at(index) is not None

    def parent_objects_at(self, index: int) -> tuple[str, ...]:
        """The objects row ``index``'s lookup can point at; more than one is polymorphic."""
        info = self._reference_at(index)
        return tuple(info.reference_to) if info is not None else ()

    def parent_key_choices_at(self, index: int, parent: str | None = None) -> tuple[ParentKey, ...]:
        """Record ID, then the parent's External IDs, then its other ID lookup fields. With
        no ``parent``, the row's picked object or the lookup's first one is used."""
        objects = self.parent_objects_at(index)
        if not objects:
            return ()
        row = self._state.rows[index]
        chosen = parent or (row.lookup.object if row.lookup else objects[0])
        described = self._parent(chosen)
        if described is None:
            return (ParentKey(chosen, RECORD_ID, RECORD_ID_WORDS, "id", unique=True),)
        return parent_key_choices(described)

    def parent_object_at(self, index: int) -> str | None:
        """The parent object row ``index`` matches against: the picked one, or the first."""
        objects = self.parent_objects_at(index)
        if not objects:
            return None
        lookup = self._state.rows[index].lookup
        return lookup.object if lookup is not None else objects[0]

    def parent_key_at(self, index: int) -> str:
        """The field row ``index`` matches its parent by: "Id" for Record ID."""
        lookup = self._state.rows[index].lookup if self.is_lookup_at(index) else None
        return lookup.field if lookup is not None else RECORD_ID

    def parent_hint_at(self, index: int) -> str:
        """The line under the Match parent by picker (board 24 and 25)."""
        parent = self.parent_object_at(index)
        if parent is None:
            return ""
        if self._parent(parent) is None:
            return f"Load {parent}'s fields to list its keys; Record ID works without them."
        words = f"Only External ID and ID-lookup fields on {parent} are listed."
        advised = next((c for c in self.parent_key_choices_at(index, parent) if c.advised), None)
        if advised is not None:
            words = f"Advisor suggests {advised.label}. {words}"
        if len(self.parent_objects_at(index)) > 1:
            words = f"One column can point to one object type. {words}"
        return words

    def set_parent_key(self, index: int, parent: str, key: str) -> None:
        """Match row ``index``'s parent by ``key`` on ``parent``; "Id" means record IDs."""
        if self._reference_at(index) is None:
            return
        row = self._state.rows[index]
        lookup = None if key.lower() == RECORD_ID.lower() else Lookup(object=parent, field=key)
        if lookup != row.lookup or not row.parent_picked or row.match_user_by is not None:
            row.lookup, row.parent_picked, row.match_user_by = lookup, True, None
            self._state.dirty = True

    def _needs_parent_pick(self, index: int) -> bool:
        row = self._state.rows[index]
        if row.lookup is not None or row.parent_picked or self._reference_at(index) is None:
            return False
        return looks_like_record_ids(self._samples().get(row.source, ())) is False

    def parent_words_at(self, index: int) -> str:
        """What the Match parent by column shows: "Record ID", "<key label> (<Object>)",
        "Pick how" for keys that still need a pick, or "" for a row that isn't a lookup."""
        if self._reference_at(index) is None:
            return ""
        lookup = self._state.rows[index].lookup
        matched = self._state.rows[index].match_user_by
        if matched is not None:
            return f"{_OWNER_KEY_WORDS[matched]} (User)"
        if lookup is None:
            return PICK_PARENT if self._needs_parent_pick(index) else RECORD_ID_WORDS
        choices = self.parent_key_choices_at(index, lookup.object)
        label = next((c.label for c in choices if c.field == lookup.field), lookup.field)
        return f"{label} ({lookup.object})"

    def sent_header_at(self, index: int) -> str:
        """The column header the Bulk file gets for row ``index``, as board 24 shows it."""
        info = self._reference_at(index)
        row = self._state.rows[index] if 0 <= index < len(self._state.rows) else None
        if row is None or row.target is None:
            return ""
        if info is None or row.lookup is None:
            return row.target
        return reference_header(info, row.lookup)

    def parents_to_pick(self) -> int:
        """Lookup rows whose values look like keys and still have no Match parent by."""
        return sum(self._needs_parent_pick(i) for i in range(len(self._state.rows)))

    def _suggest_parent_keys(self) -> int:
        """Suggest a parent key on lookup rows that have none (Auto-suggest, INT-116)."""
        added = 0
        for index, row in enumerate(self._state.rows):
            info = self._reference_at(index)
            if info is None or row.lookup is not None or info.polymorphic:
                continue
            if looks_like_record_ids(self._samples().get(row.source, ())) is True:
                continue
            parents = {
                name.lower(): described
                for name in info.reference_to
                if (described := self._parent(name)) is not None
            }
            lookup = suggest_parent_key(row.source, info, parents)
            if lookup is None:
                continue
            row.lookup = lookup
            row.reason, row.score, row.note = "parent_key", PARENT_KEY_SCORE, "Suggested: review it"
            added += 1
        return added

    # -- owners matched by email, username or federation ID (INT-118, board 06) ------------

    def is_owner_at(self, index: int) -> bool:
        """True when grid row ``index`` fills a lookup that can point at users, so Match
        owner by applies."""
        info = self._reference_at(index)
        return info is not None and any(name == "User" for name in info.reference_to)

    def owner_match_at(self, index: int) -> UserMatchKey | None:
        """The user key row ``index``'s values hold, or None for record IDs."""
        rows = self._state.rows
        return rows[index].match_user_by if self.is_owner_at(index) else None

    def set_owner_match(self, index: int, key: UserMatchKey | None) -> None:
        """Match row ``index``'s owners by ``key`` ("email", "username", "federation_id"),
        or by record ID with None."""
        if not self.is_owner_at(index):
            return
        row = self._state.rows[index]
        if row.match_user_by != key or row.lookup is not None or not row.parent_picked:
            row.match_user_by, row.lookup, row.parent_picked = key, None, True
            self._state.dirty = True

    def default_owner_choice(self) -> tuple[str, str]:
        """("block", "") or ("user" | "queue", the username or queue API name)."""
        value = self._state.default_owner
        if value is None:
            return "block", ""
        kind, _, key = value.partition(":")
        return kind, key

    def set_default_owner(self, kind: str, key: str) -> None:
        """What happens to owners that don't match one active user: "block" leaves those
        rows blocked in Validate; "user" or "queue" sends them to that owner (DEC-12)."""
        if kind not in DEFAULT_OWNER_KINDS:
            raise DataLoaderError("Pick Block, a default user or a default queue.")
        value = None
        if kind != "block":
            key = key.strip()
            if not _OWNER_KEY_TEXT.fullmatch(key):
                raise DataLoaderError(
                    "Type the default owner's username or queue name, with no spaces."
                )
            value = f"{kind}:{key}"
        if value != self._state.default_owner:
            self._state.default_owner = value
            self._state.dirty = True

    def _owner_key(self, row: MapRow) -> tuple[str, str, str, str, str]:
        state = self._state
        return (
            state.table_id or "",
            (row.target or "").lower(),
            row.source,
            row.match_user_by or "",
            state.default_owner or "",
        )

    def _owner_check(self, index: int) -> _OwnerCheck | None:
        """The saved check for row ``index``'s column, key and default owner, read once."""
        state = self._state
        row = state.rows[index]
        if row.match_user_by is None or state.workspace_id is None or state.table_id is None:
            return None
        key = self._owner_key(row)
        if key not in state.owners:
            found: _OwnerCheck | None = None
            try:
                tables = self._mappings.tables_for(
                    state.workspace_id,
                    self.mapping(),
                    active_client=state.client_id,
                    org_id=(state.target.org_id if state.target else "") or None,
                )
                table = tables.get(key[1])
                if table is not None:
                    found = self._counted(table, row.source)
            except DataLoaderError:
                found = None
            state.owners[key] = found
        return state.owners[key]

    def _counted(self, table: UserMatchTable, column: str) -> _OwnerCheck:
        state = self._state
        counts, unmatched = self._mappings.owner_counts(
            state.workspace_id or "",
            state.table_id or "",
            column,
            table,
            active_client=state.client_id,
        )
        return _OwnerCheck(table=table, counts=counts, unmatched=unmatched)

    def check_owners_at(self, index: int) -> str:
        """Read the org's users that have row ``index``'s values, read-only, through the
        environment's saved sign-in, and save the match in the workspace. Blocking, so the
        page calls it off the window's thread."""
        state = self._state
        if not 0 <= index < len(state.rows) or self.owner_match_at(index) is None:
            raise DataLoaderError(NEEDS_OWNER_MATCH)
        if state.workspace_id is None:
            raise DataLoaderError(NO_WORKSPACE)
        if state.table_id is None:
            raise DataLoaderError(NO_TABLE)
        if state.environment_id is None:
            raise DataLoaderError(NO_ENVIRONMENT)
        session = self._target(state.environment_id, True)
        if session is None:
            raise DataLoaderError(_unbound(state.label))
        if session.references is None or not session.org_id:
            raise DataLoaderError(
                f"Sign in to {state.label} to check owners: it reads the org's users."
            )
        row = state.rows[index]
        table = self._mappings.check_owners(
            state.workspace_id,
            state.table_id,
            self.mapping(),
            row.target or "",
            session.references,
            org_id=session.org_id,
            active_client=state.client_id,
        )
        checked = self._counted(table, row.source)
        state.owners[self._owner_key(row)] = checked
        matched = sum(e.status is XrefStatus.MATCHED for e in table.entries)
        plural = _OWNER_PLURAL[row.match_user_by or "email"]
        return (
            f"Matched {matched:,} of {len(table.entries):,} owners' {plural} to one active "
            f"user in {state.label}."
        )

    def owner_view_at(self, index: int) -> OwnerView | None:
        """The inspector's owner translation for row ``index``, or None when the row doesn't
        match owners by a user key."""
        key = self.owner_match_at(index) if 0 <= index < len(self._state.rows) else None
        if key is None:
            return None
        heading = f"Translation: User.{_OWNER_FIELD[key]}"
        checked = self._owner_check(index)
        if checked is None:
            return OwnerView(heading=heading, hint=OWNER_HINT)
        counts, table = checked.counts, checked.table
        lines = [("Matched one user", _plural(counts.matched_rows, "row"))]
        if counts.ambiguous_keys:
            lines.append(("Matched 2+ users", _plural(counts.ambiguous_keys, "value")))
        if counts.inactive_keys:
            lines.append(("No active user", _plural(counts.inactive_keys, "value")))
        if counts.missing_keys:
            lines.append(("No user found", _plural(counts.missing_keys, "value")))
        if counts.defaulted_rows:
            kind = "queue" if (table.default_owner or "").startswith("queue:") else "user"
            lines.append((f"Go to the default {kind}", _plural(counts.defaulted_rows, "row")))
        chip = ", ".join(
            f"{number:,} {words}"
            for number, words in (
                (counts.ambiguous_keys, "ambiguous"),
                (counts.inactive_keys, "inactive"),
                (counts.missing_keys, "not found"),
            )
            if number
        )
        unresolved = 0 if table.default_owner_id else counts.unmatched_keys
        read_at = table.built_at.astimezone().strftime("%I:%M %p").lstrip("0")
        return OwnerView(
            heading=heading,
            lines=tuple(lines),
            chip=chip,
            checked=(
                f"User list read from {self._state.label} at {read_at}. "
                "Rows that still don't resolve are blocked in Validate."
            ),
            unresolved=unresolved,
            blocks=unresolved > 0,
        )

    def unmatched_at(self, index: int) -> tuple[tuple[str, str, int], ...]:
        """The values of row ``index`` that didn't match one active user: the value as the
        file has it (trimmed, in lower case), why, and how many rows hold it."""
        if self.owner_match_at(index) is None:
            return ()
        checked = self._owner_check(index)
        if checked is None:
            return ()
        return tuple(
            (
                value,
                _UNMATCHED_WORDS.get(status, "Not in the user list")
                if status
                else "Not in the user list",
                rows,
            )
            for value, status, rows in checked.unmatched
        )

    def owners_to_resolve(self) -> int:
        """Owner values, over every checked owner row, that will block in Validate."""
        total = 0
        for index in range(len(self._state.rows)):
            view = self.owner_view_at(index)
            if view is not None:
                total += view.unresolved
        return total

    # -- statuses and summary (INT-062) ----------------------------------------------------

    def _row(self, source: str) -> MapRow | None:
        return next((r for r in self._state.rows if r.source == source), None)

    def _status_of(self, row: MapRow) -> MapStatus:
        state = self._state
        if row.target is None:
            return MapStatus.EXCLUDED
        if row.reason in _REASONS:
            return MapStatus.REVIEW
        if state.operation is Operation.UPSERT and row.target == state.external_id:
            return MapStatus.KEY
        if row.match_user_by is not None:
            return MapStatus.TRANSLATION
        info = self._field(row.target)
        if info is not None and info.type == "reference":
            return MapStatus.LOOKUP
        return MapStatus.MAPPED

    def _field(self, name: str) -> FieldInfo | None:
        described = self._state.describe
        if described is None:
            return None
        return next((f for f in described.fields if f.name == name), None)

    def row_status(self, source: str) -> MapStatus:
        """The status chip of a source column; Excluded for a column not in the table."""
        row = self._row(source)
        return MapStatus.EXCLUDED if row is None else self._status_of(row)

    def required_missing(self) -> tuple[str, ...]:
        """Fields the operation needs that no column fills; empty without metadata."""
        mapped = {r.target for r in self._state.rows if r.target}
        return tuple(name for name in self.required_fields() if name not in mapped)

    def target_fields(self) -> tuple[TargetField, ...]:
        """The Connect view's field list: every field this operation can fill, with its
        label, type and whether the operation needs it."""
        described = self._state.describe
        if described is None:
            return ()
        needed = set(self.required_fields())
        by_name = {f.name: f for f in described.fields}
        return tuple(
            TargetField(
                name=name,
                label=by_name[name].label,
                type=by_name[name].type,
                required=name in needed,
            )
            for name in self.target_choices()
            if name in by_name
        )

    def required_fields(self) -> tuple[str, ...]:
        """Fields the operation needs a column for; empty without metadata."""
        state = self._state
        described = state.describe
        if described is None:
            return ()
        if state.operation in (Operation.UPDATE, Operation.DELETE):
            needed = ["Id"]
        else:
            needed = [
                f.name
                for f in described.fields
                if f.name != "Id"
                and f.createable
                and f.nillable is False
                and not f.defaulted_on_create
            ]
            key = state.external_id
            if state.operation is Operation.UPSERT and key and key not in needed:
                needed.append(key)
        return tuple(needed)

    def summary(self) -> str:
        """The completion line above the grid: mapped, to review, excluded, required."""
        statuses = [self._status_of(r) for r in self._state.rows]
        review = statuses.count(MapStatus.REVIEW)
        excluded = statuses.count(MapStatus.EXCLUDED)
        mapped = len(statuses) - review - excluded
        parts = [f"{mapped} mapped", f"{review} to review", f"{excluded} excluded"]
        if self._state.describe is not None:
            missing = self.required_missing()
            if not missing:
                parts.append("All required fields covered")
            elif len(missing) == 1:
                parts.append(f"{missing[0]} has no column")
            else:
                parts.append(f"{len(missing)} required fields have no column")
        return " · ".join(parts)

    def inspector(self, source: str) -> InspectorView | None:
        """The inspector's words for a column's first row, or None for a column not in the
        table."""
        index = self.row_index(source)
        return None if index is None else self.inspector_at(index)

    def status_at(self, index: int) -> MapStatus:
        """The status chip of grid row ``index``."""
        return self._status_of(self._state.rows[index])

    def inspector_at(self, index: int) -> InspectorView | None:
        """The inspector's words for grid row ``index``, or None past the end."""
        if not 0 <= index < len(self._state.rows):
            return None
        row = self._state.rows[index]
        status = self._status_of(row)
        if row.target is None:
            matched = ""
        elif row.reason in _REASONS:
            matched = f"{_REASONS[row.reason]} · {confidence_words(row.score)}"
        elif row.note in ("Reviewed", "From file"):
            matched = row.note
        else:
            matched = "Chosen by you"
        if status is MapStatus.LOOKUP:
            info = self._field(row.target or "")
            points = ", ".join(info.reference_to) if info and info.reference_to else "a record"
            kind = (
                f"A lookup to {points}. Match parent by says how each value finds its "
                "parent: by record ID, or by a key the parent already has."
            )
        else:
            kind = _KIND_WORDS[status]
        return InspectorView(
            status=status,
            tone=STATUS_TONES[status],
            heading=row.target or row.source,
            route=(row.source, row.target or NOT_MAPPED),
            matched=matched,
            kind=kind,
        )

    # -- details panel ---------------------------------------------------------------------

    def field_facts(self, source: str) -> tuple[str, tuple[tuple[str, str], ...]]:
        """The details panel: a heading and (label, value) facts of the mapped field."""
        index = self.row_index(source)
        return ("Details", ()) if index is None else self.facts_at(index)

    def facts_at(self, index: int) -> tuple[str, tuple[tuple[str, str], ...]]:
        """The details panel for grid row ``index``."""
        rows = self._state.rows
        described = self._state.describe
        if not 0 <= index < len(rows):
            return "Details", ()
        row = rows[index]
        if row.target is None or described is None:
            return row.source, (("Target", NOT_MAPPED),)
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
        fields = [
            FieldEntry(
                target=r.target,
                source=r.source,
                lookup=r.lookup,
                match_user_by=r.match_user_by if r.lookup is None else None,
            )
            for r in state.rows
            if r.target
        ]
        if not fields:
            raise DataLoaderError("Map at least one column first.")
        return Mapping(
            mapping_id=self.mapping_id,
            object=state.object_name,
            operation=state.operation,
            external_id_field=state.external_id if state.operation is Operation.UPSERT else None,
            fields=fields,
            excluded_sources=[r.source for r in state.rows if not r.target],
            default_owner=state.default_owner if any(f.match_user_by for f in fields) else None,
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
            return f"Keep or change the {waiting} suggested {fields} first."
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
        """(value, label) of the saved mappings, for Open: this workspace's first, then the
        client's other workspaces', by workspace name (INT-117)."""
        here = [
            (v.mapping_id, f"{v.mapping_id} · v{v.version} · {v.entries} fields")
            for v in self._saved_versions()
        ]
        return here + [
            (
                f"{OTHER_WORKSPACE}{ws.id}:{v.mapping_id}",
                f"From {ws.display_name}: {v.mapping_id} · v{v.version} · {v.entries} fields",
            )
            for ws, v in self._other_versions()
        ]

    def _other_versions(self) -> list[tuple[Workspace, MappingVersion]]:
        state = self._state
        if state.workspace_id is None:
            return []
        try:
            return self._mappings.client_mappings(state.workspace_id, active_client=state.client_id)
        except DataLoaderError:
            return []

    def open_saved(self, mapping_id: str) -> str:
        """Load the newest version of a saved mapping into the grid. A value from another
        workspace (see ``saved``) opens a copy instead, unsaved here."""
        state = self._state
        if state.workspace_id is None:
            raise DataLoaderError(NO_WORKSPACE)
        if mapping_id.startswith(OTHER_WORKSPACE):
            return self._open_other(mapping_id.removeprefix(OTHER_WORKSPACE))
        record, mapping = self._mappings.load(
            state.workspace_id, mapping_id, active_client=state.client_id
        )
        state.object_name, state.operation = mapping.object, mapping.operation
        state.external_id = mapping.external_id_field
        self._describe()
        self._apply(mapping)
        state.version, state.dirty = record.version, False
        return f"Opened {mapping_id} v{record.version}."

    def _open_other(self, choice: str) -> str:
        workspace_id, _sep, mapping_id = choice.rpartition(":")
        found = next(
            (
                (ws, v)
                for ws, v in self._other_versions()
                if ws.id == workspace_id and v.mapping_id == mapping_id
            ),
            None,
        )
        if found is None:
            raise DataLoaderError("That saved mapping isn't there any more.")
        workspace, version = found
        record, mapping = self._mappings.load(
            workspace.id, mapping_id, version.version, active_client=self._state.client_id
        )
        matched = self._open_copy(mapping)
        total = len({e.source for e in mapping.fields if e.source})
        return (
            f"Copied {mapping_id} v{record.version} from {workspace.display_name} "
            f"({matched} of {total} columns here). Review, then save."
        )

    def _open_copy(self, mapping: Mapping) -> int:
        """Show a mapping from outside this workspace as unsaved changes: its object and
        operation, then its links. Saving makes the next version here (INT-117)."""
        state = self._state
        state.object_name, state.operation = mapping.object, mapping.operation
        state.external_id = mapping.external_id_field
        self._describe()
        matched = self._apply(mapping)
        here = [v.version for v in self._saved_versions() if v.mapping_id == self.mapping_id]
        state.version, state.dirty = (here[-1] if here else None), True
        return matched

    # -- export (INT-117) ------------------------------------------------------------------

    def can_export(self) -> str | None:
        """Why Export mapping is off, or None. It writes the open saved version."""
        state = self._state
        if state.workspace_id is None:
            return NO_WORKSPACE
        if state.version is None or state.dirty:
            return SAVE_BEFORE_EXPORT
        return None

    def default_export_name(self, fmt: ExportFormat) -> str:
        return f"{self.mapping_id}-v{self._state.version or 1}{SUFFIXES[fmt]}"

    def export_draft(self, fmt: ExportFormat) -> ExportDraft:
        """The open version as the text of a mapping file or an ``.sdl`` file; nothing is
        written yet, so the page can show what an ``.sdl`` file leaves out first."""
        reason = self.can_export()
        if reason is not None:
            raise DataLoaderError(reason)
        state = self._state
        assert state.workspace_id is not None  # noqa: S101 - can_export checked it
        done = self._mappings.export(
            state.workspace_id,
            self.mapping_id,
            state.version,
            fmt,
            active_client=state.client_id,
            describe=state.describe,
        )
        words = tuple(left_out_words(item) for item in done.left_out)
        return ExportDraft(fmt, done.version, done.text, words, done.guessed)

    def finish_export(self, path: Path, draft: ExportDraft) -> str:
        """Write the draft where the person chose; their save dialog asked before replacing."""
        self._mappings.write_export(path, draft.text, replace=True)
        return f"Exported mapping v{draft.version} to {path.name}."

    def _apply(self, mapping: Mapping) -> int:
        """Show a mapping's links; a column that fills several fields keeps them all."""
        by_source: dict[str, list[str]] = {}
        lookups: dict[tuple[str, str], Lookup | None] = {}
        users: dict[tuple[str, str], UserMatchKey | None] = {}
        for entry in mapping.fields:
            if entry.source:
                by_source.setdefault(entry.source, []).append(entry.target)
                lookups[(entry.source, entry.target)] = entry.lookup
                users[(entry.source, entry.target)] = entry.match_user_by
        state = self._state
        state.default_owner = mapping.default_owner
        rows: list[MapRow] = []
        matched = 0
        for name in dict.fromkeys(r.source for r in state.rows):
            targets = by_source.get(name, [])
            if not targets:
                rows.append(MapRow(name))
                continue
            matched += 1
            rows.extend(
                MapRow(
                    name,
                    target,
                    note="From file",
                    lookup=lookups.get((name, target)),
                    parent_picked=True,
                    match_user_by=users.get((name, target)),
                )
                for target in targets
            )
        state.rows = rows
        return matched

    # -- imports ---------------------------------------------------------------------------

    def import_file(self, path: str) -> str:
        """Read a Data Loader ``.sdl`` file, an Excel mapping sheet or a mapping file (INT-117)
        into the grid, unsaved. A mapping file brings its own object and operation."""
        state = self._state
        if path.lower().endswith(".json"):
            with Path(path).open("rb") as handle:
                mapping = parse_mapping(handle.read(MAX_MAPPING_BYTES + 1))
            return f"Imported {self._open_copy(mapping)} mapped columns. Review, then save."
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
            if state.target_error:
                return f"{state.label}: {state.target_error}"
            return _unbound(state.label)
        if state.fields_missing:
            return (
                f"{state.object_name}'s fields aren't saved on this computer yet. "
                f"Load fields fetches them from {state.label}, read-only."
            )
        if state.describe_error:
            return f"{state.object_name}: {state.describe_error}"
        if state.describe is not None:
            return f"Mapping to {state.object_name} on {state.label}, from saved fields."
        if not self._objects_saved():
            return f"Target: {state.label}. Load fields lists its objects."
        return f"Target: {state.label}. Pick an object."


def parent_choice_words(choice: ParentKey) -> str:
    """How the Match parent by picker lists one choice (board 24)."""
    if choice.is_record_id:
        return RECORD_ID_WORDS
    return f"{choice.label} ({choice.field})"


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def _unbound(label: str) -> str:
    return f"{label} isn't connected to an org yet. Connect it in the Environment Manager first."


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
    "OTHER_WORKSPACE",
    "PICK_PARENT",
    "RECORD_ID_WORDS",
    "REVIEW_NOTE",
    "SAVE_BEFORE_EXPORT",
    "STATUS_TONES",
    "ExportDraft",
    "InspectorView",
    "MapRow",
    "MapStatus",
    "MappingPresenter",
    "MappingsPort",
    "SchemaPort",
    "TablesPort",
    "TargetField",
    "TargetPort",
    "TargetSession",
    "confidence_words",
    "mapping_id_for",
    "parent_choice_words",
]
