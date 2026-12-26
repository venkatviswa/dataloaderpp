"""The Mask step's words and rules (INT-144, boards 41 to 43).

Qt-free. The Mask page reviews the fields of one table (board 41), edits the client's
masking policy (board 42), runs masking, checks the masked table with the privacy gate,
approves it, and turns strict privacy on or off (board 43). Everything goes through the
same services as ``dlpp privacy``.

Nothing here shows a record value. A field's evidence is the scan's redacted shapes, in
which every digit is 9 and every letter A or a. Nothing is sent to Salesforce.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from dataloaderpp.application.environments import RegistryService
from dataloaderpp.application.privacy import (
    COVERAGE_STEP,
    GATE_STEP,
    MASK_STEP,
    STARTERS,
    ClientPolicyService,
    CoverageService,
    DetectionService,
    MaskingService,
    MaskKeyService,
    MaskRun,
    PrivacyGateService,
    parse_fixtures,
)
from dataloaderpp.application.privacy import STEP_VERSION as SCAN_STEP
from dataloaderpp.application.transforms.service import MASK_PREFIX
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.masking import FixtureSet
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.privacy import CATEGORY_LABELS, DetectionReport, FieldDetection
from dataloaderpp.core.privacy_gate import (
    ALL_CHECKS,
    GateCheck,
    GateReport,
    GateSeverity,
    GateState,
)
from dataloaderpp.core.privacy_policy import (
    NOT_SENSITIVE,
    CoverageReport,
    FieldRule,
    FreeTextDefault,
    Granularity,
    MaskingPolicy,
    PolicyClassification,
    PolicyInvalidError,
    PolicyMode,
    Severity,
    Strategy,
    UnknownFieldAction,
)
from dataloaderpp.ui.home_view import table_label

NOTHING_SENT: Final = "Nothing is sent to Salesforce."
EVIDENCE_NOTE: Final = (
    "Every digit shows as 9 and every letter as A or a, so no real value is shown. "
    "Real values never leave this computer."
)
NO_POLICY: Final = "This client has no masking policy yet. Start from a starter policy."
NO_TABLE: Final = "Import a table first: Mask works on a table of this workspace."
NO_TABLE_MADE: Final = "No table was made."


def _sentence(text: str) -> str:
    """A masking error as a sentence: some are worded as clauses, with no capital or full
    stop, so they can follow a field name elsewhere."""
    text = text.strip()
    if not text:
        return text
    text = text[0].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else f"{text}."


STARTER_OFF: Final = "Off until reviewed"
ROTATE_NOTE: Final = (
    "Rotating starts a new namespace: the same person gets different made-up values "
    "from then on, and earlier masked tables won't match new ones."
)
STRICT_EXPLAINED: Final = (
    "With strict privacy on, a load needs a masked table the privacy gate approved. "
    "Quick Load stays off for this client."
)
STRICT_REFUSES: Final = (
    "Loading an unmasked table: refused, approve a masked table first.",
    "Loading to a production org: refused while strict privacy is on.",
    "Loading to a Developer Edition org: refused while strict privacy is on.",
)
APPROVE_FREEZE: Final = (
    "Approving freezes this table: if the table or the policy changes, the approval no "
    "longer counts and the gate has to check it again."
)

CLASSIFICATION_WORDS: Final = {
    PolicyClassification.DIRECT_IDENTIFIER: "Direct identifier",
    PolicyClassification.QUASI_IDENTIFIER: "Quasi-identifier",
    PolicyClassification.SENSITIVE_IDENTIFIER: "Sensitive identifier",
    PolicyClassification.GOVERNMENT_IDENTIFIER: "Government ID",
    PolicyClassification.FINANCIAL_IDENTIFIER: "Financial identifier",
    PolicyClassification.SENSITIVE_ATTRIBUTE: "Sensitive attribute",
    PolicyClassification.UNSTRUCTURED_SENSITIVE: "Free text",
    PolicyClassification.APPROVED_BUSINESS_ATTRIBUTE: "Business attribute",
    PolicyClassification.NON_SENSITIVE: "Not sensitive",
}
STRATEGY_WORDS: Final = {
    Strategy.KEEP: "Keep as it is",
    Strategy.DROP: "Drop the field",
    Strategy.NULL: "Leave it empty",
    Strategy.REDACT: "Replace with [REDACTED]",
    Strategy.SYNTHETIC_FIRST_NAME: "Made-up first name",
    Strategy.SYNTHETIC_LAST_NAME: "Made-up last name",
    Strategy.SYNTHETIC_FULL_NAME: "Made-up full name",
    Strategy.SYNTHETIC_EMAIL: "Made-up email",
    Strategy.SYNTHETIC_PHONE: "Made-up phone",
    Strategy.SYNTHETIC_STREET: "Made-up street",
    Strategy.SYNTHETIC_CITY: "Made-up city",
    Strategy.SYNTHETIC_POSTAL_CODE: "Made-up postal code",
    Strategy.SYNTHETIC_USERNAME: "Made-up username",
    Strategy.DETERMINISTIC_TOKEN: "Same token for the same value",
    Strategy.APPROVED_TEST_FIXTURE: "Approved fixtures",
    Strategy.DATE_SHIFT: "Shift the date",
    Strategy.GENERALIZE: "Generalize",
    Strategy.BUCKET: "Round into ranges",
}
MODE_WORDS: Final = {PolicyMode.STRICT_SANDBOX: "Strict sandbox", PolicyMode.DRAFT: "Draft"}
UNKNOWN_WORDS: Final = {UnknownFieldAction.BLOCK: "Block", UnknownFieldAction.DROP: "Drop it"}
FREE_TEXT_WORDS: Final = {
    FreeTextDefault.DROP: "Drop",
    FreeTextDefault.NULL: "Empty",
    FreeTextDefault.REDACT: "[REDACTED]",
}
#: The gate's checks in board 43's words.
CHECK_WORDS: Final = {
    GateCheck.CHECKSUM: "Checksum",
    GateCheck.POLICY: "Policy",
    GateCheck.COVERAGE: "Coverage",
    GateCheck.EXECUTION: "Masking ran",
    GateCheck.OUTPUT_SHAPE: "Output shape",
    GateCheck.CARRY_OVER: "No source values left",
    GateCheck.UNIQUENESS: "Unique fields",
    GateCheck.CONSISTENCY: "Same person",
    GateCheck.KEPT_FIELDS: "Kept fields",
}
GATE_BANNERS: Final = {
    GateState.MASKED_UNVERIFIED: "Not checked yet. Check the masked table with the privacy gate.",
    GateState.VERIFIED: "Verified. Every check passed. Approve the table to load it in strict mode.",
    GateState.BLOCKED: "Blocked. Fix what the checks found, mask again, then check again.",
    GateState.MASKED_APPROVED: "Approved. This masked table can be loaded in strict mode.",
    GateState.VOIDED: (
        "The approval no longer counts: the table or the policy changed. Check it again."
    ),
}

#: Settings a strategy needs, filled with a default the person can change in the file.
_DEFAULT_GRANULARITY: Final = Granularity.YEAR
_DEFAULT_BUCKET: Final = 10.0
_DEFAULT_SHIFT: Final = 30


def _slug(text: str) -> str:
    cleaned = "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return (cleaned or "field")[:80]


@dataclass(frozen=True, slots=True)
class MaskServices:
    """The services the Mask page uses, the same ones ``dlpp privacy`` uses."""

    workspaces: WorkspaceService
    registry: RegistryService
    detection: DetectionService
    coverage: CoverageService
    masking: MaskingService
    gate: PrivacyGateService
    policies: ClientPolicyService
    keys: MaskKeyService


@dataclass(frozen=True, slots=True)
class TableOption:
    artifact_id: str
    label: str


@dataclass(frozen=True, slots=True)
class FieldRow:
    """One row of board 41's table."""

    field: str
    found: str
    evidence: str
    classification: str
    strategy: str
    status: str
    blocks: bool
    changed: bool
    sensitive: bool


@dataclass(frozen=True, slots=True)
class FieldDetail:
    """The side panel for the selected field (board 41)."""

    field: str
    found_as: str
    detector: str
    matched: str
    salesforce: str
    evidence: tuple[str, ...]
    classification: PolicyClassification | None
    strategy: Strategy | None
    source: str
    findings: tuple[str, ...]
    changed: bool


@dataclass(frozen=True, slots=True)
class StarterRow:
    name: str
    title: str
    covers: str
    state: str


@dataclass(frozen=True, slots=True)
class CheckRow:
    check: str
    state: str
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GateView:
    banner: str
    state: GateState
    checks: tuple[CheckRow, ...]
    to_review: int
    can_approve: bool
    reason: str


class MaskPresenter:
    """The Mask page over the privacy services."""

    def __init__(self, services: MaskServices) -> None:
        self._s = services
        self._reset()

    def _reset(self) -> None:
        self._workspace_id: str | None = None
        self._scope: str | None = None
        self._client_id: str | None = None
        self._source_id: str | None = None
        self._object = ""
        self._scan: DetectionReport | None = None
        self._scan_id: str | None = None
        self._coverage: CoverageReport | None = None
        self._coverage_id: str | None = None
        self._before: dict[str, FieldRule | None] = {}
        self._fixtures: dict[str, FixtureSet] = {}
        self._run: MaskRun | None = None
        self._failure: str | None = None
        self._masked_id: str | None = None
        self._gate: GateReport | None = None

    # The workspace and its tables -------------------------------------------------------

    @property
    def workspace_id(self) -> str | None:
        return self._workspace_id

    @property
    def client_id(self) -> str | None:
        return self._client_id

    def _artifacts(self) -> list[Artifact]:
        if self._workspace_id is None:
            return []
        return self._s.workspaces.list_artifacts(self._workspace_id, active_client=self._scope)

    def show_workspace(self, workspace_id: str | None, scope: str | None) -> None:
        """Start over on ``workspace_id``: its newest table to mask, its last scan and the
        client's policy."""
        self._reset()
        self._workspace_id = workspace_id
        self._scope = scope
        if workspace_id is None:
            return
        workspace = self._s.workspaces.get(workspace_id, active_client=scope)
        self._client_id = workspace.client_id
        tables = self.tables()
        if tables:
            self._source_id = tables[0].artifact_id
        policy = self.policy()
        if policy is not None and policy.objects:
            self._object = next(iter(policy.objects))
        self._restore()

    def tables(self) -> tuple[TableOption, ...]:
        """The tables that can be masked, newest first: not masked ones or issue rows."""
        found = [
            a
            for a in self._artifacts()
            if (label := table_label(a.step_version)) is not None
            and not (a.step_version or "").startswith(MASK_PREFIX)
            and label != "Validated issue rows"
        ]
        found.sort(key=lambda a: (a.created_at, a.id), reverse=True)
        return tuple(
            TableOption(a.id, f"{table_label(a.step_version)} · {a.row_count or 0:,} rows")
            for a in found
        )

    @property
    def source_id(self) -> str | None:
        return self._source_id

    def set_source(self, artifact_id: str) -> None:
        if artifact_id == self._source_id:
            return
        self._source_id = artifact_id
        self._clear_results()
        self._restore()

    def _clear_results(self) -> None:
        self._scan = self._coverage = None
        self._scan_id = self._coverage_id = None
        self._run = None
        self._failure = None
        self._masked_id = None
        self._gate = None

    def _newest(self, step: str, parent: str | None) -> Artifact | None:
        found = [a for a in self._artifacts() if a.step_version == step and a.parent_id == parent]
        return max(found, key=lambda a: (a.created_at, a.id), default=None)

    def _restore(self) -> None:
        """Pick up the source table's last scan and its newest masked table."""
        if self._workspace_id is None or self._source_id is None:
            return
        scan = self._newest(SCAN_STEP, self._source_id)
        if scan is not None:
            body = self._s.workspaces.read_artifact(
                self._workspace_id, scan.id, active_client=self._scope
            )
            self._scan = DetectionReport.model_validate_json(body)
            self._scan_id = scan.id
        masked = self._newest(MASK_STEP, self._source_id)
        self._masked_id = None if masked is None else masked.id
        if masked is not None:
            report = self._newest(GATE_STEP, masked.id)
            if report is not None:
                body = self._s.workspaces.read_artifact(
                    self._workspace_id, report.id, active_client=self._scope
                )
                self._gate = GateReport.model_validate_json(body)
        if self._scan is not None and self.policy() is not None and self._object:
            self._safe_check()

    # The policy ---------------------------------------------------------------------------

    def policy(self) -> MaskingPolicy | None:
        if self._client_id is None:
            return None
        return self._s.policies.policy(self._client_id)

    def _policy(self) -> MaskingPolicy:
        if self._client_id is None:
            raise PolicyInvalidError("Masking needs a workspace in a client.")
        return self._s.policies.require(self._client_id)

    def policy_line(self) -> str:
        """Board 42's heading line: the policy, its version and who uses it."""
        policy = self.policy()
        if policy is None:
            return NO_POLICY
        mode = MODE_WORDS[policy.mode]
        return (
            f"{policy.policy_id} v{policy.policy_version} · {mode} · "
            "used by every workspace of this client"
        )

    def starters(self) -> tuple[StarterRow, ...]:
        policy = self.policy()
        rows = []
        for starter in STARTERS:
            if policy is not None and policy.policy_id in {starter.name, f"starter-{starter.name}"}:
                state = (
                    "Reviewed, in use"
                    if policy.mode is PolicyMode.STRICT_SANDBOX
                    else f"In use · {STARTER_OFF}"
                )
            else:
                state = STARTER_OFF
            rows.append(StarterRow(starter.name, starter.title, starter.covers, state))
        return tuple(rows)

    def start_policy(self, starter: str) -> MaskingPolicy:
        if self._client_id is None:
            raise PolicyInvalidError("A policy belongs to a client: open a client's workspace.")
        policy = self._s.policies.start(self._client_id, starter)
        if not self._object and policy.objects:
            self._object = next(iter(policy.objects))
        return policy

    def objects(self) -> tuple[str, ...]:
        policy = self.policy()
        names = list(policy.objects) if policy is not None else []
        if self._object and self._object not in names:
            names.append(self._object)
        return tuple(names)

    @property
    def object_name(self) -> str:
        return self._object

    def set_object(self, name: str) -> None:
        name = name.strip()
        if name == self._object:
            return
        self._object = name
        self._coverage = None
        self._coverage_id = None
        if self._scan is not None:
            self._safe_check()

    def settings(self) -> tuple[PolicyMode, UnknownFieldAction, FreeTextDefault] | None:
        policy = self.policy()
        if policy is None:
            return None
        return policy.mode, policy.unknown_field_action, policy.free_text_default

    def set_settings(
        self,
        *,
        mode: PolicyMode | None = None,
        unknown_field_action: UnknownFieldAction | None = None,
        free_text_default: FreeTextDefault | None = None,
    ) -> MaskingPolicy:
        policy = self._s.policies.set_settings(
            self._policy_client(),
            mode=mode,
            unknown_field_action=unknown_field_action,
            free_text_default=free_text_default,
        )
        self._recheck()
        return policy

    def _policy_client(self) -> str:
        if self._client_id is None:
            raise PolicyInvalidError("A policy belongs to a client: open a client's workspace.")
        return self._client_id

    def export_text(self) -> str:
        """The rules file as kept, for Export policy file."""
        text = self._s.policies.text(self._policy_client())
        if text is None:
            raise PolicyInvalidError(NO_POLICY)
        return text

    def import_file(self, path: Path) -> MaskingPolicy:
        """Take a rules file edited outside the app; a bad file changes nothing."""
        policy = self._s.policies.replace(
            self._policy_client(), path.read_text(encoding="utf-8", errors="replace")
        )
        self._recheck()
        return policy

    def key_line(self) -> str:
        policy = self.policy()
        if policy is None or self._client_id is None:
            return ""
        state = (
            "in the keychain" if self._s.keys.exists(self._client_id, policy) else "not made yet"
        )
        return f"Namespace {policy.identity_namespace} · key {state}"

    def has_key(self) -> bool:
        policy = self.policy()
        return (
            policy is not None
            and self._client_id is not None
            and self._s.keys.exists(self._client_id, policy)
        )

    def create_key(self) -> None:
        self._s.keys.create(self._policy_client(), self._policy())

    def rotate_key(self) -> MaskingPolicy:
        """A key for a new namespace (the old one plus a version number) and the policy
        that uses it."""
        client = self._policy_client()
        policy = self._policy()
        base, _, number = policy.identity_namespace.rpartition("-v")
        namespace = (
            f"{base}-v{int(number) + 1}"
            if base and number.isdigit()
            else f"{policy.identity_namespace}-v2"
        )
        rotated = self._s.keys.rotate(client, policy, namespace)
        kept = self._s.policies.save(client, rotated)
        self._recheck()
        return kept

    # Scan and coverage --------------------------------------------------------------------

    def scan(self) -> DetectionReport:
        """Scan every value of the source table, then check the policy covers it."""
        if self._workspace_id is None or self._source_id is None:
            raise PolicyInvalidError(NO_TABLE)
        result = self._s.detection.scan(
            self._workspace_id, self._source_id, active_client=self._scope
        )
        self._scan = result.report
        self._scan_id = result.artifact.id
        if self.policy() is not None and self._object:
            self.check()
        return result.report

    def _safe_check(self) -> None:
        try:
            self.check()
        except DataLoaderError:
            self._coverage = None
            self._coverage_id = None

    def _recheck(self) -> None:
        if self._scan is not None and self._object:
            self._safe_check()

    def check(self) -> CoverageReport:
        if self._workspace_id is None or self._source_id is None:
            raise PolicyInvalidError(NO_TABLE)
        if not self._object:
            raise PolicyInvalidError("Pick the Salesforce object this table is for.")
        report = self._s.coverage.check(
            self._workspace_id,
            self._source_id,
            self._policy(),
            self._object,
            scan_artifact_id=self._scan_id,
            active_client=self._scope,
        )
        made = self._newest(COVERAGE_STEP, self._source_id)
        self._coverage = report
        self._coverage_id = None if made is None else made.id
        return report

    @property
    def scanned(self) -> bool:
        return self._scan is not None

    def header(self) -> str:
        """Board 41's heading line: the table, its rows, and that every value was scanned."""
        if self._source_id is None:
            return NO_TABLE
        option = next((t for t in self.tables() if t.artifact_id == self._source_id), None)
        label = option.label if option is not None else "Table"
        if self._scan is None:
            return f"{label} · not scanned yet"
        return f"{label} · every value scanned"

    def _detections(self) -> dict[str, FieldDetection]:
        if self._scan is None:
            return {}
        return {f.field_id.lower(): f for f in self._scan.fields}

    def _blocking(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        if self._coverage is None:
            return found
        for finding in self._coverage.findings:
            if finding.severity is Severity.BLOCKING and finding.field is not None:
                found.setdefault(finding.field.lower(), []).append(finding.message)
        return found

    def rows(self, *, only_blocking: bool = False) -> tuple[FieldRow, ...]:
        """Board 41's table: sensitive or covered-by-rule fields first; plain kept fields
        are counted in ``kept_line``."""
        if self._coverage is None:
            return ()
        detections = self._detections()
        blocking = self._blocking()
        rows: list[FieldRow] = []
        for entry in self._coverage.fields:
            key = entry.field.lower()
            detection = detections.get(key)
            flagged = detection is not None and detection.flagged
            plain = (
                not flagged
                and entry.classification in NOT_SENSITIVE
                and key not in blocking
                and key not in self._before
            )
            if plain:
                continue
            blocks = key in blocking
            if only_blocking and not blocks:
                continue
            rows.append(
                FieldRow(
                    field=entry.field,
                    found=_found(detection),
                    evidence=_evidence(detection),
                    classification=(
                        CLASSIFICATION_WORDS[entry.classification]
                        if entry.classification is not None
                        else "Choose…"
                    ),
                    strategy=(
                        STRATEGY_WORDS[entry.strategy] if entry.strategy is not None else "Choose…"
                    ),
                    status="Blocks" if blocks else "Covered",
                    blocks=blocks,
                    changed=key in self._before,
                    sensitive=flagged,
                )
            )
        rows.sort(key=lambda r: (not r.blocks, not r.sensitive, r.field.lower()))
        return tuple(rows)

    def kept_line(self) -> str:
        """How many fields aren't sensitive and stay as they are (board 41's last row)."""
        if self._coverage is None:
            return ""
        shown = {r.field for r in self.rows()}
        kept = sum(1 for f in self._coverage.fields if f.field not in shown)
        if kept == 0:
            return ""
        word = "field" if kept == 1 else "fields"
        return f"{kept:,} more {word} not sensitive: kept as they are"

    def coverage_line(self) -> str:
        if self._coverage is None:
            return "Scan the table to see which fields the policy covers."
        total = len(self._coverage.fields)
        blocked = len(self._blocking())
        return f"{total - blocked:,} of {total:,} fields covered"

    def warning(self) -> str:
        """Board 41's warning line, empty when nothing blocks."""
        blocked = len(self._blocking())
        if blocked == 0:
            return ""
        what = "1 field needs" if blocked == 1 else f"{blocked:,} fields need"
        return f"{what} a choice. In strict mode an unchosen field blocks masking."

    def detail(self, field: str) -> FieldDetail | None:
        if self._coverage is None:
            return None
        entry = next((f for f in self._coverage.fields if f.field.lower() == field.lower()), None)
        if entry is None:
            return None
        detection = self._detections().get(field.lower())
        best = detection.best if detection is not None else None
        org = detection.org if detection is not None else None
        salesforce = "Not labelled in Salesforce"
        if org is not None and org.marked:
            parts = [p for p in (org.level, ", ".join(org.compliance)) if p]
            salesforce = " · ".join(parts)
        source = {
            "policy": "Set in the policy",
            "free_text_default": "The policy's free text default",
            "unknown_field_action": "The policy's rule for unknown fields",
        }[entry.source.value]
        return FieldDetail(
            field=entry.field,
            found_as=CATEGORY_LABELS[best.category] if best is not None else "Nothing found",
            detector="" if best is None else f"{best.detector_id} v{best.detector_version}",
            matched=(
                ""
                if best is None
                else f"Matched {best.match_count:,} of {best.scanned_count:,} values ({best.level})"
            ),
            salesforce=salesforce,
            evidence=() if best is None else best.evidence,
            classification=entry.classification,
            strategy=entry.strategy,
            source=source,
            findings=tuple(self._blocking().get(field.lower(), ())),
            changed=field.lower() in self._before,
        )

    def fixture_line(self, field: str) -> str:
        """For Approved fixtures: how many values the field needs and how many the set has."""
        policy = self.policy()
        rules = policy.rules_for(self._object) if policy is not None else None
        found = rules.rule_for(field) if rules is not None else None
        if found is None or found[1].fixture_set is None:
            return ""
        needed = 0
        detection = self._detections().get(field.lower())
        if detection is not None:
            needed = detection.scanned_count
        fixtures = self._fixtures.get(found[1].fixture_set)
        left = "no set added yet" if fixtures is None else f"{len(fixtures.values):,} in the set"
        return f"Approved fixtures ({needed:,} needed, {left})"

    def set_rule(
        self, field: str, classification: PolicyClassification, strategy: Strategy
    ) -> MaskingPolicy:
        """Keep the choice for ``field`` in the client's policy and check coverage again.
        A strategy that needs a setting gets a default the policy file can change."""
        client = self._policy_client()
        policy = self._policy()
        rules = policy.rules_for(self._object)
        found = rules.rule_for(field) if rules is not None else None
        previous = found[1] if found is not None else None
        rule = _rule(field, classification, strategy, previous)
        kept = self._s.policies.set_rule(client, self._object, field, rule)
        self._before.setdefault(field.lower(), previous)
        self._recheck()
        return kept

    def undo(self, field: str) -> MaskingPolicy | None:
        """Put back the rule the field had before this session's changes."""
        key = field.lower()
        if key not in self._before:
            return None
        previous = self._before.pop(key)
        client = self._policy_client()
        policy = self._policy()
        objects = dict(policy.objects)
        name = next((k for k in objects if k.lower() == self._object.lower()), None)
        if name is not None:
            rules = objects[name]
            fields = {k: v for k, v in rules.fields.items() if k.lower() != key}
            if previous is not None:
                original = next((k for k in rules.fields if k.lower() == key), field)
                fields[original] = previous
            objects[name] = rules.model_copy(update={"fields": fields})
        kept = self._s.policies.save(
            client, MaskingPolicy.model_validate(policy.model_dump() | {"objects": objects})
        )
        self._recheck()
        return kept

    # Fixtures and the run -----------------------------------------------------------------

    def add_fixtures(self, path: Path) -> FixtureSet:
        """An approved fixture set from a file, kept for this session (as
        ``--fixtures``)."""
        found = parse_fixtures(path.read_text(encoding="utf-8", errors="replace"))
        self._fixtures[found.set_id] = found
        return found

    def fixture_sets(self) -> tuple[str, ...]:
        return tuple(sorted(self._fixtures))

    def can_run(self) -> tuple[bool, str]:
        if self.policy() is None:
            return False, NO_POLICY
        if self._source_id is None:
            return False, NO_TABLE
        if self._coverage is None:
            return False, "Scan the table first."
        if not self._coverage.passed:
            blocked = len(self._blocking())
            fields = "field" if blocked == 1 else "fields"
            return False, f"Choose a classification and strategy for {blocked:,} {fields} first."
        if not self.has_key():
            return False, "Make the masking key first, on the policy page."
        return True, f"Masks the table into a new one. {NOTHING_SENT}"

    def run(self) -> MaskRun | None:
        """Mask the source table. If masking can't finish, no table is made and the reason
        is kept for ``run_lines``."""
        ok, reason = self.can_run()
        if not ok or self._workspace_id is None or self._source_id is None:
            raise PolicyInvalidError(reason)
        if self._coverage_id is None:
            raise PolicyInvalidError("Scan the table again: its coverage check wasn't kept.")
        self._failure = None
        try:
            run = self._s.masking.run(
                self._workspace_id,
                self._source_id,
                self._policy(),
                self._object,
                coverage_artifact_id=self._coverage_id,
                fixtures=self._fixtures,
                active_client=self._scope,
            )
        except DataLoaderError as error:
            self._failure = f"{_sentence(str(error))} {NO_TABLE_MADE}"
            self._run = None
            return None
        self._run = run
        self._masked_id = run.table.id
        self._gate = None
        return run

    def run_lines(self) -> tuple[str, ...]:
        """Board 42's Last run: what the run did, in counts, or why no table was made."""
        if self._failure is not None:
            return ("Failed", self._failure)
        if self._run is None:
            if self._masked_id is not None:
                return ("A masked table from an earlier run is kept.",)
            return ()
        summary = self._run.summary
        masked = sum(1 for f in summary.fields if f.strategy not in {Strategy.KEEP, Strategy.DROP})
        kept = sum(1 for f in summary.fields if f.strategy is Strategy.KEEP)
        lines = [
            "Done",
            f"{masked:,} masked, {kept:,} kept, {len(summary.dropped):,} dropped",
            f"{summary.rows:,} rows · a new table",
        ]
        fixtures = sum(f.fixtures_used or 0 for f in summary.fields)
        if fixtures:
            lines.append(f"{fixtures:,} approved fixtures used")
        return tuple(lines)

    @property
    def masked_id(self) -> str | None:
        return self._masked_id

    # The gate -----------------------------------------------------------------------------

    def verify(self) -> GateReport:
        if self._workspace_id is None or self._masked_id is None:
            raise PolicyInvalidError("Run masking first.")
        if self._coverage_id is None:
            raise PolicyInvalidError("Scan the table again: its coverage check wasn't kept.")
        run = self._s.gate.verify(
            self._workspace_id,
            self._masked_id,
            self._policy(),
            self._object,
            coverage_artifact_id=self._coverage_id,
            fixtures=self._fixtures,
            active_client=self._scope,
        )
        self._gate = run.report
        return run.report

    def gate_view(self) -> GateView:
        if self._masked_id is None:
            return GateView("Run masking first.", GateState.MASKED_UNVERIFIED, (), 0, False, "")
        state = GateState.MASKED_UNVERIFIED
        if self._workspace_id is not None and self.policy() is not None:
            try:
                status = self._s.gate.status(
                    self._workspace_id, self._masked_id, self._policy(), active_client=self._scope
                )
                state = status.state
                if status.report is not None:
                    self._gate = status.report
            except DataLoaderError:
                state = self._gate.state if self._gate is not None else state
        report = self._gate
        checks = _check_rows(report) if report is not None else ()
        to_review = len(report.to_review()) if report is not None else 0
        can, reason = self._can_approve(state)
        return GateView(GATE_BANNERS[state], state, checks, to_review, can, reason)

    def _can_approve(self, state: GateState) -> tuple[bool, str]:
        policy = self.policy()
        if state is GateState.MASKED_APPROVED:
            return False, "Already approved."
        if state is not GateState.VERIFIED:
            return False, "The gate has to verify the table first."
        if policy is not None and policy.mode is PolicyMode.DRAFT:
            return False, "A draft policy can't approve a table: review it and set Strict sandbox."
        return True, APPROVE_FREEZE

    def approve(self, reviewer: str, *, reviewed: bool) -> None:
        if self._workspace_id is None or self._masked_id is None:
            raise PolicyInvalidError("Run masking first.")
        gate = self._newest(GATE_STEP, self._masked_id)
        if gate is None:
            raise PolicyInvalidError("Check the table with the privacy gate first.")
        self._s.gate.approve(
            self._workspace_id,
            gate.id,
            self._policy(),
            reviewer=reviewer,
            reviewed=reviewed,
            active_client=self._scope,
        )

    # Strict privacy -----------------------------------------------------------------------

    def strict(self) -> tuple[bool, bool]:
        """(client on, workspace on)."""
        client = False
        workspace = False
        if self._client_id is not None:
            client = self._s.registry.get_client(self._client_id).strict_privacy
        if self._workspace_id is not None:
            workspace = self._s.workspaces.get(
                self._workspace_id, active_client=self._scope
            ).strict_privacy
        return client, workspace

    def set_client_strict(self, on: bool) -> None:
        self._s.registry.set_client_strict_privacy(self._policy_client(), on=on)

    def set_workspace_strict(self, on: bool) -> None:
        if self._workspace_id is None:
            return
        self._s.workspaces.set_strict_privacy(self._workspace_id, on=on, active_client=self._scope)

    def strict_line(self) -> str:
        client, workspace = self.strict()
        if client:
            return "On for this client: every workspace of it follows."
        if workspace:
            return "On for this workspace only."
        return "Off. Masking is optional and loads don't need an approved table."


def _found(detection: FieldDetection | None) -> str:
    if detection is None:
        return ""
    best = detection.best
    if best is not None:
        return f"{CATEGORY_LABELS[best.category]} ({best.level})"
    if detection.org is not None and detection.org.marked:
        return "Labelled in Salesforce"
    return ""


def _evidence(detection: FieldDetection | None) -> str:
    best = detection.best if detection is not None else None
    if best is None or not best.evidence:
        return ""
    return best.evidence[0]


def _check_rows(report: GateReport) -> tuple[CheckRow, ...]:
    rows = []
    for check in ALL_CHECKS:
        findings = [f for f in report.findings if f.check is check]
        if any(f.severity is GateSeverity.BLOCK for f in findings):
            state = "Blocks"
        elif any(f.severity is GateSeverity.REVIEW for f in findings):
            state = "Review"
        else:
            state = "Passed"
        lines = tuple(f.message for f in findings if f.severity is not GateSeverity.INFO) or tuple(
            f.message for f in findings[:1]
        )
        rows.append(CheckRow(CHECK_WORDS[check], state, lines))
    return tuple(rows)


def _rule(
    field: str,
    classification: PolicyClassification,
    strategy: Strategy,
    previous: FieldRule | None,
) -> FieldRule:
    """A rule for the choice, keeping the earlier rule's settings where they still fit."""
    base: dict[str, object] = {}
    if previous is not None and previous.strategy is strategy:
        base = previous.model_dump(exclude={"classification", "strategy"})
    data: dict[str, object] = base | {"classification": classification, "strategy": strategy}
    defaults: Mapping[Strategy, Mapping[str, object]] = {
        Strategy.DETERMINISTIC_TOKEN: {"token_domain": _slug(field)},
        Strategy.APPROVED_TEST_FIXTURE: {"fixture_set": _slug(field)},
        Strategy.GENERALIZE: {"granularity": _DEFAULT_GRANULARITY},
        Strategy.BUCKET: {"bucket_size": _DEFAULT_BUCKET},
        Strategy.DATE_SHIFT: {
            "offset_days_min": -_DEFAULT_SHIFT,
            "offset_days_max": _DEFAULT_SHIFT,
        },
    }
    for name, value in defaults.get(strategy, {}).items():
        if data.get(name) is None:
            data[name] = value
    try:
        return FieldRule.model_validate(data)
    except ValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        message = str(first.get("msg", "invalid")).removeprefix("Value error, ")
        raise PolicyInvalidError(message) from None


def classification_choices() -> Sequence[tuple[PolicyClassification, str]]:
    return tuple(CLASSIFICATION_WORDS.items())


def strategy_choices(classification: PolicyClassification | None) -> Sequence[tuple[Strategy, str]]:
    """The strategies that fit the classification: Keep only for fields that aren't
    sensitive, and only drop, empty or redact for free text (PRV-06)."""
    if classification is PolicyClassification.UNSTRUCTURED_SENSITIVE:
        allowed = (Strategy.DROP, Strategy.NULL, Strategy.REDACT)
        return tuple((s, STRATEGY_WORDS[s]) for s in allowed)
    if classification in NOT_SENSITIVE:
        return tuple(STRATEGY_WORDS.items())
    return tuple((s, w) for s, w in STRATEGY_WORDS.items() if s is not Strategy.KEEP)
