# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
from unittest.mock import MagicMock

import pytest

from tuxemon.core.asset import init_assets
from tuxemon.database.runtime import db
from tuxemon.monster.evolution_registry import EvolutionRegistry
from tuxemon.monster.listener import monster_update_listener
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


def walk(monster, steps):
    monster_update_listener(steps, [monster], MagicMock())


def decline(monster):
    monster.get_owner().evolution_registry.log_missed(
        monster.instance_id, "exapode", monster.level
    )
    monster.waiting_to_evolve = False


def test_level_up_needs_the_steps(owner):
    monster = add_monster(owner, "chenipode", 10)
    monster.set_level(11, 10)
    assert not monster.waiting_to_evolve

    monster.steps = 2500
    monster.set_level(12, 11)
    assert monster.waiting_to_evolve


def test_walking_far_enough_flags_the_monster(owner):
    monster = add_monster(owner, "chenipode", 10)
    walk(monster, 2499)
    assert not monster.waiting_to_evolve
    walk(monster, 1)
    assert monster.waiting_to_evolve


def test_declining_is_respected_until_the_next_level(owner):
    monster = add_monster(owner, "chenipode", 10)
    walk(monster, 2500)
    decline(monster)

    walk(monster, 1)
    assert not monster.waiting_to_evolve

    monster.set_level(11, 10)
    assert monster.waiting_to_evolve
