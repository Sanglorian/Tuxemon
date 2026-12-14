# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""Text with the pixel menus' drop shadow, for pixel fonts like Arbata.

This is the shadow ``pixel_shadow_renderer`` gives pygame_menu menus (in
``tuxemon/menu/pixel_grid.py`` on the pixel-perfect menu branches), for text
drawn by a TextRenderer instead, such as the dialogue box's.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from pygame import SRCALPHA
from pygame.surface import Surface

from tuxemon.graphics import ColorLike
from tuxemon.ui.text_renderer import TextRenderer

if TYPE_CHECKING:
    from pygame.font import Font

    from tuxemon.scaling import ScalingStrategy

# Colour of the pixel drop shadow (#d8d8d8), as in the pixel menus.
PIXEL_SHADOW_COLOR = (216, 216, 216)


class PixelShadowTextRenderer(TextRenderer):
    """A TextRenderer with a 3-layer, 1 nominal px drop shadow.

    The shadow is three copies of the text in the shadow colour: 1 nominal px
    down, 1 down and right, and 1 right, so it stays on the pixel grid and
    has no gaps along diagonal strokes.
    """

    def __init__(
        self,
        scaling: ScalingStrategy,
        font_color: ColorLike,
        font: Font,
        font_shadow_color: ColorLike | None = None,
    ) -> None:
        super().__init__(
            scaling=scaling,
            font_color=font_color,
            font_shadow_color=font_shadow_color or PIXEL_SHADOW_COLOR,
            font=font,
            shadow=False,
        )
        self.pixel = scaling.scale_int(1)

    def _with_shadow(self, text: Surface, shadow: Surface) -> Surface:
        px = self.pixel
        surface = Surface(
            (text.get_width() + px, text.get_height() + px), SRCALPHA
        )
        for offset in ((0, px), (px, px), (px, 0)):
            surface.blit(shadow, offset)
        surface.blit(text, (0, 0))
        return surface

    @lru_cache(maxsize=256)
    def _render_glyph(
        self,
        char: str,
        fg: tuple[int, ...],
        bg: tuple[int, ...],
    ) -> Surface:
        return self._with_shadow(
            self.font.render(char, True, fg),
            self.font.render(char, True, bg),
        )

    def shadow_text(
        self,
        text: str,
        bg: ColorLike | None = None,
        fg: ColorLike | None = None,
        offset: tuple[float, ...] | None = None,
    ) -> Surface:
        """Draw text with the pixel shadow. ``offset`` is ignored."""
        fg = fg or self.font_color
        bg = bg or self.font_shadow_color
        return self._with_shadow(
            self.font.render(text, True, fg),
            self.font.render(text, True, bg),
        )
