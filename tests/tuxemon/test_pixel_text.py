# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from pathlib import Path

import pytest
from pygame import SRCALPHA
from pygame.font import Font
from pygame.rect import Rect
from pygame.surface import Surface

from tuxemon.platform.const.graphics import FONT_SIZE_ARBATA
from tuxemon.scaling import DefaultScaling
from tuxemon.ui.pixel_text import (
    PixelTextArea,
    blit_text,
    cap_offset,
    render_label,
    wrap_text,
)

ARBATA = Path(__file__).parents[2] / "mods/tuxemon/font/Arbata.ttf"
BLACK = (0, 0, 0)


@pytest.fixture
def font():
    return Font(str(ARBATA), FONT_SIZE_ARBATA)


def ink_rows(surface):
    rect = surface.get_bounding_rect()
    return rect.top, rect.bottom


def make_area(font, scale=1, max_lines=2):
    return PixelTextArea(
        font=font,
        font_color=BLACK,
        rect=Rect(0, 0, 256 * scale, 36 * scale),
        scaling=DefaultScaling(scale),
        origin=(8, 8),
        line_pitch=12,
        max_width=240,
        max_lines=max_lines,
    )


def type_all(area):
    count = 0
    for _ in area:
        count += 1
    return count


def test_wrap_text_breaks_at_width(font):
    lines = wrap_text(font, "aaa bbb ccc", font.size("aaa bbb")[0])
    assert lines == ["aaa bbb", "ccc"]


def test_wrap_text_keeps_newlines(font):
    assert wrap_text(font, "one\ntwo", 240) == ["one", "two"]


def test_wrap_text_drops_blank_lines_at_ends(font):
    assert wrap_text(font, "\nAgnigon used Stabilo!\n", 240) == [
        "Agnigon used Stabilo!"
    ]


def test_wrap_text_drops_space_only_lines_at_ends(font):
    assert wrap_text(font, " \n\nAgnigon ran away!\n ", 240) == [
        "Agnigon ran away!"
    ]


def test_wrap_text_keeps_blank_lines_between(font):
    assert wrap_text(font, "one\n\ntwo", 240) == ["one", "", "two"]


def test_message_starting_with_newline_uses_first_row(font):
    area = make_area(font)
    area.text = "\nAgnigon used Stabilo!"
    type_all(area)
    assert ink_rows(area.image)[0] == 8


def test_wrap_text_long_word_gets_own_line(font):
    word = "W" * 40
    assert wrap_text(font, f"a {word}", 50) == ["a", word]


def test_blit_text_aligns_capitals_not_ink(font):
    # "a" has no capitals and "y" has a descender, but both sit on the
    # same line as "H".
    tops = {}
    for text in ("H", "y"):
        surface = Surface((20, 20), SRCALPHA)
        blit_text(surface, font, text, cap_top=5, left=0)
        tops[text] = ink_rows(surface)
    assert tops["H"][0] == 5
    assert tops["y"][1] > tops["H"][1]


def test_render_label_is_whole_scale(font):
    label = render_label(font, "Fight", BLACK, scale=3)
    single = render_label(font, "Fight", BLACK, scale=1)
    assert label.get_size() == (
        single.get_width() * 3,
        single.get_height() * 3,
    )
    assert single.get_bounding_rect().top == cap_offset(font)


def test_render_label_keeps_brackets(font):
    """Brackets reach past the capitals and baseline; none is cut off."""
    label = render_label(font, "Stabilo (1)", BLACK, scale=1)
    ink = label.get_bounding_rect()
    brackets = font.render("()", False, BLACK).get_bounding_rect()
    assert ink.height == brackets.height
    assert ink.top == brackets.top


def test_text_area_types_one_char_per_step(font):
    area = make_area(font)
    area.text = "Hi there"
    assert area.drawing_text
    assert type_all(area) == len("Hi there")
    assert not area.drawing_text


def test_text_area_caps_on_first_row(font):
    area = make_area(font)
    area.text = "Hello"
    type_all(area)
    assert ink_rows(area.image)[0] == 8


def test_text_area_has_pixel_drop_shadow(font):
    area = make_area(font)
    area.text = "I"
    type_all(area)
    text = Surface(area.image.get_size(), SRCALPHA)
    blit_text(text, font, "I", cap_top=8, left=8, color=BLACK)
    ink = text.get_bounding_rect()
    shadow = tuple(area.font_shadow)[:3]
    # The text, then its shadow below, to the right and diagonally.
    assert tuple(area.image.get_at(ink.topleft))[:3] == BLACK
    assert tuple(area.image.get_at((ink.left, ink.bottom)))[:3] == shadow
    assert tuple(area.image.get_at((ink.right, ink.top)))[:3] == shadow
    assert tuple(area.image.get_at((ink.right, ink.bottom)))[:3] == shadow
    # Nothing above or to the left of the text.
    assert area.image.get_bounding_rect().topleft == ink.topleft


def test_text_area_scales_exactly(font):
    one = make_area(font, scale=1)
    three = make_area(font, scale=3)
    for area in (one, three):
        area.text = "What will Rockitten do?"
        type_all(area)
    rect = one.image.get_bounding_rect()
    big = three.image.get_bounding_rect()
    assert (big.x, big.y, big.w, big.h) == (
        rect.x * 3,
        rect.y * 3,
        rect.w * 3,
        rect.h * 3,
    )


def test_paginate_splits_into_pages_of_max_lines(font):
    area = make_area(font, max_lines=2)
    assert area.paginate("one\ntwo\nthree\nfour\nfive") == [
        "one\ntwo",
        "three\nfour",
        "five",
    ]


def test_paginate_short_text_is_one_page(font):
    area = make_area(font)
    assert area.paginate("What will Rockitten do?") == [
        "What will Rockitten do?"
    ]


def test_paginate_wraps_before_paging(font):
    area = make_area(font, max_lines=2)
    text = " ".join(["Rockitten"] * 30)
    pages = area.paginate(text)
    assert len(pages) > 1
    for page in pages:
        assert len(page.split("\n")) <= 2
    assert " ".join(" ".join(pages).split()) == text


def test_text_area_shows_one_page(font):
    area = make_area(font, max_lines=2)
    area.text = "first\nsecond\nthird"
    assert type_all(area) == len("first") + len("second")
    top, bottom = ink_rows(area.image)
    assert top == 8
    assert bottom <= 8 + 12 + 9


def test_text_area_finishes_after_last_char(font):
    """Like TextArea, the call after the last character stops iteration,
    which is what tells the alert manager the line is done."""
    area = make_area(font)
    area.text = "ab"
    next(area)
    next(area)
    assert area.drawing_text
    with pytest.raises(StopIteration):
        next(area)
    assert not area.drawing_text


def test_cap_offset_matches_render(font):
    surface = font.render("H", False, BLACK)
    assert cap_offset(font) == surface.get_bounding_rect().top


def test_alert_pages_wait_for_advance(font):
    from tuxemon.event.eventbus import EventBus
    from tuxemon.menu.alert import AlertManager

    area = make_area(font, max_lines=2)
    alerts = AlertManager(EventBus())
    done = []
    alerts.alert(
        "one\ntwo\nthree",
        area,
        callback=lambda: done.append(True),
        dialog_speed="max",
    )
    assert area.text == "one\ntwo"
    assert alerts.is_awaiting_advance()
    assert not done

    assert alerts.advance_page()
    assert area.text == "three"
    assert not alerts.is_awaiting_advance()
    assert done
    assert not alerts.advance_page()


def test_alert_single_page_does_not_wait(font):
    from tuxemon.event.eventbus import EventBus
    from tuxemon.menu.alert import AlertManager

    area = make_area(font)
    alerts = AlertManager(EventBus())
    alerts.alert("What will Rockitten do?", area, dialog_speed="max")
    assert not alerts.is_awaiting_advance()
    assert not alerts.is_busy()
