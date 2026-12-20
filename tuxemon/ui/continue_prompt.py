# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
The Ⓐ in the bottom right of the battle dialog, which fades in while the
battle waits for the player to press the action button.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import SRCALPHA
from pygame.surface import Surface

from tuxemon.graphics import scale_surface
from tuxemon.sprite import Sprite
from tuxemon.ui.combat_bar import PROMPT_BOTTOMRIGHT, PROMPT_COLOR

if TYPE_CHECKING:
    from pygame.font import Font

# Arbata's circled A, standing for the action button.
PROMPT_GLYPH = "\u24b6"
# Seconds a line has been waiting before the prompt starts to fade in, so
# it doesn't flash up for a reader who is already pressing on.
PROMPT_DELAY = 1.0
# Seconds the fade in takes.
PROMPT_FADE_TIME = 0.4


class ContinuePrompt(Sprite):
    """Fades in once the player has been awaited for a moment."""

    def __init__(self, font: Font, scale: int) -> None:
        super().__init__()
        glyph = font.render(PROMPT_GLYPH, False, PROMPT_COLOR)
        ink = glyph.get_bounding_rect()
        nominal = Surface(ink.size, SRCALPHA)
        nominal.blit(glyph, (-ink.left, -ink.top))
        self._glyph = scale_surface(nominal, scale)
        self.image = self._glyph
        right, bottom = PROMPT_BOTTOMRIGHT
        self.rect = self._glyph.get_rect(
            bottomright=(right * scale, bottom * scale)
        )
        self.visible = False
        self._waited = 0.0
        self._alpha = 255

    def update_prompt(self, dt: float, waiting: bool) -> None:
        """Fade the prompt in while ``waiting``; hide it otherwise."""
        if not waiting:
            self.visible = False
            self._waited = 0.0
            return
        self._waited += dt
        fade = (self._waited - PROMPT_DELAY) / PROMPT_FADE_TIME
        alpha = round(255 * min(max(fade, 0.0), 1.0))
        self.visible = alpha > 0
        if alpha != self._alpha:
            self._alpha = alpha
            faded = self._glyph.copy()
            faded.set_alpha(alpha)
            self.image = faded
