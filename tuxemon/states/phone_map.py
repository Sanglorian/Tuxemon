# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from pygame.surface import Surface
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu
from pygame_menu.widgets.selection.none import NoneSelection
from pygame_menu.widgets.widget.label import Label

from tuxemon.constants import paths
from tuxemon.database.yaml_utils import load_yaml
from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    FLOATING,
    add_pixel_title,
    apply_pixel_shadow,
    place_floating,
    setup_pixel_app,
    snap_scrolling,
    uses_arbata,
)
from tuxemon.platform.const import buttons
from tuxemon.platform.const.graphics import BG_PHONE_MAP
from tuxemon.platform.events import PlayerInput

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC


logger = logging.getLogger(__name__)

# Nominal screen dimensions the pixel coordinates are authored against.
_NOMINAL_W = 256
_NOMINAL_H = 144

# The menu title bar shifts float widget y positions down; compensate here.
_TITLE_OFFSET_Y = 10

# With Arbata (pixel perfect), everything is placed in whole nominal px.
# map_data was authored with the map's top-left at about nominal (75, 11);
# a pin's cursor has its top-left 5 px up and left of the pin's position,
# and the player icon is 3 px right of and 1 px below the cursor's corner.
# The map itself is centred on the screen, and the pins move with it.
_AUTHORED_MAP_POS = (75, 11)
_CURSOR_OFFSET = (-5, -5)
_PLAYER_OFFSET = (3, 1)
# The selected location's name is in the bottom-right corner, its text 5 px
# in from the right and its capitals 5 px up from the bottom (its 18 px
# entry starting 17 px up), as the title's are from the top-left.
_NAME_BOTTOM = _NOMINAL_H - 17

_DIR_BUTTON = {
    buttons.UP: "up",
    buttons.DOWN: "down",
    buttons.LEFT: "left",
    buttons.RIGHT: "right",
}


@dataclass
class NuPhoneMapConfig:
    map_path: str
    map_data: list[tuple[int, int, str]]
    map_groups: dict[str, list[str]] = field(default_factory=dict)
    core: frozenset[str] = field(default_factory=frozenset)
    nav: dict[str, dict[str, str | None]] = field(default_factory=dict)


class Loader:
    _config_nuphone_map: NuPhoneMapConfig | None = None

    @classmethod
    def get_config_nuphone_map(cls, filename: str) -> NuPhoneMapConfig:
        yaml_path = paths.mods_folder / filename
        if not cls._config_nuphone_map:
            raw_data = load_yaml(yaml_path)
            if not isinstance(raw_data, dict):
                raise ValueError("Invalid YAML data")

            map_path = raw_data.get("map_path")
            map_data = raw_data.get("map_data")
            if not map_path or not map_data:
                raise ValueError("Missing required keys in YAML data")

            map_data = [
                (int(item[0]), int(item[1]), item[2]) for item in map_data
            ]
            map_groups = raw_data.get("map_groups") or {}
            core = frozenset(raw_data.get("core") or [])
            nav = raw_data.get("nav") or {}

            cls._config_nuphone_map = NuPhoneMapConfig(
                map_path=map_path,
                map_data=map_data,
                map_groups=map_groups,
                core=core,
                nav=nav,
            )
        return cls._config_nuphone_map


data = Loader.get_config_nuphone_map("nu_phone_map.yaml")

# Reverse lookup: map slug -> location key
_slug_to_location: dict[str, str] = {}
for _key, _slugs in data.map_groups.items():
    for _slug in _slugs:
        _slug_to_location[_slug] = _key


def _location_for_slug(slug: str) -> str:
    """Return the location key for a map slug, falling back to the slug itself."""
    return _slug_to_location.get(slug, slug)


class NuPhoneMap(PygameMenuState):
    """
    Shows a world map with a pin for every location in map_data.

    Coordinates in map_data are nominal pixel positions on a 256×144 grid.
    Pins for unvisited locations display as "???"; visited ones show their
    real name in the bottom-right corner when the cursor is on them.
    The player icon marks the player's current location.
    Directional navigation follows the spatial table in the YAML nav data.

    If there are no trackers (locations), then it'll be not possible to consult
    the app. It'll appear a pop up with: "GPS tracker not updating."
    """

    name: ClassVar[str] = "NuPhoneMap"

    def _tx(self, nominal_x: int, menu_width: int) -> int:
        """Translate x: offset from widget's natural centre to nominal pixel."""
        return nominal_x * self.factor - menu_width // 2

    def _ty(self, nominal_y: int) -> int:
        """Translate y: nominal pixel scaled to actual resolution."""
        return (nominal_y - _TITLE_OFFSET_Y) * self.factor

    def add_menu_items(
        self,
        menu: Menu,
    ) -> None:
        new_image = self._create_image(data.map_path)
        new_image.scale(self.factor, self.factor)
        menu.add.image(image_path=new_image.copy(), float=True).translate(
            0, -2
        )

        current_location = _location_for_slug(self.client.map_manager.map_slug)
        known = set(self.char.tracker.locations.keys())

        # widget id -> display name; key <-> widget (for navigation)
        self._pin_to_name: dict[str, str] = {}
        self._key_to_widget: dict[str, Any] = {}
        self._widget_id_to_key: dict[str, str] = {}
        self._selectable_keys: set[str] = set()

        for x, y, key in data.map_data:
            is_here = current_location == key
            is_selectable = key in data.core or key in known
            display_name = T.translate(key) if key in known else "???"

            if is_here:
                player_icon = self._create_image("gfx/ui/menu/map_player.png")
                player_icon.scale(self.factor, self.factor)
                menu.add.image(player_icon.copy(), float=True).translate(
                    self._tx(x, menu._width) - 2 - self.factor,
                    self._ty(y) - 2 - 5 * self.factor,
                )

            # Invisible selectable widget at the pin position for cursor nav.
            # NoneSelection suppresses the default arrow; we draw our own
            # cursor in draw() at the exact pin coordinates.
            pin: Any = menu.add.label(
                title=" ",
                selectable=is_selectable,
                float=True,
                font_size=self.font_type.small,
            )
            pin.set_selection_effect(NoneSelection())
            pin.translate(
                self._tx(x, menu._width),
                self._ty(y),
            )
            self._pin_to_name[pin.get_id()] = display_name
            self._key_to_widget[key] = pin
            self._widget_id_to_key[pin.get_id()] = key
            if is_selectable:
                self._selectable_keys.add(key)

        # Name display at nominal (200, 119) — updated every frame in draw()
        name_label: Any = menu.add.label(
            title="",
            selectable=False,
            float=True,
            font_size=self.font_type.biggest,
        )
        name_label.translate(
            self._tx(200, menu._width),
            self._ty(119),
        )
        self._name_label: Label = name_label

        # Preload sniping cursor (drawn manually in draw() at exact pin pos)
        cursor_img = self._create_image("gfx/ui/menu/map_cross.png")
        cursor_img.scale(self.factor, self.factor)
        self._cursor_surface = cursor_img.get_surface()

        menu.set_title(title=T.translate("app_map")).center_content()

        self._select_start(current_location)

    def _pin_cursor_pos(self, x: int, y: int) -> tuple[int, int]:
        """Nominal top-left of the cursor on the pin at map_data (x, y)."""
        map_x, map_y = self._map_pos
        return (
            map_x + x - _AUTHORED_MAP_POS[0] + _CURSOR_OFFSET[0],
            map_y + y - _AUTHORED_MAP_POS[1] + _CURSOR_OFFSET[1],
        )

    def _add_pixel_menu_items(self, menu: Menu) -> None:
        """Add the map and its pins, pixel perfect, with Arbata.

        Every widget floats at a whole nominal px position, and the cursor
        is drawn (in ``draw``) at its pin's.
        """
        scale = self.scale
        new_image = self._create_image(data.map_path)
        map_w, map_h = new_image.get_size()
        new_image.scale(scale, scale, smooth=False)
        self._map_pos = (
            (_NOMINAL_W - map_w) // 2,
            (_NOMINAL_H - map_h) // 2,
        )
        map_image: Any = menu.add.image(new_image, padding=0, **FLOATING)
        place_floating(map_image, scale, *self._map_pos)

        current_location = _location_for_slug(self.client.map_manager.map_slug)
        known = set(self.char.tracker.locations.keys())

        # widget id -> display name; key <-> widget (for navigation)
        self._pin_to_name = {}
        self._key_to_widget = {}
        self._widget_id_to_key = {}
        self._selectable_keys = set()
        # widget id -> nominal top-left of its cursor
        self._pin_to_cursor: dict[str, tuple[int, int]] = {}

        for x, y, key in data.map_data:
            is_here = current_location == key
            is_selectable = key in data.core or key in known
            display_name = T.translate(key) if key in known else "???"
            cursor_x, cursor_y = self._pin_cursor_pos(x, y)

            if is_here:
                player_icon = self._create_image("gfx/ui/menu/map_player.png")
                player_icon.scale(scale, scale, smooth=False)
                player: Any = menu.add.image(
                    player_icon, padding=0, **FLOATING
                )
                place_floating(
                    player,
                    scale,
                    cursor_x + _PLAYER_OFFSET[0],
                    cursor_y + _PLAYER_OFFSET[1],
                )

            # Invisible selectable widget at the pin for cursor navigation;
            # the cursor is drawn in draw() at the pin's position.
            pin: Any = menu.add.label(
                title=" ", selectable=is_selectable, padding=0, **FLOATING
            )
            pin.set_selection_effect(NoneSelection())
            place_floating(pin, scale, cursor_x, cursor_y)
            self._pin_to_name[pin.get_id()] = display_name
            self._pin_to_cursor[pin.get_id()] = (cursor_x, cursor_y)
            self._key_to_widget[key] = pin
            self._widget_id_to_key[pin.get_id()] = key
            if is_selectable:
                self._selectable_keys.add(key)

        # Name of the selected location, bottom right; see draw().
        name_label: Any = menu.add.label(title="", **FLOATING)
        self._name_label = name_label
        self._name_shown: str | None = None

        cursor_img = self._create_image("gfx/ui/menu/map_cross.png")
        cursor_img.scale(scale, scale, smooth=False)
        self._cursor_surface = cursor_img.get_surface()

        title = add_pixel_title(menu, T.translate("app_map"), scale)
        apply_pixel_shadow([title, self._name_label], scale)
        snap_scrolling(menu, scale)

        self._select_start(current_location)

    def _select_start(self, current_location: str) -> None:
        """Place the cursor on the player's current location if it's
        selectable, otherwise on the first selectable core pin."""
        start = self._key_to_widget.get(current_location)
        if start is None or current_location not in self._selectable_keys:
            start = next(
                (
                    self._key_to_widget[k]
                    for k in self._selectable_keys
                    if k in self._key_to_widget
                ),
                None,
            )
        if start is not None:
            start.select(update_menu=True)

    def _draw_pixel(self, surface: Surface) -> None:
        """Draw the map, with the selected pin's name and cursor."""
        scale = self.scale
        selected = self.menu.get_selected_widget()
        name = ""
        if selected is not None:
            name = self._pin_to_name.get(selected.get_id(), "")
        if name != self._name_shown:
            self._name_shown = name
            label = self._name_label
            label.set_title(name)
            # Right-aligned: the rect's right edge at the screen's.
            x = (_NOMINAL_W * scale - label.get_width()) // scale
            place_floating(label, scale, x, _NAME_BOTTOM)

        super().draw(surface)

        if selected is not None:
            cursor = self._pin_to_cursor.get(selected.get_id())
            if cursor is not None:
                menu_x, menu_y = self.menu.get_position()
                surface.blit(
                    self._cursor_surface,
                    (menu_x + cursor[0] * scale, menu_y + cursor[1] * scale),
                )

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        if not event.pressed:
            return super().process_event(event)

        direction = _DIR_BUTTON.get(event.button)
        if direction is None:
            return super().process_event(event)

        selected = self.menu.get_selected_widget()
        if selected is None:
            return super().process_event(event)

        current_key = self._widget_id_to_key.get(selected.get_id())
        if current_key is None:
            return super().process_event(event)

        nav = data.nav.get(current_key, {})
        target_key = nav.get(direction)
        if target_key is None:
            return None  # consume event, no move

        if target_key not in self._selectable_keys:
            return None  # non-core unvisited — block movement

        target = self._key_to_widget.get(target_key)
        if target is not None:
            target.select(update_menu=True)
        return None  # consumed

    def draw(self, surface: Surface) -> None:
        if self.pixel_perfect:
            self._draw_pixel(surface)
            return
        selected = self.menu.get_selected_widget()
        if selected is not None:
            name = self._pin_to_name.get(selected.get_id(), "")
            self._name_label.set_title(name)
        else:
            self._name_label.set_title("")

        super().draw(surface)

        # Blit sniping icon centred on the selected pin
        if selected is not None and selected.get_id() in self._pin_to_name:
            rect = selected.get_rect()
            cw = self._cursor_surface.get_width()
            ch = self._cursor_surface.get_height()
            surface.blit(
                self._cursor_surface,
                (
                    rect.centerx - cw // 2 + self.factor,
                    rect.centery - ch // 2 - 2 - 2 * self.factor,
                ),
            )

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        self.char = character
        width, height = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the app can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)

        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(BG_PHONE_MAP)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        theme.title = True
        if self.pixel_perfect:
            setup_pixel_app(
                theme, BG_PHONE_MAP, locale, self.font_type, self.scale
            )
        self._menu_config["theme"] = theme

        if self.pixel_perfect:
            self._add_pixel_menu_items(self.menu)
        else:
            self.add_menu_items(self.menu)
        self.reset_theme()
