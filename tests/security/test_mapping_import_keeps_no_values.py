"""INT-029: values in an imported .sdl file or mapping sheet never reach problems, errors,
command output or logs; they reach only the mapping file the user named (CLI-08)."""

import io
import json
import logging
from pathlib import Path

import pytest

from dataloaderpp.cli.main import main
from dataloaderpp.core.mapping import Operation
from dataloaderpp.core.mapping_import import ImportOptions
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.engines.mapping_sheet import read_mapping_sheet
from dataloaderpp.engines.sdl_import import parse_sdl
from tests.security._planted import RECORD_VALUES
from tests.unit._xlsx import workbook

OPTIONS = ImportOptions(mapping_id="a", object="Account", operation=Operation.INSERT)


def _escaped(value: str) -> str:
    return value.replace("\\", "\\\\").replace(" ", "\\ ").replace(":", "\\:").replace("=", "\\=")


def _sdl() -> str:
    lines = []
    for index, value in enumerate(RECORD_VALUES):
        lines.append(f'"{_escaped(value)}"=Field{index}__c')  # a good constant
        lines.append(f"{_escaped(value)}=Bad Target {index}")  # a bad line naming a value
        lines.append(f'"{_escaped(value)}"=Name, ')  # a bad target list
    lines.append(f"{_escaped(RECORD_VALUES[0])}")  # no separator at all
    return "\n".join(lines) + "\n"


def test_sdl_problems_and_logs_hold_no_value() -> None:
    stream = io.StringIO()
    handler = configure_logging(stream, Redactor(), level=logging.DEBUG)
    try:
        result = parse_sdl(_sdl().encode("utf-8"), OPTIONS)
    finally:
        logging.getLogger().removeHandler(handler)
    assert result.mapping is not None
    reported = json.dumps([p.model_dump() for p in result.problems]) + stream.getvalue()
    for value in RECORD_VALUES:
        assert value not in reported
    assert {f.constant for f in result.mapping.fields} == set(RECORD_VALUES)


def test_sheet_problems_and_logs_hold_no_value(tmp_path: Path) -> None:
    rows: list[list[object]] = [
        ["Source Column", "Target Field", "Constant", "Transform", "Lookup/Translation Key"]
    ]
    for value in RECORD_VALUES:
        rows += [
            [value, None, None, None, None],
            [None, "Name", value, value, None],
            [value, "Name", value, None, None],
            [value, "AccountId", None, None, value],
            [None, "Description", value, None, None],
        ]
    path = workbook(tmp_path / "m.xlsx", [("Map", rows)])
    stream = io.StringIO()
    handler = configure_logging(stream, Redactor(), level=logging.DEBUG)
    try:
        result = read_mapping_sheet(path, OPTIONS)
    finally:
        logging.getLogger().removeHandler(handler)
    reported = json.dumps([p.model_dump() for p in result.problems]) + stream.getvalue()
    for value in RECORD_VALUES:
        assert value not in reported


@pytest.mark.parametrize("output", ["--json", "--text"])
def test_the_command_prints_no_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], output: str
) -> None:
    source = tmp_path / "planted.sdl"
    source.write_text(_sdl(), encoding="utf-8")
    out = tmp_path / "mapping.json"
    main(
        [
            output,
            "mapping",
            "import",
            str(source),
            "--object",
            "Account",
            "--operation",
            "insert",
            "--out",
            str(out),
        ],
        environ={"DLPP_DATA_DIR": str(tmp_path / "data")},
    )
    printed = capsys.readouterr()
    for value in RECORD_VALUES:
        assert value not in printed.out
        assert value not in printed.err
    assert out.exists()
