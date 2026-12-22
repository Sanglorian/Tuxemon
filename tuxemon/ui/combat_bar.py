# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
Layout of the battle screen's bottom bar, in nominal pixels on the
256 x 144 screen.

The bar holds two rows of text 12 px apart. The dialog, the action menu,
the technique menu and the target prompt all put their text on these rows,
so moving between them never shifts a line.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pygame.font import Font
from pygame.rect import Rect

from tuxemon.constants.asset_loader import fetch_asset
from tuxemon.graphics import ColorLike
from tuxemon.platform.const.graphics import FONT_SIZE_BIGGEST
from tuxemon.ui.pixel_text import LetterSpacedFont, PixelTextArea

if TYPE_CHECKING:
    from tuxemon.config import LocaleConfig
    from tuxemon.scaling import ScalingStrategy

# The bar across the bottom of the screen.
BAR_RECT = (0, 108, 256, 36)
# Tops of the capitals of the bar's two rows of text.
BAR_ROWS = (116, 128)
LINE_PITCH = BAR_ROWS[1] - BAR_ROWS[0]
# The "press A" prompt's bottom right corner, just inside the dialog box's
# border, and its colour.
PROMPT_BOTTOMRIGHT = (248, 136)
PROMPT_WIDTH = 9
PROMPT_COLOR: ColorLike = (168, 66, 40)
# Left edge of dialog text, and how wide a line of it may run: lines stop
# short of the prompt.
DIALOG_LEFT = 8
DIALOG_WIDTH = PROMPT_BOTTOMRIGHT[0] - PROMPT_WIDTH - 4 - DIALOG_LEFT

# The action menu's panel, on the right of the bar, and the left edges of
# its two columns of labels.
ACTION_PANEL_RECT = (154, 108, 102, 36)
ACTION_COLUMNS = (167, 208)
# The technique menu's two columns of names, across the whole bar.
TECHNIQUE_COLUMNS = (14, 136)

# Extra px between the letters of the bar's text, so each letter's drop
# shadow doesn't run into the next letter.
BAR_LETTER_SPACING = 1

# Gap between the cursor's right edge and its label.
CURSOR_GAP = 1
# The cursor's top sits this far above its label's capitals.
CURSOR_RAISE = 1

# Unavailable options: darker than the menus' usual grey, which is hard to
# see on the bar's white.
UNAVAILABLE_COLOR: ColorLike = (150, 150, 150)
# Stat names in the technique details, as on the team menu.
STAT_LABEL_COLOR: ColorLike = (24, 48, 128)


def bar_cells(columns: tuple[int, int]) -> list[tuple[int, int]]:
    """(left, capital top) of each cell of a 2 x 2 grid on the bar's rows,
    in reading order."""
    return [(left, top) for top in BAR_ROWS for left in columns]


def text_unit(locale: LocaleConfig, scaling: ScalingStrategy) -> int:
    """
    The size of a nominal px in the locale's text, before it is scaled up.

    Arbata is drawn at nominal size and scaled up whole, so 1. Fonts for
    other scripts (e.g. Chinese) aren't legible that small, so they are drawn
    at screen size and not scaled up.
    """
    return scaling.scale_int(1) if locale.has_own_font else 1


def arbata_font(locale: LocaleConfig, unit: int = 1) -> Font:
    """Arbata (or the locale's own font) at its design size, times ``unit``
    (see text_unit)."""
    return Font(
        fetch_asset("font", locale.arbata_font_file),
        locale.arbata_font_size * unit,
    )


def bar_font(locale: LocaleConfig, unit: int = 1) -> Font:
    """As arbata_font, with the bar's letter spacing if it is Arbata."""
    return LetterSpacedFont(
        fetch_asset("font", locale.arbata_font_file),
        locale.arbata_font_size * unit,
        letter_spacing=0 if locale.has_own_font else BAR_LETTER_SPACING,
    )


def minimal_font(locale: LocaleConfig) -> Font:
    """Minimal3x5 at its design size, for drawing at nominal size."""
    return Font(
        fetch_asset("font", locale.minimal_font_file), FONT_SIZE_BIGGEST
    )


def make_bar_text_area(
    locale: LocaleConfig,
    font_color: ColorLike,
    scaling: ScalingStrategy,
) -> PixelTextArea:
    """A text area over the whole bar, typing on the bar's two rows."""
    unit = text_unit(locale, scaling)
    return PixelTextArea(
        font=bar_font(locale, unit),
        font_color=font_color,
        rect=Rect(scaling.scale_tuple(BAR_RECT)),
        scaling=scaling,
        origin=(DIALOG_LEFT, BAR_ROWS[0] - BAR_RECT[1]),
        line_pitch=LINE_PITCH,
        max_width=DIALOG_WIDTH,
        max_lines=len(BAR_ROWS),
        unit=unit,
    )
