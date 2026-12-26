"""Masking policy contracts and the coverage check (INT-138, PRV-04, PRV-06, SPEC §8.5).

A policy says, per object and field, how each outgoing field is classified and which
strategy masks it. In strict mode every outgoing field must be covered before anything
can go to a sandbox: a field the policy doesn't name is blocked or dropped
(``unknown_field_action``), except detected free text, which takes ``free_text_default``.

The policy holds an opaque key reference, never key material. Strategy names are checked
here; INT-140 runs them. A coverage report is bound to the policy's fingerprint and to the
table artifact it was checked against, so a changed policy or table needs a new check.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Final, Literal, Self

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.fake_data import is_required
from dataloaderpp.core.models import _Contract
from dataloaderpp.core.privacy import (
    CATEGORY_LABELS,
    DetectionReport,
    FieldDetection,
    SensitiveCategory,
)
from dataloaderpp.core.schema import ApiName, FieldInfo, ObjectDescribe

POLICY_SCHEMA_VERSION: Final = 1
MAX_POLICY_OBJECTS: Final = 200
MAX_POLICY_FIELDS: Final = 2000
#: Mask text, test-sink domains and similar settings stay short and readable.
MAX_SETTING: Final = 120
MAX_DATE_SHIFT_DAYS: Final = 3650
#: Email domains that never deliver (RFC 2606, RFC 6761). Any other domain must be marked
#: as an approved sink the organization controls (§8.3).
RESERVED_EMAIL_DOMAINS: Final = frozenset(
    {"example.invalid", "example.com", "example.org", "example.net", "example.test"}
)
_RESERVED_SUFFIXES: Final = (".invalid", ".test", ".example")

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,79}$")]
KeyRef = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]{0,39}/[a-z0-9][a-z0-9_.-]{0,59}$")
]
Setting = Annotated[str, StringConstraints(min_length=1, max_length=MAX_SETTING)]
Domain = Annotated[
    str,
    StringConstraints(
        min_length=4,
        max_length=120,
        pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$",
    ),
    AfterValidator(str.lower),
]


class PolicyInvalidError(DataLoaderError):
    code = "privacy_policy_invalid"


class PolicyMode(StrEnum):
    #: Every outgoing field must be covered; gaps block (PRV-04).
    STRICT_SANDBOX = "strict_sandbox"
    #: For writing a policy: gaps are reported but don't block.
    DRAFT = "draft"


class UnknownFieldAction(StrEnum):
    BLOCK = "block"
    DROP = "drop"


class FreeTextDefault(StrEnum):
    """PRV-06: free text is dropped, nulled or redacted whole unless a rule approves it."""

    DROP = "drop"
    NULL = "null"
    REDACT = "redact"


class PolicyClassification(StrEnum):
    DIRECT_IDENTIFIER = "direct_identifier"
    QUASI_IDENTIFIER = "quasi_identifier"
    SENSITIVE_IDENTIFIER = "sensitive_identifier"
    GOVERNMENT_IDENTIFIER = "government_identifier"
    FINANCIAL_IDENTIFIER = "financial_identifier"
    SENSITIVE_ATTRIBUTE = "sensitive_attribute"
    UNSTRUCTURED_SENSITIVE = "unstructured_sensitive"
    APPROVED_BUSINESS_ATTRIBUTE = "approved_business_attribute"
    NON_SENSITIVE = "non_sensitive"


#: Classifications that say the field needs no masking.
NOT_SENSITIVE: Final = frozenset(
    {PolicyClassification.APPROVED_BUSINESS_ATTRIBUTE, PolicyClassification.NON_SENSITIVE}
)


class Strategy(StrEnum):
    KEEP = "keep"
    DROP = "drop"
    NULL = "null"
    REDACT = "redact"
    SYNTHETIC_FIRST_NAME = "synthetic_first_name"
    SYNTHETIC_LAST_NAME = "synthetic_last_name"
    SYNTHETIC_FULL_NAME = "synthetic_full_name"
    SYNTHETIC_EMAIL = "synthetic_email"
    SYNTHETIC_PHONE = "synthetic_phone"
    SYNTHETIC_STREET = "synthetic_street"
    SYNTHETIC_CITY = "synthetic_city"
    SYNTHETIC_POSTAL_CODE = "synthetic_postal_code"
    SYNTHETIC_USERNAME = "synthetic_username"
    DETERMINISTIC_TOKEN = "deterministic_token"  # noqa: S105 - a strategy name
    APPROVED_TEST_FIXTURE = "approved_test_fixture"
    DATE_SHIFT = "date_shift"
    GENERALIZE = "generalize"
    BUCKET = "bucket"


#: What leaves no value in the field.
EMPTYING: Final = frozenset({Strategy.DROP, Strategy.NULL})
#: What gives every row the same value.
CONSTANT: Final = frozenset({Strategy.DROP, Strategy.NULL, Strategy.REDACT})
#: What free text may use without an explicit approval (PRV-06).
FREE_TEXT_SAFE: Final = frozenset({Strategy.DROP, Strategy.NULL, Strategy.REDACT})


class Granularity(StrEnum):
    YEAR = "year"
    MONTH = "month"
    AGE_BAND_5 = "age_band_5"
    AGE_BAND_10 = "age_band_10"
    ZIP3 = "zip3"
    STATE = "state"


class FieldRule(_Contract):
    classification: PolicyClassification
    strategy: Strategy
    #: Tokens with the same domain are the same across fields and objects (§8.4).
    token_domain: Slug | None = None
    #: Made-up values follow the person (the object's identity key) or the field's own
    #: value. "entity" applies only when the object names an identity key (INT-141).
    scope: Literal["entity", "value"] = "entity"
    unique: bool = False
    fixture_set: Slug | None = None
    on_exhaustion: Literal["block"] = "block"
    domain: Domain | None = None
    #: A non-reserved email domain is allowed only as a sink the organization controls.
    approved_sink: bool = False
    offset_days_min: int | None = Field(
        default=None, ge=-MAX_DATE_SHIFT_DAYS, le=MAX_DATE_SHIFT_DAYS
    )
    offset_days_max: int | None = Field(
        default=None, ge=-MAX_DATE_SHIFT_DAYS, le=MAX_DATE_SHIFT_DAYS
    )
    granularity: Granularity | None = None
    bucket_size: float | None = Field(default=None, gt=0)
    text: Setting | None = None
    #: Free text kept as it is only with an explicit approval (PRV-06).
    approved_free_text: bool = False

    @model_validator(mode="after")
    def _settings(self) -> Self:
        needed = _NEEDS.get(self.strategy)
        if needed is not None and getattr(self, needed) is None:
            raise ValueError(f"{self.strategy} needs a {needed}.")
        if self.strategy is Strategy.DATE_SHIFT:
            low, high = self.offset_days_min, self.offset_days_max
            if low is None or high is None or low > high or (low == 0 and high == 0):
                raise ValueError(
                    "date_shift needs offset_days_min and offset_days_max, min at most max, "
                    "and not both zero."
                )
        if self.strategy is Strategy.SYNTHETIC_EMAIL:
            _check_email_domain(self.domain, approved_sink=self.approved_sink)
        _check_kept(self)
        return self


_NEEDS: Final = {
    Strategy.DETERMINISTIC_TOKEN: "token_domain",
    Strategy.APPROVED_TEST_FIXTURE: "fixture_set",
    Strategy.GENERALIZE: "granularity",
    Strategy.BUCKET: "bucket_size",
}


def _check_email_domain(domain: str | None, *, approved_sink: bool) -> None:
    if domain is None or approved_sink:
        return
    reserved = domain in RESERVED_EMAIL_DOMAINS or any(
        domain.endswith(f".{name}") for name in RESERVED_EMAIL_DOMAINS
    )
    if reserved or domain.endswith(_RESERVED_SUFFIXES):
        return
    raise ValueError(
        "synthetic_email may use another domain only as an approved_sink the organization "
        "controls; the default is example.invalid."
    )


def _check_kept(rule: FieldRule) -> None:
    free_text = rule.classification is PolicyClassification.UNSTRUCTURED_SENSITIVE
    if free_text and rule.strategy not in FREE_TEXT_SAFE and not rule.approved_free_text:
        raise ValueError(
            "Free text can only be dropped, nulled or redacted unless approved_free_text is true."
        )
    approved = free_text and rule.approved_free_text
    if rule.classification not in NOT_SENSITIVE and rule.strategy is Strategy.KEEP and not approved:
        raise ValueError(
            "A sensitive field can't be kept as it is; classify it as "
            "approved_business_attribute or non_sensitive to keep it."
        )


class ObjectRules(_Contract):
    identity_key: ApiName | None = None
    fields: dict[ApiName, FieldRule] = Field(default_factory=dict, max_length=MAX_POLICY_FIELDS)

    def rule_for(self, name: str) -> tuple[str, FieldRule] | None:
        wanted = name.strip().lower()
        return next(((k, v) for k, v in self.fields.items() if k.lower() == wanted), None)


class MaskingPolicy(_Contract):
    schema_version: Literal[1] = POLICY_SCHEMA_VERSION
    policy_id: Slug
    policy_version: int = Field(ge=1)
    mode: PolicyMode = PolicyMode.STRICT_SANDBOX
    identity_namespace: Slug
    #: An opaque reference to the masking key (INT-139), never the key itself.
    key_ref: KeyRef
    unknown_field_action: UnknownFieldAction = UnknownFieldAction.BLOCK
    free_text_default: FreeTextDefault = FreeTextDefault.DROP
    allow_raw_export: bool = False
    objects: dict[ApiName, ObjectRules] = Field(default_factory=dict, max_length=MAX_POLICY_OBJECTS)

    @model_validator(mode="after")
    def _strict(self) -> Self:
        if self.mode is PolicyMode.STRICT_SANDBOX and self.allow_raw_export:
            raise ValueError("A strict_sandbox policy can't allow raw export.")
        names = [n.lower() for n in self.objects]
        if len(names) != len(set(names)):
            raise ValueError("Each object may appear once, whatever its case.")
        for rules in self.objects.values():
            fields = [n.lower() for n in rules.fields]
            if len(fields) != len(set(fields)):
                raise ValueError("Each field may appear once per object, whatever its case.")
        return self

    def fingerprint(self) -> str:
        """SHA-256 of the policy's canonical JSON: any change gives a new fingerprint."""
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def rules_for(self, object_name: str) -> ObjectRules | None:
        wanted = object_name.lower()
        return next((v for k, v in self.objects.items() if k.lower() == wanted), None)


class CoverageSource(StrEnum):
    POLICY = "policy"
    FREE_TEXT_DEFAULT = "free_text_default"
    UNKNOWN_FIELD_ACTION = "unknown_field_action"


class Severity(StrEnum):
    BLOCKING = "blocking"
    WARNING = "warning"
    INFO = "info"


class FindingCode(StrEnum):
    UNCLASSIFIED = "unclassified"
    DROPPED_UNKNOWN = "dropped_unknown"
    FREE_TEXT_DEFAULTED = "free_text_defaulted"
    REQUIRED_EMPTIED = "required_emptied"
    UNIQUE_CONSTANT = "unique_constant"
    KEPT_BUT_DETECTED = "kept_but_detected"
    KEPT_BUT_ORG_LABELLED = "kept_but_org_labelled"
    IDENTITY_KEY_MISSING = "identity_key_missing"
    SOURCE_RECORD_ID = "source_record_id"
    UNUSED_RULE = "unused_rule"
    OBJECT_NOT_IN_POLICY = "object_not_in_policy"


class Finding(_Contract):
    code: FindingCode
    severity: Severity
    #: A column of the table, or a field the policy names; None for the whole object.
    field: str | None = None
    message: str


class FieldCoverage(_Contract):
    field: str
    source: CoverageSource
    classification: PolicyClassification | None = None
    strategy: Strategy | None = None


class CoverageReport(_Contract):
    policy_id: Slug
    policy_version: int
    policy_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    mode: PolicyMode
    object_name: ApiName
    artifact_id: str | None = None
    fields: tuple[FieldCoverage, ...]
    findings: tuple[Finding, ...]

    @property
    def passed(self) -> bool:
        """Nothing blocks. In draft mode nothing ever blocks, but the findings still show."""
        return not any(f.severity is Severity.BLOCKING for f in self.findings)


_FREE_TEXT_STRATEGY: Final = {
    FreeTextDefault.DROP: Strategy.DROP,
    FreeTextDefault.NULL: Strategy.NULL,
    FreeTextDefault.REDACT: Strategy.REDACT,
}


def _blocking(mode: PolicyMode) -> Severity:
    return Severity.BLOCKING if mode is PolicyMode.STRICT_SANDBOX else Severity.WARNING


def _uncovered(
    policy: MaskingPolicy, name: str, detected: FieldDetection | None
) -> tuple[FieldCoverage, Finding]:
    """How a field the policy doesn't name is handled."""
    free_text = detected is not None and any(
        c.category is SensitiveCategory.FREE_TEXT for c in detected.candidates
    )
    if free_text:
        strategy = _FREE_TEXT_STRATEGY[policy.free_text_default]
        return (
            FieldCoverage(
                field=name,
                source=CoverageSource.FREE_TEXT_DEFAULT,
                classification=PolicyClassification.UNSTRUCTURED_SENSITIVE,
                strategy=strategy,
            ),
            Finding(
                code=FindingCode.FREE_TEXT_DEFAULTED,
                severity=Severity.INFO,
                field=name,
                message=f"Looks like free text, so the default applies: {strategy}.",
            ),
        )
    if policy.unknown_field_action is UnknownFieldAction.DROP:
        return (
            FieldCoverage(
                field=name, source=CoverageSource.UNKNOWN_FIELD_ACTION, strategy=Strategy.DROP
            ),
            Finding(
                code=FindingCode.DROPPED_UNKNOWN,
                severity=Severity.INFO,
                field=name,
                message="Not in the policy, so it is dropped.",
            ),
        )
    return (
        FieldCoverage(field=name, source=CoverageSource.UNKNOWN_FIELD_ACTION),
        Finding(
            code=FindingCode.UNCLASSIFIED,
            severity=_blocking(policy.mode),
            field=name,
            message="Not in the policy. Classify it and choose a strategy.",
        ),
    )


def _kept_findings(name: str, detected: FieldDetection | None) -> list[Finding]:
    """A kept field that detection or the org calls sensitive: worth a second look."""
    findings: list[Finding] = []
    if detected is None:
        return findings
    if detected.candidates:
        best = detected.candidates[0]
        label = CATEGORY_LABELS[best.category].lower()
        findings.append(
            Finding(
                code=FindingCode.KEPT_BUT_DETECTED,
                severity=Severity.WARNING,
                field=name,
                message=f"Kept as it is, but it looks like {label} ({best.level} confidence).",
            )
        )
    if detected.org is not None and detected.org.marked:
        findings.append(
            Finding(
                code=FindingCode.KEPT_BUT_ORG_LABELLED,
                severity=Severity.WARNING,
                field=name,
                message="Kept as it is, but the org labels this field as sensitive.",
            )
        )
    return findings


def _schema_findings(
    name: str, strategy: Strategy, info: FieldInfo | None, *, unique_rule: bool, gap: Severity
) -> list[Finding]:
    findings: list[Finding] = []
    if info is not None and strategy in EMPTYING and is_required(info):
        findings.append(
            Finding(
                code=FindingCode.REQUIRED_EMPTIED,
                severity=gap,
                field=name,
                message=f"Required by Salesforce, but the policy would {strategy} it.",
            )
        )
    if strategy in CONSTANT and ((info is not None and info.unique) or unique_rule):
        findings.append(
            Finding(
                code=FindingCode.UNIQUE_CONSTANT,
                severity=gap,
                field=name,
                message=f"Must be unique, but {strategy} gives every row the same value.",
            )
        )
    if strategy is Strategy.KEEP and info is not None and info.type.lower() in _RECORD_ID_TYPES:
        findings.append(
            Finding(
                code=FindingCode.SOURCE_RECORD_ID,
                severity=Severity.WARNING,
                field=name,
                message=(
                    "Keeps source record IDs, which don't exist in another org; map the "
                    "reference through a key unless the target is a copy of the source org."
                ),
            )
        )
    return findings


_RECORD_ID_TYPES: Final = frozenset({"id", "reference"})


def _rule_findings(rules: ObjectRules, outgoing: Sequence[str]) -> list[Finding]:
    sent = {n.lower() for n in outgoing}
    findings = [
        Finding(
            code=FindingCode.UNUSED_RULE,
            severity=Severity.INFO,
            field=name,
            message="The policy names this field, but the table doesn't have it.",
        )
        for name in rules.fields
        if name.lower() not in sent
    ]
    if rules.identity_key is not None and rules.identity_key.lower() not in sent:
        findings.append(
            Finding(
                code=FindingCode.IDENTITY_KEY_MISSING,
                severity=Severity.WARNING,
                field=rules.identity_key,
                message="The identity key isn't in the table, so records can't be matched "
                "across objects.",
            )
        )
    return findings


def check_coverage(
    policy: MaskingPolicy,
    object_name: str,
    outgoing: Sequence[str],
    *,
    detection: DetectionReport | None = None,
    describe: ObjectDescribe | None = None,
    artifact_id: str | None = None,
) -> CoverageReport:
    """Check that every ``outgoing`` field of ``object_name`` is covered by ``policy``.

    ``detection`` (INT-136, INT-137) points out sensitive fields the policy keeps;
    ``describe`` gives required and unique fields, so dropping a required field or giving
    a unique field one value for every row is caught before masking runs.
    """
    gap = _blocking(policy.mode)
    rules = policy.rules_for(object_name)
    found = {f.field_id.lower(): f for f in detection.fields} if detection is not None else {}
    described = {f.name.lower(): f for f in describe.fields} if describe is not None else {}
    findings: list[Finding] = []
    covered: list[FieldCoverage] = []
    if rules is None:
        findings.append(
            Finding(
                code=FindingCode.OBJECT_NOT_IN_POLICY,
                severity=gap,
                message="The policy has no rules for this object.",
            )
        )
    for name in outgoing:
        detected = found.get(name.lower())
        rule = rules.rule_for(name) if rules is not None else None
        if rule is None:
            coverage, finding = _uncovered(policy, name, detected)
            covered.append(coverage)
            findings.append(finding)
            if coverage.strategy is None:
                continue
            strategy = coverage.strategy
        else:
            strategy = rule[1].strategy
            covered.append(
                FieldCoverage(
                    field=name,
                    source=CoverageSource.POLICY,
                    classification=rule[1].classification,
                    strategy=strategy,
                )
            )
            if strategy is Strategy.KEEP:
                findings.extend(_kept_findings(name, detected))
        findings.extend(
            _schema_findings(
                name,
                strategy,
                described.get(name.lower()),
                unique_rule=rule is not None and rule[1].unique,
                gap=gap,
            )
        )
    if rules is not None:
        findings.extend(_rule_findings(rules, outgoing))
    return CoverageReport(
        policy_id=policy.policy_id,
        policy_version=policy.policy_version,
        policy_fingerprint=policy.fingerprint(),
        mode=policy.mode,
        object_name=object_name,
        artifact_id=artifact_id,
        fields=tuple(covered),
        findings=tuple(findings),
    )
