"""Global UI preferences and setting precedence (INT-008, STO-02, STO-03, STO-04, ADR-0017).

``Preferences`` is the schema of ``preferences.toml``. Every key is on an allowlist and no
key can carry a path, a name, an ID, a URL or free text from data (STO-03): each value is
an enum, a bounded number, a flag, or a base64 blob of Qt window state. No safety setting
lives here, so a preference cannot loosen a client policy (STO-04); policies arrive with
the registry in INT-006.

``resolve_setting`` applies the STO-04 order: command-line option, then the ``DLPP_*``
environment variable, then the file, then the built-in default.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Final, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)

from dataloaderpp.core.errors import DataLoaderError

SCHEMA_VERSION: Final = 1
ENV_PREFIX: Final = "DLPP_"

# Qt's saveGeometry()/saveState() bytes, base64-encoded (ADR-0017). The alphabet and the
# length cap keep paths, names and prose out.
Base64Blob = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9+/]*={0,2}$", max_length=16_384)]


class InvalidSettingError(DataLoaderError):
    """A setting's value is not accepted. The message names the setting, never the value."""

    code = "setting_invalid"

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"The value of {name} is not accepted (the value is not shown).")


class Theme(StrEnum):
    """The desktop skin (INT-012). ``system`` follows the desktop; ``light`` is kept so older
    files still load and shows the Standard skin."""

    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"
    STANDARD = "standard"
    HIGH_CONTRAST = "high_contrast"
    GLASS = "glass"


class Delimiter(StrEnum):
    COMMA = "comma"
    SEMICOLON = "semicolon"
    TAB = "tab"
    PIPE = "pipe"


class Encoding(StrEnum):
    """The encodings the CSV importer reads, in the same order as ``core.imports.Encoding``."""

    UTF8 = "utf-8"
    UTF16 = "utf-16"
    CP1252 = "cp1252"
    LATIN1 = "latin-1"


_OLD_ENCODINGS: Final = {"utf-8-sig": "utf-8"}


def _old_encoding(value: object) -> object:
    """utf-8-sig was offered before the list matched the importer; the importer reads a
    UTF-8 byte order mark either way, so a stored utf-8-sig means utf-8."""
    return _OLD_ENCODINGS.get(value, value) if isinstance(value, str) else value


ImportEncoding = Annotated[Encoding, BeforeValidator(_old_encoding)]


class GridDensity(StrEnum):
    """How tall a grid's rows are (INT-075): comfortable, or compact, 8 px tighter."""

    COMFORTABLE = "comfortable"
    COMPACT = "compact"


class OutputFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


class SettingSource(StrEnum):
    OPTION = "option"
    ENVIRONMENT = "environment"
    FILE = "file"
    DEFAULT = "default"


class _Table(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Appearance(_Table):
    theme: Theme = Theme.SYSTEM
    font_scale: Annotated[StrictFloat, Field(ge=0.75, le=2.0)] = 1.0


class Grid(_Table):
    page_size: Annotated[StrictInt, Field(ge=50, le=10_000)] = 500
    density: GridDensity = GridDensity.COMFORTABLE


class ImportDefaults(_Table):
    delimiter: Delimiter = Delimiter.COMMA
    encoding: ImportEncoding = Encoding.UTF8
    header_row: StrictBool = True


class Window(_Table):
    geometry: Base64Blob | None = None
    state: Base64Blob | None = None


class CliDefaults(_Table):
    output: OutputFormat = OutputFormat.TEXT


class AdvisorPreferences(_Table):
    # INT-131: off by default; when on, finished jobs keep failure summaries and the
    # Advisor warns about past failures for the same object and operation.
    past_failures: StrictBool = False


class JobPreferences(_Table):
    # INT-128: off by default; when on, an ended Bulk ingest job is deleted at Salesforce
    # once its result files are kept. A strict privacy workspace deletes whatever this says.
    delete_job_data: StrictBool = False


class LoadingPreferences(_Table):
    # INT-132: off by default; when on, the Load page starts watching each Bulk job left
    # running at Salesforce when the app closed, if its sign-in still works without a
    # browser.
    keep_watching: StrictBool = False


class Preferences(_Table):
    """The whole of ``preferences.toml``; unknown keys are refused (STO-02)."""

    schema_version: Literal[1] = SCHEMA_VERSION
    appearance: Appearance = Appearance()
    grid: Grid = Grid()
    import_defaults: ImportDefaults = ImportDefaults()
    window: Window = Window()
    cli: CliDefaults = CliDefaults()
    advisor: AdvisorPreferences = AdvisorPreferences()
    jobs: JobPreferences = JobPreferences()
    loading: LoadingPreferences = LoadingPreferences()

    def with_setting(self, key: str, value: object) -> Preferences:
        """Return a validated copy with one setting changed."""
        table_name, field_name = _split(key)
        table = getattr(self, table_name)
        data = table.model_dump(exclude_unset=True)
        data[field_name] = value
        try:
            new_table = type(table).model_validate(data)
        except ValidationError:
            raise InvalidSettingError(key) from None
        return self.model_copy(update={table_name: new_table})


def _keys() -> tuple[str, ...]:
    keys: list[str] = []
    for table_name, info in Preferences.model_fields.items():
        table = info.annotation
        if isinstance(table, type) and issubclass(table, _Table):
            keys.extend(f"{table_name}.{name}" for name in table.model_fields)
    return tuple(keys)


#: Every setting, as ``table.field``.
SETTING_KEYS: Final[tuple[str, ...]] = _keys()


def _split(key: str) -> tuple[str, str]:
    if key not in SETTING_KEYS:
        raise KeyError(key)
    table_name, field_name = key.split(".", 1)
    return table_name, field_name


def environment_variable(key: str) -> str:
    """The ``DLPP_*`` variable for a setting: ``grid.page_size`` is ``DLPP_GRID_PAGE_SIZE``."""
    _split(key)
    return ENV_PREFIX + key.replace(".", "_").upper()


def _adapter(key: str) -> TypeAdapter[Any]:
    table_name, field_name = _split(key)
    table = Preferences.model_fields[table_name].annotation
    assert isinstance(table, type)  # noqa: S101 - _keys only lists model tables
    info = table.model_fields[field_name]
    return TypeAdapter(info.rebuild_annotation())


@dataclass(frozen=True, slots=True)
class ResolvedSetting:
    """A setting's value and where it came from."""

    value: Any
    source: SettingSource


def resolve_setting(
    key: str,
    *,
    option: object | None,
    environ: Mapping[str, str],
    preferences: Preferences,
) -> ResolvedSetting:
    """Apply STO-04: option, then ``DLPP_*`` variable, then the file, then the default.

    ``option`` is ``None`` when the command line did not set it. An empty variable counts
    as unset. A value that does not validate raises ``InvalidSettingError``, which names
    the option or variable but never quotes the value.
    """
    adapter = _adapter(key)
    if option is not None:
        try:
            return ResolvedSetting(adapter.validate_python(option), SettingSource.OPTION)
        except ValidationError:
            raise InvalidSettingError(key) from None
    variable = environment_variable(key)
    raw = environ.get(variable)
    if raw:
        try:
            return ResolvedSetting(adapter.validate_strings(raw), SettingSource.ENVIRONMENT)
        except ValidationError:
            raise InvalidSettingError(variable) from None
    table_name, field_name = _split(key)
    table = getattr(preferences, table_name)
    from_file = table_name in preferences.model_fields_set and field_name in table.model_fields_set
    source = SettingSource.FILE if from_file else SettingSource.DEFAULT
    return ResolvedSetting(getattr(table, field_name), source)
