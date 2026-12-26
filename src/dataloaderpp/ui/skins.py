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
from dataloaderpp.ui.design.tokens import SIZE, TextRole, point_size
from dataloaderpp.ui.soql_syntax import TokenKind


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
    #: Behind a row or button under the pointer.
    hover: str
    #: Behind a selected row, tree node or the current rail page; text stays ``text``.
    selected: str
    #: A primary button under the pointer; ``accent_text`` sits on it.
    accent_hover: str
    #: Every other row of a table or tree (INT-055); ``text`` and ``muted`` sit on it.
    band: str
    #: The edge of buttons, fields, drop-downs and check boxes, so they read as controls.
    control_border: str
    #: Filled shares and passed states (INT-056); checked as text on the panels.
    success: str
    #: Errors, blocked rows and destructive actions (INT-056); checked as text on the panels.
    danger: str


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
            window="#f8fafc",
            window_end="#f8fafc",
            panel="#ffffff",
            panel_alpha=255,
            text="#0f172a",
            muted="#64748b",
            accent="#2563eb",
            accent_text="#ffffff",
            border="#e2e8f0",
            focus="#2563eb",
            warning="#b45309",
            warning_bg="#fff7ed",
            disabled="#94a3b8",
            hover="#f1f5f9",
            selected="#eaf1ff",
            accent_hover="#1d4ed8",
            band="#f8fafc",
            control_border="#94a3b8",
            success="#15803d",
            danger="#dc2626",
        ),
    ),
    SkinId.DARK: Skin(
        SkinId.DARK,
        "Dark",
        Tokens(
            window="#101318",
            window_end="#101318",
            panel="#181c23",
            panel_alpha=255,
            text="#f1f5f9",
            muted="#94a3b8",
            accent="#60a5fa",
            accent_text="#0b1220",
            border="#303743",
            focus="#93c5fd",
            warning="#fbbf24",
            warning_bg="#3a2c12",
            disabled="#64748b",
            hover="#232a35",
            selected="#1e3a5f",
            accent_hover="#93c5fd",
            band="#1d222a",
            control_border="#475569",
            success="#4ade80",
            danger="#f87171",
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
            hover="#2e2e00",
            selected="#4d4d00",
            accent_hover="#ffffff",
            band="#1a1a1a",
            control_border="#ffffff",
            success="#00ff66",
            danger="#ff8f8f",
        ),
    ),
    SkinId.GLASS: Skin(
        SkinId.GLASS,
        "Glass",
        Tokens(
            window="#d8e4f7",
            window_end="#b3c7e8",
            panel="#ffffff",
            panel_alpha=208,
            text="#10213a",
            muted="#3a4961",
            accent="#1a46b0",
            accent_text="#ffffff",
            border="#ffffff",
            focus="#1a46b0",
            warning="#6b3d00",
            warning_bg="#fff1d6",
            disabled="#6f7c90",
            hover="#e4eaf7",
            selected="#d3dcf1",
            accent_hover="#143a96",
            band="#eef3fb",
            control_border="#6e84ab",
            success="#0f6b32",
            danger="#b42318",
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
        hover="#e6ebf7",
        selected="#d4ddf1",
        band="#edf1f8",
    ),
)

#: The spacing scale in pixels: margins, gaps and padding use these and nothing between.
SPACING: Final[dict[str, int]] = {"xs": 4, "s": 8, "m": 12, "l": 16, "xl": 24}

#: The type scale, as multiples of the window font (which already carries the font scale).
TYPE_SCALE: Final[dict[str, float]] = {"small": 0.92, "body": 1.0, "heading": 1.15, "title": 1.4}

#: Buttons, fields and panels share one corner radius (INT-056; was a 16 px pill).
PILL_RADIUS: Final = SIZE.radius


def font_sizes(base_pt: float) -> dict[str, float]:
    """Point sizes for each step of the type scale, rounded to half a point."""
    return {name: round(base_pt * ratio * 2) / 2 for name, ratio in TYPE_SCALE.items()}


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


#: How strongly the accent tints a highlighted card, such as Home's Continue working (INT-057).
CARD_TINT_ALPHA: Final = 20


def card_tint(skin: Skin) -> str:
    """The background of a highlighted card: a light wash of the accent over the panel."""
    t = skin.tokens
    return blend(t.accent, CARD_TINT_ALPHA, blend(t.panel, t.panel_alpha, t.window))


def card_muted(skin: Skin) -> str:
    """Secondary text on a highlighted card: the skin's muted color, moved toward the
    text color only as far as it takes to keep 4.5:1 on the tint."""
    t = skin.tokens
    tint = card_tint(skin)
    for alpha in range(0, 256, 8):
        color = blend(t.text, alpha, t.muted)
        if contrast_ratio(color, tint) >= 4.5:
            return color
    return t.text


#: The tones a chip can take (INT-058) and how strongly each tints its chip.
CHIP_TONES: Final = ("info", "success", "warning", "danger", "neutral")
CHIP_TINT_ALPHA: Final = 30


def chip_colors(skin: Skin, tone: str) -> tuple[str, str]:
    """A chip's text and background: a wash of the tone's color over the panel, and the
    tone's color moved toward the text color only as far as it takes to keep 4.5:1."""
    t = skin.tokens
    # High contrast keeps its warning token for text on its yellow, so its chip takes the
    # yellow itself (INT-062).
    warning = t.warning_bg if skin.id is SkinId.HIGH_CONTRAST else t.warning
    base = {"info": t.accent, "success": t.success, "warning": warning, "danger": t.danger}.get(
        tone, t.muted
    )
    background = blend(base, CHIP_TINT_ALPHA, blend(t.panel, t.panel_alpha, t.window))
    for alpha in range(0, 256, 8):
        color = blend(t.text, alpha, base)
        if contrast_ratio(color, background) >= 4.5:
            return color, background
    return t.text, background


def _wash(skin: Skin, color: str) -> str:
    """``color`` washed over the panel at the chip strength, darkened or lightened only as
    far as the skin's text keeps its contrast on it."""
    t = skin.tokens
    panel = blend(t.panel, t.panel_alpha, t.window)
    need = minimum_ratio(skin)
    for alpha in range(CHIP_TINT_ALPHA, 0, -4):
        wash = blend(color, alpha, panel)
        if contrast_ratio(t.text, wash) >= need:
            return wash
    return panel


def warning_card_color(skin: Skin) -> str:
    """The background of a card that needs attention (INT-059: Prepare's duplicate groups)
    and of a flagged preview cell. High contrast draws its warnings in black on yellow,
    so its wash starts from the yellow."""
    t = skin.tokens
    return _wash(skin, t.warning_bg if t.warning == t.panel else t.warning)


def changed_cell_color(skin: Skin) -> str:
    """The background of a preview cell a step changed (INT-059)."""
    return _wash(skin, skin.tokens.success)


def soql_colors(skin: Skin) -> dict[TokenKind, str]:
    """The SOQL editor's token colors (INT-060): keywords in the accent, strings in the
    success green, numbers and dates in the warning amber, each moved toward the text
    color only as far as it takes to keep the skin's contrast on every panel."""
    t = skin.tokens
    bases = {
        TokenKind.KEYWORD: t.accent,
        TokenKind.STRING: t.success,
        TokenKind.NUMBER: t.warning,
        TokenKind.DATE: t.warning,
    }
    return {kind: readable_color(skin, base) for kind, base in bases.items()}


def readable_color(skin: Skin, base: str) -> str:
    """``base`` moved toward the text color only as far as it takes to keep the skin's
    contrast on every panel; the text color itself when nothing short of it does."""
    t = skin.tokens
    panels = panel_backgrounds(skin)
    need = minimum_ratio(skin)
    for alpha in range(0, 256, 8):
        color = blend(t.text, alpha, base)
        if all(contrast_ratio(color, b) >= need for b in panels):
            return color.lower()
    return t.text.lower()


def step_colors(skin: Skin) -> dict[str, str]:
    """The Connect dialog's step marks (INT-061), by step state: waiting muted, in
    progress in the accent, done in green, stopped in amber, each readable on the panel."""
    t = skin.tokens
    bases = {"waiting": t.muted, "active": t.accent, "done": t.success, "stopped": t.warning}
    return {state: readable_color(skin, base) for state, base in bases.items()}


def panel_backgrounds(skin: Skin) -> tuple[str, ...]:
    """The panel laid over both ends of the window: where an editor's text sits."""
    t = skin.tokens
    return tuple(
        dict.fromkeys(
            (blend(t.panel, t.panel_alpha, t.window), blend(t.panel, t.panel_alpha, t.window_end))
        )
    )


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
    tint = card_tint(skin)
    pairs.append(("text on a highlighted card", t.text, tint))
    pairs.append(("muted on a highlighted card", card_muted(skin), tint))
    pairs.append(("link on a highlighted card", t.accent, tint))
    for tone in CHIP_TONES:
        pairs.append((f"{tone} chip", *chip_colors(skin, tone)))
    pairs.append(("accent text on accent", t.accent_text, t.accent))
    pairs.append(("accent text on accent hover", t.accent_text, t.accent_hover))
    pairs.append(("warning", t.warning, t.warning_bg))
    pairs.append(("text on the warning card", t.text, warning_card_color(skin)))
    pairs.append(("text on a changed cell", t.text, changed_cell_color(skin)))
    pairs.append(("text on hover", t.text, t.hover))
    pairs.append(("text on selected", t.text, t.selected))
    pairs.append(("accent on selected", t.accent, t.selected))
    pairs.append(("text on band", t.text, t.band))
    pairs.append(("muted on band", t.muted, t.band))
    for background in backgrounds(skin)[len({t.window, t.window_end}) :]:
        pairs.append(("success", t.success, background))
        pairs.append(("danger", t.danger, background))
    colors = soql_colors(skin)
    for background in panel_backgrounds(skin):
        for kind, color in colors.items():
            pairs.append((f"SOQL {kind.value}", color, background))
    pairs.append(("success on band", t.success, t.band))
    pairs.append(("danger on band", t.danger, t.band))
    return pairs


def minimum_ratio(skin: Skin) -> float:
    return 7.0 if skin.id is SkinId.HIGH_CONTRAST else 4.5


def _paint(color: str, alpha: int) -> str:
    if alpha == 255:
        return color
    r, g, b = _rgb(color)
    return f"rgba({r}, {g}, {b}, {alpha})"


def stylesheet(skin: Skin, *, base_pt: float = 10.0, check_image: str | None = None) -> str:
    """One Qt stylesheet for the whole window, built from the skin's tokens and the window
    font's point size (headings follow it, so the font scale reaches them).

    ``check_image`` is the path of a tick drawn in the skin's ``accent_text`` (INT-055);
    without it a checked box is filled with the accent and shows no tick."""
    t = skin.tokens
    panel = _paint(t.panel, t.panel_alpha)
    solid_panel = blend(t.panel, t.panel_alpha, t.window)
    window = (
        t.window
        if t.window == t.window_end
        else (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t.window}, stop:1 {t.window_end})")
    )
    glass = skin.id is SkinId.GLASS
    card = f"{SIZE.radius + 2}px" if glass else f"{SIZE.radius}px"
    field = card
    pill = f"{PILL_RADIUS}px"
    width = "2px" if skin.id is SkinId.HIGH_CONTRAST else "1px"
    size = font_sizes(base_pt)
    role = {r: point_size(r, base_pt) for r in TextRole}
    control_h = SIZE.control - 12  # less the padding and border: 36 px in all
    s = SPACING
    control = f"{width} solid {t.control_border}"
    tick = f" image: url({check_image});" if check_image else ""
    tint, tint_muted = card_tint(skin), card_muted(skin)
    warning_card = warning_card_color(skin)
    chips = "".join(
        f'QLabel[chip="{tone}"] {{ color: {fg}; background: {bg}; border-radius: 6px; '
        f"padding: 2px {s['s']}px; font-weight: 600; }}\n"
        # INT-063: a count in its tone's color, as on the Validate page's tiles.
        f'QLabel[tileTone="{tone}"] {{ color: {fg}; }}\n'
        for tone in CHIP_TONES
        for fg, bg in (chip_colors(skin, tone),)
    )
    return f"""
QMainWindow, QDialog {{ background: {window}; }}
QWidget {{ color: {t.text}; }}
QWidget#header, QWidget#rail, QDockWidget > QWidget, QStatusBar {{ background: {panel}; }}
QToolBar#headerBar {{
    background: {panel}; border: none; border-bottom: {width} solid {t.border};
    padding: {s["xs"]}px {s["s"]}px; spacing: {s["s"]}px;
}}
QScrollArea#railScroll {{ border: none; border-right: {width} solid {t.border}; }}
QFrame[panel="true"] {{
    background: {panel}; border: {width} solid {t.border}; border-radius: {card};
}}
QFrame[skeleton="true"] {{ background: {t.border}; border: none; border-radius: 5px; }}
QComboBox[start="true"] {{ border: 2px solid {t.accent}; }}
QFrame[dropArea="true"] {{
    background: {panel}; border: 2px dashed {t.control_border}; border-radius: {card};
}}
QDockWidget {{ font-size: {size["body"]}pt; }}
QDockWidget::title {{
    background: {panel}; padding: {s["s"]}px {s["m"]}px; font-weight: 600;
    border-bottom: {width} solid {t.border};
}}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {t.muted}; }}
QLabel[role="small"] {{ color: {t.muted}; font-size: {role[TextRole.SUPPORTING]}pt; }}
QLabel[role="heading"] {{ font-weight: 600; font-size: {size["heading"]}pt; }}
QLabel[role="title"] {{ font-weight: 600; font-size: {size["title"]}pt; }}
QLabel[role="pageTitle"] {{ font-weight: 600; font-size: {role[TextRole.PAGE_TITLE]}pt; }}
QLabel[role="metric"] {{ font-weight: 600; font-size: {role[TextRole.METRIC]}pt; }}
QLabel[role="productMark"] {{
    font-weight: 700; font-size: {role[TextRole.PANEL]}pt; padding: 0 {s["xs"]}px;
}}
QFrame#continueCard[panel="true"], QFrame#envNote[panel="true"] {{
    background: {tint}; border-color: {tint};
}}
QFrame#groupsPanel[panel="true"], QFrame#safetyBanner[tone="warning"],
QFrame#connectResultCard[tone="warning"], QFrame#rebindWarning[tone="warning"] {{
    background: {warning_card}; border-color: {warning_card};
}}
QFrame[methodCard="true"][selected="true"] {{ border-color: {t.accent}; }}
QLabel[unavailable="true"], QRadioButton[unavailable="true"] {{ color: {t.disabled}; }}
QLabel[stepActive="true"] {{ font-weight: 600; }}
QLabel[marked="true"] {{ color: {t.accent}; }}
QFrame[pane="left"] {{
    background: transparent; border: none; border-right: {width} solid {t.border};
}}
QFrame[pane="right"] {{
    background: transparent; border: none; border-left: {width} solid {t.border};
}}
QFrame#continueCard QLabel[role="supporting"], QFrame#continueCard QLabel[role="overline"] {{
    color: {tint_muted};
}}
{chips}
QLabel[role="section"] {{ font-weight: 600; font-size: {role[TextRole.SECTION]}pt; }}
QLabel[role="panel"] {{ font-weight: 600; font-size: {role[TextRole.PANEL]}pt; }}
QLabel[role="supporting"] {{ color: {t.muted}; font-size: {role[TextRole.SUPPORTING]}pt; }}
QLabel[role="overline"] {{
    color: {t.muted}; font-size: {role[TextRole.OVERLINE]}pt; font-weight: 600;
}}
QLabel[role="value"] {{ font-weight: 500; }}
QFrame[inspector="true"] {{
    background: {panel}; border: none; border-left: {width} solid {t.border};
}}
QFrame[separator="true"] {{
    color: {t.border}; background: {t.border}; border: none; max-height: 1px; min-height: 1px;
}}
QTableView[flatGrid="true"] {{
    border: {width} solid {t.border}; border-radius: {card}; background: {panel};
}}
QListWidget[bars="true"] {{ border: none; background: transparent; }}
QListWidget[bars="true"]::item {{ border: none; padding: 0; margin: 0; }}
QListWidget[bars="true"]::item:selected {{ background: {t.selected}; border: none; }}
QLabel[role="warning"] {{
    color: {t.warning}; background: {t.warning_bg}; border-radius: 6px;
    padding: 2px {s["s"]}px;
}}
QPushButton, QToolButton {{
    color: {t.text}; background: {panel}; border: {control};
    border-radius: {pill}; padding: 5px {s["m"]}px; min-height: {control_h}px;
    font-weight: 500;
}}
QPushButton:hover, QToolButton:hover {{ background: {t.hover}; border-color: {t.accent}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {t.selected}; }}
QPushButton[primary="true"] {{
    color: {t.accent_text}; background: {t.accent}; border-color: {t.accent}; font-weight: 600;
}}
QPushButton[primary="true"]:hover, QPushButton[primary="true"]:pressed {{
    background: {t.accent_hover}; border-color: {t.accent_hover};
}}
QPushButton[flat="true"] {{
    color: {t.accent}; background: transparent; border-color: transparent;
    padding: 5px {s["xs"]}px;
}}
QPushButton[flat="true"]:hover {{ background: {t.hover}; }}
QPushButton[iconOnly="true"] {{ padding: 5px {s["s"]}px; }}
QToolButton[iconOnly="true"] {{ padding: 1px; border: none; background: transparent; }}
QToolButton[iconOnly="true"]:hover {{ background: {t.hover}; }}
QPushButton:checked, QToolButton:checked {{
    color: {t.accent}; background: {t.selected}; border-color: {t.accent};
}}
QToolButton::menu-indicator {{ subcontrol-position: right center; right: {s["s"]}px; }}
QToolButton[arrowInText="true"]::menu-indicator {{ image: none; width: 0; }}
QToolButton[arrowInText="true"] {{ padding-right: {s["m"]}px; max-height: {control_h}px; }}
QToolButton[rail="true"] {{
    color: {t.text}; background: transparent; border: 2px solid transparent;
    border-radius: 12px; padding: 0;
    min-width: 40px; max-width: 40px; min-height: 40px; max-height: 40px;
}}
QToolButton[rail="true"]:hover {{ background: {t.hover}; }}
QToolButton[rail="true"]:checked {{
    color: {t.accent}; background: {t.selected}; border: 1px solid {t.accent};
}}
QToolButton[rail="true"]:checked:hover {{ background: {t.selected}; }}
QToolButton[headerAction="true"] {{
    background: transparent; border-color: transparent; padding: 5px {s["s"]}px;
}}
QToolButton[headerAction="true"]:hover {{ background: {t.hover}; border-color: transparent; }}
QToolButton[headerAction="true"]:checked {{
    color: {t.accent}; background: {t.selected}; border-color: transparent;
}}
QFrame#railDivider {{ color: {t.border}; background: {t.border}; max-height: 1px; border: none; }}
QComboBox {{
    color: {t.text}; background: {panel}; border: {control};
    border-radius: {field}; padding: 5px {s["m"]}px; min-height: {control_h}px;
}}
QComboBox:hover {{ border-color: {t.accent}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QLabel[pageMark="true"] {{ background: {t.selected}; border-radius: {SIZE.radius}px; }}
QComboBox[compact="true"] {{ padding: 2px {s["s"]}px; min-height: 16px; }}
QComboBoxPrivateContainer {{
    background: {solid_panel}; border: {width} solid {t.border}; border-radius: {field};
    padding: {s["xs"]}px;
}}
QComboBox QAbstractItemView {{
    background: {solid_panel}; border: none; border-radius: {field}; padding: 0;
    outline: 0; alternate-background-color: {solid_panel};
}}
QComboBox QAbstractItemView::item {{
    min-height: 24px; padding: {s["xs"]}px {s["s"]}px; border-radius: 6px; border: none;
}}
QComboBox QAbstractItemView::item:hover {{ background: {t.hover}; }}
QComboBox QAbstractItemView::item:selected {{
    color: {t.text}; background: {t.selected}; border: none;
}}
QLineEdit, QAbstractSpinBox {{
    color: {t.text}; background: {panel}; border: {control};
    border-radius: {field}; padding: 5px {s["m"]}px; min-height: {control_h}px;
    selection-color: {t.accent_text}; selection-background-color: {t.accent};
}}
QLineEdit:hover, QAbstractSpinBox:hover {{ border-color: {t.accent}; }}
QRadioButton::indicator {{
    width: 12px; height: 12px; border-radius: 8px;
    background: {panel}; border: 2px solid {t.border};
}}
QRadioButton::indicator:hover {{ border-color: {t.accent}; }}
QRadioButton::indicator:checked {{ background: {t.accent}; border: 2px solid {t.accent}; }}
QRadioButton::indicator:disabled {{ border-color: {t.disabled}; }}
QCheckBox {{ spacing: {s["s"]}px; background: transparent; }}
QCheckBox::indicator {{
    width: 14px; height: 14px; border-radius: 4px;
    background: {solid_panel}; border: {control};
}}
QCheckBox::indicator:hover {{ border-color: {t.accent}; }}
QCheckBox::indicator:checked {{
    background: {t.accent}; border: {width} solid {t.accent};{tick}
}}
QCheckBox::indicator:disabled {{ border-color: {t.disabled}; background: {solid_panel}; }}
QTextEdit {{
    color: {t.text}; background: {solid_panel}; border: {width} solid {t.border};
    border-radius: {field}; padding: {s["xs"]}px;
    selection-color: {t.accent_text}; selection-background-color: {t.accent};
}}
QPlainTextEdit {{
    color: {t.text}; background: {panel}; border: {width} solid {t.border};
    border-radius: {field}; padding: {s["xs"]}px;
    selection-color: {t.accent_text}; selection-background-color: {t.accent};
}}
QPlainTextEdit:hover {{ border-color: {t.accent}; }}
QPlainTextEdit:focus {{ border: 2px solid {t.focus}; }}
QAbstractItemView {{
    color: {t.text}; background: {panel}; border: {width} solid {t.border};
    border-radius: {field}; outline: 0; alternate-background-color: {t.band};
    selection-background-color: {t.selected}; selection-color: {t.text};
}}
QAbstractItemView::item {{ padding: {s["xs"]}px {s["s"]}px; }}
QAbstractItemView::item:hover {{ background: {t.hover}; }}
QAbstractItemView::item:selected {{ color: {t.text}; background: {t.selected}; }}
QListView::item:selected, QTreeView::item:selected {{ border-left: 3px solid {t.accent}; }}
QListView::item {{ border-radius: 6px; margin: 1px 2px; }}
QTableView::item {{ border-bottom: 1px solid {t.border}; }}
QHeaderView {{ background: {panel}; border: none; }}
QHeaderView::section {{
    color: {t.muted}; background: {panel}; border: none;
    border-bottom: {width} solid {t.border}; padding: {s["s"]}px {s["s"]}px; font-weight: 600;
}}
QHeaderView::section:vertical {{ padding: 0 {s["s"]}px; border-bottom: none; font-weight: 400; }}
QTableCornerButton::section {{ background: {panel}; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    color: {t.muted}; background: transparent; border: {width} solid transparent;
    border-radius: {pill}; padding: 5px {s["l"]}px; margin: 2px;
}}
QTabBar::tab:hover {{ background: {t.hover}; }}
QTabBar::tab:selected {{ color: {t.accent}; background: {t.selected}; border-color: {t.accent}; }}
QTabBar[underline="true"] {{ border-bottom: {width} solid {t.border}; }}
QTabBar[underline="true"]::tab {{
    border: none; border-bottom: 2px solid transparent; border-radius: 0;
    padding: {s["s"]}px {s["m"]}px; margin: 0 {s["s"]}px 0 0; font-weight: 600;
}}
QTabBar[underline="true"]::tab:hover {{ background: transparent; color: {t.text}; }}
QTabBar[underline="true"]::tab:selected {{
    color: {t.accent}; background: transparent; border-bottom: 2px solid {t.accent};
}}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: {s["s"]}px; }}
QSplitter::handle:vertical {{ height: {s["s"]}px; }}
QMenu {{
    background: {solid_panel}; border: {width} solid {t.border}; border-radius: {field};
    padding: {s["xs"]}px;
}}
QMenu::item {{ padding: 6px {s["l"]}px; border-radius: 6px; }}
QMenu::item:selected {{ color: {t.text}; background: {t.selected}; }}
QToolTip {{
    color: {t.text}; background: {solid_panel}; border: {width} solid {t.border};
    padding: {s["xs"]}px {s["s"]}px;
}}
QStatusBar {{ border-top: {width} solid {t.border}; }}
QStatusBar QLabel {{ padding: 0 {s["s"]}px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; border: none; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; border: none; }}
QScrollBar::handle {{ background: {t.border}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {t.muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QAbstractItemView:focus,
QLineEdit:focus, QAbstractSpinBox:focus {{
    border: 2px solid {t.focus};
}}
QToolButton[rail="true"]:focus {{ border: 2px solid {t.focus}; }}
QPushButton[primary="true"]:disabled {{
    color: {t.disabled}; background: {panel}; border-color: {t.border}; font-weight: 400;
}}
QPushButton:disabled, QToolButton:disabled, QComboBox:disabled,
QLabel:disabled, QLineEdit:disabled, QAbstractSpinBox:disabled {{
    color: {t.disabled};
}}
QWidget[emptyState="true"] {{ background: transparent; }}
"""
