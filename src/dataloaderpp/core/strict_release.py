"""Strict privacy release at load time (INT-143, REL-03, CON-04, AC-06, AC-07).

A workspace is strict when its own setting or its client's is on; the stricter wins
(STO-04). A strict workspace sends data to Salesforce only when all of these hold:

* the target org is verified and is a sandbox or a scratch org. Production, a Developer
  Edition org and an org with no verified binding are refused (CON-04: masked writes to
  production are disallowed, and an org of unknown type blocks a strict write);
* the table is a masked table whose newest privacy gate report is verified and approved,
  and whose bytes are still the ones approved, or a table cut from one whose rows are all,
  unchanged, rows of that approved table, on the same columns: Validate's clean rows, which
  Plan this load starts from (INT-088), or a retry table (§8.7: a retry against the frozen
  artifact that doesn't change the payload);
* the mapping sends no source record ID into a reference field (§8.4 rule 6): a reference
  takes a parent's key (a lookup) or a matched user, and a record type or other ID can be
  a typed constant, which belongs to the target org;
* a lookup's key column was masked the same way as the parent's key field, when an approved
  parent table is in the workspace, so the made-up keys still meet.

Errors name fields, never a value.
"""

from __future__ import annotations

from typing import ClassVar, Final

from dataloaderpp.core.bindings import VerifiedType
from dataloaderpp.core.errors import DataLoaderError

#: The org types a strict workspace may write to.
RELEASE_TYPES: Final = frozenset({VerifiedType.SANDBOX, VerifiedType.SCRATCH})


class StrictTargetError(DataLoaderError):
    """The target is production, a Developer Edition org or not verified yet."""

    code: ClassVar[str] = "strict_release_target"

    def __init__(self, verified: VerifiedType | None) -> None:
        found = "not verified yet" if verified is None else f"a {verified.value} org"
        super().__init__(
            f"This workspace is in strict privacy mode, and the target org is {found}. "
            "Strict mode loads only to a verified sandbox or scratch org."
        )


class StrictArtifactError(DataLoaderError):
    """The table isn't an approved masked table, or its clean or retry rows."""

    code: ClassVar[str] = "strict_release_artifact"

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            f"This workspace is in strict privacy mode, and {reason} Strict mode loads only a "
            "masked table whose privacy gate approval still matches it, or Validate's clean rows "
            "or a retry table cut from one."
        )


class StrictMappingError(DataLoaderError):
    """The mapping would send a source record ID, or a lookup key that can't meet its
    parent's masked key."""

    code: ClassVar[str] = "strict_release_mapping"


class StrictExportError(DataLoaderError):
    """A strict workspace's table that isn't an approved masked table (or its clean or
    retry rows) can't leave the workspace as a file (INT-149, INT-151)."""

    code: ClassVar[str] = "strict_export"

    def __init__(self, reason: str) -> None:
        self.reason = reason
        found = reason[:1].upper() + reason[1:]
        super().__init__(
            "This workspace is in strict privacy mode, so only an approved masked table can "
            f"leave it. {found}"
        )


__all__ = [
    "RELEASE_TYPES",
    "StrictArtifactError",
    "StrictExportError",
    "StrictMappingError",
    "StrictTargetError",
]
