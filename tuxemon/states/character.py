# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu

from tuxemon import formula
from tuxemon.database.runtime import db
from tuxemon.db import MonsterModel
from tuxemon.entity.npc import NPC
from tuxemon.graphics import scale_surface
from tuxemon.locale.locale import T
from tuxemon.menu.formatter import CurrencyFormatter
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_text import add_arbata_label, underline_arbata_label
from tuxemon.platform.const import buttons
from tuxemon.platform.const.graphics import BG_PLAYER1, BG_PLAYER2
from tuxemon.platform.const.sizes import U_KM, U_MI
from tuxemon.tools import format_playtime
from tuxemon.tuxepedia.reporter import TuxepediaReporter

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.platform.events import PlayerInput


class CharacterState(PygameMenuState):
    """
    This state is responsible for the character menu.

    By clicking right, it gives access to the Party Menu.

    Shows details of the character (e.g. monster captured, seen,
    battles, wallet, etc.).
    """

    name: ClassVar[str] = "CharacterState"

    def add_menu_items(
        self,
        menu: Menu,
    ) -> None:
        orig_w = menu._width
        orig_h = menu._height

        def fxw(nominal_px: float) -> int:
            return round(orig_w * nominal_px / 256)

        def fxh(nominal_px: float) -> int:
            return round(orig_h * nominal_px / 144)

        name = (
            T.translate(self.char.slug)
            if self.char.name == ""
            else self.char.name
        )

        # tuxepedia data
        filters = list(self.cache.values())
        reporter = TuxepediaReporter(self.char.tuxepedia.data)
        completeness = reporter.get_completeness_report(len(filters))
        percentage = round(completeness["registered_percent"] * 100, 1)
        seen = self.char.tuxepedia.get_seen_count()
        caught = self.char.tuxepedia.get_caught_count()

        if self.char.tuxepedia.data.entries:
            _msg_progress = {"value": str(percentage)}
            _msg_seen = {"param": str(seen + caught), "all": str(len(filters))}
            _msg_caught = {"param": str(caught), "all": str(len(filters))}
        else:
            _msg_progress = {"value": "-"}
            _msg_seen = {"param": "-", "all": "-"}
            _msg_caught = {"param": "-", "all": "-"}

        msg_progress = T.format("tuxepedia_progress", _msg_progress)
        msg_seen = T.format("tuxepedia_data_seen", _msg_seen)
        msg_caught = T.format("tuxepedia_data_caught", _msg_caught)

        play_time = format_playtime(self.char.session._total_playtime)
        msg_begin = f"{T.translate('player_total_playtime')}: {play_time}"

        if self.char.battle_handler.get_battles():
            summary = self.char.battle_handler.get_battle_outcome_summary()
            tot, won, lost, draw = (
                summary["total"],
                summary["won"],
                summary["lost"],
                summary["draw"],
            )

            _msg_battles = {
                "tot": str(tot),
                "won": str(won),
                "draw": str(draw),
                "lost": str(lost),
            }
            msg_battles = T.format("player_battles", _msg_battles)
        else:
            msg_battles = ""
        # steps
        steps = self.char.steps
        unit = self.client.config.unit_measure
        if unit == "metric":
            walked = formula.convert_km(steps)
            unit_walked = U_KM
        else:
            walked = formula.convert_mi(steps)
            unit_walked = U_MI
        _msg_walked = {"distance": str(walked), "unit": unit_walked}
        msg_walked = T.format("player_walked", _msg_walked)
        # Everything is placed in nominal pixels. Each line has a fixed slot,
        # so the list doesn't move when a line is empty.
        menu._auto_centering = False
        # Text starts 6 nominal px right of the portrait panel (x=55-118).
        text_x = 124

        def add_line(title: str, label_id: str, caps_top: int) -> Any:
            return add_arbata_label(
                self, menu, title, text_x, caps_top, label_id=label_id
            )

        # % tuxepedia, level with the top of the portrait panel
        add_line(msg_progress, "progress", 16)
        # name, underlined 1 nominal px below the capitals
        name_label = add_line(name.upper(), "name", 28)
        underline_arbata_label(self, name_label, name.upper())
        # The rest are 10 nominal px apart, as in the bag and journal.
        money = CurrencyFormatter()
        amount = self.char.money_controller.money_manager.get_money()
        add_line(
            f"{T.translate('wallet')}: {money.format(amount)}", "money", 44
        )
        add_line(msg_seen, "seen", 54)
        add_line(msg_caught, "caught", 64)
        add_line(msg_begin, "begin", 74)
        add_line(msg_walked if steps > 0.0 else "", "walked", 84)
        add_line(msg_battles, "battle", 94)
        # image: no padding, so the 64 px sprite sits exactly on its 64 px
        # panel
        surface = self.char.combat_sheet.front()
        scaled = scale_surface(surface, self.factor)
        new_image = self._create_image_from_surface(scaled)
        image_widget = menu.add.image(image_path=new_image.copy(), padding=0)
        image_widget.set_float(origin_position=True)
        image_widget.translate(fxw(55), fxh(14))

    def __init__(
        self,
        client: BaseClient,
        character: NPC,
        **kwargs: Any,
    ) -> None:
        MonsterModel.load_cache(db)
        self.cache = MonsterModel.get_cache()

        width, height = client.context.resolution
        self.char = character

        bg = (
            BG_PLAYER2
            if self.char.monsters and self.char.is_player
            else BG_PLAYER1
        )

        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(bg)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        # Arbata is drawn at its pixel size, so it needs no shadow and no
        # anti-aliasing.
        theme.widget_font_shadow = False
        theme.widget_font_antialias = False
        self._menu_config["theme"] = theme

        self.add_menu_items(self.menu)
        self.reset_theme()

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        if (
            event.button == buttons.RIGHT
            and event.pressed
            and self.char.monsters
        ):
            self.client.replace_state("PartyState", party=self.char.party)
        if (
            event.button in (buttons.BACK, buttons.B, buttons.A)
            and event.pressed
        ):
            self.client.pop_state()
        return None
