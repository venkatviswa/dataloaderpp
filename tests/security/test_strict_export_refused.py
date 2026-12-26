"""INT-151: in a strict privacy workspace only an approved masked table can leave as a file
(SPEC SQL-09, NBK-02). Every export route goes through ExportService or the load-ready
writer, so both are checked here; refused exports write no file and no manifest."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from dataloaderpp.application.exports import ExportService
from dataloaderpp.bootstrap import offline_services
from dataloaderpp.core.exports import ExportFormat, ExportWarning
from dataloaderpp.core.mapping import Mapping
from dataloaderpp.core.strict_release import StrictExportError
from tests.unit.test_load_ready import Ready
from tests.unit.test_masking_strategies import Setup

MASKED_MAPPING = Mapping.model_validate(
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


class Exports(Ready):
    def __init__(self, setup: Setup, tmp_path: Path) -> None:
        super().__init__(setup, tmp_path)
        self.exports = ExportService(
            setup.workspaces, setup.store, release=self.release, logger=setup.logger
        )

    def export(self, table_id: str, name: str = "out.csv") -> object:
        return self.exports.export(
            self.ws, table_id, str(self.out / name), ExportFormat.CSV, active_client=self.client
        )


@pytest.fixture
def strict(tmp_path: Path) -> Iterator[Exports]:
    setup = Setup(tmp_path)
    try:
        exports = Exports(setup, tmp_path)
        exports.strict_client()
        yield exports
    finally:
        setup.registry_store.close()


def _refused(strict: Exports, table_id: str) -> str:
    with pytest.raises(StrictExportError) as caught:
        strict.export(table_id)
    assert list(strict.out.iterdir()) == []
    return str(caught.value)


def test_an_imported_table_is_refused_with_no_file_or_manifest(strict: Exports) -> None:
    message = _refused(strict, strict.people)
    assert "only an approved masked table can leave it" in message
    assert "isn't a masked table" in message
    log = strict.setup.stream.getvalue()
    assert "privacy.release.refused" in log
    assert "export.written" not in log


def test_a_masked_table_without_a_matching_approval_is_refused(strict: Exports) -> None:
    masked = strict.masked(approve=False)
    assert "no privacy gate approval" in _refused(strict, masked)


def test_an_approved_masked_table_leaves_with_no_unmasked_warning(strict: Exports) -> None:
    done = strict.export(strict.masked())
    assert done.warnings == ()  # type: ignore[attr-defined]


def test_validates_clean_rows_of_a_masked_table_leave_and_its_issue_rows_are_refused(
    strict: Exports,
) -> None:
    masked = strict.masked()
    run = strict.run(masked, MASKED_MAPPING)
    clean = strict.validation.keep_clean(run, active_client=strict.client)
    assert strict.export(clean.table.id, "clean.csv").warnings == ()  # type: ignore[attr-defined]
    # Names checked as emails: every row has a finding, so there are issue rows to keep.
    names_as_emails = Mapping.model_validate(
        {
            "mapping_id": "names-as-emails",
            "object": "Contact",
            "operation": "insert",
            "fields": [
                {"target": "Legacy_Key__c", "source": "Legacy_Key__c"},
                {"target": "Email", "source": "FirstName"},
            ],
        }
    )
    run = strict.run(masked, names_as_emails)
    issues = strict.validation.keep_issues(run, active_client=strict.client)
    with pytest.raises(StrictExportError):
        strict.export(issues.table.id, "issues.csv")
    assert not (strict.out / "issues.csv").exists()


def test_a_workspace_that_isnt_strict_exports_as_before_with_the_warning(
    strict: Exports,
) -> None:
    strict.strict_client(on=False)
    done = strict.export(strict.people)
    assert done.warnings == (ExportWarning.UNMASKED,)  # type: ignore[attr-defined]


def test_the_load_ready_csv_is_refused_for_an_unmasked_table(strict: Exports) -> None:
    run = strict.run(strict.people, MASKED_MAPPING)
    with pytest.raises(StrictExportError):
        strict.write(run)
    assert list(strict.out.iterdir()) == []


def test_the_app_and_cli_export_service_carries_the_strict_check(tmp_path: Path) -> None:
    """Every caller (the CLI's export and query, Validate's exports, the Query page) gets
    ExportService from offline_services; it must be built with the strict release check."""
    with offline_services({"DLPP_DATA_DIR": str(tmp_path)}) as services:
        assert services.exports._release is services.release
