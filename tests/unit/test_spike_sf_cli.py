"""INT-003: the sf CLI probe reports the output contract and never the token (CON-08)."""

import json
import subprocess
from types import ModuleType

import pytest

from tests.unit._spike import load_spike

ORG_ID = "00D000000000001AAA"
FAKE_TOKEN = ORG_ID[:15] + "!AQ0AQ" + "x" * 90  # synthetic, shaped like a session ID

DISPLAY = {
    "status": 0,
    "result": {
        "id": ORG_ID,
        "apiVersion": "66.0",
        "accessToken": "[redacted: use sf org auth show-access-token]",
        "instanceUrl": "https://example-dev-ed.develop.my.salesforce.com",
        "username": "dev@example.com",
        "clientId": "PlatformCLI",
        "connectedStatus": "Connected",
        "alias": "dlpp-dev",
        "sfdxAuthUrl": "force://should-never-be-copied",
    },
    "warnings": [],
}
TOKEN = {"status": 0, "result": {"accessToken": FAKE_TOKEN}, "warnings": ["sensitive"]}
ERROR = {
    "status": 1,
    "name": "NoAuthInfoFound",
    "message": "No authorization information found for dlpp-dev.",
    "exitCode": 1,
}


def _probe() -> ModuleType:
    return load_spike("probe_sf_cli", "int003")


def test_display_summary_keeps_only_identity_fields() -> None:
    summary = _probe().summarize_display(DISPLAY)
    assert summary["fields"] == {
        "id": ORG_ID,
        "apiVersion": "66.0",
        "instanceUrl": "https://example-dev-ed.develop.my.salesforce.com",
        "username": "dev@example.com",
        "clientId": "PlatformCLI",
        "connectedStatus": "Connected",
        "alias": "dlpp-dev",
    }
    assert sorted(summary["keys"]) == sorted(DISPLAY["result"])
    assert summary["access_token_redacted"] is True
    assert "force://" not in json.dumps(summary)


def test_token_summary_reports_shape_not_value() -> None:
    summary = _probe().summarize_token(TOKEN, org_id=ORG_ID)
    assert summary == {
        "keys": ["accessToken"],
        "has_access_token": True,
        "token_length": len(FAKE_TOKEN),
        "starts_with_org_id": True,
        "warnings": ["sensitive"],
    }
    assert FAKE_TOKEN not in json.dumps(summary)


def test_cli_error_is_reported_by_name_and_message() -> None:
    assert _probe().summarize_error(ERROR) == {
        "name": "NoAuthInfoFound",
        "message": "No authorization information found for dlpp-dev.",
        "exit_code": 1,
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("@salesforce/cli/2.136.8 darwin-arm64 node-v22.11.0", (2, 136, 8)),
        ("@salesforce/cli/2.140.1 win32-x64 node-v24.1.0\n", (2, 140, 1)),
        ("something else", None),
    ],
)
def test_version_parser(text: str, expected: tuple[int, int, int] | None) -> None:
    assert _probe().parse_version(text) == expected


def test_version_floor() -> None:
    probe = _probe()
    assert probe.meets_floor((2, 136, 8)) is True
    assert probe.meets_floor((2, 136, 7)) is False


def test_environment_drops_the_show_secrets_override() -> None:
    env = _probe().sf_environment({"PATH": "/bin", "SF_TEMP_SHOW_SECRETS": "true"})
    assert env == {"PATH": "/bin", "SF_DISABLE_TELEMETRY": "true"}


def test_full_probe_with_fake_runner_never_holds_the_token() -> None:
    probe = _probe()
    calls: list[list[str]] = []

    def runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        env = kwargs["env"]
        assert isinstance(env, dict)
        assert "SF_TEMP_SHOW_SECRETS" not in env
        if cmd[1:] == ["--version"]:
            out = "@salesforce/cli/2.140.1 linux-x64 node-v22.0.0"
        elif cmd[1:3] == ["org", "display"]:
            out = json.dumps(DISPLAY)
        else:
            out = json.dumps(TOKEN)
        return subprocess.CompletedProcess(cmd, 0, out, "")

    report = probe.run_probe("dlpp-dev", sf="sf", runner=runner, env={"PATH": "/bin"})
    assert report["ok"] is True
    assert report["version"] == [2, 140, 1]
    assert report["token"]["starts_with_org_id"] is True
    assert FAKE_TOKEN not in json.dumps(report)
    assert ["sf", "org", "auth", "show-access-token", "--target-org", "dlpp-dev", "--json"] in calls


def test_probe_reports_error_when_alias_unknown() -> None:
    probe = _probe()

    def runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[1:] == ["--version"]:
            return subprocess.CompletedProcess(cmd, 0, "@salesforce/cli/2.140.1 x", "")
        return subprocess.CompletedProcess(cmd, 1, json.dumps(ERROR), "")

    report = probe.run_probe("dlpp-dev", sf="sf", runner=runner, env={})
    assert report["ok"] is False
    assert report["display"]["error"]["name"] == "NoAuthInfoFound"
