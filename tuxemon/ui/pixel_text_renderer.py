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
from pygame.font import Font
from pygame.surface import Surface

from tuxemon.graphics import ColorLike
from tuxemon.ui.text_renderer import TextRenderer

if TYPE_CHECKING:
    from tuxemon.scaling import ScalingStrategy

# Colour of the pixel drop shadow (#d8d8d8), as in the pixel menus.
PIXEL_SHADOW_COLOR = (216, 216, 216)


class LetterSpacedFont(Font):
    """A Font that puts ``letter_spacing`` extra px after every character.

    Arbata leaves 1 px between letters, which the pixel shadow fills, so a
    letter's shadow touches the next letter. One more px keeps them apart.

    Spaces get no extra px, and neither does a letter before a space: the
    dialogue types one character at a time, measuring each on its own, so
    a space takes back the px the letter before it added.

    Text is laid out one character at a time, so ``size`` and ``render``
    agree with the dialogue's letter-by-letter typing, and wrapping and
    paging (which measure with ``size``) allow for the spacing.
    """

    def __init__(
        self, filename: str, size: int, letter_spacing: int = 0
    ) -> None:
        super().__init__(filename, size)
        self.letter_spacing = letter_spacing

    def size(self, text: str) -> tuple[int, int]:  # type: ignore[override]
        if not self.letter_spacing:
            return super().size(text)
        width = sum(self._advance(char) for char in text)
        return width, self.get_height()

    def _advance(self, char: str) -> int:
        width = super().size(char)[0]
        if char == " ":
            return max(0, width - self.letter_spacing)
        return width + self.letter_spacing

    def render(  # type: ignore[override]
        self,
        text: str,
        antialias: bool,
        color: ColorLike,
        bgcolor: ColorLike | None = None,
        wraplength: int = 0,
    ) -> Surface:
        if not self.letter_spacing or wraplength:
            return super().render(text, antialias, color, bgcolor, wraplength)
        surface = Surface(self.size(text), SRCALPHA)
        if bgcolor is not None:
            surface.fill(bgcolor)
        x = 0
        for char in text:
            glyph = super().render(char, antialias, color, bgcolor)
            surface.blit(glyph, (x, 0))
            x += self._advance(char)
        return surface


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
