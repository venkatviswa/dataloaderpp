"""Match a column of users' emails, usernames or federation IDs to the target org's users
(INT-118, XREF-01, XREF-03, XREF-04, DEC-12).

Most migrations carry owners as the source user's email. ``build_user_match`` reads the
target org's users that have each distinct key from the file, in bounded read-only batches,
and records one outcome per key: one active user (matched), several active users
(ambiguous), only inactive users (inactive) or none (missing). With a default owner, the
plan's user or queue takes every key of an owner field that didn't match, and
``check_default_owner`` refuses a queue where the owner field takes users only; nothing
ever falls back to the user running the load.

``user_match_fields`` names the mapping's entries that match users, ``pick_tables`` finds
the saved table each one uses, ``apply_user_match`` gives each row's check code and target
ID, and ``user_match_counts`` says how many rows and keys came out each way. Reports and
logs hold counts only (XREF-09).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from collections.abc import Mapping as AbcMapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final

import polars as pl

from dataloaderpp.core.lookups import batches
from dataloaderpp.core.mapping import FieldEntry, Mapping, Operation
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.xref import (
    QUEUE_PREFIX,
    USER_KEY_FIELDS,
    USER_MATCH_KEYS,
    DefaultOwnerNotAllowedError,
    ReferenceQuery,
    ReferenceReader,
    ReferenceRecord,
    UserKey,
    UserMatchEntry,
    UserMatchTable,
    XrefStatus,
    parse_default_owner,
    user_match_key,
)
from dataloaderpp.engines.xref import resolve_default_owner

_LOG = logging.getLogger(__name__)
#: The objects a field must be able to point at for its column to be matched as users.
_USER_OBJECTS: Final = frozenset({"User"})


def can_match_users(describe: ObjectDescribe, field_name: str) -> bool:
    """Whether ``field_name`` is a lookup that takes users, such as OwnerId."""
    found = next(
        (info for info in describe.fields if info.name.lower() == field_name.lower()), None
    )
    return found is not None and bool(_USER_OBJECTS & set(found.reference_to))


def user_match_fields(mapping: Mapping) -> tuple[FieldEntry, ...]:
    """The entries whose column holds users' keys. A delete sends only IDs."""
    if mapping.operation is Operation.DELETE:
        return ()
    return tuple(entry for entry in mapping.fields if entry.match_user_by is not None)


def _key(entry: FieldEntry) -> UserKey:
    return USER_MATCH_KEYS[entry.match_user_by or "email"]


def distinct_keys(values: Iterable[str | None]) -> list[str]:
    """The file's keys as they are compared: trimmed, lower case, blanks left out, sorted."""
    return sorted({key for value in values if (key := user_match_key(value or ""))})


def _text(record: ReferenceRecord, name: str) -> str | None:
    value = record.get(name)
    return value.strip() or None if isinstance(value, str) else None


def _outcome(key: str, found: Sequence[ReferenceRecord]) -> UserMatchEntry:
    active = [record for record in found if record.get("IsActive") is True]
    ids = [str(record["Id"]) for record in (active or found) if isinstance(record.get("Id"), str)]
    if len(active) == 1 and ids:
        return UserMatchEntry(key=key, target_id=ids[0], status=XrefStatus.MATCHED)
    if len(active) > 1:
        return UserMatchEntry(key=key, status=XrefStatus.AMBIGUOUS)
    if ids:
        return UserMatchEntry(key=key, target_id=ids[0], status=XrefStatus.INACTIVE)
    return UserMatchEntry(key=key, status=XrefStatus.MISSING)


def build_user_match(
    values: Iterable[str | None],
    entry: FieldEntry,
    reader: ReferenceReader,
    *,
    target_org_id: str,
    default_owner: str | None,
    built_at: datetime,
) -> UserMatchTable:
    """Match the distinct keys in ``values`` to the target org's users by the entry's key,
    and resolve the default owner (a user by username, or a queue) when there is one.
    Every query is a bounded read; nothing is written to the org."""
    user_key = _key(entry)
    key_field = USER_KEY_FIELDS[user_key]
    keys = distinct_keys(values)
    by_key: dict[str, list[ReferenceRecord]] = {}
    for batch in batches(keys):
        query = ReferenceQuery(
            object_name="User",
            fields=("Id", key_field, "IsActive"),
            key_field=key_field,
            values=tuple(batch),
        )
        for record in reader.read(query):
            held = _text(record, key_field)
            if held is not None:
                by_key.setdefault(user_match_key(held), []).append(record)
    default_id = None
    if default_owner is not None:
        default_id = resolve_default_owner(parse_default_owner(default_owner), reader)
    table = UserMatchTable(
        field=entry.target,
        source_column=entry.source or "",
        user_key=user_key,
        target_org_id=target_org_id,
        default_owner=default_owner,
        default_owner_id=default_id,
        entries=tuple(_outcome(key, by_key.get(key, ())) for key in keys),
        built_at=built_at,
    )
    log_event(
        _LOG,
        logging.INFO,
        "user_match.built",
        keys=len(keys),
        matched=sum(item.status is XrefStatus.MATCHED for item in table.entries),
        default_owner=default_id is not None,
    )
    return table


def check_default_owner(table: UserMatchTable, describe: ObjectDescribe) -> None:
    """Refuse a queue as the default owner of an owner field that takes users only, as
    translation does (DEC-12). Other fields never take the default owner."""
    if table.default_owner_id is None or not table.default_owner_id.startswith(QUEUE_PREFIX):
        return
    if table.field.lower() != "ownerid":
        return
    found = next((info for info in describe.fields if info.name.lower() == "ownerid"), None)
    if found is not None and "Group" not in found.reference_to:
        raise DefaultOwnerNotAllowedError


def fits(table: UserMatchTable, entry: FieldEntry, mapping: Mapping, org_id: str | None) -> bool:
    """Whether ``table`` was built for this entry, this mapping's default owner and (when
    known) this org."""
    return (
        table.field.lower() == entry.target.lower()
        and table.source_column == entry.source
        and table.user_key is _key(entry)
        and table.default_owner == mapping.default_owner
        and (org_id is None or table.target_org_id[:15] == org_id[:15])
    )


def pick_tables(
    tables: Sequence[UserMatchTable], mapping: Mapping, *, org_id: str | None = None
) -> dict[str, UserMatchTable]:
    """The newest saved table for each matching entry, by target field in lower case.
    An entry with no table that fits is left out."""
    picked: dict[str, UserMatchTable] = {}
    for entry in user_match_fields(mapping):
        fitting = [table for table in tables if fits(table, entry, mapping, org_id)]
        if fitting:
            picked[entry.target.lower()] = max(fitting, key=lambda table: table.built_at)
    return picked


def apply_user_match(
    values: pl.Series, table: UserMatchTable | None
) -> tuple[pl.Series, pl.Series]:
    """Each row's check code (null when it matched or is blank) and target ID. With no
    table, every non-blank row is unchecked."""
    text = values.cast(pl.String).fill_null("")
    distinct = text.unique().to_list()
    outcomes: dict[str, tuple[str | None, str | None]] = {}
    for value in distinct:
        if table is None:
            outcomes[value] = ("xref_unchecked", None) if user_match_key(value) else (None, None)
        else:
            outcomes[value] = table.outcome(value)
    codes = {value: outcome[0] for value, outcome in outcomes.items()}
    ids = {value: outcome[1] for value, outcome in outcomes.items()}
    code = text.replace_strict(codes, default=None, return_dtype=pl.String)
    record_id = text.replace_strict(ids, default=None, return_dtype=pl.String)
    return code.alias("code"), record_id.alias("target_id")


@dataclass(frozen=True, slots=True)
class UserMatchCounts:
    """How a column came out: rows matched to one user, rows that took the default owner,
    and the distinct keys that matched several users, no active user or no user."""

    matched_rows: int = 0
    defaulted_rows: int = 0
    ambiguous_keys: int = 0
    inactive_keys: int = 0
    missing_keys: int = 0
    unchecked_rows: int = 0

    @property
    def unmatched_keys(self) -> int:
        return self.ambiguous_keys + self.inactive_keys + self.missing_keys


def user_match_counts(values: pl.Series, table: UserMatchTable | None) -> UserMatchCounts:
    """The counts the Map page shows for one column (board 06)."""
    code, _ = apply_user_match(values, table)
    frame = pl.DataFrame({"key": values.cast(pl.String).fill_null(""), "code": code})
    frame = frame.with_columns(pl.col("key").str.strip_chars().str.to_lowercase())
    filled = frame.filter(pl.col("key") != "")
    statuses: AbcMapping[str, XrefStatus] = {}
    if table is not None:
        statuses = {entry.key: entry.status for entry in table.entries}
    unmatched = {key: statuses.get(key) for key in filled["key"].unique().to_list()}
    return UserMatchCounts(
        matched_rows=filled.filter(pl.col("code").is_null()).height,
        defaulted_rows=filled.filter(pl.col("code") == "xref_default_owner").height,
        ambiguous_keys=sum(status is XrefStatus.AMBIGUOUS for status in unmatched.values()),
        inactive_keys=sum(status is XrefStatus.INACTIVE for status in unmatched.values()),
        missing_keys=sum(status is XrefStatus.MISSING for status in unmatched.values()),
        unchecked_rows=filled.filter(pl.col("code") == "xref_unchecked").height,
    )


def unmatched_keys(
    values: pl.Series, table: UserMatchTable
) -> tuple[tuple[str, XrefStatus | None, int], ...]:
    """Each distinct key that didn't match one active user, with its status (None for a
    key the table doesn't hold) and its row count, sorted by key. Shown on this computer
    only, beside the Map page's counts; never logged."""
    keys = values.cast(pl.String).fill_null("").str.strip_chars().str.to_lowercase()
    counted = keys.filter(keys != "").value_counts(sort=False)
    statuses = {entry.key: entry.status for entry in table.entries}
    found = [
        (key, statuses.get(key), rows)
        for key, rows in counted.iter_rows()
        if statuses.get(key) is not XrefStatus.MATCHED
    ]
    return tuple(sorted(found))


__all__ = [
    "UserMatchCounts",
    "apply_user_match",
    "build_user_match",
    "can_match_users",
    "check_default_owner",
    "distinct_keys",
    "fits",
    "pick_tables",
    "unmatched_keys",
    "user_match_counts",
    "user_match_fields",
]
