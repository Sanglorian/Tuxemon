# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar
from uuid import UUID

from pygame_menu.locals import ALIGN_CENTER, ALIGN_LEFT, POSITION_EAST
from pygame_menu.menu import Menu

from tuxemon.item.filter import ItemFilter
from tuxemon.item.item import Item
from tuxemon.locale.locale import T
from tuxemon.menu.interface import MenuItem
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    apply_arbata,
    apply_pixel_shadow,
    spread_on_pixel_grid,
    uses_arbata,
)
from tuxemon.menu.theme import get_theme
from tuxemon.menu.transitions import SlideRight
from tuxemon.state.state import State
from tuxemon.states.item_menu import ItemMenuState
from tuxemon.tools import open_choice_dialog, open_dialog
from tuxemon.ui.menu_options import MenuOptions, create_choice_options

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC


MenuGameObj = Callable[[], object]


class ItemActionHandler:
    def __init__(
        self,
        client: BaseClient,
        char: NPC,
        box_name: str,
        source_state: str,
    ) -> None:
        self.client = client
        self.char = char
        self.box_name = box_name
        self.source_state = source_state
        self.item_boxes = char.item_boxes

    def take(self, item: Item, quantity: int) -> None:
        self._clear_states("ChoiceState", self.source_state)

        diff = item.quantity - quantity
        retrieve = self.char.bag.find_item(item.slug)

        if diff <= 0:
            self.item_boxes.remove_from_box("item", None, item)
        else:
            item.set_quantity(diff)

        if retrieve:
            retrieve.increase_quantity(quantity)
        else:
            new_item = Item.create(item.slug)
            self.char.bag.add_item(new_item, quantity)

        open_dialog(
            self.client,
            [
                T.format(
                    "menu_storage_take_item",
                    {"name": item.name, "nr": quantity},
                )
            ],
            dialog_speed="max",
        )

    def move(
        self, item: Item, target_box: str, all_box_ids: list[str]
    ) -> None:
        self._clear_states("ChoiceState")
        if len(all_box_ids) >= 2:
            self._clear_states(self.source_state)
        self.item_boxes.move_item(self.box_name, target_box, item)

    def discard(self, item: Item, quantity: int) -> None:
        self._clear_states("ChoiceState", self.source_state)

        diff = item.quantity - quantity
        if diff <= 0:
            self.item_boxes.remove_from_box("item", self.box_name, item)
        else:
            item.set_quantity(diff)

        open_dialog(
            self.client,
            [
                T.format(
                    "item_discarded",
                    {"name": item.name, "nr": quantity},
                )
            ],
            dialog_speed="max",
        )

    def _clear_states(self, *state_names: str) -> None:
        for name in state_names:
            self.client.state_manager.remove_state_by_name(name)


class ItemTakeState(ItemMenuState):
    """
    Shows all items currently in a storage locker. Selecting one opens its
    options: take it into the bag, move it to another locker or discard it.

    It is laid out exactly like the bag, listing the locker's items instead
    of the bag's.
    """

    name: ClassVar[str] = "ItemTakeState"

    def __init__(
        self, client: BaseClient, box_name: str, character: NPC, **kwargs: Any
    ) -> None:
        self.box_name = box_name
        self.item_boxes = character.item_boxes
        super().__init__(
            client=client,
            character=character,
            source=self.name,
            item_filter=ItemFilter(self.item_boxes.get_items(box_name)),
            **kwargs,
        )
        self.handler = ItemActionHandler(
            self.client, self.char, self.box_name, self.name
        )
        # Start at the top, not at the bag's last-used item.
        self._cursor_positioned = True

    def on_menu_selection(self, menu_item: MenuItem[Item]) -> None:
        item = menu_item.game_object
        self.locker_options(item.instance_id.hex, self.handler)

    def locker_options(
        self, instance_id: str, handler: ItemActionHandler
    ) -> None:
        iid = UUID(instance_id)
        itm = self.item_boxes.get_items_by_iid(iid)
        if itm is None:
            logger.error(f"Item {iid} not found")
            return

        box_ids = [
            key
            for key in self.item_boxes.item_boxes
            if not self.item_boxes.is_box_hidden(key, "item")
        ]
        lockers = [key for key in box_ids if key != self.box_name]

        def take_callback(quantity: int) -> None:
            handler.take(itm, quantity)

        def discard_callback(quantity: int) -> None:
            handler.discard(itm, quantity)

        def change_callback() -> None:
            actions = {
                box: partial(handler.move, itm, box, box_ids)
                for box in lockers
            }
            options = create_choice_options(actions)
            open_choice_dialog(
                self.client,
                menu=MenuOptions(options),
                escape_key_exits=True,
            )

        def push_quantity_menu(
            callback: Callable[[int], None], max_quantity: int
        ) -> Callable[[], None]:
            def inner() -> None:
                self.client.push_state(
                    "NumberPickerState",
                    min_value=1,
                    max_value=max_quantity,
                    callback=callback,
                )

            return inner

        actions = {
            "take": push_quantity_menu(take_callback, itm.quantity),
        }
        if len(box_ids) >= 2:
            actions["change"] = change_callback
        # Key items can't be thrown away.
        if not itm.is_key_item:
            actions["item_menu_discard"] = push_quantity_menu(
                discard_callback, itm.quantity
            )

        menu_options = create_choice_options(actions)
        open_choice_dialog(
            self.client,
            menu=MenuOptions(menu_options),
            escape_key_exits=True,
        )


class ItemBoxState(PygameMenuState):
    """Menu to choose an item box."""

    name: ClassVar[str] = "ItemBoxState"

    def __init__(
        self, client: BaseClient, character: NPC, **kwargs: Any
    ) -> None:
        width, height = client.context.resolution

        super().__init__(
            client=client, height=height, transition=SlideRight(), **kwargs
        )

        self.char = character

        # Like the Esc menu it slides in beside, this uses Arbata on a
        # private copy of the theme, set before the menu is built. Locales
        # with their own font (e.g. CJK, which Arbata lacks) keep it.
        locale = self.client.config.locale
        self.pixel_perfect = uses_arbata(locale)
        if self.pixel_perfect:
            scale = self.client.context.scaling.scale_int(1)
            theme = get_theme(self.client.context.scaling).copy()
            # The entries draw their own pixel shadow (see add_menu_items).
            apply_arbata(theme, locale, self.font_type, scale)
            theme.widget_alignment = ALIGN_LEFT
            self._menu_config["theme"] = theme

        menu_items_map = self.get_menu_items_map()
        self.add_menu_items(self.menu, menu_items_map)

    def add_menu_items(
        self,
        menu: Menu,
        items: Sequence[tuple[str, MenuGameObj]],
    ) -> None:
        pixel_perfect = self.pixel_perfect
        scale = self.client.context.scaling.scale_int(1)
        if not pixel_perfect:
            menu.add.vertical_fill()
        for key, callback in items:
            num_itms = self.char.item_boxes.get_items(key)
            sum_total = []
            for ele in num_itms:
                sum_total.append(ele.quantity)
            box_label = T.translate(key).upper()
            label = f"{box_label} (T{len(num_itms)}-I{sum(sum_total)})"
            menu.add.button(label, callback)
            if not pixel_perfect:
                menu.add.vertical_fill()

        if pixel_perfect:
            apply_pixel_shadow(menu.get_widgets(), scale)

        width, height = self.client.context.resolution
        widgets_size = menu.get_size(widget=True)
        b_width, b_height = menu.get_scrollarea().get_border_size()
        menu.resize(
            widgets_size[0],
            height - 2 * b_height,
            position=(width + b_width, b_height, False),
        )
        if pixel_perfect:
            # Vertical fills split the spare space into fractions of a
            # nominal pixel; spread the entries on the grid instead.
            spread_on_pixel_grid(menu, height - 2 * b_height, scale)

    def get_menu_items_map(self) -> Sequence[tuple[str, MenuGameObj]]:
        """
        Return a list of menu options and callbacks, to be overridden by
        class descendants.
        """
        return []

    def change_state(self, state: str, **kwargs: Any) -> partial[State]:
        return partial(self.client.replace_state, state, **kwargs)


class ItemStorageState(ItemBoxState):
    """Menu to choose a box, which you can then take an item from."""

    name: ClassVar[str] = "ItemStorageState"

    def __init__(self, client: BaseClient, *args: Any, **kwargs: Any):
        super().__init__(client, *args, **kwargs)

    def get_menu_items_map(self) -> Sequence[tuple[str, MenuGameObj]]:
        item_boxes = self.char.item_boxes
        menu_items_map = []
        for box_name, items in item_boxes.item_boxes.items():
            if not item_boxes.is_box_hidden(box_name, "item"):
                if not items:
                    menu_callback = partial(
                        open_dialog,
                        self.client,
                        [T.translate("menu_storage_empty_locker")],
                    )
                else:
                    menu_callback = self.change_state(
                        "ItemTakeState",
                        box_name=box_name,
                        character=self.char,
                    )
                menu_items_map.append((box_name, menu_callback))
        return menu_items_map


class ItemDropOffState(ItemBoxState):
    """Menu to choose a box, which you can then drop off an item into."""

    name: ClassVar[str] = "ItemDropOffState"

    def __init__(self, client: BaseClient, *args: Any, **kwargs: Any):
        super().__init__(client, *args, **kwargs)

    def get_menu_items_map(self) -> Sequence[tuple[str, MenuGameObj]]:
        item_boxes = self.char.item_boxes
        menu_items_map = []
        for box_name in item_boxes.item_boxes:
            if not item_boxes.is_box_hidden(box_name, "item"):
                menu_callback = self.change_state(
                    "ItemDropOff", box_name=box_name, character=self.char
                )
                menu_items_map.append((box_name, menu_callback))
        return menu_items_map


class ItemDropOff(ItemMenuState):
    """Shows all items in player's bag, puts it into box if selected."""

    name: ClassVar[str] = "ItemDropOff"

    def __init__(
        self,
        client: BaseClient,
        box_name: str,
        character: NPC,
        **kwargs: Any,
    ) -> None:
        items_filtered = ItemFilter(character.items)
        items_filtered.set_filter_all_visible()
        super().__init__(
            client=client,
            character=character,
            source=self.name,
            item_filter=items_filtered,
            **kwargs,
        )

        self.box_name = box_name
        self.char = character

    def on_menu_selection(
        self,
        menu_item: MenuItem[Item | None],
    ) -> None:
        game_object = menu_item.game_object
        assert game_object

        def deposit(itm: Item, quantity: int) -> None:
            self.client.pop_state(self)
            if quantity <= 0:
                return

            item_boxes = self.char.item_boxes
            box = item_boxes.get_items(self.box_name)

            retrieve = next((i for i in box if i.slug == itm.slug), None)
            stored = (
                item_boxes.get_items_by_iid(retrieve.instance_id)
                if retrieve
                else None
            )

            if stored:
                stored.increase_quantity(quantity)
            else:
                new_item = Item.create(itm.slug)
                new_item.set_quantity(quantity)
                item_boxes.add_item(self.box_name, new_item)

            self.char.bag.remove_item(itm, quantity)

        self.client.push_state(
            "NumberPickerState",
            min_value=1,
            max_value=game_object.quantity,
            callback=partial(deposit, game_object),
        )
