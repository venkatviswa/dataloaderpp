"""INT-135: `dlpp fake` keeps its made-up values in the stored table only. The log names no
value, field or object (field and object names can name a client), and the service has no
way to write to an org: it stores through the CSV import path."""

import io
import logging
from pathlib import Path

import dataloaderpp.application.fake_data.service as service_module
from dataloaderpp.application.fake_data import FakeDataService
from dataloaderpp.application.imports import ImportService
from dataloaderpp.core.fake_data import FakeRequest
from dataloaderpp.core.redaction import Redactor, configure_logging
from tests.unit._workbench import Workbench
from tests.unit.test_fake_data import contact


def test_the_log_holds_no_made_up_value_field_or_object(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test.security.fake_data")
    configure_logging(stream, Redactor(), logger=logger)
    bench = Workbench(tmp_path)
    try:
        imports = ImportService(bench.workspaces, bench.files, logger=logger)
        made = FakeDataService(imports, logger=logger).make(
            bench.ws, contact(), FakeRequest(rows=50, seed=11), active_client=bench.cid
        )
        frame = bench.read(made.imported.table.id)
    finally:
        bench.close()
    log = stream.getvalue()
    assert "fake_data.made" in log
    for column in ("Email", "LastName", "FirstName", "MailingCity", "Phone"):
        assert column not in log
        for value in frame[column].drop_nulls().to_list()[:20]:
            assert value not in log
    assert "Contact" not in log


def test_the_service_reaches_no_org() -> None:
    source = Path(service_module.__file__).read_text(encoding="utf-8")
    for name in ("salesforce", "bulk", "infrastructure", "httpx", "urllib", "socket"):
        assert name not in source.lower()
