"""The grid's colors, taken from a skin's tokens (INT-056)."""

from __future__ import annotations

from dataclasses import dataclass

from dataloaderpp.ui.skins import Skin, SkinId, blend

#: How strongly the selected column is tinted with the accent, 0 to 255.
COLUMN_TINT_ALPHA = 22


@dataclass(frozen=True, slots=True)
class GridColors:
    text: str
    muted: str
    accent: str
    border: str
    header: str
    column_tint: str
    success: str
    warning: str
    danger: str
    track: str
    #: High contrast: hatch Salesforce failures too, so no two kinds differ by color alone.
    contrast: bool = False

    @classmethod
    def for_skin(cls, skin: Skin) -> GridColors:
        t = skin.tokens
        panel = blend(t.panel, t.panel_alpha, t.window)
        contrast = skin.id is SkinId.HIGH_CONTRAST
        warning = t.warning_bg if contrast else t.warning
        return cls(
            text=t.text,
            muted=t.muted,
            accent=t.accent,
            border=t.border,
            header=t.band if contrast else blend(t.hover, 255, panel),
            column_tint=t.selected if contrast else blend(t.accent, COLUMN_TINT_ALPHA, panel),
            success=t.success,
            warning=warning,
            danger=t.danger,
            track=t.border,
            contrast=contrast,
        )


#: Before a window applies its skin.
DEFAULT_COLORS = GridColors(
    text="#0f172a",
    muted="#64748b",
    accent="#2563eb",
    border="#e2e8f0",
    header="#f1f5f9",
    column_tint="#eef3fd",
    success="#15803d",
    warning="#b45309",
    danger="#dc2626",
    track="#e2e8f0",
)
