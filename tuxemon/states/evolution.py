# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import types
from typing import TYPE_CHECKING, Any, ClassVar

from pygame.font import Font
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu
from pygame_menu.utils import make_surface

from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    ARBATA_COMPACT_MARGIN,
    ARBATA_COMPACT_UNDERLINE_ROW,
    ARBATA_POPUP_MARGIN,
    add_pixel_underline,
    arbata_font,
    finish_pixel_menu,
    pixel_background,
    pixel_shadow_renderer,
    setup_pixel_theme,
    uses_arbata,
    wrap_text,
)
from tuxemon.monster.stats import compare_stats
from tuxemon.platform.const.graphics import BG_MISSIONS
from tuxemon.states.level_up import _STAT_DISPLAY_ORDER

# Extra space, in nominal px, under the heading and above the question.
_GAP = 4

# Space between the two columns of stats, in nominal px.
_COLUMN_GAP = 8

# Stats are shown in two columns, this many to a column, so the whole
# prompt fits on the screen.
_STAT_ROWS = 3

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.monster.monster import Monster


class EvolutionState(PygameMenuState):
    """
    State that handles the evolution confirmation UI and decision.
    """

    name: ClassVar[str] = "EvolutionState"

    def __init__(
        self,
        client: BaseClient,
        monster: Monster,
        target: Monster,
        character: NPC,
        is_devolution: bool = False,
        **kwargs: Any,
    ) -> None:
        self.monster = monster
        self.target = target
        self.char = character
        self.is_devolution = is_devolution

        width, height = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        self.locale = client.config.locale
        # Arbata is drawn at its pixel size, so the menu can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(self.locale)

        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(BG_MISSIONS)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        if self.pixel_perfect:
            setup_pixel_theme(theme, self.locale, self.font_type, self.scale)
            theme.background_color = pixel_background(BG_MISSIONS, self.scale)
        self._menu_config["theme"] = theme
        if self.pixel_perfect:
            self._build_pixel_menu(self.menu, width)
        else:
            self._build_menu(self.menu)
        self.reset_theme()

    def _names(self) -> tuple[str, str]:
        """The species names (not nicknames) before and after the change."""
        return (
            T.translate(self.monster.slug).upper(),
            T.translate(self.target.slug).upper(),
        )

    def _texts(self) -> tuple[str, str]:
        """The heading and the question."""
        old_name, new_name = self._names()
        msg_key = (
            "devolution_confirmation"
            if self.is_devolution
            else "evolution_confirmation"
        )
        ask_key = (
            "allow_devolution" if self.is_devolution else "allow_evolution"
        )
        heading = T.format(
            msg_key, {"name": old_name, "target": new_name, "evolve": new_name}
        )
        return heading, T.translate(ask_key)

    def _build_pixel_menu(self, menu: Menu, width: int) -> None:
        scale = self.scale
        heading, question = self._texts()
        gap = scale * (ARBATA_COMPACT_MARGIN + _GAP)

        # Long names (or languages) can make the heading wider than the
        # screen, so it may take more than one line.
        font_size = menu.get_theme().widget_font_size
        lines = wrap_text(
            heading,
            arbata_font(self.locale),
            font_size,
            width - 2 * (ARBATA_POPUP_MARGIN[0] + 4) * scale,
        )
        headings: list[Any] = [menu.add.label(line) for line in lines]
        headings[-1].set_margin(0, gap)

        stat_changes = compare_stats(
            self.monster.base_stats, self.target.base_stats
        )
        texts = []
        for stat_name in _STAT_DISPLAY_ORDER:
            if stat_name not in stat_changes:
                continue
            old, new, delta = stat_changes[stat_name]
            sign = "+" if delta > 0 else ""
            label = T.translate(stat_name).upper()
            texts.append(f"{label}: {old} → {new} ({sign}{delta})")
        # Two columns, unless they'd be wider than the screen; then one,
        # and the menu scrolls.
        font = Font(arbata_font(self.locale), font_size)
        left, right = texts[:_STAT_ROWS], texts[_STAT_ROWS:]
        two_wide = (
            max((font.size(t)[0] for t in left), default=0)
            + max((font.size(t)[0] for t in right), default=0)
            + (_COLUMN_GAP + 2 * 4 + 2) * scale
        )
        if two_wide > width - 2 * ARBATA_POPUP_MARGIN[0] * scale:
            left, right = texts, []
        rows: list[Any] = []
        for i, text in enumerate(left):
            row: Any = menu.add.label(text)
            rows.append((row, text, right[i] if i < len(right) else ""))
        if rows:
            rows[-1][0].set_margin(0, gap)

        menu.add.label(question)
        menu.add.button(title=T.translate("yes").upper(), action=self._confirm)
        menu.add.button(title=T.translate("no").upper(), action=self._deny)

        finish_pixel_menu(menu, scale)
        if right:
            self._columns(rows)
        for line in headings:
            add_pixel_underline(line, scale, ARBATA_COMPACT_UNDERLINE_ROW)

    def _columns(self, rows: list[tuple[Any, str, str]]) -> None:
        """Draw the stat rows as two columns, each lined up on the left.

        Every row is drawn the same width, so that, centred, the rows'
        columns line up with each other.
        """
        if not rows:
            return
        scale = self.scale
        render = pixel_shadow_renderer(scale)
        label = rows[0][0]
        color = label.get_font_color_status()
        lefts = [render(label, left, color) for _, left, _ in rows]
        rights = [render(label, right, color) for _, _, right in rows if right]
        column = max(s.get_width() for s in lefts) + _COLUMN_GAP * scale
        width = column + max((s.get_width() for s in rights), default=0)
        height = lefts[0].get_height()

        for widget, left, right in rows:

            def draw(
                widget: Any,
                string: str,
                color: Any,
                left: str = left,
                right: str = right,
            ) -> Any:
                surface = make_surface(width, height, alpha=True)
                surface.blit(render(widget, left, color), (0, 0))
                if right:
                    surface.blit(render(widget, right, color), (column, 0))
                return surface

            widget._render_string = types.MethodType(draw, widget)
            widget._force_render()
        self.menu.render()

    def _build_menu(self, menu: Menu) -> None:
        heading, question = self._texts()

        stat_changes = compare_stats(
            self.monster.base_stats, self.target.base_stats
        )

        menu.add.label(title=heading, font_size=self.font_type.small)

        menu.add.vertical_margin(10)

        for stat_name, (old, new, delta) in stat_changes.items():
            sign = "+" if delta > 0 else ""
            text = f"{stat_name.upper()}: {old} → {new} ({sign}{delta})"
            menu.add.label(text, font_size=self.font_type.small)

        menu.add.vertical_margin(10)
        menu.add.label(title=question, font_size=self.font_type.small)
        menu.add.vertical_margin(10)

        menu.add.button(
            title=T.translate("yes").upper(),
            action=self._confirm,
            font_size=self.font_type.small,
        )
        menu.add.button(
            title=T.translate("no").upper(),
            action=self._deny,
            font_size=self.font_type.small,
        )

    def _confirm(self) -> None:
        """Player accepted the change."""
        if not self.is_devolution:
            registry = self.char.evolution_registry
            self.monster.evolution_handler.confirm_pending_evolution(
                registry, self.target.slug
            )

        is_new_entry = not self.char.tuxepedia.is_caught(self.target.slug)
        self.monster.evolution_handler.evolve_monster(self.target)
        self.monster.waiting_to_evolve = False
        self.monster.evolution_level_start = None

        self.client.pop_state()
        self.client.push_state(
            "EvolutionTransition",
            original=self.monster.slug,
            evolved=self.target.slug,
            is_devolution=self.is_devolution,
            character=self.char if is_new_entry else None,
            techniques=self.target.moves.pop_unannounced(),
        )

    def _deny(self) -> None:
        """Player refused the change."""
        if not self.is_devolution:
            registry = self.char.evolution_registry
            registry.log_missed(
                self.monster.instance_id, self.target.slug, self.monster.level
            )
            registry.clear_pending_slug(
                self.monster.instance_id, self.target.slug
            )

        self.monster.waiting_to_evolve = False
        self.monster.evolution_level_start = None
        self.client.pop_state()
