# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pygame import SRCALPHA
from pygame.rect import Rect
from pygame.surface import Surface

from tuxemon.graphics import ColorLike, scale_surface
from tuxemon.sprite import Sprite
from tuxemon.ui.combat_bar import arbata_font, minimal_font, text_unit
from tuxemon.ui.pixel_text import CAP_REFERENCE, blit_text

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from tuxemon.config import LocaleConfig
    from tuxemon.entity.npc import NPC
    from tuxemon.scaling import ScalingStrategy

# Layout keys used by layouts that predate the pixel-font HUD text.
FALLBACK_KEY = "hud_line1"


class CombatTextDisplay:
    """
    Draws a monster's name and level onto its HUD sprite image.

    The text is drawn at nominal size in the pixel fonts (the name in
    Arbata, the level in Minimal3x5), then scaled up whole, as on the team
    menu.
    """

    def __init__(
        self,
        get_rect_func: Callable[[Any, str], Rect],
        scaling: ScalingStrategy,
        locale: LocaleConfig,
        font_color: ColorLike,
    ) -> None:
        self._get_rect = get_rect_func
        self.scale = scaling.scale_int(1)
        self.font_color = font_color
        # Names in a font other than Arbata are drawn at screen size, straight
        # onto the HUD (see text_unit).
        self.name_unit = text_unit(locale, scaling)
        self.name_font = arbata_font(locale, self.name_unit)
        self.level_font = minimal_font(locale)

    def _nominal_pos(self, owner: NPC, *keys: str) -> tuple[int, int]:
        """The first of the layout entries that exists, in nominal px."""
        for key in (*keys, FALLBACK_KEY):
            try:
                rect = self._get_rect(owner, key)
            except ValueError:
                continue
            return rect.x // self.scale, rect.y // self.scale
        raise ValueError(f"No layout entry for HUD text: {keys}")

    def draw_text(
        self,
        hud: Sprite,
        owner: NPC,
        label_data: dict[str, str],
        is_double: bool = False,
    ) -> None:
        """Draws the provided text data onto the HUD sprite image.

        Double battles use narrower HUD art, with less shadow left of the
        box, so they have their own name position (hud_name_double), which
        puts the name in the same place within the box.
        """
        if hud.base_image is None:
            return

        hud.image.blit(hud.base_image, (0, 0))

        width, height = hud.image.get_size()
        nominal = Surface(
            (width // self.scale, height // self.scale), SRCALPHA
        )

        name_keys = ("hud_name_double",) if is_double else ()
        name_left, cap_top = self._nominal_pos(owner, *name_keys, "hud_name")
        blit_text(
            nominal if self.name_unit == 1 else hud.image,
            self.name_font,
            label_data["name"],
            cap_top=cap_top * self.name_unit,
            left=name_left * self.name_unit,
            color=self.font_color,
        )

        level = label_data["level"]
        if level:
            inset, _ = self._nominal_pos(owner, "hud_level")
            # The level's capitals end on the same row as the name's.
            name_caps = self.name_font.render(CAP_REFERENCE, False, (0, 0, 0))
            level_caps = self.level_font.render(level, False, (0, 0, 0))
            level_top = (
                cap_top
                + name_caps.get_bounding_rect().height // self.name_unit
                - level_caps.get_bounding_rect().height
            )
            blit_text(
                nominal,
                self.level_font,
                level,
                cap_top=level_top,
                right=nominal.get_width() - inset,
                color=self.font_color,
            )

        hud.image.blit(scale_surface(nominal, self.scale), (0, 0))
