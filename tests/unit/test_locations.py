"""INT-006: the app's data and config folders (SPEC §5.4, ADR-0017)."""

from pathlib import Path

import platformdirs

from dataloaderpp.infrastructure.locations import APP_FOLDER, config_dir, data_dir
from dataloaderpp.infrastructure.preferences import preferences_path


def test_dlpp_data_dir_wins(tmp_path: Path) -> None:
    env = {"DLPP_DATA_DIR": str(tmp_path)}
    assert data_dir(env) == tmp_path
    assert config_dir(env) == tmp_path


def test_platform_folders_otherwise(tmp_path: Path) -> None:
    assert APP_FOLDER == "DataLoaderPP"
    assert data_dir({}) == platformdirs.user_data_path(APP_FOLDER, appauthor=False, roaming=False)
    assert config_dir({}) == platformdirs.user_config_path(
        APP_FOLDER, appauthor=False, roaming=False
    )


def test_empty_override_counts_as_unset() -> None:
    assert data_dir({"DLPP_DATA_DIR": ""}) == data_dir({})


def test_nothing_is_created(tmp_path: Path) -> None:
    target = tmp_path / "not-yet"
    data_dir({"DLPP_DATA_DIR": str(target)})
    config_dir({"DLPP_DATA_DIR": str(target)})
    assert not target.exists()


def test_preferences_follow_the_config_folder(tmp_path: Path) -> None:
    env = {"DLPP_DATA_DIR": str(tmp_path)}
    assert preferences_path(env) == config_dir(env) / "preferences.toml"
