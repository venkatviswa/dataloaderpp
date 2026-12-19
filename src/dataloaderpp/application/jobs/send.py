"""Send a started job (INT-066, §9.3, §11.2, LDS-05).

``SendService.send`` turns a job that the job service started (Approved, so an approval
covers its plan) into Salesforce requests and runs it. Everything it needs comes from what
was frozen: the plan's mapping is found among the workspace's saved versions by its
SHA-256, the rows are the plan's table, the load settings and the API are the plan's own
``load.`` and ``route.`` settings. Nothing is re-routed and nothing is chosen afresh.

The job's run lock is held for the whole send, so a second run of the same job (in this
window or a terminal) refuses and recovery leaves the job alone. Inside the lock, right
before the first request, come the final checks (the Dec 15 review's execution boundary,
folded in here): the plan and its approval are checked again against the request rebuilt
from the binding the session holds now (identity, environment policy, plan hash); the
artifact's bytes are hashed again and must still give the checksum the plan froze; the job is still Approved, the
mapping is the one approved, the describe is for the mapping's object, the operation is a
write this release sends, and a Bulk load fits one Bulk job. Then the exact requests are
built and bound to the job as its payload (row identities, target and a hash of every
request body); a job binds one payload, so a later send must build the same one. The
runners (INT-037, INT-038) write ``begin_submit`` before the first request, so a job is
never sent twice whatever happens to the lock.

The sinks are given by the caller over one verified session; this module makes no request
itself. Logs carry IDs, counts and codes only.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Protocol

from dataloaderpp.application.jobs.bulk_ingest import BulkIngestRun
from dataloaderpp.application.jobs.collections import CollectionsRun
from dataloaderpp.application.jobs.service import JobService
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.plans import PlanService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_ingest import BulkIngestSink, IngestPolicy, IngestTarget, IngestUpload
from dataloaderpp.core.collections import CollectionsRequest, CollectionsSink, CollectionsTarget
from dataloaderpp.core.journal import (
    JobApi,
    JobNotSendableError,
    JobPayload,
    SendRefusal,
)
from dataloaderpp.core.load_settings import Adapter, LoadSettings, bulk_job_properties
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.models import ExecutionPlan, Job, JobState, Operation
from dataloaderpp.core.plans import PlanChangedError, PlanRequest
from dataloaderpp.core.reconcile import ReconcileInputError, ReconcileUploadChangedError
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.routing import ROUTE_PREFIX
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.core.xref import UserMatchTable, user_match_version
from dataloaderpp.engines.serialization import bulk_parts, collections_batches
from dataloaderpp.engines.user_match import pick_tables, user_match_fields

_LOGGER = logging.getLogger("dataloaderpp.jobs.send")
_SENT_OPERATIONS: Final = frozenset({Operation.INSERT, Operation.UPDATE, Operation.UPSERT})
_JOB_API: Final = {Adapter.COLLECTIONS: JobApi.REST_COLLECTIONS, Adapter.BULK2: JobApi.BULK_INGEST}
_API_WORDS: Final = {Adapter.COLLECTIONS: "REST Collections", Adapter.BULK2: "Bulk API 2.0"}


def adapter_of(plan: ExecutionPlan) -> Adapter:
    """The API the plan froze in its ``route.adapter`` setting; refused when it has none."""
    value = dict(plan.settings).get(ROUTE_PREFIX + "adapter")
    if value not in {adapter.value for adapter in Adapter}:
        raise JobNotSendableError(SendRefusal.NO_ROUTE)
    return Adapter(value)


def job_api_of(plan: ExecutionPlan) -> JobApi:
    """The journal's API for the plan's frozen route."""
    return _JOB_API[adapter_of(plan)]


class LoadSinks(Protocol):
    """The two write clients over one verified session."""

    @property
    def collections(self) -> CollectionsSink: ...

    @property
    def bulk(self) -> BulkIngestSink: ...


@dataclass(frozen=True, slots=True)
class SendResult:
    """How a send ended: the job as the journal has it now and the row counts.
    ``unknown`` rows are ones whose outcome no answer told; ``stopped_by`` is the code that
    ended the run early, if one did."""

    job: Job
    adapter: Adapter
    rows: int
    succeeded: int
    failed: int
    unprocessed: int
    unknown: int
    stopped_by: str | None

    def line(self) -> str:
        """One line for the person: what went, by which API, and how it ended."""
        parts = [f"{self.succeeded} saved", f"{self.failed} failed"]
        if self.unprocessed:
            parts.append(f"{self.unprocessed} not sent")
        if self.unknown:
            parts.append(f"{self.unknown} not known yet")
        rows = "row" if self.rows == 1 else "rows"
        return (
            f"{self.rows} {rows} by {_API_WORDS[self.adapter]}: {', '.join(parts)}. "
            f"Job {self.job.id} is {self.job.state.value}."
        )


@dataclass(frozen=True, slots=True)
class _Prepared:
    plan: ExecutionPlan
    adapter: Adapter
    collections: tuple[CollectionsTarget, tuple[CollectionsRequest, ...]] | None = None
    bulk: tuple[IngestTarget, IngestUpload] | None = None


def _digest(chunks: Iterable[bytes]) -> str:
    """SHA-256 over length-prefixed chunks, so two chunk lists never hash alike by joining."""
    hasher = hashlib.sha256()
    for chunk in chunks:
        hasher.update(len(chunk).to_bytes(8, "big"))
        hasher.update(chunk)
    return hasher.hexdigest()


def _rows_digest(lineage: Iterable[int]) -> str:
    return _digest(str(row).encode("ascii") for row in lineage)


class SendService:
    """Prepare and run a started job's requests under its run lock."""

    def __init__(
        self,
        jobs: JobService,
        plans: PlanService,
        workspaces: WorkspaceService,
        mappings: MappingService,
        *,
        policy: IngestPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._jobs = jobs
        self._plans = plans
        self._workspaces = workspaces
        self._mappings = mappings
        self._policy = policy
        self._sleep = sleep
        self._clock = clock
        self._now = now if now is not None else (lambda: datetime.now(UTC))
        self._logger = logger if logger is not None else _LOGGER

    # Lookups

    def plan_of(
        self, workspace_id: str, job_id: str, *, active_client: str | None
    ) -> ExecutionPlan:
        """The frozen plan a job was started for."""
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        return self._plans.show(
            workspace_id, record.header.plan_id, active_client=active_client
        ).plan

    def mapping_of(
        self, workspace_id: str, plan: ExecutionPlan, *, active_client: str | None
    ) -> Mapping:
        """The saved mapping version whose SHA-256 the plan froze; refused when none has it."""
        for newest in self._mappings.mappings(workspace_id, active_client=active_client):
            versions = self._mappings.versions(
                workspace_id, newest.mapping_id, active_client=active_client
            )
            for version in versions:
                if version.sha256 == plan.mapping_sha256:
                    _, mapping = self._mappings.load(
                        workspace_id,
                        version.mapping_id,
                        version.version,
                        active_client=active_client,
                    )
                    return mapping
        raise JobNotSendableError(SendRefusal.MAPPING_MISSING)

    def owners_of(
        self, workspace_id: str, plan: ExecutionPlan, mapping: Mapping, *, active_client: str | None
    ) -> dict[str, UserMatchTable]:
        """The owner match tables whose version the plan froze (INT-118), by target field in
        lower case. Refused when the mapping matches owners and no saved tables give that
        version; a plan that matches no owners needs none."""
        entries = user_match_fields(mapping)
        if not entries:
            return {}
        saved = self._mappings.user_matches(workspace_id, active_client=active_client)
        picked = pick_tables(saved, mapping)
        if plan.translation_version is not None and len(entries) == 1:
            exact = [table for table in saved if table.version == plan.translation_version]
            if exact:
                picked = {entries[0].target.lower(): exact[0]}
        if len(picked) != len(entries) or user_match_version(picked.values()) != (
            plan.translation_version
        ):
            raise JobNotSendableError(SendRefusal.OWNERS_CHANGED)
        return picked

    # Preparing

    def prepare(
        self,
        workspace_id: str,
        job_id: str,
        describe: ObjectDescribe,
        *,
        active_client: str | None,
    ) -> _Prepared:
        """Every check and the serialized requests, with no request sent and nothing written."""
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        if record.last.state is not JobState.APPROVED:
            raise JobNotSendableError(SendRefusal.NOT_APPROVED)
        plan = self._plans.show(
            workspace_id, record.header.plan_id, active_client=active_client
        ).plan
        if plan.operation not in _SENT_OPERATIONS:
            raise JobNotSendableError(SendRefusal.OPERATION)
        adapter = adapter_of(plan)
        if record.header.api is not _JOB_API[adapter]:
            raise JobNotSendableError(SendRefusal.NO_ROUTE)
        mapping = self.mapping_of(workspace_id, plan, active_client=active_client)
        if describe.name.lower() != mapping.object.lower():
            raise JobNotSendableError(SendRefusal.DESCRIBE)
        settings = LoadSettings.from_plan_settings(plan.settings)
        # The store hashes the file again here and refuses bytes that no longer give the
        # artifact's checksum, which require_approved tied to the plan's hash.
        table = self._workspaces.artifact_path(
            workspace_id, plan.artifact_id, active_client=active_client
        )
        owners = self.owners_of(workspace_id, plan, mapping, active_client=active_client)
        if adapter is Adapter.COLLECTIONS:
            batches = collections_batches(table, mapping, describe, settings, owners)
            requests = tuple(
                CollectionsRequest(lineage=batch.lineage, body=batch.body)
                for batch in batches
                if batch.body is not None
            )
            target = CollectionsTarget.from_settings(
                mapping.object, plan.operation, mapping.external_id_field, settings
            )
            return _Prepared(plan=plan, adapter=adapter, collections=(target, requests))
        parts = bulk_parts(table, mapping, describe, settings, owners)
        if len(parts) != 1:
            raise JobNotSendableError(SendRefusal.BULK_TOO_BIG)
        ingest = IngestTarget.from_properties(bulk_job_properties(mapping, settings))
        upload = IngestUpload(lineage=parts[0].lineage, data=parts[0].data)
        return _Prepared(plan=plan, adapter=adapter, bulk=(ingest, upload))

    # Rebuilding

    def rebuild_bulk(
        self,
        workspace_id: str,
        job_id: str,
        describe_of: Callable[[str], ObjectDescribe],
        *,
        active_client: str | None,
    ) -> tuple[IngestTarget, IngestUpload]:
        """A sent Bulk job's target and upload, rebuilt from what its plan froze with the
        send's own serialization, so its result files can be matched to rows (INT-071).
        They must give the payload the job bound before its first request: the target, the
        row identities in order and the uploaded bytes. ``describe_of`` reads the mapping's
        object; nothing is sent and nothing is written."""
        record = self._jobs.get(workspace_id, job_id, active_client=active_client)
        if record.header.api is not JobApi.BULK_INGEST:
            raise ReconcileInputError(
                "A Collections job is reconciled from its own result files; it has no upload "
                "to rebuild."
            )
        bound = self._jobs.payload(workspace_id, job_id, active_client=active_client)
        if bound is None:
            raise ReconcileInputError(
                "This job never bound an upload (it stopped before its first request), so "
                "there are no results to match to rows."
            )
        plan = self._plans.show(
            workspace_id, record.header.plan_id, active_client=active_client
        ).plan
        mapping = self.mapping_of(workspace_id, plan, active_client=active_client)
        settings = LoadSettings.from_plan_settings(plan.settings)
        table = self._workspaces.artifact_path(
            workspace_id, plan.artifact_id, active_client=active_client
        )
        owners = self.owners_of(workspace_id, plan, mapping, active_client=active_client)
        parts = bulk_parts(table, mapping, describe_of(mapping.object), settings, owners)
        if len(parts) != 1:
            raise ReconcileUploadChangedError
        ingest = IngestTarget.from_properties(bulk_job_properties(mapping, settings))
        upload = IngestUpload(lineage=parts[0].lineage, data=parts[0].data)
        rebuilt = _Prepared(plan=plan, adapter=adapter_of(plan), bulk=(ingest, upload))
        if not bound.same_as(self._payload(job_id, rebuilt)):
            raise ReconcileUploadChangedError
        return ingest, upload

    # Sending

    def send(
        self,
        workspace_id: str,
        job_id: str,
        describe: ObjectDescribe,
        sinks: LoadSinks,
        *,
        current: PlanRequest,
        active_client: str | None,
    ) -> SendResult:
        """Send the job once under its run lock, after the final checks. ``current`` is the
        plan request rebuilt from the binding the session holds now (``request_now``)."""
        with self._jobs.running(workspace_id, job_id, active_client=active_client):
            record = self._jobs.get(workspace_id, job_id, active_client=active_client)
            plan, _ = self._plans.require_approved(
                workspace_id, record.header.plan_id, current, active_client=active_client
            )
            if plan.plan_hash != record.header.plan_hash:
                raise PlanChangedError
            prepared = self.prepare(workspace_id, job_id, describe, active_client=active_client)
            self._jobs.bind_payload(
                workspace_id, self._payload(job_id, prepared), active_client=active_client
            )
            log_event(
                self._logger,
                logging.INFO,
                "job.send_started",
                workspace_id=workspace_id,
                job_id=job_id,
                adapter=Safe(prepared.adapter.value),
            )
            result = self._run(workspace_id, job_id, prepared, sinks, active_client)
        log_event(
            self._logger,
            logging.INFO,
            "job.send_ended",
            workspace_id=workspace_id,
            job_id=job_id,
            state=Safe(result.job.state.value),
            succeeded=result.succeeded,
            failed=result.failed,
            unprocessed=result.unprocessed,
            unknown=result.unknown,
        )
        return result

    def _payload(self, job_id: str, prepared: _Prepared) -> JobPayload:
        """The exact requests about to go out, as hashes and a count."""
        if prepared.collections is not None:
            target, requests = prepared.collections
            lineage = [row for request in requests for row in request.lineage]
            bodies = [request.body for request in requests]
            target_json = target.model_dump_json()
        elif prepared.bulk is not None:
            ingest, upload = prepared.bulk
            lineage = list(upload.lineage)
            bodies = [upload.data]
            target_json = ingest.model_dump_json()
        else:  # pragma: no cover - prepare always fills one
            raise JobNotSendableError(SendRefusal.NO_ROUTE)
        return JobPayload(
            job_id=job_id,
            artifact_sha256=prepared.plan.artifact_sha256,
            target_sha256=_digest([prepared.adapter.value.encode(), target_json.encode()]),
            rows=len(lineage),
            rows_sha256=_rows_digest(lineage),
            requests_sha256=_digest(bodies),
            at=self._now(),
        )

    def _run(
        self,
        workspace_id: str,
        job_id: str,
        prepared: _Prepared,
        sinks: LoadSinks,
        active_client: str | None,
    ) -> SendResult:
        if prepared.collections is not None:
            target, requests = prepared.collections
            ran = CollectionsRun(
                self._jobs, self._plans, sinks.collections, logger=self._logger
            ).run(workspace_id, job_id, target, requests, active_client=active_client)
            rows = sum(len(request.lineage) for request in requests)
            return SendResult(
                job=ran.job,
                adapter=prepared.adapter,
                rows=rows,
                succeeded=ran.committed,
                failed=ran.failed + ran.rolled_back,
                unprocessed=ran.unprocessed,
                unknown=ran.unknown,
                stopped_by=ran.stopped_by,
            )
        if prepared.bulk is None:  # pragma: no cover - prepare always fills one
            raise JobNotSendableError(SendRefusal.NO_ROUTE)
        ingest, upload = prepared.bulk
        bulk = BulkIngestRun(
            self._jobs,
            self._plans,
            sinks.bulk,
            policy=self._policy,
            sleep=self._sleep,
            clock=self._clock,
            logger=self._logger,
        ).run(workspace_id, job_id, ingest, upload, active_client=active_client)
        rows = len(upload.lineage)
        known = bulk.succeeded + bulk.failed + bulk.unprocessed
        return SendResult(
            job=bulk.job,
            adapter=prepared.adapter,
            rows=rows,
            succeeded=bulk.succeeded,
            failed=bulk.failed,
            unprocessed=bulk.unprocessed,
            unknown=max(rows - known, 0) if bulk.job.state is JobState.UNKNOWN else 0,
            stopped_by=bulk.stopped_by,
        )


__all__ = [
    "LoadSinks",
    "SendResult",
    "SendService",
    "adapter_of",
    "job_api_of",
]
