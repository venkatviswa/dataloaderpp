"""The validation service (INT-031, VAL-03 to VAL-07, XREF-03).

``run`` checks a workspace table against a saved mapping version and the object's describe:
the value checks (INT-027), the lookups (INT-028) and the translation tables (INT-030),
merged into one set of findings. Lookups are asked of the target org only when the caller
passes ``TargetChecks``; offline they stay unknown. Fields that go through translation
tables (owners, users, record types) are never looked up as target IDs.

A run is held in memory and never changes the table. ``exclude`` sets rows aside; ``keep_clean``
and ``keep_issues`` store new tables, each with a manifest that lists the rows it left out
and why (VAL-07). Both tables export through the export service.

Findings hold a row's lineage number, a field and a check code only. The log gets IDs,
counts and the readiness; never a value, a column or a field name.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable, Sequence
from collections.abc import Mapping as AbcMapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import polars as pl

from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.transforms import is_table
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.lookups import LookupAccessDeniedError, RecordFinder
from dataloaderpp.core.mapping import FieldEntry, Mapping, Readiness, mapping_sha256, worst
from dataloaderpp.core.models import Artifact, Classification, new_id, sha256_file
from dataloaderpp.core.preflight import CheckCount, PreflightOptions
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.validation_runs import (
    CLEAN_STEP,
    EXCLUDED_BY_USER,
    ISSUES_STEP,
    ExcludedRows,
    LookupMode,
    ValidationManifest,
    ValidationNotATableError,
    ValidationNothingToKeepError,
    ValidationStore,
    ValidationSummary,
    readiness_of,
)
from dataloaderpp.core.workspace import StagedArtifact, Workspace
from dataloaderpp.core.xref import ReferenceType, TranslationTable, UserMatchTable
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.lookups import check_lookups
from dataloaderpp.engines.preflight import run_preflight
from dataloaderpp.engines.transforms import PAYLOAD_EXCLUDED_KEY, payload_excluded, schema_hash
from dataloaderpp.engines.user_match import (
    apply_user_match,
    check_default_owner,
    user_match_fields,
)
from dataloaderpp.engines.xref import translate, translated_ids, translation_fields

_LOGGER: Final = logging.getLogger("dataloaderpp.validation")
_RANK: Final = {
    Readiness.BLOCKED: 0,
    Readiness.UNKNOWN: 1,
    Readiness.WARNING: 2,
    Readiness.PASS_LOCAL: 3,
}
#: The column of an issues table that names each row's checks; a number follows when the
#: table already has a column of that name.
ISSUES_COLUMN: Final = "Issues"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class _OfflineFinder:
    """Answers every lookup as not checked: nothing is asked of any org."""

    def find(
        self, object_name: str, key_field: str, values: Sequence[str]
    ) -> list[tuple[str, str]]:
        raise LookupAccessDeniedError("not signed in")


@dataclass(frozen=True, slots=True)
class TargetChecks:
    """What a run needs to check lookups against the target org: a record finder, the
    describes of the parent objects, the translation tables and the default owner's ID."""

    finder: RecordFinder
    parents: AbcMapping[str, ObjectDescribe] = field(default_factory=dict)
    tables: AbcMapping[ReferenceType, TranslationTable] = field(default_factory=dict)
    default_owner_id: str | None = None
    #: The target org, so owner match tables built against another org are not used.
    org_id: str | None = None


@dataclass(frozen=True, slots=True)
class ValidationRun:
    """One run. ``findings`` has the lineage number, field, code and readiness of each
    finding; ``excluded`` the lineage numbers the user set aside."""

    summary: ValidationSummary
    workspace_id: str
    table: Artifact
    mapping: Mapping
    findings: pl.DataFrame
    excluded: frozenset[int] = frozenset()

    @property
    def run_id(self) -> str:
        return self.summary.run_id

    def rows_with(self, code: str, field_name: str | None = None) -> list[int]:
        """The lineage numbers of rows with ``code`` (on ``field_name`` when given)."""
        chosen = self.findings.filter(pl.col("code") == code)
        if field_name is not None:
            chosen = chosen.filter(pl.col("field") == field_name)
        return sorted(set(chosen[LINEAGE_COLUMN].to_list()))


@dataclass(frozen=True, slots=True)
class KeptTable:
    table: Artifact
    manifest: ValidationManifest


def _empty_findings() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            LINEAGE_COLUMN: pl.Int64(),
            "field": pl.String(),
            "code": pl.String(),
            "readiness": pl.String(),
        }
    )


def _with_readiness(frames: Iterable[pl.DataFrame]) -> pl.DataFrame:
    parts = [
        frame.select(
            pl.col(LINEAGE_COLUMN).cast(pl.Int64), pl.col("field"), pl.col("code")
        ).with_columns(
            pl.col("code")
            .map_elements(lambda code: readiness_of(code).value, return_dtype=pl.String)
            .alias("readiness")
        )
        for frame in frames
        if frame.height
    ]
    if not parts:
        return _empty_findings()
    return pl.concat(parts).unique().sort([LINEAGE_COLUMN, "field", "code"])


def _row_states(findings: pl.DataFrame, excluded: frozenset[int]) -> dict[int, Readiness]:
    states: dict[int, Readiness] = {}
    for lineage, readiness in findings.select(LINEAGE_COLUMN, "readiness").iter_rows():
        if lineage in excluded:
            continue
        state = Readiness(readiness)
        states[lineage] = worst([states.get(lineage, Readiness.PASS_LOCAL), state])
    return states


def _counts(findings: pl.DataFrame, excluded: frozenset[int]) -> tuple[CheckCount, ...]:
    kept = findings.filter(~pl.col(LINEAGE_COLUMN).is_in(sorted(excluded)))
    grouped = kept.group_by(["code", "field"]).agg(pl.len().alias("rows")).rows()
    counts = [
        CheckCount(code=code, field=name, readiness=readiness_of(code), rows=rows)
        for code, name, rows in grouped
    ]
    return tuple(sorted(counts, key=lambda c: (_RANK[c.readiness], c.code, c.field)))


def _summarize(
    base: ValidationSummary,
    findings: pl.DataFrame,
    excluded: frozenset[int],
    mapping_readiness: Readiness,
) -> ValidationSummary:
    states = _row_states(findings, excluded)
    by_state = {state: sum(1 for s in states.values() if s is state) for state in Readiness}
    rows_excluded = len(excluded)
    counts = _counts(findings, excluded)
    rows_found = len(states)
    return base.model_copy(
        update={
            "readiness": worst([mapping_readiness, *(c.readiness for c in counts if c.rows)]),
            "rows_ready": base.rows - rows_excluded - rows_found,
            "rows_warning": by_state[Readiness.WARNING],
            "rows_unknown": by_state[Readiness.UNKNOWN],
            "rows_blocked": by_state[Readiness.BLOCKED],
            "rows_excluded": rows_excluded,
            "counts": counts,
        }
    )


def _owner_findings(
    source: Path,
    entries: Sequence[FieldEntry],
    describe: ObjectDescribe,
    tables: AbcMapping[str, UserMatchTable],
) -> pl.DataFrame:
    """One finding per row whose owner email, username or federation ID didn't match one
    active user (INT-118): the user match table's codes, or unchecked with no table. A
    queue as the default owner of a users-only owner field is refused."""
    names = {info.name.lower(): info.name for info in describe.fields}
    columns = [entry.source for entry in entries if entry.source is not None]
    frame = pl.read_parquet(source, columns=[LINEAGE_COLUMN, *dict.fromkeys(columns)])
    parts: list[pl.DataFrame] = []
    for entry in entries:
        if entry.source is None or entry.source not in frame.columns:
            continue
        table = tables.get(entry.target.lower())
        if table is not None:
            check_default_owner(table, describe)
        code, _ = apply_user_match(frame[entry.source], table)
        found = pl.DataFrame(
            {
                LINEAGE_COLUMN: frame[LINEAGE_COLUMN],
                "field": [names.get(entry.target.lower(), entry.target)] * frame.height,
                "code": code,
            }
        )
        parts.append(found.filter(pl.col("code").is_not_null()))
    return pl.concat(parts) if parts else _empty_findings().drop("readiness")


def _issues_column(columns: Sequence[str]) -> str:
    taken = {name.casefold() for name in columns}
    name, number = ISSUES_COLUMN, 1
    while name.casefold() in taken:
        number += 1
        name = f"{ISSUES_COLUMN} {number}"
    return name


class ValidationService:
    """Validate tables of a workspace of the active client against saved mappings."""

    def __init__(
        self,
        workspaces: WorkspaceService,
        store: ValidationStore,
        mappings: MappingService,
        *,
        now: Callable[[], datetime] = _utc_now,
        logger: logging.Logger | None = None,
    ) -> None:
        self._workspaces = workspaces
        self._store = store
        self._mappings = mappings
        self._now = now
        self._logger = logger if logger is not None else _LOGGER
        self._mapping_readiness: dict[str, Readiness] = {}

    def _active(self, workspace_id: str, active_client: str | None) -> Workspace:
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        return workspace

    def _table(self, workspace: Workspace, artifact_id: str, active_client: str | None) -> Artifact:
        table = next(
            (
                a
                for a in self._workspaces.list_artifacts(workspace.id, active_client=active_client)
                if a.id == artifact_id
            ),
            None,
        )
        if table is None or not is_table(table.step_version):
            raise ValidationNotATableError
        return table

    # Running

    def run(
        self,
        workspace_id: str,
        artifact_id: str,
        mapping_id: str,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
        version: int | None = None,
        target: TargetChecks | None = None,
        options: PreflightOptions | None = None,
    ) -> ValidationRun:
        """Check the table against the mapping version (the newest when ``version`` is
        None). With no ``target`` nothing is asked of any org and lookups stay unknown."""
        workspace = self._active(workspace_id, active_client)
        table = self._table(workspace, artifact_id, active_client)
        record, mapping = self._mappings.load(
            workspace.id, mapping_id, version, active_client=active_client
        )
        run_id = new_id("val")
        translated = frozenset(
            item.target.lower() for item in translation_fields(mapping, describe)
        )
        matched = user_match_fields(mapping)
        record_types = target.tables.get(ReferenceType.RECORD_TYPE) if target else None
        owner_tables = (
            self._mappings.tables_for(
                workspace.id,
                mapping,
                active_client=active_client,
                org_id=target.org_id if target else None,
            )
            if matched
            else {}
        )
        with self._store.database(workspace.folder):
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            scratch = self._store.scratch(workspace.folder)
            paths = [
                scratch / f"{run_id}-{part}.parquet"
                for part in ("pd", "pr", "ld", "lr", "xd", "xt")
            ]
            try:
                # Source record type IDs are checked by the target IDs they translate to.
                report = run_preflight(
                    source,
                    mapping,
                    describe,
                    options,
                    diagnostics=paths[0],
                    ready=paths[1],
                    record_type_ids=translated_ids(record_types) if record_types else None,
                )
                check_lookups(
                    source,
                    mapping,
                    describe,
                    target.parents if target else {},
                    target.finder if target else _OfflineFinder(),
                    diagnostics=paths[2],
                    resolved=paths[3],
                    skip_fields=translated | {entry.target.lower() for entry in matched},
                )
                frames = [pl.read_parquet(paths[0]), pl.read_parquet(paths[2])]
                if matched:
                    frames.append(_owner_findings(source, matched, describe, owner_tables))
                if translated:
                    translate(
                        source,
                        mapping,
                        describe,
                        target.tables if target else {},
                        default_owner_id=target.default_owner_id if target else None,
                        diagnostics=paths[4],
                        translated=paths[5],
                    )
                    frames.append(pl.read_parquet(paths[4]))
            finally:
                for path in paths:
                    path.unlink(missing_ok=True)
        findings = _with_readiness(frames)
        self._mapping_readiness[run_id] = report.mapping.readiness
        base = parse_contract(
            ValidationSummary,
            {
                "run_id": run_id,
                "artifact_id": table.id,
                "mapping_id": mapping.mapping_id,
                "mapping_version": record.version,
                "object_name": mapping.object,
                "operation": mapping.operation,
                "readiness": Readiness.PASS_LOCAL,
                "lookups": LookupMode.CHECKED if target else LookupMode.OFFLINE,
                "rows": report.rows,
                "checked_at": self._now(),
            },
        )
        summary = _summarize(base, findings, frozenset(), report.mapping.readiness)
        log_event(
            self._logger,
            logging.INFO,
            "validation.checked",
            workspace_id=workspace.id,
            artifact_id=table.id,
            run_id=run_id,
            version=record.version,
            lookups=summary.lookups.value,
            readiness=summary.readiness.value,
            rows=summary.rows,
            rows_blocked=summary.rows_blocked,
            rows_warning=summary.rows_warning,
            rows_unknown=summary.rows_unknown,
            checks=len(summary.counts),
        )
        return ValidationRun(
            summary=summary,
            workspace_id=workspace.id,
            table=table,
            mapping=mapping,
            findings=findings,
        )

    def exclude(self, run: ValidationRun, lineage: Iterable[int]) -> ValidationRun:
        """The run with ``lineage`` rows set aside as well. Only rows with a finding can be
        set aside; other numbers are ignored."""
        found = frozenset(run.findings[LINEAGE_COLUMN].to_list())
        numbers = frozenset(int(number) for number in lineage) & found
        return self._with_excluded(run, run.excluded | numbers)

    def include(self, run: ValidationRun, lineage: Iterable[int]) -> ValidationRun:
        """The run with ``lineage`` rows back in."""
        return self._with_excluded(run, run.excluded - frozenset(int(n) for n in lineage))

    def _with_excluded(self, run: ValidationRun, excluded: frozenset[int]) -> ValidationRun:
        readiness = self._mapping_readiness.get(run.run_id, Readiness.PASS_LOCAL)
        summary = _summarize(run.summary, run.findings, excluded, readiness)
        return replace(run, summary=summary, excluded=excluded)

    # Showing rows

    def issue_rows(
        self,
        run: ValidationRun,
        code: str,
        field_name: str,
        *,
        active_client: str | None,
        limit: int = 200,
    ) -> pl.DataFrame:
        """The rows with ``code`` on ``field_name``: their lineage number, the key column
        when the mapping has one, and the field's source column. For the screen only;
        these values are never logged or stored."""
        lineage = run.rows_with(code, field_name)[:limit]
        entry = next((f for f in run.mapping.fields if f.target == field_name), None)
        key = next(
            (
                f.source
                for f in run.mapping.fields
                if run.mapping.external_id_field
                and f.target.lower() == run.mapping.external_id_field.lower()
                and f.source
            ),
            None,
        )
        path = self._workspaces.artifact_path(
            run.workspace_id, run.table.id, active_client=active_client
        )
        scan = pl.scan_parquet(path)
        columns = scan.collect_schema().names()
        wanted = [LINEAGE_COLUMN]
        for name in (key, entry.source if entry else None):
            if name and name in columns and name not in wanted:
                wanted.append(name)
        return scan.filter(pl.col(LINEAGE_COLUMN).is_in(lineage)).select(wanted).collect()

    # Keeping tables

    def keep_clean(self, run: ValidationRun, *, active_client: str | None) -> KeptTable:
        """Store the rows with no blocking finding that were not set aside, as a new table
        (warnings and unknowns stay in); the manifest lists every row left out and why."""
        blocked = self._blocked_reasons(run)
        left_out: dict[str, list[int]] = {}
        for lineage, reason in blocked.items():
            if lineage not in run.excluded:
                left_out.setdefault(reason, []).append(lineage)
        if run.excluded:
            left_out[EXCLUDED_BY_USER] = sorted(run.excluded)
        dropped = set(blocked) | set(run.excluded)
        return self._keep(
            run,
            CLEAN_STEP,
            lambda frame: frame.filter(~pl.col(LINEAGE_COLUMN).is_in(sorted(dropped))),
            left_out,
            active_client=active_client,
        )

    def keep_issues(self, run: ValidationRun, *, active_client: str | None) -> KeptTable:
        """Store every row with a finding, with an extra column naming its checks, so the
        rows can be fixed outside and imported again. Rows set aside stay in."""
        issues = (
            run.findings.with_columns((pl.col("field") + ": " + pl.col("code")).alias("issue"))
            .group_by(LINEAGE_COLUMN)
            .agg(pl.col("issue").sort().str.join("; "))
        )

        def pick(frame: pl.DataFrame) -> pl.DataFrame:
            name = _issues_column(frame.columns)
            joined = frame.join(issues.rename({"issue": name}), on=LINEAGE_COLUMN, how="inner")
            return joined.sort(LINEAGE_COLUMN)

        return self._keep(run, ISSUES_STEP, pick, {}, active_client=active_client)

    def _blocked_reasons(self, run: ValidationRun) -> dict[int, str]:
        blocking = run.findings.filter(pl.col("readiness") == Readiness.BLOCKED.value)
        first = blocking.group_by(LINEAGE_COLUMN).agg(pl.col("code").min()).rows()
        return {int(lineage): code for lineage, code in first}

    def _keep(
        self,
        run: ValidationRun,
        step: str,
        choose: Callable[[pl.DataFrame], pl.DataFrame],
        left_out: dict[str, list[int]],
        *,
        active_client: str | None,
    ) -> KeptTable:
        workspace = self._active(run.workspace_id, active_client)
        table = self._table(workspace, run.table.id, active_client)
        artifact_id = new_id("art")
        with self._store.database(workspace.folder):
            source = self._workspaces.artifact_path(
                workspace.id, table.id, active_client=active_client
            )
            frame = pl.read_parquet(source)
            chosen = choose(frame)
            if not chosen.height:
                raise ValidationNothingToKeepError
            marks = [name for name in payload_excluded(source) if name in chosen.columns]
            target = self._store.scratch(workspace.folder) / f"{artifact_id}.parquet"
            try:
                metadata = {PAYLOAD_EXCLUDED_KEY: json.dumps(marks)} if marks else None
                chosen.write_parquet(target, metadata=metadata)
                artifact = parse_contract(
                    Artifact,
                    {
                        "id": artifact_id,
                        "dataset_id": table.dataset_id,
                        "classification": Classification.DERIVED_RESTRICTED,
                        "sha256": sha256_file(target),
                        "schema_hash": schema_hash(target),
                        "row_count": chosen.height,
                        "parent_id": table.id,
                        "step_version": step,
                        "created_at": self._now(),
                    },
                )
                manifest = parse_contract(
                    ValidationManifest,
                    {
                        "artifact_id": artifact_id,
                        "source_artifact_id": table.id,
                        "source_sha256": table.sha256,
                        "step": step,
                        "run_id": run.run_id,
                        "mapping_id": run.mapping.mapping_id,
                        "mapping_version": run.summary.mapping_version,
                        "mapping_sha256": mapping_sha256(run.mapping),
                        "lookups": run.summary.lookups,
                        "rows": chosen.height,
                        "rows_left_out": frame.height - chosen.height,
                        "left_out": [
                            ExcludedRows(reason=reason, lineage=tuple(sorted(rows)))
                            for reason, rows in sorted(left_out.items())
                        ],
                        "created_at": artifact.created_at,
                    },
                )
                self._store.save_manifest(
                    workspace.folder, artifact_id, manifest.model_dump_json(indent=2) + "\n"
                )
                self._workspaces.add_artifacts(
                    workspace.id, [StagedArtifact(artifact, target)], active_client=active_client
                )
            finally:
                target.unlink(missing_ok=True)
        log_event(
            self._logger,
            logging.INFO,
            "validation.kept",
            workspace_id=workspace.id,
            artifact_id=artifact_id,
            source_artifact_id=table.id,
            run_id=run.run_id,
            step=step,
            rows=manifest.rows,
            rows_left_out=manifest.rows_left_out,
        )
        return KeptTable(table=artifact, manifest=manifest)

    def manifest(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> ValidationManifest | None:
        """The manifest kept with a validated table, if it has one."""
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        text = self._store.load_manifest(workspace.folder, artifact_id)
        if text is None:
            return None
        return ValidationManifest.model_validate_json(text)


__all__ = [
    "ISSUES_COLUMN",
    "KeptTable",
    "TargetChecks",
    "ValidationRun",
    "ValidationService",
]
