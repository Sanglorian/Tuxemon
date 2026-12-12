# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER
from pygame_menu.menu import Menu

from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    ARBATA_POPUP_MARGIN,
    finish_pixel_menu,
    fit_popup,
    pixel_background,
    setup_pixel_theme,
    uses_arbata,
)
from tuxemon.platform.const.graphics import BG_MISSIONS

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.session import Session


class ShopChoiceState(PygameMenuState):
    """
    Minimal state for choosing between Buy / Sell.
    """

    name: ClassVar[str] = "ShopChoiceState"

    def __init__(
        self,
        client: BaseClient,
        session: Session,
        npc: NPC,
        mode: str,
        **kwargs: Any,
    ) -> None:
        self.session = session
        self.npc = npc
        self.mode = mode

        if npc.economy is None:
            return

        self.economy = npc.economy

        width, height = client.context.resolution
        scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the menu can sit on the
        # nominal pixel grid; other locales' fonts can't.
        pixel_perfect = uses_arbata(locale)

        super().__init__(
            client=client,
            height=int(height * 0.4),
            width=int(width * 0.4),
            **kwargs,
        )

        theme = self._setup_theme(BG_MISSIONS)
        theme.widget_alignment = ALIGN_CENTER
        if pixel_perfect:
            setup_pixel_theme(theme, locale, self.font_type, scale)
            theme.background_color = pixel_background(BG_MISSIONS, scale)
        self._menu_config["theme"] = theme
        self._build_menu(self.menu)
        if pixel_perfect:
            finish_pixel_menu(self.menu, scale, ARBATA_POPUP_MARGIN)
            # Sized to the entries, like the other choice popups.
            fit_popup(self.menu, scale, (width, height))
        self.reset_theme()

    def _build_menu(self, menu: Menu) -> None:
        if self.mode == "item":
            can_sell = bool(self.session.player.items)
        else:
            can_sell = bool(self.session.player.monsters)

        menu.add.button(T.translate("buy").upper(), action=self._buy)

        if can_sell:
            menu.add.button(T.translate("sell").upper(), action=self._sell)

    def _buy(self) -> None:
        if self.mode == "item":
            self.session.client.push_state(
                "ShopItemBuyMenuState",
                buyer=self.session.player,
                seller=self.npc,
                economy=self.economy,
            )
        else:
            self.session.client.push_state(
                "ShopMonsterBuyMenuState",
                buyer=self.session.player,
                seller=self.npc,
                economy=self.economy,
            )

    def _sell(self) -> None:
        if self.mode == "item":
            self.session.client.push_state(
                "ShopItemSellMenuState",
                buyer=self.npc,
                seller=self.session.player,
                economy=self.economy,
            )
        else:
            self.session.client.push_state(
                "ShopMonsterSellMenuState",
                buyer=self.npc,
                seller=self.session.player,
                economy=self.economy,
            )
