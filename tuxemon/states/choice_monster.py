# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from pygame import SRCALPHA
from pygame.surface import Surface
from pygame_menu.baseimage import BaseImage
from pygame_menu.locals import ALIGN_CENTER, POSITION_EAST
from pygame_menu.widgets import Label
from pygame_menu.widgets.core.widget import Widget
from pygame_menu.widgets.selection.highlight import HighlightSelection

from tuxemon.database.runtime import db
from tuxemon.db import MonsterModel
from tuxemon.locale.locale import T
from tuxemon.menu.menu import PygameMenuState
from tuxemon.menu.pixel_grid import (
    MENU_FRAME_WIDTH,
    PIXEL_SCROLLBAR_ARROW,
    PIXEL_SCROLLBAR_COLOR,
    apply_pixel_shadow,
    draw_pixel_art,
    finish_pixel_menu,
    setup_pixel_theme,
    uses_arbata,
)
from tuxemon.menu.theme import get_theme
from tuxemon.menu.transitions import PopInClamped
from tuxemon.monster.sprite import MonsterSpriteHandler, SpriteLoader
from tuxemon.platform.const import buttons
from tuxemon.platform.const.sizes import NATIVE_RESOLUTION
from tuxemon.session import local_session
from tuxemon.ui.menu_options import MenuOptions

if TYPE_CHECKING:
    from tuxemon.base_client import BaseClient
    from tuxemon.platform.events import PlayerInput


# Monster face ("menu") sprites are 24x24 art, shown at nominal scale.
MONSTER_FACE_SIZE = 24

# The pixel-perfect row of faces, in nominal px: the gap between faces (at
# most, and at least, before the row shows only some of them at a time),
# and the gap between a face and the marker under the selected one.
ROW_FACE_GAP = 16
ROW_FACE_MIN_GAP = 4
ROW_MARKER_GAP = 3

# Space around the row's entries inside the frame, in nominal px
# (left, top, right, bottom).
ROW_MARGIN = (8, 7, 8, 2)

# Space between the row of faces and the name, and between the name and
# the options under it, in nominal px.
ROW_NAME_GAP = 2
ROW_OPTIONS_GAP = 2


@dataclass
class MenuMonsterConfig:
    max_elements: int = 15
    max_height_percentage: float = 0.8
    animation_start_size: float = 0.0
    number_widgets: int = 4
    number_columns: int = 5
    # The animated 24x24 "menu" (face) sprite is shown at nominal pixel scale
    # (the game's scaling factor), not magnified beyond that.
    scale_sprite: float = 1.0
    vertical_fill: int = 20
    # Seconds each face animation frame is shown before alternating.
    frame_duration: float = 0.25


class ChoiceMonster(PygameMenuState):
    """
    Game state with a graphic box and monsters (images) + labels.
    """

    name: ClassVar[str] = "ChoiceMonster"

    def __init__(
        self,
        client: BaseClient,
        menu: MenuOptions,
        escape_key_exits: bool = False,
        config: MenuMonsterConfig | None = None,
        **kwargs: Any,
    ) -> None:
        self.config = config or MenuMonsterConfig()
        self.scale = client.context.scaling.scale_int(1)
        # Arbata is drawn at its pixel size, and the faces are already at
        # nominal scale, so the menu can sit on the nominal pixel grid;
        # other locales' fonts can't.
        self.pixel_perfect = uses_arbata(client.config.locale)
        self._row = False

        # Animated face sprites: each entry pairs an image widget with its two
        # pre-rendered frames, alternated on a shared timer in update().
        self._face_widgets: list[tuple[Widget, list[BaseImage]]] = []
        self._face_frame = 0
        self._face_timer = 0.0

        if self.pixel_perfect:
            self._init_row(client, menu, **kwargs)
        else:
            self._init_grid(client, menu, **kwargs)

        self.animation_size = self.config.animation_start_size
        self.escape_key_exits = escape_key_exits

    def _init_grid(
        self, client: BaseClient, menu: MenuOptions, **kwargs: Any
    ) -> None:
        """Lay the monsters out in rows of columns, each face over its name
        and "pick"."""
        columns = self.config.number_columns
        rows = (
            math.ceil(len(menu.options) / columns) * self.config.number_widgets
        )
        super().__init__(
            client=client,
            columns=columns,
            rows=rows,
            transition=PopInClamped(
                max_height_percentage=self.config.max_height_percentage,
            ),
            **kwargs,
        )

        theme = get_theme(self.client.context.scaling).copy()
        if len(menu.options) > self.config.max_elements:
            theme.scrollarea_position = POSITION_EAST
        self._menu_config["theme"] = theme

        # pygame_menu fills each column before the next, so add the options
        # column by column to have them read left to right, row by row.
        options = menu.get_menu()
        per_column = math.ceil(len(options) / columns)
        for column in range(columns):
            in_column = options[column::columns]
            for option in in_column:
                self.add_monster_menu_item(
                    option.display_text, option.key, option.action
                )
            # Fill a short column's empty slots, so the next column's
            # options don't spill into it.
            for _ in range(
                (per_column - len(in_column)) * self.config.number_widgets
            ):
                self.menu.add.none_widget()

    def _init_row(
        self, client: BaseClient, menu: MenuOptions, **kwargs: Any
    ) -> None:
        """Lay the monsters out as one pixel-perfect row of faces.

        Left and right choose a monster: its face animates, with a marker
        under it, and its name is shown below the row, over "pick" and
        "info".
        """
        locale = client.config.locale
        scale = self.scale
        self._row = True
        self._options = list(menu.get_menu())
        self._selected = 0
        self._monsters = [
            MonsterModel.lookup(option.key, db) for option in self._options
        ]

        # As wide a gap between faces as fits (up to ROW_FACE_GAP); if even
        # the narrowest doesn't, show as many faces as fit at a time.
        count = len(self._options)
        m_left, _m_top, m_right, _m_bottom = ROW_MARGIN
        available = (
            NATIVE_RESOLUTION[0] - 2 * MENU_FRAME_WIDTH - m_left - m_right
        )
        shown = count
        gap = ROW_FACE_GAP
        if count > 1:
            gap = (available - count * MONSTER_FACE_SIZE) // (count - 1)
            if gap < ROW_FACE_MIN_GAP:
                gap = ROW_FACE_MIN_GAP
                shown = max(
                    1,
                    (available + gap) // (MONSTER_FACE_SIZE + gap),
                )
            gap = min(gap, ROW_FACE_GAP)
        self._shown = shown
        self._gap = gap
        self._first = 0

        super().__init__(
            client=client,
            columns=1,
            transition=PopInClamped(
                max_height_percentage=self.config.max_height_percentage,
                grid=scale,
                margin=ROW_MARGIN,
            ),
            **kwargs,
        )

        theme = get_theme(self.client.context.scaling).copy()
        setup_pixel_theme(theme, locale, self.font_type, scale)
        self._menu_config["theme"] = theme

        self._faces = [self._load_faces(m) for m in self._monsters]

        self._strip = self.menu.add.surface(
            self._render_strip(), align=ALIGN_CENTER
        )
        self.menu.add.vertical_margin(scale * ROW_NAME_GAP)
        name = self.menu.add.label(self._selected_name(), align=ALIGN_CENTER)
        # A label is only split into a list when it wraps, which a single
        # name doesn't.
        assert isinstance(name, Label)
        self._name = name
        self.menu.add.vertical_margin(scale * ROW_OPTIONS_GAP)
        self._pick = self.menu.add.button(
            T.translate("monster_menu_pick"),
            lambda: self._options[self._selected].action(),
            align=ALIGN_CENTER,
        )
        self.menu.add.button(
            T.translate("monster_menu_info"),
            lambda: self.open_journal(self._monsters[self._selected]),
            align=ALIGN_CENTER,
        )
        apply_pixel_shadow([self._name], scale)
        finish_pixel_menu(self.menu, scale, ROW_MARGIN)
        self.menu.select_widget(self._pick)

    def _load_faces(self, monster: MonsterModel) -> list[Surface]:
        """The monster's two face frames, at nominal scale."""
        sprites = monster.sprites
        assert sprites
        handler = MonsterSpriteHandler(
            slug=monster.slug,
            sheet_path=SpriteLoader().resolve_path(sprites.sheet),
            front_rect=sprites.front_rect,
            back_rect=sprites.back_rect,
            menu1_rect=sprites.menu1_rect,
            menu2_rect=sprites.menu2_rect,
        )
        frames = handler.load_sprites(
            scale=self.factor * self.config.scale_sprite
        )
        return [frames["menu01"], frames["menu02"]]

    def _selected_name(self) -> str:
        option = self._options[self._selected]
        return T.translate(option.display_text)

    def _render_strip(self) -> Surface:
        """The row of faces, with a marker under the selected one, which
        is the only one animated."""
        s = self.scale
        face = MONSTER_FACE_SIZE
        pitch = face + self._gap
        arrow_w = len(PIXEL_SCROLLBAR_ARROW[0])
        arrow_h = len(PIXEL_SCROLLBAR_ARROW)
        width = self._shown * face + (self._shown - 1) * self._gap
        height = face + ROW_MARKER_GAP + arrow_h
        surface = Surface((width * s, height * s), SRCALPHA)
        for slot in range(self._shown):
            index = self._first + slot
            frame = self._face_frame if index == self._selected else 0
            surface.blit(self._faces[index][frame], (slot * pitch * s, 0))
            if index == self._selected:
                position = (
                    (slot * pitch + (face - arrow_w) // 2) * s,
                    (face + ROW_MARKER_GAP) * s,
                )
                draw_pixel_art(
                    surface,
                    PIXEL_SCROLLBAR_ARROW,
                    position,
                    s,
                    PIXEL_SCROLLBAR_COLOR,
                )
        return surface

    def _select(self, index: int) -> None:
        """Choose the monster at this index, scrolling it into view."""
        count = len(self._options)
        self._selected = index % count
        if self._selected < self._first:
            self._first = self._selected
        elif self._selected >= self._first + self._shown:
            self._first = self._selected - self._shown + 1
        # Start the newly chosen face's animation from its first frame.
        self._face_frame = 0
        self._face_timer = 0.0
        self._strip.set_surface(self._render_strip())
        self._name.set_title(self._selected_name())
        self.menu.force_surface_update()

    def process_event(self, event: PlayerInput) -> PlayerInput | None:
        if self._row and event.button in (buttons.LEFT, buttons.RIGHT):
            handler = self._input_handler
            if self.open and handler._is_press(event, handler.REPEAT_DELAY):
                step = -1 if event.button == buttons.LEFT else 1
                self._select(self._selected + step)
                self.menu.get_sound().play_widget_selection()
            return None
        return super().process_event(event)

    def update(self, dt: float) -> None:
        super().update(dt)
        if not self._face_widgets and not self._row:
            return
        self._face_timer += dt
        if self._face_timer < self.config.frame_duration:
            return
        self._face_timer = 0.0
        self._face_frame ^= 1
        if self._row:
            self._strip.set_surface(self._render_strip())
        for widget, frames in self._face_widgets:
            widget.set_image(frames[self._face_frame])
        # set_image alone only repaints on the next forced redraw (e.g. a
        # selection change), so force the menu to rebuild its cached surface
        # and the faces animate every frame.
        self.menu.force_surface_update()

    def add_monster_menu_item(
        self,
        name: str,
        slug: str,
        pick_callback: Callable[[], None],
    ) -> None:
        monster = MonsterModel.lookup(slug, db)
        loader = SpriteLoader()
        sprites = monster.sprites
        assert sprites
        handler = MonsterSpriteHandler(
            slug=monster.slug,
            sheet_path=loader.resolve_path(sprites.sheet),
            front_rect=sprites.front_rect,
            back_rect=sprites.back_rect,
            menu1_rect=sprites.menu1_rect,
            menu2_rect=sprites.menu2_rect,
        )
        if handler is None:
            return
        # Render the animated "menu" (face) sprite at native scale, rather than the
        # shrunk-down 64x64 front sprite. Both frames are pre-rendered once and
        # alternated by update().
        frames = handler.load_sprites(
            scale=self.factor * self.config.scale_sprite
        )
        face_frames = [
            self._create_image_from_surface(frames["menu01"]),
            self._create_image_from_surface(frames["menu02"]),
        ]
        widget = self.menu.add.image(face_frames[0], align=ALIGN_CENTER)
        self._face_widgets.append((widget, face_frames))

        font_size = self.font_type.small
        selection = HighlightSelection()

        self.menu.add.button(
            T.translate(name),
            lambda: self.open_journal(monster),
            font_size=font_size,
            align=ALIGN_CENTER,
            selection_effect=selection,
        )

        self.menu.add.button(
            T.translate("monster_menu_pick"),
            pick_callback,
            font_size=font_size,
            align=ALIGN_CENTER,
            selection_effect=selection.copy(),
        )

        self.menu.add.vertical_fill(self.config.vertical_fill)

    def open_journal(self, monster: MonsterModel) -> None:
        action = self.client.event_engine
        action.execute_action(
            "set_tuxepedia", ["player", monster.slug, "caught"], True
        )
        self.client.push_state(
            "JournalInfoState",
            character=local_session.player,
            monster=monster,
            source=self.name,
        )
        action.execute_action("clear_tuxepedia", [monster.slug], True)
