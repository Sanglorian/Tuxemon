# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar

from pygame.surface import Surface
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.menu import Menu
from pygame_menu.utils import make_surface

from tuxemon.constants import paths
from tuxemon.database.yaml_utils import load_yaml
from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    APP_MARGIN,
    PixelRect,
    add_pixel_drawing,
    add_pixel_title,
    draw_pixel_rects,
    finish_pixel_menu,
    pixel_shadow_renderer,
    setup_pixel_app,
    uses_arbata,
)
from tuxemon.platform.const import buttons
from tuxemon.platform.const.graphics import BG_PHONE_CONTACTS
from tuxemon.platform.const.sizes import UNKNOWN_MAP_SLUG
from tuxemon.tools import open_dialog

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.platform.events import PlayerInput

logger = logging.getLogger(__name__)

MIN_FREQ = 88.0
MAX_FREQ = 108.0
INITIAL_FREQ = 98.0
TUNING_TOLERANCE = 0.2

# Extra space between entries, in nominal px, with Arbata.
_GAP = 4

# The tuner's dial, with Arbata, in nominal px: the scale is 5 px per MHz
# (88-108 MHz in 101 px), with room either side for the end numbers. Ticks
# stand on the baseline, the needle runs through them, and the numbers
# (every 4 MHz) have their capitals 2 px below the needle.
_DIAL_PX_PER_MHZ = 5
_DIAL_WIDTH = round((MAX_FREQ - MIN_FREQ) * _DIAL_PX_PER_MHZ) + 1
_DIAL_SIDE = 8
_DIAL_BASELINE = 5
_DIAL_NUMBER_EVERY = 4
# Arbata's capitals are 4 px down its line.
_DIAL_NUMBER_TOP = _DIAL_BASELINE + 4 - 4 + 3
_DIAL_NEEDLE_COLOR = (232, 48, 48)

# The signal strength bar, with Arbata: 1 px per 2%, in a 1 px box.
_BAR_PERCENT_PER_PX = 2
_BAR_HEIGHT = 7
_BAR_EMPTY_COLOR = (255, 255, 255)
_BAR_FILL_COLOR = (112, 168, 64)

# Holding left or right on the dial (with Arbata) turns it 0.1 MHz at a
# time: after a short delay, at a steady rate (whatever the frame rate).
_DIAL_REPEAT_DELAY = 0.35
_DIAL_REPEAT_INTERVAL = 0.05


class Loader:
    _radio_map_lists: dict[str, Any] | None = None
    _radio_data: dict[str, Any] | None = None

    @classmethod
    def get_radio_map_lists(
        cls, filename: str = "radio_map_lists.yaml"
    ) -> dict[str, Any]:
        yaml_path = paths.mods_folder / filename
        if not cls._radio_map_lists:
            raw_data = load_yaml(yaml_path)
            if not isinstance(raw_data, dict):
                raise ValueError("Invalid YAML data for radio map lists")
            cls._radio_map_lists = raw_data
        return cls._radio_map_lists

    @classmethod
    def get_radio_data(
        cls, filename: str = "radio_data.yaml"
    ) -> dict[str, Any]:
        yaml_path = paths.mods_folder / filename
        if not cls._radio_data:
            raw_data = load_yaml(yaml_path)
            if not isinstance(raw_data, dict):
                raise ValueError("Invalid YAML data for radio station data")
            cls._radio_data = raw_data
        return cls._radio_data


RADIO_MAP_LISTS = Loader.get_radio_map_lists()
RADIO_DATA = Loader.get_radio_data()


def _check_conditions(
    radio_state: NuPhoneRadioBase, conditions: dict[str, Any]
) -> bool:
    """
    Checks if the required conditions (map_slugs and variables) are met.

    Both ``map_slugs`` and each entry of ``variables`` accept either a single
    value or a list of values; a list matches if any of its entries matches.
    """
    required_map_slug = conditions.get("map_slugs")
    if required_map_slug:
        required_map_slug = (
            [required_map_slug]
            if not isinstance(required_map_slug, list)
            else required_map_slug
        )
        if radio_state.current_map not in required_map_slug:
            return False

    required_vars = conditions.get("variables")
    if required_vars:
        game_vars = radio_state.char.game_variables
        for var_name, expected_value in required_vars.items():
            accepted_values = (
                expected_value
                if isinstance(expected_value, list)
                else [expected_value]
            )
            if game_vars.get(var_name) not in accepted_values:
                return False
    return True


def _get_broadcast_content(
    radio_state: NuPhoneRadioBase, station_slug: str
) -> tuple[list[str], dict[str, Any] | None]:
    """Finds the correct dialogue and variables to set for a given station slug."""
    station_content = RADIO_DATA.get(station_slug, {})
    ULTIMATE_FALLBACK_DIALOGUE = ["radio_static_msgid"]

    default_broadcast = station_content.get(
        "default", {"dialogue": ULTIMATE_FALLBACK_DIALOGUE}
    )

    dialogue_msgids: list[str] = default_broadcast.get(
        "dialogue", ULTIMATE_FALLBACK_DIALOGUE
    )
    set_variables: dict[str, Any] | None = None

    conditional_broadcasts = station_content.get("conditional_broadcasts", [])

    for broadcast in conditional_broadcasts:
        conditions = broadcast.get("conditions", {})
        if _check_conditions(radio_state, conditions):
            dialogue_msgids = broadcast.get("dialogue", dialogue_msgids)
            set_variables = broadcast.get("set_variables")
            break

    return dialogue_msgids, set_variables


class NuPhoneRadioBase(PygameMenuState, ABC):
    name: ClassVar[str] = "NuPhoneRadioBase"

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        self.char = character
        if self.char.current_map:
            self.current_map = self.char.current_map.split(".")[0]
        else:
            self.current_map = UNKNOWN_MAP_SLUG

        width, height = client.context.resolution
        self.scale = client.context.scaling.scale_int(1)
        locale = client.config.locale
        # Arbata is drawn at its pixel size, so the app can sit on the
        # nominal pixel grid; other locales' fonts can't.
        self.pixel_perfect = uses_arbata(locale)

        super().__init__(client=client, height=height, width=width, **kwargs)

        theme = self._setup_theme(BG_PHONE_CONTACTS)
        theme.scrollarea_position = POSITION_EAST
        theme.widget_alignment = ALIGN_CENTER
        theme.title = True
        if self.pixel_perfect:
            setup_pixel_app(
                theme, BG_PHONE_CONTACTS, locale, self.font_type, self.scale
            )
        self._menu_config["theme"] = theme

        self.reset_theme()

    def _font(self, size: int) -> dict[str, Any]:
        """Font kwargs for an entry: Arbata has one size, set by the theme."""
        return {} if self.pixel_perfect else {"font_size": size}

    def _space(self, menu: Menu, height: int) -> None:
        """Space ``height`` screen px; with Arbata, a few whole nominal px."""
        if self.pixel_perfect:
            menu.add.vertical_margin(self.scale * _GAP)
        else:
            menu.add.vertical_margin(height)

    def _set_title(self, menu: Menu, title: str) -> None:
        if self.pixel_perfect:
            add_pixel_title(menu, title, self.scale)
            finish_pixel_menu(menu, self.scale, APP_MARGIN)
        else:
            menu.set_title(title).center_content()

    def _apply_variable_changes(self, set_variables: dict[str, Any]) -> None:
        """Applies variables changes to the character's game variables (Shared)."""
        if set_variables:
            self.char.game_variables.update(set_variables)

    def _start_broadcast(self, station_slug: str) -> None:
        """Initiates the dialogue playback for the found station (Shared)."""

        dialogue_msgids, set_variables = _get_broadcast_content(
            self, station_slug
        )

        dialogue_text = [T.translate(msgid) for msgid in dialogue_msgids]
        on_dialog_complete = None
        if set_variables:
            on_dialog_complete = partial(
                self._apply_variable_changes, set_variables
            )

        open_dialog(
            self.client,
            dialogue_text,
            on_complete=on_dialog_complete,
            dialog_speed="max",
        )

    @abstractmethod
    def add_menu_items(self, menu: Menu) -> None:
        pass


class NuPhoneRadioMenu(NuPhoneRadioBase):
    name: ClassVar[str] = "NuPhoneRadioMenu"

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        super().__init__(client=client, character=character, **kwargs)
        self.add_menu_items(self.menu)

    def _start_radio_button(self, station_slug: str) -> None:
        """Starts the broadcast when a button is clicked."""
        self._start_broadcast(station_slug)

    def add_menu_items(self, menu: Menu) -> None:
        """Builds the menu with clickable station buttons based on map location."""
        available_stations = RADIO_MAP_LISTS.get(
            self.current_map, RADIO_MAP_LISTS.get("all_maps", [])
        )

        if not available_stations:
            menu.add.label(T.translate("radio_no_signal"), align=ALIGN_CENTER)
            if self.pixel_perfect:
                finish_pixel_menu(menu, self.scale, APP_MARGIN)
            return

        menu.add.label(
            title=T.translate("radio_station_list_header"),
            align=ALIGN_CENTER,
            **self._font(self.font_type.medium),
        )

        self._space(menu, 10)

        for station_slug in available_stations:
            menu.add.button(
                title=T.translate(station_slug),
                action=partial(self._start_radio_button, station_slug),
                align=ALIGN_CENTER,
                **self._font(self.font_type.medium),
            )
            if not self.pixel_perfect:
                # With Arbata, the theme puts the stations a line apart.
                menu.add.vertical_margin(15)

        self._set_title(menu, T.translate("app_radio"))


class NuPhoneRadioTuner(NuPhoneRadioBase):
    name: ClassVar[str] = "NuPhoneRadioTuner"
    current_station_slug: str = "station_scrambled_frequency"

    def __init__(
        self,
        client: BaseClient,
        character: NPC,
        frequency: float | None = None,
        **kwargs: Any,
    ) -> None:
        self.initial_freq = (
            frequency if frequency is not None else INITIAL_FREQ
        )
        self.selected_freq = self.initial_freq
        super().__init__(client=client, character=character, **kwargs)
        self.current_station_slug = "station_scrambled_frequency"
        self.add_menu_items(self.menu)

    def _play_selected_station(self) -> None:
        self._tune_radio(self.selected_freq, broadcast=False)
        best_match_slug = self._get_best_station_slug(self.selected_freq)
        signal_strength = self._get_signal_strength(self.selected_freq)

        if (
            signal_strength >= 80
            and best_match_slug != "station_scrambled_frequency"
        ):
            self._start_broadcast(best_match_slug)
            self.current_station_slug = best_match_slug
        else:
            self._start_broadcast("station_scrambled_frequency")
            self.current_station_slug = "station_scrambled_frequency"

    def _get_signal_strength(self, dial_value: float) -> int:
        min_diff = float("inf")

        map_specific = RADIO_MAP_LISTS.get(self.current_map, [])
        global_stations = RADIO_MAP_LISTS.get("all_maps", [])
        available_stations = set(map_specific + global_stations)

        for slug in available_stations:
            data = RADIO_DATA.get(slug)
            if not data or "frequency" not in data:
                continue

            station_freq = data["frequency"]
            diff = abs(dial_value - station_freq)
            if diff < min_diff:
                min_diff = diff

        return (
            max(0, int((1.0 - (min_diff / TUNING_TOLERANCE)) * 100))
            if min_diff != float("inf")
            else 0
        )

    def _signal_label(self, strength: int) -> str:
        if strength >= 80:
            return T.translate("signal_strong")
        elif strength >= 50:
            return T.translate("signal_moderate")
        elif strength > 0:
            return T.translate("signal_weak")
        else:
            return T.translate("signal_none")

    def _get_available_stations(self) -> set[str]:
        map_specific = RADIO_MAP_LISTS.get(self.current_map, [])
        global_stations = RADIO_MAP_LISTS.get("all_maps", [])
        return set(map_specific + global_stations)

    def _tune_radio(self, dial_value: float, broadcast: bool = True) -> None:
        self.selected_freq = dial_value
        signal_strength = self._get_signal_strength(dial_value)
        best_match_slug = self._get_best_station_slug(dial_value)

        station_label = self.menu.get_widget("station_label")
        if station_label:
            if best_match_slug == "station_scrambled_frequency":
                display_text = T.translate("radio_tuning_static")
            else:
                display_text = T.translate(
                    f"Tuning: {T.translate(best_match_slug)}"
                )
            station_label.set_title(display_text)

        if (
            broadcast
            and signal_strength >= 80
            and best_match_slug != self.current_station_slug
        ):
            self._start_broadcast(best_match_slug)
            self.current_station_slug = best_match_slug

        if hasattr(self, "signal_bar"):
            if self.pixel_perfect:
                # Read by _draw_signal_bar, as the title changes.
                self._signal_strength = signal_strength
                self.signal_bar.set_title(self._signal_text(signal_strength))
            else:
                self.signal_bar.set_value(signal_strength)

    def _signal_text(self, strength: int) -> str:
        """The signal strength, as text (with Arbata, for the label that
        stands in for the progress bar)."""
        title = T.translate("radio_signal_strength")
        return f"{title}: {self._signal_label(strength)} ({strength}%)"

    def _get_best_station_slug(self, dial_value: float) -> str:
        map_specific = RADIO_MAP_LISTS.get(self.current_map, [])
        global_stations = RADIO_MAP_LISTS.get("all_maps", [])
        available_stations = set(map_specific + global_stations)

        best_match_slug = "station_scrambled_frequency"
        min_diff = float("inf")

        for slug, data in RADIO_DATA.items():
            if slug not in available_stations:
                continue

            station_freq = data.get("frequency")
            if station_freq is None:
                continue

            diff = abs(dial_value - station_freq)
            if diff <= TUNING_TOLERANCE and diff < min_diff:
                min_diff = diff
                best_match_slug = slug

        return best_match_slug

    def add_menu_items(self, menu: Menu) -> None:
        """Builds the menu with the frequency tuner slider."""

        # The app's title says this with Arbata.
        if not self.pixel_perfect:
            menu.add.label(
                title=T.translate("app_radio_tuner"),
                font_size=self.font_type.medium,
                align=ALIGN_CENTER,
            )
            menu.add.vertical_margin(10)

        menu.add.label(
            title=T.translate("radio_tuning_static"),
            label_id="station_label",
            align=ALIGN_CENTER,
            **self._font(self.font_type.medium),
        )
        self._space(menu, 10)
        menu.add.label(
            title=T.translate("radio_tuner_hint"),
            align=ALIGN_CENTER,
            **self._font(self.font_type.small),
        )
        self._space(menu, 10)
        if self.pixel_perfect:
            # Range sliders and progress bars draw their tracks at fixed
            # screen sizes, so a selector of the same values and a label
            # stand in for them, each drawing its own dial or bar, in
            # whole nominal px, under its text; see _draw_dial and
            # _draw_signal_bar.
            steps = round((MAX_FREQ - MIN_FREQ) * 10)
            frequencies: list[tuple[Any, ...]] = [
                (f"{f:.1f} MHz", f)
                for f in (MIN_FREQ + i / 10 for i in range(steps + 1))
            ]
            default = round((self.initial_freq - MIN_FREQ) * 10)
            self._dial: Any = menu.add.selector(
                title=T.translate("radio_tuner"),
                items=frequencies,
                default=max(0, min(default, steps)),
                style="classic",
                align=ALIGN_CENTER,
            )
            # Set after it's made: the selector steps up to its default
            # one item at a time, and with the callback already set each
            # step would tune the radio (and start the station's broadcast,
            # under this state, before it's even open).
            self._dial.set_onchange(
                lambda _item, value: self._tune_radio(value)
            )
            self._dial.set_sformat("{0} < {1} >")
            self._dial_next_step = 0.0
            self._space(menu, 10)
            self._signal_strength = 0
            self.signal_bar: Any = menu.add.label(
                title=self._signal_text(0), align=ALIGN_CENTER
            )
        else:
            menu.add.range_slider(
                title=T.translate("radio_tuner"),
                default=self.initial_freq,
                range_values=(MIN_FREQ, MAX_FREQ),
                increment=0.1,
                value_format=lambda x: f"{x:.1f} MHz",
                onchange=self._tune_radio,
                font_size=self.font_type.medium,
                align=ALIGN_CENTER,
            )
            menu.add.vertical_margin(10)
            self.signal_bar = menu.add.progress_bar(
                title=T.translate("radio_signal_strength"),
                default=0.0,
                range_values=(0, 100),
                progress_text=lambda val: (
                    f"{self._signal_label(val)} ({val}%)"
                ),
                font_size=self.font_type.small,
                align=ALIGN_CENTER,
            )
        self._tune_radio(self.initial_freq, broadcast=False)
        self._space(menu, 10)
        menu.add.button(
            title=T.translate("radio_play_button"),
            action=self._play_selected_station,
            align=ALIGN_CENTER,
            **self._font(self.font_type.medium),
        )

        self._set_title(menu, T.translate("app_radio_tuner"))
        if self.pixel_perfect:
            add_pixel_drawing(self._dial, self.scale, self._draw_dial)
            add_pixel_drawing(
                self.signal_bar, self.scale, self._draw_signal_bar
            )

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        if (
            self.pixel_perfect
            and event.button in (buttons.LEFT, buttons.RIGHT)
            and self.open
            and self.state_controller.is_interactive()
            and self.menu.is_enabled()
            and self.menu.get_selected_widget() is self._dial
        ):
            self._turn_dial(event)
            return None
        return super().process_event(event)

    def _turn_dial(self, event: PlayerInput) -> None:
        """Step the dial on a press, then steadily while it's held.

        The menu would step it once a frame (as fast as the game draws,
        and faster than the needle can show), and wrap round at the ends.
        Here it steps at most once per event, on a timer kept in the
        event's hold time, and stops at the ends.
        """
        if event.pressed:
            self._dial_next_step = _DIAL_REPEAT_DELAY
        elif not event.held or event.hold_duration < self._dial_next_step:
            return
        step = -1 if event.button == buttons.LEFT else 1
        index = self._dial.get_index() + step
        if not 0 <= index < len(self._dial.get_items()):
            return
        self._dial.set_value(index)
        self._dial._sound.play_key_add()
        self._tune_radio(float(self._dial.get_value()[0][1]))
        if not event.pressed:
            self._dial_next_step = event.hold_duration + _DIAL_REPEAT_INTERVAL

    def _draw_dial(self, color: Any) -> Surface:
        """The tuner's dial, with its needle at the selected frequency.

        A scale of ticks, one per MHz and longer every 4 MHz, which are
        numbered; the red needle moves 1 nominal px per 0.2 MHz.
        """
        scale = self.scale
        render = pixel_shadow_renderer(scale)
        rects: list[PixelRect] = [
            (_DIAL_SIDE, _DIAL_BASELINE, _DIAL_WIDTH, 1, color)
        ]
        numbers: list[tuple[Surface, int]] = []
        for mhz in range(int(MIN_FREQ), int(MAX_FREQ) + 1):
            x = _DIAL_SIDE + round((mhz - MIN_FREQ) * _DIAL_PX_PER_MHZ)
            if (mhz - int(MIN_FREQ)) % _DIAL_NUMBER_EVERY:
                rects.append((x, _DIAL_BASELINE - 2, 1, 2, color))
                continue
            rects.append((x, _DIAL_BASELINE - 4, 1, 4, color))
            number = render(self._dial, str(mhz), color)
            # Centred on the tick (the shadow is the number's last px).
            width = number.get_width() // scale - 1
            numbers.append((number, x - (width - 1) // 2))

        frequency = float(self._dial.get_value()[0][1])
        needle = _DIAL_SIDE + round((frequency - MIN_FREQ) * _DIAL_PX_PER_MHZ)
        rects.append((needle, 0, 1, _DIAL_BASELINE + 2, _DIAL_NEEDLE_COLOR))

        width = _DIAL_WIDTH + 2 * _DIAL_SIDE
        height = _DIAL_NUMBER_TOP + (numbers[0][0].get_height() // scale)
        surface = make_surface(width * scale, height * scale, alpha=True)
        draw_pixel_rects(surface, rects, scale)
        for number, x in numbers:
            surface.blit(number, (x * scale, _DIAL_NUMBER_TOP * scale))
        return surface

    def _draw_signal_bar(self, color: Any) -> Surface:
        """A bar, filled 1 nominal px per 2% of signal strength."""
        scale = self.scale
        inner_w = 100 // _BAR_PERCENT_PER_PX
        fill = self._signal_strength // _BAR_PERCENT_PER_PX
        width, height = inner_w + 2, _BAR_HEIGHT
        surface = make_surface(
            (width + 1) * scale, (height + 1) * scale, alpha=True
        )
        draw_pixel_rects(
            surface,
            [
                (0, 0, width, height, color),
                (1, 1, inner_w, height - 2, _BAR_EMPTY_COLOR),
                (1, 1, fill, height - 2, _BAR_FILL_COLOR),
            ],
            scale,
        )
        return surface
