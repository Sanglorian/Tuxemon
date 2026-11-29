# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from pygame.surface import Surface
from pygame_menu.baseimage import BaseImage
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.widgets.core.widget import Widget
from pygame_menu.widgets.selection.highlight import HighlightSelection

from tuxemon.database.runtime import db
from tuxemon.db import NpcModel
from tuxemon.entity.sheet import get_combat_sheet
from tuxemon.graphics import scale_surface
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    PIXEL_ROW_GAP,
    PIXEL_SCROLLBAR_COLOR,
    apply_pixel_shadow,
    column_width,
    columns_that_fit,
    draw_pixel_art,
    finish_pixel_menu,
    grid_menu_size,
    pixel_highlight,
    setup_pixel_theme,
    snap,
    uses_arbata,
)
from tuxemon.menu.theme import get_theme
from tuxemon.menu.transitions import PopInClamped
from tuxemon.platform.const import buttons
from tuxemon.ui.menu_options import MenuOptions

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.platform.events import PlayerInput


# NPC combat portraits are 64x64 art, shown at nominal scale.
NPC_PORTRAIT_SIZE = 64

# Space around the carousel's entries inside the frame, in nominal px
# (left, top, right, bottom): room at each side for an arrow, with a gap.
CAROUSEL_MARGIN = (6, 2, 6, 2)
CAROUSEL_ARROW_LEFT = ("..#", ".##", "###", ".##", "..#")
CAROUSEL_ARROW_RIGHT = tuple(row[::-1] for row in CAROUSEL_ARROW_LEFT)


@dataclass
class MenuNpcConfig:
    max_elements: int = 12
    max_height_percentage: float = 0.8
    number_widgets: int = 3
    number_columns: int = 4
    scale_sprite: float = 0.4
    vertical_fill: int = 10


class ChoiceNpc(PygameMenuState):
    """
    Game state with a graphic box and NPCs (images) + labels.

    Where the menu can be pixel perfect, the portraits are shown at nominal
    scale, which is too big for more than a few across the screen. Then the
    NPCs are a one-row carousel: left and right turn it, keeping the
    selected NPC in the middle, and it wraps round at the ends.
    """

    name: ClassVar[str] = "ChoiceNpc"

    def __init__(
        self,
        client: BaseClient,
        menu: MenuOptions,
        escape_key_exits: bool = False,
        config: MenuNpcConfig | None = None,
        **kwargs: Any,
    ) -> None:
        self.config = config or MenuNpcConfig()
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the menu can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)
        self._carousel = False

        if self.pixel_perfect:
            self._init_carousel(client, menu, **kwargs)
        else:
            self._init_grid(client, menu, **kwargs)

        self.escape_key_exits = escape_key_exits

    def _init_grid(
        self, client: BaseClient, menu: MenuOptions, **kwargs: Any
    ) -> None:
        """Lay the NPCs out in rows of columns."""
        columns = self.config.number_columns
        rows = math.ceil(len(menu.options) / columns) * (
            self.config.number_widgets
        )

        super().__init__(
            client=client,
            columns=columns,
            rows=rows,
            transition=PopInClamped(
                max_height_percentage=self.config.max_height_percentage
            ),
            **kwargs,
        )

        theme = get_theme(self.client.context.scaling).copy()
        if len(menu.options) > self.config.max_elements:
            theme.scrollarea_position = POSITION_EAST
        self._menu_config["theme"] = theme

        # pygame_menu fills each column before the next, so add the options
        # column by column to have them read left to right, row by row.
        options = menu.get_menu()
        per_column = math.ceil(len(options) / columns)
        for column in range(columns):
            in_column = options[column::columns]
            for option in in_column:
                self.add_npc_menu_item(
                    option.display_text, option.key, option.action
                )
            # Fill a short column's empty slots, so the next column's
            # options don't spill into it.
            for _ in range(
                (per_column - len(in_column)) * self.config.number_widgets
            ):
                self.menu.add.none_widget()

    def _init_carousel(
        self, client: BaseClient, menu: MenuOptions, **kwargs: Any
    ) -> None:
        """Lay the NPCs out as a pixel-perfect, one-row carousel."""
        locale = client.config.locale
        scale = self.scale
        self._options = list(menu.get_menu())
        names = [
            self._display_name(o.display_text, o.key) for o in self._options
        ]

        # As many slots as fit; an odd number, so one is in the middle.
        count = len(self._options)
        slots = columns_that_fit(
            locale,
            names,
            NPC_PORTRAIT_SIZE,
            count,
            margin=CAROUSEL_MARGIN,
            scrollbar=False,
        )
        if slots < count and slots % 2 == 0:
            slots -= 1
        self._slots = slots
        self._carousel = count > slots
        self._centre = 0
        self._portraits: dict[str, BaseImage] = {}
        self._centre_image: Widget | None = None

        # Every slot as wide as the widest name, so the layout (and the
        # menu's size) stays put as the carousel turns.
        column = column_width(locale, names, NPC_PORTRAIT_SIZE)
        transition = PopInClamped(
            max_height_percentage=self.config.max_height_percentage,
            grid=scale,
            margin=CAROUSEL_MARGIN,
        )
        super().__init__(
            client=client,
            columns=slots,
            rows=self.config.number_widgets,
            transition=transition,
            menu_kwargs={"column_min_width": [column * scale] * slots},
            **kwargs,
        )

        theme = get_theme(self.client.context.scaling).copy()
        setup_pixel_theme(theme, locale, self.font_type, scale)
        theme.widget_margin = (0, 0)
        self._menu_config["theme"] = theme

        self._build_carousel()
        finish_pixel_menu(self.menu, scale, CAROUSEL_MARGIN)

        m_left, _m_top, m_right, _m_bottom = CAROUSEL_MARGIN
        _width, height = grid_menu_size(self.menu, scale, CAROUSEL_MARGIN)
        transition.set_size(
            (slots * column + m_left + m_right) * scale, height
        )

    def _window(self) -> list[int]:
        """The options in the carousel's slots, left to right."""
        count = len(self._options)
        if not self._carousel:
            return list(range(count))
        half = self._slots // 2
        return [(self._centre + d) % count for d in range(-half, half + 1)]

    def _build_carousel(self) -> None:
        """Fill the carousel's slots, centred on the selected option."""
        self.menu.clear()
        centre_button = None
        for index in self._window():
            option = self._options[index]
            image, button = self.add_npc_menu_item(
                option.display_text, option.key, option.action
            )
            if index == self._centre:
                centre_button = button
                self._centre_image = image
        apply_pixel_shadow(self.menu.get_widgets(), self.scale)
        if self._carousel and centre_button is not None:
            self.menu.select_widget(centre_button)

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        if self._carousel and event.button in (buttons.LEFT, buttons.RIGHT):
            handler = self._input_handler
            if self.open and handler._is_press(event, handler.REPEAT_DELAY):
                step = -1 if event.button == buttons.LEFT else 1
                self._centre = (self._centre + step) % len(self._options)
                self._build_carousel()
                self.menu.get_sound().play_widget_selection()
            return None
        return super().process_event(event)

    def draw(self, surface: Surface) -> None:
        super().draw(surface)
        if self._carousel and self.open and self._centre_image is not None:
            self._draw_arrows(surface)

    def _draw_arrows(self, surface: Surface) -> None:
        """Draw arrows at each side, level with the middle portrait."""
        assert self._centre_image is not None
        s = self.scale
        x, _y = self.menu.get_position()
        width = self.menu.get_width()
        portrait = self._centre_image.get_rect(to_real_position=True)
        rows = len(CAROUSEL_ARROW_LEFT)
        top = snap(portrait.centery - rows * s // 2, s)
        cols = len(CAROUSEL_ARROW_LEFT[0])
        # 1 nominal px in from each side of the menu.
        left = (x + s, top)
        right = (x + width - (1 + cols) * s, top)
        for art, position in (
            (CAROUSEL_ARROW_LEFT, left),
            (CAROUSEL_ARROW_RIGHT, right),
        ):
            draw_pixel_art(surface, art, position, s, PIXEL_SCROLLBAR_COLOR)

    @staticmethod
    def _display_name(name: str, slug: str) -> str:
        # replace slug not translated
        return "???" if name == slug else name

    def _portrait(self, slug: str, surface: Surface) -> BaseImage:
        """The NPC's portrait at nominal scale (cached: the carousel reuses
        it each time it turns)."""
        if slug not in self._portraits:
            # One art px per nominal px; anything smaller can't be on the
            # grid.
            scaled = scale_surface(surface, self.scale)
            self._portraits[slug] = self._create_image_from_surface(scaled)
        return self._portraits[slug].copy()

    def add_npc_menu_item(
        self,
        name: str,
        slug: str,
        callback: Callable[[], None],
    ) -> tuple[Widget, Widget]:
        npc = NpcModel.lookup(slug, db)
        sheet = get_combat_sheet(npc.template)
        surface = sheet.front()
        if self.pixel_perfect:
            new_image = self._portrait(slug, surface)
        else:
            scaled = scale_surface(
                surface, self.factor * self.config.scale_sprite
            )
            new_image = self._create_image_from_surface(scaled)
        image = self.menu.add.image(new_image, align=ALIGN_CENTER)
        name = self._display_name(name, slug)
        if self.pixel_perfect:
            button = self.menu.add.button(
                name,
                callback,
                # Arbata has one (pixel) size, set by the theme.
                font_size=self.font_type.arbata,
                align=ALIGN_CENTER,
                selection_effect=pixel_highlight(self.scale),
            )
            # A fill's height is split into fractions of a nominal pixel.
            self.menu.add.vertical_margin(self.scale * PIXEL_ROW_GAP)
        else:
            button = self.menu.add.button(
                name,
                callback,
                font_size=self.font_type.smaller,
                align=ALIGN_CENTER,
                selection_effect=HighlightSelection(),
            )
            self.menu.add.vertical_fill(self.config.vertical_fill)
        return image, button
