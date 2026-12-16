"""INT-008: the preferences schema (STO-02, STO-03) and setting precedence (STO-04)."""

import re
from typing import Any

import pytest

from dataloaderpp.core.errors import ContractError, DataLoaderError, parse_contract
from dataloaderpp.core.preferences import (
    SCHEMA_VERSION,
    SETTING_KEYS,
    Delimiter,
    Encoding,
    InvalidSettingError,
    OutputFormat,
    Preferences,
    SettingSource,
    Theme,
    environment_variable,
    resolve_setting,
)
from tests.security._planted import PLANTED

SAFETY_WORDS = re.compile(
    r"reveal|strict|production|prod_|retention|policy|approv|unmask|read_?only|secret|token",
    re.IGNORECASE,
)


def test_defaults() -> None:
    prefs = Preferences()
    assert prefs.schema_version == SCHEMA_VERSION == 1
    assert prefs.appearance.theme is Theme.SYSTEM
    assert prefs.appearance.font_scale == 1.0
    assert prefs.grid.page_size == 500
    assert prefs.import_defaults.delimiter is Delimiter.COMMA
    assert prefs.import_defaults.header_row is True
    assert prefs.import_defaults.encoding is Encoding.UTF8
    assert prefs.window.geometry is None
    assert prefs.cli.output is OutputFormat.TEXT


def test_reads_a_toml_shaped_mapping() -> None:
    prefs = parse_contract(
        Preferences,
        {
            "schema_version": 1,
            "appearance": {"theme": "dark", "font_scale": 1},
            "grid": {"page_size": 1000},
            "cli": {"output": "json"},
        },
    )
    assert prefs.appearance.theme is Theme.DARK
    assert prefs.appearance.font_scale == 1.0
    assert prefs.grid.page_size == 1000
    assert prefs.cli.output is OutputFormat.JSON


@pytest.mark.parametrize(
    "data",
    [
        {"recent_files": ["C:/clients/acme.csv"]},
        {"grid": {"page_size": 500, "last_client": "Acme"}},
        {"schema_version": 2},
        {"appearance": {"theme": "neon"}},
        {"appearance": {"font_scale": True}},
        {"appearance": {"font_scale": 9.0}},
        {"grid": {"page_size": 10}},
        {"grid": {"page_size": "500"}},
        {"import_defaults": {"header_row": "yes"}},
        {"window": {"geometry": "not base64! C:\\Users\\canary"}},
        {"window": {"geometry": "A" * 20_000}},
        {"cli": "json"},
    ],
)
def test_unknown_keys_and_bad_values_are_refused(data: dict[str, Any]) -> None:
    with pytest.raises(ContractError):
        parse_contract(Preferences, data)


def test_refusal_never_quotes_the_value() -> None:
    with pytest.raises(ContractError) as caught:
        parse_contract(Preferences, {"window": {"state": PLANTED[3]}, PLANTED[5]: 1})
    for value in PLANTED:
        assert value not in str(caught.value)


def _leaves(schema: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Every leaf property of the JSON schema, with its dotted path."""
    defs = schema.get("$defs", {})

    def resolve(node: dict[str, Any]) -> dict[str, Any]:
        ref = node.get("$ref")
        return defs[ref.rsplit("/", 1)[-1]] if ref else node

    found: list[tuple[str, dict[str, Any]]] = []

    def walk(node: dict[str, Any], path: str) -> None:
        node = resolve(node)
        props = node.get("properties")
        if props:
            for name, child in props.items():
                walk(child, f"{path}.{name}" if path else name)
            return
        options = node.get("anyOf")
        if options:
            for option in options:
                walk(option, path)
            return
        found.append((path, node))

    walk(schema, "")
    return found


def test_schema_holds_no_safety_setting() -> None:
    names = [path for path, _ in _leaves(Preferences.model_json_schema())]
    assert names
    assert [name for name in names if SAFETY_WORDS.search(name)] == []


def test_schema_holds_no_free_text_field() -> None:
    free = [
        path
        for path, leaf in _leaves(Preferences.model_json_schema())
        if leaf.get("type") == "string" and not {"enum", "const", "pattern"} & leaf.keys()
    ]
    assert free == []


def test_setting_keys_cover_every_leaf() -> None:
    leaves = {path for path, _ in _leaves(Preferences.model_json_schema())}
    assert set(SETTING_KEYS) == leaves - {"schema_version"}


def test_environment_variable_names() -> None:
    assert environment_variable("grid.page_size") == "DLPP_GRID_PAGE_SIZE"
    assert environment_variable("cli.output") == "DLPP_CLI_OUTPUT"
    with pytest.raises(KeyError):
        environment_variable("grid.no_such_setting")


def _file_prefs() -> Preferences:
    return parse_contract(Preferences, {"grid": {"page_size": 600}})


def test_option_wins() -> None:
    got = resolve_setting(
        "grid.page_size",
        option=800,
        environ={"DLPP_GRID_PAGE_SIZE": "700"},
        preferences=_file_prefs(),
    )
    assert (got.value, got.source) == (800, SettingSource.OPTION)


def test_environment_beats_file() -> None:
    got = resolve_setting(
        "grid.page_size",
        option=None,
        environ={"DLPP_GRID_PAGE_SIZE": "700"},
        preferences=_file_prefs(),
    )
    assert (got.value, got.source) == (700, SettingSource.ENVIRONMENT)


def test_file_beats_default() -> None:
    got = resolve_setting("grid.page_size", option=None, environ={}, preferences=_file_prefs())
    assert (got.value, got.source) == (600, SettingSource.FILE)


def test_default_when_nothing_is_set() -> None:
    got = resolve_setting("grid.page_size", option=None, environ={}, preferences=Preferences())
    assert (got.value, got.source) == (500, SettingSource.DEFAULT)


def test_a_file_value_equal_to_the_default_still_counts_as_the_file() -> None:
    prefs = parse_contract(Preferences, {"grid": {"page_size": 500}})
    got = resolve_setting("grid.page_size", option=None, environ={}, preferences=prefs)
    assert got.source is SettingSource.FILE


def test_empty_environment_variable_counts_as_unset() -> None:
    got = resolve_setting(
        "cli.output", option=None, environ={"DLPP_CLI_OUTPUT": ""}, preferences=Preferences()
    )
    assert (got.value, got.source) == (OutputFormat.TEXT, SettingSource.DEFAULT)


def test_environment_values_are_parsed() -> None:
    environ = {"DLPP_CLI_OUTPUT": "json", "DLPP_IMPORT_DEFAULTS_HEADER_ROW": "false"}
    output = resolve_setting("cli.output", option=None, environ=environ, preferences=Preferences())
    header = resolve_setting(
        "import_defaults.header_row", option=None, environ=environ, preferences=Preferences()
    )
    assert output.value is OutputFormat.JSON
    assert header.value is False


@pytest.mark.parametrize(
    ("key", "option", "environ"),
    [
        ("grid.page_size", None, {"DLPP_GRID_PAGE_SIZE": PLANTED[0]}),
        ("cli.output", None, {"DLPP_CLI_OUTPUT": PLANTED[5]}),
        ("grid.page_size", 5, {}),
    ],
)
def test_a_bad_value_is_refused_without_quoting_it(
    key: str, option: object, environ: dict[str, str]
) -> None:
    with pytest.raises(InvalidSettingError) as caught:
        resolve_setting(key, option=option, environ=environ, preferences=Preferences())
    error = caught.value
    assert isinstance(error, DataLoaderError)
    assert error.code == "setting_invalid"
    assert key in error.message or environment_variable(key) in error.message
    for value in PLANTED:
        assert value not in error.message


def test_unknown_setting_key() -> None:
    with pytest.raises(KeyError):
        resolve_setting("window.title", option=None, environ={}, preferences=Preferences())


def test_with_setting_returns_a_validated_copy() -> None:
    prefs = Preferences().with_setting("appearance.theme", "light")
    assert prefs.appearance.theme is Theme.LIGHT
    assert Preferences().appearance.theme is Theme.SYSTEM
    got = resolve_setting("appearance.theme", option=None, environ={}, preferences=prefs)
    assert got.source is SettingSource.FILE
    with pytest.raises(InvalidSettingError):
        prefs.with_setting("grid.page_size", 1)


def test_preference_encodings_match_the_importer() -> None:
    from typing import get_args

    from dataloaderpp.core.imports import Encoding as ImportEncoding

    assert [member.value for member in Encoding] == list(get_args(ImportEncoding))


def test_a_stored_utf8_sig_encoding_reads_as_utf8() -> None:
    prefs = parse_contract(Preferences, {"import_defaults": {"encoding": "utf-8-sig"}})
    assert prefs.import_defaults.encoding is Encoding.UTF8


def test_unknown_encoding_refused() -> None:
    with pytest.raises(ContractError):
        parse_contract(Preferences, {"import_defaults": {"encoding": "utf-32"}})


def test_utf8_sig_from_the_environment_reads_as_utf8() -> None:
    resolved = resolve_setting(
        "import_defaults.encoding",
        option=None,
        environ={environment_variable("import_defaults.encoding"): "utf-8-sig"},
        preferences=Preferences(),
    )
    assert resolved.value is Encoding.UTF8


# INT-075: grid density (the Dec 15 outside review, finding 7).


def test_grid_density_is_comfortable_by_default_and_takes_compact() -> None:
    from dataloaderpp.core.preferences import GridDensity

    assert Preferences().grid.density is GridDensity.COMFORTABLE
    compact = Preferences().with_setting("grid.density", "compact")
    assert compact.grid.density is GridDensity.COMPACT
    assert "grid.density" in SETTING_KEYS


@pytest.mark.parametrize("value", ["dense", "", 1, True])
def test_grid_density_refuses_anything_else(value: object) -> None:
    with pytest.raises(InvalidSettingError):
        Preferences().with_setting("grid.density", value)


def test_a_variable_sets_the_grid_density_for_a_session() -> None:
    got = resolve_setting(
        "grid.density",
        option=None,
        environ={"DLPP_GRID_DENSITY": "compact"},
        preferences=Preferences(),
    )
    assert (got.value, got.source) == ("compact", SettingSource.ENVIRONMENT)
