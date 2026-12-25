"""Make up rows for one object, from the Import page (INT-135, boards 39 and 40).

The presenter behind the dialog: which objects the environment's saved schema lists,
what a choice of object and fields would fill and leave out, and the make itself, through
the same fake data service as `dlpp fake`. The preview is the plan the engine will use, so
the counts the dialog shows come from the actual field list, never a fixed number.

Nothing here talks to an org except Refresh schema, which reads one object's fields
through the environment's saved sign-in, read-only, as Map's Load fields does. Values are
never shown: the dialog names fields, kinds and counts.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from dataloaderpp.application.fake_data import FakeData
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.fake_data import (
    LOCALES,
    MAX_ROWS,
    MAX_SEED,
    MIN_ROWS,
    SKIP_TEXT,
    FakeColumn,
    FakeDataNothingToFillError,
    FakeKind,
    FakePlan,
    FakeRequest,
    SkipReason,
    plan_fake_fields,
)
from dataloaderpp.core.schema import ObjectDescribe, SchemaNotCachedError
from dataloaderpp.core.workspace import check_environment_scope
from dataloaderpp.ui.mapping_view import TargetPort, age_words

#: The country each locale's names and addresses come from, in the dialog's words.
COUNTRIES: Final = {
    "en_US": "United States",
    "en_GB": "United Kingdom",
    "en_CA": "Canada",
    "en_AU": "Australia",
    "en_IN": "India",
    "de_DE": "Germany",
    "fr_FR": "France",
    "es_ES": "Spain",
}
DEFAULT_ROWS: Final = 500
FOOTER_NOTE: Final = (
    "Nothing is sent to Salesforce. You get a new table to map, check and load like any "
    "file. The people aren't real."
)
ALL_REQUIRED: Final = "Every required field can be filled."

#: What a filled field is made as, by kind, in the dialog's words (board 39).
_MADE_AS: Final = {
    FakeKind.FIRST_NAME: "one made-up person per row",
    FakeKind.LAST_NAME: "one made-up person per row",
    FakeKind.COMPANY: "made-up company names",
    FakeKind.RECORD_NAME: "made-up names",
    FakeKind.JOB_TITLE: "made-up job titles",
    FakeKind.EMAIL: "unique, always @example.com",
    FakeKind.PHONE: "555-0100 to 555-0199",
    FakeKind.URL: "always www.example.com",
    FakeKind.PICKLIST: "active picklist values",
    FakeKind.MULTIPICKLIST: "active picklist values",
    FakeKind.BOOLEAN: "true or false",
    FakeKind.INTEGER: "dates and numbers that fit",
    FakeKind.DECIMAL: "dates and numbers that fit",
    FakeKind.PERCENT: "dates and numbers that fit",
    FakeKind.DATE: "dates and numbers that fit",
    FakeKind.DATETIME: "dates and numbers that fit",
    FakeKind.TIME: "dates and numbers that fit",
    FakeKind.TEXT: "made-up words that fit the length",
    FakeKind.TEXTAREA: "made-up words that fit the length",
    FakeKind.UNIQUE_TEXT: "unique",
}
_ADDRESS_KINDS: Final = frozenset(
    {
        FakeKind.STREET,
        FakeKind.CITY,
        FakeKind.STATE,
        FakeKind.STATE_CODE,
        FakeKind.POSTAL_CODE,
        FakeKind.COUNTRY,
        FakeKind.COUNTRY_CODE,
    }
)
_ADDRESS: Final = "one address; the postal code matches the state"

#: Each reason a field is left out, as a short group label (board 39).
LEFT_OUT_LABELS: Final = {
    SkipReason.LOOKUP: "Lookups",
    SkipReason.NOT_CREATEABLE: "You can't create them",
    SkipReason.ACCESS_UNKNOWN: "The saved schema doesn't say",
    SkipReason.FORMULA: "Formula",
    SkipReason.AUTO_NUMBER: "Auto number",
    SkipReason.FILLED_BY_CODE: "State and Country text (codes are filled)",
    SkipReason.UNSUPPORTED_TYPE: "Field types the app can't make",
    SkipReason.GEOLOCATION: "Map coordinates",
    SkipReason.NO_PICKLIST_VALUES: "Picklists with no active values",
    SkipReason.CONTROLLER_NOT_FILLED: "Dependent picklists whose controller is empty",
    SkipReason.OPTIONAL: "Optional",
    SkipReason.TOO_SHORT_FOR_UNIQUE: "Unique but too short for this many rows",
}


class FakeMaker(Protocol):
    def make(
        self,
        workspace_id: str,
        describe: ObjectDescribe,
        request: FakeRequest,
        *,
        active_client: str | None,
    ) -> FakeData: ...


ClientOf = Callable[[str], str]


class Blocked(StrEnum):
    """Why the dialog can't offer objects yet (board 40 C)."""

    NO_ENVIRONMENT = "no_environment"
    NOT_SAVED = "not_saved"


@dataclass(frozen=True, slots=True)
class Objects:
    """The objects a person can make rows for, or why there are none to show."""

    names: tuple[str, ...]
    blocked: Blocked | None = None
    title: str = ""
    text: str = ""


@dataclass(frozen=True, slots=True)
class FilledGroup:
    fields: tuple[str, ...]
    made_as: str


@dataclass(frozen=True, slots=True)
class LeftOutGroup:
    reason: SkipReason
    label: str
    fields: tuple[str, ...]
    why: str

    @property
    def text(self) -> str:
        return f"{self.label} ({', '.join(self.fields)})"


@dataclass(frozen=True, slots=True)
class Preview:
    """What a make would fill and leave out, from the plan the engine uses."""

    object_name: str
    filled: tuple[FilledGroup, ...] = ()
    left_out: tuple[LeftOutGroup, ...] = ()
    required_missing: tuple[str, ...] = ()
    saved: str = ""
    #: Set when the object's fields can't be previewed: the object isn't saved, or the app
    #: can fill none of its fields.
    problem: str = ""
    refresh: bool = False

    @property
    def fill_count(self) -> int:
        return sum(len(group.fields) for group in self.filled)

    @property
    def leave_count(self) -> int:
        return sum(len(group.fields) for group in self.left_out)

    @property
    def fills_text(self) -> str:
        return f"Fills {_fields(self.fill_count)}"

    @property
    def leaves_text(self) -> str:
        return f"Leaves out {self.leave_count}"

    @property
    def can_make(self) -> bool:
        return not self.problem and self.fill_count > 0

    @property
    def warning(self) -> str:
        """Board 40 B: required fields the rows can't fill, and what that means."""
        missing = self.required_missing
        if not missing:
            return ""
        names = _join(missing)
        verb = "is" if len(missing) == 1 else "are"
        reasons = {
            group.label.lower()
            for group in self.left_out
            if any(name in group.fields for name in missing)
        }
        why = f" ({', '.join(sorted(reasons))})" if reasons else ""
        them = "it" if len(missing) == 1 else "them"
        return (
            f"{names} {verb} required and can't be made up{why}. A load of these rows would "
            f"fail. You can still make the rows and fill {them} yourself in Map: map a column "
            "of parent IDs, or give one value."
        )


@dataclass(frozen=True, slots=True)
class Made:
    """Board 40 A: what was made, in counts and names only."""

    data: FakeData
    object_name: str

    @property
    def rows(self) -> int:
        return self.data.imported.rows

    @property
    def table_id(self) -> str:
        return self.data.imported.table.id

    @property
    def summary(self) -> str:
        filled = len(self.data.plan.columns)
        rows = f"{self.rows:,} row{'' if self.rows == 1 else 's'}"
        return f"Made {rows} with {_fields(filled)} filled. Nothing was loaded."

    @property
    def chips(self) -> tuple[str, ...]:
        rows = f"{self.rows:,} row{'' if self.rows == 1 else 's'}"
        return ("Made up", rows, f"seed {self.data.request.seed}")

    @property
    def facts(self) -> tuple[tuple[str, str], ...]:
        plan = self.data.plan
        left = len(plan.skipped)
        return (
            ("Names and addresses", COUNTRIES[self.data.request.locale]),
            ("Left out", f"{_fields(left)}" if left else "nothing"),
            ("Made with", f"Faker {self.data.faker_version}"),
        )

    @property
    def missing_text(self) -> str:
        missing = [item.field for item in self.data.plan.required_missing]
        if not missing:
            return ""
        return f"Required with no value, so a load would fail on them: {_join(missing)}."


def _fields(count: int) -> str:
    return f"{count:,} field{'' if count == 1 else 's'}"


def _join(names: tuple[str, ...] | list[str]) -> str:
    if len(names) <= 2:
        return " and ".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def draw_seed() -> int:
    """A new seed, shown in the dialog so the same rows can be made again."""
    return secrets.randbelow(MAX_SEED + 1)


def _made_as(column: FakeColumn) -> str:
    if column.kind in _ADDRESS_KINDS:
        return _ADDRESS
    if column.kind in (FakeKind.PICKLIST, FakeKind.MULTIPICKLIST) and column.controller:
        return f"values allowed by {column.controller}"
    if column.kind is FakeKind.UNIQUE_TEXT and column.field.external_id:
        return "unique (external ID)"
    return _MADE_AS[column.kind]


def filled_groups(plan: FakePlan) -> tuple[FilledGroup, ...]:
    """The plan's columns grouped by what they're made as, in the plan's order; each
    address prefix is its own group."""
    order: list[tuple[str, str]] = []
    fields: dict[tuple[str, str], list[str]] = {}
    for column in plan.columns:
        made_as = _made_as(column)
        prefix = (column.address or "") if column.kind in _ADDRESS_KINDS else ""
        key = (made_as, prefix)
        if key not in fields:
            order.append(key)
            fields[key] = []
        fields[key].append(column.name)
    return tuple(FilledGroup(tuple(fields[key]), key[0]) for key in order)


def left_out_groups(plan: FakePlan) -> tuple[LeftOutGroup, ...]:
    """The skipped fields grouped by reason, in the order of ``LEFT_OUT_LABELS``."""
    by_reason: dict[SkipReason, list[str]] = {}
    for item in plan.skipped:
        by_reason.setdefault(item.reason, []).append(item.field)
    return tuple(
        LeftOutGroup(reason, LEFT_OUT_LABELS[reason], tuple(by_reason[reason]), SKIP_TEXT[reason])
        for reason in LEFT_OUT_LABELS
        if reason in by_reason
    )


class FakeRowsPresenter:
    """The Make up rows dialog's state and actions, over the Mapping page's target port
    and the fake data service."""

    def __init__(self, target: TargetPort, maker: FakeMaker, client_of: ClientOf) -> None:
        self._target = target
        self._maker = maker
        self._client_of = client_of

    def objects(self, environment_id: str | None, label: str) -> Objects:
        """The createable objects the environment's saved schema lists, by name."""
        if environment_id is None:
            return Objects(
                (),
                Blocked.NO_ENVIRONMENT,
                "Pick an environment first",
                "Made-up rows come from the fields saved for an environment. Pick one in "
                "the tree on the left.",
            )
        not_saved = Objects(
            (),
            Blocked.NOT_SAVED,
            f"Connect to {label} once first",
            "Made-up rows come from the fields saved when you connect. Nothing is read from "
            "Salesforce while rows are made.",
        )
        session = self._target(environment_id, False)
        if session is None:
            return not_saved
        try:
            listed = session.schema.objects().objects
        except SchemaNotCachedError:
            return not_saved
        names = sorted((o.name for o in listed if o.createable), key=str.casefold)
        return Objects(tuple(names))

    def preview(
        self, environment_id: str, label: str, object_name: str, *, required_only: bool
    ) -> Preview:
        """What a make of ``object_name`` would fill and leave out, from its saved fields."""
        session = self._target(environment_id, False)
        if session is None:
            return Preview(object_name, problem=f"Connect to {label} once first.")
        try:
            describe = session.schema.describe(object_name)
        except SchemaNotCachedError:
            return Preview(
                object_name,
                problem=(
                    f"{object_name}'s fields aren't saved for {label} yet. Refresh schema "
                    "reads them, read-only."
                ),
                refresh=True,
            )
        saved = age_words(session.schema.age(object_name))
        saved_text = f"Schema saved for {label}" + (f", {saved}" if saved else "")
        try:
            plan = plan_fake_fields(describe, required_only=required_only)
        except FakeDataNothingToFillError as error:
            return Preview(object_name, saved=saved_text, problem=str(error))
        return Preview(
            object_name,
            filled=filled_groups(plan),
            left_out=left_out_groups(plan),
            required_missing=tuple(item.field for item in plan.required_missing),
            saved=saved_text,
        )

    def refresh_schema(self, environment_id: str, label: str, object_name: str) -> str:
        """Read ``object_name``'s fields through the saved sign-in, read-only, and save
        them. Blocking, so the dialog calls it off the window's thread."""
        session = self._target(environment_id, True)
        if session is None:
            raise DataLoaderError(f"Connect to {label} once first. Nothing was read.")
        if not object_name:
            listed = session.schema.objects().objects
            count = sum(1 for o in listed if o.createable)
            return f"Saved {count:,} objects from {label}."
        fresh = session.schema.describe(object_name, refresh=True)
        return f"Saved {object_name}'s {len(fresh.fields):,} fields from {label}."

    def make(
        self,
        workspace_id: str,
        workspace_client: str | None,
        environment_id: str,
        object_name: str,
        request: FakeRequest,
        *,
        active_client: str | None,
    ) -> Made:
        """Make the rows and store them as a new table of the workspace. Blocking, so the
        dialog calls it off the window's thread. An environment of another client is
        refused before anything is made, as in `dlpp fake` (ENV-09)."""
        check_environment_scope(workspace_client, self._client_of(environment_id))
        session = self._target(environment_id, False)
        if session is None:
            raise SchemaNotCachedError
        describe = session.schema.describe(object_name)
        data = self._maker.make(workspace_id, describe, request, active_client=active_client)
        return Made(data, object_name)


__all__ = [
    "ALL_REQUIRED",
    "COUNTRIES",
    "DEFAULT_ROWS",
    "FOOTER_NOTE",
    "LOCALES",
    "MAX_ROWS",
    "MIN_ROWS",
    "Blocked",
    "FakeRowsPresenter",
    "FilledGroup",
    "LeftOutGroup",
    "Made",
    "Objects",
    "Preview",
    "draw_seed",
    "filled_groups",
    "left_out_groups",
]
