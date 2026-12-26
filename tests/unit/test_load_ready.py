"""INT-149: Validate's ready rows as a load-ready CSV, for people who load with another tool.

The file is the exact Bulk 2.0 CSV our own load would send: Salesforce field names as
headers, ``Parent.Key`` for a lookup, ``#N/A`` where the mapping clears a field on an
upsert, blocked rows and rows set aside left out and listed in the manifest beside it. A
strict workspace lets the file out only for an approved masked table, with the refusal a
load gets. Every name, key and value here is made up."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from dataloaderpp.application.exports import LoadReadyService, manifest_path_for
from dataloaderpp.application.imports import ImportService
from dataloaderpp.application.mappings import MappingService
from dataloaderpp.application.validation import ValidationRun, ValidationService
from dataloaderpp.core.exports import (
    DATA_LOADER_NOTE,
    ExportExistsError,
    ExportFolderMissingError,
    ExportWarning,
    LoadReadyNothingError,
)
from dataloaderpp.core.imports import CsvOptions
from dataloaderpp.core.load_settings import LoadSettings
from dataloaderpp.core.mapping import Mapping, Operation
from dataloaderpp.core.strict_release import StrictExportError
from dataloaderpp.engines.serialization import bulk_parts
from tests.unit.test_masking_strategies import Setup
from tests.unit.test_strict_release import CONTACT, Strict

#: The strict release tests' Contact, with ReportsToId's relationship name, which a lookup
#: by key is sent under (ReportsTo.Legacy_Key__c).
DESCRIBE = CONTACT.model_copy(
    update={
        "fields": tuple(
            f.model_copy(update={"relationship_name": "ReportsTo"})
            if f.name == "ReportsToId"
            else f
            for f in CONTACT.fields
        )
    }
)
ROWS = (
    b"Legacy_Key__c,FirstName,Email,Boss\n"
    b"LR-1,Ana,ana@example.com,LR-9\n"
    b"LR-2,,theo@example.com,\n"
    b"LR-3,Priya,not-an-email,\n"
    b"LR-4,Sam,sam@example.org,\n"
)


def _mapping(operation: Operation = Operation.INSERT, **extra: Any) -> Mapping:
    first: dict[str, Any] = {"target": "FirstName", "source": "FirstName"}
    if operation is Operation.UPSERT:
        first["clear"] = True
    return Mapping.model_validate(
        {
            "mapping_id": "contacts",
            "object": "Contact",
            "operation": operation,
            "fields": [
                {"target": "Legacy_Key__c", "source": "Legacy_Key__c"},
                first,
                {"target": "Email", "source": "Email"},
                {
                    "target": "ReportsToId",
                    "source": "Boss",
                    "lookup": {"object": "Contact", "field": "Legacy_Key__c"},
                },
            ],
            **extra,
        }
    )


class Ready(Strict):
    def __init__(self, setup: Setup, tmp_path: Path) -> None:
        super().__init__(setup)
        self.out = tmp_path / "out"
        self.out.mkdir()
        self.mappings = MappingService(setup.workspaces, setup.store)
        self.validation = ValidationService(setup.workspaces, setup.store, self.mappings)
        self.service = LoadReadyService(
            setup.workspaces,
            self.validation,
            self.mappings,
            setup.store,
            release=self.release,
            logger=setup.logger,
        )
        source = tmp_path / "people.csv"
        source.write_bytes(ROWS)
        self.people = (
            ImportService(setup.workspaces, setup.store)
            .import_csv(setup.workspace.id, source, CsvOptions(), active_client=self.client)
            .table.id
        )

    @property
    def ws(self) -> str:
        return self.setup.workspace.id

    def run(self, table_id: str, mapping: Mapping) -> ValidationRun:
        saved = self.mappings.save(self.ws, mapping, active_client=self.client)
        return self.validation.run(
            self.ws, table_id, saved.mapping_id, DESCRIBE, active_client=self.client
        )

    def write(self, run: ValidationRun, name: str = "contacts.csv", **kw: Any) -> Any:
        return self.service.write(
            run, DESCRIBE, str(self.out / name), active_client=self.client, **kw
        )


@pytest.fixture
def ready(tmp_path: Path) -> Iterator[Ready]:
    setup = Setup(tmp_path)
    try:
        yield Ready(setup, tmp_path)
    finally:
        setup.registry_store.close()


def _rows(path: Path) -> list[list[str]]:
    return list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))


def test_writes_ready_rows_with_salesforce_headers_and_lists_what_was_left_out(
    ready: Ready,
) -> None:
    run = ready.run(ready.people, _mapping())
    assert ready.service.ready_rows(run) == 3
    done = ready.write(run)
    rows = _rows(done.path)
    assert rows[0] == ["Legacy_Key__c", "FirstName", "Email", "ReportsTo.Legacy_Key__c"]
    assert [row[0] for row in rows[1:]] == ["LR-1", "LR-2", "LR-4"]
    assert rows[1][3] == "LR-9"
    assert done.manifest_path == ready.out / "contacts.manifest.json"
    manifest = json.loads(done.manifest_path.read_text(encoding="utf-8"))
    assert manifest["kind"] == "load_ready"
    assert manifest["object"] == "Contact"
    assert manifest["operation"] == "insert"
    assert manifest["rows"] == 3
    assert manifest["rows_left_out"] == 1
    assert manifest["left_out"][0]["lineage"] == [3]  # LR-3, by its row number
    assert manifest["headers"] == rows[0]
    assert manifest["file_sha256"] == hashlib.sha256(done.path.read_bytes()).hexdigest()
    assert manifest["data_loader_note"] == DATA_LOADER_NOTE
    assert manifest["warnings"] == [ExportWarning.UNMASKED.value]
    assert manifest["source_artifact_id"] == ready.people
    assert "not-an-email" not in done.manifest_path.read_text(encoding="utf-8")
    exports = ready.setup.store.list_exports(ready.workspace.folder)
    assert [e.export_id for e in exports] == [manifest["export_id"]]
    assert exports[0].rows == 3


def test_an_upsert_clears_with_na_and_leaves_other_blanks_blank(ready: Ready) -> None:
    run = ready.run(ready.people, _mapping(Operation.UPSERT, external_id_field="Legacy_Key__c"))
    done = ready.write(run)
    rows = {row[0]: row for row in _rows(done.path)[1:]}
    assert rows["LR-2"][1] == "#N/A"  # FirstName is marked clear
    assert rows["LR-2"][3] == ""  # the lookup isn't: blank means no change
    assert done.manifest.external_id_field == "Legacy_Key__c"


def test_rows_set_aside_are_left_out_and_listed_as_set_aside(ready: Ready) -> None:
    # Only rows with a finding can be set aside; LR-3's bad email is one.
    run = ready.validation.exclude(ready.run(ready.people, _mapping()), [3])
    assert ready.service.ready_rows(run) == 3
    done = ready.write(run)
    assert [row[0] for row in _rows(done.path)[1:]] == ["LR-1", "LR-2", "LR-4"]
    reasons = {group.reason: group.lineage for group in done.manifest.left_out}
    assert reasons == {"excluded_by_user": (3,)}


def test_every_row_blocked_writes_nothing(ready: Ready, tmp_path: Path) -> None:
    source = tmp_path / "bad.csv"
    source.write_bytes(b"Legacy_Key__c,FirstName,Email,Boss\nLR-7,Al,nope,\n")
    bad = (
        ImportService(ready.setup.workspaces, ready.setup.store)
        .import_csv(ready.ws, source, CsvOptions(), active_client=ready.client)
        .table.id
    )
    run = ready.run(bad, _mapping())
    with pytest.raises(LoadReadyNothingError) as caught:
        ready.write(run)
    assert str(caught.value) == "Every row has a blocking error, so there is nothing ready to load."
    assert list(ready.out.iterdir()) == []


def test_an_existing_file_is_kept_unless_overwrite(ready: Ready) -> None:
    run = ready.run(ready.people, _mapping())
    (ready.out / "contacts.csv").write_text("mine\n", encoding="utf-8")
    with pytest.raises(ExportExistsError):
        ready.write(run)
    assert (ready.out / "contacts.csv").read_text(encoding="utf-8") == "mine\n"
    done = ready.write(run, overwrite=True)
    assert len(_rows(done.path)) == 4
    with pytest.raises(ExportFolderMissingError):
        ready.write(run, name="missing/contacts.csv")


def test_the_manifest_sits_beside_the_file_by_its_stem() -> None:
    assert manifest_path_for(Path("/x/contacts_clean.load-ready.csv")).name == (
        "contacts_clean.load-ready.manifest.json"
    )


def test_a_strict_workspace_refuses_an_unmasked_table_as_a_load_would(ready: Ready) -> None:
    ready.strict_client()
    run = ready.run(ready.people, _mapping())
    with pytest.raises(StrictExportError) as caught:
        ready.write(run)
    assert str(caught.value).startswith(
        "This workspace is in strict privacy mode, so only an approved masked table can leave it."
    )
    assert list(ready.out.iterdir()) == []
    assert "privacy.release.refused" in ready.setup.stream.getvalue()


def test_a_strict_workspace_lets_an_approved_masked_table_out_with_no_warning(
    ready: Ready,
) -> None:
    ready.strict_client()
    masked = ready.masked()
    mapping = Mapping.model_validate(
        {
            "mapping_id": "masked",
            "object": "Contact",
            "operation": "insert",
            "fields": [
                {"target": "Legacy_Key__c", "source": "Legacy_Key__c"},
                {"target": "FirstName", "source": "FirstName"},
            ],
        }
    )
    done = ready.write(ready.run(masked, mapping))
    assert done.manifest.warnings == ()
    assert done.manifest.rows == 2
    log = ready.setup.stream.getvalue()
    assert "export.load_ready.written" in log
    assert "Ann" not in log
    assert "LM-1" not in log


def test_the_file_holds_the_same_bytes_a_bulk_load_would_send(ready: Ready) -> None:
    run = ready.run(ready.people, _mapping(Operation.UPSERT, external_id_field="Legacy_Key__c"))
    done = ready.write(run)
    table = ready.path(done.manifest.artifact_id)
    parts = bulk_parts(table, run.mapping, DESCRIBE, LoadSettings(insert_nulls=True))
    assert [done.path.read_bytes()] == [part.data for part in parts]
