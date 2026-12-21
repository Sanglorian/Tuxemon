# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, ClassVar

from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST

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
from tuxemon.platform.const import buttons
from tuxemon.platform.const.graphics import BG_MISSIONS

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.platform.events import PlayerInput

# Extra space, in nominal px, under the heading and around the number.
_GAP = 4


class NumberPickerState(PygameMenuState):
    """
    A compact number picker using +/- buttons instead of a long list.
    """

    name: ClassVar[str] = "NumberPickerState"

    def __init__(
        self,
        client: BaseClient,
        min_value: int,
        max_value: int,
        callback: Callable[[int], None],
        *,
        step: int = 1,
        title: str | None = None,
        escape_key_exits: bool | None = None,
        **kwargs: Any,
    ):
        self.min_value = min_value
        self.max_value = max_value
        self.step = step
        self.callback = callback
        self.title = title or T.translate("select_number")
        self.current_value = min_value

        self.screen_size = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the menu can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)

        width, height = self.screen_size
        width = int(0.5 * width)
        height = int(0.5 * height)
        super().__init__(client=client, width=width, height=height, **kwargs)

        theme = self._setup_theme(BG_MISSIONS)
        theme.widget_alignment = ALIGN_CENTER
        theme.scrollarea_position = POSITION_EAST
        theme.title = True
        if self.pixel_perfect:
            setup_pixel_theme(theme, locale, self.font_type, self.scale)
            theme.background_color = pixel_background(BG_MISSIONS, self.scale)
            # pygame_menu's title bar has its own font and isn't on the
            # grid: the title is an underlined heading instead.
            theme.title = False
        self._menu_config["theme"] = theme

        if escape_key_exits is not None:
            self.escape_key_exits = escape_key_exits

        if self.pixel_perfect:
            self._build_pixel_menu()
        else:
            self._build_menu()
        self.reset_theme()

    def _build_pixel_menu(self) -> None:
        """The picker in Arbata, on the nominal pixel grid.

        As in QuantityPickerState, the - and + are drawn either side of
        the number in one label (left and right change it), which keeps
        the row on the grid.
        """
        menu = self.menu
        menu.clear()
        gap = self.scale * (ARBATA_COMPACT_MARGIN + _GAP)
        heading: Any = menu.add.label(self.title, margin=(0, gap))

        # One label per line, without the spaces that start some lines.
        instructions = T.translate("number_picker_instructions")
        lines = [line.strip() for line in instructions.split("\n")]
        for line in lines[:-1]:
            menu.add.label(line)
        menu.add.label(lines[-1], margin=(0, gap))

        # Sized for the widest number it can show, so the popup needn't
        # change size (or move) as the number changes.
        widest = max(
            self.max_value, self.current_value, key=lambda v: len(str(v))
        )
        self.value_label: Any = menu.add.label(self._pixel_value_text(widest))

        finish_pixel_menu(menu, self.scale, ARBATA_POPUP_MARGIN)
        fit_popup(menu, self.scale, self.screen_size)
        self._update_label()
        add_pixel_underline(heading, self.scale, ARBATA_COMPACT_UNDERLINE_ROW)

    @staticmethod
    def _pixel_value_text(value: int) -> str:
        return f"-  {value}  +"

    def _update_label(self) -> None:
        if self.pixel_perfect:
            self.value_label.set_title(
                self._pixel_value_text(self.current_value)
            )
        else:
            self.value_label.set_title(str(self.current_value))

    def _build_menu(self) -> None:
        self.menu.clear()
        self.menu.set_title(self.title).center_content()

        row = self.menu.add.frame_h(300, 70)
        row._relax = True

        self.menu.add.label(
            T.translate("number_picker_instructions"),
            font_size=self.font_type.small,
            align=ALIGN_CENTER,
        )

        row.pack(
            self.menu.add.label("-"),
            align=ALIGN_CENTER,
        )

        self.value_label: Any = self.menu.add.label(
            str(self.current_value),
            font_size=self.font_type.big,
        )
        row.pack(self.value_label, align=ALIGN_CENTER)

        row.pack(
            self.menu.add.label("+"),
            align=ALIGN_CENTER,
        )

    def _increment(self) -> None:
        new_value = self.current_value + self.step
        if new_value <= self.max_value:
            self.current_value = new_value
            self._update_label()

    def _decrement(self) -> None:
        new_value = self.current_value - self.step
        if new_value >= self.min_value:
            self.current_value = new_value
            self._update_label()

    def _confirm(self) -> None:
        self.client.pop_state(self)
        self.callback(self.current_value)

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        # RIGHT increment
        if event.button == buttons.RIGHT and self.valid_press(event):
            self._increment()
            return None

        # LEFT decrement
        if event.button == buttons.LEFT and self.valid_press(event):
            self._decrement()
            return None

        # A confirm
        if event.button == buttons.A and event.pressed:
            self._confirm()
            return None

        # B cancel
        if event.button == buttons.B and event.pressed:
            self.client.pop_state(self)
            return None

        return event
