# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.widgets.selection.highlight import HighlightSelection

from tuxemon.database.runtime import db
from tuxemon.db import NpcModel
from tuxemon.entity.sheet import get_combat_sheet
from tuxemon.graphics import scale_surface
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    PIXEL_HIGHLIGHT_MARGIN,
    PIXEL_ROW_GAP,
    columns_that_fit,
    finish_pixel_menu,
    pixel_highlight,
    setup_pixel_theme,
    uses_arbata,
)
from tuxemon.menu.theme import get_theme
from tuxemon.menu.transitions import PopInClamped
from tuxemon.ui.menu_options import MenuOptions

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient


# NPC combat portraits are 64x64 art, shown at nominal scale.
NPC_PORTRAIT_SIZE = 64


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

        columns = self.config.number_columns
        if self.pixel_perfect:
            # Portraits at nominal scale are big: use only as many columns
            # as fit across the screen.
            names = [
                "???"
                if option.display_text == option.key
                else option.display_text
                for option in menu.get_menu()
            ]
            columns = columns_that_fit(
                locale, names, NPC_PORTRAIT_SIZE, columns
            )

        rows = math.ceil(len(menu.options) / columns) * (
            self.config.number_widgets
        )

        super().__init__(
            client=client,
            columns=columns,
            rows=rows,
            transition=PopInClamped(
                max_height_percentage=self.config.max_height_percentage,
                grid=self.scale if self.pixel_perfect else None,
                margin=PIXEL_HIGHLIGHT_MARGIN,
            ),
            **kwargs,
        )

        theme = get_theme(self.client.context.scaling).copy()
        if self.pixel_perfect:
            setup_pixel_theme(theme, locale, self.font_type, self.scale)
            theme.widget_margin = (0, 0)

        # At nominal scale, more than one row may not fit, so let it scroll.
        if self.pixel_perfect or len(menu.options) > self.config.max_elements:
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

        if self.pixel_perfect:
            finish_pixel_menu(self.menu, self.scale, PIXEL_HIGHLIGHT_MARGIN)

        self.escape_key_exits = escape_key_exits

    def add_npc_menu_item(
        self,
        name: str,
        slug: str,
        callback: Callable[[], None],
    ) -> None:
        npc = NpcModel.lookup(slug, db)
        sheet = get_combat_sheet(npc.template)
        surface = sheet.front()
        if self.pixel_perfect:
            # One art px per nominal px; anything smaller can't be on the
            # grid.
            scaled = scale_surface(surface, self.scale)
        else:
            scaled = scale_surface(
                surface, self.factor * self.config.scale_sprite
            )
        new_image = self._create_image_from_surface(scaled)
        self.menu.add.image(new_image, align=ALIGN_CENTER)
        # replace slug not translated
        if name == slug:
            name = "???"
        if self.pixel_perfect:
            self.menu.add.button(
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
            self.menu.add.button(
                name,
                callback,
                font_size=self.font_type.smaller,
                align=ALIGN_CENTER,
                selection_effect=HighlightSelection(),
            )
            self.menu.add.vertical_fill(self.config.vertical_fill)
