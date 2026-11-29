# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
Arbata labels for pygame_menu menus, placed on the nominal pixel grid.

Positions are in nominal pixels (the screen is 256 x 144) and refer to the
top-left of a label's capitals rather than to its line box, so text lines up
with the background art however tall Arbata's line box is.
"""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING, Any

from pygame.font import Font
from pygame.rect import Rect
from pygame_menu.locals import ALIGN_LEFT
from pygame_menu.menu import Menu

from tuxemon.constants.asset_loader import fetch_asset
from tuxemon.platform.const.graphics import FONT_COLOR
from tuxemon.tools import transform_resource_filename

if TYPE_CHECKING:
    from tuxemon.menu.menu import PygameMenuState

# Arbata's capitals start 4 nominal px into the line and end 11 px into it.
ARBATA_CAPS_TOP = 4
ARBATA_CAPS_BOTTOM = 11


@cache
def _arbata(font_file: str, size: int) -> Font:
    return Font(fetch_asset("font", font_file), size)


def arbata_font(state: PygameMenuState) -> Font:
    """The Arbata font at its pixel size, for measuring text."""
    return _arbata(
        state.client.config.locale.arbata_font_file, state.font_type.arbata
    )


def add_arbata_label(
    state: PygameMenuState,
    menu: Menu,
    title: str,
    x: int,
    caps_top: int,
    *,
    align_right: bool = False,
    **kwargs: Any,
) -> Any:
    """
    Add a floating Arbata label.

    Parameters:
        x: Left edge of the label, in nominal pixels. With ``align_right``,
            the right edge of its ink instead.
        caps_top: Top of the label's capitals, in nominal pixels.
    """
    scale_int = state.client.context.scaling.scale_int
    label: Any = menu.add.label(
        title=title,
        font_size=state.font_type.arbata,
        font_name=transform_resource_filename(
            "font", state.client.config.locale.arbata_font_file
        ),
        align=ALIGN_LEFT,
        float=True,
        float_origin_position=True,
        padding=0,
        **kwargs,
    )
    left = scale_int(x)
    if align_right:
        ink = arbata_font(state).render(title, False, FONT_COLOR)
        left -= ink.get_bounding_rect().right
    label.translate(left, scale_int(caps_top - ARBATA_CAPS_TOP))
    return label


def underline_arbata_label(
    state: PygameMenuState, label: Any, title: str
) -> None:
    """
    Underline a label's ink, 1 nominal px thick and 1 px below the capitals.

    pygame_menu's own underline is a line from one edge of the label to the
    other, and pygame draws a line's end points inclusively, so it comes out
    a fraction of a nominal pixel too long at most scales. A filled rect
    lands exactly on the grid.
    """
    scale_int = state.client.context.scaling.scale_int
    ink = arbata_font(state).render(title, False, FONT_COLOR)
    ink_rect = ink.get_bounding_rect()
    width, height = label.get_width(), label.get_height()
    # Decorations are positioned from the label's centre; Rect.centerx is
    # x + width // 2, so these offsets land on the label's own pixels.
    underline = Rect(0, 0, ink_rect.width, scale_int(1))
    label.get_decorator().add_rect(
        ink_rect.left - width // 2,
        scale_int(ARBATA_CAPS_BOTTOM + 1) - height // 2,
        underline,
        FONT_COLOR,
    )
