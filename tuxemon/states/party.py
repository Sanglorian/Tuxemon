# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from pygame import draw
from pygame.rect import Rect
from pygame.surface import Surface
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu

from tuxemon import formula
from tuxemon.entity.party import PartyHandler
from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_text import add_arbata_label, underline_arbata_label
from tuxemon.monster.bond import BondHandler
from tuxemon.monster.monster import Monster
from tuxemon.platform.const import buttons
from tuxemon.platform.const.graphics import (
    BG_PARTY,
    FONT_COLOR,
    WHITE_COLOR,
)
from tuxemon.platform.const.sizes import U_KM, U_MI

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.platform.events import PlayerInput


# The layout, in nominal pixels (the screen is 256 x 144). Every line has a
# fixed slot, so nothing moves when a line is empty.
TEXT_LEFT = 12
LINE_SPACING = 10
# Tops of the capitals of each line.
HEADING_TOP = 10
STATS_TOP = 24
TABLE_HEADING_TOP = 66
TABLE_TOP = 78
# Table columns: names at TEXT_LEFT, then the bond bars (clear of the widest
# species name, 71 px), then distances right-aligned to TRAVELED_RIGHT.
BOND_LEFT = 88
BOND_WIDTH = 64
TRAVELED_RIGHT = 230
# Bond bars are as tall as the capitals: a 1 px outline round a 5 px track.
BOND_HEIGHT = 7
BOND_COLOR = (232, 72, 112)  # pinky red


class PartyState(PygameMenuState):
    """
    This state is responsible for the party menu.

    By clicking left, it gives access to the Character Menu.

    Shows details of the party (e.g. monster travelling distance,
    average level, etc.).
    """

    name: ClassVar[str] = "PartyState"

    def __init__(
        self, client: BaseClient, party: PartyHandler, **kwargs: Any
    ) -> None:
        self.party = party
        self.char = party.owner
        width, height = client.context.resolution
        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(BG_PARTY)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        # Arbata is drawn at its pixel size, so it needs no shadow and no
        # anti-aliasing.
        theme.widget_font_shadow = False
        theme.widget_font_antialias = False
        self._menu_config["theme"] = theme

        # (caps top, bond as a fraction) of each bond bar to draw.
        self.bond_bars: list[tuple[int, float]] = []
        self.initialize_items(self.menu, self.party.monsters)
        self.reset_theme()

    def initialize_items(
        self,
        menu: Menu,
        monsters: list[Monster],
    ) -> None:
        menu._auto_centering = False

        def add_line(title: str, caps_top: int, **kwargs: Any) -> Any:
            return add_arbata_label(
                self, menu, title, TEXT_LEFT, caps_top, **kwargs
            )

        def add_heading(
            title: str, x: int, caps_top: int, **kwargs: Any
        ) -> None:
            label = add_arbata_label(self, menu, title, x, caps_top, **kwargs)
            underline_arbata_label(self, label, title)

        # party summary
        add_heading(T.translate("menu_party"), TEXT_LEFT, HEADING_TOP)
        highest = T.translate("menu_party_level_highest")
        average = T.translate("menu_party_level_average")
        lowest = T.translate("menu_party_level_lowest")
        add_line(f"{highest}: {self.party.level_highest or 0}", STATS_TOP)
        add_line(
            f"{average}: {self.party.level_average or 0}",
            STATS_TOP + LINE_SPACING,
        )
        add_line(
            f"{lowest}: {self.party.level_lowest or 0}",
            STATS_TOP + 2 * LINE_SPACING,
        )
        party_alignment = self.party.alignment
        if party_alignment:
            alignment = T.translate("menu_party_alignment")
            add_line(
                f"{alignment}: {T.translate(party_alignment)}",
                STATS_TOP + 3 * LINE_SPACING,
            )

        # One row per Tuxemon, furthest traveled first: name, bond (once the
        # friendship scroll is found) and distance traveled.
        show_bond = bool(self.char.bag.find_item("friendship_scroll"))
        if show_bond:
            add_heading(T.translate("menu_bond"), BOND_LEFT, TABLE_HEADING_TOP)
        add_heading(
            T.translate("menu_party_traveled_heading"),
            TRAVELED_RIGHT,
            TABLE_HEADING_TOP,
            align_right=True,
        )

        bond_range = BondHandler.MAX_BOND - BondHandler.MIN_BOND
        unit = self.client.config.unit_measure
        by_steps = sorted(monsters, key=lambda x: x.steps, reverse=True)
        for row, monster in enumerate(by_steps):
            caps_top = TABLE_TOP + row * LINE_SPACING
            add_line(monster.name.upper(), caps_top)
            if show_bond:
                bond = monster.bond_handler.bond - BondHandler.MIN_BOND
                self.bond_bars.append((caps_top, bond / bond_range))
            if unit == "metric":
                walked = formula.convert_km(monster.steps)
                unit_walked = U_KM
            else:
                walked = formula.convert_mi(monster.steps)
                unit_walked = U_MI
            add_arbata_label(
                self,
                menu,
                f"{walked} {unit_walked}",
                TRAVELED_RIGHT,
                caps_top,
                align_right=True,
            )

    def draw(self, surface: Surface) -> None:
        super().draw(surface)
        if self.state_controller.is_closed() or not self.menu.is_enabled():
            return
        # pygame_menu's progress bar isn't drawn on the nominal pixel grid,
        # so the bond bars are drawn here.
        scale_int = self.client.context.scaling.scale_int
        px = scale_int(1)
        for caps_top, fraction in self.bond_bars:
            outline = Rect(
                scale_int(BOND_LEFT),
                scale_int(caps_top),
                scale_int(BOND_WIDTH),
                scale_int(BOND_HEIGHT),
            )
            track = outline.inflate(-2 * px, -2 * px)
            fill = track.copy()
            fill.width = px * round((BOND_WIDTH - 2) * fraction)
            draw.rect(surface, FONT_COLOR, outline, width=px)
            surface.fill(WHITE_COLOR, track)
            surface.fill(BOND_COLOR, fill)

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        params = {"character": self.char}
        if event.button == buttons.LEFT and event.pressed:
            self.client.replace_state("CharacterState", **params)
        if (
            event.button in (buttons.BACK, buttons.B, buttons.A)
            and event.pressed
        ):
            self.client.remove_state_by_name("PartyState")
        return None
