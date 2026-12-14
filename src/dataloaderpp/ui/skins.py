"""The desktop skins (INT-012): named color tokens, how the theme setting picks a skin, the
contrast checks and the stylesheet. No Qt here; `ui.theme` applies a skin to widgets.

Four skins: Standard (blue on white), Dark, High contrast and Glass. Glass approximates
Apple's Liquid Glass with what Qt paints reliably on Windows, macOS and Linux: translucent
panels over a soft gradient inside the window, and no backdrop blur. It has a solid version
of the same colors, used when the desktop asks for more contrast.

Contrast uses the WCAG 2.2 relative-luminance formula. Text needs 4.5:1 (7:1 in High
contrast) on every background it can sit on; Glass text is checked over the panels laid
on both ends of its gradient, so the worst point counts.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

from dataloaderpp.core.preferences import Theme


class SkinId(StrEnum):
    STANDARD = "standard"
    DARK = "dark"
    HIGH_CONTRAST = "high_contrast"
    GLASS = "glass"


@dataclass(frozen=True, slots=True)
class Tokens:
    """Every color a skin sets, as ``#rrggbb``; ``panel_alpha`` is 0 to 255."""

    window: str
    window_end: str
    panel: str
    panel_alpha: int
    text: str
    muted: str
    accent: str
    accent_text: str
    border: str
    focus: str
    warning: str
    warning_bg: str
    disabled: str


@dataclass(frozen=True, slots=True)
class Skin:
    id: SkinId
    label: str
    tokens: Tokens

    @property
    def solid(self) -> bool:
        return self.tokens.panel_alpha == 255


SKINS: Final[dict[SkinId, Skin]] = {
    SkinId.STANDARD: Skin(
        SkinId.STANDARD,
        "Standard",
        Tokens(
            window="#f4f5f7",
            window_end="#f4f5f7",
            panel="#ffffff",
            panel_alpha=255,
            text="#1b1f24",
            muted="#555d6b",
            accent="#2457d6",
            accent_text="#ffffff",
            border="#d5d8de",
            focus="#2457d6",
            warning="#7a4a00",
            warning_bg="#fff4dc",
            disabled="#8a919c",
        ),
    ),
    SkinId.DARK: Skin(
        SkinId.DARK,
        "Dark",
        Tokens(
            window="#16191e",
            window_end="#16191e",
            panel="#1f242b",
            panel_alpha=255,
            text="#e6e9ee",
            muted="#a3acb9",
            accent="#7aa5ff",
            accent_text="#0b1220",
            border="#39414c",
            focus="#9bbcff",
            warning="#ffd28a",
            warning_bg="#3a2c12",
            disabled="#6c7480",
        ),
    ),
    SkinId.HIGH_CONTRAST: Skin(
        SkinId.HIGH_CONTRAST,
        "High contrast",
        Tokens(
            window="#000000",
            window_end="#000000",
            panel="#000000",
            panel_alpha=255,
            text="#ffffff",
            muted="#d6d6d6",
            accent="#ffff00",
            accent_text="#000000",
            border="#ffffff",
            focus="#ffff00",
            warning="#000000",
            warning_bg="#ffff00",
            disabled="#a0a0a0",
        ),
    ),
    SkinId.GLASS: Skin(
        SkinId.GLASS,
        "Glass",
        Tokens(
            window="#e3ecf9",
            window_end="#c3d3ec",
            panel="#ffffff",
            panel_alpha=166,
            text="#10213a",
            muted="#3a4961",
            accent="#1a46b0",
            accent_text="#ffffff",
            border="#ffffff",
            focus="#1a46b0",
            warning="#6b3d00",
            warning_bg="#fff1d6",
            disabled="#6f7c90",
        ),
    ),
}

#: Glass with opaque panels and no gradient: the fallback when the desktop asks for more
#: contrast, or wherever translucency should not be relied on.
GLASS_SOLID: Final = Skin(
    SkinId.GLASS,
    "Glass",
    replace(
        SKINS[SkinId.GLASS].tokens,
        window="#dfe8f6",
        window_end="#dfe8f6",
        panel="#f7f9fd",
        panel_alpha=255,
        border="#b9c7de",
    ),
)

#: What the skin picker in Settings and the status bar offer, in order.
PICKER: Final[tuple[tuple[Theme, str], ...]] = (
    (Theme.SYSTEM, "System"),
    (Theme.STANDARD, "Standard"),
    (Theme.DARK, "Dark"),
    (Theme.HIGH_CONTRAST, "High contrast"),
    (Theme.GLASS, "Glass"),
)

_FIXED: Final = {
    Theme.LIGHT: SkinId.STANDARD,
    Theme.STANDARD: SkinId.STANDARD,
    Theme.DARK: SkinId.DARK,
    Theme.HIGH_CONTRAST: SkinId.HIGH_CONTRAST,
    Theme.GLASS: SkinId.GLASS,
}


def picker_theme(theme: Theme) -> Theme:
    """The picker entry for a stored theme: ``light`` (older files) shows as Standard."""
    return Theme.STANDARD if theme is Theme.LIGHT else theme


def resolve_skin(theme: Theme, *, dark: bool, high_contrast: bool) -> Skin:
    """The skin to show. System follows the desktop: high contrast first, then dark, else
    Standard. Glass turns solid when the desktop asks for more contrast."""
    if theme is Theme.SYSTEM:
        if high_contrast:
            return SKINS[SkinId.HIGH_CONTRAST]
        return SKINS[SkinId.DARK if dark else SkinId.STANDARD]
    skin_id = _FIXED[theme]
    if skin_id is SkinId.GLASS and high_contrast:
        return GLASS_SOLID
    return SKINS[skin_id]


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _luminance(color: str) -> float:
    r, g, b = (_channel(v) for v in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(first: str, second: str) -> float:
    """WCAG contrast ratio between two ``#rrggbb`` colors, 1 to 21."""
    a, b = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def blend(color: str, alpha: int, over: str) -> str:
    """``color`` at ``alpha`` (0 to 255) painted over ``over``."""
    top, bottom = _rgb(color), _rgb(over)
    mixed = (round((t * alpha + b * (255 - alpha)) / 255) for t, b in zip(top, bottom, strict=True))
    return "#" + "".join(f"{v:02x}" for v in mixed)


def backgrounds(skin: Skin) -> tuple[str, ...]:
    """Every background text can sit on: both ends of the window, and the panel over each."""
    t = skin.tokens
    found = [
        t.window,
        t.window_end,
        blend(t.panel, t.panel_alpha, t.window),
        blend(t.panel, t.panel_alpha, t.window_end),
    ]
    return tuple(dict.fromkeys(found))


def text_pairs(skin: Skin) -> list[tuple[str, str, str]]:
    """``(name, foreground, background)`` for every text color the skin uses."""
    t = skin.tokens
    pairs: list[tuple[str, str, str]] = []
    for background in backgrounds(skin):
        pairs.append(("text", t.text, background))
        pairs.append(("muted", t.muted, background))
        pairs.append(("link", t.accent, background))
    pairs.append(("accent text on accent", t.accent_text, t.accent))
    pairs.append(("warning", t.warning, t.warning_bg))
    return pairs


def minimum_ratio(skin: Skin) -> float:
    return 7.0 if skin.id is SkinId.HIGH_CONTRAST else 4.5


def _paint(color: str, alpha: int) -> str:
    if alpha == 255:
        return color
    r, g, b = _rgb(color)
    return f"rgba({r}, {g}, {b}, {alpha})"


def stylesheet(skin: Skin) -> str:
    """One Qt stylesheet for the whole window, built from the skin's tokens."""
    t = skin.tokens
    panel = _paint(t.panel, t.panel_alpha)
    window = (
        t.window
        if t.window == t.window_end
        else (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t.window}, stop:1 {t.window_end})")
    )
    radius = "10px" if skin.id is SkinId.GLASS else "6px"
    width = "2px" if skin.id is SkinId.HIGH_CONTRAST else "1px"
    return f"""
QMainWindow, QDialog {{ background: {window}; }}
QWidget {{ color: {t.text}; }}
QWidget#header, QWidget#rail, QDockWidget > QWidget, QStatusBar, QFrame[panel="true"] {{
    background: {panel};
}}
QFrame[panel="true"] {{ border: {width} solid {t.border}; border-radius: {radius}; }}
QDockWidget::title {{ background: {panel}; padding: 4px 8px; }}
QLabel[role="muted"] {{ color: {t.muted}; }}
QLabel[role="heading"] {{ font-weight: 600; }}
QLabel[role="warning"] {{
    color: {t.warning}; background: {t.warning_bg}; border-radius: 4px; padding: 1px 6px;
}}
QPushButton, QToolButton, QComboBox {{
    color: {t.text}; background: {panel}; border: {width} solid {t.border};
    border-radius: {radius}; padding: 4px 10px;
}}
QPushButton[primary="true"], QToolButton:checked {{
    color: {t.accent_text}; background: {t.accent}; border-color: {t.accent};
}}
QToolButton[rail="true"] {{ border: none; text-align: left; padding: 6px 8px; }}
QToolButton[rail="true"]:checked {{ color: {t.accent_text}; background: {t.accent}; }}
QAbstractItemView, QLineEdit {{
    color: {t.text}; background: {panel}; border: {width} solid {t.border};
    border-radius: {radius};
    selection-background-color: {t.accent}; selection-color: {t.accent_text};
}}
QHeaderView::section {{
    color: {t.muted}; background: {panel}; border: none;
    border-bottom: {width} solid {t.border}; padding: 4px;
}}
QTableCornerButton::section {{ background: {panel}; border: none; }}
QScrollBar:vertical {{ background: {panel}; width: 12px; margin: 0; border: none; }}
QScrollBar:horizontal {{ background: {panel}; height: 12px; margin: 0; border: none; }}
QScrollBar::handle {{ background: {t.border}; border-radius: 5px; min-height: 24px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QCheckBox {{ color: {t.text}; }}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QAbstractItemView:focus,
QLineEdit:focus, QCheckBox:focus {{
    border: 2px solid {t.focus};
}}
QToolButton[rail="true"]:focus {{ border: 2px solid {t.focus}; }}
QPushButton[primary="true"]:disabled {{
    color: {t.disabled}; background: {panel}; border-color: {t.border};
}}
QPushButton:disabled, QToolButton:disabled, QComboBox:disabled, QCheckBox:disabled,
QLabel:disabled {{
    color: {t.disabled};
}}
"""
