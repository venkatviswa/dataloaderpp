"""Bulk API 2.0 ingest jobs (INT-038, §9.3, LDS-05, LDS-08).

``BulkIngestClient`` implements ``BulkIngestSink`` over ``/services/data/vNN.0/jobs/
ingest``: POST creates a job from its properties (it must come back Open), PUT ``/batches``
uploads the CSV, PATCH sets ``UploadComplete`` or ``Aborted``, GET reads the job and the
three result files [S20]. A job ID is checked against the Bulk job ID pattern before it
goes into a path. Every request goes out once: nothing here retries. HTTP 401 and 403 are
access denied, other 4xx are refusals carrying Salesforce's error code only, and anything
else (no answer, a server error, an answer that cannot be read) is
``IngestNoAnswerError``, whose meaning the run decides by step. Error texts never quote a
body, a value or a Salesforce message.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from dataloaderpp.connectors.salesforce.collections import HttpWrite
from dataloaderpp.connectors.salesforce.schema.client import HttpDownload, HttpReply
from dataloaderpp.core.bulk_ingest import (
    MAX_RESULT_BYTES,
    IngestAccessDeniedError,
    IngestError,
    IngestInputError,
    IngestJob,
    IngestJobState,
    IngestNoAnswerError,
    IngestRefusedError,
    IngestResultTooLargeError,
    IngestTarget,
    JobDiagnostics,
)
from dataloaderpp.core.bulk_query import JOB_ID_PATTERN
from dataloaderpp.core.collections import ERROR_CODE_PATTERN
from dataloaderpp.core.errors import DataLoaderError
from dataloaderpp.core.journal import ResultKind
from dataloaderpp.core.schema import MIN_API_VERSION, ApiVersion, UnsupportedApiVersionError
from dataloaderpp.core.signin import (
    SalesforceReplyError,
    SalesforceReplyTooLargeError,
    SalesforceUnreachableError,
)

JSON: Final = "application/json"
CSV: Final = "text/csv"
MAX_ANSWER_BYTES: Final = 1024 * 1024
_JOB_ID: Final = re.compile(JOB_ID_PATTERN)
_ERROR_CODE: Final = re.compile(ERROR_CODE_PATTERN)
_RESULT_PATHS: Final = {
    ResultKind.SUCCESS: "successfulResults/",
    ResultKind.FAILURE: "failedResults/",
    ResultKind.UNPROCESSED: "unprocessedrecords/",
}


def _load(body: bytes) -> object:
    if len(body) > MAX_ANSWER_BYTES:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError, RecursionError:
        return None


def _error_code(body: bytes) -> str | None:
    """Salesforce's error code from a refusal, if it sent one in the usual shape."""
    data = _load(body)
    first = data[0] if isinstance(data, list) and data else data
    code = first.get("errorCode") if isinstance(first, Mapping) else None
    return code if isinstance(code, str) and _ERROR_CODE.match(code) else None


def _count(data: Mapping[str, object], key: str) -> object:
    value = data.get(key, 0)
    # A bool is an int in Python; Salesforce never sends one for a count.
    return None if isinstance(value, bool) or not isinstance(value, int) else value


def parse_job(body: bytes) -> IngestJob:
    """The job from a create, close, abort or status answer."""
    data = _load(body)
    if not isinstance(data, Mapping):
        raise IngestNoAnswerError("Salesforce's answer about the Bulk job could not be read.")
    try:
        return IngestJob.model_validate(
            {
                "id": data.get("id"),
                "state": data.get("state"),
                "processed": _count(data, "numberRecordsProcessed"),
                "failed": _count(data, "numberRecordsFailed"),
                "diagnostics": JobDiagnostics.from_job_info(data),
            }
        )
    except ValidationError:
        raise IngestNoAnswerError(
            "Salesforce's answer about the Bulk job could not be read."
        ) from None


def _checked_id(job_id: str) -> str:
    if not _JOB_ID.match(job_id):
        raise IngestInputError("The Bulk job ID is not in the Salesforce job ID format.")
    return job_id


class BulkIngestClient:
    """``BulkIngestSink`` over ``/services/data/vNN.0/jobs/ingest``."""

    def __init__(
        self, http: HttpWrite, api_version: str, *, max_result_bytes: int = MAX_RESULT_BYTES
    ) -> None:
        version = ApiVersion(api_version)
        if version < ApiVersion(MIN_API_VERSION):
            raise UnsupportedApiVersionError(
                f"API version {version} is older than the minimum supported version "
                f"{MIN_API_VERSION}."
            )
        self._http = http
        self._base = f"/services/data/v{version}/jobs/ingest"
        self._max_result_bytes = max_result_bytes

    def _send(self, method: str, path: str, body: bytes, content_type: str, accept: str) -> bytes:
        headers = (("Content-Type", content_type), ("Accept", accept))
        try:
            reply = self._http.send(method, path, body, headers=headers)
        except OSError, SalesforceReplyError, SalesforceUnreachableError:
            raise IngestNoAnswerError(
                "No answer came back from Salesforce for the Bulk ingest request."
            ) from None
        except DataLoaderError:
            # A sign-in error from the token source: answered 401 and the refresh failed
            # (review, Dec 22).
            raise IngestAccessDeniedError(401) from None
        return self._read(reply)

    @staticmethod
    def _read(reply: HttpReply) -> bytes:
        if 200 <= reply.status < 300:
            return reply.body
        if reply.status in (401, 403):
            raise IngestAccessDeniedError(reply.status)
        if 400 <= reply.status < 500:
            raise IngestRefusedError(reply.status, _error_code(reply.body))
        raise IngestNoAnswerError(
            f"Salesforce answered the Bulk ingest request with HTTP {reply.status}."
        )

    def _job(self, method: str, path: str, body: bytes = b"") -> IngestJob:
        return parse_job(self._send(method, path, body, JSON, JSON))

    def create(self, target: IngestTarget) -> IngestJob:
        body = json.dumps(target.properties()).encode("utf-8")
        job = self._job("POST", self._base, body)
        if job.state is not IngestJobState.OPEN:
            raise IngestNoAnswerError("Salesforce did not return a new, open Bulk job.")
        return job

    def upload(self, job_id: str, data: bytes) -> None:
        self._send("PUT", f"{self._base}/{_checked_id(job_id)}/batches", data, CSV, JSON)

    def _set_state(self, job_id: str, state: IngestJobState) -> IngestJob:
        body = json.dumps({"state": state.value}).encode("utf-8")
        return self._job("PATCH", f"{self._base}/{_checked_id(job_id)}", body)

    def close(self, job_id: str) -> IngestJob:
        return self._set_state(job_id, IngestJobState.UPLOAD_COMPLETE)

    def abort(self, job_id: str) -> IngestJob:
        return self._set_state(job_id, IngestJobState.ABORTED)

    def status(self, job_id: str) -> IngestJob:
        return self._job("GET", f"{self._base}/{_checked_id(job_id)}")

    def delete(self, job_id: str) -> None:
        """Remove an ended job and its data and result files from Salesforce (INT-128).
        Salesforce takes it only once the job is UploadComplete, JobComplete, Aborted or
        Failed, and answers 204."""
        self._send("DELETE", f"{self._base}/{_checked_id(job_id)}", b"", JSON, JSON)

    def results(self, job_id: str, kind: ResultKind, dest: Path) -> None:
        """Stream one result file to ``dest``, a new owner-only file (INT-122). With a
        transport that streams, nothing is held in memory but one piece at a time; a
        transport that only sends whole answers keeps the old bounded read. A failed
        download leaves no file."""
        path = f"{self._base}/{_checked_id(job_id)}/{_RESULT_PATHS[kind]}"
        descriptor = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        kept = False
        try:
            with os.fdopen(descriptor, "wb") as out:
                if isinstance(self._http, HttpDownload):
                    reply = self._http.download(
                        path, out, accept=CSV, max_bytes=self._max_result_bytes
                    )
                    self._read(reply)
                else:
                    # A transport that only sends whole answers: the old bounded read.
                    content = self._send("GET", path, b"", JSON, CSV)
                    if len(content) > self._max_result_bytes:
                        raise IngestResultTooLargeError
                    out.write(content)
            kept = True
        except SalesforceReplyTooLargeError:
            raise IngestResultTooLargeError from None
        except SalesforceReplyError:
            raise IngestNoAnswerError("A Bulk result file could not be read.") from None
        except OSError, SalesforceUnreachableError:
            raise IngestNoAnswerError(
                "No answer came back from Salesforce for the Bulk result file."
            ) from None
        except IngestError:
            raise
        except DataLoaderError:
            raise IngestAccessDeniedError(401) from None
        finally:
            if not kept:
                dest.unlink(missing_ok=True)


__all__ = ["BulkIngestClient", "parse_job"]
