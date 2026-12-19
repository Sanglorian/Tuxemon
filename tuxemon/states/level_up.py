# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER
from pygame_menu.menu import Menu

from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    ARBATA_COMPACT_MARGIN,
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

_STAT_DISPLAY_ORDER = ["hp", "armour", "dodge", "melee", "ranged", "speed"]

# Extra space, in nominal px, under the heading and above the OK button.
_GAP = 4

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.monster.monster import Monster

# A monster and its level-up summary: (monster, start, end, diff).
LevelUpSummary = tuple[
    "Monster", int | None, int | None, dict[str, tuple[int, int, int]]
]


class LevelUpSummaryState(PygameMenuState):
    """
    UI state that displays stat changes after a monster gains one or more levels.
    This state is shown after combat or after any XP gain outside combat.
    """

    name: ClassVar[str] = "LevelUpSummaryState"

    def __init__(
        self,
        client: BaseClient,
        monster: Monster,
        start_level: int,
        end_level: int,
        diff: dict[str, tuple[int, int, int]],
        *,
        use_relative_position: bool = False,
        queued: Sequence[LevelUpSummary] = (),
        **kwargs: Any,
    ) -> None:
        self.monster = monster
        self.use_relative_position = use_relative_position
        # Summaries for other monsters, shown one at a time after this one.
        self.queued = list(queued)
        self.start_level = start_level
        self.end_level = end_level
        self.diff = diff

        width, height = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the menu can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)

        super().__init__(
            client=client,
            height=int(height // 1.5),
            width=int(width // 2),
            **kwargs,
        )

        theme = self._setup_theme(BG_MISSIONS)
        theme.widget_alignment = ALIGN_CENTER
        if self.pixel_perfect:
            setup_pixel_theme(theme, locale, self.font_type, self.scale)
            theme.background_color = pixel_background(BG_MISSIONS, self.scale)
        self._menu_config["theme"] = theme
        self._build_menu(self.menu)

        relative_position = (50, 25) if use_relative_position else (50, 50)
        if self.pixel_perfect:
            finish_pixel_menu(self.menu, self.scale, ARBATA_POPUP_MARGIN)
            # Sized to the entries (shadows included), which take more
            # lines than the old fonts did.
            fit_popup(
                self.menu,
                self.scale,
                (width, height),
                relative_position=relative_position,
            )
            add_pixel_underline(
                self.heading, self.scale, ARBATA_COMPACT_UNDERLINE_ROW
            )
        elif use_relative_position:
            self.menu.set_relative_position(*relative_position)

        self.reset_theme()

    def _build_menu(self, menu: Menu) -> None:
        level = f"Lv.{self.start_level} → Lv.{self.end_level}"

        if self.pixel_perfect:
            # Arbata has one size, and its lines are taller than the old
            # small font's, so the name and levels share the heading.
            self.heading: Any = menu.add.label(
                title=f"{self.monster.name.upper()} {level}",
                margin=(0, self.scale * (ARBATA_COMPACT_MARGIN + _GAP)),
            )
        else:
            menu.add.label(
                title=self.monster.name.upper(),
                font_size=self.font_type.medium,
            )

            menu.add.label(
                title=level,
                font_size=self.font_type.small,
            )

            menu.add.vertical_margin(10)

        stats: list[Any] = []
        for stat_name in _STAT_DISPLAY_ORDER:
            if stat_name not in self.diff:
                continue
            old, new, delta = self.diff[stat_name]
            sign = "+" if delta > 0 else ""
            label = T.translate(stat_name).upper()
            text = f"{label}: {old} → {new} ({sign}{delta})"
            if self.pixel_perfect:
                stats.append(menu.add.label(text))
            else:
                menu.add.label(text, font_size=self.font_type.small)

        if self.pixel_perfect:
            if stats:
                gap = self.scale * (ARBATA_COMPACT_MARGIN + _GAP)
                stats[-1].set_margin(0, gap)
            menu.add.button(
                title=T.translate("ok").upper(),
                action=self._confirm,
            )
            return

        menu.add.vertical_margin(10)

        menu.add.button(
            title=T.translate("ok").upper(),
            action=self._confirm,
            font_size=self.font_type.small,
        )

    def _confirm(self) -> None:
        self.client.pop_state()
        if self.queued:
            show_level_up_summaries(
                self.client,
                self.queued,
                use_relative_position=self.use_relative_position,
            )


def show_level_up_summaries(
    client: BaseClient,
    summaries: Sequence[LevelUpSummary],
    *,
    use_relative_position: bool = False,
) -> None:
    """
    Show level-up summaries one after another: the next opens once the
    previous is closed.
    """
    if not summaries:
        return
    (monster, start, end, diff), *rest = summaries
    client.push_state(
        "LevelUpSummaryState",
        monster=monster,
        start_level=start,
        end_level=end,
        diff=diff,
        use_relative_position=use_relative_position,
        queued=rest,
    )
