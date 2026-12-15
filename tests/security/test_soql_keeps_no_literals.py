"""INT-025: a workbench query's literals never reach state.sqlite, the registry, the
manifest, an error or a log line (§9.2, STO-09)."""

import io
import logging
from pathlib import Path

import pytest

from dataloaderpp.core.exports import ExportFormat
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.soql import SoqlInputError, parse_select
from tests.unit.test_soql_workbench import FakeReader, Setup

PLANTED = "planted-literal-7731"
SOQL = f"SELECT Id, Name FROM Contact WHERE Email = '{PLANTED}@example.invalid'"  # noqa: S608


def _files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file() and p.suffix in {".sqlite", ".json", ".log"}]


def test_no_file_but_the_query_result_holds_a_literal(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    stream = io.StringIO()
    logger = logging.getLogger("dataloaderpp.soql.security")
    handler = configure_logging(stream, Redactor(), logger=logger)
    try:
        bench = setup.bench(FakeReader(4), logger=logger)
        bench.check(SOQL, include_deleted=False)
        result = bench.run(SOQL, include_deleted=False)
        bench.open_as_dataset(setup.workspace.id, result, active_client=setup.client.id)
        bench.export(
            setup.workspace.id,
            result,
            str(tmp_path / "out.csv"),
            ExportFormat.CSV,
            active_client=setup.client.id,
        )
    finally:
        logger.removeHandler(handler)
        setup.store.close()
    assert PLANTED not in stream.getvalue()
    for path in _files(tmp_path):
        assert PLANTED.encode() not in path.read_bytes(), path.name


def test_errors_never_quote_the_query() -> None:
    with pytest.raises(SoqlInputError) as caught:
        parse_select(f"SELECT Id FROM Contact WHERE Email = '{PLANTED}")  # noqa: S608
    assert PLANTED not in str(caught.value)
