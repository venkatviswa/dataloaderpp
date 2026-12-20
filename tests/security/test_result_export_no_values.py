"""INT-130, ENC-06, CLI-08: saving a job's results writes record values only to the file the
user chose. state.sqlite, the workspace's artifacts, the log, the saved result, the CLI's
output and every refusal hold no value and no path, even when Salesforce's message repeats
a value."""

import io
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

import tests.plan_setup as plan_setup
from dataloaderpp.application.jobs import ResultExport
from dataloaderpp.cli.main import main
from dataloaderpp.core.collections import RecordError, RecordOutcome, RecordStatus
from dataloaderpp.core.reconcile import ResultDetail
from dataloaderpp.core.redaction import Redactor, configure_logging
from dataloaderpp.core.result_export import ResultExportError, ResultFileKind, ResultFormat
from dataloaderpp.infrastructure.workspace import STATE_FILE
from dataloaderpp.infrastructure.workspace.store import ARTIFACTS
from tests.unit.test_collections_run import committed, rolled_back
from tests.unit.test_reconcile_service import FIVE, Setup

VALUES = ("Zelda Quartermaine", "zelda@example.invalid", "555-0199")
FOLDER = "client-acme-secret"


def _clean(text: str) -> None:
    for value in (*VALUES, FOLDER):
        assert value not in text


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Setup]:
    monkeypatch.setattr(
        plan_setup, "CSV", FIVE.replace(b"Cy,555-0102", f"{VALUES[0]},{VALUES[2]}".encode())
    )
    stream = io.StringIO()
    logger = logging.getLogger("test.result_export.no_values")
    configure_logging(stream, Redactor(), logger=logger)
    made = Setup(tmp_path, logger)
    made.stream = stream  # type: ignore[attr-defined]
    made.exporter = ResultExport(made.reconciler, made.jobs, made.workspaces, logger=logger)  # type: ignore[attr-defined]
    yield made
    made.close()


def _job(setup: Setup) -> str:
    bad = RecordOutcome(
        row=3,
        status=RecordStatus.FAILED,
        errors=(RecordError(status_code="X", fields=("Name",), message=f"bad {VALUES[1]}"),),
    )
    return setup.collections_job(
        (committed(1), committed(2)), (bad, rolled_back(4)), (committed(5),)
    )


def test_the_values_go_to_the_chosen_file_and_nowhere_else(setup: Setup) -> None:
    job_id = _job(setup)
    folder = setup.tmp_path / FOLDER
    folder.mkdir()
    artifacts = Path(setup.workspace.folder) / ARTIFACTS
    before = sorted(path.name for path in artifacts.iterdir())
    exporter: ResultExport = setup.exporter  # type: ignore[attr-defined]
    saved = exporter.save(
        setup.workspace.id,
        job_id,
        ResultFileKind.FAILURES,
        folder / "failures.csv",
        ResultFormat.CSV,
        active_client=setup.client.id,
    )
    written = (folder / "failures.csv").read_text(encoding="utf-8")
    assert VALUES[0] in written
    assert f"bad {VALUES[1]}" in written
    _clean(saved.model_dump_json())
    _clean(setup.stream.getvalue())  # type: ignore[attr-defined]
    state = (Path(setup.workspace.folder) / STATE_FILE).read_bytes()
    for text in (*VALUES, FOLDER):
        assert text.encode() not in state
    assert sorted(path.name for path in artifacts.iterdir()) == before


def test_the_detail_kept_for_a_save_prints_no_value(setup: Setup) -> None:
    found = setup.reconciler.detailed(
        setup.workspace.id, _job(setup), active_client=setup.client.id
    )
    assert VALUES[1] in found.detail.messages[3][0]
    _clean(repr(found))
    _clean(repr(found.detail))
    assert repr(ResultDetail(messages={1: (VALUES[0],)})) == "ResultDetail(created=0, messages=1)"


def test_a_refusal_names_no_value(setup: Setup) -> None:
    exporter: ResultExport = setup.exporter  # type: ignore[attr-defined]
    job_id = _job(setup)
    with pytest.raises(ResultExportError) as refused:
        exporter.save(
            setup.workspace.id,
            job_id,
            ResultFileKind.FAILURES,
            setup.tmp_path / FOLDER / "missing" / "failures.csv",
            ResultFormat.CSV,
            active_client=setup.client.id,
        )
    _clean(str(refused.value))


def test_the_cli_prints_counts_never_a_value(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    job_id = _job(setup)
    out_file = setup.tmp_path / "failures.csv"
    env = {"DLPP_DATA_DIR": str(setup.tmp_path / "data")}
    for json_flag in ([], ["--json"]):
        code = main(
            [
                *json_flag,
                "job",
                "export",
                job_id,
                "--workspace",
                "Q4",
                "--client",
                "Acme",
                "--kind",
                "failures",
                "--out",
                str(out_file),
                "--force",
            ],
            environ=env,
        )
        out = capsys.readouterr()
        assert code == 0, out
        _clean(out.out + out.err)
    assert VALUES[0] in out_file.read_text(encoding="utf-8")
