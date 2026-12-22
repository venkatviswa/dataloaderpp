"""The Prepare page presenter (INT-018, PREP-01 to PREP-06, GUI-01, GUI-05).

Qt-free: every word the Prepare page shows and every rule behind a click lives here, over
two ports (the preview service for the table list and columns, the recipe service for
preview, duplicate groups, save and run). ``prepare_page.py`` only draws what this holds.

The step list is held as a tuple of steps with its own undo and redo, because a recipe on
screen can be empty while a saved recipe needs at least one step. A step's form is built
from the step's own model, so every operation the engine knows can be added and edited.
"""

from __future__ import annotations

import re
import types
import typing
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum
from typing import Any, Final, Literal, Protocol, Union, get_args, get_origin

from pydantic_core import PydanticUndefined

from dataloaderpp.core.errors import ContractError, DataLoaderError, parse_contract
from dataloaderpp.core.prepare import MAX_GROUP_CHOICES, ConflictGroup, StepDiff, TableSample
from dataloaderpp.core.preview import TableChoice
from dataloaderpp.core.recipes import (
    MAX_HISTORY,
    STEP_TYPES,
    Recipe,
    Step,
    dump_recipe,
    parse_recipe,
    parse_step,
    skips,
)
from dataloaderpp.core.transforms import NO_VALUE_TESTS, DeduplicateExact, FilterRows
from dataloaderpp.ui.data_view import BLANK_TEXT, NULL_TEXT, table_label

NO_TABLE: Final = "Open a workspace with a table to build a recipe."
NO_TABLES: Final = "This workspace has no tables yet. Import a file first."
NO_STEPS: Final = "No steps yet. Add a step to start the recipe."
STATUS_NOTE: Final = "Changes apply on Save; the source file is never changed"
GROUPS_NOTE: Final = (
    "Groups with conflicting values are never dropped silently. "
    "The step stays off until each group has a survivor."
)
NEW_RECIPE: Final = "New recipe"
LAST_ON: Final = "At least one step has to stay on."
CHANGED: Final = "▲"
FLAGGED: Final = "⚠"
SPACES_NOTE: Final = "· marks a space and → a tab where a step changed only the spaces"
#: How the preview shows a space and a tab in a value whose only change is spaces (INT-076).
SPACE_MARK: Final = "·"
TAB_MARK: Final = "→"
_SPACE_RUN: Final = re.compile(r"\s+")
CHOOSE: Final = "Choose…"
#: What the preview says while the step being edited can't be read yet (INT-090).
DRAFT_INCOMPLETE: Final = "Finish the step's settings to see the preview."
#: Fields every step has that the form never shows.
HIDDEN_FIELDS: Final = frozenset({"id", "op", "version", "enabled", "keep_rows"})

#: The Add step menu, in the mockup's four groups: (menu label, operation).
ADD_GROUPS: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "Text": (
        ("Trim spaces", "trim"),
        ("Collapse spaces", "collapse_whitespace"),
        ("Change case", "change_case"),
        ("Replace text", "replace"),
        ("Replace by pattern", "regex_replace"),
        ("Split a column", "split"),
        ("Join columns", "concatenate"),
    ),
    "Columns": (
        ("Rename", "rename"),
        ("Reorder", "reorder"),
        ("Exclude", "exclude"),
        ("Copy a column", "derive_copy"),
        ("Change type", "cast"),
    ),
    "Rows": (
        ("Blanks to null", "blank_to_null"),
        ("Fill blanks", "fill_null"),
        ("Filter rows", "filter_rows"),
        ("Exact duplicates", "deduplicate_exact"),
    ),
    "Values": (
        ("Dates", "parse_date"),
        ("Dates and times", "parse_datetime"),
        ("Time zones", "convert_time_zone"),
        ("Decimals", "parse_decimal"),
        ("Value map", "map_values"),
        ("Check emails", "normalize_email"),
    ),
}

#: One line under each Add step entry, also searched by the menu's search box (INT-090).
ADD_STEP_HELP: Final = {
    "trim": "Remove spaces at the start and end",
    "collapse_whitespace": "Turn runs of spaces into one",
    "change_case": "UPPER, lower or Title Case",
    "replace": "Find text and replace it",
    "regex_replace": "Find text by a pattern and replace it",
    "split": "Split one column into several at a separator",
    "concatenate": "Join columns into a new one",
    "rename": "Give columns new names",
    "reorder": "Put columns first, in your order",
    "exclude": "Leave columns out of the new table",
    "derive_copy": "Copy a column under a new name",
    "cast": "Text, whole number, decimal or true-false",
    "blank_to_null": "Treat empty and space-only cells as blank",
    "fill_null": "Put a value in blank cells",
    "filter_rows": "Keep or remove rows that meet conditions",
    "deduplicate_exact": "Remove repeated rows",
    "parse_date": "Read dates in your formats",
    "parse_datetime": "Read dates and times in your formats",
    "convert_time_zone": "Move dates and times to another time zone",
    "parse_decimal": "Read numbers with your separators",
    "map_values": "Replace listed values with others",
    "normalize_email": "Tidy addresses and find ones Salesforce rejects",
}

#: What each step is called in the editor's title.
_OP_WORDS: Final = {
    "trim": "trim spaces",
    "collapse_whitespace": "collapse spaces",
    "change_case": "change case",
    "replace": "replace text",
    "regex_replace": "replace by pattern",
    "split": "split a column",
    "concatenate": "join columns",
    "rename": "rename",
    "reorder": "reorder",
    "exclude": "exclude columns",
    "derive_copy": "copy a column",
    "cast": "change type",
    "blank_to_null": "blanks to null",
    "fill_null": "fill blanks",
    "filter_rows": "filter rows",
    "parse_date": "dates",
    "parse_datetime": "dates and times",
    "convert_time_zone": "time zones",
    "parse_decimal": "decimals",
    "map_values": "value map",
    "normalize_email": "check emails",
    "deduplicate_exact": "exact duplicates",
    "null_columns": "clear columns",
    "exclude_from_payload": "leave out of the load",
}

_LABELS: Final = {
    "columns": "Columns",
    "column": "Column",
    "keys": "Key columns (none: the whole row)",
    "case": "Case",
    "find": "Find",
    "replace_with": "Replace with",
    "pattern": "Pattern",
    "into": "Into",
    "separator": "Separator",
    "nulls": "Blanks",
    "mapping": "From → To",
    "to": "Change it to",
    "scale": "Decimal places",
    "true_values": "Values meaning true",
    "false_values": "Values meaning false",
    "value": "Fill with",
    "conditions": "Conditions",
    "join": "Rows must meet",
    "keep": "Rows that match",
    "formats": "Date formats",
    "source_zone": "Time zone of the values",
    "to_zone": "Convert to time zone",
    "decimal_separator": "Decimal separator",
    "grouping_separator": "Grouping separator",
    "unmapped": "Values with no map",
    "on_error": "If a value can't be converted",
    "survivor": "Keep which row",
    "order_by": "Ordered by",
    "on_conflict": "When rows differ",
}

_CHOICE_WORDS: Final = {
    ("unmapped", "keep"): "Leave as is and flag",
    ("unmapped", "null"): "Set to null",
    ("unmapped", "error"): "Fail the step",
    ("on_error", "block"): "Stop and show me",
    ("on_error", "quarantine"): "Set those rows aside",
    ("on_error", "skip"): "Drop those rows",
    ("case", "upper"): "UPPER CASE",
    ("case", "lower"): "lower case",
    ("case", "title"): "Title Case",
    ("to", "text"): "Text",
    ("to", "integer"): "Whole number",
    ("to", "decimal"): "Decimal number",
    ("to", "boolean"): "True or false",
    ("keep", "True"): "Keep",
    ("keep", "False"): "Remove",
    ("join", "all"): "All of the conditions",
    ("join", "any"): "Any of the conditions",
    ("nulls", "skip"): "Leave blanks out",
    ("nulls", "null"): "Make the result blank",
    ("survivor", "first"): "The first row",
    ("survivor", "last"): "The last row",
    ("survivor", "latest_by"): "The latest by a column",
    ("survivor", "earliest_by"): "The earliest by a column",
    ("survivor", "most_complete"): "The row with the fewest blanks",
    ("on_conflict", "block"): "Stop and show me",
    ("on_conflict", "quarantine"): "Set the group aside",
    ("on_conflict", "keep_survivor"): "Keep the survivor",
    ("decimal_separator", "."): "Point (1.5)",
    ("decimal_separator", ","): "Comma (1,5)",
    ("grouping_separator", ""): "None",
    ("grouping_separator", ","): "Comma (1,000)",
    ("grouping_separator", "."): "Point (1.000)",
    ("grouping_separator", " "): "Space (1 000)",
    ("grouping_separator", "'"): "Apostrophe (1'000)",
}

#: One line under each error choice, drawn as a radio button with its note (INT-090).
_CHOICE_NOTES: Final = {
    "on_error": {
        "block": "The step stops and nothing changes; the preview says how many failed.",
        "quarantine": "Those rows go to a separate table you can fix and load later.",
        "skip": "Those rows are left out of the new table; Replay all asks first.",
    },
    "keep": {
        "True": "Only the rows that match stay in the table.",
        "False": "The rows that match are taken out of the table.",
    },
}

#: Labels, choices and notes that differ for one kind of step: Check emails folds its
#: two bad-address settings into one choice of three (INT-092).
_OP_LABELS: Final = {
    ("normalize_email", "lowercase"): "Tidy",
    ("normalize_email", "on_error"): "If an address is bad",
}
_OP_CHOICES: Final = {("normalize_email", "on_error"): ("block", "quarantine", "clear")}
_OP_CHOICE_WORDS: Final = {
    ("normalize_email", "on_error", "block"): "Stop and show me the rows",
    ("normalize_email", "on_error", "clear"): "Clear the address, keep the row",
    ("normalize_email", "lowercase", "domain"): "Lowercase the part after the @",
    ("normalize_email", "lowercase", "whole"): "Lowercase the whole address",
}
_OP_CHOICE_NOTES: Final = {
    ("normalize_email", "on_error"): {
        "block": "Nothing runs until they're fixed. The default.",
        "quarantine": "They go to a separate table with the reason, to fix later.",
        "clear": "The row goes on with an empty address.",
    },
    ("normalize_email", "lowercase"): {
        "domain": "Spaces are trimmed; the part before the @ stays as typed.",
        "whole": "Some mail systems treat the part before the @ as case-sensitive.",
    },
}
#: Settings a step keeps that the editor folds into another one's choices.
_FOLDED: Final = {"normalize_email": frozenset({"if_bad"})}

#: Fields in the order the editor shows them, where it differs from the step's own
#: (INT-091: what the filter does first, then its conditions).
_FIELD_ORDER: Final = {"filter_rows": ("keep", "join", "conditions", "ignore_case")}

#: The filter tests in words, in the order the condition card offers them, and whether
#: each takes a value (INT-091).
CONDITION_TESTS: Final = (
    ("equals", "is", True),
    ("not_equals", "is not", True),
    ("contains", "contains", True),
    ("not_contains", "doesn't contain", True),
    ("starts_with", "starts with", True),
    ("ends_with", "ends with", True),
    ("is_one_of", "is one of", True),
    ("is_blank", "is blank", False),
    ("not_blank", "is not blank", False),
    ("matches", "matches a pattern", True),
    ("not_matches", "doesn't match the pattern", True),
)
#: Older tests, offered only when a loaded step already uses one.
_OLD_TESTS: Final = (
    ("is_null", "is empty (null only)"),
    ("not_null", "is not empty (null only)"),
)
VALUE_HINTS: Final = {
    "is_one_of": "Values separated by commas",
    "matches": "A pattern, like ^NW-",
    "not_matches": "A pattern, like ^NW-",
}


def condition_rows(conditions: Iterable[tuple[str, str, str]]) -> list[tuple[str, str]]:
    """The tests a condition card offers: the tests in words, then an older test only
    when one of ``conditions`` uses it."""
    used = {test for _, test, _ in conditions}
    rows = [(test, words) for test, words, _ in CONDITION_TESTS]
    return rows + [(test, words) for test, words in _OLD_TESTS if test in used]


def takes_value(test: str) -> bool:
    return test not in NO_VALUE_TESTS


#: Settings shown only when another setting makes them apply: field, then the setting
#: and the values it has to hold (INT-090).
_SHOWN_WHEN: Final[dict[str, dict[str, tuple[str, frozenset[str]]]]] = {
    "cast": {
        "scale": ("to", frozenset({"decimal"})),
        "true_values": ("to", frozenset({"boolean"})),
        "false_values": ("to", frozenset({"boolean"})),
    },
    "map_values": {"on_error": ("unmapped", frozenset({"error"}))},
    "deduplicate_exact": {"order_by": ("survivor", frozenset({"latest_by", "earliest_by"}))},
}

#: Steps a column's right-click menu offers, in this order (INT-090).
COLUMN_STEPS: Final = (
    ("Trim spaces", "trim"),
    ("Change case", "change_case"),
    ("Replace text", "replace"),
    ("Fill blanks", "fill_null"),
    ("Filter rows by this column", "filter_rows"),
    ("Change type", "cast"),
    ("Value map", "map_values"),
    ("Rename", "rename"),
    ("Exclude", "exclude"),
)


class FieldKind(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    CHECK = "check"
    CHOICE = "choice"
    COLUMN = "column"
    COLUMNS = "columns"
    LIST = "list"
    MAP = "map"
    CONDITIONS = "conditions"


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """One field of the step editor and its current value."""

    name: str
    label: str
    kind: FieldKind
    value: Any
    choices: tuple[str, ...] = ()
    choice_labels: tuple[str, ...] = ()
    required: bool = False
    #: One line per choice, for a choice drawn as radio buttons (INT-090).
    choice_notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StepRow:
    number: int
    text: str
    enabled: bool
    warning: str
    #: The step's summary without its number or "(off)", for the step card (INT-059).
    summary: str = ""


@dataclass(frozen=True, slots=True)
class PreviewRow:
    cells: tuple[str, ...]
    changed: bool
    flagged: bool
    #: The positions in ``cells`` of the "after" cells that changed or are flagged, so the
    #: page can tint them (INT-059); the ▲ and ⚠ marks stay in the words.
    changed_cells: tuple[int, ...] = ()
    flagged_cells: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class GroupRow:
    group_row: int
    label: str
    columns: str
    choices: tuple[str, ...]
    rows: tuple[int, ...]
    current: int


def group_label(group: ConflictGroup) -> str:
    """The group's name, with its size and versions when the choices don't show them all."""
    label = f"Group of row {group.group_row}"
    if group.size == len(group.rows):
        return label
    label += f": {group.size:,} rows, {group.versions:,} versions"
    if group.versions > MAX_GROUP_CHOICES:
        label += f", first {MAX_GROUP_CHOICES} shown"
    return label


class TablesPort(Protocol):
    def tables(
        self, workspace_id: str, *, active_client: str | None
    ) -> tuple[TableChoice, ...]: ...
    def open(self, workspace_id: str, artifact_id: str, *, active_client: str | None) -> Any: ...


class RecipesPort(Protocol):
    def list(self, workspace_id: str, *, active_client: str | None) -> list[Recipe]: ...
    def save(self, workspace_id: str, recipe: Recipe, *, active_client: str | None) -> str: ...
    def sample_table(
        self, workspace_id: str, table_id: str, *, active_client: str | None
    ) -> TableSample: ...
    def preview_step(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        step_id: str,
        *,
        active_client: str | None,
    ) -> StepDiff: ...
    def conflict_groups(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        step_id: str,
        *,
        active_client: str | None,
    ) -> tuple[ConflictGroup, ...]: ...
    def run(
        self,
        workspace_id: str,
        table_id: str,
        recipe: Recipe,
        *,
        active_client: str | None,
        authorize_skip: bool = False,
    ) -> Any: ...


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def _names(names: object) -> str:
    return ", ".join(str(n) for n in names) if isinstance(names, list | tuple) else str(names)


def _filter_text(data: dict[str, Any]) -> str:
    action = "Keep" if data["keep"] else "Drop"
    used = _names(list(dict.fromkeys(c["column"] for c in data["conditions"])))
    return f"Filter rows: {action} rows by {used}"


_SUMMARIES: Final[dict[str, Callable[[dict[str, Any], str], str]]] = {
    "trim": lambda d, c: f"Trim spaces: {c}",
    "collapse_whitespace": lambda d, c: f"Collapse spaces: {c}",
    "change_case": lambda d, c: f"Change case: {c}",
    "replace": lambda d, c: f"Replace text: {c}",
    "regex_replace": lambda d, c: f"Replace by pattern: {c}",
    "split": lambda d, c: f"Split {d['column']} → {_names(d['into'])}",
    "concatenate": lambda d, c: f"Join {c} → {d['into']}",
    "rename": lambda d, c: "Rename " + ", ".join(f"{a} → {b}" for a, b in d["mapping"].items()),
    "reorder": lambda d, c: f"Reorder columns: {c}",
    "exclude": lambda d, c: f"Exclude columns: {c}",
    "derive_copy": lambda d, c: f"Copy {d['column']} → {d['into']}",
    "cast": lambda d, c: f"Change type: {c} → {d['to']}",
    "blank_to_null": lambda d, c: f"Blanks to null: {c}",
    "fill_null": lambda d, c: f"Fill blanks: {c}",
    "filter_rows": lambda d, c: _filter_text(d),
    "parse_date": lambda d, c: f"Dates: {c}",
    "parse_datetime": lambda d, c: f"Dates and times: {c}",
    "convert_time_zone": lambda d, c: f"Time zones: {c} → {d['to_zone']}",
    "parse_decimal": lambda d, c: f"Decimals: {c}",
    "map_values": lambda d, c: f"Map values: {c} · {_plural(len(d['mapping']), 'value')}",
    "normalize_email": lambda d, c: f"Check emails: {c}",
    "deduplicate_exact": lambda d, c: (
        f"Exact duplicates: {_names(d['keys']) if d.get('keys') else 'whole row'}"
    ),
    "null_columns": lambda d, c: f"Clear columns: {c}",
    "exclude_from_payload": lambda d, c: f"Leave out of the load: {c}",
}


def summary(step: Step) -> str:
    """A step's one-line summary, as the step list shows it."""
    data = step.model_dump()
    return _SUMMARIES[data["op"]](data, _names(data.get("columns") or []))


def columns_after(columns: Sequence[str], steps: Iterable[Step]) -> tuple[str, ...]:
    """The table's columns after the steps that are on, as the engine names and orders
    them: renames, splits, joins, copies, reorders and excludes (INT-090)."""
    names = list(columns)
    for step in steps:
        if not step.enabled:
            continue
        data = step.model_dump()
        op = data["op"]
        if op == "rename":
            names = [data["mapping"].get(name, name) for name in names]
        elif op in {"split", "derive_copy"}:
            new = list(data["into"]) if op == "split" else [data["into"]]
            at = names.index(data["column"]) + 1 if data["column"] in names else len(names)
            names[at:at] = [n for n in new if n not in names]
        elif op == "concatenate" and data["into"] not in names:
            names.append(data["into"])
        elif op == "exclude":
            names = [name for name in names if name not in data["columns"]]
        elif op == "reorder":
            first = [name for name in data["columns"] if name in names]
            names = first + [name for name in names if name not in first]
    return tuple(names)


def _strip_none(annotation: Any) -> tuple[Any, bool]:
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0], True
    return annotation, False


def _base(annotation: Any) -> Any:
    while get_origin(annotation) is typing.Annotated:
        annotation = get_args(annotation)[0]
    return annotation


_NAMED_KINDS: Final = {
    "columns": FieldKind.COLUMNS,
    "keys": FieldKind.COLUMNS,
    "column": FieldKind.COLUMN,
    "order_by": FieldKind.COLUMN,
    "mapping": FieldKind.MAP,
    "conditions": FieldKind.CONDITIONS,
}


def _kind(op: str, name: str, annotation: Any) -> tuple[FieldKind, tuple[str, ...]]:
    inner, _ = _strip_none(_base(annotation))
    inner = _base(inner)
    if name in _NAMED_KINDS:
        return _NAMED_KINDS[name], ()
    if op == "filter_rows" and name == "keep":
        return FieldKind.CHOICE, ("True", "False")
    if get_origin(inner) is Literal:
        return FieldKind.CHOICE, tuple(str(a) for a in get_args(inner))
    if isinstance(inner, type) and issubclass(inner, Enum):
        return FieldKind.CHOICE, tuple(str(m.value) for m in inner)
    if inner is bool:
        return FieldKind.CHECK, ()
    if inner is int:
        return FieldKind.NUMBER, ()
    if get_origin(inner) in (list, tuple):
        return FieldKind.LIST, ()
    return FieldKind.TEXT, ()


def _empty(kind: FieldKind, choices: tuple[str, ...]) -> Any:
    if kind in {FieldKind.COLUMNS, FieldKind.LIST, FieldKind.MAP, FieldKind.CONDITIONS}:
        return []
    if kind is FieldKind.CHECK:
        return False
    if kind is FieldKind.CHOICE:
        return choices[0]
    if kind is FieldKind.NUMBER:
        return None
    return ""


def _form_value(kind: FieldKind, value: Any) -> Any:
    """A step's stored value as the form holds it."""
    if isinstance(value, Enum):
        return str(value.value)
    if kind is FieldKind.CHOICE and isinstance(value, bool):
        return str(value)
    if kind is FieldKind.MAP:
        return [(str(k), "" if v is None else str(v)) for k, v in dict(value or {}).items()]
    if kind is FieldKind.CONDITIONS:
        return [(c["column"], c["test"], c.get("value") or "") for c in value or []]
    if kind in {FieldKind.COLUMNS, FieldKind.LIST}:
        return list(value or [])
    if kind is FieldKind.COLUMN and value is None:
        return ""
    return value


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:64]
    return slug or "new-recipe"


class PreparePresenter:
    """Everything the Prepare page shows, without Qt."""

    def __init__(self, tables: TablesPort, recipes: RecipesPort) -> None:
        self._tables_port = tables
        self._recipes = recipes
        self._workspace: str | None = None
        self._scope: str | None = None
        self._tables: tuple[TableChoice, ...] = ()
        self._table_index = -1
        self._columns: tuple[str, ...] = ()
        self._saved: list[Recipe] = []
        self._recipe_index = 0
        self._name = ""
        self._steps: tuple[Step, ...] = ()
        self._undo: list[tuple[Step, ...]] = []
        self._redo: list[tuple[Step, ...]] = []
        self._selected: int | None = None
        self._draft_op: str | None = None
        #: The last Replay all: (the table it ran on, the recipe as text, the table it made),
        #: so Continue to Map knows whether that table still matches the screen (INT-079).
        self._replayed: tuple[str, str, str] | None = None
        self._draft: dict[str, Any] = {}
        self._draft_index: int | None = None
        #: Whether the preview shows the step being edited before Apply (INT-090).
        self._draft_pending = False
        self._waiting: set[str] = set()
        self._conflicts: dict[str, tuple[ConflictGroup, ...]] = {}
        self._diff: StepDiff | None = None
        self._sample: TableSample | None = None
        self._spaces_marked = False
        self._preview_error = ""
        self._changed_only = True
        self._message = ""

    # Workspace, table and recipe.

    @property
    def workspace_id(self) -> str | None:
        return self._workspace

    def set_workspace(self, workspace_id: str | None, active_client: str | None) -> None:
        self._workspace, self._scope = workspace_id, active_client
        self._tables, self._table_index, self._columns = (), -1, ()
        self._saved = []
        self._new_recipe()
        if workspace_id is None:
            return
        self._tables = self._tables_port.tables(workspace_id, active_client=active_client)
        self._saved = self._recipes.list(workspace_id, active_client=active_client)
        if self._tables:
            self.choose_table(0)

    def _new_recipe(self) -> None:
        self._recipe_index, self._name, self._steps = 0, "", ()
        self._undo, self._redo = [], []
        self._selected = None
        self._waiting.clear()
        self._clear_draft()
        self._refresh()

    def empty_text(self) -> str:
        if self._workspace is None:
            return NO_TABLE
        return "" if self._tables else NO_TABLES

    def table_labels(self) -> list[str]:
        return [table_label(table) for table in self._tables]

    @property
    def table_index(self) -> int:
        return self._table_index

    @property
    def table_id(self) -> str | None:
        return self._tables[self._table_index].artifact_id if self._table_index >= 0 else None

    def choose_table(self, index: int) -> None:
        if self._workspace is None or not 0 <= index < len(self._tables):
            return
        self._table_index = index
        preview = self._tables_port.open(
            self._workspace, self._tables[index].artifact_id, active_client=self._scope
        )
        self._columns = tuple(preview.columns)
        self._refresh()

    def reload_tables(self) -> bool:
        """Read the open workspace's tables again (INT-110), keeping the table that is open.

        Returns whether the list changed, so the page repaints only then."""
        if self._workspace is None:
            return False
        tables = self._tables_port.tables(self._workspace, active_client=self._scope)
        if [t.artifact_id for t in tables] == [t.artifact_id for t in self._tables]:
            return False
        open_id = self.table_id
        self._tables = tables
        self._table_index = -1
        ids = [t.artifact_id for t in tables]
        if open_id in ids:
            self._table_index = ids.index(open_id)
            self._refresh()
        elif tables:
            self.choose_table(0)
        else:
            self._columns = ()
            self._refresh()
        return True

    def open_table(self, artifact_id: str) -> None:
        if artifact_id not in (t.artifact_id for t in self._tables):
            self.reload_tables()
        for index, table in enumerate(self._tables):
            if table.artifact_id == artifact_id:
                self.choose_table(index)
                return

    def columns(self) -> tuple[str, ...]:
        return self._columns

    def recipe_labels(self) -> list[str]:
        return [NEW_RECIPE, *(recipe.name for recipe in self._saved)]

    @property
    def recipe_index(self) -> int:
        return self._recipe_index

    def choose_recipe(self, index: int) -> None:
        if index == 0:
            self._new_recipe()
            return
        if not 0 < index <= len(self._saved):
            return
        recipe = self._saved[index - 1]
        self._new_recipe()
        self._recipe_index, self._name = index, recipe.name
        self._steps = tuple(recipe.steps)
        self._selected = 0
        self._refresh()

    def recipe_name(self) -> str:
        return self._name

    def set_recipe_name(self, name: str) -> None:
        self._name = name.strip()

    def recipe_title(self) -> str:
        return f"{self._name or NEW_RECIPE} · applied steps"

    # The step list.

    def steps(self) -> list[StepRow]:
        rows = []
        for index, step in enumerate(self._steps):
            off = "" if step.enabled else " (off)"
            rows.append(
                StepRow(
                    number=index + 1,
                    text=f"{index + 1} {summary(step)}{off}",
                    enabled=step.enabled,
                    warning=self._warning(step),
                    summary=summary(step),
                )
            )
        return rows

    def _unpicked(self, step: Step) -> int:
        if not isinstance(step, DeduplicateExact) or step.on_conflict != "block":
            return 0
        return sum(1 for group in self._conflicts.get(step.id, ()) if group.picked is None)

    def _warning(self, step: Step) -> str:
        count = self._unpicked(step)
        if not count:
            return ""
        return (
            f"{FLAGGED} {count} group needs a survivor"
            if count == 1
            else (f"{FLAGGED} {count} groups need a survivor")
        )

    def empty_steps_text(self) -> str:
        return "" if self._steps else NO_STEPS

    @property
    def selected(self) -> int | None:
        return self._selected

    def select_step(self, index: int) -> None:
        if not 0 <= index < len(self._steps):
            return
        self._selected = index
        self._edit(index)
        self._refresh()

    def _push(self, steps: tuple[Step, ...]) -> None:
        self._undo.append(self._steps)
        del self._undo[:-MAX_HISTORY]
        self._redo.clear()
        self._steps = steps

    def _swap(self, index: int, step: Step) -> tuple[Step, ...]:
        return (*self._steps[:index], step, *self._steps[index + 1 :])

    def toggle_step(self, index: int) -> str | None:
        if not 0 <= index < len(self._steps):
            return None
        step = self._steps[index]
        others_on = any(s.enabled for i, s in enumerate(self._steps) if i != index)
        if step.enabled and not others_on:
            return LAST_ON
        self._waiting.discard(step.id)
        self._push(self._swap(index, step.model_copy(update={"enabled": not step.enabled})))
        self._refresh()
        return None

    def move_step(self, source: int, target: int) -> None:
        count = len(self._steps)
        if not (0 <= source < count and 0 <= target < count) or source == target:
            return
        steps = list(self._steps)
        steps.insert(target, steps.pop(source))
        self._push(tuple(steps))
        self._selected = target
        if self._draft_op is not None:
            self._edit(target)
        self._refresh()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if self._undo:
            self._redo.append(self._steps)
            self._steps = self._undo.pop()
            self._after_history()

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self._steps)
            self._steps = self._redo.pop()
            self._after_history()

    def _after_history(self) -> None:
        if self._selected is not None and self._selected >= len(self._steps):
            self._selected = len(self._steps) - 1 if self._steps else None
        self._clear_draft()
        self._refresh()

    # The step editor.

    def add_step(self, op: str, column: str | None = None) -> None:
        kind = STEP_TYPES[op]
        self._draft_op, self._draft_index = op, None
        self._draft = {}
        for name, info in kind.model_fields.items():
            if name in HIDDEN_FIELDS:
                continue
            field_kind, choices = _kind(op, name, info.annotation)
            if info.default is not PydanticUndefined:
                self._draft[name] = _form_value(field_kind, info.default)
            elif info.default_factory is not None:
                self._draft[name] = _form_value(field_kind, info.default_factory())  # type: ignore[call-arg]
            else:
                self._draft[name] = _empty(field_kind, choices)
        if column is not None:
            if "columns" in self._draft:
                self._draft["columns"] = [column]
            elif "column" in self._draft:
                self._draft["column"] = column
            elif "conditions" in self._draft:
                self._draft["conditions"] = [(column, "equals", "")]
            elif "mapping" in self._draft:
                self._draft["mapping"] = [(column, "")]
        self._message = ""
        self._refresh()

    def _edit(self, index: int) -> None:
        step = self._steps[index]
        self._draft_op, self._draft_index = step.op, index
        kind = STEP_TYPES[step.op]
        data = step.model_dump()
        self._draft = {}
        for name, info in kind.model_fields.items():
            if name in HIDDEN_FIELDS:
                continue
            field_kind, _ = _kind(step.op, name, info.annotation)
            self._draft[name] = _form_value(field_kind, data[name])
        if step.op == "normalize_email" and data["if_bad"] == "clear":
            self._draft["on_error"] = "clear"

    def editing(self) -> bool:
        return self._draft_op is not None

    def editor_title(self) -> str:
        if self._draft_op is None:
            return "Choose a step to edit, or add one"
        words = _OP_WORDS[self._draft_op]
        if self._draft_index is None:
            return f"Add step: {words}"
        return f"Edit step {self._draft_index + 1}: {words}"

    def form(self) -> list[FieldSpec]:
        """The fields the step editor shows: those that apply to the current settings."""
        hidden = self._not_applying()
        return [spec for spec in self._specs() if spec.name not in hidden]

    def _not_applying(self) -> set[str]:
        rules = _SHOWN_WHEN.get(self._draft_op or "", {})
        return {
            name
            for name, (setting, values) in rules.items()
            if str(self._draft.get(setting)) not in values
        }

    def _specs(self) -> list[FieldSpec]:
        if self._draft_op is None:
            return []
        kind = STEP_TYPES[self._draft_op]
        specs = []
        # The error choice comes last, after what the step does (the approved mockup).
        order = _FIELD_ORDER.get(self._draft_op, ())
        fields = sorted(
            kind.model_fields.items(),
            key=lambda item: (
                item[0] == "on_error",
                order.index(item[0]) if item[0] in order else len(order),
            ),
        )
        op = self._draft_op
        for name, info in fields:
            if name in HIDDEN_FIELDS or name in _FOLDED.get(op, ()):
                continue
            field_kind, choices = _kind(op, name, info.annotation)
            choices = _OP_CHOICES.get((op, name), choices)
            if field_kind in {FieldKind.COLUMN, FieldKind.COLUMNS}:
                choices = self.step_columns()
                labels = choices
            else:
                labels = tuple(
                    _OP_CHOICE_WORDS.get((op, name, c), _CHOICE_WORDS.get((name, c), c))
                    for c in choices
                )
            notes = _OP_CHOICE_NOTES.get((op, name), _CHOICE_NOTES.get(name, {}))
            label = _OP_LABELS.get((op, name), _LABELS.get(name))
            specs.append(
                FieldSpec(
                    name=name,
                    label=label or name.replace("_", " ").capitalize(),
                    kind=field_kind,
                    value=self._draft.get(name),
                    choices=choices,
                    choice_labels=labels,
                    required=info.is_required(),
                    choice_notes=tuple(notes.get(c, "") for c in choices) if notes else (),
                )
            )
        return specs

    def step_columns(self) -> tuple[str, ...]:
        """The columns the step being edited can pick: those that exist where it stands,
        then any it already names that are gone there (a filter's conditions too), so an
        old step still opens."""
        index = len(self._steps) if self._draft_index is None else self._draft_index
        names = list(columns_after(self._columns, self._steps[:index]))
        for name in ("columns", "keys", "column", "order_by"):
            value = self._draft.get(name)
            for item in value if isinstance(value, list | tuple) else [value]:
                if item and str(item) not in names:
                    names.append(str(item))
        conditions = self._draft.get("conditions")
        for condition in conditions if isinstance(conditions, list | tuple) else []:
            column = condition[0] if isinstance(condition, list | tuple) and condition else None
            if column and str(column) not in names:
                names.append(str(column))
        return tuple(names)

    def can_delete(self) -> bool:
        """Delete step shows only for a step already in the list (INT-090)."""
        return self._draft_op is not None and self._draft_index is not None

    def apply_label(self) -> str:
        return "Add step" if self._draft_index is None else "Apply"

    def set_field(self, name: str, value: Any) -> None:
        if self._draft_op is not None:
            self._draft[name] = value

    def _new_id(self, op: str) -> str:
        used = {step.id for step in self._steps}
        stem = op.replace("_", "-")
        number = 1
        while f"{stem}-{number}" in used:
            number += 1
        return f"{stem}-{number}"

    def _stored(self, op: str, spec: FieldSpec, value: Any) -> Any:
        """A form value as the step stores it; an empty optional field becomes None."""
        optional = not spec.required and STEP_TYPES[op].model_fields[spec.name].default is None
        if spec.kind is FieldKind.MAP:
            return {str(a): str(b) for a, b in value if str(a) != ""}
        if spec.kind is FieldKind.CONDITIONS:
            return [
                {
                    "column": c,
                    "test": t,
                    **({"value": v} if v not in ("", None) and takes_value(t) else {}),
                }
                for c, t, v in value
                if c
            ]
        if spec.kind is FieldKind.CHOICE and spec.choices == ("True", "False"):
            return value in (True, "True")
        if spec.kind in {FieldKind.COLUMNS, FieldKind.LIST}:
            items = [str(item) for item in value if str(item).strip()]
            return None if not items and optional else items
        if spec.kind in {FieldKind.TEXT, FieldKind.COLUMN} and value in ("", None) and optional:
            return None
        return value

    def _step_data(self) -> dict[str, Any]:
        op = self._draft_op
        if op is None:
            raise ValueError("no step is being edited")
        kinds = {spec.name: spec for spec in self._specs()}
        hidden = self._not_applying()
        data = {
            name: self._stored(op, kinds[name], value)
            for name, value in self._draft.items()
            if name not in hidden and name in kinds
        }
        if op == "normalize_email":
            clear = data.get("on_error") == "clear"
            data["if_bad"] = "clear" if clear else "error"
            if clear:
                data["on_error"] = "block"
        if self._draft_index is None:
            data |= {"id": self._new_id(op), "enabled": True}
        else:
            current = self._steps[self._draft_index]
            data |= {"id": current.id, "enabled": current.enabled}
            keep = getattr(current, "keep_rows", None)
            if keep is not None:
                data["keep_rows"] = list(keep)
        return {"op": op, "version": 1, **data}

    def _problem_text(self, error: ContractError) -> str:
        kinds = {spec.name: spec.kind for spec in self.form()}
        for problem in error.problems:
            name = next((str(p) for p in problem.loc if str(p) in kinds), None)
            if name is None:
                continue
            kind = kinds[name]
            if problem.type in {"too_short", "missing"}:
                if kind in {FieldKind.COLUMNS, FieldKind.COLUMN}:
                    phrase = "needs at least one column"
                elif kind in {FieldKind.MAP, FieldKind.CONDITIONS, FieldKind.LIST}:
                    phrase = "needs at least one entry"
                else:
                    phrase = "is required"
            elif problem.type == "string_too_short":
                phrase = "is required"
            elif problem.type == "literal_error":
                phrase = "is not one of the choices"
            else:
                phrase = "has a value that does not fit"
            return f"Check the step's settings: {name} {phrase}."
        return "Check the step's settings: they do not fit together."

    def apply(self) -> str | None:
        """Check the draft and put it in the list; return why it was refused, if it was."""
        if self._draft_op is None:
            return None
        try:
            step = parse_step(self._step_data())
        except ContractError as error:
            self._message = self._problem_text(error)
            return self._message
        if self._draft_index is None:
            index = len(self._steps)
            self._push((*self._steps, step))
        else:
            index = self._draft_index
            self._push(self._swap(index, step))
        self._selected = index
        self._edit(index)
        self._refresh()
        self._hold_for_survivors(index)
        self._edit(index)
        self._message = ""
        return None

    def _hold_for_survivors(self, index: int) -> None:
        """A new duplicate step that meets conflicting groups starts off, when another
        step is on, until each group has a survivor."""
        step = self._steps[index]
        others_on = any(s.enabled for i, s in enumerate(self._steps) if i != index)
        if self._unpicked(step) and step.enabled and others_on:
            self._steps = self._swap(index, step.model_copy(update={"enabled": False}))
            self._waiting.add(step.id)
            self._refresh()

    def _clear_draft(self) -> None:
        self._draft_op, self._draft_index, self._draft = None, None, {}
        self._draft_pending = False
        self._message = ""

    def cancel(self) -> None:
        """Close the editor; the preview goes back to the selected step."""
        was_editing = self._draft_op is not None
        self._clear_draft()
        if was_editing:
            self._refresh()

    def delete_step(self) -> None:
        index = self._draft_index
        if index is None:
            self.cancel()
            return
        self._waiting.discard(self._steps[index].id)
        self._push((*self._steps[:index], *self._steps[index + 1 :]))
        self._selected = (min(index, len(self._steps) - 1)) if self._steps else None
        self._clear_draft()
        self._refresh()

    def add_fix_step(self, column: str) -> None:
        """The Data page's Add fix step: a trim step on that column, open in the editor."""
        self.add_step("trim", column)

    def exclude_column(self, column: str) -> None:
        """The Data page's Exclude column: an exclude step on that column, added at once."""
        self.add_step("exclude", column)
        self.apply()

    # The preview.

    def _recipe(
        self, *, preview: int | None = None, steps: Sequence[Step] | None = None
    ) -> Recipe | None:
        steps = list(self._steps if steps is None else steps)
        if not steps:
            return None
        if preview is not None and not any(s.enabled for s in steps):
            steps[preview] = steps[preview].model_copy(update={"enabled": True})
        try:
            return parse_contract(
                Recipe,
                {
                    "recipe_id": _slug(self._name or NEW_RECIPE),
                    "name": self._name or NEW_RECIPE,
                    "steps": [step.model_dump(mode="json") for step in steps],
                },
            )
        except ContractError:
            return None

    def recipe(self) -> Recipe:
        recipe = self._recipe()
        if recipe is None:
            raise ValueError("the recipe has no step that is on")
        return recipe

    def _refresh_sample(self, workspace_id: str, table_id: str) -> None:
        """With no steps yet, the preview shows the table as it is (INT-076)."""
        try:
            self._sample = self._recipes.sample_table(
                workspace_id, table_id, active_client=self._scope
            )
        except DataLoaderError as error:
            self._preview_error = str(error)

    def _refresh_conflicts(self, workspace_id: str, table_id: str) -> None:
        for index, step in enumerate(self._steps):
            if isinstance(step, DeduplicateExact):
                recipe = self._recipe(preview=index)
                if recipe is None:
                    continue
                try:
                    self._conflicts[step.id] = self._recipes.conflict_groups(
                        workspace_id, table_id, recipe, step.id, active_client=self._scope
                    )
                except DataLoaderError:
                    self._conflicts[step.id] = ()

    def _refresh(self) -> None:
        self._conflicts = {}
        self._diff, self._sample, self._preview_error = None, None, ""
        if self._workspace is None or self.table_id is None:
            return
        if not self._steps:
            if self._draft_op is not None:
                self._preview_the_draft(self._workspace, self.table_id)
            else:
                self._refresh_sample(self._workspace, self.table_id)
            return
        self._refresh_conflicts(self._workspace, self.table_id)
        if self._draft_op is not None:
            self._preview_the_draft(self._workspace, self.table_id)
            return
        if self._selected is None:
            return
        recipe = self._recipe(preview=self._selected)
        if recipe is None:
            return
        try:
            self._diff = self._recipes.preview_step(
                self._workspace,
                self.table_id,
                recipe,
                self._steps[self._selected].id,
                active_client=self._scope,
            )
        except DataLoaderError as error:
            self._preview_error = str(error)

    def preview_draft(self) -> None:
        """Preview the step being edited as its settings stand, before Apply (INT-090)."""
        self._diff, self._sample, self._preview_error = None, None, ""
        if self._workspace is None or self.table_id is None or self._draft_op is None:
            return
        self._preview_the_draft(self._workspace, self.table_id)

    def _preview_the_draft(self, workspace_id: str, table_id: str) -> None:
        index = len(self._steps) if self._draft_index is None else self._draft_index
        try:
            step = parse_step(self._step_data())
        except ContractError:
            self._draft_pending = True
            self._preview_error = DRAFT_INCOMPLETE
            return
        steps = list(self._steps)
        if self._draft_index is None:
            steps.append(step)
        else:
            steps[index] = step
        self._draft_pending = self._draft_index is None or step != self._steps[index]
        recipe = self._recipe(preview=index, steps=steps)
        if recipe is None:
            self._preview_error = DRAFT_INCOMPLETE
            return
        try:
            self._diff = self._recipes.preview_step(
                workspace_id, table_id, recipe, step.id, active_client=self._scope
            )
        except DataLoaderError as error:
            self._preview_error = str(error)

    def preview_title(self) -> str:
        if self._sample is not None:
            return "Preview: the table before any step"
        if self._draft_op is not None and self._draft_pending:
            index = len(self._steps) if self._draft_index is None else self._draft_index
            return f"Preview of step {index + 1}, not applied yet"
        if self._draft_op is not None and self._draft_index is not None:
            return f"Preview: step {self._draft_index + 1}"
        if self._selected is None:
            return "Preview"
        return f"Preview: step {self._selected + 1}"

    def header_column(self, section: int) -> str | None:
        """The table column under a preview header, for its right-click menu (INT-090)."""
        if section < 1:
            return None
        if self._sample is not None:
            names = self._sample.columns
            index = section - 1
        elif self._diff is not None:
            names = self._diff.columns
            index = (section - 1) // 2
        else:
            return None
        return names[index] if index < len(names) else None

    @staticmethod
    def column_suggestions(column: str) -> tuple[tuple[str, str], ...]:
        """The steps a column's right-click menu offers: (menu label, operation); Check
        emails comes first for a column whose name says it holds mail (INT-092)."""
        if "mail" in column.lower():
            return (("Check emails", "normalize_email"), *COLUMN_STEPS)
        return COLUMN_STEPS

    @staticmethod
    def add_menu(query: str = "") -> list[tuple[str, list[tuple[str, str, str]]]]:
        """The Add step menu's groups and entries (label, operation, description) that
        match ``query`` in the label or the description; every entry for no query."""
        words = query.strip().lower()
        found = []
        for group, entries in ADD_GROUPS.items():
            kept = [
                (label, op, ADD_STEP_HELP[op])
                for label, op in entries
                if words in label.lower() or words in ADD_STEP_HELP[op].lower()
            ]
            if kept:
                found.append((group, kept))
        return found

    def preview_error(self) -> str:
        return self._preview_error

    def preview_counts(self) -> tuple[str, str, str]:
        diff = self._diff
        if diff is None:
            return ("", "", "")
        changed = _plural(diff.rows_changed, "row") + " changed"
        errors = _plural(diff.rows_quarantined, "error")
        alone = f"{diff.rows_flagged:,} left alone"
        return (changed, errors, alone)

    def condition_counts(self) -> tuple[str, ...]:
        """How many sample rows each condition of the filter matches (INT-091)."""
        diff = self._diff
        if diff is None:
            return ()
        return tuple(f"{n:,} of {diff.sample_rows:,} sample rows" for n in diff.condition_counts)

    def filter_total(self) -> str:
        """What the filter does to the sample, under its conditions (INT-091)."""
        diff = self._diff
        if diff is None or not diff.condition_counts:
            return ""
        if self._draft_op == "filter_rows":
            keep = self._draft.get("keep", True) in (True, "True")
        else:
            step = self._steps[self._selected] if self._selected is not None else None
            keep = not isinstance(step, FilterRows) or step.keep
        if keep:
            kept = diff.sample_rows - diff.rows_removed
            return f"Keeps {kept:,} of {diff.sample_rows:,} sample rows"
        return f"Removes {diff.rows_removed:,} of {diff.sample_rows:,} sample rows"

    def removed_text(self) -> str:
        if self._diff is None or not self._diff.rows_removed:
            return ""
        return _plural(self._diff.rows_removed, "row") + " removed"

    def sample_note(self) -> str:
        if self._sample is not None:
            return f"The first {self._sample.sample_rows:,} rows of the table (the preview sample)"
        if self._diff is None:
            return ""
        return f"On the first {self._diff.sample_rows:,} rows of the table (the preview sample)"

    def changed_only(self) -> bool:
        return self._changed_only

    def set_changed_only(self, value: bool) -> None:
        self._changed_only = value

    def changed_only_available(self) -> bool:
        """Whether "Changed only" has anything to filter: only once a step is previewed."""
        return self._diff is not None

    def spaces_note(self) -> str:
        """The key to the space marks, when the preview shows any (INT-076)."""
        self.preview_rows()
        return SPACES_NOTE if self._spaces_marked else ""

    def changed_only_text(self) -> str:
        if not self.changed_only_available():
            return ""
        return "Showing changed rows only" if self._changed_only else "Showing every sample row"

    def preview_columns(self) -> tuple[str, ...]:
        if self._sample is not None:
            return ("Row", *self._sample.columns)
        if self._diff is None:
            return ()
        headers = ["Row"]
        for column in self._diff.columns:
            headers += [f"{column} before", f"{column} after"]
        return tuple(headers)

    def preview_rows(self) -> list[PreviewRow]:
        self._spaces_marked = False
        if self._sample is not None:
            return [
                PreviewRow(
                    (str(row.row), *(_cell(v) for v in row.cells)), changed=False, flagged=False
                )
                for row in self._sample.rows
            ]
        if self._diff is None:
            return []
        rows = []
        for row in self._diff.rows:
            changed, flagged = any(row.changed), any(row.flagged)
            if self._changed_only and row.kept and not (changed or flagged):
                continue
            cells = [str(row.row)]
            changed_cells: list[int] = []
            flagged_cells: list[int] = []
            for index, before in enumerate(row.before):
                after = row.after[index]
                marked = row.kept and row.changed[index] and _only_spaces(before, after)
                self._spaces_marked |= marked
                cells.append(_shown(before, marked))
                if not row.kept:
                    cells.append("(removed or set aside)")
                elif row.changed[index]:
                    changed_cells.append(len(cells))
                    cells.append(f"{CHANGED} {_shown(after, marked)}")
                elif row.flagged[index]:
                    flagged_cells.append(len(cells))
                    cells.append(f"{FLAGGED} {_cell(before)} (no map)")
                else:
                    cells.append(_cell(row.after[index]))
            rows.append(
                PreviewRow(
                    tuple(cells), changed, flagged, tuple(changed_cells), tuple(flagged_cells)
                )
            )
        return rows

    # Duplicate groups.

    def _selected_dedupe(self) -> Step | None:
        if self._selected is None:
            return None
        step = self._steps[self._selected]
        return step if isinstance(step, DeduplicateExact) else None

    def groups_title(self) -> str:
        if self._selected_dedupe() is None or self._selected is None:
            return ""
        return f"Step {self._selected + 1} duplicate groups: pick a survivor"

    def groups_note(self) -> str:
        return GROUPS_NOTE if self.groups() else ""

    def groups(self) -> list[GroupRow]:
        step = self._selected_dedupe()
        if step is None:
            return []
        rows = []
        for group in self._conflicts.get(step.id, ()):
            names = (
                " and ".join(group.columns)
                if len(group.columns) <= 2
                else (", ".join(group.columns[:-1]) + " and " + group.columns[-1])
            )
            verb = "differs" if len(group.columns) == 1 else "differ"
            choices = (CHOOSE, *(f"Keep row {row}" for row in group.rows))
            current = 0 if group.picked is None else group.rows.index(group.picked) + 1
            rows.append(
                GroupRow(
                    group_row=group.group_row,
                    label=group_label(group),
                    columns=f"{names} {verb}",
                    choices=choices,
                    rows=group.rows,
                    current=current,
                )
            )
        return rows

    def pick_survivor(self, group_row: int, row: int) -> None:
        step = self._selected_dedupe()
        if step is None or self._selected is None:
            return
        group = next(
            (g for g in self._conflicts.get(step.id, ()) if g.group_row == group_row), None
        )
        if group is None or row not in group.rows:
            return
        picks = [r for r in (step.keep_rows or ()) if r not in group.rows]  # type: ignore[union-attr]
        picks.append(row)
        updated = step.model_copy(update={"keep_rows": tuple(sorted(picks))})
        self._push(self._swap(self._selected, updated))
        self._refresh()
        if step.id in self._waiting and not self._unpicked(updated):
            self._waiting.discard(step.id)
            self._steps = self._swap(self._selected, updated.model_copy(update={"enabled": True}))
            self._refresh()
        if self._draft_index == self._selected:
            self._edit(self._selected)

    # Save, replay and export.

    def can_save(self) -> bool:
        return self._workspace is not None and self._recipe() is not None

    def save(self) -> str:
        recipe = self._recipe()
        if self._workspace is None or recipe is None:
            self._message = "Add a step that is on before saving."
            return self._message
        try:
            self._recipes.save(self._workspace, recipe, active_client=self._scope)
        except DataLoaderError as error:
            self._message = str(error)
            return self._message
        self._saved = self._recipes.list(self._workspace, active_client=self._scope)
        ids = [saved.recipe_id for saved in self._saved]
        self._recipe_index = ids.index(recipe.recipe_id) + 1 if recipe.recipe_id in ids else 0
        self._message = f"Saved the recipe {recipe.name}."
        return self._message

    def replay_drops_rows(self) -> bool:
        """Whether a step that is on drops the rows that fail it, which Replay all asks
        about first (INT-090)."""
        recipe = self._recipe()
        return recipe is not None and skips(recipe)

    def replay(self, *, allow_drop: bool = False) -> str:
        recipe = self._recipe()
        if self._workspace is None or recipe is None or self.table_id is None:
            self._message = "Add a step that is on before replaying."
            return self._message
        try:
            if allow_drop:
                run = self._recipes.run(
                    self._workspace,
                    self.table_id,
                    recipe,
                    active_client=self._scope,
                    authorize_skip=True,
                )
            else:
                run = self._recipes.run(
                    self._workspace, self.table_id, recipe, active_client=self._scope
                )
        except DataLoaderError as error:
            self._message = str(error)
            return self._message
        current = self.table_id
        self._replayed = (self.table_id, dump_recipe(recipe), str(run.table.id))
        self._tables = self._tables_port.tables(self._workspace, active_client=self._scope)
        ids = [table.artifact_id for table in self._tables]
        self._table_index = ids.index(current) if current in ids else self._table_index
        self._message = (
            f"Replayed every step: {_plural(run.rows_out, 'row')} in the new table, "
            f"{run.rows_quarantined:,} set aside."
        )
        return self._message

    def export_text(self) -> str:
        return dump_recipe(self.recipe())

    # -- Continue to Map (INT-079) --------------------------------------------------------

    def _replay_matches(self) -> bool:
        replayed, recipe = self._replayed, self._recipe()
        return (
            replayed is not None
            and recipe is not None
            and replayed[0] == self.table_id
            and replayed[1] == dump_recipe(recipe)
        )

    @property
    def prepared(self) -> bool:
        """Whether the last Replay all ran the table and the steps on screen now."""
        return self._replay_matches()

    def map_table_id(self) -> str | None:
        """The table the step footer's Continue to Map opens (INT-079, INT-086): the one the last Replay all made while the table
        and the steps on screen are still the ones it ran, otherwise the table shown."""
        if self._replay_matches() and self._replayed is not None:
            return self._replayed[2]
        return self.table_id

    def export_name(self) -> str:
        return f"{self.recipe().recipe_id}.json"

    # Import (added to INT-018 on Dec 14 at Venkat's request).

    def can_import(self) -> bool:
        return self._workspace is not None

    def import_recipe(self, raw: bytes) -> str:
        """Check a shared recipe file with the same parser and size limit as
        ``dlpp validate``, save it in the workspace and open it. Nothing in the file runs:
        a recipe is data, read as JSON only. Reasons name no value from the file."""
        if self._workspace is None:
            self._message = "Open a workspace before importing a recipe."
            return self._message
        try:
            recipe = parse_recipe(raw)
        except DataLoaderError as error:
            self._message = f"Couldn't import that file: {error}"
            return self._message
        self._saved = self._recipes.list(self._workspace, active_client=self._scope)
        saved = {item.recipe_id: item for item in self._saved}
        same = saved.get(_slug(recipe.name))
        if same is not None and same.steps == recipe.steps and same.name == recipe.name:
            self.choose_recipe(self._saved.index(same) + 1)
            self._message = f"This workspace already has the recipe {recipe.name}; opened it."
            return self._message
        name = recipe.name
        if same is not None:
            base = recipe.name[:180]
            name, number = f"{base} (imported)", 2
            while _slug(name) in saved:
                name, number = f"{base} (imported {number})", number + 1
        self._new_recipe()
        self._name, self._steps, self._selected = name, tuple(recipe.steps), 0
        self._refresh()
        if self.save() != f"Saved the recipe {name}.":
            return self._message
        self._message = f"Imported the recipe {name}: {_plural(len(recipe.steps), 'step')}."
        if same is not None:
            self._message += f" A different recipe named {recipe.name} was already here."
        return self._message

    def message(self) -> str:
        return self._message


def _cell(value: str | None) -> str:
    if value is None:
        return NULL_TEXT
    return BLANK_TEXT if value == "" else value


def visible_spaces(text: str) -> str:
    """``text`` with its leading and trailing spaces, runs of two or more spaces and
    every tab drawn as marks (``SPACE_MARK``, ``TAB_MARK``), so "east " and "east" no
    longer look the same (INT-076). A single space between words stays as it is."""

    def mark(match: re.Match[str]) -> str:
        run = match.group(0)
        edge = match.start() == 0 or match.end() == len(text)
        if not edge and run == " ":
            return run
        return "".join(TAB_MARK if c == "\t" else SPACE_MARK for c in run)

    return _SPACE_RUN.sub(mark, text)


def _only_spaces(before: str | None, after: str | None) -> bool:
    """True when ``before`` and ``after`` differ only in spaces: same words, same order."""
    return before is not None and after is not None and before.split() == after.split()


def _shown(value: str | None, marked: bool) -> str:
    return visible_spaces(value) if marked and value else _cell(value)
