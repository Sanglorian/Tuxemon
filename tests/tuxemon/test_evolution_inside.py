# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tuxemon.core.asset import init_assets
from tuxemon.database.runtime import db
from tuxemon.event.actions.evolution import EvolutionAction
from tuxemon.monster.evolution_registry import EvolutionRegistry
from tuxemon.monster.monster import Monster

TABLES = (
    "monster",
    "item",
    "technique",
    "shape",
    "element",
    "taste",
    "status",
    "sounds",
    "animation",
)


@pytest.fixture(scope="module", autouse=True)
def game_data():
    """Loads the real game data, and unloads it again afterwards."""
    init_assets()
    for table in TABLES:
        db.preload(table)
        db.load(table, validate=False)
    yield
    for table in TABLES:
        db.database[table].clear()


@pytest.fixture
def owner():
    """A stand-in for the player, with a real evolution registry."""
    client = MagicMock()
    client.has_extra_states.return_value = False
    client.map_manager.map_inside = False
    npc = MagicMock()
    npc.client = client
    npc.monsters = []
    npc.party.has_tech.return_value = False
    npc.evolution_registry = EvolutionRegistry()
    client.get_npc.return_value = npc
    return npc


def add_monster(owner, slug, level):
    monster = Monster.spawn_base(slug, level)
    monster.set_owner(owner)
    owner.monsters.append(monster)
    return monster


def offered(owner):
    """The form the evolution action puts to the player, if any."""
    owner.client.push_state.reset_mock()
    EvolutionAction("player").start(SimpleNamespace(client=owner.client))
    if not owner.client.push_state.called:
        return None
    return owner.client.push_state.call_args.kwargs["target"].slug


@pytest.mark.parametrize(
    "inside, expected",
    [
        pytest.param(True, "vivitrans", id="indoors"),
        pytest.param(False, None, id="outdoors"),
    ],
)
def test_level_up_uses_the_current_map(owner, inside, expected):
    owner.client.map_manager.map_inside = inside
    monster = add_monster(owner, "vivipere", 10)
    monster.set_level(11, 10)
    assert monster.waiting_to_evolve is (expected is not None)
    assert offered(owner) == expected
