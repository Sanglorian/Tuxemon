# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pygame import SRCALPHA
from pygame.font import Font
from pygame.rect import Rect
from pygame.surface import Surface
from pygame_menu.locals import ALIGN_LEFT
from pygame_menu.menu import Menu
from pygame_menu.widgets.core.widget import Widget

from tuxemon.constants.asset_loader import fetch_asset
from tuxemon.graphics import load_and_scale
from tuxemon.item.item import Item
from tuxemon.locale.locale import T
from tuxemon.map.manager import MAP_TYPES, MapType
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.theme import TuxemonArrowSelection, TuxemonBoxSelection
from tuxemon.platform.const import buttons
from tuxemon.platform.const.graphics import BG_PHONE, FONT_COLOR
from tuxemon.tools import open_dialog, transform_resource_filename
from tuxemon.ui.draw import break_text_into_lines
from tuxemon.ui.graphic_box import GraphicBox

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.platform.events import PlayerInput


# How the selected app is marked: the menu cursor to the left of its icon,
# or a box around it.
SELECTION_STYLE: Literal["arrow", "box"] = "arrow"

# The layout, in nominal pixels (the screen is 256 x 144).
COLUMNS = 4
CELL_WIDTH = 64
ICON_SIZE = 24
# Top of the icons in each grid row.
ROW_TOPS = (22, 60)
# Gap between the bottom of an icon and the top of its name's capitals.
NAME_GAP = 4
TITLE_POS = (8, 8)
# The description box along the bottom of the screen.
DESCRIPTION_BOX = Rect(4, 100, 248, 40)
# Arbata's capitals start 4 nominal px into the line.
ARBATA_CAPS_TOP = 4
LINE_SPACING = 10
DESCRIPTION_LINES = 2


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
        # Only as many apps as there are cells.
        self.menu_apps = self.menu_apps[: COLUMNS * len(ROW_TOPS)]

        super().__init__(client=client, height=height, width=width, **kwargs)

        scale_int = client.context.scaling.scale_int
        self.arbata_file = transform_resource_filename(
            "font", client.config.locale.arbata_font_file
        )
        self.arbata = Font(
            fetch_asset("font", client.config.locale.arbata_font_file),
            self.font_type.arbata,
        )

        theme = self._setup_theme(BG_PHONE)
        theme.title = False
        theme.widget_alignment = ALIGN_LEFT
        # Arbata is drawn at its pixel size, so it needs no shadow and no
        # anti-aliasing.
        theme.widget_font_shadow = False
        theme.widget_font_antialias = False
        self._menu_config["theme"] = theme

        # The description of the selected app, drawn over the menu.
        self.description_rect = Rect(
            scale_int(DESCRIPTION_BOX.x),
            scale_int(DESCRIPTION_BOX.y),
            scale_int(DESCRIPTION_BOX.width),
            scale_int(DESCRIPTION_BOX.height),
        )
        self.description_box = GraphicBox(
            self.description_rect,
            load_and_scale(client.config.menu_border, scale_int(1)),
            fill_tiles=True,
        )
        self.description_box.update_image()
        self.description_image: Surface | None = None

        self.app_widgets: list[Widget] = []
        self.add_menu_items(self.menu, self.menu_apps)
        self.reset_theme()
        self.show_description(0)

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

    def _selection_effect(self) -> Any:
        scale = self.client.context.scaling.scale_int(1)
        if SELECTION_STYLE == "box":
            return TuxemonBoxSelection(scale)
        # Centre the 10 px cursor on the 24 px icon.
        return TuxemonArrowSelection(scale, y_offset_nominal=7)

    def _add_label(self, menu: Menu, text: str, x: int, caps_top: int) -> None:
        """A floating Arbata label with its capitals' top-left at (x, y)."""
        scale_int = self.client.context.scaling.scale_int
        label: Any = menu.add.label(
            text,
            font_size=self.font_type.arbata,
            font_name=self.arbata_file,
            float=True,
            float_origin_position=True,
            padding=0,
        )
        label.translate(scale_int(x), scale_int(caps_top - ARBATA_CAPS_TOP))

    def add_menu_items(
        self,
        menu: Menu,
        items: Sequence[Item],
    ) -> None:
        """Lays the apps out in a fixed grid of cells, in reading order."""
        scale_int = self.client.context.scaling.scale_int
        menu._auto_centering = False

        network = self._get_network_map_types()
        if self.client.map_manager.map_type in network:
            title = T.translate("omnichannel_mobile")
        else:
            title = T.translate("no_signal")
        self._add_label(menu, title, *TITLE_POS)

        for index, item in enumerate(items):
            dm = item.dynamic_menu
            if not dm:
                continue
            column, row = index % COLUMNS, index // COLUMNS
            cell_left = column * CELL_WIDTH
            icon_left = cell_left + (CELL_WIDTH - ICON_SIZE) // 2
            icon_top = ROW_TOPS[row]

            # App icon, scaled without smoothing so it stays crisp.
            image = self._create_image(item.sprite)
            image.scale(self.factor, self.factor, smooth=False)
            icon: Any = menu.add.banner(
                image,
                self._get_app_callback(item),
                float=True,
                float_origin_position=True,
                padding=0,
                selection_effect=self._selection_effect(),
            )
            icon.translate(scale_int(icon_left), scale_int(icon_top))
            self.app_widgets.append(icon)

            # App name, centred under the icon on whole nominal pixels.
            label = T.translate(dm.label_key)
            ink = self.arbata.render(label, False, FONT_COLOR)
            ink_rect = ink.get_bounding_rect()
            ink_width = round(ink_rect.width / scale_int(1))
            ink_left = round(ink_rect.left / scale_int(1))
            name_left = cell_left + (CELL_WIDTH - ink_width) // 2 - ink_left
            self._add_label(
                menu, label, name_left, icon_top + ICON_SIZE + NAME_GAP
            )

    def _get_network_map_types(self) -> set[MapType]:
        return {
            MAP_TYPES[name]
            for name in {"town", "clinic", "shop"}
            if name in MAP_TYPES
        }

    def selected_index(self) -> int:
        selected = self.menu.get_selected_widget()
        if selected in self.app_widgets:
            return self.app_widgets.index(selected)
        return 0

    def show_description(self, index: int) -> None:
        """Render the description of the app at ``index`` into the box."""
        if not 0 <= index < len(self.menu_apps):
            self.description_image = None
            return
        scale_int = self.client.context.scaling.scale_int
        inner = self.description_box.inner_rect
        lines = list(
            break_text_into_lines(
                self.menu_apps[index].description,
                self.arbata,
                inner.width,
            )
        )[:DESCRIPTION_LINES]
        image = Surface(inner.size, SRCALPHA)
        # The first line's capitals sit 4 nominal px inside the box.
        top = scale_int(4 - ARBATA_CAPS_TOP)
        for line in lines:
            image.blit(self.arbata.render(line, False, FONT_COLOR), (0, top))
            top += scale_int(LINE_SPACING)
        self.description_image = image

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        moves = {
            buttons.LEFT: -1,
            buttons.RIGHT: 1,
            buttons.UP: -COLUMNS,
            buttons.DOWN: COLUMNS,
        }
        if event.button in moves and self.app_widgets:
            # Move around the grid ourselves: pygame_menu only knows the
            # widgets as a list.
            if self.open and self._input_handler._is_press(
                event, self._input_handler.REPEAT_DELAY
            ):
                current = self.selected_index()
                target = current + moves[event.button]
                if event.button in (buttons.LEFT, buttons.RIGHT):
                    # Stay on the same row.
                    same_row = target // COLUMNS == current // COLUMNS
                    if not same_row:
                        target = current
                target = min(max(target, 0), len(self.app_widgets) - 1)
                if target != current:
                    self.menu.select_widget(self.app_widgets[target])
                    self.show_description(target)
            return None
        return super().process_event(event)

    def draw(self, surface: Surface) -> None:
        super().draw(surface)
        if self.state_controller.is_closed() or not self.menu.is_enabled():
            return
        if self.description_image is None:
            return
        box = self.description_box
        surface.blit(box.image, self.description_rect)
        surface.blit(self.description_image, box.inner_rect)
