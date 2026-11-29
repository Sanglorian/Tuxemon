# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar

from pygame.surface import Surface
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu
from pygame_menu.widgets.selection.highlight import HighlightSelection

from tuxemon.item.item import Item
from tuxemon.locale.locale import T
from tuxemon.map.manager import MAP_TYPES, MapType
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    APP_MARGIN,
    FLOATING,
    add_pixel_title,
    apply_pixel_shadow,
    arbata_font,
    keep_on_grid,
    pad_to_size,
    pixel_box_selection,
    place_floating,
    setup_pixel_app,
    snap_scrolling,
    uses_arbata,
    wrap_text,
)
from tuxemon.platform.const.graphics import BG_PHONE
from tuxemon.tools import fix_measure, open_dialog

if TYPE_CHECKING:
    from pygame_menu.widgets.core.widget import Widget

    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC

_NOMINAL_W = 256
_NOMINAL_H = 144

# With Arbata, the selected app's description is shown along the bottom of
# the screen (it doesn't fit under the icon): up to this many lines, one
# 14 nominal px line apart, the last with its capitals 5 px from the bottom
# (its 18 px entry starting 17 px up), as the title's are from the top.
_DESCRIPTION_LINES = 3
_DESCRIPTION_LINE = 14
_DESCRIPTION_BOTTOM = _NOMINAL_H - 17
# Room kept for two lines of it below the icons, in nominal px: up to the
# top of the first line's entry.
_DESCRIPTION_MARGIN = APP_MARGIN[:3] + (
    _NOMINAL_H - (_DESCRIPTION_BOTTOM - _DESCRIPTION_LINE),
)
# Space between the edge of the screen and the description, in nominal px.
_DESCRIPTION_SIDE = 5

# Columns of apps, with Arbata, and their width in whole nominal px.
_PIXEL_COLUMNS = 3
_COLUMN_WIDTH = _NOMINAL_W // _PIXEL_COLUMNS

# Space, in nominal px, below an icon and below its name. An icon's box is
# 2 px out from it (a 1 px gap, then the line), so this puts the box right
# against the name's entry above and below; the entries' padding keeps the
# text 4 or 5 px clear of it.
_ICON_GAP = 2


class NuPhone(PygameMenuState):
    """Menu for Nu Phone."""

    name: ClassVar[str] = "NuPhone"

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        width, height = client.context.resolution
        self.char = character

        self.menu_apps: list[Item] = []
        for itm in self.char.items:
            if itm.dynamic_menu and itm.dynamic_menu.menu_type == "phone":
                self.menu_apps.append(itm)

        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the app can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)

        # Each app is an icon, a name and (without Arbata) a description.
        # Arbata's capitals are wider than the old font's small ones, so
        # with it there are three columns, for room for the names.
        columns = _PIXEL_COLUMNS if self.pixel_perfect else 4
        per_app = 2 if self.pixel_perfect else 3
        rows = math.ceil(len(self.menu_apps) / columns) * per_app

        super().__init__(
            client=client,
            height=height,
            width=width,
            columns=columns,
            rows=rows,
            **kwargs,
        )

        theme = self._setup_theme(BG_PHONE)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        theme.title = True
        if self.pixel_perfect:
            setup_pixel_app(
                theme, BG_PHONE, locale, self.font_type, self.scale
            )
        self._menu_config["theme"] = theme

        if self.pixel_perfect:
            self._add_pixel_menu_items(self.menu, self.menu_apps)
        else:
            self.add_menu_items(self.menu, self.menu_apps)
        self.reset_theme()

    def _get_app_callback(self, item: Item) -> Callable[[], Any]:
        """
        Returns the appropriate callback for a dynamic menu entry,
        handling conditional logic based on the item and game state.
        """
        dm = item.dynamic_menu
        if not dm:
            return lambda: None

        state_name = dm.state

        def _no_trackers() -> None:
            open_dialog(
                self.client,
                [T.translate("nu_map_missing")],
                dialog_speed="max",
            )

        def _no_signal() -> None:
            open_dialog(
                self.client, [T.translate("no_signal")], dialog_speed="max"
            )

        if state_name == "NuPhoneBanking":
            # Banking app requires a network signal
            network = self._get_network_map_types()
            if self.client.map_manager.map_type not in network:
                return _no_signal

        if state_name == "NuPhoneMap":
            # Map app requires a tracker
            if not self.char.tracker.locations:
                return _no_trackers

        return partial(self.client.push_state, state_name, character=self.char)

    def add_menu_items(
        self,
        menu: Menu,
        items: Sequence[Item],
    ) -> None:
        """Dynamically adds app items to the phone menu."""

        def _uninstall(itm: Item) -> None:
            open_dialog(
                self.client, [T.translate("uninstall_app")], dialog_speed="max"
            )

        column_width = fix_measure(menu._width, 0.25)
        menu._column_max_width = [column_width] * 4
        network = self._get_network_map_types()

        if self.client.map_manager.map_type in network:
            desc = T.translate("omnichannel_mobile")
        else:
            desc = T.translate("no_signal")

        menu.set_title(desc).center_content()

        for item in items:
            dm = item.dynamic_menu
            if dm:
                label = T.translate(dm.label_key).upper()

                change = self._get_app_callback(item)

                new_image = self._create_image(item.sprite)
                new_image.scale(self.factor, self.factor)

                # App image (banner)
                menu.add.banner(
                    new_image,
                    change,
                    selection_effect=HighlightSelection(),
                )

                # App name (button with uninstall action)
                menu.add.button(
                    label,
                    action=partial(_uninstall, item),
                    font_size=self.font_type.smaller,
                )

                # App description
                menu.add.label(
                    item.description,
                    font_size=self.font_type.smaller,
                    wordwrap=True,
                )

    def _add_pixel_menu_items(
        self,
        menu: Menu,
        items: Sequence[Item],
    ) -> None:
        """Add the apps, pixel perfect, with Arbata.

        Each app is its icon (to open it) and its name (as without Arbata,
        to say it can't be uninstalled). The selected app's description is
        shown along the bottom of the screen; see ``draw``.
        """
        scale = self.scale

        def _uninstall(itm: Item) -> None:
            open_dialog(
                self.client, [T.translate("uninstall_app")], dialog_speed="max"
            )

        # Whole nominal px; columns grow, rather than raise, for long names.
        menu._column_max_width = [None] * _PIXEL_COLUMNS  # type: ignore[list-item]
        menu._column_min_width = [_COLUMN_WIDTH * scale] * _PIXEL_COLUMNS

        network = self._get_network_map_types()
        if self.client.map_manager.map_type in network:
            desc = T.translate("omnichannel_mobile")
        else:
            desc = T.translate("no_signal")

        # widget id -> description of its app
        self._descriptions: dict[str, str] = {}
        texts: list[Widget] = []
        for item in items:
            dm = item.dynamic_menu
            if not dm:
                continue
            new_image = self._create_image(item.sprite)
            new_image.scale(scale, scale, smooth=False)
            width, height = new_image.get_size()

            # App icon, drawn at its own size, boxed when selected.
            icon: Any = menu.add.button(
                " ",
                self._get_app_callback(item),
                background_color=new_image,
                padding=0,
                selection_effect=pixel_box_selection(scale, gap=1),
                margin=(0, _ICON_GAP * scale),
            )
            pad_to_size(icon, width, height)

            # App name (button with uninstall action)
            name = menu.add.button(
                T.translate(dm.label_key).upper(),
                action=partial(_uninstall, item),
                selection_effect=pixel_box_selection(scale),
                margin=(0, _ICON_GAP * scale),
            )
            texts.append(name)

            for widget in (icon, name):
                self._descriptions[widget.get_id()] = item.description

        # Floating widgets go last; see FLOATING.
        texts.append(add_pixel_title(menu, desc, scale))

        # The description of the selected app, a line per label.
        self._description_labels: list[Widget] = []
        for _ in range(_DESCRIPTION_LINES):
            label: Any = menu.add.label("", **FLOATING)
            place_floating(label, scale, 0, _DESCRIPTION_BOTTOM)
            self._description_labels.append(label)
            texts.append(label)
        self._description_shown: str | None = None

        apply_pixel_shadow(texts, scale)
        keep_on_grid(menu, scale, _DESCRIPTION_MARGIN)
        snap_scrolling(menu, scale)

    def _update_description(self) -> None:
        """Show the selected app's description along the bottom."""
        selected = self.menu.get_selected_widget()
        text = ""
        if selected is not None:
            text = self._descriptions.get(selected.get_id(), "")
        if text == self._description_shown:
            return
        self._description_shown = text

        scale = self.scale
        width = (_NOMINAL_W - 2 * _DESCRIPTION_SIDE) * scale
        labels = self._description_labels
        if labels:
            _top, pad_right, _bottom, pad_left = labels[0].get_padding()
            width -= pad_left + pad_right
        lines = wrap_text(
            text,
            arbata_font(self.client.config.locale),
            self.font_type.arbata,
            width,
        )[: len(labels)]
        # The last line at the bottom, the others above it.
        first = len(labels) - len(lines)
        for i, label in enumerate(labels):
            line = lines[i - first] if i >= first else ""
            label.set_title(line)
            y = _DESCRIPTION_BOTTOM - (len(labels) - 1 - i) * _DESCRIPTION_LINE
            x = (_NOMINAL_W * scale - label.get_width()) // 2 // scale
            label.translate(x * scale, y * scale)

    def draw(self, surface: Surface) -> None:
        if self.pixel_perfect:
            self._update_description()
        super().draw(surface)

    def _get_network_map_types(self) -> set[MapType]:
        return {
            MAP_TYPES[name]
            for name in {"town", "clinic", "shop"}
            if name in MAP_TYPES
        }
