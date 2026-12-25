"""The fake data service (INT-135): made-up rows for one object, stored as a table.

The plan comes from the object's describe (``core/fake_data``), the rows from the engine
(``engines/fake_rows``), and the table goes into the workspace through the import service's
CSV path, so it is stored, traced and mapped like any imported file. Nothing here talks to
an org. Log events carry IDs and counts: object and field names can name a client.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final

from dataloaderpp.application.imports import ImportService
from dataloaderpp.core.fake_data import FakePlan, FakeRequest, plan_fake_fields
from dataloaderpp.core.imports import CsvImport, CsvOptions
from dataloaderpp.core.redaction import log_event
from dataloaderpp.core.schema import ObjectDescribe
from dataloaderpp.engines.fake_rows import STEP_VERSION, make_rows

_LOGGER: Final = logging.getLogger("dataloaderpp.fake_data")


@dataclass(frozen=True, slots=True)
class FakeData:
    """What was made: the plan as the engine used it, the stored table and the versions
    that, with the seed and the describe, make the same rows again."""

    plan: FakePlan
    request: FakeRequest
    imported: CsvImport
    faker_version: str
    step_version: str = STEP_VERSION


class FakeDataService:
    def __init__(self, imports: ImportService, *, logger: logging.Logger | None = None) -> None:
        self._imports = imports
        self._logger = logger if logger is not None else _LOGGER

    def make(
        self,
        workspace_id: str,
        describe: ObjectDescribe,
        request: FakeRequest,
        *,
        active_client: str | None,
    ) -> FakeData:
        """Make ``request.rows`` rows for ``describe``'s object and store them as a new
        table of the workspace. An object with no field to fill stores nothing."""
        plan = plan_fake_fields(describe, required_only=request.required_only)
        made = make_rows(plan, request)
        text = made.frame.write_csv()
        imported = self._imports.import_csv_stream(
            workspace_id, [text.encode("utf-8")], CsvOptions(), active_client=active_client
        )
        log_event(
            self._logger,
            logging.INFO,
            "fake_data.made",
            workspace_id=workspace_id,
            table_artifact_id=imported.table.id,
            rows=imported.rows,
            columns=len(made.plan.columns),
            skipped=len(made.plan.skipped),
            required_missing=len(made.plan.required_missing),
        )
        return FakeData(
            plan=made.plan, request=request, imported=imported, faker_version=made.faker_version
        )
