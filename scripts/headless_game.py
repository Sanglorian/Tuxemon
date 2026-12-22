# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
The real game, without a window, driven by key presses.

Used by the campaign bot (scripts.spyder_bot) and by the regression tests of
the maps. Input goes in as pygame key events and everything runs through
``HeadlessClient.update``, as fast as the computer allows. Saves go to a
temporary directory, never to the player's own.
"""

from __future__ import annotations

import logging
import os
import pickle
import random
import shutil
import tempfile
import time
from collections import Counter, deque
from collections.abc import Callable, Iterable
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg
import pygame_menu.font

from tuxemon.constants import paths
from tuxemon.database.runtime import db
from tuxemon.database.yaml_utils import load_yaml
from tuxemon.db import (
    BoundingBox,
    DialogueModel,
    Direction,
    EventObject,
    ParameterizableRule,
)
from tuxemon.launcher import GameLauncher
from tuxemon.locale.locale import T
from tuxemon.map import loader as map_loader
from tuxemon.map.map import dirs2, get_direction
from tuxemon.map.view import DebugRenderer, MapRenderer
from tuxemon.save_system.save_manager import SaveManager
from tuxemon.session import local_session
from tuxemon.user_config import CONFIG

if TYPE_CHECKING:
    from tuxemon.entity.npc import NPC

DT = 1 / 60
# Battles are mostly waiting for animations, so they get longer frames.
BATTLE_DT = 1 / 20
KEYS = {
    "up": pg.K_UP,
    "down": pg.K_DOWN,
    "left": pg.K_LEFT,
    "right": pg.K_RIGHT,
    "a": pg.K_RETURN,
    "b": pg.K_RSHIFT,
    "menu": pg.K_ESCAPE,
}
Tile = tuple[int, int]
# Picks an option: gets the variable the answer goes in and the options.
# An empty string leaves without answering.
Chooser = Callable[[str, list[str]], str]


class GameProblem(Exception):
    """Something a player would notice: a crash or being stuck."""


class Crash(GameProblem):
    """The game raised an exception, which would have ended it."""


class Softlock(GameProblem):
    """Nothing the player can press changes anything any more."""


class OutOfTime(Exception):
    """The time set aside for playing is up."""


@cache
def _pickled_yaml(path: Path) -> bytes:
    return pickle.dumps(load_yaml(path))


def _cached_yaml(path: Path) -> Any:
    """Maps are entered again and again, and reading YAML is slow."""
    return pickle.loads(_pickled_yaml(path))


class _LogErrors(logging.Handler):
    def __init__(self, sink: list[str]) -> None:
        super().__init__(logging.ERROR)
        self.sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        self.sink.append(f"{record.name}: {record.getMessage()}")


class SharedState:
    """
    What the game keeps for as long as the program runs.

    Unit tests leave made-up monsters, tastes and rules there, and count on
    the game's data not being loaded. So a game starts from nothing, and
    puts everything back when it's over.
    """

    def __init__(self) -> None:
        from tuxemon import db as models
        from tuxemon.element import Element, ElementTypesHandler
        from tuxemon.entity.routing import RoutingPolicyRegistry
        from tuxemon.event.actions import cipher_dialog, translated_dialog
        from tuxemon.shape import Shape
        from tuxemon.taste import Taste
        from tuxemon.terrain import Terrain
        from tuxemon.weather import Weather

        caches: list[tuple[Any, str]] = [
            (Element, "_elements"),
            (ElementTypesHandler, "_multiplier_cache"),
            (RoutingPolicyRegistry, "_policies"),
            (Shape, "_shapes"),
            (Taste, "_tastes"),
            (Terrain, "_terrains"),
            (Weather, "_weathers"),
        ]
        caches += [
            (model, "_lookup_cache")
            for model in vars(models).values()
            if "_lookup_cache" in getattr(model, "__dict__", {})
        ]
        # These read the styles once, which may be before there are any.
        self._styles = [
            module.style_cache for module in (cipher_dialog, translated_dialog)
        ]
        caches += [(styles, "_cache") for styles in self._styles]
        self._caches = [
            (owner, name, getattr(owner, name)) for owner, name in caches
        ]
        for owner, name in caches:
            setattr(owner, name, {})
        self._tables = [(t, dict(t)) for t in db._database.values()]
        for table, _ in self._tables:
            table.clear()

    def data_is_loaded(self) -> None:
        DialogueModel.load_cache(db)
        for styles in self._styles:
            styles._cache = DialogueModel.get_cache()

    def restore(self) -> None:
        for owner, name, kept in self._caches:
            setattr(owner, name, kept)
        for table, contents in self._tables:
            table.clear()
            table.update(contents)


class HeadlessGame:
    def __init__(self, seed: int = 0, choose: Chooser | None = None) -> None:
        from tuxemon.headless_client import HeadlessClient
        from tuxemon.platform import platform
        from tuxemon.prepare import headless_init

        random.seed(seed)
        self._saves = tempfile.TemporaryDirectory(prefix="tuxemon-headless-")
        self._real_saves = paths.USER_GAME_SAVE_DIR
        paths.USER_GAME_SAVE_DIR = Path(self._saves.name)

        platform.init()
        pg.init()
        # Its fonts went if pygame was shut down since.
        pygame_menu.font._cache.clear()
        self._shared = SharedState()
        context = headless_init()
        self._shared.data_is_loaded()
        screen = pg.display.get_surface()
        self._window = screen.get_size() if screen else None
        if self._window != tuple(context.resolution):
            pg.display.set_mode(context.resolution)
        self._speed = CONFIG.config_model.gameplay.dialog_speed
        CONFIG.config_model.gameplay.dialog_speed = "max"

        self.choose: Chooser = choose or (lambda variable, options: options[0])
        self.fired: Counter[tuple[str, str]] = Counter()
        self.recent: deque[tuple[int, str, str]] = deque(maxlen=400)
        self.errors: list[str] = []
        self.said: list[str] = []
        self.steps = 0
        self._acts = 0
        self._conditions: dict[int, tuple[EventObject, list[Any]]] = {}
        self.deadline = 0.0
        self._handler = _LogErrors(self.errors)
        logging.getLogger("tuxemon").addHandler(self._handler)

        map_loader.load_yaml = _cached_yaml
        local_session.reset()
        self.session = local_session
        self.client = HeadlessClient(CONFIG, context)
        self.session.set_client(self.client)
        # Scripts play animations and ask after the night's tint, so the map
        # needs its real renderer, though nothing is ever drawn.
        self.client.set_renderer(
            MapRenderer(
                self.client.camera_manager,
                self.client.npc_manager,
                DebugRenderer(
                    self.client.map_manager, self.client.npc_manager, context
                ),
                context,
            )
        )
        # Decoding a song takes longer than playing through most of a map, so
        # only look it up.
        music = self.client.current_music
        music.load = self._load_music  # type: ignore[method-assign]
        music.is_playing = lambda: True  # type: ignore[method-assign]
        # pygame can deadlock when music is resumed as a sound ends.
        pg.mixer.music.pause = pg.mixer.music.unpause = lambda: None
        self._watch_events()
        self.client.push_state("BackgroundState")
        GameLauncher(self.client).launch(
            self.session, db.mod_metadata.get_mod_metadata("tuxemon")
        )

    def close(self) -> None:
        self.client.perform_cleanup()
        self._shared.restore()
        pg.event.clear()
        CONFIG.config_model.gameplay.dialog_speed = self._speed
        logging.getLogger("tuxemon").removeHandler(self._handler)
        paths.USER_GAME_SAVE_DIR = self._real_saves
        if self._window:
            pg.display.set_mode(self._window)
        map_loader.load_yaml = load_yaml
        self._saves.cleanup()

    def __enter__(self) -> HeadlessGame:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _load_music(self, filename: str, *_: Any) -> None:
        try:
            path = self.client.current_music.get_path(filename)
            if not Path(path).exists():
                raise FileNotFoundError(path)
        except Exception as e:
            self.errors.append(f"music {filename}: {e}")

    def _watch_events(self) -> None:
        engine = self.client.event_engine
        start = engine.start_event

        def watched(event: EventObject) -> None:
            if event.id not in engine.running_events:
                key = (self.map, event.name or str(event.id))
                self.fired[key] += 1
                self.recent.append((self.steps, *key))
            start(event)

        engine.start_event = watched  # type: ignore[method-assign]
        engine._evaluate_and_queue_event = self._check_event  # type: ignore[method-assign]

    def _check_event(
        self, event: EventObject, is_global: bool = False
    ) -> None:
        """
        What EventEngine does with an event each frame, minus the cost.

        The engine makes every condition anew each time, which is most of
        the work of a frame. They hold no state, so here they are kept.
        Running events are checked too, as some conditions leave a note of
        what they found for the actions (check_max_tech).
        """
        engine = self.client.event_engine
        known = self._conditions.get(id(event))
        if known is None:
            extra, _ = engine._get_behavior_expansion(event)
            known = (
                event,
                [
                    (cond, self.client.condition_manager.get_condition(cond))
                    for cond in [*event.conds, *extra]
                ],
            )
            self._conditions[id(event)] = known
        if not known[1]:
            return
        for cond, test in known[1]:
            try:
                if test is None:
                    raise ValueError(f"no condition '{cond.type}'")
                self.session.current_condition_box = cond.box
                if test.test(self.session) != test.is_expected:
                    return
            except Exception as e:
                self.errors.append(
                    f"condition {cond.type} of {event.name}: {e}"
                )
                return
            finally:
                self.session.current_condition_box = None
        if event.id in engine.running_events:
            return
        engine.start_event(event)
        if is_global:
            engine.triggered_global_events.add(event.id)

    # --- what's going on --------------------------------------------------

    @property
    def player(self) -> NPC:
        return self.session.player

    @property
    def map(self) -> str:
        if self.client.map_manager.current_map is None:
            return ""
        return Path(self.client.get_map_name()).name

    @property
    def tile(self) -> Tile:
        return self.player.tile_pos

    @property
    def states(self) -> list[str]:
        """Names of the open states, the one on top first."""
        return list(self.client.active_state_names)

    @property
    def top(self) -> Any:
        return self.client.current_state

    @property
    def variables(self) -> Any:
        return self.player.game_variables

    def _tokens(self) -> list[tuple[Any, Any]]:
        """Running events and the action each is at."""
        return [
            (
                token,
                token.actions[token.action_index]
                if token.action_index < len(token.actions)
                else None,
            )
            for token in self.client.event_engine.running_events.values()
        ]

    def running(self) -> list[tuple[str, str]]:
        """Running events, each with the action it's waiting on."""
        result = []
        for token, action in self._tokens():
            result.append(
                (
                    token.map_event.name or "?",
                    f"{action.type} {','.join(action.parameters)}"
                    if action
                    else "",
                )
            )
        return result

    def busy(self) -> bool:
        """Whether something runs that isn't just people fidgeting."""
        return any(
            action.type not in ("char_face", "wait")
            or "player" in action.parameters
            for token, _ in self._tokens()
            for action in token.map_event.acts
        )

    @property
    def free(self) -> bool:
        """Whether the player can walk about."""
        return (
            self.states[0] == "WorldState"
            and not self.client.state_manager.state_queue.queued_states
            and not self.session.world.transition_manager.in_transition
            and self.client.movement_manager.is_movement_allowed(self.player)
        )

    def describe(self) -> str:
        text = (
            f"{self.map} {self.tile} states={self.states} "
            f"running={self.running()}"
        )
        for _, action in self._tokens():
            if action and "path" in action.type:
                npc = self.client.get_npc(action.parameters[0])
                if npc:
                    control = npc.path_controller
                    text += (
                        f" {npc.slug} at {npc.tile_pos}, {npc.path}, for "
                        f"{control.pathfinding}, moving={npc.moving}"
                    )
        return text

    # --- time and keys ----------------------------------------------------

    def step(self, count: int = 1) -> None:
        for _ in range(count):
            self.steps += 1
            if self.deadline and time.monotonic() > self.deadline:
                raise OutOfTime
            try:
                self.client.update(
                    BATTLE_DT if "CombatState" in self.states else DT
                )
            except Exception as e:
                raise Crash(
                    f"{type(e).__name__}: {e} at {self.describe()}"
                ) from e

    def press(self, key: str) -> None:
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=KEYS[key], unicode=""))

    def release(self, key: str) -> None:
        pg.event.post(pg.event.Event(pg.KEYUP, key=KEYS[key], unicode=""))

    def tap(self, key: str, wait: int = 2) -> None:
        self.press(key)
        self.step()
        self.release(key)
        self.step(wait)

    # --- setting a scene (for reproducing things) -------------------------

    def skip_intro(self) -> None:
        """Drop the opening scene, to stage one of your own, somewhere quiet."""
        engine = self.client.event_engine
        for event_id in list(engine.running_events):
            engine.cancel_event(event_id)
        self.set_variables(
            intro_scoop="done",
            choice_phase="done",
            scenario_choice="spyder_campaign",
        )
        for name in self.states:
            if name not in ("WorldState", "BackgroundState"):
                self.client.remove_state_by_name(name)
        self.place("spyder_cotton_house1.tmx", (4, 5))

    def place(self, map_name: str, tile: Tile, facing: str = "down") -> None:
        """Put the player somewhere, as a teleport action would."""
        self.client.event_engine.execute_action(
            "teleport", ["player", map_name, *tile]
        )
        self.player.set_facing(Direction(facing))
        self.step(2)

    def act(self, *lines: str) -> None:
        """Run script actions ("add_item player,potion"), as an event."""
        self._acts += 1
        rules = []
        for line in lines:
            kind, _, parameters = line.partition(" ")
            rules.append(
                ParameterizableRule(
                    type=kind,
                    parameters=parameters.split(",") if parameters else [],
                    name=kind,
                )
            )
        event = EventObject(
            id=-self._acts,
            name="test scene",
            priority=0,
            box=BoundingBox(x=0, y=0, width=1, height=1),
            conds=[],
            acts=rules,
            behavs=[],
        )
        self.client.event_engine.start_event(event)
        self.step()

    def set_variables(self, **values: str) -> None:
        for key, value in values.items():
            self.variables.set(key, value)

    def save(self, folder: Path) -> None:
        """Save the game, to a folder of the caller's."""
        SaveManager.save(self.session, 1)
        folder.mkdir(parents=True, exist_ok=True)
        for file in Path(self._saves.name).iterdir():
            shutil.copy(file, folder / file.name)

    def load(self, folder: Path) -> None:
        """Carry on from a game saved with ``save``."""
        for file in folder.iterdir():
            shutil.copy(file, Path(self._saves.name) / file.name)
        self.client.event_engine.execute_action("load_game", ["1", "true"])
        self.step(2)

    # --- playing ----------------------------------------------------------

    def current_choice(self) -> tuple[str, list[str]]:
        """The variable and the options of the open choice."""
        for _, action in self._tokens():
            if action and action.type in (
                "translated_dialog_choice",
                "choice_monster",
                "choice_npc",
                "choice_item",
            ):
                return action.parameters[1], action.parameters[0].split(":")
        return "", []

    def settle(
        self, patience: int = 900, handle: Callable[[], bool] | None = None
    ) -> None:
        """
        Answer everything the game shows until the player is free.

        ``handle`` gets first refusal of the state on top.
        """
        quiet = 0
        waited = 0
        while quiet < 20:
            if self.free and not self.busy():
                quiet += 1
                self.step()
                continue
            quiet = 0
            waited += 1
            if waited > patience:
                raise Softlock(f"no way on at {self.describe()}")
            before = self.steps
            if not (handle and handle()):
                self.respond()
            if self.steps == before:
                self.step()

    def respond(self) -> None:
        """Do what most players would with the state on top."""
        name = self.states[0]
        if name == "DialogState":
            self.said.append(self.top.dialog_box.text)
            self.tap("a")
        elif name in ("ChoiceState", "ChoiceMonster", "ChoiceNpc"):
            self.answer()
        elif name == "CombatState" or name == "LevelUpSummaryState":
            self.tap("a", wait=4)
        elif name in ("EvolutionTransition", "TradingTransition"):
            self.step(30)
            self.tap("a")
        elif name == "JournalInfoState":
            self.step(20)
            self.tap("b")
        else:
            self.step()

    def answer(self) -> None:
        """Pick an option in a choice menu, with the arrow keys."""
        state = self.top
        self.step(20)
        if self.top is not state:
            return
        variable, options = self.current_choice()
        if not options:
            self.tap("a")
            return
        answer = self.choose(variable, options)
        if not answer:  # none of them: back out
            self.tap("b", wait=15)
            return
        wanted = options.index(answer)
        buttons = [w for w in state.menu.get_widgets() if w.is_selectable]
        per = max(1, len(buttons) // len(options))
        target = buttons[wanted * per + per - 1]
        keys = ("down",) if per == 1 else ("down", "right")
        for i in range(4 * len(buttons)):
            if state.menu.get_selected_widget() is target:
                break
            self.tap(keys[(i // len(buttons)) % len(keys)])
        self.tap("a")
        self.step(15)

    def face(self, direction: str) -> None:
        if self.player.facing.value != direction:
            self.tap(direction, wait=0)
            self.step()

    def exits(self, tile: Tile, collisions: Any = None) -> list[Tile]:
        return [
            (int(x), int(y))
            for x, y in self.client.pathfinder.get_exits(
                tile, self.player.facing, collisions
            )
        ]

    def closed_water(self) -> set[Tile]:
        """Water that asks whether to surf, for those with a surfboard."""
        manager = self.client.map_manager
        if not any(i.slug == "surfboard" for i in self.player.items):
            return set()
        return {
            tile
            for tile, surface in manager.surface_map.items()
            if float(surface.get("surfable", 1)) == 0
            and tile not in manager.collision_map
        }

    def obstacles(self) -> dict[Tile, Any]:
        """The collision map, with the water open to those who can surf."""
        collisions = self.client.collision_manager.get_collision_map()
        water = self.closed_water()
        return {t: c for t, c in collisions.items() if t not in water}

    def flood(self) -> set[Tile]:
        """Everywhere the player can walk to right now."""
        collisions = self.obstacles()
        seen = {self.tile}
        queue = deque(seen)
        while queue:
            for to in self.exits(queue.popleft(), collisions):
                if to not in seen:
                    seen.add(to)
                    queue.append(to)
        return seen

    def route(
        self, goals: Iterable[Tile], avoid: Iterable[Tile] = ()
    ) -> list[Tile] | None:
        """The shortest walk to any of the goals, or None."""
        goals = set(goals)
        avoid = set(avoid) - goals
        came: dict[Tile, Tile | None] = {self.tile: None}
        queue = deque([self.tile])
        collisions = self.obstacles()
        while queue:
            at = queue.popleft()
            if at in goals:
                path: list[Tile] = []
                step: Tile | None = at
                while step is not None and step != self.tile:
                    path.append(step)
                    step = came[step]
                return path[::-1]
            for to in self.exits(at, collisions):
                if to not in came and to not in avoid:
                    came[to] = at
                    queue.append(to)
        return None

    def walk(self, tile: Tile, patience: int = 90) -> bool:
        """Run one tile. False if something came up or is in the way."""
        direction = get_direction(self.tile, tile)
        key = direction.value
        if tile in self.closed_water():
            self.face(key)
            self.interact()  # asks whether to surf, and then moves
            return False
        start, where = self.tile, self.map
        self.press("b")
        self.press(key)
        moved = False
        for _ in range(patience):
            self.step()
            if self.map != where or self.states[0] != "WorldState":
                break
            if self.tile != start and not moved:
                moved = True
                self.release(key)
            if moved and not self.player.moving:
                break
        self.release(key)
        self.release("b")
        self.step()
        return self.map == where and self.tile == tile

    def hold(self, key: str, frames: int) -> None:
        self.press(key)
        self.step(frames)
        self.release(key)
        self.step()

    def interact(self) -> None:
        self.tap("a", wait=1)

    def go(self, tile: Tile) -> bool:
        """Walk to a tile. False if stopped on the way."""
        path = self.route([tile])
        return path is not None and all(self.walk(t) for t in path)

    def use(self, slug: str) -> None:
        """Open the bag and use something from it."""
        self.tap("menu", wait=30)
        title = T.translate("menu_bag").upper()
        for _ in range(20):
            chosen = self.top.menu.get_selected_widget()
            if chosen.get_title().upper() == title:
                break
            self.tap("down")
        self.tap("a", wait=30)
        for _ in range(self.top.total_pages):
            self.tap("left")
        for _ in range(100):
            bag = self.top
            slugs = [i.game_object.slug for i in bag.menu_items]
            if slug not in slugs:
                self.tap("right", wait=10)
            elif slugs[bag.selected_index] != slug:
                self.tap("down")
            else:
                break
        self.tap("a", wait=20)
        self.tap("a", wait=20)  # "Use" comes first

    def talk(self, slug: str) -> None:
        """Walk up to a character and press the button."""
        npc = self.client.get_npc(slug)
        assert npc is not None, f"{slug} isn't on {self.map}"
        for _ in range(100):
            x, y = npc.tile_pos
            path = self.route([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])
            assert path is not None, f"can't get to {slug} at {(x, y)}"
            if not path:
                break
            self.walk(path[0])
        self.face(get_direction(self.tile, npc.tile_pos).value)
        self.interact()


__all__ = [
    "Crash",
    "GameProblem",
    "HeadlessGame",
    "OutOfTime",
    "Softlock",
    "dirs2",
]
