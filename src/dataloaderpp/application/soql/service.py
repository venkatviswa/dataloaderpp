"""The SOQL workbench service (INT-025, §9.2).

``check`` reads the statement, refuses anything but a plain SELECT and runs the
``SELECT COUNT()`` preview, so the scope is known before any record is read. ``run`` reads
pages up to the row cap and stops between pages when asked to cancel. ``open_as_dataset``
keeps the result as a restricted workspace table through the CSV import; ``export`` writes
that table through the export service with the query's source (org, API version,
operation and the query's hash) in the manifest. Log lines carry the query's fingerprint,
the operation and counts: never the query, whose literals can hold client data.
"""

from __future__ import annotations

import csv
import io
import logging
import time
from collections.abc import Callable, Iterator
from typing import Final

from dataloaderpp.application.exports import ExportRun, ExportService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.workspaces import WorkspaceService
from dataloaderpp.core.bulk_query import QueryOperation
from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.models import Artifact
from dataloaderpp.core.redaction import Safe, log_event
from dataloaderpp.core.registry import RegistryArchivedError
from dataloaderpp.core.soql import (
    DEFAULT_ROW_CAP,
    MAX_ROW_CAP,
    QueryResult,
    QueryScope,
    QuerySource,
    SoqlCancelledError,
    SoqlInputError,
    SoqlReader,
    SoqlRowCapError,
    count_soql,
    fingerprint,
    parse_select,
    query_sha256,
)
from dataloaderpp.core.workspace import check_environment_scope

_LOGGER: Final = logging.getLogger("dataloaderpp.soql")
#: The result is written as UTF-8 CSV with a comma and LF line endings for the import.
_CSV: Final = CsvOptions()
_CHUNK_ROWS: Final = 2000


def _operation(include_deleted: bool) -> QueryOperation:
    return QueryOperation.QUERY_ALL if include_deleted else QueryOperation.QUERY


def _never() -> bool:
    return False


class SoqlWorkbench:
    """Read-only SOQL against one verified session (the reader's), into one org's data.
    ``client_id`` is the client the environment belongs to: a result is kept only in one of
    its workspaces, never another client's or an Unassigned one (ENV-09)."""

    def __init__(
        self,
        reader: SoqlReader,
        workspaces: WorkspaceService,
        imports: ImportService,
        exports: ExportService,
        *,
        org_id: str,
        api_version: str,
        client_id: str,
        row_cap: int = DEFAULT_ROW_CAP,
        clock: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        if not 1 <= row_cap <= MAX_ROW_CAP:
            raise SoqlInputError(f"The row cap is a whole number from 1 to {MAX_ROW_CAP:,}.")
        self._reader = reader
        self._workspaces = workspaces
        self._imports = imports
        self._exports = exports
        self._org_id = org_id
        self._api_version = api_version
        self._client_id = client_id
        self._row_cap = row_cap
        self._clock = clock
        self._logger = logger if logger is not None else _LOGGER

    @property
    def row_cap(self) -> int:
        return self._row_cap

    @property
    def org_id(self) -> str:
        return self._org_id

    def _log(self, event: str, text: str, operation: QueryOperation, **fields: object) -> None:
        log_event(
            self._logger,
            logging.INFO,
            f"soql.{event}",
            fingerprint=Safe(fingerprint(text)),
            operation=Safe(operation.value),
            **fields,
        )

    def check(self, text: str, *, include_deleted: bool) -> QueryScope:
        """The scope of ``text`` without reading a record: one count call at most."""
        statement = parse_select(text)
        operation = _operation(include_deleted)
        counting = count_soql(statement)
        expected: int | None = None
        if counting is not None:
            expected = self._reader.count(counting, operation)
            if statement.limit is not None:
                expected = min(expected, statement.limit)
        self._log("checked", statement.text, operation, expected_rows=expected)
        return parse_contract(
            QueryScope,
            {
                "object_name": statement.object_name,
                "fields": statement.fields,
                "filtered": statement.filtered,
                "operation": operation,
                "expected_rows": expected,
                "limit": statement.limit,
                "org_id": self._org_id,
                "api_version": self._api_version,
            },
        )

    def run(
        self,
        text: str,
        *,
        include_deleted: bool,
        cancelled: Callable[[], bool] = _never,
    ) -> QueryResult:
        """Read ``text``'s rows up to the row cap; ``cancelled`` is asked between pages."""
        statement = parse_select(text)
        operation = _operation(include_deleted)
        started = self._clock()
        columns: tuple[str, ...] = ()
        rows: list[tuple[str | None, ...]] = []
        total = 0
        capped = False
        for page in self._reader.pages(statement.text, operation):
            if cancelled():
                self._log("cancelled", statement.text, operation, rows=len(rows))
                raise SoqlCancelledError
            total = max(total, page.total_size)
            if len(page.columns) > len(columns):
                columns = page.columns
            for row in page.rows:
                if len(rows) >= self._row_cap:
                    capped = True
                    break
                rows.append(tuple(row))
            if capped or (len(rows) >= self._row_cap and total > len(rows)):
                capped = True
                break
        width = len(columns)
        result = QueryResult(
            columns=columns,
            rows=tuple(row + (None,) * (width - len(row)) for row in rows),
            total_size=total,
            capped=capped,
            operation=operation,
            query_sha256=query_sha256(statement.text),
            fingerprint=fingerprint(statement.text),
            seconds=max(0.0, self._clock() - started),
        )
        self._log("ran", statement.text, operation, rows=len(rows), total=total, capped=capped)
        return result

    def _csv(self, result: QueryResult) -> Iterator[bytes]:
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(result.columns)
        for start in range(0, len(result.rows), _CHUNK_ROWS):
            writer.writerows(
                ["" if value is None else value for value in row]
                for row in result.rows[start : start + _CHUNK_ROWS]
            )
            yield buffer.getvalue().encode("utf-8")
            buffer.seek(0)
            buffer.truncate()
        if buffer.tell():
            yield buffer.getvalue().encode("utf-8")

    def open_as_dataset(
        self, workspace_id: str, result: QueryResult, *, active_client: str | None
    ) -> Artifact:
        """Keep ``result`` as a restricted table in the workspace."""
        if result.capped:
            raise SoqlRowCapError(self._row_cap)
        if not result.columns:
            raise SoqlInputError("The query returned no columns, so there is nothing to keep.")
        workspace = self._workspaces.get(workspace_id, active_client=active_client)
        check_environment_scope(workspace.client_id, self._client_id)
        if not workspace.active:
            raise RegistryArchivedError("workspace")
        imported = self._imports.import_csv_stream(
            workspace.id, self._csv(result), _CSV, active_client=active_client
        )
        log_event(
            self._logger,
            logging.INFO,
            "soql.kept",
            fingerprint=Safe(result.fingerprint),
            operation=Safe(result.operation.value),
            rows=imported.rows,
            table_artifact_id=Safe(imported.table.id),
        )
        return imported.table

    def export(
        self,
        workspace_id: str,
        result: QueryResult,
        path: str,
        fmt: ExportFormat,
        *,
        active_client: str | None,
        overwrite: bool = False,
    ) -> ExportRun:
        """Keep ``result`` as a table, then export it with the query's source in the
        manifest."""
        table = self.open_as_dataset(workspace_id, result, active_client=active_client)
        source = parse_contract(
            QuerySource,
            {
                "org_id": self._org_id,
                "api_version": self._api_version,
                "operation": result.operation,
                "query_sha256": result.query_sha256,
            },
        )
        return self._exports.export(
            workspace_id,
            table.id,
            path,
            fmt,
            active_client=active_client,
            overwrite=overwrite,
            source=source,
        )


__all__ = ["SoqlWorkbench"]
