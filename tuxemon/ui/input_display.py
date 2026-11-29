# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pygame import SRCALPHA
from pygame.font import Font
from pygame.rect import Rect
from pygame.surface import Surface

from tuxemon.graphics import ColorLike
from tuxemon.sprite import Sprite, SpriteGroup

if TYPE_CHECKING:
    from tuxemon.prepare import DisplayContext


@dataclass
class InputDisplayConfig:
    """
    Where the prompt, input and character counter go, in nominal pixels
    (the screen is 256 x 144). Positions are the top-left of the text's
    capitals, so they line up with the keyboard below.
    """

    # Left edge of the prompt: the first key's box.
    text_left: int = 18
    prompt_caps_top: int = 12
    # The input goes under the prompt unless the owner puts it beside it.
    input_left: int = 18
    input_caps_top: int = 26
    # Right edge of the counter's digits: the last key's box.
    counter_right: int = 241
    # Each input character is centred in a slot this wide, over a line this
    # wide, 2 px below the capitals.
    slot_width: int = 7
    slot_line_width: int = 5
    slot_line_gap: int = 2
    # The font's capitals start this far into its line (Arbata: 4 px), and
    # are this tall (Arbata: 7 px).
    caps_top: int = 4
    caps_height: int = 7


class InputDisplay:
    """
    Manages the display of the input prompt, the current input string,
    and the character counter.

    Text is drawn at the font's pixel size, without a shadow or
    anti-aliasing, on the nominal pixel grid.
    """

    def __init__(
        self,
        context: DisplayContext,
        font: Font,
        font_color: ColorLike,
        prompt_text: str,
        initial_input_string: str,
        area_rect: Rect,
        config: InputDisplayConfig | None = None,
        slots: int | None = None,
    ) -> None:
        self.scaling = context.scaling
        self.font = font
        self.font_color = font_color
        self.sprites: SpriteGroup[Sprite] = SpriteGroup()
        self.config = config or InputDisplayConfig()
        self.area_rect = area_rect

        self.prompt = Sprite()
        self.text_area = Sprite()
        self.char_counter = Sprite()
        self.sprites.add(self.prompt, self.text_area, self.char_counter)

        self._show(
            self.prompt,
            self._render(prompt_text),
            self._line_topleft(
                self.config.text_left, self.config.prompt_caps_top
            ),
        )
        self.update_input_string(initial_input_string, slots=slots)

    def _show(
        self, sprite: Sprite, image: Surface, topleft: tuple[int, int]
    ) -> None:
        """
        Show ``image`` on ``sprite``, at its own size, at ``topleft``.

        A Sprite keeps the size of the first image it's given and scales
        later ones to fit, which would stretch text of a different width off
        the pixel grid, so its size is set to the new image's too.
        """
        sprite.image = image
        sprite.width, sprite.height = image.get_size()
        sprite.rect = image.get_rect(topleft=topleft)

    def _px(self, nominal: int) -> int:
        return self.scaling.scale_int(nominal)

    def _render(self, text: str) -> Surface:
        return self.font.render(text, False, self.font_color)

    def _line_topleft(self, x: int, caps_top: int) -> tuple[int, int]:
        """Screen position of a line whose capitals start at (x, caps_top)."""
        return (
            self.area_rect.x + self._px(x),
            self.area_rect.y + self._px(caps_top - self.config.caps_top),
        )

    def _render_slots(self, text: str, slots: int) -> Surface:
        """
        Draw ``text`` one character per fixed-width slot, with a line under
        every slot, so the field doesn't change length as characters are
        typed.
        """
        cfg = self.config
        height = self.font.get_height()
        line_y = self._px(cfg.caps_top + cfg.caps_height + cfg.slot_line_gap)
        width = self._px(cfg.slot_width * slots)
        surface = Surface((width, max(height, line_y + self._px(1))), SRCALPHA)
        line_left = (cfg.slot_width - cfg.slot_line_width) // 2
        for i in range(slots):
            slot_left = cfg.slot_width * i
            if i < len(text):
                glyph = self._render(text[i])
                ink = glyph.get_bounding_rect()
                ink_width = ink.width // self._px(1)
                ink_left = ink.left // self._px(1)
                left = slot_left + (cfg.slot_width - ink_width) // 2 - ink_left
                surface.blit(glyph, (self._px(left), 0))
            surface.fill(
                self.font_color,
                (
                    self._px(slot_left + line_left),
                    line_y,
                    self._px(cfg.slot_line_width),
                    self._px(1),
                ),
            )
        return surface

    def update_input_string(
        self, new_string: str, slots: int | None = None
    ) -> None:
        """
        Updates the displayed input string.

        Parameters:
            new_string: The text to show.
            slots: If given, show the text in this many fixed slots;
                otherwise show it as plain text.
        """
        if slots is None:
            image = self._render(new_string)
        else:
            image = self._render_slots(new_string, slots)
        self._show(
            self.text_area,
            image,
            self._line_topleft(
                self.config.input_left, self.config.input_caps_top
            ),
        )

    def update_char_counter(self, remaining_chars: int) -> None:
        """Updates the character count display in a fixed position."""
        image = self._render(f"{remaining_chars}")
        ink = image.get_bounding_rect()
        left, top = self._line_topleft(
            self.config.counter_right, self.config.input_caps_top
        )
        self._show(self.char_counter, image, (left - ink.right, top))
