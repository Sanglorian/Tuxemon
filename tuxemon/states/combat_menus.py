# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Generator
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from pygame import SRCALPHA
from pygame.font import Font
from pygame.rect import Rect
from pygame.surface import Surface
from pygame.transform import scale as pg_scale

from tuxemon.combat.menu_visibility import MenuProfiles
from tuxemon.db import EffectPhase, SpeedLabel, State
from tuxemon.graphics import (
    ColorLike,
    load_and_scale,
    load_image,
    scale_surface,
)
from tuxemon.item.filter import ItemFilter
from tuxemon.locale.locale import T
from tuxemon.menu.interface import MenuItem
from tuxemon.menu.menu import Menu, PopUpMenu
from tuxemon.monster.monster import Monster
from tuxemon.platform.const import buttons, intentions
from tuxemon.sprite import Sprite
from tuxemon.states.item_menu import ItemMenuState
from tuxemon.states.monster_menu import MonsterMenuState
from tuxemon.technique.technique import Technique
from tuxemon.tools import open_dialog
from tuxemon.ui.combat_bar import (
    ACTION_COLUMNS,
    ACTION_PANEL_RECT,
    BAR_RECT,
    CURSOR_GAP,
    CURSOR_RAISE,
    STAT_LABEL_COLOR,
    TECHNIQUE_COLUMNS,
    UNAVAILABLE_COLOR,
    bar_cells,
    bar_font,
    make_bar_text_area,
    minimal_font,
    text_unit,
)
from tuxemon.ui.graphic_box import GraphicBox
from tuxemon.ui.pixel_text import blit_text, cap_offset, render_label

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.entity.npc import NPC
    from tuxemon.item.item import Item
    from tuxemon.platform.events import PlayerInput
    from tuxemon.session import Session
    from tuxemon.states.combat_state import CombatState

logger = logging.getLogger(__name__)


MenuGameObj = Callable[[], None]
ItemT = TypeVar("ItemT")

# The technique details pop-up, above the bar on the left, in nominal px.
DETAILS_RECT = (0, 74, 104, 34)
DETAILS_BORDER = "gfx/borders/borders-thin.png"
# Inside the pop-up: the top left of the range badge's row, the right edge
# of the speed icon, the gap after the range badge and between type icons,
# and the stats' rows (capital tops) and columns.
DETAILS_ICONS_POS = (7, 5)
DETAILS_ICONS_RIGHT = 97
DETAILS_ICON_GAP = 3
DETAILS_TYPE_GAP = 1
DETAILS_STAT_ROWS = (18, 24)
DETAILS_STAT_COLUMNS = (7, 57)
DETAILS_LABEL_GAP = 3


class BarGridMenu(Menu[ItemT]):
    """
    A menu of up to four labels in a 2 x 2 grid on the bottom bar's rows.

    Labels are drawn at nominal size in Arbata and scaled up whole, and the
    cursor jumps between them, so everything stays on the pixel grid.
    """

    name: ClassVar[str] = "BarGridMenu"
    # (left, capital top) of each label, in nominal px.
    cells: ClassVar[list[tuple[int, int]]] = []

    def __init__(self, client: BaseClient, **kwargs: Any) -> None:
        super().__init__(client=client, **kwargs)
        scale_int = self.client.context.scaling.scale_int
        arrow = self.cursor_controller.arrow
        arrow.x_offset = -scale_int(CURSOR_GAP)
        # A label is a line of the font tall, with its capitals
        # label_cap_row rows down; the arrow's top sits CURSOR_RAISE above
        # the capitals.
        arrow.y_offset = (
            arrow.rect.height // 2
            - scale_int(CURSOR_RAISE)
            + self.label_cap_row * self.label_scale
            - self.label_font.get_height() * self.label_scale // 2
        )

    def setup_resources(self) -> None:
        super().setup_resources()
        locale = self.client.config.locale
        scaling = self.client.context.scaling
        unit = text_unit(locale, scaling)
        self.label_font: Font = bar_font(locale, unit)
        # How much labels are scaled up once drawn.
        self.label_scale = scaling.scale_int(1) // unit
        self.label_cap_row = cap_offset(self.label_font)

    def render_label(
        self, text: str, color: ColorLike | None = None
    ) -> Surface:
        return render_label(
            self.label_font,
            text,
            color or self.font_color,
            self.label_scale,
        )

    def calc_menu_items_rect(self) -> Rect:
        # Labels are placed by cells, in screen coordinates.
        return Rect((0, 0), self.client.context.resolution)

    def arrange_items(self) -> None:
        super().arrange_items()
        scale_point = self.client.context.scaling.scale_point
        items = list(self.menu_items)
        if len(items) > len(self.cells):
            logger.warning(
                f"{self.name} has room for {len(self.cells)} items, "
                f"not {len(items)}"
            )
        for item, (left, cap_top) in zip(items, self.cells):
            x, y = scale_point((left, cap_top))
            item.rect.topleft = (x, y - self.label_cap_row * self.label_scale)

    def change_selection(self, index: int, animate: bool = True) -> None:
        # The cursor jumps, so it never stops between pixels.
        super().change_selection(index, animate=False)


class MainCombatMenuState(BarGridMenu[MenuGameObj], PopUpMenu[MenuGameObj]):
    """
    Main menu for combat: Fight, Item, Swap, Run

    TODO: there needs to be more general use registers in the combat state to
    query what player is doing what. There's lots of spaghetti right now.
    """

    name: ClassVar[str] = "MainCombatMenuState"
    escape_key_exits = False
    columns = 2
    cells = bar_cells(ACTION_COLUMNS)

    def __init__(
        self,
        client: BaseClient,
        session: Session,
        combat: CombatState,
        character: NPC,
        monster: Monster,
        **kwargs: Any,
    ) -> None:
        super().__init__(client=client, **kwargs)
        self.rect = self.calculate_menu_rectangle()
        self.session = session
        self.combat_session = self.client.combat_session
        self.combat = combat
        self.character = character
        self.monster = monster
        self.party = self.combat_session.field_monsters.get_monsters(
            self.character
        )
        if self.character == self.combat_session.left_player:
            self.enemy = self.combat_session.right_player
            self.opponents = self.combat_session.field_monsters.get_monsters(
                self.enemy
            )
        if self.character == self.combat_session.right_player:
            self.enemy = self.combat_session.left_player
            self.opponents = self.combat_session.field_monsters.get_monsters(
                self.enemy
            )
        params = {"name": monster.name}
        message = T.format("combat_monster_choice", params)
        self.event_bus.publish("combat_dialog", message=message, prompt=True)

    def calculate_menu_rectangle(self) -> Rect:
        scaling = self.client.context.scaling
        return Rect(scaling.scale_tuple(ACTION_PANEL_RECT))

    def shutdown(self) -> None:
        # The prompt has been answered: take it down with the menu.
        self.combat.take_down_prompt()
        super().shutdown()

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        """Back returns to the previous monster's choice, if there is one."""
        if (
            event.button in (buttons.B, buttons.BACK, intentions.MENU_CANCEL)
            and event.pressed
            and self.combat.undo_last_decision()
        ):
            self.client.remove_state_by_name("MainCombatMenuState")
            return None
        return super().process_event(event)

    def get_menu_profile(self) -> tuple[dict[str, str], dict[str, bool]]:
        if self.combat_session.is_trainer_battle:
            return MenuProfiles.default_trainer_battle()
        else:
            return MenuProfiles.default_monster_battle()

    def initialize_items(self) -> Generator[MenuItem[MenuGameObj], None, None]:
        menu_map, default_visibility = self.get_menu_profile()
        visibility_map = default_visibility.copy()
        visibility_map.update(self.combat_session.menu_visibility_map)

        if self.enemy.combat.forfeit:
            visibility_map["menu_forfeit"] = True

        # Hide Item if no usable items
        items_filtered = ItemFilter(self.character.items)
        items_filtered.set_filter_combat_targets(
            self.session, self.character.monsters, self.opponents
        )
        if not items_filtered.items:
            visibility_map["menu_item"] = False

        # Hide Swap if no valid swap targets
        if not self.can_swap_any(self.character):
            visibility_map["menu_monster"] = False

        # Yield menu items
        for key, method_name in menu_map.items():
            callback = getattr(self, method_name)
            visible = visibility_map.get(key, False)
            foreground = UNAVAILABLE_COLOR if not visible else None

            yield MenuItem(
                self.render_label(T.translate(key), foreground),
                T.translate(key),
                None,
                callback,
                visible,
            )

    def forfeit(self) -> None:
        """
        Cause player to forfeit from the trainer battles.
        """
        forfeit = Technique.create("menu_forfeit")
        self.client.remove_state_by_name("MainCombatMenuState")
        self.combat_session.enqueue_action(
            self.monster, forfeit, self.opponents[0]
        )

    def run(self) -> None:
        """
        Cause player to run from the wild encounters.
        """
        run = Technique.create("menu_run")
        status = self.monster.status.current_status
        message = status.name.lower() if status else ""
        if not run.validate_monster(self.session, self.monster):
            params = {
                "monster": self.monster.name,
                "status": message,
            }
            msg = T.format("combat_player_run_status", params)
            open_dialog(self.client, [msg], dialog_speed="max")
            return
        self.client.remove_state_by_name("MainCombatMenuState")
        self.combat_session.enqueue_action(
            self.monster, run, self.opponents[0]
        )

    def can_swap_any(self, character: NPC) -> bool:
        """Return True if the character has at least one valid swap target."""
        active = self.combat_session.active_monsters
        tracker = self.combat_session.swap_tracker

        for mon in character.monsters:
            if mon.is_fainted:
                continue
            if mon in active:
                continue
            if not tracker.can_swap(mon):
                continue
            return True

        return False

    def open_swap_menu(self) -> None:
        """Open menus to swap monsters in party."""

        def swap_it(menuitem: MenuItem[Monster | None]) -> None:
            added = menuitem.game_object

            if added is None:
                return

            swap = Technique.create("swap")
            status = self.monster.status.current_status
            message = status.name.lower() if status else ""

            if not swap.validate_monster(self.session, self.monster):
                params = {
                    "monster": self.monster.name,
                    "status": message,
                }
                msg = T.format("combat_player_swap_status", params)
                open_dialog(self.client, [msg], dialog_speed="max")
                return

            self.combat_session.swap_tracker.register(added)
            self.combat_session.enqueue_action(self.monster, swap, added)
            self.client.pop_state()
            self.client.pop_state()

        def validate_monster(mon: Monster) -> bool:
            if mon.is_fainted:
                return False
            if mon in self.combat_session.active_monsters:
                return False
            if not self.combat_session.swap_tracker.can_swap(mon):
                return False
            return True

        def validate(mon: Monster | None) -> bool:
            if mon is None:
                return False
            return validate_monster(mon)

        menu = self.client.push_state(
            MonsterMenuState(
                self.client,
                self.character.monsters,
                on_selection=swap_it,
                is_valid_entry=validate,
            )
        )
        menu.anchor("bottom", self.rect.top)
        menu.anchor("right", self.client.context.rect.right)

    def open_item_menu(self) -> None:
        """Open menu to choose item to use."""

        def choose_item() -> None:
            # open menu to choose item
            items_filtered = ItemFilter(self.character.items)
            items_filtered.set_filter_combat_targets(
                self.session, self.character.monsters, self.opponents
            )
            self.client.push_state(
                ItemMenuState(
                    self.client,
                    character=self.character,
                    source=self.name,
                    item_filter=items_filtered,
                    on_selection=choose_target,
                    is_valid_entry=validate_item,
                )
            )

        def choose_target(menu_item: MenuItem[Item]) -> None:
            # open menu to choose target of item
            item = menu_item.game_object
            self.client.remove_state_by_name("ItemMenuState")
            if State["MainCombatMenuState"] in item.usable_in:
                if item.behaviors.throwable:
                    enemy = self.opponents[0]
                    surface = Surface(self.rect.size)
                    mon = MenuItem(surface, None, None, enemy)
                    enqueue_item(item, mon)
                else:
                    self.client.push_state(
                        MonsterMenuState(
                            self.client,
                            self.character.monsters,
                            on_selection=partial(enqueue_item, item),
                            is_valid_entry=partial(validate, item),
                        )
                    )

        def validate_item(item: Item | None) -> bool:
            if item and item.behaviors.throwable:
                for opponent in self.opponents:
                    if not item.validate_monster(self.session, opponent):
                        return False
                return True
            return True

        def validate(item: Item, monster: Monster | None) -> bool:
            if monster is None:
                return False
            return item.validate_monster(self.session, monster)

        def enqueue_item(
            item: Item, menu_item: MenuItem[Monster | None]
        ) -> None:
            target = menu_item.game_object
            if target is None:
                return

            # check target status
            status = target.status.current_status
            if status:
                result_status = status.use(
                    self.session, EffectPhase.ENQUEUE_ITEM
                )
                if result_status.extras:
                    templates = [
                        T.translate(extra) for extra in result_status.extras
                    ]
                    template = "\n".join(templates)
                    open_dialog(self.client, [template], dialog_speed="max")
                    return

            # enqueue the item
            self.combat_session.enqueue_action(self.character, item, target)
            self.character.battle_last_used_item_slug = item.slug

            # close all the open menus
            self.client.remove_state_by_name("MainCombatMenuState")
            if not item.behaviors.throwable:
                self.client.remove_state_by_name("MonsterMenuState")

        choose_item()

    def open_technique_menu(self) -> None:
        """Open menus to choose a Technique to use."""

        def choose_technique() -> None:
            menu = CombatTechniqueMenuState(
                self.client,
                session=self.session,
                monster=self.monster,
                opponents=self.opponents,
            )
            menu.on_selection_callback = choose_target
            self.client.push_state(menu)

        def choose_target(menu_item: MenuItem[Technique]) -> None:
            # open menu to choose target of technique
            technique = menu_item.game_object

            # ask the player to pick an enemy only when the technique needs one
            if len(self.opponents) > 1 and technique.targets_enemy():
                self.client.push_state(
                    CombatTargetMenuState(
                        client=self.client,
                        combat=self.combat,
                        character=self.character,
                        monster=self.monster,
                        technique=technique,
                        on_selection=partial(enqueue_technique, technique),
                    )
                )
            else:
                enemy = self.opponents[0]
                surface = Surface(self.rect.size)
                if technique.target["own_monster"]:
                    mon = MenuItem(surface, None, None, self.monster)
                else:
                    mon = MenuItem(surface, None, None, enemy)
                enqueue_technique(technique, mon)

        def enqueue_technique(
            technique: Technique,
            menu_item: MenuItem[Monster],
        ) -> None:
            # enqueue the technique
            target = menu_item.game_object

            # Check if the technique can be used on the target
            if not technique.validate_monster(self.session, target):
                params = {"name": technique.name}
                msg = T.format("cannot_use_tech_monster", params)
                open_dialog(self.client, [msg], dialog_speed="max")
                return

            if technique.has_effect("damage") and target == self.monster:
                params = {"name": technique.name}
                msg = T.format("combat_target_itself", params)
                open_dialog(self.client, [msg], dialog_speed="max")
                return

            # Pre-check the technique for validity
            self.combat_session.set_variable("action_tech", technique.slug)
            technique = self.combat_session.pre_checking(
                self.session, self.monster, technique, target
            )

            # Enqueue the action
            self.combat_session.enqueue_action(self.monster, technique, target)

            # close all the open menus
            if len(self.opponents) > 1:
                self.client.remove_state_by_name("CombatTargetMenuState")
            self.client.remove_state_by_name("CombatTechniqueMenuState")
            self.client.pop_state(self)

        choose_technique()


class CombatTechniqueMenuState(BarGridMenu[Technique]):
    """
    The monster's techniques, in a 2 x 2 grid across the whole bottom bar,
    with the selected one's details in a pop-up above the bar.
    """

    name: ClassVar[str] = "CombatTechniqueMenuState"
    columns = 2
    cells = bar_cells(TECHNIQUE_COLUMNS)

    def __init__(
        self,
        client: BaseClient,
        session: Session,
        monster: Monster,
        opponents: list[Monster],
        **kwargs: Any,
    ) -> None:
        super().__init__(client=client, **kwargs)
        self.rect = Rect(self.client.context.scaling.scale_tuple(BAR_RECT))
        self.session = session
        self.monster = monster
        self.opponents = opponents
        self.details = Sprite()
        self.details.image = Surface((1, 1), SRCALPHA)
        self.details.rect = Rect(0, 0, 1, 1)
        self.sprites.add(self.details, layer=200)
        self.stats_font = minimal_font(self.client.config.locale)
        self.details_border = GraphicBox(
            Rect(0, 0, 1, 1),
            load_image(DETAILS_BORDER),
            color=self.background_color,
        )

    def initialize_items(self) -> Generator[MenuItem[Technique], None, None]:
        usable_moves = self.monster.moves.get_usable_moves(
            self.session, self.opponents
        )

        # No usable moves: offer only the fallbacks (such as skipping).
        if not usable_moves:
            for fallback in self.monster.moves.get_fallback_moves():
                yield MenuItem(
                    self.render_label(fallback.name), None, None, fallback
                )
            return

        for tech in self.monster.moves.get_moves():
            usable = any(
                tech.can_use(self.session, opponent)
                for opponent in self.opponents
            )
            label = tech.name
            if not usable and tech.is_recharging:
                label = f"{tech.name} ({tech.cooldown.remaining})"
            color = None if usable else UNAVAILABLE_COLOR
            yield MenuItem(
                self.render_label(label, color), None, None, tech, usable
            )

    def on_menu_selection_change(self) -> None:
        super().on_menu_selection_change()
        item = self.get_selected_item()
        if item is None:
            return
        scaling = self.client.context.scaling
        self.details.image = scale_surface(
            self.render_details(item.game_object), scaling.scale_int(1)
        )
        self.details.rect = self.details.image.get_rect(
            topleft=scaling.scale_point(DETAILS_RECT[:2])
        )

    def render_details(self, technique: Technique) -> Surface:
        """The details pop-up for a technique, at nominal size."""
        size = DETAILS_RECT[2:]
        surface = Surface(size, SRCALPHA)
        box = Rect((0, 0), size)
        self.details_border.draw(surface, box)

        left, top = DETAILS_ICONS_POS
        x = left
        range_icon = load_icon(
            f"gfx/ui/icons/range/{technique.range.name.lower()}.png"
        )
        if range_icon:
            surface.blit(range_icon, (x, top + 1))
            x += range_icon.get_width() + DETAILS_ICON_GAP

        for element in technique.types.current[:2]:
            icon = load_icon(
                f"gfx/ui/icons/element/{element.slug}_type_small.png"
            )
            if icon:
                surface.blit(icon, (x, top - 1))
                x += icon.get_width() + DETAILS_TYPE_GAP

        speed = SpeedLabel.from_numeric(technique.speed).value
        speed_icon = load_icon(f"gfx/ui/icons/speed/{speed}.png")
        if speed_icon:
            surface.blit(
                speed_icon,
                speed_icon.get_rect(topright=(DETAILS_ICONS_RIGHT, top)),
            )

        power = int(technique.power * (7 + self.monster.level))
        # (label, value, row, column): Accuracy alone on the top row, so
        # the spelled-out labels fit two to a row below it.
        stats = (
            ("technique_accuracy", f"{int(technique.accuracy * 100)}%", 0, 0),
            ("technique_power", str(power) if power > 0 else "-", 1, 0),
            ("technique_recharge", str(technique.cooldown.duration), 1, 1),
        )
        for key, value, row, column in stats:
            stat_left = DETAILS_STAT_COLUMNS[column]
            stat_top = DETAILS_STAT_ROWS[row]
            label = T.translate(key).upper()
            label_width = blit_text(
                surface,
                self.stats_font,
                label,
                cap_top=stat_top,
                left=stat_left,
                color=STAT_LABEL_COLOR,
            )
            blit_text(
                surface,
                self.stats_font,
                value,
                cap_top=stat_top,
                left=stat_left + label_width + DETAILS_LABEL_GAP,
                color=self.font_color,
            )
        return surface


def load_icon(path: str) -> Surface | None:
    """An unscaled icon, or None (logged) if it can't be loaded."""
    try:
        return load_image(path)
    except Exception as e:
        logger.error(f"Could not load icon {path}: {e}")
        return None


class CombatTargetMenuState(Menu[Monster]):
    """Menu for selecting targets of techniques and items."""

    name: ClassVar[str] = "CombatTargetMenuState"
    transparent = True

    def __init__(
        self,
        client: BaseClient,
        combat: CombatState,
        character: NPC,
        monster: Monster,
        technique: Technique,
        *,
        on_selection: Callable[[MenuItem[Monster]], None] | None = None,
        is_valid_entry: Callable[[Monster | None], bool] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(client=client, **kwargs)
        self.character = character
        self.monster = monster
        self.combat = combat
        self.combat_session = self.client.combat_session
        self.technique = technique
        self._external_on_selection = on_selection
        self._external_is_valid_entry = is_valid_entry
        self.targeting_map: defaultdict[str, list[Monster]] = defaultdict(list)
        self._crosshairs_sprite: Sprite | None = None

        self._create_menu()

    def initialize_items(self) -> Generator[MenuItem[Monster], None, None]:
        """Generates menu items based on targeting rules for 2vs2 or 1vs2 combat."""
        self.targeting_map.clear()

        if self.technique.behaviors.bypasses_selection:
            if self.technique.target.get("enemy_monster"):
                for (
                    player,
                    monsters,
                ) in self.combat_session.field_monsters.get_all_monsters().items():
                    if player != self.character and monsters:
                        yield self._create_menu_item(monsters[0])
                        break
            else:
                yield self._create_menu_item(self.monster)
            return

        for (
            player,
            monsters,
        ) in self.combat_session.field_monsters.get_all_monsters().items():
            targeting_class = (
                "own_monster" if player == self.character else "enemy_monster"
            )
            self.targeting_map[targeting_class].extend(monsters)

            show = self.technique.target.get(targeting_class)
            if not show and targeting_class == "enemy_monster":
                show = self.technique.targets_enemy()
            if not show:
                continue

            for monster in monsters:
                yield self._create_menu_item(monster)

    def _create_menu_item(self, monster: Monster) -> MenuItem[Monster]:
        """Creates a menu item for a given monster."""
        sprite = self.combat.sprite_map.get_sprite(monster)
        if sprite is None:
            raise KeyError(f"Sprite not found for entity: {monster.name}")
        prompt = T.format(
            "combat_target_prompt",
            {"name": self.technique.name, "target": monster.name},
        )
        item = MenuItem(self.surface, None, prompt, monster)
        item.rect = sprite.rect.copy()
        item.rect.inflate_ip(self.factor, self.factor)
        return item

    def _create_menu(self) -> None:
        """Sets up the menu UI."""
        scaling = self.client.context.scaling
        rect = Rect(scaling.scale_tuple(BAR_RECT))

        self.window = GraphicBox(
            rect,
            load_and_scale(self.borders_filename),
            color=self.background_color,
        )
        self.sprites.add(self.window, layer=100)

        # The prompt goes on the bar's rows, like the combat dialog.
        self.text_area = make_bar_text_area(
            self.client.config.locale, self.font_color, scaling
        )
        self.sprites.add(self.text_area, layer=100)

        self.surface = Surface(self.window.rect.size, SRCALPHA)
        self.border = GraphicBox(
            Rect(0, 0, 1, 1),
            load_and_scale(self.borders_filename),
        )

    def determine_target(self) -> None:
        """Finds the best target based on technique settings."""
        for target_tag, target_value in self.technique.target.items():
            if target_value:
                for target in self.targeting_map.get(target_tag, []):
                    menu_item = self.search_items(target)
                    if menu_item and menu_item.enabled:
                        self.selected_index = self.menu_items.sprites().index(
                            menu_item
                        )
                        return

    def refresh_layout(self, *, mutate: bool = True) -> Rect:
        """Updates layout after determining the target."""
        self.determine_target()
        return super().refresh_layout(mutate=mutate)

    def _update_borders(self) -> None:
        """Shows crosshairs over the currently selected monster in 2vs2/1vs2 combat."""
        for sprite in self.menu_items:
            sprite.image.fill((0, 0, 0, 0))

        if self._crosshairs_sprite is not None:
            self._crosshairs_sprite.kill()
            self._crosshairs_sprite = None

        if selected := self.get_selected_item():
            monster = selected.game_object
            pos = self.combat.sprite_map.get_sprite(monster)
            if pos is None:
                return

            s = self.client.context.scaling.scale_int(64)
            crosshairs_image = pg_scale(
                load_image("gfx/ui/combat/crosshairs.png"), (s, s)
            )
            spr = Sprite()
            spr.image = crosshairs_image
            spr.rect = crosshairs_image.get_rect(center=pos.rect.center)
            self.sprites.add(spr, layer=101)
            self._crosshairs_sprite = spr

            if selected.description:
                self.dialog.alert(selected.description, self.text_area)

    def update_cursor_visibility(self) -> None:
        self.hide_cursor()

    def on_open(self) -> None:
        items = [i for i in self.menu_items if i.enabled]
        if len(items) == 1:
            self.on_menu_selection(items[0])

    def on_menu_selection_change(self) -> None:
        """Handles border updates when selection changes."""
        self.hide_cursor()
        self._update_borders()

    def on_menu_selection(self, item: MenuItem[Monster]) -> None:
        if self._external_on_selection:
            return self._external_on_selection(item)

    def is_valid_entry(self, monster: Monster | None) -> bool:
        if self._external_is_valid_entry:
            return self._external_is_valid_entry(monster)
        return monster is not None
