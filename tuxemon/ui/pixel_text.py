# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
Text drawn on the nominal 256 x 144 pixel grid.

The pixel fonts (Arbata, Minimal3x5) only render crisply at their design
size. Text is drawn unscaled onto a nominal surface, which is then scaled up
whole, so every glyph pixel lands on a whole block of screen pixels.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from pygame import SRCALPHA
from pygame.font import Font
from pygame.rect import Rect
from pygame.surface import Surface

from tuxemon.graphics import ColorLike, scale_surface
from tuxemon.platform.const.graphics import FONT_SHADOW_COLOR
from tuxemon.ui.text import TextArea

if TYPE_CHECKING:
    from tuxemon.scaling import ScalingStrategy

# A capital letter, used to find where a font's capitals start.
CAP_REFERENCE = "H"
# Where copies of the text are drawn, in nominal px, to make its drop
# shadow: down, down and right, and right, as for the dialogue box. The
# shadow stays on the pixel grid and has no gaps along diagonal strokes.
SHADOW_OFFSETS = ((0, 1), (1, 1), (1, 0))
# Splits a word where a line may break. Chinese and Japanese don't put spaces
# between words, so a line may break after any of their characters, but not
# before closing punctuation.
_CLOSING = (
    "\u3001\u3002\u300d\u300f\uff01\uff09\uff0c\uff0e\uff1a\uff1b\uff1f\u30fc"
)
_HAN = "\u3000-\u30ff\u3400-\u9fff\uff00-\uffef"
BREAKABLE = re.compile(f"[{_HAN}][{_CLOSING}]*|[^{_HAN}]+")


class LetterSpacedFont(Font):
    """A Font that puts ``letter_spacing`` extra px between letters.

    Arbata leaves 1 px between letters, which the drop shadow fills, so a
    letter's shadow touches the next letter. One more px keeps them apart.

    Spaces get no extra px, and neither does a letter before a space: text
    is typed one character at a time, so a space takes back the px the
    letter before it added. ``size`` and ``render`` lay text out one
    character at a time, so a line being typed matches the whole line,
    and wrapping (which measures with ``size``) allows for the spacing.
    """

    def __init__(
        self, filename: str, size: int, letter_spacing: int = 0
    ) -> None:
        super().__init__(filename, size)
        self.letter_spacing = letter_spacing

    def _advance(self, char: str) -> int:
        width = super().size(char)[0]
        if char == " ":
            return max(0, width - self.letter_spacing)
        return width + self.letter_spacing

    def size(self, text: str) -> tuple[int, int]:  # type: ignore[override]
        if not self.letter_spacing:
            return super().size(text)
        width = sum(self._advance(char) for char in text)
        return width, self.get_height()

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
        surface = Surface(
            (max(1, self.size(text)[0]), self.get_height()), SRCALPHA
        )
        if bgcolor is not None:
            surface.fill(bgcolor)
        x = 0
        for char in text:
            surface.blit(
                super().render(char, antialias, color, bgcolor), (x, 0)
            )
            x += self._advance(char)
        return surface


def ink_width(font: Font, text: str) -> int:
    """Width of the glyphs (not the font's spacing) of ``text``."""
    return font.render(text, False, (0, 0, 0)).get_bounding_rect().width


def blit_ink(
    surface: Surface,
    font: Font,
    text: str,
    top: int,
    left: int | None = None,
    right: int | None = None,
    color: ColorLike = (0, 0, 0),
) -> None:
    """Draw text so its glyphs (not the font's empty rows) start at ``top``,
    and start at ``left`` or end at ``right``, in ``color``."""
    image = font.render(text, False, color)
    ink = image.get_bounding_rect()
    x = left - ink.left if left is not None else (right or 0) - ink.right
    surface.blit(image, (x, top - ink.top))


def cap_offset(font: Font) -> int:
    """Rows above a capital letter in the font's rendered lines."""
    return font.render(CAP_REFERENCE, False, (0, 0, 0)).get_bounding_rect().top


def blit_text(
    surface: Surface,
    font: Font,
    text: str,
    cap_top: int,
    left: int | None = None,
    right: int | None = None,
    color: ColorLike = (0, 0, 0),
) -> int:
    """
    Draw text so its capitals start at ``cap_top`` and its glyphs start at
    ``left`` or end at ``right``. Unlike blit_ink, text with no capitals or
    with descenders sits on the same line as any other text.

    Returns the width of the glyphs drawn.
    """
    if not text:
        return 0
    image = font.render(text, False, color)
    ink = image.get_bounding_rect()
    x = left - ink.left if left is not None else (right or 0) - ink.right
    surface.blit(image, (x, cap_top - cap_offset(font)))
    return ink.width


def render_label(
    font: Font,
    text: str,
    color: ColorLike,
    scale: int,
) -> Surface:
    """
    A label one line of the font tall, with its glyphs starting at the left
    edge, scaled up by ``scale``.

    The whole line is kept, so marks that reach past the capitals and
    descenders (brackets, accents) aren't cut off; the capitals start
    cap_offset(font) rows down.
    """
    width = max(1, ink_width(font, text))
    nominal = Surface((width, font.get_height()), SRCALPHA)
    blit_text(
        nominal, font, text, cap_top=cap_offset(font), left=0, color=color
    )
    return scale_surface(nominal, scale)


def wrap_text(font: Font, text: str, max_width: int) -> list[str]:
    """Break text into lines no wider than ``max_width`` nominal px.

    Explicit newlines start a new line. Blank lines (empty or only spaces)
    at the start and end are dropped: combat messages are built up as
    "\n" + line, so they often start with one. A word wider than a whole
    line is left on a line of its own, unless it is Chinese or Japanese,
    which can break between characters.
    """
    paragraphs = text.split("\n")
    while paragraphs and not paragraphs[0].strip():
        paragraphs.pop(0)
    while paragraphs and not paragraphs[-1].strip():
        paragraphs.pop()
    lines: list[str] = []
    for paragraph in paragraphs or [""]:
        line = ""
        for word in paragraph.split(" "):
            gap = " "
            for piece in BREAKABLE.findall(word) or [""]:
                candidate = f"{line}{gap}{piece}" if line else piece
                gap = ""
                if line and font.size(candidate)[0] > max_width:
                    lines.append(line)
                    line = piece
                else:
                    line = candidate
        lines.append(line)
    return lines


class PixelTextArea(TextArea):
    """
    A text area that types its text out on the nominal pixel grid.

    Lines sit ``line_pitch`` nominal px apart, with the first line's
    capitals ``origin`` px from the area's top left. The area shows up to
    ``max_lines`` lines: longer text is split into pages with paginate, and
    the alert manager shows them one at a time.

    The text has the dialogue box's drop shadow (see SHADOW_OFFSETS), in
    ``font_shadow``.

    ``unit`` is the size of a nominal px in ``font``'s text: 1 for the pixel
    fonts, or the screen's scale for a font drawn at screen size.
    """

    def __init__(
        self,
        font: Font,
        font_color: ColorLike,
        rect: Rect,
        scaling: ScalingStrategy,
        origin: tuple[int, int],
        line_pitch: int,
        max_width: int,
        max_lines: int,
        font_shadow: ColorLike = FONT_SHADOW_COLOR,
        unit: int = 1,
    ) -> None:
        super().__init__(
            font=font,
            font_color=font_color,
            rect=rect,
            scaling=scaling,
            font_shadow=font_shadow,
        )
        self.unit = unit
        self.scale = scaling.scale_int(1) // unit
        self.origin = (origin[0] * unit, origin[1] * unit)
        self.line_pitch = line_pitch * unit
        self.max_width = max_width * unit
        self.max_lines = max_lines
        self._lines: list[str] = []
        self._shown = 0

    def paginate(self, text: str) -> list[str]:
        """Split text into pages of at most ``max_lines`` wrapped lines."""
        lines = wrap_text(self.font, text, self.max_width)
        return [
            "\n".join(lines[start : start + self.max_lines])
            for start in range(0, len(lines), self.max_lines)
        ]

    @property
    def _length(self) -> int:
        return sum(len(line) for line in self._lines)

    def _wrap(self) -> None:
        lines = wrap_text(self.font, self._text, self.max_width)
        # Text set directly (not paged by the alert manager) shows its
        # first page.
        self._lines = lines[: self.max_lines]

    def _render_static_text(self) -> None:
        self._wrap()
        self._shown = self._length
        self._redraw()

    def _start_text_animation(self) -> None:
        self._wrap()
        self._shown = 0
        self.drawing_text = True
        self._redraw()

    def __next__(self) -> None:
        if not self.animated or not self.drawing_text:
            self.drawing_text = False
            raise StopIteration
        if self._shown >= self._length:
            # Like TextArea, finish on the call after the last character.
            self.drawing_text = False
            raise StopIteration
        self._shown += 1
        self._redraw()

    def _redraw(self) -> None:
        width, height = self.rect.size
        nominal = Surface(
            (width // self.scale, height // self.scale), SRCALPHA
        )

        # Split the characters shown so far over the lines.
        visible: list[str] = []
        remaining = self._shown
        for line in self._lines:
            if remaining <= 0:
                break
            visible.append(line[:remaining])
            remaining -= len(line)

        left, top = self.origin
        rows_above_caps = cap_offset(self.font)
        for row, text in enumerate(visible):
            # Place each line by its whole text's glyph edge, so the line
            # doesn't shift sideways as it is typed.
            full = self.font.render(self._lines[row], False, (0, 0, 0))
            x = left - full.get_bounding_rect().left
            y = top + row * self.line_pitch - rows_above_caps
            shadow = self.font.render(text, False, self.font_shadow)
            for dx, dy in SHADOW_OFFSETS:
                nominal.blit(shadow, (x + dx * self.unit, y + dy * self.unit))
            nominal.blit(
                self.font.render(text, False, self.font_color), (x, y)
            )

        self.image = scale_surface(nominal, self.scale)
