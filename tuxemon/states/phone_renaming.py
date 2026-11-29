# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu
from pygame_menu.themes import Theme

from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    APP_MARGIN,
    ARBATA_COMPACT_MARGIN,
    add_pixel_title,
    apply_pixel_shadow,
    finish_pixel_menu,
    setup_pixel_app,
    uses_arbata,
)
from tuxemon.platform.const.graphics import BG_PHONE_RENAMING
from tuxemon.platform.const.sizes import PLAYER_NAME_LIMIT

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.monster.monster import Monster

# Extra space between entries, in nominal px, with Arbata.
_GAP = 4


class NuPhoneRenaming(PygameMenuState):
    name: ClassVar[str] = "NuPhoneRenaming"

    def add_menu_items(self, menu: Menu) -> None:
        def rename_callback(new_name: str, monster: Monster) -> None:
            monster.name = new_name
            self.menu.clear()
            # The entries take their style from the menu's theme, which
            # reset_theme() changed once they were first added.
            self.menu._theme = self._make_theme()
            self.add_menu_items(self.menu)
            if self.pixel_perfect:
                apply_pixel_shadow(self.menu.get_widgets(), self.scale)
            self.reset_theme()

        def rename(monster: Monster) -> None:
            self.client.push_state(
                "InputMenu",
                prompt=T.translate("input_monster_name"),
                callback=partial(rename_callback, monster=monster),
                escape_key_exits=False,
                initial=monster.name,
                char_limit=PLAYER_NAME_LIMIT,
            )

        monsters = self.char.party.monsters
        for monster in monsters:
            renaming = T.translate("renaming")
            if self.pixel_perfect:
                # Arbata has one (pixel) size, set by the theme.
                menu.add.button(
                    title=f"{renaming}: {monster.name}",
                    action=partial(rename, monster),
                    margin=(0, self.scale * (ARBATA_COMPACT_MARGIN + _GAP)),
                )
                continue
            menu.add.button(
                title=f"{renaming}: {monster.name}",
                action=partial(rename, monster),
                font_size=self.font_type.medium,
            )
            menu.add.vertical_margin(25)

        if self.pixel_perfect:
            add_pixel_title(menu, T.translate("app_renaming"), self.scale)
        else:
            menu.set_title(T.translate("app_renaming")).center_content()

    def _make_theme(self) -> Theme:
        theme = self._setup_theme(BG_PHONE_RENAMING)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        theme.title = True
        if self.pixel_perfect:
            setup_pixel_app(
                theme,
                BG_PHONE_RENAMING,
                self.client.config.locale,
                self.font_type,
                self.scale,
            )
        return theme

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        self.char = character
        width, height = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        # Arbata is drawn at its pixel size, so the app can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(client.config.locale)

        super().__init__(client=client, height=height, width=width, **kwargs)

        self._menu_config["theme"] = self._make_theme()

        self.add_menu_items(self.menu)
        if self.pixel_perfect:
            finish_pixel_menu(self.menu, self.scale, APP_MARGIN)
        self.reset_theme()
