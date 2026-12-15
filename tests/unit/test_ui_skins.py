"""INT-012: the skin tokens, how a theme setting picks a skin, and the contrast checks.

`dataloaderpp.ui.skins` has no Qt in it, so these run without PySide6.
"""

from dataclasses import fields

import pytest

from dataloaderpp.core.preferences import Theme
from dataloaderpp.ui.design.tokens import SIZE
from dataloaderpp.ui.skins import (
    GLASS_SOLID,
    PICKER,
    SKINS,
    SPACING,
    TYPE_SCALE,
    Skin,
    SkinId,
    Tokens,
    backgrounds,
    blend,
    contrast_ratio,
    font_sizes,
    minimum_ratio,
    picker_theme,
    resolve_skin,
    stylesheet,
    text_pairs,
)

HEX = r"^#[0-9a-f]{6}$"


def test_four_skins_in_order() -> None:
    assert list(SKINS) == [SkinId.STANDARD, SkinId.DARK, SkinId.HIGH_CONTRAST, SkinId.GLASS]
    assert [s.label for s in SKINS.values()] == ["Standard", "Dark", "High contrast", "Glass"]


@pytest.mark.parametrize("skin", [*SKINS.values(), GLASS_SOLID], ids=lambda s: s.label)
def test_every_token_is_a_lowercase_hex_color(skin: Skin) -> None:
    tokens = skin.tokens
    for field in fields(Tokens):
        value = getattr(tokens, field.name)
        if field.name == "panel_alpha":
            assert 0 <= value <= 255
        else:
            assert isinstance(value, str)
            assert len(value) == 7
            assert value.startswith("#")
            assert value == value.lower()


def test_standard_is_blue_on_white() -> None:
    tokens = SKINS[SkinId.STANDARD].tokens
    # INT-056: the approved visual standard's light palette (Dec 15, 2026).
    assert tokens.accent == "#2563eb"
    assert tokens.panel == "#ffffff"
    assert tokens.text == "#0f172a"
    assert tokens.window == "#f8fafc"


def test_only_glass_is_translucent() -> None:
    solid = [skin.label for skin in SKINS.values() if skin.solid]
    assert solid == ["Standard", "Dark", "High contrast"]
    glass = SKINS[SkinId.GLASS]
    assert glass.tokens.panel_alpha < 255
    assert glass.tokens.window != glass.tokens.window_end
    assert GLASS_SOLID.solid
    assert GLASS_SOLID.id is SkinId.GLASS
    assert GLASS_SOLID.tokens.panel_alpha == 255


@pytest.mark.parametrize(
    ("theme", "dark", "high_contrast", "expected"),
    [
        (Theme.SYSTEM, False, False, "Standard"),
        (Theme.SYSTEM, True, False, "Dark"),
        (Theme.SYSTEM, False, True, "High contrast"),
        (Theme.SYSTEM, True, True, "High contrast"),
        (Theme.LIGHT, True, False, "Standard"),
        (Theme.STANDARD, True, True, "Standard"),
        (Theme.DARK, False, False, "Dark"),
        (Theme.HIGH_CONTRAST, False, False, "High contrast"),
        (Theme.GLASS, True, False, "Glass"),
    ],
)
def test_resolve_skin(theme: Theme, dark: bool, high_contrast: bool, expected: str) -> None:
    assert resolve_skin(theme, dark=dark, high_contrast=high_contrast).label == expected


def test_glass_goes_solid_when_the_desktop_asks_for_more_contrast() -> None:
    assert resolve_skin(Theme.GLASS, dark=False, high_contrast=False).solid is False
    assert resolve_skin(Theme.GLASS, dark=False, high_contrast=True) is GLASS_SOLID


def test_picker_lists_system_and_the_four_skins() -> None:
    assert [label for _, label in PICKER] == [
        "System",
        "Standard",
        "Dark",
        "High contrast",
        "Glass",
    ]
    assert picker_theme(Theme.LIGHT) is Theme.STANDARD
    assert picker_theme(Theme.GLASS) is Theme.GLASS


def test_contrast_ratio_formula() -> None:
    assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast_ratio("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert contrast_ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert contrast_ratio("#ffffff", "#777777") == contrast_ratio("#777777", "#ffffff")


def test_blend() -> None:
    assert blend("#ffffff", 255, "#000000") == "#ffffff"
    assert blend("#ffffff", 0, "#000000") == "#000000"
    assert blend("#ffffff", 128, "#000000") == "#808080"


def test_glass_text_is_checked_over_both_ends_of_its_gradient() -> None:
    glass = SKINS[SkinId.GLASS]
    found = set(backgrounds(glass))
    tokens = glass.tokens
    assert blend(tokens.panel, tokens.panel_alpha, tokens.window) in found
    assert blend(tokens.panel, tokens.panel_alpha, tokens.window_end) in found
    assert tokens.window in found
    assert tokens.window_end in found


def test_minimum_ratio() -> None:
    assert minimum_ratio(SKINS[SkinId.HIGH_CONTRAST]) == 7.0
    assert minimum_ratio(SKINS[SkinId.STANDARD]) == 4.5


@pytest.mark.parametrize("skin", [*SKINS.values(), GLASS_SOLID], ids=lambda s: s.label)
def test_text_meets_the_contrast_minimum(skin: Skin) -> None:
    pairs = text_pairs(skin)
    names = {name for name, _, _ in pairs}
    assert {"text", "muted", "accent text on accent", "warning", "link"} <= names
    low = [
        f"{name}: {fg} on {bg} is {contrast_ratio(fg, bg):.2f}"
        for name, fg, bg in pairs
        if contrast_ratio(fg, bg) < minimum_ratio(skin)
    ]
    assert low == []


@pytest.mark.parametrize("skin", [*SKINS.values(), GLASS_SOLID], ids=lambda s: s.label)
def test_focus_ring_stands_out_from_every_background(skin: Skin) -> None:
    tokens = skin.tokens
    for background in backgrounds(skin):
        assert contrast_ratio(tokens.focus, background) >= 3.0


@pytest.mark.parametrize("skin", [*SKINS.values(), GLASS_SOLID], ids=lambda s: s.label)
def test_stylesheet_uses_the_tokens(skin: Skin) -> None:
    sheet = stylesheet(skin)
    tokens = skin.tokens
    assert tokens.text in sheet
    assert tokens.accent in sheet
    assert tokens.focus in sheet
    assert ":focus" in sheet
    assert ":disabled" in sheet


def test_glass_stylesheet_has_a_gradient_and_translucent_panels() -> None:
    sheet = stylesheet(SKINS[SkinId.GLASS])
    assert "qlineargradient" in sheet
    assert "rgba(" in sheet
    solid = stylesheet(GLASS_SOLID)
    assert "rgba(" not in solid


# INT-054: states, scales and the polished stylesheet.

ALL_SKINS = [*SKINS.values(), GLASS_SOLID]


@pytest.mark.parametrize("skin", ALL_SKINS, ids=lambda s: s.label)
def test_state_colors_meet_the_contrast_minimum(skin: Skin) -> None:
    tokens = skin.tokens
    names = {name for name, _, _ in text_pairs(skin)}
    assert {
        "text on hover",
        "text on selected",
        "accent on selected",
        "accent text on accent hover",
    } <= names
    assert tokens.hover not in (tokens.panel, tokens.selected)
    assert tokens.accent_hover != tokens.accent


def test_spacing_scale_grows_in_steps_of_four() -> None:
    values = list(SPACING.values())
    assert values == sorted(values)
    assert all(value % 4 == 0 for value in values)
    assert SPACING["s"] == 8


def test_type_scale_and_font_sizes_follow_the_base_font() -> None:
    assert TYPE_SCALE["body"] == 1.0
    assert TYPE_SCALE["small"] < 1.0 < TYPE_SCALE["heading"] < TYPE_SCALE["title"]
    small = font_sizes(10.0)
    large = font_sizes(15.0)
    assert small["body"] == 10.0
    assert large["heading"] > small["heading"]
    assert large["title"] == pytest.approx(15.0 * TYPE_SCALE["title"], abs=0.5)


@pytest.mark.parametrize("skin", ALL_SKINS, ids=lambda s: s.label)
def test_stylesheet_has_hover_pressed_and_pill_buttons(skin: Skin) -> None:
    sheet = stylesheet(skin)
    tokens = skin.tokens
    assert ":hover" in sheet
    assert ":pressed" in sheet
    assert tokens.hover in sheet
    assert tokens.selected in sheet
    assert tokens.accent_hover in sheet
    # INT-056: one 8 px corner for buttons, fields and panels (was a 16 px pill).
    assert f"border-radius: {SIZE.radius}px" in sheet
    assert 'QPushButton[flat="true"]' in sheet
    assert "QTabBar::tab" in sheet


def test_stylesheet_sizes_headings_from_the_base_font() -> None:
    skin = SKINS[SkinId.STANDARD]
    assert f"font-size: {font_sizes(10.0)['heading']}pt" in stylesheet(skin, base_pt=10.0)
    assert f"font-size: {font_sizes(14.0)['heading']}pt" in stylesheet(skin, base_pt=14.0)


# INT-055: banding, control borders, check boxes and drop-down lists.


@pytest.mark.parametrize("skin", [*SKINS.values(), GLASS_SOLID], ids=lambda s: s.label)
def test_text_on_the_row_band_meets_the_contrast_minimum(skin: Skin) -> None:
    t = skin.tokens
    assert t.band != t.panel
    for name, color in (("text", t.text), ("muted", t.muted)):
        ratio = contrast_ratio(color, t.band)
        assert ratio >= minimum_ratio(skin), (name, ratio)
    assert ("text on band", t.text, t.band) in text_pairs(skin)


@pytest.mark.parametrize("skin", [*SKINS.values(), GLASS_SOLID], ids=lambda s: s.label)
def test_controls_have_a_border_that_shows(skin: Skin) -> None:
    t = skin.tokens
    for background in backgrounds(skin):
        assert contrast_ratio(t.control_border, background) >= 1.9, background


def test_standard_and_glass_panels_stand_apart_from_the_window() -> None:
    standard = SKINS[SkinId.STANDARD].tokens
    # INT-056: flat surfaces (the approved standard) stand apart by their border line.
    assert contrast_ratio(standard.border, standard.panel) >= 1.2
    assert standard.panel != standard.window
    glass = SKINS[SkinId.GLASS].tokens
    assert glass.panel_alpha >= 200
    assert (
        contrast_ratio(blend(glass.panel, glass.panel_alpha, glass.window_end), glass.window_end)
        >= 1.25
    )


@pytest.mark.parametrize("skin", SKINS.values(), ids=lambda s: s.label)
def test_stylesheet_bands_rows_and_draws_boxes_and_lists(skin: Skin) -> None:
    t = skin.tokens
    sheet = stylesheet(skin, check_image="icons/check-x.svg")
    assert f"alternate-background-color: {t.band}" in sheet
    assert "QCheckBox::indicator" in sheet
    assert "QCheckBox::indicator:checked" in sheet
    assert "image: url(icons/check-x.svg)" in sheet
    assert "QComboBox QAbstractItemView::item" in sheet
    assert "QComboBoxPrivateContainer" in sheet
    assert f"border: 1px solid {t.control_border}" in sheet or (
        skin.id is SkinId.HIGH_CONTRAST and f"border: 2px solid {t.control_border}" in sheet
    )


def test_stylesheet_without_a_tick_image_still_draws_the_box() -> None:
    sheet = stylesheet(SKINS[SkinId.STANDARD])
    assert "QCheckBox::indicator" in sheet
    assert "image: url(" not in sheet
