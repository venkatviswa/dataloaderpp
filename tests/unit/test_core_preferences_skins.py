"""INT-012: the four skins are valid `appearance.theme` values, and older files with
`system` or `light` still load (STO-02)."""

import pytest

from dataloaderpp.core.errors import parse_contract
from dataloaderpp.core.preferences import Preferences, Theme, resolve_setting


@pytest.mark.parametrize("value", ["standard", "dark", "high_contrast", "glass"])
def test_each_skin_is_a_theme(value: str) -> None:
    prefs = parse_contract(Preferences, {"appearance": {"theme": value}})
    assert prefs.appearance.theme.value == value


@pytest.mark.parametrize("value", ["system", "light"])
def test_older_values_still_load(value: str) -> None:
    prefs = parse_contract(Preferences, {"appearance": {"theme": value}})
    assert prefs.appearance.theme.value == value


def test_default_stays_system() -> None:
    assert Preferences().appearance.theme is Theme.SYSTEM


def test_skin_round_trips_through_with_setting() -> None:
    prefs = Preferences().with_setting("appearance.theme", "glass")
    assert prefs.appearance.theme is Theme.GLASS
    dumped = prefs.model_dump(mode="json")
    assert parse_contract(Preferences, dumped).appearance.theme is Theme.GLASS


def test_environment_variable_can_pick_a_skin() -> None:
    got = resolve_setting(
        "appearance.theme",
        option=None,
        environ={"DLPP_APPEARANCE_THEME": "high_contrast"},
        preferences=Preferences(),
    )
    assert got.value is Theme.HIGH_CONTRAST
