"""INT-019: export contracts. Records and manifests hold IDs, counts, checksums and column
names; errors carry no value or path (PREP-09, SQL-09)."""

from datetime import UTC, datetime

import pytest

from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.exports import (
    UTC_NOTE,
    ExportColumnTypeError,
    ExportExistsError,
    ExportFolderMissingError,
    ExportFormat,
    ExportManifest,
    ExportNoColumnsError,
    ExportNotATableError,
    ExportRecord,
    ExportResult,
    ExportWarning,
    format_for,
)
from dataloaderpp.core.models import Classification, new_id

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
SHA = "a" * 64


def _record(**changes: object) -> ExportRecord:
    data: dict[str, object] = {
        "export_id": new_id("exp"),
        "artifact_id": new_id("art"),
        "artifact_sha256": SHA,
        "format": "csv",
        "rows": 3,
        "column_count": 2,
        "columns_excluded": 1,
        "file_sha256": "b" * 64,
        "created_at": NOW,
    }
    return parse_contract(ExportRecord, {**data, **changes})


def test_record_validates_and_refuses_bad_values() -> None:
    record = _record()
    assert record.format is ExportFormat.CSV
    for bad in ({"rows": -1}, {"format": "xlsx"}, {"file_sha256": "nope"}, {"column_count": 0}):
        with pytest.raises(ContractError):
            _record(**bad)


def test_record_holds_no_path_or_column_name() -> None:
    assert "path" not in ExportRecord.model_fields
    assert "columns" not in ExportRecord.model_fields


def test_manifest_carries_the_utc_note_and_column_names() -> None:
    manifest = parse_contract(
        ExportManifest,
        {
            "export_id": new_id("exp"),
            "artifact_id": new_id("art"),
            "artifact_sha256": SHA,
            "classification": Classification.DERIVED_RESTRICTED,
            "format": "parquet",
            "file_sha256": "c" * 64,
            "rows": 2,
            "columns": ["Id", "Name"],
            "columns_excluded": 0,
            "created_at": NOW,
        },
    )
    assert manifest.manifest_version == 1
    assert manifest.datetime_note == UTC_NOTE == "Date-time values are UTC."
    assert manifest.warnings == (ExportWarning.UNMASKED,)


def test_result_needs_at_least_one_column() -> None:
    with pytest.raises(ContractError):
        parse_contract(
            ExportResult, {"rows": 1, "columns": [], "columns_excluded": 0, "sha256": SHA}
        )


def test_format_for_reads_the_file_suffix() -> None:
    assert format_for("out.csv") is ExportFormat.CSV
    assert format_for("OUT.PARQUET") is ExportFormat.PARQUET
    assert format_for("out.txt") is None


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ExportNotATableError(), "export_not_a_table"),
        (ExportExistsError(), "export_target_exists"),
        (ExportFolderMissingError(), "export_folder_missing"),
        (ExportNoColumnsError(), "export_no_columns"),
        (ExportColumnTypeError("Stamp"), "export_column_type"),
    ],
)
def test_errors_have_stable_codes_and_plain_messages(error: Exception, code: str) -> None:
    assert error.code == code
    assert "Stamp" not in str(error)
    assert "/" not in str(error)
