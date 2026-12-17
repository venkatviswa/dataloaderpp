"""Value checks before a load (INT-027, VAL-03, VAL-05, VAL-07, LDS-10).

A preflight reads each mapped value to test it and records only where it failed: the
row's lineage number, the field and a check code. Counts, reports, diagnostics files,
errors and logs never hold a value.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Final, Self

from pydantic import Field, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.load_settings import DateOrder, TimeZoneName
from dataloaderpp.core.mapping import MappingReport, Readiness, worst
from dataloaderpp.core.models import Count, _Contract
from dataloaderpp.core.schema import (
    ApiName,
    FieldInfo,
    ObjectDescribe,
    RecordTypeId,
    RecordTypePicklists,
)

ROW_CHECKS: Final[dict[str, Readiness]] = {
    "required_blank": Readiness.BLOCKED,
    "key_blank": Readiness.BLOCKED,
    "duplicate_key": Readiness.BLOCKED,
    "bad_id": Readiness.BLOCKED,
    "id_wrong_object": Readiness.BLOCKED,
    "too_long": Readiness.BLOCKED,
    "not_a_number": Readiness.BLOCKED,
    "not_a_whole_number": Readiness.BLOCKED,
    "number_too_large": Readiness.BLOCKED,
    "too_many_decimals": Readiness.WARNING,
    "bad_date": Readiness.BLOCKED,
    "bad_datetime": Readiness.BLOCKED,
    "datetime_without_zone": Readiness.BLOCKED,
    "datetime_ambiguous": Readiness.BLOCKED,
    "datetime_nonexistent": Readiness.BLOCKED,
    "bad_boolean": Readiness.BLOCKED,
    "bad_email": Readiness.BLOCKED,
    "picklist_value_invalid": Readiness.BLOCKED,
    "picklist_value_unlisted": Readiness.WARNING,
    "dependent_value_invalid": Readiness.BLOCKED,
    "dependent_value_unlisted": Readiness.WARNING,
    "record_type_unavailable": Readiness.BLOCKED,
    "address_code_in_name": Readiness.BLOCKED,
    "address_name_unlisted": Readiness.BLOCKED,
    "state_code_needs_country": Readiness.BLOCKED,
}

DIAGNOSTIC_COLUMNS: Final = ("field", "code")


class RowState(StrEnum):
    READY = "ready"
    WARNING = "warning"
    BLOCKED = "blocked"


class PreflightOptions(_Contract):
    """Picklist values by record type (UI API, INT-024) and the record type assumed for a
    row that names none. Without either, describe's active values are used. The source time
    zone and date order come from the plan's load settings (INT-034, LDS-04)."""

    record_types: tuple[RecordTypePicklists, ...] = ()
    default_record_type: RecordTypeId | None = None
    source_time_zone: TimeZoneName | None = None
    date_order: DateOrder = DateOrder.YMD

    @model_validator(mode="after")
    def _one_set_per_record_type(self) -> Self:
        ids = [item.record_type_id[:15] for item in self.record_types]
        if len(set(ids)) != len(ids):
            raise ValueError("one picklist set per record type")
        return self


CheckCode = Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]


class CheckCount(_Contract):
    code: CheckCode
    field: ApiName
    readiness: Readiness
    rows: Count


class PreflightReport(_Contract):
    """The mapping's own findings, then the value checks: rows by state and counts by check
    and field. ``readiness`` is the worst of the two."""

    readiness: Readiness
    mapping: MappingReport
    rows: Count = 0
    rows_ready: Count = 0
    rows_warning: Count = 0
    rows_blocked: Count = 0
    counts: tuple[CheckCount, ...] = ()


class PreflightTableError(DataLoaderError):
    code = "preflight_not_a_table"

    def __init__(self) -> None:
        super().__init__("That file is not a workspace table: it has no lineage column first.")


def combined_readiness(mapping: MappingReport, counts: tuple[CheckCount, ...]) -> Readiness:
    """The worst of the mapping's readiness and every check that found a row."""
    return worst([mapping.readiness, *(count.readiness for count in counts if count.rows)])


_ADDRESS_ENDINGS: Final = ("state", "country")


def address_code_field(describe: ObjectDescribe, name: str) -> FieldInfo | None:
    """The Code picklist beside a state or country name field (BillingState and
    BillingStateCode) when the org has state and country picklists on, else None (INT-099).
    With them on, the name field takes only a listed full name and the code goes in the
    Code field."""
    if not name.lower().endswith(_ADDRESS_ENDINGS):
        return None
    wanted = f"{name}code".lower()
    for field in describe.fields:
        if field.name.lower() == wanted and field.type == "picklist":
            return field
    return None


def row_state(readinesses: list[Readiness]) -> RowState:
    """Blocked by any blocking finding, a warning by any warning, otherwise ready."""
    state = worst(readinesses)
    if state is Readiness.BLOCKED:
        return RowState.BLOCKED
    if state is Readiness.PASS_LOCAL:
        return RowState.READY
    return RowState.WARNING


__all__ = [
    "DIAGNOSTIC_COLUMNS",
    "ROW_CHECKS",
    "CheckCount",
    "PreflightOptions",
    "PreflightReport",
    "PreflightTableError",
    "RowState",
    "address_code_field",
    "combined_readiness",
    "row_state",
]
