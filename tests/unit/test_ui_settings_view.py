"""INT-077: what the Settings page says, and the shell presenter's settings (STO-04)."""

from __future__ import annotations

from pathlib import Path

from dataloaderpp.core.preferences import (
    OutputFormat,
    Preferences,
    ResolvedSetting,
    SettingSource,
)
from dataloaderpp.ui.presenter import ShellPresenter
from dataloaderpp.ui.settings_view import (
    NOT_KNOWN,
    InstallInfo,
    install_facts,
    loading_facts,
    output_label,
    source_text,
    text_size_choices,
    text_size_label,
    workspace_facts,
)


class Loaded:
    def __init__(self, preferences: Preferences) -> None:
        self.preferences = preferences


class Store:
    def __init__(self) -> None:
        self.saved: list[Preferences] = []

    def load(self) -> Loaded:
        return Loaded(self.saved[-1] if self.saved else Preferences())

    def save(self, preferences: Preferences) -> None:
        self.saved.append(preferences)

    def reset(self) -> bool:
        self.saved.clear()
        return True


class Nothing:
    def __getattr__(self, name: str) -> object:
        raise AssertionError(name)


def _shell(store: Store, environ: dict[str, str] | None = None) -> ShellPresenter:
    return ShellPresenter(
        Nothing(),  # type: ignore[arg-type]
        Nothing(),  # type: ignore[arg-type]
        store,
        loaded=Preferences(),
        environ=environ or {},
    )


def test_where_a_value_came_from_in_words() -> None:
    assert source_text("cli.output", ResolvedSetting("text", SettingSource.DEFAULT)) == "Default"
    assert (
        source_text("cli.output", ResolvedSetting("json", SettingSource.FILE))
        == "Saved on this computer"
    )
    assert (
        source_text("cli.output", ResolvedSetting("json", SettingSource.ENVIRONMENT))
        == "Set by DLPP_CLI_OUTPUT for this session"
    )


def test_text_sizes_are_percentages_and_keep_an_odd_saved_value() -> None:
    assert text_size_label(1.0) == "100%"
    assert text_size_label(1.25) == "125%"
    choices = text_size_choices(1.0)
    assert choices[0] == 0.75
    assert choices[-1] == 2.0
    assert 1.0 in choices
    assert 1.3 in text_size_choices(1.3)
    assert text_size_choices(1.3) == sorted(text_size_choices(1.3))


def test_output_labels() -> None:
    assert output_label(OutputFormat.TEXT) == "Text"
    assert output_label(OutputFormat.JSON) == "JSON"


def test_loading_facts_come_from_the_rules_the_loader_uses() -> None:
    facts = {fact.label: fact for fact in loading_facts()}
    assert facts["Bulk API above"].value == "2,000 records"
    assert facts["Records per Bulk job"].value == "1,000,000"
    assert facts["Salesforce API version"].value == "60.0 or newer"
    assert all(fact.note for fact in facts.values())


def test_workspace_facts() -> None:
    (fact,) = workspace_facts()
    assert fact.label == "New workspaces"
    assert fact.value == "Keep their files"


def test_install_facts_name_the_folders_or_say_not_known() -> None:
    info = InstallInfo(
        version="0.4.0.dev1",
        data_folder=Path("/data/DataLoaderPP"),
        preferences_file=Path("/config/DataLoaderPP/preferences.toml"),
    )
    facts = {fact.label: fact.value for fact in install_facts(info)}
    assert facts == {
        "Version": "0.4.0.dev1",
        "Data folder": str(Path("/data/DataLoaderPP")),
        "Preferences file": str(Path("/config/DataLoaderPP/preferences.toml")),
    }
    unknown = {fact.label: fact.value for fact in install_facts(None)}
    assert set(unknown.values()) == {NOT_KNOWN}


def test_the_presenter_saves_a_setting_and_says_where_it_came_from() -> None:
    store = Store()
    shell = _shell(store)
    assert shell.setting("appearance.font_scale") == ResolvedSetting(1.0, SettingSource.DEFAULT)
    shell.set_setting("appearance.font_scale", 1.25)
    assert shell.setting("appearance.font_scale") == ResolvedSetting(1.25, SettingSource.FILE)
    assert store.saved[-1].appearance.font_scale == 1.25
    shell.set_setting("cli.output", OutputFormat.JSON)
    assert store.saved[-1].cli.output is OutputFormat.JSON


def test_a_variable_wins_over_the_saved_value() -> None:
    shell = _shell(Store(), {"DLPP_CLI_OUTPUT": "json"})
    resolved = shell.setting("cli.output")
    assert resolved.value is OutputFormat.JSON
    assert resolved.source is SettingSource.ENVIRONMENT


def test_grid_rows_offer_comfortable_then_compact() -> None:
    # INT-075: the Grid rows choice on the Appearance card.
    from dataloaderpp.core.preferences import GridDensity
    from dataloaderpp.ui.settings_view import DENSITY_NOTE, density_choices, density_label

    assert density_choices() == (GridDensity.COMFORTABLE, GridDensity.COMPACT)
    assert [density_label(choice) for choice in density_choices()] == ["Comfortable", "Compact"]
    assert DENSITY_NOTE == "Applies to every grid at once"
