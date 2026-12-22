# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu

from tuxemon.locale.locale import T
from tuxemon.menu.interface import MenuItem
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    ARBATA_COMPACT_UNDERLINE_ROW,
    ARBATA_POPUP_MARGIN,
    add_pixel_underline,
    finish_pixel_menu,
    fit_popup,
    pixel_background,
    setup_pixel_theme,
    uses_arbata,
)
from tuxemon.platform.const.graphics import BG_MISSIONS
from tuxemon.states.monster_menu import MonsterMenuState

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.monster.monster import Monster


class DaycareState(PygameMenuState):
    """
    Menu showing the status of the daycare:
    - Parents stored
    - Training EXP gained (combined)
    - Cost accumulated (combined)
    - EXP/cost per step (per monster + combined)
    - Breeding progress
    - newborn readiness
    - Buttons for Add / Withdraw / Collect newborn
    """

    name: ClassVar[str] = "DaycareState"

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        self.character = character
        self.daycare = character.daycare

        screen_size = client.context.resolution
        width = int(0.8 * screen_size[0])
        height = int(0.8 * screen_size[1])
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the menu can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)

        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(BG_MISSIONS)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        if self.pixel_perfect:
            setup_pixel_theme(theme, locale, self.font_type, self.scale)
            theme.background_color = pixel_background(BG_MISSIONS, self.scale)
        self._menu_config["theme"] = theme

        self._headings: list[Any] = []
        self.initialize_items(self.menu)
        if self.pixel_perfect:
            finish_pixel_menu(self.menu, self.scale, ARBATA_POPUP_MARGIN)
            # As wide as the entries, as tall as before (it scrolls).
            fit_popup(
                self.menu, self.scale, screen_size, max_size=(width, height)
            )
            # The old fonts set the headings apart by size; Arbata has
            # one size, so they're underlined instead.
            for heading in self._headings:
                add_pixel_underline(
                    heading, self.scale, ARBATA_COMPACT_UNDERLINE_ROW
                )
        self.reset_theme()

    def add_parent(self) -> None:
        menu = self.client.push_state(
            MonsterMenuState(
                client=self.client,
                monsters=self.character.party.monsters,
                on_selection=self._add_parent_callback,
                is_valid_entry=self._can_be_left,
            )
        )
        menu.escape_key_exits = False

    def _can_be_left(self, monster: Monster | None) -> bool:
        """Whether someone who can fight stays behind, as with the kennel."""
        if monster is None:
            return False
        return any(
            not other.is_fainted
            for other in self.character.party.monsters
            if other is not monster
        )

    def _add_parent_callback(self, item: MenuItem[Monster | None]) -> None:
        monster = item.game_object if item else None

        if monster:
            self.daycare.add_parent(monster)

        self.client.pop_state()
        self.client.replace_state("DaycareState", character=self.character)

    def withdraw_all(self) -> None:
        if self.daycare.ready():
            newborn = self.daycare.produce_newborn()
            self.character.party.add_monster(newborn)
        self.daycare.withdraw_parents()
        self.client.pop_state()

    def collect_newborn(self) -> None:
        newborn = self.daycare.produce_newborn()
        self.character.party.add_monster(newborn)
        self.client.pop_state()

    def _font(self, size: int) -> dict[str, Any]:
        """Font kwargs for an entry: Arbata has one size, set by the theme."""
        return {} if self.pixel_perfect else {"font_size": size}

    def _space(self, menu: Menu, height: int) -> None:
        """Space between sections: ``height`` screen px, or (with Arbata)
        a few whole nominal px."""
        if self.pixel_perfect:
            # Lines are 14 nominal px apart; half a line between sections.
            menu.add.vertical_margin(self.scale * (7 if height > 10 else 4))
        else:
            menu.add.vertical_margin(height)

    def _heading(self, menu: Menu, title: str) -> None:
        """A selectable section heading (so the cursor scrolls to it)."""
        label = menu.add.label(
            title, selectable=True, **self._font(self.font_type.small)
        )
        self._headings.append(label)

    def initialize_items(self, menu: Menu) -> None:
        dc = self.daycare
        parents = dc.parents

        # Summary
        self._heading(menu, T.translate("menu_daycare_summary"))
        self._space(menu, 10)

        # Parent count
        parent_count = len(parents)
        max_count = dc.MAX_PARENTS

        self._heading(
            menu,
            f"{T.translate('menu_daycare_parents')} ({parent_count}/{max_count})",
        )

        if not parents:
            menu.add.label(
                T.translate("menu_daycare_empty"),
                **self._font(self.font_type.smaller),
            )
        else:
            for m in parents:
                menu.add.label(
                    f"• {m.name} (Lv {m.level}, {m.gender_symbol})",
                    **self._font(self.font_type.smaller),
                )

        self._space(menu, 10)

        # Mode
        if len(parents) == 1:
            mode = T.translate("menu_daycare_mode_training")
        elif len(parents) == 2:
            if dc._gender_pair_ok(parents[0], parents[1]):
                mode = T.translate("menu_daycare_mode_breeding")
            else:
                mode = T.translate("menu_daycare_mode_incompatible")
        else:
            mode = T.translate("menu_daycare_mode_empty")

        menu.add.label(
            f"{T.translate('menu_daycare_mode')}: {mode}",
            **self._font(self.font_type.smaller),
        )

        self._space(menu, 10)

        # Training section
        self._heading(menu, T.translate("menu_daycare_training"))

        exp_total = dc.last_training_exp
        cost_total = dc.last_training_cost

        exp_rate = dc.training_exp_rate
        cost_rate = dc.training_cost_rate

        # Determine training count
        if len(parents) == 1:
            training_count = 1
        elif len(parents) == 2 and not dc._gender_pair_ok(
            parents[0], parents[1]
        ):
            training_count = 2
        else:
            training_count = 0

        effective_exp_rate = exp_rate * training_count
        effective_cost_rate = cost_rate * training_count

        # Totals
        menu.add.label(
            f"{T.translate('menu_daycare_exp_total')}: {exp_total}",
            **self._font(self.font_type.smaller),
        )
        menu.add.label(
            f"{T.translate('menu_daycare_cost_total')}: {cost_total}",
            **self._font(self.font_type.smaller),
        )

        # Per-step
        menu.add.label(
            f"{T.translate('menu_daycare_exp_per_step')}: {exp_rate} × {training_count}",
            **self._font(self.font_type.smaller),
        )
        menu.add.label(
            f"{T.translate('menu_daycare_cost_per_step')}: {cost_rate} × {training_count}",
            **self._font(self.font_type.smaller),
        )

        # Combined per-step
        menu.add.label(
            f"{T.translate('menu_daycare_exp_per_step_total')}: {effective_exp_rate}",
            **self._font(self.font_type.smaller),
        )
        menu.add.label(
            f"{T.translate('menu_daycare_cost_per_step_total')}: {effective_cost_rate}",
            **self._font(self.font_type.smaller),
        )

        # Training status
        if training_count == 1:
            menu.add.label(
                T.translate("menu_daycare_training_active_single"),
                **self._font(self.font_type.smaller),
            )
        elif training_count == 2:
            menu.add.label(
                T.translate("menu_daycare_training_active_double"),
                **self._font(self.font_type.smaller),
            )
        else:
            menu.add.label(
                T.translate("menu_daycare_training_inactive"),
                **self._font(self.font_type.smaller),
            )

        self._space(menu, 10)

        # Breeding section
        self._heading(menu, T.translate("menu_daycare_breeding"))

        if len(parents) == 2 and dc._gender_pair_ok(parents[0], parents[1]):
            halfway = dc.required_steps // 2
            progress = dc.progress_steps

            menu.add.label(
                f"{T.translate('menu_daycare_progress')}: {progress:.0f}/{dc.required_steps}",
                **self._font(self.font_type.smaller),
            )

            if progress >= dc.required_steps:
                menu.add.label(
                    T.translate("menu_daycare_ready"),
                    **self._font(self.font_type.smaller),
                )
            elif progress >= halfway:
                menu.add.label(
                    T.translate("menu_daycare_halfway"),
                    **self._font(self.font_type.smaller),
                )
            else:
                menu.add.label(
                    T.translate("menu_daycare_not_ready"),
                    **self._font(self.font_type.smaller),
                )
        else:
            menu.add.label(
                T.translate("menu_daycare_no_breeding"),
                **self._font(self.font_type.smaller),
            )

        self._space(menu, 20)

        # Add parent
        if parent_count < max_count and any(
            self._can_be_left(m) for m in self.character.party.monsters
        ):
            menu.add.button(
                T.translate("menu_daycare_add"),
                self.add_parent,
                **self._font(self.font_type.small),
            )

        # Collect newborn
        if dc.ready():
            menu.add.button(
                T.translate("menu_daycare_collect"),
                self.collect_newborn,
                **self._font(self.font_type.small),
            )

        # Withdraw
        if parent_count > 0:
            menu.add.button(
                T.translate("menu_daycare_withdraw"),
                self.withdraw_all,
                **self._font(self.font_type.small),
            )

        self._space(menu, 20)

        menu.add.label(
            T.translate("menu_daycare_thanks"),
            selectable=True,
            **self._font(self.font_type.small),
        )
