"""The privacy gate and its redacted evidence report (INT-142, SPEC §8.6).

A masked table starts unverified. The gate checks it against the policy that made it and
the table it came from; the report it keeps says Verified or Blocked, and why, in counts
and field names only. A reviewer then approves a verified report, which freezes the
masked table: the approval names the table's checksum and the policy's fingerprint, and
any later change to either voids it (back to Classified, §8.6).

A report is evidence for the reviewer, not proof of regulatory compliance.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, ClassVar, Final

from pydantic import Field, StringConstraints

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.masking import KEYED, digest_domain
from dataloaderpp.core.models import Count, _Contract
from dataloaderpp.core.privacy_policy import FieldRule, PolicyClassification, Strategy

GATE_VERSION: Final = "gate/1"
#: What a reviewer's label may be: a name or a role, never a record value.
Reviewer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]

SCAN_SCOPE: Final = (
    "Every row and every outgoing field of the masked table, compared row by row with the "
    "table it was masked from."
)
LIMITATIONS: Final = (
    "Made-up names are checked against the name pools in use now; pools from another "
    "Faker version show as unknown values.",
    "Kept fields are checked with the supported detectors only; free text is not read "
    "for names (local NER is not part of this release).",
    "ZIP3 does not merge small areas the way HIPAA Safe Harbor does.",
    "A redacted report is not proof of regulatory compliance.",
)


class GateState(StrEnum):
    """Where a masked table stands (§8.6)."""

    MASKED_UNVERIFIED = "masked_unverified"
    VERIFIED = "verified"
    BLOCKED = "blocked"
    MASKED_APPROVED = "masked_approved"
    #: Approved once, then the table or the policy changed: back to Classified.
    VOIDED = "voided"


class GateCheck(StrEnum):
    CHECKSUM = "checksum"
    POLICY = "policy"
    COVERAGE = "coverage"
    EXECUTION = "execution"
    OUTPUT_SHAPE = "output_shape"
    CARRY_OVER = "carry_over"
    UNIQUENESS = "uniqueness"
    CONSISTENCY = "consistency"
    KEPT_FIELDS = "kept_fields"


ALL_CHECKS: Final = tuple(GateCheck)


class GateSeverity(StrEnum):
    #: The table can't be verified.
    BLOCK = "block"
    #: Verified, but the reviewer has to look at it before approving.
    REVIEW = "review"
    INFO = "info"


class GateFinding(_Contract):
    check: GateCheck
    severity: GateSeverity
    field: str | None = None
    count: Count = 0
    #: The gate's own words: field names and counts, never a value.
    message: str = Field(min_length=1, max_length=300)


class FieldOutcome(_Contract):
    field: str
    classification: PolicyClassification
    strategy: Strategy
    status: str = Field(pattern=r"^(masked|kept|dropped)$")
    #: The token domain a keyed strategy mixed in (INT-143): two fields give matching
    #: made-up values only with the same strategy, domain, namespace and key.
    domain: str | None = None


class GateReport(_Contract):
    gate_version: str = GATE_VERSION
    state: GateState
    masked_artifact_id: str
    masked_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_artifact_id: str
    coverage_artifact_id: str
    policy_id: str
    policy_version: int
    policy_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: The policy's identity namespace and key reference (an opaque name, never the key),
    #: so a lookup can be checked against its parent's masking (INT-143).
    identity_namespace: str | None = None
    key_ref: str | None = None
    object_name: str
    rows: Count
    checks: tuple[GateCheck, ...] = ALL_CHECKS
    findings: tuple[GateFinding, ...] = ()
    fields: tuple[FieldOutcome, ...] = ()
    #: How many fields of each classification went out (§8.6 counts by category).
    categories: dict[str, int] = Field(default_factory=dict)
    scan_scope: str = SCAN_SCOPE
    limitations: tuple[str, ...] = LIMITATIONS
    created_at: datetime

    def blocking(self) -> tuple[GateFinding, ...]:
        return tuple(f for f in self.findings if f.severity is GateSeverity.BLOCK)

    def to_review(self) -> tuple[GateFinding, ...]:
        return tuple(f for f in self.findings if f.severity is GateSeverity.REVIEW)


class GateApproval(_Contract):
    gate_artifact_id: str
    masked_artifact_id: str
    masked_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: Reviewer
    #: Review findings the reviewer looked at and accepted.
    reviewed: Count = 0
    approved_at: datetime


def gate_state(findings: tuple[GateFinding, ...]) -> GateState:
    blocked = any(f.severity is GateSeverity.BLOCK for f in findings)
    return GateState.BLOCKED if blocked else GateState.VERIFIED


def approval_state(approval: GateApproval, *, sha256: str, fingerprint: str) -> GateState:
    """Approved while the frozen table and the policy are the ones approved; voided
    once either changed."""
    if approval.masked_sha256 == sha256 and approval.policy_fingerprint == fingerprint:
        return GateState.MASKED_APPROVED
    return GateState.VOIDED


def outcomes(plan: tuple[tuple[str, FieldRule], ...]) -> tuple[FieldOutcome, ...]:
    """What happened to each outgoing field, from the mask plan."""
    rows: list[FieldOutcome] = []
    for name, rule in plan:
        strategy = rule.strategy
        status = (
            "kept"
            if strategy is Strategy.KEEP
            else "dropped"
            if strategy is Strategy.DROP
            else "masked"
        )
        rows.append(
            FieldOutcome(
                field=name,
                classification=rule.classification,
                strategy=strategy,
                status=status,
                domain=digest_domain(rule) if strategy in KEYED else None,
            )
        )
    return tuple(rows)


class GateInputError(DataLoaderError):
    code: ClassVar[str] = "privacy_gate_input"

    def __init__(self, reason: str) -> None:
        super().__init__(f"The privacy gate can't check this: {reason}.")


class GateBlockedError(DataLoaderError):
    code: ClassVar[str] = "privacy_gate_blocked"

    def __init__(self, count: int) -> None:
        super().__init__(
            f"The gate report has {count} blocking finding(s); fix the policy or the input "
            "and run the gate again."
        )


class GateDraftPolicyError(DataLoaderError):
    """§8.7: a draft policy, a starter among them, is off until someone reviews it."""

    code: ClassVar[str] = "privacy_gate_draft_policy"

    def __init__(self) -> None:
        super().__init__(
            "The policy is still a draft, so it can't approve a masked table. Review every "
            'rule, set mode = "strict_sandbox", then mask and run the gate again.'
        )


class GateReviewRequiredError(DataLoaderError):
    code: ClassVar[str] = "privacy_gate_review_required"

    def __init__(self, count: int) -> None:
        super().__init__(
            f"The gate report has {count} finding(s) to review; look at them and confirm "
            "before approving."
        )


class GateStaleError(DataLoaderError):
    code: ClassVar[str] = "privacy_gate_stale"

    def __init__(self, what: str) -> None:
        super().__init__(f"The {what} changed after the gate ran; run the gate again.")
