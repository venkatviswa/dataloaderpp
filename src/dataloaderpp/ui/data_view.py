"""The Data page presenter (INT-014, EXP-02, EXP-03, EXP-05, EXP-06, GUI-01, GUI-05).

Qt-free: every word the grid and the profile panel show, and every rule behind a click,
lives here, over two ports (the preview service and the profile service). The page in
``data_page.py`` only draws what this presenter holds.

Formats are shapes (digits as 9, letters as A) and issues name columns and counts, never a
value, so nothing on the panel shows a record value by default (§6).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from dataloaderpp.core.preview import (
    ColumnFilter,
    ColumnFormats,
    Drill,
    DrillKind,
    FilterOp,
    GridPage,
    GridQuery,
    SortOrder,
    TableChoice,
    TableKind,
)
from dataloaderpp.core.profiling import (
    ColumnFlag,
    ColumnProfile,
    DatasetProfile,
    InferredType,
    ProfileOptions,
)

NULL_TEXT: Final = "∅ null"
BLANK_TEXT: Final = "␣ blank"
REIMPORT_REASON: Final = (
    "Re-importing from the window comes later; for now run dlpp import again with new options."
)
NO_WORKSPACE: Final = "Open a workspace to see its tables."
NO_TABLES: Final = "This workspace has no tables yet. Import a file first."
NO_PROFILE: Final = (
    "Profile now counts filled, missing, unique and duplicate values in every column and "
    "finds their formats and issues."
)
ADVICE: Final = (
    "Excluding an empty or constant column is only advice: it can be a required field or an "
    "explicit clear."
)
_KIND_LABELS: Final = {
    TableKind.IMPORTED: "Imported table",
    TableKind.TRANSFORMED: "Transformed table",
    TableKind.RECIPE: "Recipe output",
    TableKind.RETRY: "Retry table",
    TableKind.CLEAN: "Validated clean rows",
    TableKind.ISSUES: "Validated issue rows",
    TableKind.MASKED: "Masked table",
}
_OP_WORDS: Final = {
    FilterOp.CONTAINS: "contains",
    FilterOp.EQUALS: "equals",
    FilterOp.IS_BLANK: "is blank",
    FilterOp.NOT_BLANK: "is not blank",
}
#: A text column is called mixed format when it has 2 to this many shapes and they hold digits.
_MAX_FORMATS: Final = 5


class PreviewLike(Protocol):
    @property
    def artifact_id(self) -> str: ...
    @property
    def profile(self) -> DatasetProfile | None: ...
    @property
    def columns(self) -> tuple[str, ...]: ...
    @property
    def rows(self) -> int: ...
    def page(self, query: GridQuery) -> GridPage: ...
    def formats(self, column: str, *, limit: int = 5) -> ColumnFormats: ...


class PreviewPort(Protocol):
    def tables(
        self, workspace_id: str, *, active_client: str | None
    ) -> tuple[TableChoice, ...]: ...
    def open(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> PreviewLike: ...


class ProfilePort(Protocol):
    def profile(
        self,
        workspace_id: str,
        artifact_id: str,
        options: ProfileOptions,
        *,
        active_client: str | None,
    ) -> object: ...


@dataclass(frozen=True, slots=True)
class FormatRow:
    text: str
    drill: Drill | None


class ColumnKind(StrEnum):
    """What a column holds, as the grid header's icon shows it (INT-056)."""

    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    BOOLEAN = "boolean"
    ID = "id"
    EMPTY = "empty"
    MIXED = "mixed"


#: The Lucide icon for each kind, in the grid header.
KIND_ICONS: Final = {
    ColumnKind.TEXT: "type",
    ColumnKind.NUMBER: "hash",
    ColumnKind.DATE: "calendar",
    ColumnKind.BOOLEAN: "toggle-left",
    ColumnKind.ID: "key-round",
    ColumnKind.EMPTY: "circle-dashed",
    ColumnKind.MIXED: "triangle-alert",
}
_KIND_WORDS: Final = {
    ColumnKind.TEXT: "Text",
    ColumnKind.NUMBER: "Number",
    ColumnKind.DATE: "Date",
    ColumnKind.BOOLEAN: "True or false",
    ColumnKind.ID: "Possible ID",
    ColumnKind.EMPTY: "Empty",
    ColumnKind.MIXED: "Mixed types",
}


@dataclass(frozen=True, slots=True)
class ColumnMeta:
    """A profiled column as the grid header draws it (INT-056): its kind, the share of rows
    with a value, the share of rows flagged (off the main type or format) and a tooltip.
    Shares are 0 to 1; filled plus flagged never passes 1."""

    kind: ColumnKind
    filled: float
    flagged: float
    numeric: bool
    tooltip: str

    @property
    def icon(self) -> str:
        return KIND_ICONS[self.kind]


@dataclass(frozen=True, slots=True)
class FormatBar:
    """One row of the inspector's format list: the shape, its share and how to drill."""

    label: str
    share: float
    percent: str
    drill: Drill | None


@dataclass(frozen=True, slots=True)
class IssueRow:
    text: str
    column: str
    drill: Drill | None


def table_label(table: TableChoice) -> str:
    """A table as the table pickers name it: kind, size and when it was made."""
    when = table.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
    size = "" if table.rows is None else f" · {table.rows:,} rows"
    return f"{_KIND_LABELS[table.kind]}{size} · {when}"


def _rows(count: int) -> str:
    return f"{count:,} row" if count == 1 else f"{count:,} rows"


def _share(count: int, base: int) -> str:
    return f"{round(100 * count / base) if base else 0}%"


def column_kind(column: ColumnProfile) -> ColumnKind:
    if column.inferred_type is InferredType.EMPTY:
        return ColumnKind.EMPTY
    if ColumnFlag.MIXED_FORMAT in column.flags:
        return ColumnKind.MIXED
    if ColumnFlag.CANDIDATE_ID in column.flags:
        return ColumnKind.ID
    match column.inferred_type:
        case InferredType.INTEGER | InferredType.DECIMAL:
            return ColumnKind.NUMBER
        case InferredType.DATE | InferredType.DATETIME:
            return ColumnKind.DATE
        case InferredType.BOOLEAN:
            return ColumnKind.BOOLEAN
        case _:
            return ColumnKind.TEXT


def _percent(share: float) -> str:
    return f"{round(100 * share)}%"


def _type_word(column: ColumnProfile) -> str:
    if column.inferred_type is InferredType.EMPTY:
        return "empty"
    if ColumnFlag.MIXED_FORMAT in column.flags:
        return "mixed"
    return column.inferred_type.value


class DataPresenter:
    """What the Data page shows and does for the open workspace."""

    def __init__(
        self,
        previews: PreviewPort,
        profiles: ProfilePort,
        *,
        page_size: int = 100,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._previews = previews
        self._profiles = profiles
        self._page_size = page_size
        self._clock = clock
        self._workspace: str | None = None
        self._scope: str | None = None
        self._tables: tuple[TableChoice, ...] = ()
        self._table_index = 0
        self._preview: PreviewLike | None = None
        self._query = GridQuery(limit=page_size)
        self._selected: str | None = None
        self._elapsed = 0.0
        self._issues: list[IssueRow] | None = None
        self._meta: dict[str, ColumnMeta | None] = {}
        self.page: GridPage | None = None

    # Workspace and table

    @property
    def workspace_id(self) -> str | None:
        return self._workspace

    def set_workspace(self, workspace_id: str | None, active_client: str | None) -> None:
        """Show the tables of ``workspace_id`` (or nothing), opening the newest one."""
        self._workspace, self._scope = workspace_id, active_client
        self._tables, self._preview, self.page, self._selected = (), None, None, None
        self._issues = None
        self._meta = {}
        self._query = GridQuery(limit=self._page_size)
        if workspace_id is None:
            return
        self._tables = self._previews.tables(workspace_id, active_client=active_client)
        if self._tables:
            self.choose_table(0)

    def table_labels(self) -> list[str]:
        return [table_label(table) for table in self._tables]

    @property
    def table_index(self) -> int:
        return self._table_index

    @property
    def table_id(self) -> str | None:
        """The open table's artifact ID (INT-112); None when none is open."""
        if not self._tables or not 0 <= self._table_index < len(self._tables):
            return None
        return self._tables[self._table_index].artifact_id

    def choose_table(self, index: int) -> None:
        if self._workspace is None or not 0 <= index < len(self._tables):
            return
        self._table_index = index
        self._preview = self._previews.open(
            self._workspace, self._tables[index].artifact_id, active_client=self._scope
        )
        self._query = GridQuery(limit=self._page_size)
        self._selected = self._preview.columns[0] if self._preview.columns else None
        self._issues = None
        self._meta = {}
        self._run()

    def _run(self) -> None:
        if self._preview is None:
            return
        started = self._clock()
        self.page = self._preview.page(self._query)
        self._elapsed = self._clock() - started

    def _set(self, **changes: object) -> None:
        self._query = GridQuery.model_validate({**dict(self._query), **changes})
        self._run()

    def empty_text(self) -> str:
        if self._preview is not None:
            return ""
        return NO_WORKSPACE if self._workspace is None else NO_TABLES

    # Paging, search, filters, sort and columns

    def _narrowed(self) -> bool:
        q = self._query
        return bool(q.search.strip() or q.filters or q.drill)

    def count_text(self) -> str:
        if self.page is None:
            return ""
        if not self._narrowed():
            return f"{self.page.total_rows:,} rows, no filter"
        return f"{self.page.matched_rows:,} of {self.page.total_rows:,} rows match"

    def range_text(self) -> str:
        if self.page is None:
            return ""
        if self.page.matched_rows == 0:
            return "No rows match"
        first = self.page.offset + 1
        last = self.page.offset + len(self.page.rows)
        return f"Rows {first:,} to {last:,} of {self.page.matched_rows:,}"

    def can_previous(self) -> bool:
        return self.page is not None and self.page.offset > 0

    def can_next(self) -> bool:
        return (
            self.page is not None
            and self.page.offset + len(self.page.rows) < self.page.matched_rows
        )

    def next_page(self) -> None:
        if self.can_next():
            self._set(offset=self._query.offset + self._page_size)

    def previous_page(self) -> None:
        if self.can_previous():
            self._set(offset=max(0, self._query.offset - self._page_size))

    @property
    def search_text(self) -> str:
        """The search the grid applies now; a new table or workspace starts with none."""
        return self._query.search

    def set_search(self, text: str) -> None:
        self._set(search=text, offset=0)

    def add_filter(self, item: ColumnFilter) -> None:
        self._set(filters=(*self._query.filters, item), offset=0)

    def clear_filters(self) -> None:
        self._set(filters=(), offset=0)

    def filter_texts(self) -> list[str]:
        return [f"{f.column} {_OP_WORDS[f.op]} {f.value}".rstrip() for f in self._query.filters]

    def sort_by(self, column: str) -> None:
        current = self._query.sort
        descending = current is not None and current.column == column and not current.descending
        self._set(sort=SortOrder(column=column, descending=descending), offset=0)

    def clear_sort(self) -> None:
        self._set(sort=None, offset=0)

    def sort_text(self) -> str:
        sort = self._query.sort
        if sort is None:
            return "Sort: none"
        return f"Sort: {sort.column} {'↓' if sort.descending else '↑'}"

    def all_columns(self) -> tuple[str, ...]:
        return () if self._preview is None else self._preview.columns

    def visible_columns(self) -> tuple[str, ...]:
        return self.all_columns() if self._query.columns is None else self._query.columns

    def set_columns(self, columns: tuple[str, ...]) -> None:
        keep = tuple(c for c in self.all_columns() if c in columns)
        self._set(columns=None if keep == self.all_columns() else keep, offset=0)

    def columns_text(self) -> str:
        return f"Columns ({len(self.visible_columns())} of {len(self.all_columns())})"

    def timing_text(self) -> str:
        if self.page is None:
            return ""
        return f"Counts exact · page in {self._elapsed:.1f} s"

    # Profile

    def _profile(self) -> DatasetProfile | None:
        return None if self._preview is None else self._preview.profile

    def _column(self, name: str | None) -> ColumnProfile | None:
        profile = self._profile()
        if profile is None or name is None:
            return None
        return next((c for c in profile.columns if c.name == name), None)

    def has_profile(self) -> bool:
        return self._profile() is not None

    def profile_note(self) -> str:
        return NO_PROFILE if self._preview is not None and not self.has_profile() else ""

    def profile_now(self) -> None:
        """Profile the open table (exact, no values kept) and show the result."""
        if self._workspace is None or self._preview is None:
            return
        artifact_id = self._preview.artifact_id
        self._profiles.profile(
            self._workspace, artifact_id, ProfileOptions(), active_client=self._scope
        )
        self._preview = self._previews.open(self._workspace, artifact_id, active_client=self._scope)
        self._issues = None
        self._meta = {}
        self._run()

    def header(self, column: str) -> str:
        found = self._column(column)
        if found is None:
            return column
        word = _type_word(found)
        if ColumnFlag.CANDIDATE_ID in found.flags:
            word += " · ID?"
        return f"{column}\n{word}"

    @property
    def selected_column(self) -> str | None:
        return self._selected

    def prepare_target(self) -> tuple[str, str | None] | None:
        """The open table and the selected column, for Open in Prepare, Add fix step and
        Exclude column (INT-018); None when no table is open."""
        if self._preview is None:
            return None
        return self._preview.artifact_id, self._selected

    def select_column(self, column: str) -> None:
        if column in self.all_columns():
            self._selected = column

    def column_title(self) -> str:
        found = self._column(self._selected)
        if found is None:
            return self._selected or ""
        return f"{found.name} inferred: {found.inferred_type.value}"

    def method_text(self) -> str:
        profile = self._profile()
        if profile is None:
            return ""
        if profile.method.kind == "exact":
            text = "Exact"
        else:
            text = f"Sampled: {profile.method.sample_size or 0:,} rows"
        return f"{text}, light" if profile.depth == "light" else text

    def profile_rows(self) -> list[tuple[str, str]]:
        found = self._column(self._selected)
        if found is None or self._preview is None:
            return []
        if found.min_length is None or found.max_length is None:
            length = "none"
        else:
            length = f"{found.min_length:,} to {found.max_length:,}"
        formats = self._preview.formats(found.name)
        return [
            ("Rows", f"{found.rows:,}"),
            ("Null or blank", f"{found.nulls + found.blanks:,}"),
            ("Unique", f"{found.distinct:,}"),
            ("Duplicates", f"{found.duplicates:,}"),
            ("Length", length),
            ("Formats", f"{formats.distinct:,}"),
        ]

    def formats(self) -> list[FormatRow]:
        """The selected column's shapes, most common first, then null or blank."""
        if self._preview is None or self._selected is None or not self.has_profile():
            return []
        column = self._selected
        found = self._preview.formats(column)
        base = found.values + found.missing
        rows = [
            FormatRow(
                f"{s.shape} · {s.count:,} ({_share(s.count, base)})",
                Drill(column=column, kind=DrillKind.SHAPE, shape=s.shape),
            )
            for s in found.shapes
        ]
        if found.other:
            rows.append(
                FormatRow(f"Other formats · {found.other:,} ({_share(found.other, base)})", None)
            )
        blank = Drill(column=column, kind=DrillKind.BLANK) if found.missing else None
        rows.append(
            FormatRow(f"Null or blank · {found.missing:,} ({_share(found.missing, base)})", blank)
        )
        return rows

    def _count(self, drill: Drill) -> int:
        assert self._preview is not None  # noqa: S101 - callers check
        return self._preview.page(GridQuery(drill=drill, columns=(), limit=1)).matched_rows

    def _mixed_format(self, column: ColumnProfile) -> IssueRow | None:
        assert self._preview is not None  # noqa: S101 - callers check
        if column.inferred_type is not InferredType.TEXT or ColumnFlag.CANDIDATE_ID in column.flags:
            return None
        found = self._preview.formats(column.name, limit=_MAX_FORMATS)
        if not 2 <= found.distinct <= _MAX_FORMATS or "9" not in found.shapes[0].shape:
            return None
        main = found.shapes[0]
        off = found.values - main.count
        drill = Drill(column=column.name, kind=DrillKind.NOT_SHAPE, shape=main.shape)
        text = (
            f"⚠ Mixed format {column.name}, {found.distinct} formats, {_rows(off)} off the main one"
        )
        return IssueRow(text, column.name, drill)

    def _column_issues(self, column: ColumnProfile) -> list[IssueRow]:
        name, flags = column.name, set(column.flags)
        issues: list[IssueRow] = []
        if ColumnFlag.MIXED_FORMAT in flags:
            drill = Drill(column=name, kind=DrillKind.OFF_TYPE, type=column.inferred_type)
            text = (
                f"⚠ Mixed type {name}, {_rows(self._count(drill))} not {column.inferred_type.value}"
            )
            issues.append(IssueRow(text, name, drill))
        mixed = self._mixed_format(column)
        if mixed is not None:
            issues.append(mixed)
        if ColumnFlag.CANDIDATE_ID in flags:
            drill = Drill(column=name, kind=DrillKind.REPEATED)
            repeats = self._count(drill)
            if repeats:
                issues.append(
                    IssueRow(f"Candidate ID {name}, {_rows(repeats)} repeat a value", name, drill)
                )
            else:
                issues.append(IssueRow(f"Candidate ID {name}", name, None))
        if ColumnFlag.ALL_NULL in flags:
            drill = Drill(column=name, kind=DrillKind.BLANK)
            issues.append(IssueRow(f"All null {name}, {_rows(self._count(drill))}", name, drill))
        if ColumnFlag.CONSTANT in flags:
            issues.append(IssueRow(f"Constant {name}", name, None))
        if ColumnFlag.HIGH_CARDINALITY in flags:
            issues.append(IssueRow(f"High cardinality {name}", name, None))
        return issues

    def issues(self) -> list[IssueRow]:
        """Findings in this table, column by column; each count opens its rows."""
        profile = self._profile()
        if profile is None:
            return []
        if self._issues is None:
            self._issues = [i for column in profile.columns for i in self._column_issues(column)]
        return list(self._issues)

    # The redesigned Data Explorer (INT-056)

    def title_text(self) -> str:
        """The open table's name, for the page title; empty when none is open."""
        if self._preview is None or not self._tables:
            return ""
        return _KIND_LABELS[self._tables[self._table_index].kind]

    def meta_text(self) -> str:
        """Rows, columns and when the open table was made, under the title."""
        if self._preview is None or not self._tables:
            return ""
        table = self._tables[self._table_index]
        when = table.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
        columns = len(self.all_columns())
        noun = "column" if columns == 1 else "columns"
        return f"{_rows(self._preview.rows)} · {columns:,} {noun} · made {when}"

    def _off_main_format(self, column: ColumnProfile) -> int:
        """Values off a text column's main digit shape when it reads as mixed format."""
        assert self._preview is not None  # noqa: S101 - callers check
        if column.inferred_type is not InferredType.TEXT or ColumnFlag.CANDIDATE_ID in column.flags:
            return 0
        found = self._preview.formats(column.name, limit=_MAX_FORMATS)
        if not 2 <= found.distinct <= _MAX_FORMATS or "9" not in found.shapes[0].shape:
            return 0
        return found.values - found.shapes[0].count

    def column_meta(self, column: str) -> ColumnMeta | None:
        """How the grid header draws ``column``: None until the table is profiled."""
        if column in self._meta:
            return self._meta[column]
        found = self._column(column)
        meta: ColumnMeta | None = None
        if found is not None:
            kind = column_kind(found)
            rows = found.rows
            filled_rows = max(0, rows - found.nulls - found.blanks)
            if kind is ColumnKind.MIXED:
                off = round(filled_rows * (1 - found.type_share))
            else:
                off = self._off_main_format(found)
            filled = filled_rows / rows if rows else 0.0
            flagged = min(off, filled_rows) / rows if rows else 0.0
            parts = [
                _KIND_WORDS[kind],
                f"{_percent(filled)} filled",
                f"{_percent(1 - filled)} missing",
            ]
            if off:
                parts.append(f"{_percent(flagged)} off the main format or type")
            meta = ColumnMeta(
                kind=kind,
                filled=filled - flagged,
                flagged=flagged,
                numeric=kind is ColumnKind.NUMBER,
                tooltip=f"{column}: " + ", ".join(parts),
            )
        self._meta[column] = meta
        return meta

    def kind_text(self) -> str:
        """The selected column's kind in words, with how it was profiled."""
        found = self._column(self._selected)
        if found is None:
            return ""
        method = self.method_text()
        word = _KIND_WORDS[column_kind(found)]
        return f"{word} · {method}" if method else word

    def stat_rows(self) -> list[tuple[str, str]]:
        """The inspector's figures for the selected column, as label and value."""
        found = self._column(self._selected)
        if found is None:
            return []
        missing = found.nulls + found.blanks
        values = dict(self.profile_rows())
        return [
            ("Total rows", values["Rows"]),
            ("Filled", f"{max(0, found.rows - missing):,}"),
            ("Missing", f"{missing:,}"),
            ("Unique", values["Unique"]),
            ("Duplicates", values["Duplicates"]),
            ("Length", values["Length"]),
            ("Formats", values["Formats"]),
        ]

    def format_bars(self) -> list[FormatBar]:
        """The selected column's formats with their shares, for the inspector's bars; the
        same rows, in the same order, as `formats`."""
        if self._preview is None or self._selected is None or not self.has_profile():
            return []
        column = self._selected
        found = self._preview.formats(column)
        base = found.values + found.missing

        def share(count: int) -> float:
            return count / base if base else 0.0

        bars = [
            FormatBar(
                s.shape,
                share(s.count),
                _share(s.count, base),
                Drill(column=column, kind=DrillKind.SHAPE, shape=s.shape),
            )
            for s in found.shapes
        ]
        if found.other:
            bars.append(
                FormatBar("Other formats", share(found.other), _share(found.other, base), None)
            )
        blank = Drill(column=column, kind=DrillKind.BLANK) if found.missing else None
        bars.append(
            FormatBar("Null or blank", share(found.missing), _share(found.missing, base), blank)
        )
        return bars

    def column_issues(self) -> list[IssueRow]:
        """The dataset's issues about the selected column."""
        return [issue for issue in self.issues() if issue.column == self._selected]

    def advice_text(self) -> str:
        return ADVICE

    # Drill-down

    def drill(self, drill: Drill) -> None:
        self._set(drill=drill, offset=0)

    def clear_drill(self) -> None:
        self._set(drill=None, offset=0)

    def drill_text(self) -> str:
        drill = self._query.drill
        if drill is None or self.page is None:
            return ""
        shown = f"Showing {self.page.matched_rows:,} {drill.column} rows"
        match drill.kind:
            case DrillKind.SHAPE:
                return f"{shown} shaped {drill.shape}"
            case DrillKind.NOT_SHAPE:
                return f"{shown} not shaped {drill.shape}"
            case DrillKind.BLANK:
                return f"{shown} that are null or blank"
            case DrillKind.OFF_TYPE:
                return f"{shown} that are not {drill.type}"
            case DrillKind.REPEATED:
                return f"{shown} that repeat a value"
