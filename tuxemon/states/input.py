# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

from collections.abc import Callable, Generator
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar

from pygame import SRCALPHA
from pygame.rect import Rect
from pygame.surface import Surface

from tuxemon.locale.locale import T
from tuxemon.menu.input import (
    CharacterSetManager,
    InputController,
    NameDataLoader,
)
from tuxemon.menu.interface import MenuItem
from tuxemon.menu.menu import Menu
from tuxemon.platform.const import buttons, events, intentions
from tuxemon.platform.const.graphics import FONT_SIZE_ARBATA
from tuxemon.session import local_session
from tuxemon.tools import open_choice_dialog
from tuxemon.ui.input_display import InputDisplay, InputDisplayConfig
from tuxemon.ui.menu_options import MenuOptions, create_choice_options

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.platform.events import PlayerInput


# The keyboard layout, in nominal pixels (the screen is 256 x 144).
KEY_COLUMNS = 13
KEY_CELL_WIDTH = 18
# The left edge of the first cell; 13 cells of 18 px are centred on screen.
KEYBOARD_LEFT = 11
# Each key's glyph is centred in a box this wide, at the right of its cell's
# first 7 px, which leave room for the cursor.
KEY_BOX_LEFT = 7
KEY_BOX_WIDTH = 7
# The prompt, input and counter share one line when they fit, which leaves
# room for 13 px between keyboard rows (enough to keep accents clear of the
# descenders above) even for the longest alphabet (pt_BR: 8 rows of keys plus
# the row of controls). A long prompt gets a line of its own, and the rows
# close up to fit.
PROMPT_CAPS_TOP = 12
SECOND_LINE_CAPS_TOP = 26
# Gap between the prompt and the input when they share a line, and between
# the input and the counter.
PROMPT_GAP = 6
# Top of the capitals of the first keyboard row, with one line of text or
# two above it, and the lowest the last row may go.
KEYBOARD_CAPS_TOP = 30
KEYBOARD_CAPS_TOP_TWO_LINES = 44
KEYBOARD_LAST_CAPS_TOP = 134
KEY_ROW_SPACING = 13
# Arbata's capitals start 4 nominal px into the line.
ARBATA_CAPS_TOP = 4


class InputMenuObj:
    def __init__(
        self,
        action: Callable[[], None],
        char: str | None = None,
    ):
        self.action = action
        self.char = char

    def __call__(self) -> None:
        return self.action()


class InputMenu(Menu[InputMenuObj]):
    """
    A menu interface used to input and edit text, featuring an on-screen
    character keyboard and configurable control buttons.

    Supports character limits, random name generation, character variant
    selection, and external button injection via plug-in functions.
    """

    name: ClassVar[str] = "InputMenu"
    background = None
    draw_borders = False

    def __init__(
        self,
        client: BaseClient,
        prompt: str = "",
        callback: Callable[[str], None] | None = None,
        initial: str = "",
        char_limit: int = 99,
        random: bool = False,
        button_injectors: None
        | (
            list[
                Callable[
                    [InputMenu], Generator[MenuItem[InputMenuObj], None, None]
                ]
            ]
        ) = None,
        char_manager: CharacterSetManager | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the input menu UI.

        Parameters:
            prompt: Optional label text to display above the input (e.g. "Name?").
            callback: Function to call with the final input string when confirmed.
            initial: Optional starting text value shown in the input field.
            char_limit: Maximum allowed number of input characters.
            random: Enables a "Don't Care" button for randomized name generation.
            button_injectors: Optional list of generator functions that inject
                additional MenuItem buttons into the layout.
            char_manager: Optional CharacterSetManager to control the active character
                set and variant mappings; falls back to defaults if not provided.
            **kwargs: Additional arguments passed to the base Menu.
        """
        self.button_injectors = button_injectors or []
        self._suppress_first_event = True
        self.name_loader = NameDataLoader("npc_names.yaml")
        self.input_controller = InputController(
            initial_string=initial, char_limit=char_limit
        )
        self.char_manager = char_manager or CharacterSetManager()
        self.prompt_text = prompt

        self._repeat_timers: dict[int, float] = {
            buttons.UP: 0.0,
            buttons.DOWN: 0.0,
            buttons.LEFT: 0.0,
            buttons.RIGHT: 0.0,
        }
        super().__init__(client=client, **kwargs)

        # The following is necessary to prevent writing a char immediately
        # after leaving the char variant dialog.
        self.leaving_char_variant_dialog = False

        config = InputDisplayConfig(prompt_caps_top=PROMPT_CAPS_TOP)
        if self._one_line():
            config.input_left = (
                config.text_left + self._nominal_width(prompt) + PROMPT_GAP
            )
            config.input_caps_top = PROMPT_CAPS_TOP
        else:
            config.input_left = config.text_left
            config.input_caps_top = SECOND_LINE_CAPS_TOP
        self.input_display = InputDisplay(
            context=self.client.context,
            font=self.font,
            font_color=self.font_color,
            prompt_text=prompt,
            initial_input_string=self.input_controller.current_string,
            area_rect=self.rect,
            config=config,
            slots=self._slots(),
        )
        self.sprites.add(self.input_display.sprites)

        self.callback = callback
        self.char_limit = char_limit
        self.random = random
        assert self.callback

        self.update_char_counter()

    def setup_resources(self) -> None:
        # The keyboard is set in Arbata, at the size where it's crisp.
        self.font_filename = self.client.config.locale.arbata_font_file
        super().setup_resources()
        self.set_font(size=FONT_SIZE_ARBATA)

    def calc_internal_rect(self) -> Rect:
        """The keyboard's area, in nominal pixels."""
        scale_int = self.client.context.scaling.scale_int
        top = scale_int(self._keyboard_caps_top() - ARBATA_CAPS_TOP)
        return Rect(
            scale_int(KEYBOARD_LEFT),
            top,
            scale_int(KEY_COLUMNS * KEY_CELL_WIDTH),
            self.rect.height - top,
        )

    def _nominal_width(self, text: str) -> int:
        """Width of the ink of ``text``, in nominal pixels."""
        if not text:
            return 0
        ink = self.font.render(text, False, self.font_color)
        return (
            ink.get_bounding_rect().right
            // self.client.context.scaling.scale_int(1)
        )

    def _one_line(self) -> bool:
        """Whether the prompt, input slots and counter fit on one line."""
        slots = self._slots()
        if slots is None:
            return False
        cfg = InputDisplayConfig()
        widest_counter = self._nominal_width(str(slots))
        right = (
            cfg.text_left
            + self._nominal_width(self.prompt_text)
            + PROMPT_GAP
            + slots * cfg.slot_width
            + PROMPT_GAP
            + widest_counter
        )
        return right <= cfg.counter_right

    def _keyboard_caps_top(self) -> int:
        if self._one_line():
            return KEYBOARD_CAPS_TOP
        return KEYBOARD_CAPS_TOP_TWO_LINES

    def calc_menu_items_rect(self) -> Rect:
        """
        The keys' area: one key box per 18 px cell, 7 px into the cell so the
        cursor fits to its left. (The shared cursor margin scales with the
        display scale, so the keyboard would move between scales.)
        """
        rect = self.calc_internal_rect()
        rect.left += self.client.context.scaling.scale_int(KEY_BOX_LEFT)
        return rect

    def initialize_items(
        self,
    ) -> Generator[MenuItem[InputMenuObj], None, None]:
        """Generate keyboard and control buttons, including optional external injectors."""
        scale_int = self.client.context.scaling.scale_int
        self.menu_items.columns = KEY_COLUMNS
        self._place_cursor()
        layout = self.char_manager.get_layout_grid(self.menu_items.columns)
        # The rows of keys, then a row of controls.
        gaps = max(1, len(layout))
        spacing = (KEYBOARD_LAST_CAPS_TOP - self._keyboard_caps_top()) // gaps
        self.menu_items.line_spacing = scale_int(min(KEY_ROW_SPACING, spacing))

        for row in layout:
            for char in row:
                if char is None:
                    yield self._create_empty_item()
                else:
                    yield self._create_char_item(char)
            # Fill out a short last row, so the controls start on a row of
            # their own.
            for _ in range(KEY_COLUMNS - len(row)):
                yield self._create_empty_item()

        yield from self.generate_default_buttons()

        for injector in self.button_injectors:
            yield from injector(self)

    def generate_default_buttons(
        self,
    ) -> Generator[MenuItem[InputMenuObj], None, None]:
        """Yield the core control buttons for the input menu."""
        yield MenuItem(
            self.render_text("←"),
            None,
            None,
            InputMenuObj(self.backspace),
        )

        yield MenuItem(
            self.render_text("END"),
            None,
            None,
            InputMenuObj(self.confirm),
        )

        if self.random:
            yield self._create_empty_item()
            yield MenuItem(
                self.render_text(T.translate("random").upper()),
                None,
                None,
                InputMenuObj(self.pick_random),
            )

    def _place_cursor(self) -> None:
        """
        The cursor is centred on each key; offset it so its middle lines up
        with the Arbata capitals (1 nominal px above them, 2 below), as in
        the bag, and leave a pixel between it and the key.
        """
        arrow = self.cursor_controller.arrow
        # 1 nominal px clear of the key's glyph box.
        arrow.x_offset = -self.client.context.scaling.scale_int(1)
        row = self.font.render("H", False, self.font_color)
        caps = row.get_bounding_rect()
        arrow.y_offset = (
            caps.top
            - self.client.context.scaling.scale_int(1)
            + arrow.rect.height // 2
            - row.get_height() // 2
        )

    def render_text(self, text: str) -> Surface:
        """Text drawn at Arbata's pixel size: no shadow, no anti-aliasing."""
        return self.font.render(text, False, self.font_color)

    def render_key(self, char: str) -> Surface:
        """
        A key: its glyph centred, on whole nominal pixels, in a fixed-width
        box, so the keyboard's columns line up however wide each glyph is.
        """
        scale_int = self.client.context.scaling.scale_int
        glyph = self.render_text(char)
        ink = glyph.get_bounding_rect()
        box = Surface((scale_int(KEY_BOX_WIDTH), glyph.get_height()), SRCALPHA)
        ink_width = ink.width // scale_int(1)
        ink_left = ink.left // scale_int(1)
        left = (KEY_BOX_WIDTH - ink_width) // 2 - ink_left
        box.blit(glyph, (scale_int(left), 0))
        return box

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        if event.button in (buttons.A, intentions.SELECT):
            self._handle_select_event(event)
            return None

        if event.pressed and event.button == events.BACKSPACE:
            self._handle_backspace_event()
            return None

        if event.pressed and event.button == events.UNICODE:
            self._handle_unicode_event(event.value)
            return None

        return super().process_event(event)

    def empty(self) -> None:
        """Handler for empty character slots (no action)."""

    def backspace(self) -> None:
        """Remove the last character from the input string."""
        self.input_controller.backspace()
        self.update_text_area()
        self.update_char_counter()

    def add_input_char_and_pop(self, char: str) -> None:
        """Add character from variant dialog and close the variant menu."""
        self.leaving_char_variant_dialog = True
        self.input_controller.add_char(char)
        self.update_text_area()
        self.update_char_counter()
        self.client.pop_state()

    def add_input_char(self, char: str) -> None:
        """Add character to input string or show alert if limit exceeded."""
        if self._suppress_first_event:
            self._suppress_first_event = False
            return

        if self.input_controller.add_char(char):
            self.update_text_area()
            self.update_char_counter()
        else:
            self.input_display.update_input_string(T.translate("alert_text"))

    def _slots(self) -> int | None:
        """
        How many fixed slots the input is shown in: one per character when
        the limit is short enough to show them all, else none.
        """
        limit = self.input_controller.char_limit
        return limit if limit <= 20 else None

    def update_text_area(self) -> None:
        """Update the text area to reflect the current input string."""
        self.input_display.update_input_string(
            self.input_controller.current_string, slots=self._slots()
        )

    def update_char_counter(self) -> None:
        """Update the character count display."""
        self.input_display.update_char_counter(
            self.input_controller.remaining_chars
        )

    def confirm(self) -> None:
        """Trigger the input confirmation and invoke callback."""
        final_input_string = self.input_controller.current_string
        if not final_input_string and self.char_limit > 0:
            return
        if self.callback is None:
            raise ValueError("Callback function not provided!")
        self.callback(final_input_string)
        self.client.pop_state(self)

    def pick_random(self) -> None:
        """Assign a random name based on gender and language preferences."""
        gender = local_session.player.gender or "neutral"
        language = T.get_current_language().lower()
        fallback_language = self.client.config.locale.slug.lower()
        random_name = self.name_loader.get_random_name(
            gender, language, fallback_language
        )
        self.input_controller.set_string(random_name)
        self.update_text_area()
        self.update_char_counter()

    def _create_empty_item(self) -> MenuItem[InputMenuObj]:
        """Create a disabled menu item representing an empty key."""
        empty = MenuItem(
            self.render_text(" "),
            None,
            None,
            InputMenuObj(self.empty),
        )
        empty.enabled = False
        return empty

    def _create_char_item(self, char: str) -> MenuItem[InputMenuObj]:
        """Create a character key menu item."""
        return MenuItem(
            self.render_key(char),
            None,
            None,
            InputMenuObj(partial(self.add_input_char, char), char),
        )

    def _handle_select_event(self, event: PlayerInput) -> None:
        """Handle selection input on a menu item."""
        menu_item = self.get_selected_item()
        if menu_item is None:
            return

        if event.triggered:
            if self.leaving_char_variant_dialog:
                self.leaving_char_variant_dialog = False
                if menu_item.game_object.char:
                    self.input_controller.add_char(menu_item.game_object.char)
                    self.update_text_area()
                    self.update_char_counter()
            else:
                menu_item.game_object()

        elif event.held and event.hold_time > self.client.config.fps:
            base_char = menu_item.game_object.char
            if base_char:
                variants = self.char_manager.get_char_variants(base_char)
                all_variants = [base_char] + list(variants)

                actions = {
                    c: partial(self.add_input_char_and_pop, c)
                    for c in all_variants
                }
                options = create_choice_options(actions)

                menu = MenuOptions(options)
                open_choice_dialog(client=self.client, menu=menu)

    def _handle_backspace_event(self) -> None:
        """Handle the backspace key event."""
        self.backspace()

    def _handle_unicode_event(self, char: str) -> None:
        """Handle unicode character input event."""
        if self.char_manager.is_valid_input_char(char):
            self.add_input_char(char)
