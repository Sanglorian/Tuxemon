# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
The blinking Ⓐ after the last line of the battle dialog, shown while the
battle is waiting for the player to press the action button.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import SRCALPHA
from pygame.surface import Surface

from tuxemon.graphics import ColorLike, scale_surface
from tuxemon.sprite import Sprite
from tuxemon.ui.combat_bar import PROMPT_GAP
from tuxemon.ui.pixel_text import SHADOW_OFFSETS

if TYPE_CHECKING:
    from pygame.font import Font

    from tuxemon.ui.pixel_text import PixelTextArea

# Arbata's circled A, standing for the action button.
PROMPT_GLYPH = "\u24b6"
# Seconds shown, then hidden, as it blinks.
BLINK_TIME = 0.4


class ContinuePrompt(Sprite):
    """Blinks after a text area's last line while the player is awaited."""

    def __init__(
        self,
        font: Font,
        font_color: ColorLike,
        font_shadow: ColorLike,
        scale: int,
    ) -> None:
        super().__init__()
        glyph = font.render(PROMPT_GLYPH, False, font_color)
        shadow = font.render(PROMPT_GLYPH, False, font_shadow)
        ink = glyph.get_bounding_rect()
        cap = font.render("H", False, (0, 0, 0)).get_bounding_rect()
        # Centre the glyph on the capitals of the line it follows.
        self._raise = (ink.height - cap.height) // 2
        nominal = Surface((ink.width + 1, ink.height + 1), SRCALPHA)
        for dx, dy in SHADOW_OFFSETS:
            nominal.blit(shadow, (dx - ink.left, dy - ink.top))
        nominal.blit(glyph, (-ink.left, -ink.top))
        self.scale = scale
        self.image = scale_surface(nominal, scale)
        self.rect = self.image.get_rect()
        self.visible = False
        self._time = 0.0

    def update_prompt(
        self, dt: float, text_area: PixelTextArea, waiting: bool
    ) -> None:
        """
        Show the prompt, blinking, after the text area's last line while
        ``waiting``; hide it otherwise.
        """
        end = text_area.text_end() if waiting else None
        if end is None:
            self.visible = False
            self._time = 0.0
            return
        right, cap_top = end
        self.rect.topleft = (
            text_area.rect.left + (right + PROMPT_GAP) * self.scale,
            text_area.rect.top + (cap_top - self._raise) * self.scale,
        )
        self.visible = int(self._time / BLINK_TIME) % 2 == 0
        self._time += dt
