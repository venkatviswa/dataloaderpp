"""Safety test: no password or security token is accepted anywhere (CON-13, AC-36).

Never weakened. DataLoader++ has no username-password sign-in, so nothing it reads may
have a place for a password or security token: no contract field, no published JSON
Schema property, no preferences or settings key, no CLI option. A connection profile
handed a password is refused without quoting it.
"""

import importlib
import json
import pkgutil
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import typer
from pydantic import BaseModel

import dataloaderpp
from dataloaderpp.cli.main import build_app
from dataloaderpp.core.connections import ConnectionProfile
from dataloaderpp.core.errors import ContractError, parse_contract
from dataloaderpp.core.preferences import SETTING_KEYS

PASSWORD_NAME = re.compile(
    r"(^|[^a-z])(password|passwd|passphrase|pwd)([^a-z]|$)|security[-_ ]?token|sectoken",
    re.IGNORECASE,
)
SCHEMAS = Path(dataloaderpp.__file__).parent / "schemas"
#: Packages whose models are contracts: everything but the GUI, which needs PySide6.
SKIPPED = ("dataloaderpp.ui",)


def _modules() -> Iterator[str]:
    for info in pkgutil.walk_packages(dataloaderpp.__path__, "dataloaderpp."):
        if not info.name.startswith(SKIPPED) and not info.name.endswith("__main__"):
            yield info.name


def _models() -> list[type[BaseModel]]:
    found: dict[str, type[BaseModel]] = {}
    for name in _modules():
        module = importlib.import_module(name)
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, BaseModel)
                and value.__module__.startswith("dataloaderpp.")
            ):
                found[f"{value.__module__}.{value.__qualname__}"] = value
    return list(found.values())


def _field_names(model: type[BaseModel]) -> list[str]:
    names: list[str] = []
    for name, field in model.model_fields.items():
        names.extend(n for n in (name, field.alias, field.validation_alias) if isinstance(n, str))
    return names


def _schema_keys(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        yield from node.get("properties", {})
        for value in node.values():
            yield from _schema_keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from _schema_keys(value)


def _cli_names(command: Any) -> Iterator[str]:
    for param in command.params:
        yield param.name or ""
        yield from getattr(param, "opts", [])
        yield from getattr(param, "secondary_opts", [])
    for sub in getattr(command, "commands", {}).values():
        yield from _cli_names(sub)


def test_no_contract_field_holds_a_password() -> None:
    models = _models()
    assert ConnectionProfile in models
    assert len(models) > 50, "the scan found too few models to prove anything"
    bad = [
        f"{model.__qualname__}.{name}"
        for model in models
        for name in _field_names(model)
        if PASSWORD_NAME.search(name)
    ]
    assert bad == []


def test_scan_finds_a_planted_password_field() -> None:
    class Planted(BaseModel):
        user_password: str = ""

    assert any(PASSWORD_NAME.search(n) for n in _field_names(Planted))
    assert PASSWORD_NAME.search("securityToken")
    assert not PASSWORD_NAME.search("passes")
    assert not PASSWORD_NAME.search("bypass_rules")


def test_no_published_schema_property_holds_a_password() -> None:
    files = sorted(SCHEMAS.glob("*.schema.json"))
    assert files
    keys = [k for path in files for k in _schema_keys(json.loads(path.read_text("utf-8")))]
    assert keys
    assert [k for k in keys if PASSWORD_NAME.search(k)] == []


def test_profile_schema_has_no_place_for_a_secret() -> None:
    schema = ConnectionProfile.model_json_schema()
    keys = set(_schema_keys(schema))
    assert "secret_ref" in keys
    assert not [k for k in keys if PASSWORD_NAME.search(k) or k in {"access_token", "session_id"}]
    assert schema.get("additionalProperties") is False


def test_no_settings_key_holds_a_password() -> None:
    assert SETTING_KEYS
    assert [k for k in SETTING_KEYS if PASSWORD_NAME.search(k)] == []


def test_no_cli_option_takes_a_password() -> None:
    names = list(_cli_names(typer.main.get_command(build_app())))
    assert names
    assert [n for n in names if PASSWORD_NAME.search(n)] == []


@pytest.mark.parametrize("key", ["password", "security_token", "securityToken", "pwd"])
def test_a_profile_handed_a_password_is_refused(key: str) -> None:
    secret = "Synthetic-Pa55word-0123456789"  # nosecret: synthetic
    data = {
        "id": f"profile_{1:032x}",
        "environment_id": f"env_{2:032x}",
        "display_name": "Main",
        "method": "pkce",
        "login_host": "production",
        "created_at": "2026-12-14T18:00:00+00:00",
        key: secret,
    }
    with pytest.raises(ContractError) as caught:
        parse_contract(ConnectionProfile, data)
    assert secret not in str(caught.value)
