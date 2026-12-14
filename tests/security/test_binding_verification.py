"""INT-021: org ID and user are verified before use and a mismatch blocks (CON-04, ENV-12,
AC-25, AC-36). The delegated `sf` access token never reaches the registry, a log line,
the output or a process argument."""

import io
import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from dataloaderpp.cli.exit_codes import EXIT_FOR_ERROR
from dataloaderpp.cli.main import main
from dataloaderpp.connectors.salesforce.auth.sf_cli import SfCli, SfCliSessionOpener
from dataloaderpp.core.bindings import (
    OrgBindingMismatchError,
    OrgTypeMismatchError,
    ProfileUserMismatchError,
    VerifiedType,
)
from dataloaderpp.core.redaction import Redactor, configure_logging
from tests.unit._signin_fakes import (
    ACCESS_TOKEN,
    INSTANCE_URL,
    ORG_ID,
    OTHER_ORG_ID,
    OTHER_USER_ID,
    SF_PATH,
    USER_ID,
    FakeConnectionFactory,
    FakeOpener,
    FakeSfCli,
    identity,
    json_reply,
)

OPENER = "dataloaderpp.bootstrap.default_session_opener"
LOGIN = ["login", "Acme", "Core", "UAT", "--method", "sf-cli", "--alias", "synthetic-dev"]


def _records(*rows: dict[str, object]) -> dict[str, object]:
    return {"totalSize": len(rows), "done": True, "records": list(rows)}


def _org_answers() -> list[object]:
    return [
        json_reply([{"version": "66.0", "url": "/services/data/v66.0"}]),
        json_reply(
            _records(
                {
                    "Id": ORG_ID,
                    "IsSandbox": True,
                    "OrganizationType": "Enterprise Edition",
                    "TrialExpirationDate": None,
                }
            )
        ),
        json_reply(_records({"Id": USER_ID})),
    ]


@pytest.fixture
def env(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    environ = {"DLPP_DATA_DIR": str(tmp_path)}
    assert main(["client", "create", "Acme"], environ=environ) == 0
    assert main(["env", "create", "Acme", "Core", "UAT", "--type", "sandbox"], environ=environ) == 0
    capsys.readouterr()
    return environ


@pytest.mark.parametrize(
    ("found", "error"),
    [
        (identity(org_id=OTHER_ORG_ID), "org_binding_mismatch"),
        (identity(user_id=OTHER_USER_ID), "profile_user_mismatch"),
    ],
)
def test_mismatch_blocks_with_exit_12(
    env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    found: object,
    error: str,
) -> None:
    opener = FakeOpener()
    monkeypatch.setattr(OPENER, lambda environ, redactor: opener)
    assert main([*LOGIN, "--confirm-org", ORG_ID], environ=env) == 0
    opener.found = found  # type: ignore[assignment]
    capsys.readouterr()
    assert main(["--json", "verify", "Acme", "Core", "UAT"], environ=env) == 12
    assert json.loads(capsys.readouterr().out)["error"] == error


def test_type_mismatch_blocks_the_first_binding(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opener = FakeOpener(identity(verified_type=VerifiedType.PRODUCTION))
    monkeypatch.setattr(OPENER, lambda environ, redactor: opener)
    assert main(["--json", *LOGIN, "--confirm-org", ORG_ID], environ=env) == 12
    assert json.loads(capsys.readouterr().out)["error"] == "org_type_mismatch"


def test_errors_are_identity_mismatches() -> None:
    for error in (OrgBindingMismatchError, OrgTypeMismatchError, ProfileUserMismatchError):
        assert EXIT_FOR_ERROR[error.code] == 12


def test_real_opener_keeps_the_token_out_of_every_store(
    env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """The real `sf` session opener over a fake `sf` and a fake HTTPS connection, through
    the CLI: the token is used only in the bearer header."""
    fake_sf = FakeSfCli()
    factory = FakeConnectionFactory(_org_answers())  # type: ignore[arg-type]
    log = io.StringIO()

    def opener(environ: object, redactor: Redactor) -> SfCliSessionOpener:
        configure_logging(log, redactor, level=logging.DEBUG)
        cli = SfCli(runner=fake_sf, which=lambda name: SF_PATH, environ={"PATH": "/usr/bin"})
        return SfCliSessionOpener(
            cli,
            ssl_context=lambda: None,  # type: ignore[arg-type,return-value]
            redactor=redactor,
            connection_factory=factory,
            environ={},
        )

    monkeypatch.setattr(OPENER, opener)
    assert main(["--json", *LOGIN, "--confirm-org", ORG_ID], environ=env) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["result"]["org_id"] == ORG_ID
    # Used: only as the bearer header.
    assert all(r[3]["Authorization"] == f"Bearer {ACCESS_TOKEN}" for r in factory.requests)
    # Never: process arguments, output, logs, the registry file.
    assert all(ACCESS_TOKEN not in " ".join(call) for call in fake_sf.calls)
    assert ACCESS_TOKEN not in out.out + out.err
    assert ACCESS_TOKEN not in log.getvalue()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert ACCESS_TOKEN.encode() not in path.read_bytes()
    with closing(sqlite3.connect(tmp_path / "registry.sqlite")) as raw:
        rows = raw.execute("SELECT * FROM environment_bindings").fetchall()
    assert len(rows) == 1
    assert INSTANCE_URL in rows[0]
