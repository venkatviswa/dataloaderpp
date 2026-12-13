"""INT-029: Excel mapping sheets to mapping files (VAL-10, AC-28). Every value is made up."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from dataloaderpp.core.imports import XlsxInvalidError, XlsxSheetNotFoundError
from dataloaderpp.core.mapping import MAX_ENTRIES, FieldEntry, Lookup, Operation
from dataloaderpp.core.mapping_import import (
    TEMPLATE_HEADERS,
    HeaderMap,
    ImportOptions,
    MappingHeadersMissingError,
    MappingImport,
    MappingImportTooLargeError,
)
from dataloaderpp.engines.mapping_sheet import read_mapping_sheet
from tests.unit._xlsx import workbook

OPTIONS = ImportOptions(mapping_id="contact-insert", object="Contact", operation=Operation.INSERT)
HEAD = list(TEMPLATE_HEADERS)


def _row(
    source: str | None = None,
    target_object: str | None = "Contact",
    target: str | None = None,
    transform: str | None = None,
    constant: Any = None,
    key: str | None = None,
    notes: str | None = None,
) -> list[Any]:
    return [source, target_object, target, transform, constant, key, notes]


def _book(tmp_path: Path, rows: list[list[Any]], name: str = "map.xlsx", **kw: Any) -> Path:
    return workbook(tmp_path / name, [("Mapping", [HEAD, *rows])], **kw)


def _read(path: Path, options: ImportOptions = OPTIONS, **kwargs: Any) -> MappingImport:
    return read_mapping_sheet(path, options, **kwargs)


def _entries(result: MappingImport) -> list[FieldEntry]:
    assert result.mapping is not None
    return list(result.mapping.fields)


def _codes(result: MappingImport) -> list[tuple[str, int]]:
    return [(p.code, p.line) for p in result.problems]


def test_the_template_sheet(tmp_path: Path) -> None:
    path = _book(
        tmp_path,
        [
            _row("Last Name", target="LastName", notes="required"),
            _row("Email", target="Email"),
            _row(target="LeadSource", constant="Web"),
            _row("Acct Key", target="AccountId", key="Account.Legacy_Key__c"),
            _row(target="Level__c", constant=3),
        ],
    )
    result = _read(path)
    assert result.problems == ()
    assert result.skipped_rows == 0
    assert _entries(result) == [
        FieldEntry(target="LastName", source="Last Name"),
        FieldEntry(target="Email", source="Email"),
        FieldEntry(target="LeadSource", constant="Web"),
        FieldEntry(
            target="AccountId",
            source="Acct Key",
            lookup=Lookup(object="Account", field="Legacy_Key__c"),
        ),
        FieldEntry(target="Level__c", constant="3"),
    ]


def test_rows_for_other_objects_are_skipped_and_counted(tmp_path: Path) -> None:
    path = _book(
        tmp_path,
        [
            _row("Name", target_object="Account", target="Name"),
            _row("Last", target="LastName"),
            _row("Last", target_object="contact", target="FirstName"),
            _row("Phone", target_object=None, target="Phone"),
            _row("Subject", target_object="Case", target="Subject", transform="upper"),
        ],
    )
    result = _read(path)
    assert result.skipped_rows == 2
    assert result.problems == ()
    assert [e.target for e in _entries(result)] == ["LastName", "FirstName", "Phone"]


def test_headers_match_without_case_or_spaces_and_in_any_order(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx",
        [("S", [["  target field ", "SOURCE COLUMN"], ["LastName", "Last"]])],
    )
    assert _entries(_read(path)) == [FieldEntry(target="LastName", source="Last")]


def test_a_header_map_names_other_headers(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx",
        [
            (
                "S",
                [
                    ["CSV Header", "SF Field", "Default"],
                    ["Last", "LastName", None],
                    [None, "LeadSource", "Web"],
                ],
            )
        ],
    )
    headers = HeaderMap(source_column="csv header", target_field="SF Field", constant="Default")
    assert _entries(_read(path, headers=headers)) == [
        FieldEntry(target="LastName", source="Last"),
        FieldEntry(target="LeadSource", constant="Web"),
    ]


def test_a_header_map_replaces_only_the_headers_it_names(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx",
        [("S", [["Field", "Source Column"], ["LastName", "Last"]])],
    )
    result = _read(path, headers=HeaderMap(target_field="Field"))
    assert _entries(result) == [FieldEntry(target="LastName", source="Last")]


@pytest.mark.parametrize(
    "header",
    [
        ["Source Column", "Notes"],  # no Target Field
        ["Target Field", "Notes"],  # neither Source Column nor Constant
        ["Target Field", "Source Column", "source column"],  # matched twice
    ],
)
def test_missing_headers_stop_the_import(tmp_path: Path, header: list[str]) -> None:
    path = workbook(tmp_path / "m.xlsx", [("S", [header, ["PlantedCellOne", "b", "c"]])])
    with pytest.raises(MappingHeadersMissingError) as caught:
        _read(path)
    assert "PlantedCellOne" not in caught.value.message


def test_a_constant_only_sheet_is_fine(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx", [("S", [["Target Field", "Constant"], ["LeadSource", "Web"]])]
    )
    assert _entries(_read(path)) == [FieldEntry(target="LeadSource", constant="Web")]


@pytest.mark.parametrize(
    ("row", "code"),
    [
        (_row("A", target="Name", constant="x"), "source_and_constant"),
        (_row(target="Name"), "no_source"),
        (_row("A"), "no_target"),
        (_row(target=None, constant="x"), "no_target"),
        (_row("A", target="Name", transform="trim"), "transform_not_imported"),
        (_row("A", target="AccountId", key="Account"), "lookup_key_invalid"),
        (_row("A", target="AccountId", key="Account.Bad Name"), "lookup_key_invalid"),
        (_row("A", target="AccountId", key="A.B.C"), "lookup_key_invalid"),
        (_row("A", target="Not A Name"), "name_invalid"),
        (_row("__dlpp_row", target="Name"), "entry_invalid"),
    ],
)
def test_problem_rows_are_left_out(tmp_path: Path, row: list[Any], code: str) -> None:
    path = _book(tmp_path, [_row("Last", target="LastName"), row])
    result = _read(path)
    assert _codes(result) == [(code, 3)]
    assert _entries(result) == [FieldEntry(target="LastName", source="Last")]


def test_row_numbers_are_the_ones_excel_shows(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx",
        [("S", [])],
        cells={
            "S": {
                "C4": "Source Column",
                "D4": "Target Field",
                "C5": "Last",
                "D5": "LastName",
                "C7": "Bad",
            }
        },
    )
    result = _read(path)
    assert _codes(result) == [("no_target", 7)]
    assert _entries(result) == [FieldEntry(target="LastName", source="Last")]


def test_blank_rows_and_notes_only_rows_are_ignored(tmp_path: Path) -> None:
    path = _book(
        tmp_path,
        [
            _row("Last", target="LastName"),
            _row(target_object=None),
            _row(target_object=None, notes="a section heading"),
            _row(" ", target_object=" ", target=" "),
        ],
    )
    result = _read(path)
    assert result.problems == ()
    assert len(_entries(result)) == 1


def test_cells_are_trimmed(tmp_path: Path) -> None:
    path = _book(tmp_path, [_row("  Last  ", target=" LastName ", target_object=" Contact ")])
    assert _entries(_read(path)) == [FieldEntry(target="LastName", source="Last")]


def test_formulas_are_read_as_their_saved_values(tmp_path: Path) -> None:
    path = _book(tmp_path, [_row(target="Name", constant="=1+1")])
    # openpyxl saves a formula without a cached value, as Excel would before calculating.
    result = _read(path)
    assert _codes(result) == [("no_source", 2)]


def test_constants_are_not_for_delete(tmp_path: Path) -> None:
    options = ImportOptions(mapping_id="d", object="Contact", operation=Operation.DELETE)
    path = _book(tmp_path, [_row("Id", target="Id"), _row(target="Name", constant="x")])
    result = _read(path, options)
    assert _codes(result) == [("constant_not_allowed", 3)]


def test_the_chosen_sheet(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx",
        [
            ("Readme", [["Instructions"]]),
            ("Contact map", [["Source Column", "Target Field"], ["Last", "LastName"]]),
        ],
    )
    assert _entries(_read(path, sheet="Contact map")) == [
        FieldEntry(target="LastName", source="Last")
    ]
    with pytest.raises(XlsxSheetNotFoundError):
        _read(path, sheet="Nope")


def test_the_first_visible_sheet_by_default(tmp_path: Path) -> None:
    path = workbook(
        tmp_path / "m.xlsx",
        [
            ("Hidden", [["Source Column", "Target Field"], ["X", "Name"]]),
            ("Map", [["Source Column", "Target Field"], ["Last", "LastName"]]),
        ],
        hidden=["Hidden"],
    )
    assert _entries(_read(path)) == [FieldEntry(target="LastName", source="Last")]


def test_a_damaged_workbook_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.xlsx"
    path.write_bytes(b"not a zip")
    with pytest.raises(XlsxInvalidError):
        _read(path)


def test_nothing_importable_gives_no_mapping(tmp_path: Path) -> None:
    path = _book(tmp_path, [_row("A")])
    result = _read(path)
    assert result.mapping is None
    assert _codes(result) == [("no_target", 2)]


def test_entry_cap(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Source Column", "Target Field"])
    for index in range(MAX_ENTRIES + 1):
        sheet.append([f"C{index}", f"F{index}__c"])
    book.save(tmp_path / "big.xlsx")
    with pytest.raises(MappingImportTooLargeError):
        _read(tmp_path / "big.xlsx")
