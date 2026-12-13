"""INT-003 spike: report how the Salesforce CLI hands over an org's access token (CON-08).

Run on your own machine against your own Developer Edition org:

    uv run python spikes/int003/probe_sf_cli.py --target-org <alias> --out sf-probe.json

It runs `sf --version`, `sf org display --json` and `sf org auth show-access-token --json`
and prints a report with key names, the CLI version and non-secret identity fields only.
The token never appears: only its length and whether it starts with the org ID. It never
reads the CLI's own credential files, and it removes SF_TEMP_SHOW_SECRETS before calling sf.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

VERSION_FLOOR = (2, 136, 8)
IDENTITY_FIELDS = (
    "id",
    "apiVersion",
    "instanceUrl",
    "username",
    "clientId",
    "connectedStatus",
    "alias",
)
TIMEOUT_SECONDS = 120

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = re.search(r"@salesforce/cli/(\d+)\.(\d+)\.(\d+)", text)
    if match is None:
        return None
    major, minor, patch = (int(g) for g in match.groups())
    return (major, minor, patch)


def meets_floor(version: tuple[int, int, int]) -> bool:
    return version >= VERSION_FLOOR


def sf_environment(base: Mapping[str, str]) -> dict[str, str]:
    env = {k: v for k, v in base.items() if k != "SF_TEMP_SHOW_SECRETS"}
    env["SF_DISABLE_TELEMETRY"] = "true"
    return env


def summarize_display(payload: Mapping[str, Any]) -> dict[str, Any]:
    result = payload.get("result") or {}
    token = str(result.get("accessToken", ""))
    return {
        "keys": sorted(result),
        "fields": {k: result[k] for k in IDENTITY_FIELDS if k in result},
        "access_token_redacted": bool(token) and not token.startswith("00D"),
        "warnings": list(payload.get("warnings") or []),
    }


def summarize_token(payload: Mapping[str, Any], *, org_id: str | None) -> dict[str, Any]:
    result = payload.get("result") or {}
    token = str(result.get("accessToken") or "")
    prefix = token.split("!", 1)[0] if "!" in token else ""
    return {
        "keys": sorted(result),
        "has_access_token": bool(token),
        "token_length": len(token),
        "starts_with_org_id": bool(org_id) and bool(prefix) and org_id[:15] == prefix[:15],
        "warnings": list(payload.get("warnings") or []),
    }


def summarize_error(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": payload.get("name"),
        "message": payload.get("message"),
        "exit_code": payload.get("exitCode"),
    }


def _json(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {"status": 1, "name": "NotJson", "message": "sf printed no JSON"}
    return data if isinstance(data, dict) else {"status": 1, "name": "NotJson"}


def run_probe(
    target_org: str,
    *,
    sf: str,
    runner: Runner = subprocess.run,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    call_env = sf_environment(os.environ if env is None else env)

    def call(*args: str) -> subprocess.CompletedProcess[str]:
        return runner(
            [sf, *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            env=call_env,
            check=False,
        )

    errors: list[str] = []
    version = parse_version(call("--version").stdout or "")
    if version is None:
        errors.append("could not read the sf version")
    elif not meets_floor(version):
        errors.append(f"sf is older than {'.'.join(map(str, VERSION_FLOOR))}")

    display_payload = _json(call("org", "display", "--target-org", target_org, "--json"))
    display: dict[str, Any]
    org_id: str | None = None
    if display_payload.get("status") == 0:
        display = summarize_display(display_payload)
        org_id = display["fields"].get("id")
    else:
        display = {"error": summarize_error(display_payload)}
        errors.append("sf org display failed")

    token_payload = _json(
        call("org", "auth", "show-access-token", "--target-org", target_org, "--json")
    )
    token_payload_ok = token_payload.get("status") == 0
    token = (
        summarize_token(token_payload, org_id=org_id)
        if token_payload_ok
        else {"error": summarize_error(token_payload)}
    )
    del token_payload  # the token is not kept past this point
    if not token_payload_ok:
        errors.append("sf org auth show-access-token failed")

    return {
        "ok": not errors,
        "errors": errors,
        "version": list(version) if version else None,
        "display": display,
        "token": token,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-org", required=True, help="alias or username in sf")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    sf = shutil.which("sf")
    if sf is None:
        print(json.dumps({"ok": False, "errors": ["sf is not on the PATH"]}))
        return 1
    report = run_probe(args.target_org, sf=sf)
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
